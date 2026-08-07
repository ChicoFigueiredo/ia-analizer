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


@api.get("/api/home")
def home() -> dict[str, Any]:
    """O resumo que a especificacao pede na secao 18.1.

    Um numero que nao pode faltar aqui: quantas fontes estao velhas. Um painel
    que mostra so o que deu certo faz dado de tres semanas atras parecer de
    hoje.
    """
    from obsv.db.models import (
        CatalogModelSnapshot,
        ModelAlias,
        ModelRelease,
        ProviderEndpoint,
        SnapshotChange,
    )
    from obsv.snapshot import estado_das_fontes, lista_snapshots

    with session_scope(get_engine()) as session:
        snapshots = lista_snapshots(session, limit=1)
        ultimo = snapshots[0] if snapshots else None

        fontes = estado_das_fontes(session)
        por_estado: dict[str, int] = {}
        for fonte in fontes:
            por_estado[fonte["estado"]] = por_estado.get(fonte["estado"], 0) + 1

        mudancas = []
        if ultimo:
            mudancas = [
                {
                    "tipo": m.entity_type,
                    "chave": m.entity_key,
                    "campo": m.field_path,
                    "mudanca": m.change_type,
                    "severidade": m.severity,
                    "antes": (m.old_value_json or {}).get("valor"),
                    "depois": (m.new_value_json or {}).get("valor"),
                    "pct": m.pct,
                }
                for m in session.scalars(
                    select(SnapshotChange)
                    .where(
                        SnapshotChange.snapshot_id == ultimo["id"],
                        SnapshotChange.severity.in_(("alta", "media")),
                    )
                    .limit(12)
                )
            ]

        execucoes = list(session.scalars(select(Run).order_by(Run.id.desc()).limit(3)))
        gasto = session.scalar(select(func.sum(Attempt.cost_usd))) or 0.0
        fila = session.scalar(
            select(func.count(ModelAlias.id)).where(ModelAlias.review_status == "pendente")
        )
        revisao_humana = session.scalar(
            select(func.count(HumanReviewTask.id)).where(HumanReviewTask.status == "pending")
        )

        return {
            "snapshot": ultimo,
            "fontes": {
                "total": len(fontes),
                "por_estado": por_estado,
                "velhas_ou_com_erro": [
                    {"slug": f["slug"], "estado": f["estado"], "ultimo_erro": f["ultimo_erro"]}
                    for f in fontes
                    if f["estado"] in {"stale", "com_erro"}
                ],
                "sem_credencial": [
                    {"slug": f["slug"], "variavel": f["auth_env_var"]}
                    for f in fontes
                    if f["estado"] == "needs_auth"
                ],
            },
            "catalogo": {
                "modelos_canonicos": session.scalar(select(func.count(ModelRelease.id))) or 0,
                "fotografias_de_catalogo": session.scalar(
                    select(func.count(CatalogModelSnapshot.id))
                )
                or 0,
                "endpoints": session.scalar(select(func.count(ProviderEndpoint.id))) or 0,
                "aliases": session.scalar(select(func.count(ModelAlias.id))) or 0,
            },
            "mudancas": mudancas,
            "filas": {"identidade": fila or 0, "revisao_humana": revisao_humana or 0},
            "execucoes": [
                {
                    "id": run.id,
                    "suite": run.suite_version.suite_slug,
                    "status": run.status,
                    "criada_em": run.created_at,
                }
                for run in execucoes
            ],
            "gasto_total_usd": round(gasto, 6),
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


def _linha_de_fonte(estado: dict[str, Any]) -> dict[str, Any]:
    """Traduz a saude para o formato que o painel ja consome, sem perder nada.

    Nunca inclui o VALOR de um segredo - so o nome da variavel e se ela existe.
    """
    return {
        "slug": estado["slug"],
        "name": estado["nome"],
        "brings": estado["traz"],
        "access": estado["acesso"],
        "base_url": estado["base_url"],
        "terms_url": estado["termos_url"],
        "attribution_required": estado["atribuicao_obrigatoria"],
        "attribution_text": estado["atribuicao"],
        "last_fetched_at": estado["ultimo_sucesso"],
        "last_sha256": estado["ultimo_sha256"],
        "last_artifact_path": estado["ultimo_artefato"],
        "last_source_url": estado["base_url"],
        **estado,
    }


@api.get("/api/sources")
def sources() -> dict[str, Any]:
    """Fontes, saude e atribuicao exigida."""
    from obsv.collect import NEEDS_CREDENTIALS
    from obsv.snapshot import estado_das_fontes

    with session_scope(get_engine()) as session:
        estados = estado_das_fontes(session)
        return {
            "sources": [_linha_de_fonte(e) for e in estados],
            "needs_credentials": [
                {"slug": slug, "note": note} for slug, note in NEEDS_CREDENTIALS.items()
            ],
        }


@api.get("/api/sources/{slug}/health")
def source_health(slug: str) -> dict[str, Any]:
    from obsv.snapshot import estado_das_fontes

    with session_scope(get_engine()) as session:
        for estado in estado_das_fontes(session):
            if estado["slug"] == slug:
                return _linha_de_fonte(estado)
    raise HTTPException(404, f"fonte {slug!r} nao registrada")


# ---------------------------------------------------------- fotografias

# Uma fotografia por vez: SQLite com dois coletores escrevendo em paralelo e
# `database is locked` na certa, e duas fotografias concorrentes tornariam o
# diff sem sentido.
_EM_ANDAMENTO: dict[str, Any] = {"task": None, "snapshot_id": None}


class SnapshotRequest(BaseModel):
    sources: list[str] | None = None
    endpoints_limit: int = 25
    initiated_by: str = Field(default="painel")


@api.post("/api/snapshots")
async def snapshot_create(payload: SnapshotRequest) -> dict[str, Any]:
    """ATUALIZAR FOTOGRAFIA. Devolve na hora; a coleta segue em segundo plano."""
    import asyncio

    from obsv.snapshot import run_snapshot

    tarefa = _EM_ANDAMENTO.get("task")
    if tarefa is not None and not tarefa.done():
        return {
            "ok": False,
            "em_andamento": True,
            "snapshot_id": _EM_ANDAMENTO.get("snapshot_id"),
            "mensagem": "ja existe uma fotografia em andamento",
        }

    async def _executa():
        relatorio = await run_snapshot(
            settings=get_settings(),
            only=payload.sources,
            initiated_by=payload.initiated_by,
            endpoints_limit=payload.endpoints_limit,
        )
        _EM_ANDAMENTO["snapshot_id"] = relatorio.snapshot_id
        return relatorio

    tarefa = asyncio.create_task(_executa())
    _EM_ANDAMENTO["task"] = tarefa
    return {"ok": True, "em_andamento": True, "mensagem": "fotografia iniciada"}


@api.get("/api/snapshots")
def snapshot_list(limit: int = 30) -> dict[str, Any]:
    from obsv.snapshot import lista_snapshots

    tarefa = _EM_ANDAMENTO.get("task")
    with session_scope(get_engine()) as session:
        return {
            "em_andamento": bool(tarefa is not None and not tarefa.done()),
            "snapshots": lista_snapshots(session, limit=limit),
        }


@api.get("/api/snapshots/diff")
def snapshot_diff(de: int, para: int, limit: int = 300) -> dict[str, Any]:
    """Mudancas gravadas quando `para` foi comparada com `de`."""
    from obsv.db.models import SnapshotChange
    from obsv.snapshot import mudancas

    with session_scope(get_engine()) as session:
        registrado = session.scalar(
            select(func.count(SnapshotChange.id)).where(
                SnapshotChange.snapshot_id == para, SnapshotChange.snapshot_from == de
            )
        )
        if not registrado:
            raise HTTPException(
                404,
                f"a fotografia {para} nao foi comparada com a {de}. "
                "O diff e calculado na publicacao, contra a fotografia anterior.",
            )
        return {"de": de, "para": para, "mudancas": mudancas(session, para, limit=limit)}


@api.get("/api/snapshots/{snapshot_id}")
def snapshot_detail(snapshot_id: int) -> dict[str, Any]:
    from obsv.snapshot import detalhe_snapshot

    with session_scope(get_engine()) as session:
        detalhe = detalhe_snapshot(session, snapshot_id)
        if detalhe is None:
            raise HTTPException(404, f"fotografia {snapshot_id} nao encontrada")
        return detalhe


@api.get("/api/snapshots/{snapshot_id}/status")
def snapshot_status(snapshot_id: int) -> dict[str, Any]:
    from obsv.snapshot import detalhe_snapshot

    tarefa = _EM_ANDAMENTO.get("task")
    with session_scope(get_engine()) as session:
        detalhe = detalhe_snapshot(session, snapshot_id)
        if detalhe is None:
            raise HTTPException(404, f"fotografia {snapshot_id} nao encontrada")
        return {
            "id": detalhe["id"],
            "status": detalhe["status"],
            "em_andamento": bool(tarefa is not None and not tarefa.done()),
            "fontes": detalhe["fontes"],
            "mudancas": detalhe["mudancas"],
        }


@api.get("/api/snapshots/{snapshot_id}/changes")
def snapshot_changes(
    snapshot_id: int,
    severity: str | None = None,
    entity_type: str | None = None,
    limit: int = 300,
) -> list[dict[str, Any]]:
    from obsv.snapshot import mudancas

    with session_scope(get_engine()) as session:
        return mudancas(
            session, snapshot_id, severity=severity, entity_type=entity_type, limit=limit
        )


@api.post("/api/sources/{slug}/collect")
async def source_collect(slug: str) -> dict[str, Any]:
    """Coleta uma fonte so - pelo MESMO caminho da fotografia completa."""
    return await snapshot_create(SnapshotRequest(sources=[slug], initiated_by="painel:fonte"))


def _policy_and_pins(session):
    from obsv.catalog.policy import load_policy_optional
    from obsv.db.models import CatalogPin

    settings = get_settings()
    try:
        policy = load_policy_optional(settings.root)
        policy_error = None
    except ObsvError as exc:
        policy, policy_error = None, str(exc)

    pins = {(pin.source, pin.model_slug): pin for pin in session.scalars(select(CatalogPin))}
    return policy, policy_error, pins


@api.get("/api/catalog")
def catalog(
    source: str | None = None,
    search: str | None = None,
    incluidos: bool = False,
    limit: int = 1000,
) -> dict[str, Any]:
    """Fotografia mais recente do catalogo, com a decisao da politica."""
    from obsv.catalog.policy import avaliar
    from obsv.catalog.queries import catalog_sources, latest_catalog

    with session_scope(get_engine()) as session:
        rows = latest_catalog(session, source=source, search=search)
        totals = catalog_sources(session)
        policy, policy_error, pins = _policy_and_pins(session)

        modelos = []
        n_incluidos = 0
        for row in rows:
            pin = pins.get((row.source, row.model_slug))
            decisao = avaliar(row, policy, pin.state if pin else None)
            if decisao.incluido:
                n_incluidos += 1
            if incluidos and not decisao.incluido:
                continue
            modelos.append(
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
                    "incluido": decisao.incluido,
                    "motivo": decisao.motivo,
                    "origem": decisao.origem,
                    "marcacao": pin.state if pin else None,
                }
            )

        return {
            "total": len(rows),
            "incluidos": n_incluidos,
            "policy": {
                "existe": policy is not None,
                "erro": policy_error,
                "version": policy.version if policy else None,
                "descricao": policy.descricao if policy else None,
                "sha256": policy.sha256() if policy else None,
                "regras_incluir": len(policy.incluir) if policy else 0,
                "regras_excluir": len(policy.excluir) if policy else 0,
                "monitorados": policy.monitorados if policy else [],
                "caminho": "catalog-policy.yaml",
            },
            "sources": [
                {"source": src, "models": count, "observed_at": observed}
                for src, count, observed in totals
            ],
            "models": modelos[:limit],
        }


