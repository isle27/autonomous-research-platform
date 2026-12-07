import os

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from axiom import fixture, reporting, tools
from axiom.contracts import Preferences
from axiom.workflow import Runtime, WorkflowControl, build_graph, verification_results
from axiom.worker import pending_interrupt


def initial(**overrides):
    return {"topic": fixture.FIXTURE_TOPIC, "scope": "", "depth": "quick", "urls": [], "fixture": True,
            "web_search": False, "model": "default", "preferences": Preferences().model_dump(), **overrides}


def test_fixture_full_graph_and_exports():
    seen = []
    graph = build_graph(InMemorySaver(), Runtime(record=lambda kind, **data: seen.append((kind, data))))
    config = {"configurable": {"thread_id": "fixture"}}
    result = graph.invoke(initial(), config)
    assert result["__interrupt__"][0].value == {"kind": "plan_approval"}
    assert not any(kind == "tool_started" for kind, _ in seen)
    result = graph.invoke(Command(resume={"approved": True, "plan": result["plan"]}), config)
    report = result["report"]
    assert len(report["references"]) == 1
    assert report["references"][0]["fixture"]
    assert [entry["source_id"] for entry in report["findings"]] == ["S1", "S1"]
    assert all(entry["quote"] in fixture.PASSAGE for entry in report["findings"])
    assert report["excluded"][0]["result"] == "contradicted"
    assert report["calculations"] == [{"description": "Difference (20 − 12 kWh) = 8 kWh",
                                      "source_ids": ["S1"], "claims": [2, 1]}]
    assert reporting.pdf(report).startswith(b"%PDF")
    assert "Offline synthetic fixture" in reporting.markdown(report)
    evaluation = reporting.evaluate(report, [], "completed")
    assert evaluation["citation_validity"] == {"valid": 2, "total": 2}
    assert not any(kind.startswith("model_") for kind, _ in seen)
    assert [data["agent"] for kind, data in seen if kind == "agent_completed"] == [
        "planning", "research", "analysis", "verification", "report"]


def test_stepwise_pause_resume_and_rejection():
    saver = InMemorySaver()
    graph = build_graph(saver, Runtime(), stepwise=True)
    config = {"configurable": {"thread_id": "rejected"}}
    graph.invoke(initial(), config, durability="sync")
    assert graph.get_state(config).next == ("approval",)
    # The worker can exit after the planning checkpoint and compile again on restart.
    graph = build_graph(saver, Runtime(), stepwise=True)
    graph.invoke(None, config, durability="sync")
    assert pending_interrupt(graph.get_state(config))
    graph.invoke(Command(resume={"approved": False}), config, durability="sync")
    checkpoint = graph.get_state(config)
    assert checkpoint.values["approved"] is False
    assert not checkpoint.next
    assert "sources" not in checkpoint.values


def test_unmatched_or_duplicate_verdict_cannot_be_cited():
    base = {"statement": "A claim", "source_id": "S1", "quote": "A genuine excerpt from a source."}
    verdict = {"claim": 1, "result": "supported", "reason": "Looks right"}
    assert verification_results([base], [verdict], [])[0]["result"] == "unsupported"
    source = {"id": "S1", "excerpt": base["quote"]}
    assert verification_results([base], [verdict], [source])[0]["result"] == "supported"
    assert verification_results([base], [verdict, verdict], [source])[0]["result"] == "unsupported"


def test_control_interrupts_retrieval_and_resumes_from_checkpoint():
    stop = False

    def control():
        if stop:
            raise WorkflowControl

    graph = build_graph(InMemorySaver(), Runtime(control=control))
    config = {"configurable": {"thread_id": "controlled"}}
    first = graph.invoke(initial(), config, durability="sync")
    stop = True
    with pytest.raises(WorkflowControl):
        graph.invoke(Command(resume={"approved": True, "plan": first["plan"]}), config, durability="sync")
    assert graph.get_state(config).next == ("research",)
    stop = False
    result = graph.invoke(None, config, durability="sync")
    assert len(result["report"]["references"]) == 1


@pytest.mark.parametrize("url", [
    "http://localhost/", "http://127.0.0.1/", "http://169.254.169.254/", "http://[::1]/",
    "http://[::ffff:127.0.0.1]/", "https://example.org:8443", "file:///tmp/a",
    "https://user@example.org/", "http://example.org\\@127.0.0.1/",
])
def test_restricted_source_urls(url):
    with pytest.raises(ValueError):
        tools.source_url(url)


def test_dns_with_mixed_addresses_is_rejected(monkeypatch):
    # Isolated DNS contract test.
    monkeypatch.setattr(tools.socket, "getaddrinfo", lambda *args, **kwargs: [
        (None, None, None, "", ("8.8.8.8", 443)), (None, None, None, "", ("10.0.0.5", 443)),
    ])
    with pytest.raises(ValueError, match="restricted"):
        tools.pinned_url("https://example.org/")


def test_html_extraction_and_literal_excerpt():
    paragraph = (
        "This article documents measurement methods and archived data collected during an experiment. "
        "The researchers recorded hourly readings at four locations and published a full methodology."
    )
    html = f"<html><head><title>Measurement methods</title></head><body><article><p>{paragraph}</p></article></body></html>"
    content = tools.extract(html.encode(), "https://example.org/article")
    assert content["title"] == "Measurement methods"
    assert "recorded hourly readings" in content["text"]
    assert tools.excerpt(content["text"], "methodology") in content["text"]


