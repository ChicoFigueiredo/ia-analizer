"""Teste de contrato do adapter: garante que falamos o dialeto do OpenRouter."""

import httpx
import pytest
import respx

from obsv.core.errors import ProviderError
from obsv.runtime.openrouter import OpenRouterAdapter, build_payload

BASE = "https://api.test/v1"

CONFIG = {
    "model": "vendor/modelo",
    "sampling": {"temperature": 0.2, "seed": 7, "top_p": None},
    "reasoning": {"effort": "high"},
    "limits": {"max_completion_tokens": 900},
    "routing": {"order": ["provider-a"], "allow_fallbacks": False},
    "stream": False,
    "extra_body": {},
}

RESPONSE = {
    "id": "gen-123",
    "model": "vendor/modelo",
    "provider": "ProviderA",
    "choices": [{"message": {"content": "oi", "reasoning": "pensei"}, "finish_reason": "stop"}],
    "usage": {
        "prompt_tokens": 30,
        "completion_tokens": 12,
        "cost": 0.00042,
        "completion_tokens_details": {"reasoning_tokens": 5},
        "prompt_tokens_details": {"cached_tokens": 8},
    },
}


def test_payload_traduz_a_configuracao():
    payload = build_payload([{"role": "user", "content": "oi"}], CONFIG, stream=False)
    assert payload["model"] == "vendor/modelo"
    assert payload["temperature"] == 0.2
    assert payload["seed"] == 7
    assert "top_p" not in payload, "parametro nulo nao deve ir para o provider"
    assert payload["max_tokens"] == 900
    assert payload["reasoning"] == {"effort": "high"}
    assert payload["provider"] == {"order": ["provider-a"], "allow_fallbacks": False}
    # Sem isso o OpenRouter nao devolve custo.
    assert payload["usage"] == {"include": True}


@respx.mock
async def test_resposta_normaliza_telemetria():
    respx.post(f"{BASE}/chat/completions").mock(return_value=httpx.Response(200, json=RESPONSE))
    adapter = OpenRouterAdapter("k", base_url=BASE)
    result = await adapter.complete([{"role": "user", "content": "oi"}], CONFIG)
    await adapter.aclose()

    assert result.text == "oi"
    assert result.reasoning == "pensei"
    assert result.request_id == "gen-123"
    assert result.served_model == "vendor/modelo"
    assert result.provider_name == "ProviderA"
    assert result.input_tokens == 30
    assert result.output_tokens == 12
    assert result.reasoning_tokens == 5
    assert result.cache_read_tokens == 8
    assert result.cost_usd == pytest.approx(0.00042)
    assert result.latency_ms > 0


@respx.mock
async def test_erro_429_e_tentado_de_novo(monkeypatch):
    monkeypatch.setattr(
        OpenRouterAdapter,
        "_sleep_backoff",
        staticmethod(lambda *a, **k: __import__("asyncio").sleep(0)),
    )
    route = respx.post(f"{BASE}/chat/completions").mock(
        side_effect=[
            httpx.Response(429, json={"error": {"message": "devagar"}}),
            httpx.Response(200, json=RESPONSE),
        ]
    )
    adapter = OpenRouterAdapter("k", base_url=BASE)
    result = await adapter.complete([{"role": "user", "content": "oi"}], CONFIG)
    await adapter.aclose()

    assert route.call_count == 2
    assert result.retries == 1


@respx.mock
async def test_erro_400_nao_e_tentado_de_novo(monkeypatch):
    monkeypatch.setattr(
        OpenRouterAdapter,
        "_sleep_backoff",
        staticmethod(lambda *a, **k: __import__("asyncio").sleep(0)),
    )
    route = respx.post(f"{BASE}/chat/completions").mock(
        return_value=httpx.Response(400, json={"error": {"message": "modelo invalido"}})
    )
    adapter = OpenRouterAdapter("k", base_url=BASE)
    with pytest.raises(ProviderError, match="modelo invalido"):
        await adapter.complete([{"role": "user", "content": "oi"}], CONFIG)
    await adapter.aclose()
    assert route.call_count == 1, "erro do cliente nao deve gastar retentativa"


@respx.mock
async def test_streaming_captura_ttft():
    chunks = [
        'data: {"id":"gen-9","model":"vendor/modelo","provider":"P",'
        '"choices":[{"delta":{"content":"ola"}}]}',
        'data: {"choices":[{"delta":{"content":" mundo"},"finish_reason":"stop"}]}',
        'data: {"usage":{"prompt_tokens":5,"completion_tokens":2,"cost":0.0001}}',
        "data: [DONE]",
    ]
    respx.post(f"{BASE}/chat/completions").mock(
        return_value=httpx.Response(200, text="\n\n".join(chunks) + "\n\n")
    )
    adapter = OpenRouterAdapter("k", base_url=BASE)
    result = await adapter.complete([{"role": "user", "content": "oi"}], {**CONFIG, "stream": True})
    await adapter.aclose()

    assert result.text == "ola mundo"
    assert result.ttft_ms is not None and result.ttft_ms > 0
    assert result.ttft_ms <= result.latency_ms
    assert result.cost_usd == pytest.approx(0.0001)
    assert result.finish_reason == "stop"


@respx.mock
async def test_erro_dentro_de_resposta_200():
    respx.post(f"{BASE}/chat/completions").mock(
        return_value=httpx.Response(200, json={"error": {"message": "sem creditos"}})
    )
    adapter = OpenRouterAdapter("k", base_url=BASE)
    with pytest.raises(ProviderError, match="sem creditos"):
        await adapter.complete([{"role": "user", "content": "oi"}], CONFIG)
    await adapter.aclose()
