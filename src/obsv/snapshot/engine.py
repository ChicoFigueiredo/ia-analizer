"""O botao ATUALIZAR FOTOGRAFIA.

Os passos da secao 9.1 da especificacao, na ordem: cria a fotografia, congela as
fontes habilitadas, coleta, guarda o bruto, normaliza, resolve identidade,
calcula o diff e publica.

A regra mais importante nao esta em nenhum passo: **uma fonte que falha nao pode
fazer o dado anterior desaparecer**. Ela vira uma linha com status `failed` e
motivo, a fotografia inteira vira `partial`, e o valor antigo continua na tela -
marcado como velho, com a data da ultima coleta que deu certo.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy import select, update
from sqlalchemy.engine import Engine

from obsv.collect import COLLECTORS, PENDING_SOURCES, ensure_sources
from obsv.core.settings import Settings, get_settings
from obsv.db.models import (
    BenchmarkObservation,
    CatalogModelSnapshot,
    EndpointCapabilitySnapshot,
    ExternalSource,
    SnapshotRun,
    SnapshotSourceRun,
    SourceArtifact,
)
from obsv.db.session import get_engine, session_scope, utcnow_iso
from obsv.snapshot.diff import calcular_diff

COLLECTOR_VERSION = "obsv-snapshot/0.1.0"

ESTADOS = ("queued", "running", "partial", "completed", "failed", "cancelled", "published")


@dataclass
class FonteNoSnapshot:
    slug: str
    status: str
    records: int = 0
    inserted: int = 0
    changed: bool = False
    error: str | None = None
    warnings: list[str] = field(default_factory=list)


@dataclass
class SnapshotReport:
    snapshot_id: int
    status: str
    fontes: list[FonteNoSnapshot] = field(default_factory=list)
    mudancas: int = 0
    primeira_fotografia: bool = False
    anterior_id: int | None = None

    @property
    def falhas(self) -> list[FonteNoSnapshot]:
        return [f for f in self.fontes if f.status == "failed"]


def _fontes_congeladas(session, only: list[str] | None) -> list[tuple[str, bool, str | None]]:
    """(slug, coletavel, motivo). Congelar a lista e o passo 2 da secao 9.1."""
    ensure_sources(session)
    registradas = {s.slug: s for s in session.scalars(select(ExternalSource))}
    saida: list[tuple[str, bool, str | None]] = []

    for slug in sorted(COLLECTORS):
        fonte = registradas.get(COLLECTORS[slug][0].slug)
        if only and slug not in only:
            continue
        if fonte is not None and not fonte.enabled:
            saida.append((slug, False, "fonte desabilitada"))
            continue
        spec = COLLECTORS[slug][0]
        if spec.requires_auth and not os.getenv(spec.auth_env_var or ""):
            saida.append((slug, False, f"NEEDS_AUTH: defina {spec.auth_env_var}"))
            continue
        saida.append((slug, True, None))

    for spec in PENDING_SOURCES:
        if only and spec.slug not in only:
            continue
        if spec.slug in COLLECTORS:
            continue
        motivo = (
            f"NEEDS_AUTH: defina {spec.auth_env_var}"
            if spec.requires_auth and not os.getenv(spec.auth_env_var or "")
            else "coletor ainda nao implementado"
        )
        saida.append((spec.slug, False, motivo))
    return saida


def _marca_artefatos(session, snapshot_id: int, source_slug: str) -> None:
    """Carimba com a fotografia tudo que esta coleta acabou de trazer."""
    fonte = session.scalar(select(ExternalSource).where(ExternalSource.slug == source_slug))
    if fonte is None:
        return
    session.execute(
        update(SourceArtifact)
        .where(SourceArtifact.source_id == fonte.id, SourceArtifact.snapshot_id.is_(None))
        .values(snapshot_id=snapshot_id, license=fonte.license)
    )
    session.execute(
        update(CatalogModelSnapshot)
        .where(
            CatalogModelSnapshot.source == source_slug,
            CatalogModelSnapshot.snapshot_id.is_(None),
        )
        .values(snapshot_id=snapshot_id, valid_from=utcnow_iso())
    )
    ids_de_artefato = select(SourceArtifact.id).where(SourceArtifact.source_id == fonte.id)
    session.execute(
        update(BenchmarkObservation)
        .where(
            BenchmarkObservation.snapshot_id.is_(None),
            BenchmarkObservation.source_artifact_id.in_(ids_de_artefato),
        )
        .values(snapshot_id=snapshot_id)
    )


def _fecha_validade(session, snapshot_id: int) -> None:
    """A fotografia nova encerra a validade da anterior, sem apagar nada."""
    agora = utcnow_iso()
    session.execute(
        update(CatalogModelSnapshot)
        .where(
            CatalogModelSnapshot.snapshot_id.is_not(None),
            CatalogModelSnapshot.snapshot_id != snapshot_id,
            CatalogModelSnapshot.valid_to.is_(None),
        )
        .values(valid_to=agora)
    )


def _janela(session, desde: str) -> set[str]:
    return set(
        session.scalars(
            select(EndpointCapabilitySnapshot.observed_at)
            .where(EndpointCapabilitySnapshot.observed_at >= desde)
            .distinct()
        )
    )


async def run_snapshot(
    engine: Engine | None = None,
    *,
    settings: Settings | None = None,
    only: list[str] | None = None,
    initiated_by: str = "cli",
    endpoints_limit: int = 25,
    on_progress: Callable[[str, str], None] | None = None,
) -> SnapshotReport:
    settings = settings or get_settings()
    engine = engine or get_engine(settings)
    inicio = utcnow_iso()

    with session_scope(engine) as session:
        snapshot = SnapshotRun(
            status="queued",
            initiated_by=initiated_by,
            collector_version=COLLECTOR_VERSION,
            started_at=inicio,
        )
        session.add(snapshot)
        session.flush()
        snapshot_id = snapshot.id

        # A fotografia anterior e a ultima PUBLICADA - o que inclui as parciais,
        # porque uma fonte que falhou nao invalida o que as outras trouxeram.
        anterior = session.scalar(
            select(SnapshotRun)
            .where(SnapshotRun.id != snapshot_id, SnapshotRun.published_at.is_not(None))
            .order_by(SnapshotRun.id.desc())
            .limit(1)
        )
        anterior_id = anterior.id if anterior else None
        janela_antiga = _janela(session, anterior.started_at) if anterior else set()

        congeladas = _fontes_congeladas(session, only)
        snapshot.sources_total = len(congeladas)
        snapshot.status = "running"
        for slug, coletavel, motivo in congeladas:
            session.add(
                SnapshotSourceRun(
                    snapshot_id=snapshot_id,
                    source_slug=slug,
                    status="queued" if coletavel else "skipped",
                    error=motivo,
                )
            )

    report = SnapshotReport(snapshot_id=snapshot_id, status="running", anterior_id=anterior_id)

    for slug, coletavel, motivo in congeladas:
        if not coletavel:
            report.fontes.append(FonteNoSnapshot(slug=slug, status="skipped", error=motivo))
            if on_progress:
                on_progress(slug, f"pulada — {motivo}")
            continue

        if on_progress:
            on_progress(slug, "coletando…")
        kwargs = {"settings": settings}
        if slug == "openrouter-endpoints":
            kwargs["limit"] = endpoints_limit

        with session_scope(engine) as session:
            linha = session.scalar(
                select(SnapshotSourceRun).where(
                    SnapshotSourceRun.snapshot_id == snapshot_id,
                    SnapshotSourceRun.source_slug == slug,
                )
            )
            linha.status = "running"
            linha.started_at = utcnow_iso()
            fonte = session.scalar(select(ExternalSource).where(ExternalSource.slug == slug))
            if fonte is not None:
                fonte.last_attempt_at = utcnow_iso()
                linha.source_id = fonte.id

        estado = FonteNoSnapshot(slug=slug, status="ok")
        try:
            with session_scope(engine) as session:
                _spec, fn, _desc = COLLECTORS[slug]
                resultado = await fn(session, **kwargs)
                estado.records = resultado.records
                estado.inserted = resultado.inserted
                estado.changed = resultado.changed
                estado.warnings = list(resultado.warnings)
        except Exception as exc:  # noqa: BLE001 - uma fonte nao derruba a fotografia
            estado.status = "failed"
            estado.error = f"{type(exc).__name__}: {exc}"

        with session_scope(engine) as session:
            linha = session.scalar(
                select(SnapshotSourceRun).where(
                    SnapshotSourceRun.snapshot_id == snapshot_id,
                    SnapshotSourceRun.source_slug == slug,
                )
            )
            linha.status = estado.status
            linha.finished_at = utcnow_iso()
            linha.records = estado.records
            linha.inserted = estado.inserted
            linha.changed = estado.changed
            linha.error = estado.error
            linha.warnings_json = estado.warnings

            fonte = session.scalar(select(ExternalSource).where(ExternalSource.slug == slug))
            if fonte is not None:
                if estado.status == "ok":
                    fonte.last_success_at = utcnow_iso()
                    fonte.last_error = None
                    _marca_artefatos(session, snapshot_id, slug)
                else:
                    # O dado antigo permanece. So o "quando foi visto" e que nao avanca.
                    fonte.last_error = estado.error

        report.fontes.append(estado)
        if on_progress:
            on_progress(slug, estado.error or f"{estado.records} registros")

    with session_scope(engine) as session:
        janela_nova = _janela(session, inicio)
        # So entram no diff as fontes que trouxeram payload NOVO. Payload
        # identico, falha ou ausencia de credencial nao viram remocao.
        com_dado_novo = {
            COLLECTORS[f.slug][0].slug
            for f in report.fontes
            if f.status == "ok" and f.changed and f.slug in COLLECTORS
        }
        diff = calcular_diff(
            session,
            snapshot_id,
            anterior_id,
            janela_nova=janela_nova,
            janela_antiga=janela_antiga,
            fontes_com_dado_novo=com_dado_novo,
        )
        ok = sum(1 for f in report.fontes if f.status == "ok")
        falhas = sum(1 for f in report.fontes if f.status == "failed")
        puladas = sum(1 for f in report.fontes if f.status == "skipped")

        if ok == 0:
            status = "failed"
        elif falhas or puladas:
            status = "partial"
        else:
            status = "completed"

        snapshot = session.get(SnapshotRun, snapshot_id)
        snapshot.status = status
        snapshot.sources_ok = ok
        snapshot.sources_failed = falhas
        snapshot.sources_skipped = puladas
        snapshot.changes = diff.total
        snapshot.finished_at = utcnow_iso()
        if status in {"completed", "partial"}:
            # Publicar e o passo que torna a fotografia comparavel: e a partir
            # daqui que a proxima vai calcular o diff contra ela.
            snapshot.published_at = utcnow_iso()
            _fecha_validade(session, snapshot_id)

        report.status = status
        report.mudancas = diff.total
        report.primeira_fotografia = diff.primeira_fotografia

    return report
