from __future__ import annotations

from typing import Any

from obsv.agent.client import InternalAgent
from obsv.authoring.schema import (
    DeterministicMetric,
    HumanMetric,
    LlmJudgeMetric,
    TelemetryMetric,
)
from obsv.core.errors import ValidationFailed
from obsv.metrics.base import MeasureContext, MeasurementResult
from obsv.metrics.checks import resolve_check

JUDGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "score": {"type": "number"},
        "justification": {"type": "string"},
    },
    "required": ["score", "justification"],
    "additionalProperties": False,
}

JUDGE_SYSTEM = """Voce e um avaliador especialista e rigoroso.

Avalie UMA resposta segundo a rubrica abaixo e devolva apenas JSON.

Regras inegociaveis:
- Voce NAO sabe qual sistema produziu a resposta. Nao especule sobre isso e nao
  deixe suposicoes de autoria influenciarem a nota.
- Julgue exclusivamente pelos criterios da rubrica, nao pelo seu gosto pessoal.
- A nota deve ficar entre {scale_min} e {scale_max}.
- Use a escala inteira. Nota alta exige que a resposta atenda a rubrica de fato.
- Justifique em no maximo 3 frases, citando um trecho curto da resposta.

# RUBRICA
{rubric}
"""

JUDGE_USER = """# ENTRADA APRESENTADA AO SISTEMA
{conversation}

# RESPOSTA A AVALIAR
<<<RESPOSTA
{response}
RESPOSTA>>>

Devolva JSON com os campos `score` (numero entre {scale_min} e {scale_max}) e
`justification` (texto curto)."""


def _format_conversation(messages: list[dict[str, str]]) -> str:
    labels = {"system": "INSTRUCAO DE SISTEMA", "user": "USUARIO", "assistant": "ASSISTENTE"}
    return "\n\n".join(
        f"[{labels.get(m['role'], m['role'].upper())}]\n{m['content']}" for m in messages
    )


# ------------------------------------------------------------- telemetria


def measure_telemetry(ctx: MeasureContext) -> MeasurementResult:
    metric: TelemetryMetric = ctx.metric
    attempt = ctx.attempt
    field = metric.field_name

    if field == "total_tokens":
        value = (attempt.input_tokens or 0) + (attempt.output_tokens or 0)
    elif field == "success":
        value = 1.0 if attempt.status == "ok" else 0.0
    else:
        value = getattr(attempt, field, None)

    return MeasurementResult(
        metric_key=metric.key,
        measurer_type="telemetry",
        measurer_ref=f"attempt.{field}",
        value_raw=None if value is None else float(value),
        higher_is_better=metric.higher_is_better,
        evidence={"field": field, "request_id": attempt.request_id},
    )


# ---------------------------------------------------------- deterministica


def measure_deterministic(ctx: MeasureContext) -> MeasurementResult:
    metric: DeterministicMetric = ctx.metric
    try:
        fn = resolve_check(metric.check, ctx.suite.root)
        outcome = fn(ctx)
    except ValidationFailed as exc:
        return MeasurementResult(
            metric_key=metric.key,
            measurer_type="deterministic",
            measurer_ref=metric.check,
            higher_is_better=metric.higher_is_better,
            error=str(exc),
        )
    except Exception as exc:  # noqa: BLE001 - erro do check nao derruba a medicao inteira
        return MeasurementResult(
            metric_key=metric.key,
            measurer_type="deterministic",
            measurer_ref=metric.check,
            higher_is_better=metric.higher_is_better,
            error=f"{type(exc).__name__}: {exc}",
        )

    return MeasurementResult(
        metric_key=metric.key,
        measurer_type="deterministic",
        measurer_ref=metric.check,
        value_raw=float(outcome["value"]),
        passed=bool(outcome["passed"]),
        scale_min=metric.scale.min,
        scale_max=metric.scale.max,
        higher_is_better=metric.higher_is_better,
        justification=outcome.get("justification"),
        evidence=outcome.get("evidence") or {},
    )


# ------------------------------------------------------------- llm judge


async def measure_judge(
    ctx: MeasureContext, agent: InternalAgent, *, judge_model: str
) -> MeasurementResult:
    metric: LlmJudgeMetric = ctx.metric
    rubric = ctx.suite.rubrics.get(metric.key, "")
    messages = ctx.case.as_messages(
        default_system=ctx.attempt.execution_configuration.system_prompt_text
    )

    system = JUDGE_SYSTEM.format(
        rubric=rubric, scale_min=metric.scale.min, scale_max=metric.scale.max
    )
    user = JUDGE_USER.format(
        conversation=_format_conversation(messages),
        response=ctx.text,
        scale_min=metric.scale.min,
        scale_max=metric.scale.max,
    )

    result = await agent.structured(
        system=system,
        user=user,
        schema=JUDGE_SCHEMA,
        model=judge_model,
        temperature=metric.temperature,
        schema_name="avaliacao",
    )

    base = MeasurementResult(
        metric_key=metric.key,
        measurer_type="judge",
        measurer_ref=judge_model,
        scale_min=metric.scale.min,
        scale_max=metric.scale.max,
        higher_is_better=metric.higher_is_better,
        cost_usd=result.cost_usd,
    )
    if not result.ok:
        base.error = result.error
        base.evidence = {"raw_text": result.text[:1000]}
        return base

    try:
        score = float(result.data["score"])
    except (KeyError, TypeError, ValueError):
        base.error = f"juiz nao devolveu `score` numerico: {result.data!r}"
        return base

    clamped = min(max(score, metric.scale.min), metric.scale.max)
    base.value_raw = clamped
    base.justification = str(result.data.get("justification") or "")[:4000]
    base.evidence = {
        "judge_request_id": result.request_id,
        "judge_model": result.model,
        "score_reported": score,
        "clamped": clamped != score,
    }
    return base


# ---------------------------------------------------------------- humana


def human_placeholder(ctx: MeasureContext) -> MeasurementResult:
    metric: HumanMetric = ctx.metric
    return MeasurementResult(
        metric_key=metric.key,
        measurer_type="human",
        measurer_ref="pending",
        scale_min=metric.scale.min,
        scale_max=metric.scale.max,
        higher_is_better=metric.higher_is_better,
    )
