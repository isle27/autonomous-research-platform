import os
from threading import Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from axiom import api
from axiom.db import engine, event, events, projects, users
from axiom.render import create_render_app, public_https
from axiom.worker import release_interrupted_attempt


def test_render_liveness_and_worker_lifespan(monkeypatch):
    started, stopped = Event(), Event()

    def worker(stop, poll_seconds):
        assert poll_seconds == 5
        started.set()
        stop.wait(5)
        stopped.set()

    monkeypatch.setattr(api, "run", worker)
    with TestClient(create_render_app()) as client:
        assert started.wait(2)
        assert client.get("/healthz").json() == {"status": "ok"}
    assert stopped.is_set()


@pytest.mark.parametrize("url", ["http://example.org", "https://127.0.0.1", "https://search.internal",
                                 "https://token@example.org", "https://example.org?token=secret"])
def test_render_rejects_unsuitable_endpoint_urls(url):
    assert not public_https(url)
    assert public_https("https://search.example.org")


@pytest.mark.skipif(not os.getenv("AXIOM_NEON_INTEGRATION"), reason="Requires migrated Neon")
def test_recovery_releases_only_the_uncommitted_checkpoint_reservation():
    project_id, user_id = str(uuid4()), str(uuid4())
    with engine().connect() as conn:
        transaction = conn.begin()
        try:
            conn.execute(users.insert().values(id=user_id, email=f"{user_id}@example.org", password="unused"))
            conn.execute(projects.insert().values(id=project_id, user_id=user_id, title="Recovery test",
                                                 input={}, status="running"))
            for checkpoint in ("committed", "interrupted"):
                event(conn, project_id, "model_reserved", provider="OpenRouter", name="report",
                      attempt_checkpoint=checkpoint)
            for _ in range(2):
                release_interrupted_attempt(conn, project_id, "interrupted")
            assert conn.scalars(select(events.c.data["attempt_checkpoint"].as_string()).where(
                events.c.project_id == project_id, events.c.kind == "model_released")).all() == ["interrupted"]
        finally:
            transaction.rollback()
