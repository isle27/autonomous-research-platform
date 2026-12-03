import json
from types import SimpleNamespace

import httpx
import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from axiom.contracts import Plan
from pydantic import SecretStr

from axiom import openrouter
from axiom.workflow import Runtime, build_graph


MODEL = "vendor/example:free"


def config():
    return SimpleNamespace(openrouter_api_key=SecretStr("testing"), openrouter_timeout_seconds=90)


@pytest.mark.parametrize("mandatory", [False, True])
def test_openrouter_stream_enforces_zero_price_and_reassembles_json(monkeypatch, mandatory):
    original_client = httpx.Client
    measurements = []
    reserved = []

    def respond(request):
        body = json.loads(request.content)
        assert request.url == openrouter.BASE + "/chat/completions"
        assert body["model"] == MODEL and "models" not in body
        assert body["stream"] is True
        assert body["provider"]["allow_fallbacks"] is False
        assert body["provider"]["max_price"] == {"prompt": 0, "completion": 0, "request": 0}
        assert body["max_tokens"] == 160
        assert body["reasoning"] == ({"exclude": True} if mandatory else {"exclude": True, "effort": "none"})
        payload = '{"scope":"Scope","questions":["Question"],"queries":["Query"]}'
        stream = [
            {"model": MODEL, "choices": [{"delta": {"content": payload[:15]}}]},
            {"model": MODEL, "choices": [{"delta": {"content": payload[15:]}, "finish_reason": "stop"}]},
            {"usage": {"prompt_tokens": 50, "completion_tokens": 20, "cost": 0}, "choices": []},
        ]
        return httpx.Response(200, text="".join(f"data: {json.dumps(item)}\n\n" for item in stream) + "data: [DONE]\n\n")

    monkeypatch.setattr(openrouter, "_catalog", lambda *_: {MODEL: {
        "pricing": {"prompt": "0", "completion": "0"},
        "supported_parameters": ["max_tokens", "response_format", "reasoning"],
        "reasoning": {"mandatory": mandatory, "supported_efforts": ["none"]},
    }})
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original_client(
        **kwargs, transport=httpx.MockTransport(respond)))
    plan, metrics = openrouter.generate(config(), MODEL, Plan, "Plan", "Question", 160, 0, 8192,
                                        lambda: reserved.append(True), lambda **data: measurements.append(data))
    assert plan["queries"] == ["Query"]
    assert metrics["provider"] == "OpenRouter" and metrics["input_tokens"] == 50
    assert len(measurements) == len(reserved) == 1


@pytest.mark.parametrize("model, price", [("vendor/example", "0"), (MODEL, "0.001")])
def test_paid_candidates_never_reserve_or_send(monkeypatch, model, price):
    monkeypatch.setattr(openrouter, "_catalog", lambda *_: {
        model: {"pricing": {"prompt": "0", "completion": price}, "supported_parameters": ["max_tokens", "response_format"]},
    })
    monkeypatch.setattr(httpx, "Client", lambda **_: pytest.fail("Paid model attempted network inference"))
    with pytest.raises(openrouter.InferencePaused):
        openrouter.generate(config(), model, Plan, "Plan", "Question", 10, 0, 8192,
                            lambda: pytest.fail("Paid model attempted reservation"), lambda **_: None)


def test_openrouter_rate_limits_preserve_resume_message(monkeypatch):
    original_client = httpx.Client
    monkeypatch.setattr(openrouter, "approved_model", lambda *_: set())
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original_client(
        **kwargs, transport=httpx.MockTransport(lambda _: httpx.Response(429, headers={"Retry-After": "90"}))))
    with pytest.raises(openrouter.InferencePaused, match="free quota") as caught:
        openrouter.generate(config(), MODEL, Plan, "Plan", "Question", 10, 0, 8192, lambda: None, lambda **_: None)
    assert caught.value.retry_after == 90


def test_analysis_read_timeout_resumes_without_replanning_or_fetching():
    starts = []
    runtime = Runtime(record=lambda kind, **data: starts.append(data["agent"]) if kind == "agent_started" else None)
    generate = runtime.generate
    failed = False

    def fail_first_analysis(stage, *args):
        nonlocal failed
        if stage == "analysis" and not failed:
            failed = True
            raise httpx.ReadTimeout("simulated idle stream")
        return generate(stage, *args)

    runtime.generate = fail_first_analysis
    graph = build_graph(InMemorySaver(), runtime)
    config = {"configurable": {"thread_id": "analysis-timeout"}}
    first = graph.invoke({"topic": "Fixture", "scope": "", "fixture": True, "depth": "quick",
                          "urls": [], "web_search": False}, config)
    with pytest.raises(httpx.ReadTimeout):
        graph.invoke(Command(resume={"approved": True, "plan": first["plan"]}), config)
    assert graph.get_state(config).next == ("analysis",)
    result = graph.invoke(None, config)
    assert starts == ["planning", "research", "analysis", "analysis", "verification", "report"]
    assert len(result["report"]["findings"]) == 2


def test_empty_planning_response_produces_editable_draft_before_discovery(monkeypatch):
    trace = []
    runtime = Runtime(record=lambda kind, **data: trace.append((kind, data)))
    monkeypatch.setattr(runtime, "generate", lambda *_: Plan.model_validate_json(""))
    graph = build_graph(InMemorySaver(), runtime)
    config = {"configurable": {"thread_id": "empty-plan"}}
    objective = "How do archive rooms measure energy use?"
    result = graph.invoke({"topic": objective, "scope": "Meter readings", "depth": "quick",
                           "urls": [], "web_search": True}, config)
    assert result["plan"] == {"scope": "Meter readings", "questions": [objective], "queries": [objective]}
    assert graph.get_state(config).next == ("approval",)
    assert any(kind == "model_fallback" and data["name"] == "plan" for kind, data in trace)
    assert "sources" not in result


def test_post_retrieval_timeout_uses_labeled_verbatim_recovery(monkeypatch):
    from axiom import tools

    passage = "A field trial recorded 42 leaf samples at the observatory. All samples were archived after review."
    monkeypatch.setattr(tools, "retrieve", lambda url: (
        url, {"title": "Field trial", "text": passage, "author": "", "published": None},
    ))
    called = []
    runtime = Runtime()

    def generate(stage, *_args):
        called.append(stage)
        if stage == "plan":
            return {"scope": "Field trial", "questions": ["Field trial sample count"], "queries": ["Field trial"]}
        raise httpx.ReadTimeout("simulated")

    runtime.generate = generate
    graph = build_graph(InMemorySaver(), runtime)
    config = {"configurable": {"thread_id": "extractive-recovery"}}
    initial = graph.invoke({"topic": "Field trial sample count", "scope": "", "depth": "quick",
                            "urls": ["https://example.org/trial"], "web_search": False}, config)
    result = graph.invoke(Command(resume={"approved": True, "plan": initial["plan"]}), config)
    assert called == ["plan", "analysis"]
    report = result["report"]
    assert "Analysis used deterministic recovery" in " ".join(report["limitations"])
    assert "semantic verification was unavailable" in report["findings"][0]["reason"]
    assert report["findings"][0]["statement"] == report["findings"][0]["quote"]
    assert report["findings"][0]["quote"] in passage

