"""Agendador local: tira fotografia quando a cadencia da fonte vence.

Duas decisoes que carregam este arquivo:

1. **O agendador usa o MESMO pipeline do botao.** Se ele tivesse um caminho
   proprio, os dois divergiriam - e o dado agendado passaria a ter regras
   diferentes do dado coletado a mao, o que e a receita para "no painel esta
   certo, mas no relatorio nao".

2. **So coleta o que venceu.** Uma fonte com cadencia de 24h nao e consultada de
   hora em hora so porque o processo esta rodando; respeitar a cadencia
   declarada e respeitar o rate limit da fonte.

Sem dependencia nova: um laco assincrono resolve, e um laco de 40 linhas que se
le inteiro e melhor do que um agendador que ninguem configura.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.engine import Engine

from obsv.collect import COLLECTORS, ensure_sources
from obsv.core.settings import Settings, get_settings
from obsv.db.models import ExternalSource
from obsv.db.session import get_engine, session_scope, utcnow_iso
from obsv.snapshot.engine import run_snapshot

INTERVALO_PADRAO = 300  # de quanto em quanto tempo o laco verifica o relogio
CADENCIA_PADRAO = 21_600  # 6h, quando a fonte nao declara


@dataclass
class Vencida:
    slug: str
    motivo: str
    idade_segundos: float | None = None


@dataclass
class CicloReport:
    verificadas: int = 0
    vencidas: list[Vencida] = field(default_factory=list)
    snapshot_id: int | None = None
    status: str | None = None
    mudancas: int = 0

    @property
    def coletou(self) -> bool:
        return self.snapshot_id is not None


def _idade(quando: str | None) -> float | None:
    if not quando:
        return None
    try:
        marca = datetime.fromisoformat(quando)
    except ValueError:
        return None
    if marca.tzinfo is None:
        marca = marca.replace(tzinfo=UTC)
    return (datetime.now(UTC) - marca).total_seconds()


def fontes_vencidas(session, *, agora: str | None = None) -> list[Vencida]:
    """Quem passou da cadencia declarada. Fonte sem coletor nunca vence."""
    ensure_sources(session)
    coletaveis = {spec.slug for spec, _fn, _desc in COLLECTORS.values()}
    saida: list[Vencida] = []

    for fonte in session.scalars(select(ExternalSource).order_by(ExternalSource.slug)):
        if fonte.slug not in coletaveis or not fonte.enabled:
            continue
        if fonte.retry_after and _idade(fonte.retry_after) is not None:
            # A fonte pediu para esperar. Respeitar isso e o minimo.
            if (_idade(fonte.retry_after) or 0) < 0:
                continue
        idade = _idade(fonte.last_success_at)
        cadencia = fonte.cadence_seconds or CADENCIA_PADRAO
        if idade is None:
            saida.append(Vencida(fonte.slug, "nunca coletada"))
        elif idade >= cadencia:
            saida.append(
                Vencida(
                    fonte.slug,
                    f"ultimo sucesso ha {idade / 3600:.1f}h, cadencia de {cadencia / 3600:.1f}h",
                    idade,
                )
            )
    return saida


async def ciclo(
    engine: Engine | None = None,
    *,
    settings: Settings | None = None,
    forcar: bool = False,
    endpoints_limit: int = 25,
    on_progress: Callable[[str, str], None] | None = None,
) -> CicloReport:
    """Uma verificacao: ve o que venceu e, se venceu, tira a fotografia."""
    settings = settings or get_settings()
    engine = engine or get_engine(settings)

    with session_scope(engine) as session:
        vencidas = fontes_vencidas(session)
        total = session.scalar(select(ExternalSource.id).limit(1)) is not None

    report = CicloReport(verificadas=len(vencidas) if total else 0, vencidas=vencidas)
    if not vencidas and not forcar:
        return report

    alvos = [v.slug for v in vencidas] or None
    relatorio = await run_snapshot(
        engine,
        settings=settings,
        only=alvos,
        initiated_by="scheduler",
        endpoints_limit=endpoints_limit,
        on_progress=on_progress,
    )
    report.snapshot_id = relatorio.snapshot_id
    report.status = relatorio.status
    report.mudancas = relatorio.mudancas
    return report


async def loop(
    engine: Engine | None = None,
    *,
    settings: Settings | None = None,
    intervalo: int = INTERVALO_PADRAO,
    max_ciclos: int | None = None,
    endpoints_limit: int = 25,
    on_progress: Callable[[str, str], None] | None = None,
    on_ciclo: Callable[[CicloReport], None] | None = None,
) -> list[CicloReport]:
    """Laco do worker. `max_ciclos` existe para o teste nao rodar para sempre."""
    saida: list[CicloReport] = []
    ciclos = 0
    while max_ciclos is None or ciclos < max_ciclos:
        report = await ciclo(
            engine,
            settings=settings,
            endpoints_limit=endpoints_limit,
            on_progress=on_progress,
        )
        saida.append(report)
        if on_ciclo:
            on_ciclo(report)
        ciclos += 1
        if max_ciclos is not None and ciclos >= max_ciclos:
            break
        await asyncio.sleep(intervalo)
    return saida


def proxima_janela(session) -> dict[str, str | None]:
    """Quando cada fonte vence de novo - para a tela dizer, em vez de o usuario adivinhar."""
    ensure_sources(session)
    coletaveis = {spec.slug for spec, _fn, _desc in COLLECTORS.values()}
    saida: dict[str, str | None] = {}
    for fonte in session.scalars(select(ExternalSource)):
        if fonte.slug not in coletaveis:
            continue
        if not fonte.last_success_at:
            saida[fonte.slug] = "agora (nunca coletada)"
            continue
        idade = _idade(fonte.last_success_at) or 0
        cadencia = fonte.cadence_seconds or CADENCIA_PADRAO
        restante = cadencia - idade
        saida[fonte.slug] = (
            "agora" if restante <= 0 else f"em {restante / 3600:.1f}h ({utcnow_iso()[:10]})"
        )
    return saida
