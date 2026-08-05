from __future__ import annotations

from pathlib import Path

import pytest

from obsv.core.settings import get_settings
from obsv.db.session import create_all, get_engine
from obsv.runtime.types import ChatResult

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_SUITE = REPO_ROOT / "benchmarks" / "exemplo-ptbr"
EXAMPLE_TARGETS = EXAMPLE_SUITE / "targets.yaml"
EXAMPLE_PROFILE = REPO_ROOT / "benchmarks" / "profiles" / "conversa-aluno.yaml"
FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("OBSV_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("OBSV_DB_URL", f"sqlite+pysqlite:///{tmp_path}/data/test.sqlite")
    monkeypatch.setenv("OPENROUTER_API_KEY", "k-candidato")
    monkeypatch.setenv("OBSV_AGENT_API_KEY", "k-agente")
    monkeypatch.setenv("OBSV_BASE_URL", "https://api.test/v1")
    monkeypatch.setenv("OBSV_JUDGE_MODEL", "test/juiz-1")
    monkeypatch.setenv("OBSV_CONCURRENCY", "2")
    get_settings.cache_clear()
    resolved = get_settings()
    resolved.ensure_dirs()
    yield resolved
    get_settings.cache_clear()


@pytest.fixture
def engine(settings):
    eng = get_engine(settings)
    create_all(eng)
    return eng


class FakeAdapter:
    """Adapter de mentira: nenhuma chamada de rede nos testes."""

    name = "fake"
    version = "fake/1.0"

    def __init__(
        self,
        *,
        text: str = "resposta padrao",
        fail_cases: set[str] | None = None,
        cost: float = 0.001,
    ):
        self.text = text
        self.fail_cases = fail_cases or set()
        self.cost = cost
        self.calls: list[tuple[list[dict], dict]] = []
        self.closed = False

    async def complete(self, messages, config) -> ChatResult:
        self.calls.append((messages, config))
        user_text = " ".join(m["content"] for m in messages if m["role"] == "user")
        for marker in self.fail_cases:
            if marker in user_text:
                from obsv.core.errors import ProviderError

                raise ProviderError("falha simulada", kind="simulated")
        return ChatResult(
            text=self.text,
            request_id=f"req-{len(self.calls)}",
            served_model=config["model"],
            provider_name="FakeProvider",
            finish_reason="stop",
            input_tokens=100,
            output_tokens=50,
            cost_usd=self.cost,
            latency_ms=120.0,
            raw_request={"model": config["model"]},
            raw_response={"fake": True},
        )

    async def aclose(self) -> None:
        self.closed = True


class FakeAgent:
    """Agente de mentira que devolve uma nota fixa e registra os prompts."""

    def __init__(self, score: float = 3.0, *, cost: float = 0.0002, fail: bool = False):
        self.score = score
        self.cost = cost
        self.fail = fail
        self.prompts: list[dict] = []
        self.total_cost_usd = 0.0

    async def structured(
        self,
        *,
        system,
        user,
        schema,
        model=None,
        temperature=0.0,
        schema_name="resposta",
        max_tokens=2048,
    ):
        from obsv.agent.client import AgentResult

        self.prompts.append({"system": system, "user": user, "model": model})
        self.total_cost_usd += self.cost
        if self.fail:
            return AgentResult(
                data={},
                text="nao e json",
                model=model or "fake",
                cost_usd=self.cost,
                error="resposta do agente nao contem JSON",
            )
        return AgentResult(
            data={"score": self.score, "justification": "justificativa de teste"},
            text="{}",
            model=model or "fake",
            request_id="judge-1",
            cost_usd=self.cost,
        )

    async def aclose(self) -> None:
        pass
