import json
import time
from decimal import Decimal, InvalidOperation
from functools import lru_cache

import httpx

BASE = "https://openrouter.ai/api/v1"
PROVIDER = "OpenRouter"
INPUT_BYTES = 8192


class InferencePaused(Exception):
    """A retryable provider or quota condition; keep the current graph checkpoint."""

    def __init__(self, message, retry_after=None):
        super().__init__(message)
        self.retry_after = retry_after


class InferenceInputLimit(ValueError):
    pass


def configured_models(config):
    return {"default": config.openrouter_model, "alternative": config.openrouter_alternative_model}


def auth_headers(config):
    key = config.openrouter_api_key.get_secret_value().strip()
    if not key:
        raise InferencePaused("Add OPENROUTER_API_KEY on the backend, restart the services, and resume this run.")
    return {"Authorization": "Bearer " + key}


def check_response(status, headers=None):
    if status == 429:
        try:
            retry = min(86400, max(30, int((headers or {}).get("retry-after", 60))))
        except (TypeError, ValueError):
            retry = 60
        raise InferencePaused("OpenRouter's free quota or rate limit was reached. Resume when free inference is available.",
                              retry_after=retry)
    if status in {401, 403}:
        raise InferencePaused("OpenRouter rejected the backend API key or account access. Check the key before resuming.")
    if status == 402:
        raise InferencePaused("OpenRouter refused the free request. Check the account status before resuming.")
    if status >= 400:
        raise InferencePaused("The selected free OpenRouter model is temporarily unavailable. Resume when it is available.")


def is_zero(value):
    try:
        return Decimal(str(value)) == 0
    except (InvalidOperation, TypeError, ValueError):
        return False


@lru_cache(maxsize=1)
def _catalog(_interval):
    try:
        with httpx.Client(timeout=8, trust_env=False) as client:
            response = client.get(BASE + "/models")
            check_response(response.status_code, response.headers)
            return {item["id"]: item for item in response.json()["data"]}
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise InferencePaused("OpenRouter's model catalog could not be verified. Resume when it is reachable.") from exc


def approved_model(model):
    if not model.endswith(":free"):
        raise InferencePaused("Only explicitly free OpenRouter models are allowed.")
    item = _catalog(int(time.monotonic() // 300)).get(model, {})
    prices = item.get("pricing") or {}
    parameters = set(item.get("supported_parameters") or [])
    if ("prompt" not in prices or "completion" not in prices
            or any(not is_zero(value) for value in prices.values())
            or not {"max_tokens", "response_format"} <= parameters):
        raise InferencePaused("The configured model is unavailable as a verified free OpenRouter JSON model.")
    return parameters


def connectivity(config):
    try:
        headers = auth_headers(config)
        available = []
        for model in dict.fromkeys(configured_models(config).values()):
            try:
                approved_model(model)
            except InferencePaused:
                continue
            available.append(model)
        if not available:
            raise InferencePaused("No configured free OpenRouter JSON model is currently available.")
        with httpx.Client(timeout=5, trust_env=False) as client:
            response = client.get(BASE + "/key", headers=headers)
            check_response(response.status_code, response.headers)
        return True, None, available
    except InferencePaused as error:
        return False, str(error), []
    except httpx.HTTPError:
        return False, "OpenRouter is unreachable.", []


def generate(config, model, contract, system, prompt, limit, temperature, input_budget, reserve, progress):
    headers = auth_headers(config)
    parameters = approved_model(model)
    if len(system.encode()) + len(prompt.encode()) > min(INPUT_BYTES, input_budget):
        raise InferenceInputLimit("The research input exceeds the free inference input budget.")
    body = {
        "model": model, "stream": True, "stream_options": {"include_usage": True},
        "max_tokens": limit, "temperature": temperature,
        "response_format": {"type": "json_object"},
        "provider": {"allow_fallbacks": False, "require_parameters": True,
                     "max_price": {"prompt": 0, "completion": 0, "request": 0}},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
    }
    if "reasoning" in parameters:
        body["reasoning"] = {"exclude": True}
        reasoning = _catalog(int(time.monotonic() // 300)).get(model, {}).get("reasoning") or {}
        if reasoning.get("mandatory") is False and "none" in (reasoning.get("supported_efforts") or []):
            # Excluding reasoning only hides it. Disable it when supported so
            # it cannot consume the entire JSON completion budget.
            body["reasoning"]["effort"] = "none"
    reserve()
    started = time.monotonic()
    first_token = None
    finish_reason = None
    usage = {}
    chunks = []
    try:
        with httpx.Client(timeout=httpx.Timeout(min(45, config.openrouter_timeout_seconds), connect=8),
                          trust_env=False) as client:
            with client.stream("POST", BASE + "/chat/completions", headers=headers, json=body) as response:
                check_response(response.status_code, response.headers)
                done = False
                for line in response.iter_lines():
                    elapsed = time.monotonic() - started
                    if elapsed > config.openrouter_timeout_seconds:
                        raise InferencePaused("OpenRouter timed out. Your research checkpoint was preserved.")
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        done = True
                        break
                    item = json.loads(payload)
                    if item.get("error"):
                        code = item["error"].get("code")
                        check_response(int(code) if str(code).isdigit() else 503, response.headers)
                    reported = item.get("model")
                    if reported and reported not in {model, model.removesuffix(":free")}:
                        raise InferencePaused("OpenRouter returned an unexpected model. The response was discarded.")
                    usage = item.get("usage") or usage
                    for choice in item.get("choices", []):
                        finish_reason = choice.get("finish_reason") or finish_reason
                        if finish_reason == "error":
                            raise InferencePaused("OpenRouter ended the response early. Resume to retry the saved stage.")
                        content = choice.get("delta", {}).get("content")
                        if content:
                            chunks.append(content)
                            if first_token is None:
                                first_token = round(elapsed, 3)
                                progress(model=model, provider=PROVIDER, first_token_seconds=first_token,
                                         output_limit=limit, prompt_chars=len(prompt))
                if not done or not finish_reason:
                    raise InferencePaused("OpenRouter ended the response early. Resume to retry the saved stage.")
    except httpx.TimeoutException as exc:
        raise InferencePaused("OpenRouter timed out. Your research checkpoint was preserved.") from exc
    except (httpx.HTTPError, json.JSONDecodeError) as exc:
        raise InferencePaused("The OpenRouter connection was interrupted. Resume from the saved stage.") from exc
    cost = usage.get("cost")
    if cost is not None and not is_zero(cost):
        raise InferencePaused("OpenRouter returned unexpected nonzero usage cost. The response was discarded.")
    result = contract.model_validate_json("".join(chunks)).model_dump()
    return result, {
        "provider": PROVIDER, "model": model, "input_tokens": usage.get("prompt_tokens"),
        "output_tokens": usage.get("completion_tokens"), "finish_reason": finish_reason,
        "first_token_seconds": first_token, "output_limit": limit, "prompt_chars": len(prompt),
    }

