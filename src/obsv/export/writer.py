from __future__ import annotations

import csv
import io

from sqlalchemy import select
from sqlalchemy.orm import Session

from obsv.db.models import Attempt, ExecutionConfiguration, Measurement, MeasurementBatch
from obsv.scoring.aggregate import Leaderboard


def _fmt(value: float | None, digits: int = 4) -> str:
    return "" if value is None else f"{value:.{digits}f}"


def leaderboard_csv(board: Leaderboard) -> str:
    metric_keys = sorted({k for e in board.entries for k in e.metrics})
    buf = io.StringIO()
    writer = csv.writer(buf)
    header = [
        "label",
        "model",
        "config_hash",
        "attempts_ok",
        "attempts_error",
        "cost_usd_total",
        "cost_usd_mean",
        "latency_ms_mean",
        "ttft_ms_mean",
        "composite",
        "coverage",
        "pareto",
    ]
    for key in metric_keys:
        header += [f"{key}__mean", f"{key}__norm", f"{key}__stdev", f"{key}__n"]
    writer.writerow(header)

    for e in board.entries:
        row = [
            e.label,
            e.model_slug,
            e.config_hash[:12],
            e.attempts_ok,
            e.attempts_error,
            _fmt(e.cost_usd_total, 6),
            _fmt(e.cost_usd_mean, 6),
            _fmt(e.latency_ms_mean, 1),
            _fmt(e.ttft_ms_mean, 1),
            _fmt(e.composite),
            "" if e.coverage is None else _fmt(e.coverage, 3),
            "sim" if e.pareto else "",
        ]
        for key in metric_keys:
            s = e.metrics.get(key)
            row += [_fmt(s.mean), _fmt(s.normalized), _fmt(s.stdev), s.n] if s else ["", "", "", ""]
        writer.writerow(row)
    return buf.getvalue()


def leaderboard_markdown(board: Leaderboard) -> str:
    metric_keys = sorted({k for e in board.entries for k in e.metrics})
    lines: list[str] = []
    title = f"# {board.suite_slug} v{board.suite_version} - run {board.run_id}"
    lines.append(title)
    lines.append("")
    if board.profile_slug:
        lines.append(
            f"Ordenado pelo perfil **{board.profile_slug} v{board.profile_version}**. "
            "O total nunca substitui as dimensoes - elas estao nas colunas seguintes."
        )
    else:
        lines.append(
            "Sem perfil de pesos: nenhuma ordenacao por qualidade foi aplicada. "
            "Passe `--profile` para ranquear."
        )
    lines.append("")

    header = ["#", "alvo", "modelo", "score", "cobertura", "custo medio", "Pareto"]
    header += [f"{k} (media)" for k in metric_keys]
    lines.append("| " + " | ".join(header) + " |")
    lines.append("|" + "---|" * len(header))

    for i, e in enumerate(board.entries, start=1):
        row = [
            str(i),
            e.label,
            f"`{e.model_slug}`",
            _fmt(e.composite, 3) or "-",
            "-" if e.coverage is None else f"{e.coverage:.0%}",
            f"${e.cost_usd_mean:.5f}" if e.cost_usd_mean is not None else "-",
            "🟢" if e.pareto else "",
        ]
        for key in metric_keys:
            s = e.metrics.get(key)
            row.append(_fmt(s.mean, 3) if s and s.mean is not None else "-")
        lines.append("| " + " | ".join(row) + " |")

    lines.append("")
    lines.append("## Procedencia")
    lines.append("")
    lines.append(f"- batches de medicao usados: `{board.batches_used}`")
    for e in board.entries:
        lines.append(f"- `{e.label}` -> config_hash `{e.config_hash}`")

    if board.warnings:
        lines.append("")
        lines.append("## Avisos")
        lines.append("")
        for w in board.warnings:
            lines.append(f"- {w}")
    return "\n".join(lines) + "\n"


def attempts_csv(session: Session, run_id: int) -> str:
    rows = session.execute(
        select(Attempt, ExecutionConfiguration)
        .join(
            ExecutionConfiguration,
            Attempt.execution_configuration_id == ExecutionConfiguration.id,
        )
        .where(Attempt.run_id == run_id)
        .order_by(Attempt.id)
    ).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "attempt_id",
            "target",
            "model_requested",
            "model_served",
            "provider",
            "case",
            "repeat",
            "status",
            "input_tokens",
            "output_tokens",
            "reasoning_tokens",
            "cost_usd",
            "latency_ms",
            "ttft_ms",
            "retries",
            "finish_reason",
            "error_type",
            "request_id",
            "response_sha256",
            "artifact_path",
        ]
    )
    for attempt, cfg in rows:
        writer.writerow(
            [
                attempt.id,
                cfg.label,
                cfg.model_slug,
                attempt.served_model or "",
                attempt.provider_name or "",
                attempt.case_version.case_key,
                attempt.repeat_index,
                attempt.status,
                attempt.input_tokens or "",
                attempt.output_tokens or "",
                attempt.reasoning_tokens or "",
                _fmt(attempt.cost_usd, 8),
                _fmt(attempt.latency_ms, 1),
                _fmt(attempt.ttft_ms, 1),
                attempt.retries,
                attempt.finish_reason or "",
                attempt.error_type or "",
                attempt.request_id or "",
                (attempt.response_sha256 or "")[:16],
                attempt.artifact_path or "",
            ]
        )
    return buf.getvalue()


def measurements_csv(session: Session, run_id: int) -> str:
    rows = session.execute(
        select(Measurement, MeasurementBatch, Attempt, ExecutionConfiguration)
        .join(MeasurementBatch, Measurement.batch_id == MeasurementBatch.id)
        .join(Attempt, Measurement.attempt_id == Attempt.id)
        .join(
            ExecutionConfiguration,
            Attempt.execution_configuration_id == ExecutionConfiguration.id,
        )
        .where(MeasurementBatch.run_id == run_id)
        .order_by(Measurement.id)
    ).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "measurement_id",
            "batch_id",
            "batch_kind",
            "methodology_sha256",
            "target",
            "case",
            "repeat",
            "metric",
            "measurer_type",
            "measurer_ref",
            "value_raw",
            "passed",
            "scale_min",
            "scale_max",
            "cost_usd",
            "error",
            "justification",
        ]
    )
    for measurement, batch, attempt, cfg in rows:
        writer.writerow(
            [
                measurement.id,
                batch.id,
                batch.kind,
                batch.methodology_sha256[:16],
                cfg.label,
                attempt.case_version.case_key,
                attempt.repeat_index,
                measurement.metric_key,
                measurement.measurer_type,
                measurement.measurer_ref,
                _fmt(measurement.value_raw, 6),
                "" if measurement.passed is None else int(measurement.passed),
                _fmt(measurement.scale_min, 2),
                _fmt(measurement.scale_max, 2),
                _fmt(measurement.cost_usd, 8),
                measurement.error or "",
                (measurement.justification or "").replace("\n", " ")[:500],
            ]
        )
    return buf.getvalue()
