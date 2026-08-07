"""Le o que ja esta no banco e propoe identidade - sem apagar nada.

O backfill e idempotente por construcao: alias e chaveado por (fonte, texto
exato), entidade por (fonte, tipo, id da fonte), release por (familia, versao).
Rodar duas vezes nao duplica nem reescreve decisao ja tomada por uma pessoa.

O que ele NAO faz: apagar `model_slug`, `source_model_ref` ou qualquer coluna
existente. A identidade entra ao lado, nula enquanto nao houver evidencia.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from obsv.catalog.queries import latest_catalog
from obsv.db.models import (
    Benchmark,
    BenchmarkObservation,
    BenchmarkVersion,
    CatalogModelSnapshot,
    ExecutionConfiguration,
    ExternalSource,
    ModelAlias,
    ModelRelease,
    SourceEntity,
)
from obsv.db.session import utcnow_iso
from obsv.identity.parse import normalize_alias
from obsv.identity.registry import get_or_create_entity
from obsv.identity.resolve import resolve_alias


@dataclass
class BackfillReport:
    entidades: int = 0
    aliases_novos: int = 0
    aliases_existentes: int = 0
    releases: int = 0
    aprovados: int = 0
    pendentes: int = 0
    catalogo_vinculado: int = 0
    observacoes_vinculadas: int = 0
    configuracoes_vinculadas: int = 0
    avisos: list[str] = field(default_factory=list)


def get_or_create_alias(
    session: Session,
    source: ExternalSource,
    alias_text: str,
    *,
    entity: SourceEntity | None = None,
) -> tuple[ModelAlias, bool]:
    """O texto EXATO da fonte vira uma linha. Nunca reescrito, nunca traduzido."""
    row = session.scalar(
        select(ModelAlias).where(
            ModelAlias.source_id == source.id, ModelAlias.alias_text == alias_text
        )
    )
    if row is not None:
        if entity is not None and row.source_entity_id is None:
            row.source_entity_id = entity.id
        return row, False

    row = ModelAlias(
        source_id=source.id,
        source_entity_id=entity.id if entity else None,
        alias_text=alias_text,
        normalized_alias=normalize_alias(alias_text),
        review_status="pendente",
        created_at=utcnow_iso(),
    )
    session.add(row)
    session.flush()
    return row, True


def _fontes(session: Session) -> dict[str, ExternalSource]:
    return {s.slug: s for s in session.scalars(select(ExternalSource))}


def _do_catalogo(session: Session, fontes: dict[str, ExternalSource], rel: BackfillReport) -> None:
    for row in latest_catalog(session):
        source = fontes.get(row.source)
        if source is None:
            rel.avisos.append(f"fonte {row.source!r} nao registrada em external_source")
            continue
        entity = get_or_create_entity(
            session,
            source,
            row.model_slug,
            display_name=row.name,
            payload={"context_length": row.context_length},
        )
        rel.entidades += 1
        alias, novo = get_or_create_alias(session, source, row.model_slug, entity=entity)
        rel.aliases_novos += int(novo)
        rel.aliases_existentes += int(not novo)
        resolve_alias(session, alias, permitir_criar=True, context_length=row.context_length)


def _dos_benchmarks(
    session: Session, fontes: dict[str, ExternalSource], rel: BackfillReport
) -> None:
    vistos: set[tuple[int, str]] = set()
    linhas = session.execute(
        select(BenchmarkObservation.source_model_ref, Benchmark.source_id)
        .join(
            BenchmarkVersion,
            BenchmarkObservation.benchmark_version_id == BenchmarkVersion.id,
        )
        .join(Benchmark, BenchmarkVersion.benchmark_id == Benchmark.id)
        .distinct()
    ).all()
    por_id = {s.id: s for s in fontes.values()}
    for ref, source_id in linhas:
        if (source_id, ref) in vistos:
            continue
        vistos.add((source_id, ref))
        source = por_id.get(source_id)
        if source is None:
            continue
        entity = get_or_create_entity(session, source, ref)
        rel.entidades += 1
        alias, novo = get_or_create_alias(session, source, ref, entity=entity)
        rel.aliases_novos += int(novo)
        rel.aliases_existentes += int(not novo)
        # Se o nome vier sem fabricante - o caso do DeepSWE - `register_structured`
        # nao dispara e o alias so casa com release ja conhecido. Nomes de
        # benchmark nunca fundam release novo.
        resolve_alias(session, alias, permitir_criar=True)


def _vincula(session: Session, rel: BackfillReport) -> None:
    """Propaga o vinculo aprovado para as tabelas que ja existiam."""
    aprovados = {
        (alias.source.slug, alias.alias_text): alias
        for alias in session.scalars(
            select(ModelAlias).where(
                ModelAlias.review_status == "aprovado", ModelAlias.model_release_id.is_not(None)
            )
        )
    }

    for snapshot in session.scalars(select(CatalogModelSnapshot)):
        alias = aprovados.get((snapshot.source, snapshot.model_slug))
        if alias is None:
            continue
        if snapshot.model_release_id != alias.model_release_id:
            snapshot.model_release_id = alias.model_release_id
            rel.catalogo_vinculado += 1
        if snapshot.source_entity_id is None:
            snapshot.source_entity_id = alias.source_entity_id

    por_fonte: dict[int, dict[str, ModelAlias]] = {}
    for alias in aprovados.values():
        por_fonte.setdefault(alias.source_id, {})[alias.alias_text] = alias

    for obs, source_id in session.execute(
        select(BenchmarkObservation, Benchmark.source_id)
        .join(BenchmarkVersion, BenchmarkObservation.benchmark_version_id == BenchmarkVersion.id)
        .join(Benchmark, BenchmarkVersion.benchmark_id == Benchmark.id)
    ).all():
        alias = por_fonte.get(source_id, {}).get(obs.source_model_ref)
        if alias is None:
            continue
        if obs.model_release_id != alias.model_release_id:
            obs.model_release_id = alias.model_release_id
            rel.observacoes_vinculadas += 1
        if obs.source_entity_id is None:
            obs.source_entity_id = alias.source_entity_id

    # As configuracoes de execucao apontam para o slug do gateway usado na
    # chamada; o alias do gateway ja resolve isso.
    por_slug = {
        alias.alias_text: alias for alias in aprovados.values() if alias.source.slug == "openrouter"
    }
    for cfg in session.scalars(select(ExecutionConfiguration)):
        alias = por_slug.get(cfg.model_slug)
        if alias is None or cfg.model_release_id == alias.model_release_id:
            continue
        cfg.model_release_id = alias.model_release_id
        rel.configuracoes_vinculadas += 1


def backfill(session: Session) -> BackfillReport:
    rel = BackfillReport()
    fontes = _fontes(session)
    if not fontes:
        rel.avisos.append("nenhuma fonte coletada ainda - rode `obsv collect all` primeiro")
        return rel

    _do_catalogo(session, fontes, rel)
    _dos_benchmarks(session, fontes, rel)
    session.flush()
    _vincula(session, rel)

    rel.releases = session.scalar(select(func.count(ModelRelease.id))) or 0
    rel.aprovados = (
        session.scalar(
            select(func.count(ModelAlias.id)).where(ModelAlias.review_status == "aprovado")
        )
        or 0
    )
    rel.pendentes = (
        session.scalar(
            select(func.count(ModelAlias.id)).where(ModelAlias.review_status == "pendente")
        )
        or 0
    )
    return rel
