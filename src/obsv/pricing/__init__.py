"""Precos com unidade declarada.

`price_prompt_usd` e `price_completion_usd` descrevem texto e mais nada. Imagem
cobra por imagem ou megapixel, video por segundo, TTS por caractere, ASR por
minuto, GPU por hora, e algumas plataformas por credito. Este pacote guarda cada
preco com a sua unidade e recusa conversao entre grandezas diferentes.
"""

from obsv.pricing.backfill import PrecoBackfillReport, backfill_precos
from obsv.pricing.ingest import (
    Componente,
    componentes_do_imagerouter,
    componentes_do_openrouter,
    registra_precos,
)
from obsv.pricing.queries import (
    PERFIS,
    Cenario,
    CustoDeCenario,
    custo_de_cenario,
    leituras_do_release,
    precos_do_release,
    timeline_de_preco,
)
from obsv.pricing.units import COMPATIBILIDADE, TIPOS, converte, valida

__all__ = [
    "COMPATIBILIDADE",
    "PERFIS",
    "TIPOS",
    "Cenario",
    "PrecoBackfillReport",
    "Componente",
    "CustoDeCenario",
    "backfill_precos",
    "componentes_do_imagerouter",
    "componentes_do_openrouter",
    "converte",
    "custo_de_cenario",
    "leituras_do_release",
    "precos_do_release",
    "registra_precos",
    "timeline_de_preco",
    "valida",
]
