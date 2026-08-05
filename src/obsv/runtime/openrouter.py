from __future__ import annotations

import json
import time
from typing import Any

import httpx

from obsv.core.errors import ProviderError
from obsv.runtime.types import ChatResult

ADAPTER_NAME = "openrouter"
ADAPTER_VERSION = "openrouter-adapter/0.1.0"

RETRYABLE_STATUS = {408, 409, 429, 500, 502, 503, 504}


def build_payload(
    messages: list[dict[str, str]], config: dict[str, Any], *, stream: bool | None = None
) -> dict[str, Any]:
    """Traduz a config canonica para o corpo da requisicao do OpenRouter."""
    sampling = {k: v for k, v in (config.get("sampling") or {}).items() if v is not None}
    reasoning = {k: v for k, v in (config.get("reasoning") or {}).items() if v is not None}
    routing = {k: v for k, v in (config.get("routing") or {}).items() if v is not None}
    limits = config.get("limits") or {}

    payload: dict[str, Any] = {
        "model": config["model"],
        "messages": messages,
        # Sem isso o OpenRouter nao devolve custo, e custo por acerto e metade
        # do valor do observatorio.
        "usage": {"include": True},
    }
    payload.update(sampling)
    if limits.get("max_completion_tokens"):
        payload["max_tokens"] = limits["max_completion_tokens"]
    if reasoning:
        payload["reasoning"] = reasoning
    if routing:
        provider: dict[str, Any] = {}
        for src, dst in (
            ("order", "order"),
            ("only", "only"),
            ("ignore", "ignore"),
            ("allow_fallbacks", "allow_fallbacks"),
            ("sort", "sort"),
            ("require_parameters", "require_parameters"),
            ("quantizations", "quantizations"),
            ("data_collection", "data_collection"),
            ("zdr", "zdr"),
        ):
            if src in routing:
                provider[dst] = routing[src]
        if provider:
            payload["provider"] = provider
    if config.get("extra_body"):
        payload.update(config["extra_body"])
    if stream is not None:
        payload["stream"] = stream
    return payload


def _usage_fields(usage: dict[str, Any]) -> dict[str, Any]:
    ctd = usage.get("completion_tokens_details") or {}
    ptd = usage.get("prompt_tokens_details") or {}
    cost = usage.get("cost")
    if cost is None:
        cost = (usage.get("cost_details") or {}).get("upstream_inference_cost")
    return {
        "input_tokens": usage.get("prompt_tokens"),
        "output_tokens": usage.get("completion_tokens"),
        "reasoning_tokens": ctd.get("reasoning_tokens"),
        "cache_read_tokens": ptd.get("cached_tokens"),
        "cache_write_tokens": ptd.get("cache_write_tokens"),
        "cost_usd": float(cost) if cost is not None else None,
    }


