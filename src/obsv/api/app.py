"""API de leitura do observatorio.

O dashboard e read-only por decisao de design: suites moram em YAML versionado
em git, nao no banco. A UNICA rota que escreve e a da revisao humana - porque
avaliar as cegas exige ver a resposta formatada, e isso o terminal faz mal.
"""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from obsv import __version__
from obsv.authoring.loader import load_profile, load_suite
from obsv.core.errors import ObsvError
from obsv.core.settings import get_settings
from obsv.db.models import (
    Attempt,
    HumanReviewTask,
    Measurement,
    MeasurementBatch,
    Run,
)
from obsv.db.session import get_engine, session_scope
from obsv.metrics.runner import submit_human_score
from obsv.scoring.aggregate import build_leaderboard

api = FastAPI(title="Observatorio de modelos de IA", version=__version__)

_INDEX = Path(__file__).parent / "static" / "index.html"


def _profiles_dir() -> Path:
    return get_settings().root / "benchmarks" / "profiles"


@api.get("/", response_class=HTMLResponse)
def index() -> str:
    return _INDEX.read_text(encoding="utf-8")


@api.get("/api/health")
def health() -> dict[str, Any]:
    settings = get_settings()
    return {
        "version": __version__,
        "db": settings.db_url,
        "judge_model": settings.judge_model,
        "agent_key_configured": bool(settings.agent_api_key),
        "warnings": settings.warnings(),
    }


@api.get("/api/profiles")
def profiles() -> list[dict[str, Any]]:
    out = []
    directory = _profiles_dir()
    if not directory.exists():
        return out
    for path in sorted(directory.glob("*.yaml")):
        try:
            loaded = load_profile(path)
        except ObsvError:
            continue
        out.append(
            {
                "slug": loaded.spec.profile,
                "name": loaded.spec.name,
                "version": loaded.spec.version,
                "weights": loaded.spec.weights,
                "path": str(path),
            }
        )
    return out


@api.get("/api/runs")
def runs() -> list[dict[str, Any]]:
    with session_scope(get_engine()) as session:
        out = []
        for run in session.scalars(select(Run).order_by(Run.id.desc())):
            total = session.scalar(select(func.count(Attempt.id)).where(Attempt.run_id == run.id))
            ok = session.scalar(
                select(func.count(Attempt.id)).where(
                    Attempt.run_id == run.id, Attempt.status == "ok"
                )
            )
            cost = session.scalar(
                select(func.sum(Attempt.cost_usd)).where(Attempt.run_id == run.id)
            )
            pending_review = session.scalar(
                select(func.count(HumanReviewTask.id)).where(
                    HumanReviewTask.run_id == run.id, HumanReviewTask.status == "pending"
                )
            )
            out.append(
                {
                    "id": run.id,
                    "suite": run.suite_version.suite_slug,
                    "suite_version": run.suite_version.version,
                    "suite_sha256": run.suite_version.spec_sha256,
                    "status": run.status,
                    "repeats": run.repeats,
                    "attempts_total": total,
                    "attempts_ok": ok,
                    "cost_usd": round(cost or 0.0, 6),
                    "estimated_cost_usd": run.estimated_cost_usd,
                    "pending_review": pending_review,
                    "created_at": run.created_at,
                    "notes": run.notes,
                }
            )
        return out


@api.get("/api/runs/{run_id}/leaderboard")
def leaderboard(run_id: int, profile: str | None = None) -> dict[str, Any]:
    loaded_profile = None
    if profile:
        path = _profiles_dir() / f"{profile}.yaml"
        if not path.exists():
            raise HTTPException(404, f"perfil {profile!r} nao encontrado em {path}")
        loaded_profile = load_profile(path)

    with session_scope(get_engine()) as session:
        try:
            board = build_leaderboard(session, run_id, profile=loaded_profile)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {
            "run_id": board.run_id,
            "suite": board.suite_slug,
            "suite_version": board.suite_version,
            "profile": board.profile_slug,
            "profile_version": board.profile_version,
            "batches_used": board.batches_used,
            "warnings": board.warnings,
            "entries": [
                {**asdict(e), "metrics": {k: asdict(v) for k, v in e.metrics.items()}}
                for e in board.entries
            ],
        }


