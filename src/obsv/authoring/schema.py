"""Schemas de autoria.

A suite e um arquivo, nao uma linha de banco. Todo erro de forma tem que
estourar aqui, antes de gastar um centavo com modelo.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SLUG = r"^[a-z0-9][a-z0-9._-]*$"

# Campos de telemetria que podem virar metrica, e para onde aponta o "melhor".
TELEMETRY_FIELDS: dict[str, bool] = {
    "cost_usd": False,
    "latency_ms": False,
    "ttft_ms": False,
    "input_tokens": False,
    "output_tokens": False,
    "reasoning_tokens": False,
    "total_tokens": False,
    "retries": False,
    "success": True,
}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Scale(Strict):
    min: float = 0.0
    max: float = 1.0

    @model_validator(mode="after")
    def _check(self) -> Scale:
        if self.max <= self.min:
            raise ValueError("scale.max precisa ser maior que scale.min")
        return self


class _MetricBase(Strict):
    key: str = Field(pattern=SLUG)
    label: str | None = None
    higher_is_better: bool = True


class TelemetryMetric(_MetricBase):
    type: Literal["telemetry"] = "telemetry"
    field_name: str = Field(alias="field")

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    @field_validator("field_name")
    @classmethod
    def _known(cls, v: str) -> str:
        if v not in TELEMETRY_FIELDS:
            raise ValueError(
                f"campo de telemetria desconhecido: {v!r}. "
                f"Disponiveis: {', '.join(sorted(TELEMETRY_FIELDS))}"
            )
        return v

    @model_validator(mode="after")
    def _default_direction(self) -> TelemetryMetric:
        if "higher_is_better" not in self.model_fields_set:
            object.__setattr__(self, "higher_is_better", TELEMETRY_FIELDS[self.field_name])
        return self


class DeterministicMetric(_MetricBase):
    type: Literal["deterministic"] = "deterministic"
    check: str
    args: dict[str, Any] = Field(default_factory=dict)
    scale: Scale = Field(default_factory=Scale)


class LlmJudgeMetric(_MetricBase):
    type: Literal["llm_judge"] = "llm_judge"
    rubric: str
    scale: Scale
    judges: int = Field(default=1, ge=1, le=5)
    models: list[str] = Field(default_factory=list)
    temperature: float = 0.0

    @model_validator(mode="after")
    def _judges_vs_models(self) -> LlmJudgeMetric:
        if self.models and len(self.models) != self.judges:
            raise ValueError(
                "quando `models` e informado, precisa ter exatamente `judges` entradas"
            )
        if self.judges > 1 and not self.models:
            # Rodar o mesmo juiz N vezes a temperatura 0 nao mede nada: da a
            # mesma nota N vezes e finge que houve concordancia.
            raise ValueError(
                "judges > 1 exige `models` com um modelo distinto por juiz - "
                "repetir o mesmo juiz nao produz diversidade de avaliacao"
            )
        return self


class HumanMetric(_MetricBase):
    type: Literal["human"] = "human"
    rubric: str | None = None
    scale: Scale


MetricSpec = Annotated[
    TelemetryMetric | DeterministicMetric | LlmJudgeMetric | HumanMetric,
    Field(discriminator="type"),
]


class Message(Strict):
    role: Literal["system", "user", "assistant"]
    content: str


class CaseSpec(Strict):
    key: str = Field(pattern=SLUG)
    tags: list[str] = Field(default_factory=list)
    description: str | None = None
    prompt: str | None = None
    messages: list[Message] = Field(default_factory=list)
    system: str | None = None
    expect: dict[str, Any] = Field(default_factory=dict)
    metrics: list[str] | None = None

    @model_validator(mode="after")
    def _needs_input(self) -> CaseSpec:
        if not self.prompt and not self.messages:
            raise ValueError(f"caso {self.key!r}: informe `prompt` ou `messages`")
        if self.prompt and self.messages:
            raise ValueError(f"caso {self.key!r}: use `prompt` OU `messages`, nao os dois")
        return self

    def as_messages(self, default_system: str | None = None) -> list[dict[str, str]]:
        out: list[dict[str, str]] = []
        system = self.system or default_system
        if system:
            out.append({"role": "system", "content": system})
        if self.prompt:
            out.append({"role": "user", "content": self.prompt})
        else:
            out.extend(m.model_dump() for m in self.messages)
        return out


class SuiteDefaults(Strict):
    repeats: int = Field(default=1, ge=1, le=50)
    system_prompt: str | None = None
    metrics: list[str] | None = None


class SuiteSpec(Strict):
    suite: str = Field(pattern=SLUG)
    name: str
    version: int = Field(ge=1)
    description: str | None = None
    defaults: SuiteDefaults = Field(default_factory=SuiteDefaults)
    metrics: list[MetricSpec]
    cases: list[str] = Field(default_factory=lambda: ["cases/*.yaml"])

    @model_validator(mode="after")
    def _unique_metric_keys(self) -> SuiteSpec:
        keys = [m.key for m in self.metrics]
        dupes = {k for k in keys if keys.count(k) > 1}
        if dupes:
            raise ValueError(f"chaves de metrica duplicadas: {sorted(dupes)}")
        if not keys:
            raise ValueError("a suite precisa de pelo menos uma metrica")
        return self


# ------------------------------------------------------------------ alvos


class Sampling(Strict):
    temperature: float | None = None
    top_p: float | None = None
    top_k: int | None = None
    frequency_penalty: float | None = None
    presence_penalty: float | None = None
    repetition_penalty: float | None = None
    seed: int | None = None
    stop: list[str] | None = None


class Reasoning(Strict):
    enabled: bool | None = None
    effort: Literal["minimal", "low", "medium", "high", "xhigh", "max"] | None = None
    max_tokens: int | None = None
    exclude: bool | None = None


class Limits(Strict):
    max_completion_tokens: int | None = None
    timeout_seconds: float | None = None


class Routing(Strict):
    order: list[str] | None = None
    only: list[str] | None = None
    ignore: list[str] | None = None
    allow_fallbacks: bool | None = None
    sort: Literal["price", "throughput", "latency"] | None = None
    require_parameters: bool | None = None
    quantizations: list[str] | None = None
    data_collection: Literal["allow", "deny"] | None = None
    zdr: bool | None = None


class TargetSpec(Strict):
    label: str = Field(pattern=SLUG)
    model: str
    adapter: Literal["openrouter"] = "openrouter"
    modality: Literal["text"] = "text"
    system_prompt: str | None = None
    system_prompt_text: str | None = None
    sampling: Sampling = Field(default_factory=Sampling)
    reasoning: Reasoning = Field(default_factory=Reasoning)
    limits: Limits = Field(default_factory=Limits)
    routing: Routing = Field(default_factory=Routing)
    stream: bool = False
    extra_body: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _one_system_source(self) -> TargetSpec:
        if self.system_prompt and self.system_prompt_text:
            raise ValueError(
                f"alvo {self.label!r}: use `system_prompt` (arquivo) OU `system_prompt_text`"
            )
        return self


class TargetsSpec(Strict):
    targets: list[TargetSpec]

    @model_validator(mode="after")
    def _unique_labels(self) -> TargetsSpec:
        labels = [t.label for t in self.targets]
        dupes = {x for x in labels if labels.count(x) > 1}
        if dupes:
            raise ValueError(f"labels de alvo duplicados: {sorted(dupes)}")
        if not labels:
            raise ValueError("informe pelo menos um alvo")
        return self


# ----------------------------------------------------------------- perfis


class ProfileSpec(Strict):
    profile: str = Field(pattern=SLUG)
    name: str
    version: int = Field(ge=1)
    description: str | None = None
    weights: dict[str, float]

    @model_validator(mode="after")
    def _weights_ok(self) -> ProfileSpec:
        if not self.weights:
            raise ValueError("perfil precisa de pelo menos um peso")
        if any(w < 0 for w in self.weights.values()):
            raise ValueError("pesos nao podem ser negativos")
        if sum(self.weights.values()) <= 0:
            raise ValueError("a soma dos pesos precisa ser maior que zero")
        return self