class PinRequest(BaseModel):
    source: str
    slug: str
    # None limpa a marcacao e devolve o modelo para a decisao da politica.
    state: str | None = None
    note: str | None = None


@api.post("/api/catalog/pin")
def catalog_pin(payload: PinRequest) -> dict[str, Any]:
    """Fixa, oculta ou limpa a marcacao manual de um modelo."""
    from obsv.db.models import CatalogPin
    from obsv.db.session import utcnow_iso

    if payload.state not in (None, "fixado", "oculto"):
        raise HTTPException(400, "state deve ser 'fixado', 'oculto' ou nulo")

    with session_scope(get_engine()) as session:
        pin = session.scalar(
            select(CatalogPin).where(
                CatalogPin.source == payload.source, CatalogPin.model_slug == payload.slug
            )
        )
        if payload.state is None:
            if pin is not None:
                session.delete(pin)
            return {"ok": True, "state": None}
        if pin is None:
            pin = CatalogPin(
                source=payload.source,
                model_slug=payload.slug,
                state=payload.state,
                note=payload.note,
                updated_at=utcnow_iso(),
            )
            session.add(pin)
        else:
            pin.state = payload.state
            pin.note = payload.note
            pin.updated_at = utcnow_iso()
        return {"ok": True, "state": payload.state}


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