@api.get("/api/runs/{run_id}/attempts")
def attempts(run_id: int, target: str | None = None, case: str | None = None) -> list[dict]:
    with session_scope(get_engine()) as session:
        rows = session.scalars(select(Attempt).where(Attempt.run_id == run_id).order_by(Attempt.id))
        out = []
        for attempt in rows:
            cfg = attempt.execution_configuration
            if target and cfg.label != target:
                continue
            if case and attempt.case_version.case_key != case:
                continue
            out.append(
                {
                    "id": attempt.id,
                    "target": cfg.label,
                    "model_requested": cfg.model_slug,
                    "model_served": attempt.served_model,
                    "provider": attempt.provider_name,
                    "case": attempt.case_version.case_key,
                    "tags": attempt.case_version.tags_json,
                    "repeat": attempt.repeat_index,
                    "status": attempt.status,
                    "cost_usd": attempt.cost_usd,
                    "latency_ms": attempt.latency_ms,
                    "ttft_ms": attempt.ttft_ms,
                    "input_tokens": attempt.input_tokens,
                    "output_tokens": attempt.output_tokens,
                    "reasoning_tokens": attempt.reasoning_tokens,
                    "error_type": attempt.error_type,
                }
            )
        return out


@api.get("/api/attempts/{attempt_id}")
def attempt_detail(attempt_id: int) -> dict[str, Any]:
    with session_scope(get_engine()) as session:
        attempt = session.get(Attempt, attempt_id)
        if attempt is None:
            raise HTTPException(404, "attempt nao encontrado")
        cfg = attempt.execution_configuration
        measurements = session.scalars(
            select(Measurement).where(Measurement.attempt_id == attempt_id).order_by(Measurement.id)
        )
        batches = {
            b.id: b
            for b in session.scalars(
                select(MeasurementBatch).where(MeasurementBatch.run_id == attempt.run_id)
            )
        }
        return {
            "id": attempt.id,
            "run_id": attempt.run_id,
            "target": cfg.label,
            "config_hash": cfg.config_hash,
            "config": cfg.config_json,
            "case": attempt.case_version.case_key,
            "case_payload": attempt.case_version.payload_json,
            "system_prompt": cfg.system_prompt_text,
            "response_text": attempt.response_text,
            "reasoning_text": attempt.reasoning_text,
            "response_sha256": attempt.response_sha256,
            "artifact_path": attempt.artifact_path,
            "request_id": attempt.request_id,
            "model_served": attempt.served_model,
            "provider": attempt.provider_name,
            "telemetry": {
                "cost_usd": attempt.cost_usd,
                "latency_ms": attempt.latency_ms,
                "ttft_ms": attempt.ttft_ms,
                "input_tokens": attempt.input_tokens,
                "output_tokens": attempt.output_tokens,
                "reasoning_tokens": attempt.reasoning_tokens,
                "retries": attempt.retries,
                "finish_reason": attempt.finish_reason,
            },
            "measurements": [
                {
                    "metric": m.metric_key,
                    "type": m.measurer_type,
                    "ref": m.measurer_ref,
                    "value": m.value_raw,
                    "passed": m.passed,
                    "justification": m.justification,
                    "evidence": m.evidence_json,
                    "error": m.error,
                    "batch": m.batch_id,
                    "batch_kind": batches[m.batch_id].kind if m.batch_id in batches else None,
                    "methodology_sha256": (
                        batches[m.batch_id].methodology_sha256[:16]
                        if m.batch_id in batches
                        else None
                    ),
                }
                for m in measurements
            ],
        }


@api.get("/api/runs/{run_id}/review")
def review_queue(run_id: int, limit: int = 20) -> list[dict[str, Any]]:
    """Fila de revisao humana - as cegas: o alvo NAO vem na resposta."""
    with session_scope(get_engine()) as session:
        tasks = session.scalars(
            select(HumanReviewTask)
            .where(HumanReviewTask.run_id == run_id, HumanReviewTask.status == "pending")
            .order_by(HumanReviewTask.id)
            .limit(limit)
        )
        run = session.get(Run, run_id)
        rubrics: dict[str, str] = {}
        scales: dict[str, dict[str, float]] = {}
        if run is not None:
            try:
                loaded = load_suite(Path(run.suite_version.spec_path))
                rubrics = loaded.rubrics
                for metric in loaded.spec.metrics:
                    scale = getattr(metric, "scale", None)
                    if scale:
                        scales[metric.key] = {"min": scale.min, "max": scale.max}
            except ObsvError:
                pass

        return [
            {
                "task_id": task.id,
                "metric": task.metric_key,
                "case": task.attempt.case_version.case_key,
                "case_payload": task.attempt.case_version.payload_json,
                "response_text": task.attempt.response_text,
                "rubric": rubrics.get(task.metric_key),
                "scale": scales.get(task.metric_key),
            }
            for task in tasks
        ]


