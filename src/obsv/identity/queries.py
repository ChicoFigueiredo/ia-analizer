"""Leitura da identidade: lista, perfil e fila de revisao.

Toda resposta daqui diz de onde veio cada bloco. Um numero sem procedencia e
exatamente o que este projeto existe para nao produzir.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from obsv.db.models import (
    Attempt,
    Benchmark,
    BenchmarkObservation,
    BenchmarkVersion,
    CatalogModelSnapshot,
    EndpointCapabilitySnapshot,
    EndpointPerformanceSnapshot,
    ExecutionConfiguration,
    IdentityCandidate,
    ModelAlias,
    ModelRelease,
    ProviderEndpoint,
    Run,
)


@dataclass
class ModeloResumo:
    id: int
    canonical_key: str
    display_name: str
    creator: str
    family: str
    release: str
    context_length: int | None
    open_weight: bool | None
    license: str | None
    aliases: int
    fontes: list[str] = field(default_factory=list)
    price_prompt_usd: float | None = None
    price_completion_usd: float | None = None
    observed_at: str | None = None


def _ultimo_snapshot(session: Session, release_ids: list[int]) -> dict[int, CatalogModelSnapshot]:
    """Fotografia mais recente do catalogo por release ja resolvido."""
    if not release_ids:
        return {}
    ultimo: dict[int, CatalogModelSnapshot] = {}
    for row in session.scalars(
        select(CatalogModelSnapshot)
        .where(CatalogModelSnapshot.model_release_id.in_(release_ids))
        .order_by(CatalogModelSnapshot.observed_at)
    ):
        ultimo[row.model_release_id] = row
    return ultimo


def lista_modelos(
    session: Session, *, search: str | None = None, limit: int = 200
) -> list[ModeloResumo]:
    consulta = select(ModelRelease).order_by(ModelRelease.canonical_key)
    if search:
        termo = f"%{search.lower()}%"
        # Busca tambem por alias: encontrar o modelo pelo nome de QUALQUER fonte
        # e o ponto do subsistema de identidade.
        ids = select(ModelAlias.model_release_id).where(
            func.lower(ModelAlias.alias_text).like(termo)
        )
        consulta = consulta.where(
            func.lower(ModelRelease.canonical_key).like(termo)
            | func.lower(ModelRelease.display_name).like(termo)
            | ModelRelease.id.in_(ids)
        )

    releases = list(session.scalars(consulta.limit(limit)))
    ids = [r.id for r in releases]
    snapshots = _ultimo_snapshot(session, ids)

    contagem = dict(
        session.execute(
            select(ModelAlias.model_release_id, func.count(ModelAlias.id))
            .where(ModelAlias.model_release_id.in_(ids))
            .group_by(ModelAlias.model_release_id)
        ).all()
    )
    fontes: dict[int, set[str]] = {}
    for release_id, alias in session.execute(
        select(ModelAlias.model_release_id, ModelAlias).where(ModelAlias.model_release_id.in_(ids))
    ).all():
        fontes.setdefault(release_id, set()).add(alias.source.slug)

    saida = []
    for release in releases:
        snap = snapshots.get(release.id)
        saida.append(
            ModeloResumo(
                id=release.id,
                canonical_key=release.canonical_key,
                display_name=release.display_name,
                creator=release.family.creator.slug,
                family=release.family.slug,
                release=release.release_slug,
                context_length=release.context_length or (snap.context_length if snap else None),
                open_weight=release.open_weight,
                license=release.license,
                aliases=contagem.get(release.id, 0),
                fontes=sorted(fontes.get(release.id, set())),
                price_prompt_usd=snap.price_prompt_usd if snap else None,
                price_completion_usd=snap.price_completion_usd if snap else None,
                observed_at=snap.observed_at if snap else None,
            )
        )
    return saida


def alias_de_release(session: Session, release_id: int) -> list[dict]:
    linhas = session.scalars(
        select(ModelAlias).where(ModelAlias.model_release_id == release_id).order_by(ModelAlias.id)
    )
    return [
        {
            "id": alias.id,
            "fonte": alias.source.slug,
            "alias": alias.alias_text,
            "normalizado": alias.normalized_alias,
            "temporal": alias.is_temporal,
            "confianca": alias.confidence,
            "metodo": alias.match_method,
            "revisao": alias.review_status,
            "revisado_por": alias.reviewed_by,
            "revisado_em": alias.reviewed_at,
            "fora_da_identidade": alias.hints_json,
            "id_da_fonte": alias.entity.entity_id if alias.entity else None,
        }
        for alias in linhas
    ]


def endpoints_do_release(session: Session, release_id: int) -> list[dict]:
    """Quem serve este modelo, com a ultima capacidade e a ultima performance.

    Quantizacao, regiao e tier aparecem AQUI, nunca na identidade do modelo:
    `deepseek-chat` em fp4 e em fp8 e o mesmo modelo servido de dois jeitos.
    """
    endpoints = list(
        session.scalars(
            select(ProviderEndpoint)
            .where(ProviderEndpoint.model_release_id == release_id)
            .order_by(ProviderEndpoint.model_slug, ProviderEndpoint.source_endpoint_id)
        )
    )
    if not endpoints:
        return []

    ids = [e.id for e in endpoints]
    capacidade: dict[int, EndpointCapabilitySnapshot] = {}
    for linha in session.scalars(
        select(EndpointCapabilitySnapshot)
        .where(EndpointCapabilitySnapshot.provider_endpoint_id.in_(ids))
        .order_by(EndpointCapabilitySnapshot.observed_at)
    ):
        capacidade[linha.provider_endpoint_id] = linha

    desempenho: dict[int, EndpointPerformanceSnapshot] = {}
    for linha in session.scalars(
        select(EndpointPerformanceSnapshot)
        .where(EndpointPerformanceSnapshot.provider_endpoint_id.in_(ids))
        .order_by(EndpointPerformanceSnapshot.observed_at)
    ):
        desempenho[linha.provider_endpoint_id] = linha

    saida = []
    for endpoint in endpoints:
        cap = capacidade.get(endpoint.id)
        perf = desempenho.get(endpoint.id)
        preco = (cap.pricing_json if cap else {}) or {}
        saida.append(
            {
                "id": endpoint.id,
                "provider": endpoint.provider.name,
                "provider_slug": endpoint.provider.slug,
                "endpoint_id": endpoint.source_endpoint_id,
                "modelo_no_gateway": endpoint.model_slug,
                "serve": endpoint.served_model_ref,
                "regiao": endpoint.region,
                "quantizacao": endpoint.quantization,
                "service_tier": endpoint.service_tier,
                "contexto": cap.context_length if cap else None,
                "max_saida": cap.max_completion_tokens if cap else None,
                "status": cap.status if cap else None,
                "cache_implicito": cap.supports_implicit_caching if cap else None,
                "parametros": (cap.supported_parameters_json if cap else []) or [],
                # Preco como a fonte publica: strings em USD por token. A
                # normalizacao por unidade e um subsistema proprio.
                "preco": preco,
                "entrada_usd": _float(preco.get("prompt")),
                "saida_usd": _float(preco.get("completion")),
                "cache_leitura_usd": _float(preco.get("input_cache_read")),
                "cache_escrita_usd": _float(preco.get("input_cache_write")),
                "uptime_30m": perf.uptime_30m if perf else None,
                "uptime_1d": perf.uptime_1d if perf else None,
                "latencia_ms": perf.latency_ms if perf else None,
                "throughput_tps": perf.throughput_tps if perf else None,
                "observado_em": cap.observed_at if cap else endpoint.last_seen_at,
            }
        )
    return saida


def _float(valor) -> float | None:
    try:
        return None if valor is None else float(valor)
    except (TypeError, ValueError):
        return None


def repositorios_do_release(session: Session, release_id: int) -> list[dict]:
    """Repositorios de pesos abertos ligados a este modelo, por commit."""
    from obsv.db.models import RepoSnapshot

    mais_recente: dict[str, RepoSnapshot] = {}
    for linha in session.scalars(
        select(RepoSnapshot)
        .where(RepoSnapshot.model_release_id == release_id)
        .order_by(RepoSnapshot.observed_at)
    ):
        mais_recente[linha.repo_id] = linha

    return [
        {
            "repo_id": linha.repo_id,
            "revision": linha.revision,
            "autor": linha.author,
            "licenca": linha.license,
            "parametros": linha.parameter_count,
            "downloads": linha.downloads,
            "likes": linha.likes,
            "pipeline": linha.pipeline_tag,
            "biblioteca": linha.library,
            "idiomas": linha.languages_json or [],
            "base_model": linha.base_model_json or [],
            "base_model_relation": linha.base_model_relation,
            "gated": linha.gated,
            "atualizado_em": linha.last_modified,
            "observado_em": linha.observed_at,
        }
        for linha in mais_recente.values()
    ]


def perfil_do_modelo(session: Session, release_id: int) -> dict | None:
    release = session.get(ModelRelease, release_id)
    if release is None:
        return None

    snapshots = list(
        session.scalars(
            select(CatalogModelSnapshot)
            .where(CatalogModelSnapshot.model_release_id == release_id)
            .order_by(CatalogModelSnapshot.observed_at.desc())
        )
    )
    externos = [
        {
            "benchmark": bench.slug,
            "benchmark_nome": bench.name,
            "versao": version.version_label,
            "metrica": obs.metric_name,
            "valor": obs.metric_value,
            "unidade": obs.metric_unit,
            "esforco": obs.reasoning_effort,
            "harness": obs.harness,
            "custo_medio": obs.cost_usd_mean,
            "nome_na_fonte": obs.source_model_ref,
            "artefato_sha256": obs.artifact.sha256,
            "url": obs.artifact.source_url,
        }
        for obs, version, bench in session.execute(
            select(BenchmarkObservation, BenchmarkVersion, Benchmark)
            .join(
                BenchmarkVersion,
                BenchmarkObservation.benchmark_version_id == BenchmarkVersion.id,
            )
            .join(Benchmark, BenchmarkVersion.benchmark_id == Benchmark.id)
            .where(BenchmarkObservation.model_release_id == release_id)
            .order_by(BenchmarkObservation.metric_value.desc())
        ).all()
    ]
    proprios = [
        {
            "run_id": run.id,
            "suite": run.suite_version.suite_slug,
            "suite_version": run.suite_version.version,
            "alvo": cfg.label,
            "config_hash": cfg.config_hash,
            "modelo_pedido": cfg.model_slug,
        }
        for cfg, run in session.execute(
            select(ExecutionConfiguration, Run)
            .join(Attempt, Attempt.execution_configuration_id == ExecutionConfiguration.id)
            .join(Run, Attempt.run_id == Run.id)
            .where(ExecutionConfiguration.model_release_id == release_id)
            .distinct()
        ).all()
    ]

    return {
        "id": release.id,
        "canonical_key": release.canonical_key,
        "display_name": release.display_name,
        "creator": release.family.creator.slug,
        "creator_nome": release.family.creator.name,
        "family": release.family.slug,
        "family_nome": release.family.name,
        "release": release.release_slug,
        "release_date": release.release_date,
        "version_label": release.version_label,
        "open_weight": release.open_weight,
        "license": release.license,
        "parameter_count": release.parameter_count,
        "active_parameter_count": release.active_parameter_count,
        "context_length": release.context_length,
        "deprecated_at": release.deprecated_at,
        "criado_por": release.created_by,
        "criado_em": release.created_at,
        "aliases": alias_de_release(session, release_id),
        "endpoints": endpoints_do_release(session, release_id),
        "repositorios": repositorios_do_release(session, release_id),
        "catalogo": [
            {
                "fonte": s.source,
                "slug": s.model_slug,
                "nome": s.name,
                "contexto": s.context_length,
                "entrada_usd": s.price_prompt_usd,
                "saida_usd": s.price_completion_usd,
                "modalidades": s.modalities_json,
                "observado_em": s.observed_at,
                "artefato": s.artifact_path,
            }
            for s in snapshots[:20]
        ],
        "externos": externos,
        "proprios": proprios,
    }


def fila_de_revisao(session: Session, *, limit: int = 25, status: str = "pendente") -> list[dict]:
    """Aliases sem identidade resolvida, com as alternativas e a evidencia."""
    aliases = list(
        session.scalars(
            select(ModelAlias)
            .where(ModelAlias.review_status == status)
            .order_by(ModelAlias.confidence.desc().nullslast(), ModelAlias.id)
            .limit(limit)
        )
    )
    ids = [a.id for a in aliases]
    candidatos: dict[int, list[IdentityCandidate]] = {}
    if ids:
        for cand in session.scalars(
            select(IdentityCandidate)
            .where(IdentityCandidate.alias_id.in_(ids))
            .order_by(IdentityCandidate.confidence.desc())
        ):
            candidatos.setdefault(cand.alias_id, []).append(cand)

    return [
        {
            "alias_id": alias.id,
            "fonte": alias.source.slug,
            "alias": alias.alias_text,
            "normalizado": alias.normalized_alias,
            "temporal": alias.is_temporal,
            "confianca": alias.confidence,
            "metodo": alias.match_method,
            "motivo": alias.note,
            "fora_da_identidade": alias.hints_json,
            "candidatos": [
                {
                    "id": c.id,
                    "release_id": c.model_release_id,
                    "chave": c.proposed_key,
                    "confianca": c.confidence,
                    "metodo": c.match_method,
                    "justificativa": c.rationale,
                    "evidencia": c.evidence_json,
                    "proposto_por": c.proposed_by,
                }
                for c in candidatos.get(alias.id, [])
            ],
        }
        for alias in aliases
    ]


def contagem_da_fila(session: Session) -> dict[str, int]:
    linhas = session.execute(
        select(ModelAlias.review_status, func.count(ModelAlias.id)).group_by(
            ModelAlias.review_status
        )
    ).all()
    return {status: total for status, total in linhas}
