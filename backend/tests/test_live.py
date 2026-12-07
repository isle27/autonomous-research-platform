"""Opt-in test against a running, isolated Axiom deployment."""
import os
import time
from uuid import uuid4

import httpx
import pytest


@pytest.mark.skipif(not os.getenv("AXIOM_LIVE_API_URL"), reason="Requires a running API, worker, Neon and a usable OpenRouter free model")
def test_live_research_workflow():
    base = os.environ["AXIOM_LIVE_API_URL"]
    origin = os.getenv("AXIOM_LIVE_ORIGIN", "http://localhost:5173")
    public_url = os.getenv("AXIOM_LIVE_SOURCE_URL", "https://docs.python.org/3/tutorial/venv.html")
    discovery = os.getenv("AXIOM_LIVE_DISCOVERY") == "1"
    resume_on_rate_limit = os.getenv("AXIOM_LIVE_RESUME_ON_RATE_LIMIT") == "1"
    timeout = time.monotonic() + float(os.getenv("AXIOM_LIVE_WAIT_SECONDS", "1800"))
    with httpx.Client(base_url=base, headers={"Origin": origin}, timeout=20) as client:
        result = client.post("/auth/register", json={"email": f"{uuid4().hex}@example.org",
                                                      "password": uuid4().hex})
        assert result.status_code == 201
        result = client.post("/projects", json={
            "topic": ("How does the Python programming language approach readability?" if discovery else
                      "How does Python's venv module create and activate a virtual environment?"),
            "scope": ("Summarize the design philosophy with citations from discovered web sources." if discovery else
                      "Summarize the official tutorial's shell commands and environment isolation."),
            "urls": [] if discovery else [public_url], "web_search": discovery,
            "model": os.getenv("AXIOM_LIVE_MODEL", "default"),
        })
        assert result.status_code == 201
        path = "/projects/" + result.json()["id"]

        def await_status(expected):
            nonlocal resume_on_rate_limit
            while time.monotonic() < timeout:
                response = client.get(path)
                response.raise_for_status()
                project = response.json()
                if project["status"] == expected:
                    return project
                if project["status"] == "paused":
                    reason = next((event["data"]["reason"] for event in reversed(project["events"])
                                   if event["kind"] == "inference_paused"), "Research paused")
                    if resume_on_rate_limit and "rate limit" in reason and timeout - time.monotonic() > 65:
                        resume_on_rate_limit = False
                        time.sleep(65)
                        assert client.post(path + "/actions", json={"action": "resume"}).status_code == 200
                        continue
                    pytest.fail(reason)
                assert project["status"] not in {"cancelled", "rejected", "failed", "paused"}, project["events"][-8:]
                time.sleep(3)
            pytest.fail(f"Worker did not reach {expected}")

        try:
            project = await_status("awaiting_approval")
            assert not project["artifacts"].get("sources")
            approval = {"action": "approve"}
            if discovery:
                approval["plan"] = {**project["artifacts"]["plan"], "queries": ["Python (programming language)"]}
            assert client.post(path + "/actions", json=approval).status_code == 200
            project = await_status("completed")
            report = project["artifacts"]["report"]
            assert not report["fixture"]
            assert report["findings"]
            by_id = {item["id"]: item for item in report["references"]}
            assert all(claim["quote"] in by_id[claim["source_id"]]["excerpt"] for claim in report["findings"])
            assert any(event["kind"] == "model_completed" and event["data"].get("provider") == "OpenRouter"
                       for event in project["events"])
            assert any(event["kind"] == "tool_completed" for event in project["events"])
            if discovery:
                assert any(event["kind"] == "tool_completed" and event["data"].get("name") == "keenable.search"
                           for event in project["events"])
            assert client.get(path + "/export/pdf").content.startswith(b"%PDF")
        finally:
            client.delete(path)

