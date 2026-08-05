"""Execucao da matriz.

So executa attempts com status 'pending'. Isso e o que torna `obsv run` seguro
de repetir: uma execucao interrompida no caso 300 de 800 continua de onde parou
e nunca cobra duas vezes pela mesma celula.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from obsv.authoring.schema import CaseSpec
from obsv.core.errors import ObsvError, ProviderError
from obsv.core.hashing import canonical_json, sha256_text
from obsv.core.settings import Settings, get_settings
from obsv.db.models import Attempt, ExecutionConfiguration, Run
from obsv.db.session import get_engine, get_sessionmaker, utcnow_iso
from obsv.runtime.types import ChatResult, ProviderAdapter


@dataclass
class ExecutionReport:
    run_id: int
    executed: int = 0
    succeeded: int = 0
    failed: int = 0
    skipped_budget: int = 0
    cost_usd: float = 0.0
    status: str = "completed"
    errors: list[str] = field(default_factory=list)


@dataclass
class _Unit:
    attempt_id: int
    messages: list[dict[str, str]]
    config: dict
    case_key: str
    target_label: str


def _collect_units(session: Session, run_id: int) -> list[_Unit]:
    rows = session.execute(
        select(Attempt, ExecutionConfiguration)
        .join(
            ExecutionConfiguration,
            Attempt.execution_configuration_id == ExecutionConfiguration.id,
        )
        .where(Attempt.run_id == run_id, Attempt.status == "pending")
        .order_by(Attempt.id)
    ).all()

    units: list[_Unit] = []
    for attempt, cfg in rows:
        case = CaseSpec.model_validate(attempt.case_version.payload_json)
        units.append(
            _Unit(
                attempt_id=attempt.id,
                messages=case.as_messages(default_system=cfg.system_prompt_text),
                config=cfg.config_json,
                case_key=case.key,
                target_label=cfg.label,
            )
        )
    return units


def _write_artifact(settings: Settings, run_id: int, attempt_id: int, result: ChatResult) -> str:
    directory = settings.runs_dir / str(run_id)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"attempt-{attempt_id}.json"
    path.write_text(
        json.dumps(
            {"request": result.raw_request, "response": result.raw_response},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    try:
        return str(path.relative_to(settings.root))
    except ValueError:
        return str(path)


async def execute_run(
    run_id: int,
    adapter: ProviderAdapter,
    *,
    engine: Engine | None = None,
    settings: Settings | None = None,
    concurrency: int | None = None,
    budget_usd: float | None = None,
    on_progress: Callable[[str, ExecutionReport], None] | None = None,
) -> ExecutionReport:
    settings = settings or get_settings()
    engine = engine or get_engine(settings)
    settings.ensure_dirs()
    factory = get_sessionmaker(engine)
    session = factory()

    try:
        run = session.get(Run, run_id)
        if run is None:
            raise ObsvError(f"run {run_id} nao encontrada")
        budget = budget_usd if budget_usd is not None else run.budget_usd
        units = _collect_units(session, run_id)

        report = ExecutionReport(run_id=run_id)
        if not units:
            report.status = run.status if run.status != "planned" else "completed"
            return report

        run.status = "running"
        run.started_at = run.started_at or utcnow_iso()
        session.commit()

        queue: asyncio.Queue[_Unit] = asyncio.Queue()
        for unit in units:
            queue.put_nowait(unit)
        stop = asyncio.Event()
        lock = asyncio.Lock()

        async def worker() -> None:
            while not stop.is_set():
                try:
                    unit = queue.get_nowait()
                except asyncio.QueueEmpty:
                    return

                attempt = session.get(Attempt, unit.attempt_id)
                if attempt is None:
                    continue
                attempt.status = "running"
                attempt.started_at = utcnow_iso()
                async with lock:
                    session.commit()

                try:
                    result = await adapter.complete(unit.messages, unit.config)
                except ProviderError as exc:
                    error_type, error_message = exc.kind, str(exc)
                    result = None
                except Exception as exc:  # noqa: BLE001 - falha de um attempt nao derruba a run
                    error_type, error_message = type(exc).__name__, str(exc)
                    result = None

                async with lock:
                    if result is not None:
                        attempt.status = "ok"
                        attempt.finished_at = utcnow_iso()
                        attempt.request_id = result.request_id
                        attempt.served_model = result.served_model
                        attempt.provider_name = result.provider_name
                        attempt.finish_reason = result.finish_reason
                        attempt.input_tokens = result.input_tokens
                        attempt.output_tokens = result.output_tokens
                        attempt.reasoning_tokens = result.reasoning_tokens
                        attempt.cache_read_tokens = result.cache_read_tokens
                        attempt.cache_write_tokens = result.cache_write_tokens
                        attempt.cost_usd = result.cost_usd
                        attempt.latency_ms = result.latency_ms
                        attempt.ttft_ms = result.ttft_ms
                        attempt.retries = result.retries
                        attempt.response_text = result.text
                        attempt.reasoning_text = result.reasoning
                        attempt.response_sha256 = sha256_text(result.text)
                        attempt.artifact_path = _write_artifact(
                            settings, run_id, attempt.id, result
                        )
                        report.succeeded += 1
                        report.cost_usd += result.cost_usd or 0.0
                    else:
                        attempt.status = "error"
                        attempt.finished_at = utcnow_iso()
                        attempt.error_type = error_type
                        attempt.error_message = error_message[:2000]
                        report.failed += 1
                        report.errors.append(f"{unit.target_label}/{unit.case_key}: {error_type}")

                    report.executed += 1
                    session.commit()

                    if budget is not None and report.cost_usd >= budget:
                        stop.set()

                if on_progress:
                    label = f"{unit.target_label}/{unit.case_key}"
                    on_progress(label, report)

        n_workers = max(1, concurrency or settings.concurrency)
        await asyncio.gather(*(worker() for _ in range(n_workers)))

        remaining = session.scalar(
            select(Attempt).where(Attempt.run_id == run_id, Attempt.status == "pending").limit(1)
        )
        report.skipped_budget = 0
        if remaining is not None:
            report.skipped_budget = len(
                list(
                    session.scalars(
                        select(Attempt.id).where(
                            Attempt.run_id == run_id, Attempt.status == "pending"
                        )
                    )
                )
            )
            report.status = "partial"
        elif report.failed and not report.succeeded:
            report.status = "failed"
        elif report.failed:
            report.status = "partial"
        else:
            report.status = "completed"

        run.status = report.status
        run.finished_at = utcnow_iso()
        session.commit()
        return report
    finally:
        session.close()


def config_fingerprint(config: dict) -> str:
    return sha256_text(canonical_json(config))


__all__ = ["ExecutionReport", "config_fingerprint", "execute_run"]
