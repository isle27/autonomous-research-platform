import os
from threading import Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from axiom import api, render
from axiom.config import Settings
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


@pytest.fixture
def render_environment(monkeypatch):
    values = {
        "app_env": "production",
        "database_url": "postgresql://test:private-db-marker@ep-example.neon.tech/db?sslmode=require",
        "app_secret_key": "private-session-marker" * 2,
        "frontend_origin": "https://frontend.example.org",
        "custom_frontend_origin": "",
        "openrouter_api_key": "private-openrouter-marker",
        "searxng_base_url": "https://search.example.org",
        "searxng_bearer_token": "private-search-marker",
    }
    monkeypatch.setattr(render, "settings", lambda: Settings(_env_file=None, **values))
    monkeypatch.delenv("PORT", raising=False)
    return values


@pytest.mark.parametrize(("field", "value", "expected"), [
    ("app_env", "development", "APP_ENV must be production"),
    ("database_schema", "public", "DATABASE_SCHEMA must be axiom_research"),
    ("app_secret_key", "", "APP_SECRET_KEY"),
    ("app_secret_key", "private-short-marker", "APP_SECRET_KEY must contain at least 32 characters"),
    ("frontend_origin", "https://frontend.example.org/", "FRONTEND_ORIGIN must be an exact HTTPS origin"),
    ("custom_frontend_origin", "https://127.0.0.1", "CUSTOM_FRONTEND_ORIGIN must be a publicly reachable"),
    ("custom_frontend_origin", "https://[private-origin-marker", "CUSTOM_FRONTEND_ORIGIN must be an exact HTTPS origin"),
    ("database_url", "postgresql://test:private-db-marker@neon-pooler.neon.tech/db?sslmode=require",
     "DATABASE_URL must use a single direct Neon endpoint"),
    ("database_url", "postgresql://test:private-db-marker@ep-example.neon.tech/db",
     "DATABASE_URL requires sslmode"),
    ("database_url", "postgresql://test:private-db-marker@[malformed/db", "DATABASE_URL must be a valid Neon"),
    ("openrouter_model", "private-model-marker", "OPENROUTER_MODEL must be an OpenRouter model ID ending in :free"),
    ("openrouter_global_daily_limit", "private-limit-marker", "OPENROUTER_GLOBAL_DAILY_LIMIT must be an integer"),
    ("openrouter_api_key", "", "OPENROUTER_API_KEY is required"),
    ("searxng_base_url", "http://localhost:8080", "SEARXNG_BASE_URL must be the public HTTPS"),
    ("searxng_bearer_token", "private-token-marker ", "SEARXNG_BEARER_TOKEN must contain"),
])
def test_render_reports_invalid_setting_without_echoing_values(monkeypatch, render_environment, field, value, expected):
    render_environment[field] = value
    monkeypatch.setattr(render, "migrate", lambda: pytest.fail("Invalid settings reached migrations"))
    with pytest.raises(SystemExit, match=expected) as error:
        render.main()
    assert "private-" not in str(error.value)


def test_render_validates_port_before_migration(monkeypatch, render_environment):
    monkeypatch.setenv("PORT", "private-port-marker")
    monkeypatch.setattr(render, "migrate", lambda: pytest.fail("Invalid PORT reached migrations"))
    with pytest.raises(SystemExit, match="PORT must be an integer") as error:
        render.main()
    assert "private-port-marker" not in str(error.value)


def test_render_starts_uvicorn_on_render_port(monkeypatch, render_environment):
    calls = []
    monkeypatch.setenv("PORT", "8089")
    monkeypatch.setattr(render, "migrate", lambda: calls.append("migrated"))
    monkeypatch.setattr(render.os, "execv", lambda _executable, args: calls.append(args))
    render.main()
    assert calls[0] == "migrated"
    assert ["--host", "0.0.0.0", "--port", "8089"] == calls[1][5:9]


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
