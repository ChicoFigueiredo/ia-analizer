"""Converte o preco ja coletado em componentes com unidade.

As fotografias de catalogo guardam `pricing_json` exatamente como a fonte
publicou. Este backfill le esse bruto e cria os componentes - sem tocar no
original e sem inventar campo que a fonte nao publicou.

Idempotente: a leitura e chaveada por (fonte, modelo, endpoint, observado_em).
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from obsv.db.models import CatalogModelSnapshot, ExternalSource
from obsv.pricing.ingest import (
    componentes_do_imagerouter,
    componentes_do_openrouter,
    registra_precos,
)


@dataclass
class PrecoBackfillReport:
    leituras: int = 0
    componentes: int = 0
    sem_preco: int = 0
    avisos: list[str] | None = None


def backfill_precos(session: Session) -> PrecoBackfillReport:
    fontes = {f.slug: f for f in session.scalars(select(ExternalSource))}
    relatorio = PrecoBackfillReport(avisos=[])

    for linha in session.scalars(
        select(CatalogModelSnapshot).order_by(CatalogModelSnapshot.observed_at)
    ):
        bruto = linha.pricing_json or {}
        if not bruto:
            relatorio.sem_preco += 1
            continue

        if linha.source == "imagerouter":
            componentes = componentes_do_imagerouter(
                {
                    "value": bruto.get("average"),
                    "min": bruto.get("min"),
                    "max": bruto.get("max"),
                },
                linha.modalities_json or {},
            )
        else:
            componentes = componentes_do_openrouter(bruto)

        if not componentes:
            relatorio.sem_preco += 1
            continue

        fonte = fontes.get(linha.source)
        leitura = registra_precos(
            session,
            model_ref=linha.model_slug,
            observed_at=linha.observed_at,
            componentes=componentes,
            source_id=fonte.id if fonte else None,
            model_release_id=linha.model_release_id,
            snapshot_id=linha.snapshot_id,
        )
        if leitura is not None:
            relatorio.leituras += 1
            relatorio.componentes += len(componentes)
    return relatorio
