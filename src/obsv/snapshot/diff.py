"""O que mudou de uma fotografia para a outra.

Duas regras que atravessam o arquivo:

1. **Ausencia nao e mudanca de valor.** Um modelo que sumiu do catalogo vira
   `removido`, nao "preco virou zero".

2. **Nao ter coletado de novo nao e sumir.** Uma fonte cujo payload veio
   identico - ou que falhou, ou que foi pulada por falta de credencial - nao
   entra no diff. Comparar "o que esta carimbado com esta fotografia" contra "o
   que estava carimbado com a anterior" produziria centenas de remocoes falsas
   toda vez que uma fonte ficasse estavel. O estado anterior e sempre o vigente
   ATE aquela fotografia, nao o que foi gravado nela.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from obsv.db.models import (
    Benchmark,
    BenchmarkObservation,
    BenchmarkVersion,
    CatalogModelSnapshot,
    EndpointCapabilitySnapshot,
    ProviderEndpoint,
    SnapshotChange,
)
from obsv.db.session import utcnow_iso

# Quanto um preco precisa variar para deixar de ser ruido de arredondamento.
LIMIAR_PRECO = 0.20

CAMPOS_CATALOGO = (
    ("price_prompt_usd", "preco de entrada"),
    ("price_completion_usd", "preco de saida"),
    ("context_length", "contexto"),
)


@dataclass
class DiffReport:
    total: int = 0
    por_tipo: dict[str, int] | None = None
    por_severidade: dict[str, int] | None = None
    primeira_fotografia: bool = False


def _severidade_de_preco(antes: float | None, depois: float | None) -> tuple[str, float | None]:
    if antes in (None, 0) or depois is None:
        return "media", None
    pct = (depois - antes) / antes * 100
    if abs(pct) < LIMIAR_PRECO * 100:
        return "info", pct
    return ("alta" if pct > 0 else "media"), pct


def _registra(
    session: Session,
    *,
    snapshot_id: int,
    snapshot_from: int | None,
    entity_type: str,
    entity_key: str,
    change_type: str,
    severity: str = "info",
    field_path: str | None = None,
    old: Any = None,
    new: Any = None,
    source_slug: str | None = None,
    pct: float | None = None,
    entity_id: int | None = None,
) -> None:
    session.add(
        SnapshotChange(
            snapshot_id=snapshot_id,
            snapshot_from=snapshot_from,
            entity_type=entity_type,
            entity_key=entity_key,
            entity_id=entity_id,
            source_slug=source_slug,
            field_path=field_path,
            change_type=change_type,
            severity=severity,
            old_value_json={"valor": old},
            new_value_json={"valor": new},
            pct=pct,
            created_at=utcnow_iso(),
        )
    )


def _catalogo_por_snapshot(
    session: Session, snapshot_id: int, fontes: set[str]
) -> dict[tuple[str, str], Any]:
    """O que ESTA fotografia trouxe, so das fontes que trouxeram algo novo."""
    linhas = session.scalars(
        select(CatalogModelSnapshot)
        .where(
            CatalogModelSnapshot.snapshot_id == snapshot_id,
            CatalogModelSnapshot.source.in_(fontes),
        )
        .order_by(CatalogModelSnapshot.observed_at)
    )
    return {(linha.source, linha.model_slug): linha for linha in linhas}


def _catalogo_vigente(
    session: Session, ate_snapshot: int, fontes: set[str]
) -> dict[tuple[str, str], Any]:
    """O que valia ATE aquela fotografia - inclusive o que veio de antes dela.

    E esta a comparacao correta: se a fonte ficou tres fotografias sem mudar, o
    valor continua valendo, e nao virou uma remocao em cada uma delas.
    """
    linhas = session.scalars(
        select(CatalogModelSnapshot)
        .where(
            CatalogModelSnapshot.snapshot_id.is_not(None),
            CatalogModelSnapshot.snapshot_id <= ate_snapshot,
            CatalogModelSnapshot.source.in_(fontes),
        )
        .order_by(CatalogModelSnapshot.snapshot_id, CatalogModelSnapshot.observed_at)
    )
    return {(linha.source, linha.model_slug): linha for linha in linhas}


def _diff_catalogo(session: Session, novo: int, antigo: int | None, fontes: set[str]) -> int:
    if not fontes:
        return 0
    atual = _catalogo_por_snapshot(session, novo, fontes)
    if not atual:
        return 0
    anterior = _catalogo_vigente(session, antigo, fontes) if antigo else {}
    if not anterior:
        return 0

    total = 0
    for chave, linha in atual.items():
        fonte, slug = chave
        antes = anterior.get(chave)
        if antes is None:
            _registra(
                session,
                snapshot_id=novo,
                snapshot_from=antigo,
                entity_type="modelo",
                entity_key=slug,
                source_slug=fonte,
                change_type="adicionado",
                severity="info",
                new={"contexto": linha.context_length, "entrada": linha.price_prompt_usd},
            )
            total += 1
            continue

        for campo, rotulo in CAMPOS_CATALOGO:
            valor_antes = getattr(antes, campo)
            valor_depois = getattr(linha, campo)
            if valor_antes == valor_depois:
                continue
            if valor_depois is None:
                severidade, pct = "media", None
                tipo = "removido"
            elif valor_antes is None:
                severidade, pct = "info", None
                tipo = "adicionado"
            elif campo.startswith("price"):
                severidade, pct = _severidade_de_preco(valor_antes, valor_depois)
                tipo = "alterado"
            else:
                severidade, pct = "media", None
                tipo = "alterado"
            _registra(
                session,
                snapshot_id=novo,
                snapshot_from=antigo,
                entity_type="modelo",
                entity_key=slug,
                source_slug=fonte,
                field_path=rotulo,
                change_type=tipo,
                severity=severidade,
                old=valor_antes,
                new=valor_depois,
                pct=pct,
            )
            total += 1

        saida_antes = (antes.modalities_json or {}).get("output")
        saida_depois = (linha.modalities_json or {}).get("output")
        if saida_antes != saida_depois:
            _registra(
                session,
                snapshot_id=novo,
                snapshot_from=antigo,
                entity_type="modelo",
                entity_key=slug,
                source_slug=fonte,
                field_path="modalidade de saida",
                change_type="alterado",
                severity="media",
                old=saida_antes,
                new=saida_depois,
            )
            total += 1

    for chave, linha in anterior.items():
        if chave in atual:
            continue
        fonte, slug = chave
        # Modelo que sumiu do catalogo e mudanca de alta severidade: alguem pode
        # estar com ele fixado numa suite.
        _registra(
            session,
            snapshot_id=novo,
            snapshot_from=antigo,
            entity_type="modelo",
            entity_key=slug,
            source_slug=fonte,
            change_type="removido",
            severity="alta",
            old={"contexto": linha.context_length, "entrada": linha.price_prompt_usd},
        )
        total += 1
    return total


def _capacidades_por_snapshot(session: Session, observados: set[str]) -> dict[str, Any]:
    """Ultima capacidade de cada endpoint dentro de uma janela de observacao."""
    if not observados:
        return {}
    saida: dict[str, Any] = {}
    linhas = session.execute(
        select(EndpointCapabilitySnapshot, ProviderEndpoint)
        .join(
            ProviderEndpoint,
            EndpointCapabilitySnapshot.provider_endpoint_id == ProviderEndpoint.id,
        )
        .where(EndpointCapabilitySnapshot.observed_at.in_(observados))
        .order_by(EndpointCapabilitySnapshot.observed_at)
    ).all()
    for cap, endpoint in linhas:
        chave = f"{endpoint.model_slug}@{endpoint.source_endpoint_id}"
        saida[chave] = (cap, endpoint)
    return saida


def _preco(cap) -> float | None:
    try:
        return float((cap.pricing_json or {}).get("prompt"))
    except (TypeError, ValueError):
        return None


def _diff_endpoints(
    session: Session, novo: int, antigo: int | None, janela_nova: set[str], janela_antiga: set[str]
) -> int:
    atual = _capacidades_por_snapshot(session, janela_nova)
    anterior = _capacidades_por_snapshot(session, janela_antiga)
    if not atual or not anterior:
        return 0

    # Endpoints sao coletados em lotes: um modelo que nao entrou neste lote nao
    # sumiu, so nao foi olhado. So comparamos os modelos presentes nos dois.
    modelos_comuns = {chave.split("@")[0] for chave in atual} & {
        chave.split("@")[0] for chave in anterior
    }
    atual = {k: v for k, v in atual.items() if k.split("@")[0] in modelos_comuns}
    anterior = {k: v for k, v in anterior.items() if k.split("@")[0] in modelos_comuns}

    total = 0
    for chave, (cap, endpoint) in atual.items():
        antes = anterior.get(chave)
        if antes is None:
            _registra(
                session,
                snapshot_id=novo,
                snapshot_from=antigo,
                entity_type="endpoint",
                entity_key=chave,
                entity_id=endpoint.id,
                change_type="adicionado",
                severity="info",
                new={"provider": endpoint.provider.name, "quantizacao": endpoint.quantization},
            )
            total += 1
            continue
        cap_antes = antes[0]
        preco_antes, preco_depois = _preco(cap_antes), _preco(cap)
        if preco_antes != preco_depois:
            severidade, pct = _severidade_de_preco(preco_antes, preco_depois)
            _registra(
                session,
                snapshot_id=novo,
                snapshot_from=antigo,
                entity_type="endpoint",
                entity_key=chave,
                entity_id=endpoint.id,
                field_path="preco de entrada",
                change_type="alterado",
                severity=severidade,
                old=preco_antes,
                new=preco_depois,
                pct=pct,
            )
            total += 1
        if cap_antes.quantization != cap.quantization:
            _registra(
                session,
                snapshot_id=novo,
                snapshot_from=antigo,
                entity_type="endpoint",
                entity_key=chave,
                entity_id=endpoint.id,
                field_path="quantizacao",
                change_type="alterado",
                severity="alta",
                old=cap_antes.quantization,
                new=cap.quantization,
            )
            total += 1

    for chave, (_cap, endpoint) in anterior.items():
        if chave not in atual:
            _registra(
                session,
                snapshot_id=novo,
                snapshot_from=antigo,
                entity_type="endpoint",
                entity_key=chave,
                entity_id=endpoint.id,
                change_type="removido",
                severity="alta",
                old={"provider": endpoint.provider.name},
            )
            total += 1
    return total


def _observacoes_por_snapshot(
    session: Session, snapshot_id: int, *, ate: bool = False
) -> dict[str, float]:
    consulta = (
        select(BenchmarkObservation, Benchmark.slug)
        .join(BenchmarkVersion, BenchmarkObservation.benchmark_version_id == BenchmarkVersion.id)
        .join(Benchmark, BenchmarkVersion.benchmark_id == Benchmark.id)
    )
    if ate:
        consulta = consulta.where(
            BenchmarkObservation.snapshot_id.is_not(None),
            BenchmarkObservation.snapshot_id <= snapshot_id,
        ).order_by(BenchmarkObservation.snapshot_id)
    else:
        consulta = consulta.where(BenchmarkObservation.snapshot_id == snapshot_id)
    return {
        f"{slug}:{obs.config_label or obs.source_model_ref}:{obs.metric_name}": obs.metric_value
        for obs, slug in session.execute(consulta).all()
    }


def _diff_benchmarks(session: Session, novo: int, antigo: int | None) -> int:
    atual = _observacoes_por_snapshot(session, novo)
    if not atual:
        return 0
    anterior = _observacoes_por_snapshot(session, antigo, ate=True) if antigo else {}
    if not anterior:
        return 0

    total = 0
    for chave, valor in atual.items():
        antes = anterior.get(chave)
        if antes is None:
            _registra(
                session,
                snapshot_id=novo,
                snapshot_from=antigo,
                entity_type="benchmark",
                entity_key=chave,
                change_type="adicionado",
                severity="info",
                new=valor,
            )
            total += 1
        elif antes != valor:
            _registra(
                session,
                snapshot_id=novo,
                snapshot_from=antigo,
                entity_type="benchmark",
                entity_key=chave,
                field_path="valor",
                change_type="alterado",
                severity="media",
                old=antes,
                new=valor,
                pct=((valor - antes) / antes * 100) if antes else None,
            )
            total += 1
    for chave, valor in anterior.items():
        if chave not in atual:
            _registra(
                session,
                snapshot_id=novo,
                snapshot_from=antigo,
                entity_type="benchmark",
                entity_key=chave,
                change_type="removido",
                severity="media",
                old=valor,
            )
            total += 1
    return total


def calcular_diff(
    session: Session,
    snapshot_id: int,
    anterior_id: int | None,
    *,
    janela_nova: set[str] | None = None,
    janela_antiga: set[str] | None = None,
    fontes_com_dado_novo: set[str] | None = None,
) -> DiffReport:
    """Compara duas fotografias e grava as mudancas.

    `fontes_com_dado_novo` sao as que realmente trouxeram payload novo nesta
    rodada. Fonte estavel, que falhou ou pulada fica de fora do diff.
    """
    if anterior_id is None:
        return DiffReport(total=0, primeira_fotografia=True)

    total = _diff_catalogo(session, snapshot_id, anterior_id, fontes_com_dado_novo or set())
    total += _diff_benchmarks(session, snapshot_id, anterior_id)
    total += _diff_endpoints(
        session, snapshot_id, anterior_id, janela_nova or set(), janela_antiga or set()
    )
    session.flush()

    por_tipo: dict[str, int] = {}
    por_severidade: dict[str, int] = {}
    for mudanca in session.scalars(
        select(SnapshotChange).where(SnapshotChange.snapshot_id == snapshot_id)
    ):
        por_tipo[mudanca.change_type] = por_tipo.get(mudanca.change_type, 0) + 1
        por_severidade[mudanca.severity] = por_severidade.get(mudanca.severity, 0) + 1
    return DiffReport(total=total, por_tipo=por_tipo, por_severidade=por_severidade)
