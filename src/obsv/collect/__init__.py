"""Coletores de fontes publicas.

Ordem de aquisicao respeitada: API oficial > JSON publico documentado. Nenhum
coletor usa navegador automatizado - as tres fontes aqui expoem dados
estruturados e estaveis.

Fontes que exigem credencial (Artificial Analysis, LLM Stats) ficam de fora ate
haver chave: coletar sem autorizacao nao e uma opcao.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy.orm import Session

from obsv.collect.base import CollectReport, SourceSpec, normalize_ref
from obsv.collect.deepswe import SPEC as DEEPSWE_SPEC
from obsv.collect.deepswe import collect_deepswe
from obsv.collect.imagerouter import SPEC as IMAGEROUTER_SPEC
from obsv.collect.imagerouter import collect_imagerouter
from obsv.collect.openrouter import SPEC as OPENROUTER_SPEC
from obsv.collect.openrouter import collect_openrouter
from obsv.collect.openrouter_endpoints import collect_openrouter_endpoints

Collector = Callable[..., Awaitable[CollectReport]]

COLLECTORS: dict[str, tuple[SourceSpec, Collector, str]] = {
    "openrouter": (OPENROUTER_SPEC, collect_openrouter, "catálogo e preços de texto"),
    "deepswe": (DEEPSWE_SPEC, collect_deepswe, "benchmark de código agêntico"),
    "imagerouter": (IMAGEROUTER_SPEC, collect_imagerouter, "catálogo de imagem e vídeo"),
    "openrouter-endpoints": (
        OPENROUTER_SPEC,
        collect_openrouter_endpoints,
        "quem serve cada modelo: provider, região, quantização, preço e uptime",
    ),
}

# Documentadas, mas indisponiveis sem chave. Ficam listadas para que a ausencia
# seja visivel em vez de silenciosa.
NEEDS_CREDENTIALS: dict[str, str] = {
    "artificial-analysis": "https://artificialanalysis.ai/api-reference (HTTP 401 sem chave)",
    "llm-stats": "https://docs.llm-stats.com/api-reference/introduction (HTTP 401 sem chave)",
}


async def collect(slug: str, session: Session, **kwargs: Any) -> CollectReport:
    if slug not in COLLECTORS:
        disponiveis = ", ".join(sorted(COLLECTORS))
        raise KeyError(f"coletor desconhecido: {slug!r}. Disponiveis: {disponiveis}")
    _spec, fn, _desc = COLLECTORS[slug]
    return await fn(session, **kwargs)


__all__ = [
    "COLLECTORS",
    "NEEDS_CREDENTIALS",
    "CollectReport",
    "SourceSpec",
    "collect",
    "collect_deepswe",
    "collect_imagerouter",
    "collect_openrouter",
    "normalize_ref",
]
