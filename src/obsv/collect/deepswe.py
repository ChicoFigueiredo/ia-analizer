"""Coletor do DeepSWE (leaderboard publico de codigo agentico).

O JSON e usavel direto, sem navegador. Cada linha do leaderboard e uma
configuracao - `harness + model + reasoning_effort` - e nao um modelo. Isso
espelha exatamente a decisao central do motor local: `claude-opus-5 high` e
`claude-opus-5 max` sao dois pontos, nunca um.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from obsv.collect.base import (
    CollectReport,
    SourceSpec,
    as_float,
    fetch_artifact,
    get_or_create_source,
    normalize_ref,
)
from obsv.core.settings import Settings, get_settings
from obsv.db.models import Benchmark, BenchmarkObservation, BenchmarkVersion
from obsv.db.session import utcnow_iso

SPEC = SourceSpec(
    slug="deepswe",
    name="DeepSWE (Datacurve)",
    source_type="json_publico",
    base_url="https://deepswe.datacurve.ai/",
    terms_url="https://deepswe.datacurve.ai/",
    attribution_required=True,
    attribution_text="Dados do leaderboard público DeepSWE, por Datacurve.",
    notes="JSON publico, sem autenticacao.",
    access_method="json_publico",
    requires_auth=False,
    cadence_seconds=86_400,
)

LEADERBOARD_URL = "https://deepswe.datacurve.ai/artifacts/v1.1/leaderboard-live.json"

BENCHMARK_SLUG = "deepswe"

# metrica -> (unidade, maior e melhor)
METRICS: dict[str, tuple[str, bool]] = {
    "pass_at_1": ("ratio", True),
    "pass_at_4": ("ratio", True),
}


def _version_label(payload: dict[str, Any]) -> str:
    generated = payload.get("generated_at") or ""
    return f"live-{generated[:10]}" if generated else "live"


def _identidade(session: Session, source, model_ref: str) -> tuple[int | None, int | None]:
    """Alias + entidade da fonte, resolvendo o que a regra resolve sozinha."""
    from obsv.identity import get_or_create_alias, get_or_create_entity, resolve_alias

    entity = get_or_create_entity(session, source, model_ref)
    alias, _novo = get_or_create_alias(session, source, model_ref, entity=entity)
    if alias.model_release_id is None and alias.review_status == "pendente":
        resolve_alias(session, alias, permitir_criar=True)
    return alias.model_release_id, entity.id


async def collect_deepswe(
    session: Session,
    *,
    settings: Settings | None = None,
    client: httpx.AsyncClient | None = None,
    url: str = LEADERBOARD_URL,
) -> CollectReport:
    settings = settings or get_settings()
    own_client = client is None
    client = client or httpx.AsyncClient(timeout=60.0)

    source = get_or_create_source(session, SPEC)
    try:
        artifact, content, changed = await fetch_artifact(
            session, source, url, client=client, settings=settings
        )
    finally:
        if own_client:
            await client.aclose()

    report = CollectReport(
        source=SPEC.slug,
        fetched_at=artifact.fetched_at,
        changed=changed,
        artifact_path=artifact.storage_path,
        artifact_sha256=artifact.sha256,
    )

    payload = json.loads(content)
    rows = payload.get("rows") or []
    report.records = len(rows)

    if not changed:
        report.warnings.append("conteudo identico ao ultimo artefato - nada novo para importar.")
        return report

    benchmark = session.scalar(select(Benchmark).where(Benchmark.slug == BENCHMARK_SLUG))
    if benchmark is None:
        benchmark = Benchmark(
            source_id=source.id,
            slug=BENCHMARK_SLUG,
            name="DeepSWE",
            category="codigo-agentico",
            modality="text",
            official_url="https://deepswe.datacurve.ai/",
            description=payload.get("scope"),
        )
        session.add(benchmark)
        session.flush()

    label = _version_label(payload)
    version = session.scalar(
        select(BenchmarkVersion).where(
            BenchmarkVersion.benchmark_id == benchmark.id,
            BenchmarkVersion.version_label == label,
        )
    )
    if version is None:
        version = BenchmarkVersion(
            benchmark_id=benchmark.id,
            version_label=label,
            methodology=payload.get("scope"),
            unit_note=payload.get("unit"),
            task_count=payload.get("n_tasks_in_set"),
            generated_at=payload.get("generated_at"),
        )
        session.add(version)
        session.flush()

    observed_at = utcnow_iso()
    for row in rows:
        model_ref = row.get("model")
        if not model_ref:
            report.warnings.append("linha sem `model`, ignorada")
            continue
        config_label = row.get("config") or model_ref
        # A identidade e resolvida NA COLETA, nao so no backfill: sem isso, toda
        # atualizacao do leaderboard reintroduz linhas orfas e o ranking volta a
        # mostrar o nome da fonte ate alguem lembrar de rodar o backfill.
        release_id, entity_id = _identidade(session, source, model_ref)

        for metric_name, (unit, higher_is_better) in METRICS.items():
            value = as_float(row.get(metric_name))
            if value is None:
                continue
            session.add(
                BenchmarkObservation(
                    benchmark_version_id=version.id,
                    source_artifact_id=artifact.id,
                    source_model_ref=model_ref,
                    normalized_ref=normalize_ref(model_ref),
                    model_release_id=release_id,
                    source_entity_id=entity_id,
                    config_label=config_label,
                    harness=row.get("harness"),
                    reasoning_effort=row.get("reasoning_effort"),
                    metric_name=metric_name,
                    metric_value=value,
                    metric_unit=unit,
                    higher_is_better=higher_is_better,
                    # O intervalo de confianca so acompanha o pass@1, que e a
                    # metrica que a fonte calcula com repeticoes.
                    ci_low=as_float(row.get("ci_lo")) if metric_name == "pass_at_1" else None,
                    ci_high=as_float(row.get("ci_hi")) if metric_name == "pass_at_1" else None,
                    ci_method=row.get("ci_method") if metric_name == "pass_at_1" else None,
                    sample_count=row.get("n_attempted"),
                    task_count=row.get("n_tasks_attempted"),
                    runs=row.get("n_runs"),
                    cost_usd_mean=as_float(row.get("mean_cost_usd")),
                    cost_usd_median=as_float(row.get("median_cost_usd")),
                    input_tokens_mean=as_float(row.get("mean_input_tokens")),
                    output_tokens_mean=as_float(row.get("mean_output_tokens")),
                    duration_seconds_mean=as_float(row.get("mean_duration_seconds")),
                    agent_steps_mean=as_float(row.get("mean_agent_steps")),
                    reported_by="deepswe",
                    verification_status="fonte-primaria",
                    extra_json={
                        k: row.get(k)
                        for k in (
                            "pass_rate",
                            "n_passed",
                            "n_tasks_passed_any",
                            "median_peak_context_tokens",
                            "median_output_tokens_to_pass",
                            "source",
                        )
                        if row.get(k) is not None
                    },
                    observed_at=observed_at,
                )
            )
            report.inserted += 1

    session.commit()
    return report