# --------------------------------------------------------- identidade


@api.get("/api/models")
def models(search: str | None = None, limit: int = 200) -> dict[str, Any]:
    """Modelos canonicos. A busca cobre o nome usado por QUALQUER fonte."""
    from obsv.identity.queries import contagem_da_fila, lista_modelos

    with session_scope(get_engine()) as session:
        modelos = lista_modelos(session, search=search, limit=limit)
        return {
            "total": len(modelos),
            "fila": contagem_da_fila(session),
            "models": [asdict(m) for m in modelos],
        }


@api.get("/api/models/{release_id}")
def model_detail(release_id: int) -> dict[str, Any]:
    from obsv.identity.queries import perfil_do_modelo

    with session_scope(get_engine()) as session:
        perfil = perfil_do_modelo(session, release_id)
        if perfil is None:
            raise HTTPException(404, f"modelo {release_id} nao encontrado")
        return perfil


@api.get("/api/models/{release_id}/aliases")
def model_aliases(release_id: int) -> list[dict[str, Any]]:
    from obsv.identity.queries import alias_de_release

    with session_scope(get_engine()) as session:
        return alias_de_release(session, release_id)


@api.get("/api/models/{release_id}/providers")
def model_providers(release_id: int) -> list[dict[str, Any]]:
    """Quem serve este modelo: provider, regiao, quantizacao, preco e uptime."""
    from obsv.identity.queries import endpoints_do_release

    with session_scope(get_engine()) as session:
        return endpoints_do_release(session, release_id)


