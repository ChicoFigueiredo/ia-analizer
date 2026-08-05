"""Medicao: transforma attempts em measurements.

Medir e separado de executar de proposito. Trocar uma rubrica e rodar
`obsv measure` de novo custa zero com o modelo candidato - as respostas ja
estao gravadas. As duas medicoes coexistem em batches diferentes, entao
comparar metodologia velha x nova e uma query.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from obsv.agent.client import AgentUnavailable, InternalAgent, build_agent
from obsv.authoring.loader import LoadedSuite
from obsv.authoring.schema import CaseSpec, LlmJudgeMetric
from obsv.core.errors import ObsvError
from obsv.core.hashing import manifest_hash
from obsv.core.settings import Settings, get_settings
from obsv.db.models import (
    Attempt,
    HumanReviewTask,
    Measurement,
    MeasurementBatch,
    Run,
)
from obsv.db.session import get_engine, get_sessionmaker, utcnow_iso
from obsv.metrics.base import MeasureContext, MeasurementResult
from obsv.metrics.measurers import (
    measure_deterministic,
    measure_judge,
    measure_telemetry,
)

KIND_BY_TYPE = {
    "telemetry": "telemetry",
    "deterministic": "deterministic",
    "llm_judge": "judge",
    "human": "human",
}


@dataclass
class MeasureReport:
    run_id: int
    measured: int = 0
    errors: list[str] = field(default_factory=list)
    cost_usd: float = 0.0
    human_tasks_created: int = 0
    batches: dict[str, int] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)


def _persist(session: Session, batch_id: int, attempt_id: int, res: MeasurementResult) -> None:
    session.add(
        Measurement(
            batch_id=batch_id,
            attempt_id=attempt_id,
            metric_key=res.metric_key,
            measurer_type=res.measurer_type,
            measurer_ref=res.measurer_ref,
            value_raw=res.value_raw,
            value_text=res.value_text,
            passed=res.passed,
            scale_min=res.scale_min,
            scale_max=res.scale_max,
            higher_is_better=res.higher_is_better,
            justification=res.justification,
            evidence_json=res.evidence,
            cost_usd=res.cost_usd,
            error=res.error,
            created_at=utcnow_iso(),
        )
    )


def _batch_methodology(loaded: LoadedSuite, metric_keys: list[str]) -> str:
    return manifest_hash({k: loaded.methodology_sha(k) for k in sorted(metric_keys)})


def _get_or_create_batch(
    session: Session,
    run_id: int,
    kind: str,
    methodology: str,
    *,
    force: bool,
    config: dict | None = None,
) -> tuple[MeasurementBatch, bool]:
    """Devolve (batch, criado_agora)."""
    if not force:
        existing = session.scalar(
            select(MeasurementBatch)
            .where(
                MeasurementBatch.run_id == run_id,
                MeasurementBatch.kind == kind,
                MeasurementBatch.methodology_sha256 == methodology,
            )
            .order_by(MeasurementBatch.id.desc())
            .limit(1)
        )
        if existing:
            return existing, False

    batch = MeasurementBatch(
        run_id=run_id,
        kind=kind,
        methodology_sha256=methodology,
        config_json=config or {},
        created_at=utcnow_iso(),
    )
    session.add(batch)
    session.flush()
    return batch, True


async def measure_run(
    run_id: int,
    loaded: LoadedSuite,
    *,
    engine: Engine | None = None,
    settings: Settings | None = None,
    metric_keys: list[str] | None = None,
    agent: InternalAgent | None = None,
    force: bool = False,
    concurrency: int | None = None,
    on_progress: Callable[[str], None] | None = None,
) -> MeasureReport:
    settings = settings or get_settings()
    engine = engine or get_engine(settings)
    session = get_sessionmaker(engine)()
    report = MeasureReport(run_id=run_id)
    owns_agent = False

    try:
        run = session.get(Run, run_id)
        if run is None:
            raise ObsvError(f"run {run_id} nao encontrada")

        if run.suite_version.spec_sha256 != loaded.spec_sha256:
            raise ObsvError(
                f"A suite no disco mudou desde a run {run_id}.\n"
                f"  registrado: {run.suite_version.suite_slug} v{run.suite_version.version} "
                f"({run.suite_version.spec_sha256[:12]})\n"
                f"  no disco:   {loaded.spec.suite} v{loaded.spec.version} "
                f"({loaded.spec_sha256[:12]})\n"
                "Medir com uma metodologia diferente da que foi executada produz numero "
                "sem procedencia. Use `git stash` para voltar a versao registrada, ou "
                "planeje uma nova run."
            )

        attempts = list(
            session.scalars(
                select(Attempt)
                .where(Attempt.run_id == run_id, Attempt.status == "ok")
                .order_by(Attempt.id)
            )
        )
        if not attempts:
            report.skipped.append("nenhum attempt com status 'ok' para medir")
            return report

        wanted = set(metric_keys) if metric_keys else None

        # ---- agrupa (attempt, metrica) por tipo
        work: dict[str, list[tuple[Attempt, CaseSpec, object]]] = {
            "telemetry": [],
            "deterministic": [],
            "llm_judge": [],
            "human": [],
        }
        for attempt in attempts:
            case = CaseSpec.model_validate(attempt.case_version.payload_json)
            for key in loaded.metrics_for(case):
                if wanted and key not in wanted:
                    continue
                metric = loaded.metric(key)
                work[metric.type].append((attempt, case, metric))

        # ---- telemetria e deterministica: local, sincrono, custo zero
        for mtype, fn in (
            ("telemetry", measure_telemetry),
            ("deterministic", measure_deterministic),
        ):
            items = work[mtype]
            if not items:
                continue
            keys = sorted({m.key for _, _, m in items})
            batch, created = _get_or_create_batch(
                session, run_id, KIND_BY_TYPE[mtype], _batch_methodology(loaded, keys), force=force
            )
            report.batches[KIND_BY_TYPE[mtype]] = batch.id
            if not created:
                report.skipped.append(
                    f"{mtype}: ja medido com esta metodologia (batch {batch.id}); use --force"
                )
                continue
            for attempt, case, metric in items:
                res = fn(MeasureContext(attempt=attempt, case=case, metric=metric, suite=loaded))
                _persist(session, batch.id, attempt.id, res)
                report.measured += 1
                if res.error:
                    report.errors.append(f"{metric.key}/attempt {attempt.id}: {res.error}")
            session.commit()

        # ---- juiz LLM: custa dinheiro, roda concorrente, chave dedicada
        judge_items = work["llm_judge"]
        if judge_items:
            if agent is None:
                try:
                    agent = build_agent(settings)
                    owns_agent = True
                except AgentUnavailable as exc:
                    agent = None
                    report.skipped.append(f"llm_judge pulado: {exc}")

            if agent is not None:
                keys = sorted({m.key for _, _, m in judge_items})
                batch, created = _get_or_create_batch(
                    session,
                    run_id,
                    "judge",
                    _batch_methodology(loaded, keys),
                    force=force,
                    config={"judge_model_default": settings.judge_model},
                )
                report.batches["judge"] = batch.id
                if not created:
                    report.skipped.append(
                        f"llm_judge: ja medido com esta metodologia (batch {batch.id}); use --force"
                    )
                else:
                    sem = asyncio.Semaphore(max(1, concurrency or settings.concurrency))
                    lock = asyncio.Lock()

                    async def judge_one(
                        attempt: Attempt, case: CaseSpec, metric: LlmJudgeMetric, model: str
                    ) -> None:
                        async with sem:
                            res = await measure_judge(
                                MeasureContext(
                                    attempt=attempt, case=case, metric=metric, suite=loaded
                                ),
                                agent,
                                judge_model=model,
                            )
                        async with lock:
                            _persist(session, batch.id, attempt.id, res)
                            report.measured += 1
                            report.cost_usd += res.cost_usd or 0.0
                            if res.error:
                                report.errors.append(
                                    f"{metric.key}/attempt {attempt.id}: {res.error}"
                                )
                            session.commit()
                        if on_progress:
                            on_progress(f"juiz {model} -> {metric.key}/{case.key}")

                    tasks = []
                    for attempt, case, metric in judge_items:
                        models = metric.models or [settings.judge_model]
                        for model in models:
                            tasks.append(judge_one(attempt, case, metric, model))
                    await asyncio.gather(*tasks)

                    batch.cost_usd = report.cost_usd
                    session.commit()

        # ---- humana: cria fila, nao mede sozinha
        human_items = work["human"]
        if human_items:
            for attempt, _case, metric in human_items:
                exists = session.scalar(
                    select(HumanReviewTask).where(
                        HumanReviewTask.attempt_id == attempt.id,
                        HumanReviewTask.metric_key == metric.key,
                    )
                )
                if exists:
                    continue
                session.add(
                    HumanReviewTask(
                        run_id=run_id,
                        attempt_id=attempt.id,
                        metric_key=metric.key,
                        status="pending",
                        created_at=utcnow_iso(),
                    )
                )
                report.human_tasks_created += 1
            session.commit()

        return report
    finally:
        if owns_agent and agent is not None:
            await agent.aclose()
        session.close()


def submit_human_score(
    session: Session,
    loaded: LoadedSuite,
    task_id: int,
    *,
    score: float,
    justification: str | None = None,
    reviewer: str = "local",
) -> Measurement:
    """Grava a nota humana e fecha a tarefa da fila."""
    task = session.get(HumanReviewTask, task_id)
    if task is None:
        raise ObsvError(f"tarefa de revisao {task_id} nao encontrada")

    metric = loaded.metric(task.metric_key)
    scale = getattr(metric, "scale", None)
    if scale and not (scale.min <= score <= scale.max):
        raise ObsvError(f"nota fora da escala [{scale.min}, {scale.max}]: {score}")

    batch, _ = _get_or_create_batch(
        session,
        task.run_id,
        "human",
        _batch_methodology(loaded, [task.metric_key]),
        force=False,
    )

    existing = session.scalar(
        select(Measurement).where(
            Measurement.batch_id == batch.id,
            Measurement.attempt_id == task.attempt_id,
            Measurement.metric_key == task.metric_key,
            Measurement.measurer_ref == reviewer,
        )
    )
    if existing:
        existing.value_raw = score
        existing.justification = justification
        existing.created_at = utcnow_iso()
        measurement = existing
    else:
        measurement = Measurement(
            batch_id=batch.id,
            attempt_id=task.attempt_id,
            metric_key=task.metric_key,
            measurer_type="human",
            measurer_ref=reviewer,
            value_raw=score,
            scale_min=scale.min if scale else None,
            scale_max=scale.max if scale else None,
            higher_is_better=metric.higher_is_better,
            justification=justification,
            evidence_json={"task_id": task_id},
            created_at=utcnow_iso(),
        )
        session.add(measurement)

    task.status = "done"
    task.reviewer = reviewer
    task.completed_at = utcnow_iso()
    session.flush()
    return measurement
