import json

import httpx
import pytest

from axiom import tools
from axiom.config import Settings


@pytest.fixture
def search_config():
    return Settings(_env_file=None, keenable_api_key="test-key")


def install_transport(monkeypatch, handle):
    client = httpx.Client
    monkeypatch.setattr(tools.httpx, "Client",
                        lambda **kwargs: client(transport=httpx.MockTransport(handle), **kwargs))


def test_keenable_uses_server_credentials_and_publisher_urls(monkeypatch, search_config):
    def respond(request):
        assert request.method == "POST"
        assert str(request.url) == "https://api.keenable.ai/v1/search"
        assert request.headers["X-API-Key"] == "test-key"
        assert json.loads(request.content) == {"query": "test query", "max_results": 16, "disable_cards": True}
        return httpx.Response(200, json={"results": [{"url": "https://example.org/source"}]})

    install_transport(monkeypatch, respond)
    assert tools.search(search_config, "test query", 16) == ["https://example.org/source"]


@pytest.mark.parametrize(("status", "body", "message"), [
    (401, {}, "rejected the search credentials"),
    (402, {}, "allowance is exhausted"),
    (429, {}, "rate limiting"),
    (503, {}, "temporarily unavailable"),
    (200, {"results": "unexpected"}, "invalid response"),
    (200, {"results": []}, "returned no sources"),
    (200, {"results": [{"url": "http://127.0.0.1/"}]}, "no usable source URLs"),
])
def test_connectivity_reports_failure(monkeypatch, search_config, status, body, message):
    install_transport(monkeypatch, lambda _: httpx.Response(status, json=body))
    connected, reason = tools.search_connectivity(search_config)
    assert not connected
    assert message in reason
    assert "test-key" not in reason


def test_search_timeout_is_safe_to_report(monkeypatch, search_config):
    def timeout(request):
        raise httpx.ReadTimeout("test-key", request=request)

    install_transport(monkeypatch, timeout)
    with pytest.raises(tools.SearchUnavailable, match="timed out") as error:
        tools.search(search_config, "test query", 8)
    assert "test-key" not in str(error.value)