@api.get("/api/models/{release_id}/prices")
def model_prices(release_id: int) -> dict[str, Any]:
    """Preco com unidade declarada, por fonte e por endpoint."""
    from obsv.pricing import precos_do_release, timeline_de_preco

    with session_scope(get_engine()) as session:
        return {
            "atual": precos_do_release(session, release_id),
            "historico": timeline_de_preco(session, release_id),
        }


class CenarioRequest(BaseModel):
    perfil: str | None = None
    releases: list[int] = Field(default_factory=list)
    nome: str = "cenario"
    requisicoes_mes: int = 0
    tokens_entrada: int = 0
    tokens_saida: int = 0
    tokens_raciocinio: int = 0
    fracao_cache_leitura: float = 0.0
    imagens_mes: int = 0
    segundos_video_mes: int = 0
    minutos_audio_mes: int = 0
    caracteres_tts_mes: int = 0


@api.post("/api/scenarios/cost")
def scenario_cost(payload: CenarioRequest) -> dict[str, Any]:
    """Quanto custaria o mes, por modelo, com o preco anunciado.

    O que a fonte nao publica entra em `faltando` e derruba a cobertura - nunca
    vira zero. Total que ignora componente ausente e total errado.
    """
    from obsv.db.models import ModelRelease
    from obsv.pricing import PERFIS, Cenario, custo_de_cenario, leituras_do_release

    if payload.perfil:
        cenario = PERFIS.get(payload.perfil)
        if cenario is None:
            raise HTTPException(
                404, f"perfil {payload.perfil!r} nao existe. Conhecidos: {', '.join(PERFIS)}"
            )
    else:
        cenario = Cenario(
            nome=payload.nome,
            requisicoes_mes=payload.requisicoes_mes,
            tokens_entrada=payload.tokens_entrada,
            tokens_saida=payload.tokens_saida,
            tokens_raciocinio=payload.tokens_raciocinio,
            fracao_cache_leitura=payload.fracao_cache_leitura,
            imagens_mes=payload.imagens_mes,
            segundos_video_mes=payload.segundos_video_mes,
            minutos_audio_mes=payload.minutos_audio_mes,
            caracteres_tts_mes=payload.caracteres_tts_mes,
        )

    with session_scope(get_engine()) as session:
        saida = []
        for release_id in payload.releases:
            release = session.get(ModelRelease, release_id)
            if release is None:
                continue
            leituras = leituras_do_release(session, release_id)
            if not leituras:
                saida.append(
                    {
                        "release_id": release_id,
                        "modelo": release.display_name,
                        "chave": release.canonical_key,
                        "sem_preco": True,
                        "motivo": "nenhuma fonte publicou preco para este modelo",
                    }
                )
                continue
            # A leitura mais recente, preferindo a do modelo (nao a do endpoint).
            do_modelo = [linha for linha in leituras if linha.scope == "modelo"] or leituras
            custo = custo_de_cenario(do_modelo[-1], cenario)
            saida.append(
                {
                    "release_id": release_id,
                    "modelo": release.display_name,
                    "chave": release.canonical_key,
                    "sem_preco": False,
                    "total_usd": custo.total_usd,
                    "por_componente": custo.por_componente,
                    "faltando": custo.faltando,
                    "cobertura": custo.cobertura,
                    "completo": custo.completo,
                    "fonte": custo.fonte,
                    "observado_em": do_modelo[-1].observed_at,
                }
            )
        return {"cenario": cenario.nome, "perfil": payload.perfil, "modelos": saida}