class ReviewSubmission(BaseModel):
    score: float
    justification: str | None = None
    reviewer: str = Field(default="local")


@api.post("/api/review/{task_id}")
def review_submit(task_id: int, payload: ReviewSubmission) -> dict[str, Any]:
    with session_scope(get_engine()) as session:
        task = session.get(HumanReviewTask, task_id)
        if task is None:
            raise HTTPException(404, "tarefa nao encontrada")
        run = session.get(Run, task.run_id)
        try:
            loaded = load_suite(Path(run.suite_version.spec_path))
            measurement = submit_human_score(
                session,
                loaded,
                task_id,
                score=payload.score,
                justification=payload.justification,
                reviewer=payload.reviewer,
            )
        except ObsvError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"ok": True, "measurement_id": measurement.id}


# ------------------------------------------------------ fontes externas


@api.get("/api/sources")
def sources() -> dict[str, Any]:
    """Fontes coletadas, ultima coleta e atribuicao exigida."""
    from obsv.collect import COLLECTORS, NEEDS_CREDENTIALS
    from obsv.db.models import ExternalSource, SourceArtifact

    with session_scope(get_engine()) as session:
        rows = []
        for slug, (spec, _fn, desc) in sorted(COLLECTORS.items()):
            artifact = session.scalar(
                select(SourceArtifact)
                .join(ExternalSource, SourceArtifact.source_id == ExternalSource.id)
                .where(ExternalSource.slug == slug)
                .order_by(SourceArtifact.id.desc())
                .limit(1)
            )
            rows.append(
                {
                    "slug": slug,
                    "name": spec.name,
                    "brings": desc,
                    "access": spec.source_type,
                    "base_url": spec.base_url,
                    "terms_url": spec.terms_url,
                    "attribution_required": spec.attribution_required,
                    "attribution_text": spec.attribution_text,
                    "last_fetched_at": artifact.fetched_at if artifact else None,
                    "last_sha256": artifact.sha256 if artifact else None,
                    "last_artifact_path": artifact.storage_path if artifact else None,
                    "last_source_url": artifact.source_url if artifact else None,
                }
            )
        return {
            "sources": rows,
            "needs_credentials": [
                {"slug": slug, "note": note} for slug, note in NEEDS_CREDENTIALS.items()
            ],
        }


@api.get("/api/catalog")
def catalog(
    source: str | None = None, search: str | None = None, limit: int = 500
) -> dict[str, Any]:
    """Fotografia mais recente do catalogo coletado."""
    from obsv.catalog.queries import catalog_sources, latest_catalog

    with session_scope(get_engine()) as session:
        rows = latest_catalog(session, source=source, search=search)
        totals = catalog_sources(session)
        return {
            "total": len(rows),
            "sources": [
                {"source": src, "models": count, "observed_at": observed}
                for src, count, observed in totals
            ],
            "models": [
                {
                    "source": row.source,
                    "slug": row.model_slug,
                    "name": row.name,
                    "context_length": row.context_length,
                    "price_prompt_usd": row.price_prompt_usd,
                    "price_completion_usd": row.price_completion_usd,
                    "pricing": row.pricing_json,
                    "modalities": row.modalities_json,
                    "supported_parameters": row.supported_parameters_json,
                    "observed_at": row.observed_at,
                }
                for row in rows[:limit]
            ],
        }


@api.get("/api/catalog/prices")
def catalog_price_changes(source: str | None = None) -> list[dict[str, Any]]:
    """Diff de preco entre as duas ultimas fotografias."""
    from obsv.catalog.queries import price_changes

    with session_scope(get_engine()) as session:
        return [
            {
                "model_slug": change.model_slug,
                "source": change.source,
                "field": change.field,
                "old_value": change.old_value,
                "new_value": change.new_value,
                "pct": change.pct,
                "old_observed_at": change.old_observed_at,
                "new_observed_at": change.new_observed_at,
            }
            for change in price_changes(session, source=source)
        ]


