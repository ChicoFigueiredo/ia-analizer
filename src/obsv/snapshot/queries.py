"""Leitura das fotografias e da saude das fontes."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from obsv.db.models import (
    ExternalSource,
    SnapshotChange,
    SnapshotRun,
    SnapshotSourceRun,
    SourceArtifact,
)

# Sem cadencia declarada, o dado envelhece em dois dias.
STALE_PADRAO_SEGUNDOS = 48 * 3600


def _idade_em_segundos(quando: str | None) -> float | None:
    if not quando:
        return None
    try:
        marca = datetime.fromisoformat(quando)
    except ValueError:
        return None
    if marca.tzinfo is None:
        marca = marca.replace(tzinfo=UTC)
    return (datetime.now(UTC) - marca).total_seconds()


def _resumo(session: Session, snapshot: SnapshotRun) -> dict:
    return {
        "id": snapshot.id,
        "status": snapshot.status,
        "iniciado_por": snapshot.initiated_by,
        "coletor": snapshot.collector_version,
        "started_at": snapshot.started_at,
        "finished_at": snapshot.finished_at,
        "published_at": snapshot.published_at,
        "fontes_total": snapshot.sources_total,
        "fontes_ok": snapshot.sources_ok,
        "fontes_falharam": snapshot.sources_failed,
        "fontes_puladas": snapshot.sources_skipped,
        "mudancas": snapshot.changes,
        "notas": snapshot.notes,
    }


def lista_snapshots(session: Session, *, limit: int = 30) -> list[dict]:
    return [
        _resumo(session, s)
        for s in session.scalars(select(SnapshotRun).order_by(SnapshotRun.id.desc()).limit(limit))
    ]


def detalhe_snapshot(session: Session, snapshot_id: int) -> dict | None:
    snapshot = session.get(SnapshotRun, snapshot_id)
    if snapshot is None:
        return None

    fontes = [
        {
            "fonte": linha.source_slug,
            "status": linha.status,
            "started_at": linha.started_at,
            "finished_at": linha.finished_at,
            "registros": linha.records,
            "inseridos": linha.inserted,
            "mudou": linha.changed,
            "erro": linha.error,
            "avisos": linha.warnings_json or [],
        }
        for linha in session.scalars(
            select(SnapshotSourceRun)
            .where(SnapshotSourceRun.snapshot_id == snapshot_id)
            .order_by(SnapshotSourceRun.source_slug)
        )
    ]

    por_severidade = dict(
        session.execute(
            select(SnapshotChange.severity, func.count(SnapshotChange.id))
            .where(SnapshotChange.snapshot_id == snapshot_id)
            .group_by(SnapshotChange.severity)
        ).all()
    )
    por_tipo = dict(
        session.execute(
            select(SnapshotChange.entity_type, func.count(SnapshotChange.id))
            .where(SnapshotChange.snapshot_id == snapshot_id)
            .group_by(SnapshotChange.entity_type)
        ).all()
    )
    artefatos = session.scalar(
        select(func.count(SourceArtifact.id)).where(SourceArtifact.snapshot_id == snapshot_id)
    )

    return {
        **_resumo(session, snapshot),
        "fontes": fontes,
        "artefatos": artefatos or 0,
        "mudancas_por_severidade": por_severidade,
        "mudancas_por_tipo": por_tipo,
    }


def mudancas(
    session: Session,
    snapshot_id: int,
    *,
    severity: str | None = None,
    entity_type: str | None = None,
    limit: int = 200,
) -> list[dict]:
    consulta = select(SnapshotChange).where(SnapshotChange.snapshot_id == snapshot_id)
    if severity:
        consulta = consulta.where(SnapshotChange.severity == severity)
    if entity_type:
        consulta = consulta.where(SnapshotChange.entity_type == entity_type)

    ordem = {"alta": 0, "media": 1, "info": 2}
    linhas = list(session.scalars(consulta.limit(limit)))
    linhas.sort(key=lambda m: (ordem.get(m.severity, 9), m.entity_type, m.entity_key))
    return [
        {
            "id": m.id,
            "tipo": m.entity_type,
            "chave": m.entity_key,
            "fonte": m.source_slug,
            "campo": m.field_path,
            "mudanca": m.change_type,
            "severidade": m.severity,
            "antes": (m.old_value_json or {}).get("valor"),
            "depois": (m.new_value_json or {}).get("valor"),
            "pct": m.pct,
            "snapshot_de": m.snapshot_from,
        }
        for m in linhas
    ]


def estado_das_fontes(session: Session) -> list[dict]:
    """Saude por fonte, unindo o registro do codigo com o que ja foi coletado.

    A lista sai do REGISTRO, nao do banco: uma fonte que nunca foi coletada -
    porque falta credencial ou porque o coletor ainda nao existe - precisa
    aparecer assim mesmo. Lista que esconde o que falta parece completa.
    """
    import os

    from obsv.collect import COLLECTORS, PENDING_SOURCES

    registro: dict[str, tuple] = {}
    for slug, (spec, _fn, desc) in COLLECTORS.items():
        registro.setdefault(spec.slug, (spec, desc, True))
        if slug != spec.slug:
            # Coletores que compartilham a mesma fonte (catalogo e endpoints do
            # OpenRouter) somam o que trazem.
            spec_atual, desc_atual, tem = registro[spec.slug]
            registro[spec.slug] = (spec_atual, f"{desc_atual}; {desc}", tem)
    for spec in PENDING_SOURCES:
        registro.setdefault(spec.slug, (spec, spec.notes, False))

    linhas = {f.slug: f for f in session.scalars(select(ExternalSource))}

    saida = []
    for slug in sorted(set(registro) | set(linhas)):
        spec, traz, tem_coletor = registro.get(slug, (None, None, False))
        fonte = linhas.get(slug)

        exige_auth = fonte.requires_auth if fonte else (spec.requires_auth if spec else False)
        env = (fonte.auth_env_var if fonte else None) or (spec.auth_env_var if spec else None)
        chave_ok = not exige_auth or bool(os.getenv(env or ""))

        idade = _idade_em_segundos(fonte.last_success_at if fonte else None)
        cadencia = (fonte.cadence_seconds if fonte else None) or (
            spec.cadence_seconds if spec else None
        )
        limite = (fonte.stale_after_seconds if fonte else None) or (
            cadencia * 2 if cadencia else STALE_PADRAO_SEGUNDOS
        )

        if exige_auth and not chave_ok:
            estado = "needs_auth"
        elif not tem_coletor:
            estado = "sem_coletor"
        elif fonte is None or fonte.last_success_at is None:
            estado = "nunca_coletada"
        elif idade is not None and idade > limite:
            estado = "stale"
        elif fonte.last_error:
            estado = "com_erro"
        else:
            estado = "ok"

        ultimo = None
        if fonte is not None:
            ultimo = session.scalar(
                select(SourceArtifact)
                .where(SourceArtifact.source_id == fonte.id)
                .order_by(SourceArtifact.id.desc())
                .limit(1)
            )

        saida.append(
            {
                "slug": slug,
                "nome": (fonte.name if fonte else None) or (spec.name if spec else slug),
                "traz": traz or (fonte.notes if fonte else None),
                "estado": estado,
                "habilitada": fonte.enabled if fonte else True,
                "acesso": (fonte.access_method if fonte else None)
                or (spec.access_method if spec else None),
                "exige_auth": exige_auth,
                # Nunca o valor: so o NOME da variavel e se ela existe.
                "auth_env_var": env,
                "auth_configurada": chave_ok if exige_auth else None,
                "cadencia_segundos": cadencia,
                "stale_apos_segundos": limite,
                "idade_segundos": idade,
                "ultima_tentativa": fonte.last_attempt_at if fonte else None,
                "ultimo_sucesso": fonte.last_success_at if fonte else None,
                "ultimo_erro": fonte.last_error if fonte else None,
                "retry_after": fonte.retry_after if fonte else None,
                "rate_limit": (fonte.rate_limit_note if fonte else None)
                or (spec.rate_limit_note if spec else None),
                "atribuicao_obrigatoria": fonte.attribution_required
                if fonte
                else (spec.attribution_required if spec else False),
                "atribuicao": (fonte.attribution_text if fonte else None)
                or (spec.attribution_text if spec else None),
                "termos_url": (fonte.terms_url if fonte else None)
                or (spec.terms_url if spec else None),
                "licenca": (fonte.license if fonte else None) or (spec.license if spec else None),
                "base_url": (fonte.base_url if fonte else None)
                or (spec.base_url if spec else None),
                "ultimo_artefato": ultimo.storage_path if ultimo else None,
                "ultimo_sha256": ultimo.sha256 if ultimo else None,
            }
        )
    return saida


def snapshot_para_data(session: Session, quando: str) -> dict | None:
    """A fotografia publicada mais recente ate a data - o seletor "as of"."""
    snapshot = session.scalar(
        select(SnapshotRun)
        .where(
            SnapshotRun.published_at.is_not(None),
            SnapshotRun.started_at <= quando,
        )
        .order_by(SnapshotRun.started_at.desc())
        .limit(1)
    )
    return _resumo(session, snapshot) if snapshot else None