@api.get("/api/scenarios")
def scenario_profiles() -> list[dict[str, Any]]:
    from dataclasses import asdict as _asdict

    from obsv.pricing import PERFIS

    return [{"slug": slug, **_asdict(cenario)} for slug, cenario in PERFIS.items()]


@api.get("/api/leaderboards")
def leaderboards() -> list[dict[str, Any]]:
    """Leaderboards declarados. Nao existe ranking universal: cada um e um recorte."""
    from obsv.leaderboards import carrega_definicoes

    try:
        definicoes = carrega_definicoes(get_settings().root)
    except ObsvError as exc:
        raise HTTPException(400, str(exc)) from exc
    return [
        {
            "slug": d.leaderboard,
            "nome": d.name,
            "versao": d.version,
            "categoria": d.categoria,
            "descricao": d.descricao,
            "origem": d.origem,
            "maior_e_melhor": d.maior_e_melhor,
            "unidade": d.unidade,
        }
        for d in definicoes
    ]


@api.get("/api/leaderboards/{slug}")
def leaderboard_detail(slug: str) -> dict[str, Any]:
    from obsv.leaderboards import carrega_definicoes, monta

    definicoes = {d.leaderboard: d for d in carrega_definicoes(get_settings().root)}
    spec = definicoes.get(slug)
    if spec is None:
        raise HTTPException(
            404, f"leaderboard {slug!r} nao existe. Conhecidos: {', '.join(sorted(definicoes))}"
        )
    with session_scope(get_engine()) as session:
        resultado = monta(session, spec)
        return {
            "slug": resultado.slug,
            "nome": resultado.nome,
            "categoria": resultado.categoria,
            "descricao": resultado.descricao,
            "origem": resultado.origem,
            "versao": resultado.versao,
            "maior_e_melhor": resultado.maior_e_melhor,
            "unidade": resultado.unidade,
            "custo_unidade": resultado.custo_unidade,
            "atribuicao": resultado.atribuicao,
            "avisos": resultado.avisos,
            "fora": resultado.fora,
            "eixos": resultado.eixos,
            "linhas": [asdict(linha) for linha in resultado.linhas],
        }


@api.get("/api/identity/review")
def identity_queue(limit: int = 25, status: str = "pendente") -> dict[str, Any]:
    """Fila de identidade ambigua, com as alternativas e a evidencia."""
    from obsv.identity.queries import contagem_da_fila, fila_de_revisao

    with session_scope(get_engine()) as session:
        return {
            "contagem": contagem_da_fila(session),
            "itens": fila_de_revisao(session, limit=limit, status=status),
        }


class IdentityDecision(BaseModel):
    decisao: str
    release_id: int | None = None
    reviewer: str = Field(default="local")
    note: str | None = None