@api.get("/api/benchmarks")
def benchmarks() -> list[dict[str, Any]]:
    from obsv.db.models import Benchmark, BenchmarkObservation, BenchmarkVersion

    with session_scope(get_engine()) as session:
        out = []
        for bench in session.scalars(select(Benchmark).order_by(Benchmark.slug)):
            version = session.scalar(
                select(BenchmarkVersion)
                .where(BenchmarkVersion.benchmark_id == bench.id)
                .order_by(BenchmarkVersion.id.desc())
                .limit(1)
            )
            total = session.scalar(
                select(func.count(BenchmarkObservation.id))
                .join(
                    BenchmarkVersion,
                    BenchmarkObservation.benchmark_version_id == BenchmarkVersion.id,
                )
                .where(BenchmarkVersion.benchmark_id == bench.id)
            )
            out.append(
                {
                    "slug": bench.slug,
                    "name": bench.name,
                    "category": bench.category,
                    "modality": bench.modality,
                    "official_url": bench.official_url,
                    "description": bench.description,
                    "source": bench.source.slug,
                    "observations": total,
                    "latest_version": version.version_label if version else None,
                    "generated_at": version.generated_at if version else None,
                }
            )
        return out


def _catalog_index(session) -> dict[str, str]:
    """normalizado -> slug do catalogo, para sugerir casamento."""
    from obsv.db.models import CatalogModelSnapshot

    index: dict[str, str] = {}
    for slug in session.scalars(select(CatalogModelSnapshot.model_slug).distinct()):
        index.setdefault(slug.lower(), slug)
        if "/" in slug:
            index.setdefault(slug.split("/", 1)[1].lower(), slug)
    return index


@api.get("/api/benchmarks/{slug}")
def benchmark_detail(slug: str, metric: str = "pass_at_1") -> dict[str, Any]:
    """Leaderboard externo.

    `catalog_match` e SUGESTAO por nome normalizado, nao identidade resolvida:
    nao existe nomenclatura universal entre as fontes, e casar sem evidencia e
    exatamente como se fabrica comparacao errada.
    """
    from obsv.db.models import Benchmark, BenchmarkObservation, BenchmarkVersion

    with session_scope(get_engine()) as session:
        bench = session.scalar(select(Benchmark).where(Benchmark.slug == slug))
        if bench is None:
            raise HTTPException(404, f"benchmark {slug!r} nao coletado")
        version = session.scalar(
            select(BenchmarkVersion)
            .where(BenchmarkVersion.benchmark_id == bench.id)
            .order_by(BenchmarkVersion.id.desc())
            .limit(1)
        )
        if version is None:
            raise HTTPException(404, "benchmark sem versao coletada")

        observations = list(
            session.scalars(
                select(BenchmarkObservation)
                .where(
                    BenchmarkObservation.benchmark_version_id == version.id,
                    BenchmarkObservation.metric_name == metric,
                )
                .order_by(BenchmarkObservation.metric_value.desc())
            )
        )
        metrics_available = sorted(
            session.scalars(
                select(BenchmarkObservation.metric_name)
                .where(BenchmarkObservation.benchmark_version_id == version.id)
                .distinct()
            )
        )
        index = _catalog_index(session)

        return {
            "slug": bench.slug,
            "name": bench.name,
            "category": bench.category,
            "official_url": bench.official_url,
            "source": bench.source.slug,
            "attribution_text": bench.source.attribution_text,
            "version": version.version_label,
            "generated_at": version.generated_at,
            "task_count": version.task_count,
            "methodology": version.methodology,
            "unit_note": version.unit_note,
            "metric": metric,
            "metrics_available": metrics_available,
            "observations": [
                {
                    "source_model_ref": obs.source_model_ref,
                    "config_label": obs.config_label,
                    "harness": obs.harness,
                    "reasoning_effort": obs.reasoning_effort,
                    "value": obs.metric_value,
                    "unit": obs.metric_unit,
                    "ci_low": obs.ci_low,
                    "ci_high": obs.ci_high,
                    "sample_count": obs.sample_count,
                    "task_count": obs.task_count,
                    "runs": obs.runs,
                    "cost_usd_mean": obs.cost_usd_mean,
                    "cost_usd_median": obs.cost_usd_median,
                    "output_tokens_mean": obs.output_tokens_mean,
                    "duration_seconds_mean": obs.duration_seconds_mean,
                    "agent_steps_mean": obs.agent_steps_mean,
                    "catalog_match": index.get(obs.normalized_ref),
                    "artifact_sha256": obs.artifact.sha256,
                    "artifact_path": obs.artifact.storage_path,
                    "source_url": obs.artifact.source_url,
                }
                for obs in observations
            ],
        }
