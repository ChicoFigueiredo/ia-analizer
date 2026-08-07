"""Traducao de preco publicado para componentes com unidade declarada.

Cada fonte publica preco do seu jeito. O OpenRouter manda strings em USD por
token, com chaves extras conforme o modelo (`web_search`, `input_cache_read`,
`internal_reasoning`). O ImageRouter manda faixa de preco por geracao. Nenhum
dos dois cabe em duas colunas.

O que este modulo NAO faz: preencher lacuna. Campo que a fonte nao publicou nao
vira zero nem estimativa.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from obsv.db.models import PriceComponent, PriceSnapshot
from obsv.pricing.units import (
    CREDITOS_POR_GERACAO,
    USD_POR_GERACAO,
    USD_POR_IMAGEM,
    USD_POR_REQUISICAO,
    USD_POR_TOKEN,
    valida,
)

# chave do OpenRouter -> (tipo de componente, unidade)
OPENROUTER_CAMPOS: dict[str, tuple[str, str]] = {
    "prompt": ("token_entrada", USD_POR_TOKEN),
    "completion": ("token_saida", USD_POR_TOKEN),
    "internal_reasoning": ("token_raciocinio", USD_POR_TOKEN),
    "input_cache_read": ("cache_leitura", USD_POR_TOKEN),
    "input_cache_write": ("cache_escrita", USD_POR_TOKEN),
    "input_cache_write_1h": ("cache_escrita", USD_POR_TOKEN),
    "request": ("requisicao", USD_POR_REQUISICAO),
    "web_search": ("busca_web", USD_POR_REQUISICAO),
    "image": ("token_entrada_imagem", USD_POR_IMAGEM),
    "audio": ("token_entrada_audio", USD_POR_TOKEN),
}

# Chaves que NAO sao preco e nao devem virar componente.
OPENROUTER_IGNORADOS = {"discount", "currency", "unit"}


@dataclass(frozen=True)
class Componente:
    component_type: str
    unit: str
    amount: float
    conditions: dict | None = None
    currency: str = "USD"


def _float(valor) -> float | None:
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return numero if numero >= 0 else None


def componentes_do_openrouter(pricing: dict) -> list[Componente]:
    """Preco do OpenRouter -> componentes. Chave desconhecida vira aviso, nao zero."""
    saida: list[Componente] = []
    for chave, valor in (pricing or {}).items():
        if chave in OPENROUTER_IGNORADOS:
            continue
        destino = OPENROUTER_CAMPOS.get(chave)
        if destino is None:
            continue
        numero = _float(valor)
        # Zero declarado e informacao (modelo gratuito); ausencia nao e.
        if numero is None:
            continue
        tipo, unidade = destino
        condicoes = {"janela": "1h"} if chave.endswith("_1h") else None
        saida.append(Componente(tipo, unidade, numero, condicoes))
    return saida


def componentes_do_imagerouter(pricing: dict, modalidades: dict | None = None) -> list[Componente]:
    """ImageRouter cobra por geracao, com faixa min/med/max.

    Nada disso vira preco por token: a plataforma nao cobra por token, e
    inventar a conversao produziria uma comparacao errada com os modelos de
    texto.
    """
    saida: list[Componente] = []
    saidas = set((modalidades or {}).get("output") or [])
    tipo = "video" if "video" in saidas else "imagem"

    for chave, rotulo in (("value", "medio"), ("min", "minimo"), ("max", "maximo")):
        numero = _float((pricing or {}).get(chave))
        if numero is None:
            continue
        saida.append(
            Componente(
                tipo,
                USD_POR_GERACAO,
                numero,
                {"faixa": rotulo, "cobranca": "por geracao"},
            )
        )
    creditos = _float((pricing or {}).get("credits"))
    if creditos is not None:
        saida.append(Componente("credito", CREDITOS_POR_GERACAO, creditos))
    return saida


def registra_precos(
    session: Session,
    *,
    model_ref: str,
    observed_at: str,
    componentes: list[Componente],
    source_id: int | None = None,
    source_artifact_id: int | None = None,
    provider_endpoint_id: int | None = None,
    model_release_id: int | None = None,
    scope: str = "modelo",
    snapshot_id: int | None = None,
    notes: str | None = None,
) -> PriceSnapshot | None:
    """Grava uma leitura de preco. Sem componente valido, nao grava nada."""
    if not componentes:
        return None

    existente = session.scalar(
        select(PriceSnapshot).where(
            PriceSnapshot.source_id == source_id,
            PriceSnapshot.model_ref == model_ref,
            PriceSnapshot.provider_endpoint_id == provider_endpoint_id,
            PriceSnapshot.observed_at == observed_at,
        )
    )
    if existente is not None:
        return existente

    leitura = PriceSnapshot(
        snapshot_id=snapshot_id,
        source_id=source_id,
        source_artifact_id=source_artifact_id,
        provider_endpoint_id=provider_endpoint_id,
        model_release_id=model_release_id,
        model_ref=model_ref,
        scope=scope,
        observed_at=observed_at,
        valid_from=observed_at,
        notes=notes,
    )
    session.add(leitura)
    session.flush()

    vistos: set[tuple[str, str, str]] = set()
    for componente in componentes:
        valida(componente.component_type, componente.unit)
        chave = (componente.component_type, componente.unit, componente.currency)
        if chave in vistos:
            continue
        vistos.add(chave)
        session.add(
            PriceComponent(
                price_snapshot_id=leitura.id,
                component_type=componente.component_type,
                unit=componente.unit,
                currency=componente.currency,
                amount=componente.amount,
                conditions_json=componente.conditions or {},
            )
        )
    session.flush()
    return leitura
