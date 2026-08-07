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

# Documentadas, com conector previsto, mas indisponiveis sem credencial. Ficam
# registradas no banco como NEEDS_AUTH para que a ausencia seja visivel em vez
# de silenciosa - uma lista que esconde o que falta parece completa.
PENDING_SOURCES: tuple[SourceSpec, ...] = (
    SourceSpec(
        slug="artificial-analysis",
        name="Artificial Analysis",
        source_type="api_oficial",
        base_url="https://artificialanalysis.ai/api/v2",
        terms_url="https://artificialanalysis.ai/api-reference",
        attribution_required=True,
        attribution_text="Dados de qualidade, preço e velocidade da Artificial Analysis.",
        access_method="api_oficial",
        requires_auth=True,
        auth_env_var="ARTIFICIAL_ANALYSIS_API_KEY",
        cadence_seconds=86_400,
        notes="Qualidade independente, Elo de mídia, velocidade. HTTP 401 sem chave.",
    ),
    SourceSpec(
        slug="llm-stats",
        name="LLM Stats",
        source_type="api_oficial",
        base_url="https://api.llm-stats.com/stats/v1",
        terms_url="https://docs.llm-stats.com/api-reference/introduction",
        attribution_required=True,
        attribution_text="Benchmarks e rankings do LLM Stats.",
        access_method="api_oficial",
        requires_auth=True,
        auth_env_var="LLM_STATS_API_KEY",
        cadence_seconds=86_400,
        rate_limit_note="30–120 req/min conforme o endpoint.",
        notes="Agregador de benchmarks, categoria Language. HTTP 401 sem chave.",
    ),
    SourceSpec(
        slug="huggingface",
        name="Hugging Face Hub",
        source_type="api_oficial",
        base_url="https://huggingface.co/api",
        terms_url="https://huggingface.co/docs/hub/api",
        attribution_required=False,
        access_method="api_oficial",
        requires_auth=False,
        auth_env_var="HF_TOKEN",
        cadence_seconds=86_400,
        notes="Pesos abertos, licença, lineage, commit SHA. Coletor ainda não implementado.",
    ),
    SourceSpec(
        slug="fal",
        name="fal.ai",
        source_type="api_oficial",
        base_url="https://fal.ai/api",
        terms_url="https://fal.ai/docs/api-reference/platform-apis/for-models",
        attribution_required=False,
        access_method="api_oficial",
        requires_auth=True,
        auth_env_var="FAL_KEY",
        cadence_seconds=86_400,
        notes="Catálogo multimídia com OpenAPI por endpoint. Coletor ainda não implementado.",
    ),
)

NEEDS_CREDENTIALS: dict[str, str] = {
    spec.slug: f"{spec.terms_url} (exige {spec.auth_env_var})"
    for spec in PENDING_SOURCES
    if spec.requires_auth
}


def ensure_sources(session: Session) -> None:
    """Registra TODAS as fontes conhecidas, coletaveis ou nao."""
    from obsv.collect.base import get_or_create_source

    vistos = set()
    for spec, _fn, _desc in COLLECTORS.values():
        if spec.slug in vistos:
            continue
        vistos.add(spec.slug)
        get_or_create_source(session, spec)
    for spec in PENDING_SOURCES:
        if spec.slug not in vistos:
            get_or_create_source(session, spec)


async def collect(slug: str, session: Session, **kwargs: Any) -> CollectReport:
    if slug not in COLLECTORS:
        disponiveis = ", ".join(sorted(COLLECTORS))
        raise KeyError(f"coletor desconhecido: {slug!r}. Disponiveis: {disponiveis}")
    _spec, fn, _desc = COLLECTORS[slug]
    return await fn(session, **kwargs)


__all__ = [
    "COLLECTORS",
    "NEEDS_CREDENTIALS",
    "PENDING_SOURCES",
    "CollectReport",
    "SourceSpec",
    "collect",
    "collect_deepswe",
    "collect_imagerouter",
    "collect_openrouter",
    "normalize_ref",
]