class OpenRouterAdapter:
    """Adapter de texto do OpenRouter.

    Mantido burro de proposito: ele executa e mede, nunca julga. Nenhuma metrica
    entra aqui.
    """

    name = ADAPTER_NAME
    version = ADAPTER_VERSION

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://openrouter.ai/api/v1",
        timeout: float = 600.0,
        max_retries: int = 4,
        referer: str = "https://github.com/local/ia-analizer",
        app_title: str = "obsv",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_key:
            raise ProviderError("chave de API ausente", kind="missing_api_key")
        self.base_url = base_url.rstrip("/")
        self.max_retries = max_retries
        self._own_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(timeout, connect=30.0),
            headers={
                "Authorization": f"Bearer {api_key}",
                "HTTP-Referer": referer,
                "X-Title": app_title,
                "Content-Type": "application/json",
            },
        )

    async def aclose(self) -> None:
        if self._own_client:
            await self._client.aclose()

    async def complete(self, messages: list[dict[str, str]], config: dict[str, Any]) -> ChatResult:
        stream = bool(config.get("stream"))
        attempt = 0
        last_error: Exception | None = None

        while attempt <= self.max_retries:
            try:
                if stream:
                    result = await self._complete_stream(messages, config)
                else:
                    result = await self._complete_once(messages, config)
                result.retries = attempt
                return result
            except ProviderError as exc:
                last_error = exc
                if exc.status not in RETRYABLE_STATUS and exc.kind != "network_error":
                    raise
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = ProviderError(str(exc), kind="network_error")

            attempt += 1
            if attempt > self.max_retries:
                break
            await self._sleep_backoff(attempt, last_error)

        assert last_error is not None
        raise last_error

    @staticmethod
    async def _sleep_backoff(attempt: int, error: Exception | None) -> None:
        import asyncio

        delay = min(2.0**attempt, 30.0)
        retry_after = getattr(error, "retry_after", None)
        if retry_after:
            delay = max(delay, float(retry_after))
        await asyncio.sleep(delay)

    def _check_response(self, response: httpx.Response) -> None:
        if response.status_code == 200:
            return
        retry_after = response.headers.get("retry-after")
        try:
            detail = response.json().get("error", {}).get("message", response.text[:400])
        except Exception:
            detail = response.text[:400]
        err = ProviderError(
            f"HTTP {response.status_code}: {detail}",
            kind="http_error",
            status=response.status_code,
        )
        if retry_after:
            err.retry_after = float(retry_after)  # type: ignore[attr-defined]
        raise err

    async def _complete_once(
        self, messages: list[dict[str, str]], config: dict[str, Any]
    ) -> ChatResult:
        payload = build_payload(messages, config, stream=False)
        started = time.perf_counter()
        response = await self._client.post(f"{self.base_url}/chat/completions", json=payload)
        elapsed_ms = (time.perf_counter() - started) * 1000
        self._check_response(response)

        body = response.json()
        if body.get("error"):
            raise ProviderError(
                str(body["error"].get("message", body["error"])), kind="upstream_error"
            )

        choices = body.get("choices") or []
        if not choices:
            raise ProviderError("resposta sem `choices`", kind="empty_response")
        message = choices[0].get("message") or {}

        return ChatResult(
            text=message.get("content") or "",
            reasoning=message.get("reasoning"),
            request_id=body.get("id"),
            served_model=body.get("model"),
            provider_name=body.get("provider"),
            finish_reason=choices[0].get("finish_reason"),
            latency_ms=elapsed_ms,
            raw_request=payload,
            raw_response=body,
            **_usage_fields(body.get("usage") or {}),
        )

    async def _complete_stream(
        self, messages: list[dict[str, str]], config: dict[str, Any]
    ) -> ChatResult:
        payload = build_payload(messages, config, stream=True)
        chunks: list[str] = []
        reasoning_chunks: list[str] = []
        usage: dict[str, Any] = {}
        meta: dict[str, Any] = {}
        finish_reason: str | None = None
        ttft_ms: float | None = None

        started = time.perf_counter()
        async with self._client.stream(
            "POST", f"{self.base_url}/chat/completions", json=payload
        ) as response:
            if response.status_code != 200:
                await response.aread()
                self._check_response(response)
            async for line in response.aiter_lines():
                if not line or not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    event = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if event.get("error"):
                    raise ProviderError(
                        str(event["error"].get("message", event["error"])),
                        kind="upstream_error",
                    )
                meta.setdefault("id", event.get("id"))
                if event.get("model"):
                    meta["model"] = event["model"]
                if event.get("provider"):
                    meta["provider"] = event["provider"]
                if event.get("usage"):
                    usage = event["usage"]
                for choice in event.get("choices") or []:
                    delta = choice.get("delta") or {}
                    content = delta.get("content")
                    if content:
                        if ttft_ms is None:
                            ttft_ms = (time.perf_counter() - started) * 1000
                        chunks.append(content)
                    if delta.get("reasoning"):
                        reasoning_chunks.append(delta["reasoning"])
                    if choice.get("finish_reason"):
                        finish_reason = choice["finish_reason"]

        elapsed_ms = (time.perf_counter() - started) * 1000
        return ChatResult(
            text="".join(chunks),
            reasoning="".join(reasoning_chunks) or None,
            request_id=meta.get("id"),
            served_model=meta.get("model"),
            provider_name=meta.get("provider"),
            finish_reason=finish_reason,
            latency_ms=elapsed_ms,
            ttft_ms=ttft_ms,
            raw_request=payload,
            raw_response={"streamed": True, "usage": usage, **meta},
            **_usage_fields(usage),
        )
