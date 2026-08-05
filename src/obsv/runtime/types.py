from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ChatResult:
    """O que uma execucao produziu, ja normalizado.

    `served_model` e `provider_name` sao gravados separados do modelo pedido de
    proposito: um gateway pode servir outra coisa, e comparar sem saber quem
    respondeu e comparar no escuro.
    """

    text: str
    reasoning: str | None = None
    request_id: str | None = None
    served_model: str | None = None
    provider_name: str | None = None
    finish_reason: str | None = None

    input_tokens: int | None = None
    output_tokens: int | None = None
    reasoning_tokens: int | None = None
    cache_read_tokens: int | None = None
    cache_write_tokens: int | None = None
    cost_usd: float | None = None

    latency_ms: float | None = None
    ttft_ms: float | None = None
    retries: int = 0

    raw_request: dict[str, Any] = field(default_factory=dict)
    raw_response: dict[str, Any] = field(default_factory=dict)

    @property
    def total_tokens(self) -> int | None:
        if self.input_tokens is None and self.output_tokens is None:
            return None
        return (self.input_tokens or 0) + (self.output_tokens or 0)


class ProviderAdapter(Protocol):
    name: str
    version: str

    async def complete(
        self, messages: list[dict[str, str]], config: dict[str, Any]
    ) -> ChatResult: ...

    async def aclose(self) -> None: ...