def test_failed_discovery_keeps_supplied_urls(monkeypatch):
    # Isolated integration boundary: simulate a failed provider and an accessible supplied URL.
    from types import SimpleNamespace
    from axiom.workflow import discover

    def unavailable(*_args):
        raise tools.SearchUnavailable("The Keenable search allowance is exhausted.")

    monkeypatch.setattr(tools, "search", unavailable)
    monkeypatch.setattr(tools, "retrieve", lambda url: (url, {
        "title": "Provided source", "text": fixture.PASSAGE, "author": "", "published": None,
    }))
    url = "https://example.org/provided"
    state = initial(fixture=False, web_search=True, urls=[url], plan={"queries": ["archive"]})
    result = discover(state, Runtime(SimpleNamespace()))
    assert result["sources"][0]["url"] == url
    assert result["failures"][0]["target"] == "archive"
    assert "allowance is exhausted" in result["failures"][0]["reason"]


def test_refinement_and_safe_failure(monkeypatch):
    from types import SimpleNamespace
    # Isolated provider boundary; the real graph still decides whether to refine.
    monkeypatch.setattr(tools, "search", lambda *_: [])
    config = {"configurable": {"thread_id": "refinement"}}
    runtime = Runtime(SimpleNamespace())
    monkeypatch.setattr(runtime, "generate", lambda *_: {"scope": "Scope", "queries": ["keyword"], "questions": ["Question"]})
    graph = build_graph(InMemorySaver(), runtime)
    first = graph.invoke(initial(depth="standard", fixture=False, web_search=True), config)
    output = graph.invoke(Command(resume={"approved": True, "plan": first["plan"]}), config)
    assert output["iteration"] == 2
    assert not output["report"]["findings"]
    assert not output["report"]["references"]


def test_guard_rejects_unauthorized_requests(monkeypatch):
    from fastapi.testclient import TestClient
    from axiom.api import create_app
    from axiom.config import settings

    monkeypatch.setenv("DATABASE_URL", "postgresql://dev@localhost/unused")
    monkeypatch.setenv("APP_SECRET_KEY", "test-environment-key-that-is-long-enough")
    monkeypatch.setenv("FRONTEND_ORIGIN", "http://localhost:5173")
    monkeypatch.setenv("CUSTOM_FRONTEND_ORIGIN", " https://Research.Example.org:443/, https://www.research.example.org ")
    settings.cache_clear()
    with TestClient(create_app()) as client:
        for path in ("/me", "/projects", "/metrics", "/projects/private-project",
                     "/projects/private-project/events", "/projects/private-project/export/pdf"):
            assert client.get(path).status_code == 401
        assert client.post("/projects", json={}).status_code == 403
        for origin in ("https://research.example.org", "https://www.research.example.org"):
            assert client.post("/projects", json={}, headers={"Origin": origin}).status_code == 401
        for origin in ("null", "https://research.example.org.evil.test", "http://research.example.org"):
            assert client.post("/projects", json={}, headers={
                "Origin": origin, "X-Forwarded-Host": "research.example.org",
            }).status_code == 403
        assert client.post("/projects", content="a" * 33000,
                           headers={"Origin": "http://localhost:5173"}).status_code == 413
        assert client.post("/auth/register", json={"email": "", "password": "short"},
                           headers={"Origin": "http://localhost:5173"}).status_code == 422
    settings.cache_clear()


@pytest.mark.skipif(not os.getenv("AXIOM_NEON_INTEGRATION"), reason="Requires opted-in migrated Neon database")
def test_neon_persistence_authorization_pause_and_recovery():
    from uuid import uuid4
    from fastapi.testclient import TestClient
    from langgraph.checkpoint.postgres import PostgresSaver
    from axiom.api import create_app
    from axiom.config import settings
    from axiom.db import checkpoint_connection, engine, projects
    from axiom.worker import execute, transition
    from sqlalchemy import select

    config = settings()
    headers = {"Origin": config.frontend_origin}
    app = create_app()
    with TestClient(app, base_url="https://testserver") as owner, TestClient(app, base_url="https://testserver") as stranger:
        for client in (owner, stranger):
            result = client.post("/auth/register", headers=headers,
                                 json={"email": f"{uuid4().hex}@example.org", "password": "integration-password"})
            assert result.status_code == 201
        result = owner.post("/projects", headers=headers, json={"topic": fixture.FIXTURE_TOPIC, "fixture": True})
        assert result.status_code == 201
        project_id = result.json()["id"]
        path = "/projects/" + project_id
        assert stranger.get(path).status_code == 404

        def advance():
            with engine().begin() as conn:
                row = conn.execute(select(projects).where(projects.c.id == project_id)).mappings().one()
                transition(conn, project_id, "running")
            with checkpoint_connection() as conn:
                execute(row, PostgresSaver(conn))

        assert owner.post(path + "/actions", headers=headers, json={"action": "pause"}).status_code == 200
        assert owner.get(path).json()["status"] == "paused"
        assert owner.post(path + "/actions", headers=headers, json={"action": "resume"}).status_code == 200
        advance()
        assert owner.get(path).json()["status"] == "awaiting_approval"
        assert owner.post(path + "/actions", headers=headers, json={"action": "approve"}).status_code == 200
        advance()
        response = owner.get(path).json()
        assert response["status"] == "completed"
        assert len(response["artifacts"]["report"]["findings"]) == 2
        assert owner.get(path + "/export/pdf").content.startswith(b"%PDF")
        assert owner.post(path + "/evaluate", headers=headers).json()["benchmark"]["expected_support_found"]
        assert owner.delete(path, headers=headers).status_code == 204
        assert owner.get(path).status_code == 404