@api.post("/api/identity/review/{alias_id}")
def identity_decide(alias_id: int, payload: IdentityDecision) -> dict[str, Any]:
    """Decisao humana sobre um alias.

    E a unica porta pela qual um vinculo canonico nasce fora da regra
    deterministica. O agente nao chega ate aqui: ele so escreve proposta.
    """
    from obsv.identity import apply_decision

    with session_scope(get_engine()) as session:
        try:
            alias = apply_decision(
                session,
                alias_id,
                decisao=payload.decisao,
                release_id=payload.release_id,
                reviewer=payload.reviewer,
                note=payload.note,
            )
        except ObsvError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {
            "ok": True,
            "alias_id": alias.id,
            "review_status": alias.review_status,
            "model_release_id": alias.model_release_id,
        }


@api.get("/api/catalog/policy")
def catalog_policy() -> dict[str, Any]:
    """A politica como esta no disco, para a tela explicar as decisoes."""
    from obsv.catalog.policy import DEFAULT_POLICY_PATH, load_policy_optional

    settings = get_settings()
    try:
        policy = load_policy_optional(settings.root)
    except ObsvError as exc:
        return {"existe": False, "erro": str(exc), "caminho": DEFAULT_POLICY_PATH}
    if policy is None:
        return {"existe": False, "erro": None, "caminho": DEFAULT_POLICY_PATH}
    return {
        "existe": True,
        "erro": None,
        "caminho": DEFAULT_POLICY_PATH,
        "sha256": policy.sha256(),
        **policy.model_dump(mode="json"),
    }


@api.get("/api/runs/{run_id}/matrix")
def run_matrix(run_id: int, metric: str | None = None) -> dict[str, Any]:
    """Valores por (alvo, caso) para o mapa de calor.

    O leaderboard agrega tudo numa media; esta rota abre por caso, que e onde
    aparece qual caso derruba qual alvo.
    """
    from obsv.db.models import (
        Attempt,
        ExecutionConfiguration,
        Measurement,
        MeasurementBatch,
        MetricDef,
        Run,
    )

    with session_scope(get_engine()) as session:
        run = session.get(Run, run_id)
        if run is None:
            raise HTTPException(404, f"run {run_id} nao encontrada")

        metric_defs = {
            m.metric_key: m
            for m in session.scalars(
                select(MetricDef).where(MetricDef.suite_version_id == run.suite_version_id)
            )
        }
        batch_ids = [
            b.id
            for b in session.scalars(
                select(MeasurementBatch).where(MeasurementBatch.run_id == run_id)
            )
        ]
        # So oferece metricas que realmente tem medicao: uma metrica declarada
        # na suite mas nunca medida (juiz pulado, por exemplo) renderia um mapa
        # vazio sem explicar por que.
        com_dado = (
            sorted(
                session.scalars(
                    select(Measurement.metric_key)
                    .where(
                        Measurement.batch_id.in_(batch_ids),
                        Measurement.error.is_(None),
                        Measurement.value_raw.is_not(None),
                    )
                    .distinct()
                )
            )
            if batch_ids
            else []
        )
        metricas = [k for k in com_dado if k in metric_defs]
        if metric is None:
            # Entre as que tem dado, prefere a que mais VARIA: um mapa onde
            # todas as celulas valem 1.00 e tecnicamente correto e inutil.
            # Empate ou tudo plano cai na primeira com escala declarada.
            candidatas = [k for k in metricas if metric_defs[k].scale_min is not None] or metricas
            amplitudes: dict[str, float] = {}
            for chave in candidatas:
                valores = list(
                    session.scalars(
                        select(Measurement.value_raw).where(
                            Measurement.batch_id.in_(batch_ids),
                            Measurement.metric_key == chave,
                            Measurement.error.is_(None),
                            Measurement.value_raw.is_not(None),
                        )
                    )
                )
                amplitudes[chave] = (max(valores) - min(valores)) if valores else 0.0
            metric = max(candidatas, key=lambda k: amplitudes[k]) if candidatas else None
        if metric is None:
            return {
                "run_id": run_id,
                "metric": None,
                "metrics_available": [],
                "targets": [],
                "cases": [],
                "cells": [],
            }
        rows = (
            session.execute(
                select(Measurement, Attempt, ExecutionConfiguration)
                .join(Attempt, Measurement.attempt_id == Attempt.id)
                .join(
                    ExecutionConfiguration,
                    Attempt.execution_configuration_id == ExecutionConfiguration.id,
                )
                .where(
                    Measurement.batch_id.in_(batch_ids),
                    Measurement.metric_key == metric,
                    Measurement.error.is_(None),
                )
            ).all()
            if batch_ids
            else []
        )

        acumulado: dict[tuple[str, str], list[float]] = {}
        for measurement, attempt, cfg in rows:
            if measurement.value_raw is None:
                continue
            chave = (cfg.label, attempt.case_version.case_key)
            acumulado.setdefault(chave, []).append(measurement.value_raw)

        md = metric_defs[metric]
        return {
            "run_id": run_id,
            "metric": metric,
            "metrics_available": metricas,
            "scale_min": md.scale_min,
            "scale_max": md.scale_max,
            "higher_is_better": md.higher_is_better,
            "targets": sorted({label for label, _ in acumulado}),
            "cases": sorted({case for _, case in acumulado}),
            "cells": [
                {
                    "target": label,
                    "case": case,
                    "value": sum(valores) / len(valores),
                    "n": len(valores),
                }
                for (label, case), valores in acumulado.items()
            ],
        }


