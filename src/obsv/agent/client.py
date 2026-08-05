"""Agente interno do observatorio.

Roda com uma chave OpenRouter DEDICADA, separada da chave dos candidatos. Nao e
firula: e o que garante que o gasto do juiz nunca entre na telemetria de custo
do modelo avaliado, nem no painel de billing dos candidatos.

Por padrao usa DeepSeek V4 Flash numa versao pinada. O modelo e configuravel por
papel (juiz, relatorio), mas nunca aponta para um alias movel tipo `-latest`:
juiz que muda sozinho invalida comparacao historica.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from obsv.core.errors import ObsvError, ProviderError
from obsv.core.settings import Settings, get_settings
from obsv.runtime.openrouter import OpenRouterAdapter

_JSON_BLOCK = re.compile(r"\{.*\}", re.DOTALL)


class AgentUnavailable(ObsvError):
    """Chave dedicada do agente ausente."""


@dataclass
class AgentResult:
    data: dict[str, Any]
    text: str
    model: str
    request_id: str | None = None
    cost_usd: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    error: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.error is None


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        match = _JSON_BLOCK.search(text)
        if not match:
            raise ValueError("resposta do agente nao contem JSON") from None
        parsed = json.loads(match.group(0))
    if not isinstance(parsed, dict):
        raise ValueError("resposta do agente nao e um objeto JSON")
    return parsed


class InternalAgent:
    def __init__(
        self,
        api_key: str,
        *,
        settings: Settings | None = None,
        adapter: OpenRouterAdapter | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.adapter = adapter or OpenRouterAdapter(
            api_key,
            base_url=self.settings.base_url,
            timeout=self.settings.http_timeout,
            referer=self.settings.referer,
            app_title=f"{self.settings.app_title}-agent",
        )
        self.total_cost_usd = 0.0

    async def aclose(self) -> None:
        await self.adapter.aclose()

    async def structured(
        self,
        *,
        system: str,
        user: str,
        schema: dict[str, Any],
        model: str | None = None,
        temperature: float = 0.0,
        schema_name: str = "resposta",
        max_tokens: int = 2048,
    ) -> AgentResult:
        """Pede uma resposta JSON validada por schema."""
        model = model or self.settings.judge_model
        config = {
            "model": model,
            "sampling": {"temperature": temperature},
            "limits": {"max_completion_tokens": max_tokens},
            "reasoning": {},
            "routing": {},
            "stream": False,
            "extra_body": {
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {
                        "name": schema_name,
                        "strict": True,
                        "schema": schema,
                    },
                }
            },
        }
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]

        try:
            result = await self.adapter.complete(messages, config)
        except ProviderError as exc:
            return AgentResult(data={}, text="", model=model, error=f"{exc.kind}: {exc}")

        self.total_cost_usd += result.cost_usd or 0.0
        try:
            data = _extract_json(result.text)
        except ValueError as exc:
            return AgentResult(
                data={},
                text=result.text,
                model=result.served_model or model,
                request_id=result.request_id,
                cost_usd=result.cost_usd,
                error=str(exc),
                raw=result.raw_response,
            )

        return AgentResult(
            data=data,
            text=result.text,
            model=result.served_model or model,
            request_id=result.request_id,
            cost_usd=result.cost_usd,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            raw=result.raw_response,
        )


def build_agent(settings: Settings | None = None) -> InternalAgent:
    settings = settings or get_settings()
    if not settings.agent_api_key:
        raise AgentUnavailable(
            "OBSV_AGENT_API_KEY nao definida.\n"
            "Crie uma chave OpenRouter DEDICADA para o agente (juiz/relatorios) e coloque "
            "no .env. Ela precisa ser diferente da OPENROUTER_API_KEY para que o custo do "
            "juiz nao se misture ao custo dos modelos avaliados."
        )
    return InternalAgent(settings.agent_api_key, settings=settings)