MAX_COMPARACAO = 20


@api.get("/api/compare/models")
def compare_models(releases: str = "", so_comuns: bool = False) -> dict[str, Any]:
    """Compara 2 a 20 modelos pela identidade canonica.

    Ausencia nunca vira zero: um campo que uma fonte nao publica aparece como
    ausente, e o modo "so campos comuns" existe justamente para nao comparar
    uma coluna que so metade dos modelos tem.
    """
    from obsv.identity.queries import endpoints_do_release, perfil_do_modelo
    from obsv.pricing import PERFIS, custo_de_cenario, leituras_do_release, precos_do_release

    ids = []
    for pedaco in releases.split(","):
        pedaco = pedaco.strip()
        if pedaco.isdigit():
            ids.append(int(pedaco))
    ids = ids[:MAX_COMPARACAO]
    if not ids:
        return {"modelos": [], "campos": [], "avisos": []}

    avisos: list[str] = []
    if len(releases.split(",")) > MAX_COMPARACAO:
        avisos.append(f"limite de {MAX_COMPARACAO} modelos; o excedente foi ignorado")

    with session_scope(get_engine()) as session:
        modelos = []
        for release_id in ids:
            perfil = perfil_do_modelo(session, release_id)
            if perfil is None:
                continue
            endpoints = endpoints_do_release(session, release_id)
            precos = precos_do_release(session, release_id)
            componentes: dict[str, dict[str, Any]] = {}
            for leitura in precos:
                if leitura["escopo"] != "modelo":
                    continue
                for componente in leitura["componentes"]:
                    componentes.setdefault(componente["tipo"], componente)

            leituras = [linha for linha in leituras_do_release(session, release_id)]
            do_modelo = [linha for linha in leituras if linha.scope == "modelo"]
            cenarios = {}
            for slug, cenario in PERFIS.items():
                if not do_modelo:
                    continue
                custo = custo_de_cenario(do_modelo[-1], cenario)
                cenarios[slug] = {
                    "total_usd": custo.total_usd,
                    "cobertura": custo.cobertura,
                    "completo": custo.completo,
                }

            modelos.append(
                {
                    "release_id": release_id,
                    "chave": perfil["canonical_key"],
                    "nome": perfil["display_name"],
                    "creator": perfil["creator_nome"],
                    "contexto": perfil["context_length"],
                    "open_weight": perfil["open_weight"],
                    "licenca": perfil["license"],
                    "parametros": perfil["parameter_count"],
                    "aliases": len(perfil["aliases"]),
                    "fontes": sorted({a["fonte"] for a in perfil["aliases"]}),
                    "componentes": componentes,
                    "providers": sorted({e["provider"] for e in endpoints if e["provider"]}),
                    "endpoints": len(endpoints),
                    "quantizacoes": sorted(
                        {e["quantizacao"] for e in endpoints if e["quantizacao"]}
                    ),
                    "externos": perfil["externos"][:12],
                    "proprios": perfil["proprios"],
                    "repositorios": [r["repo_id"] for r in perfil["repositorios"]],
                    "cenarios": cenarios,
                }
            )

        # Campos presentes em TODOS - o modo "so campos comuns" da secao 22.
        tipos = [set(m["componentes"]) for m in modelos]
        comuns = sorted(set.intersection(*tipos)) if tipos and all(tipos) else []
        todos = sorted({tipo for grupo in tipos for tipo in grupo})
        if so_comuns and not comuns:
            avisos.append("nenhum componente de preco e publicado para todos os modelos escolhidos")

        return {
            "modelos": modelos,
            "componentes_comuns": comuns,
            "componentes_todos": todos,
            "avisos": avisos,
        }


@api.get("/api/compare")
def compare(slugs: str = "") -> dict[str, Any]:
    """Compara modelos do catalogo lado a lado.

    Junta tres origens e diz de onde veio cada bloco: specs do catalogo,
    resultado externo (quando o nome casa por sugestao) e resultado das suas
    proprias suites (quando o modelo foi alvo de alguma execucao).
    """
    from obsv.catalog.policy import avaliar
    from obsv.db.models import (
        Attempt,
        BenchmarkObservation,
        BenchmarkVersion,
        CatalogModelSnapshot,
        ExecutionConfiguration,
        Run,
    )

    pedidos = [s.strip() for s in slugs.split(",") if s.strip()]
    if not pedidos:
        return {"models": [], "external": [], "own": []}

    with session_scope(get_engine()) as session:
        policy, _erro, pins = _policy_and_pins(session)

        modelos = []
        for slug in pedidos:
            row = session.scalar(
                select(CatalogModelSnapshot)
                .where(CatalogModelSnapshot.model_slug == slug)
                .order_by(CatalogModelSnapshot.observed_at.desc())
                .limit(1)
            )
            if row is None:
                continue
            pin = pins.get((row.source, row.model_slug))
            decisao = avaliar(row, policy, pin.state if pin else None)
            modelos.append(
                {
                    "slug": row.model_slug,
                    "source": row.source,
                    "name": row.name,
                    "context_length": row.context_length,
                    "price_prompt_usd": row.price_prompt_usd,
                    "price_completion_usd": row.price_completion_usd,
                    "pricing": row.pricing_json,
                    "modalities": row.modalities_json,
                    "supported_parameters": row.supported_parameters_json,
                    "observed_at": row.observed_at,
                    "incluido": decisao.incluido,
                    "motivo": decisao.motivo,
                }
            )

        # --- resultados externos: casamento por nome normalizado, sugerido
        normalizados = {}
        for slug in pedidos:
            normalizados[slug.lower()] = slug
            if "/" in slug:
                normalizados[slug.split("/", 1)[1].lower()] = slug

        externos = []
        for obs, version in session.execute(
            select(BenchmarkObservation, BenchmarkVersion).join(
                BenchmarkVersion,
                BenchmarkObservation.benchmark_version_id == BenchmarkVersion.id,
            )
        ).all():
            alvo = normalizados.get(obs.normalized_ref)
            if alvo is None:
                continue
            externos.append(
                {
                    "slug": alvo,
                    "benchmark": version.benchmark.slug,
                    "benchmark_name": version.benchmark.name,
                    "version": version.version_label,
                    "metric": obs.metric_name,
                    "value": obs.metric_value,
                    "reasoning_effort": obs.reasoning_effort,
                    "cost_usd_mean": obs.cost_usd_mean,
                    "source_model_ref": obs.source_model_ref,
                }
            )

        # --- resultados proprios: onde o modelo foi alvo de uma execucao
        proprios = []
        for cfg, run in session.execute(
            select(ExecutionConfiguration, Run)
            .join(Attempt, Attempt.execution_configuration_id == ExecutionConfiguration.id)
            .join(Run, Attempt.run_id == Run.id)
            .where(ExecutionConfiguration.model_slug.in_(pedidos))
            .distinct()
        ).all():
            proprios.append(
                {
                    "slug": cfg.model_slug,
                    "run_id": run.id,
                    "suite": run.suite_version.suite_slug,
                    "suite_version": run.suite_version.version,
                    "target": cfg.label,
                    "config_hash": cfg.config_hash,
                }
            )

        return {"models": modelos, "external": externos, "own": proprios}
