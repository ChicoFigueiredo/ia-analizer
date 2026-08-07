"""Coletor do catalogo do OpenRouter.

Serve para estimar custo ANTES de rodar e para saber contexto e modalidade de
cada modelo. O custo real de cada execucao vem da telemetria da propria
chamada, nunca daqui: preco anunciado e preco cobrado sao coisas diferentes.
"""

from __future__ import annotations

import json

import httpx
from sqlalchemy.orm import Session

from obsv.collect.base import (
    CollectReport,
    SourceSpec,
    as_float,
    fetch_artifact,
    get_or_create_source,
    releases_aprovados,
)
from obsv.core.settings import Settings, get_settings
from obsv.db.models import CatalogModelSnapshot
from obsv.db.session import utcnow_iso

SPEC = SourceSpec(
    slug="openrouter",
    name="OpenRouter",
    source_type="api_oficial",
    base_url="https://openrouter.ai/api/v1",
    terms_url="https://openrouter.ai/terms",
    attribution_required=False,
    attribution_text="Catálogo e preços do OpenRouter.",
    notes="Endpoint /models e publico; execucao exige chave.",
    access_method="api_oficial",
    requires_auth=False,
    auth_env_var="OPENROUTER_API_KEY",
    cadence_seconds=21_600,
    license="Termos do OpenRouter",
)


def _price(value) -> float | None:
    parsed = as_float(value)
    return parsed if parsed is not None and parsed >= 0 else None


async def collect_openrouter(
    session: Session,
    *,
    settings: Settings | None = None,
    client: httpx.AsyncClient | None = None,
    only_slugs: list[str] | None = None,
    url: str | None = None,
) -> CollectReport:
    settings = settings or get_settings()
    url = url or f"{settings.base_url.rstrip('/')}/models"
    own_client = client is None
    client = client or httpx.AsyncClient(timeout=60.0)

    source = get_or_create_source(session, SPEC)
    try:
        artifact, content, changed = await fetch_artifact(
            session, source, url, client=client, settings=settings
        )
    finally:
        if own_client:
            await client.aclose()

    report = CollectReport(
        source=SPEC.slug,
        fetched_at=artifact.fetched_at,
        changed=changed,
        artifact_path=artifact.storage_path,
        artifact_sha256=artifact.sha256,
    )

    payload = json.loads(content)
    models = payload.get("data") or []
    report.records = len(models)
    wanted = set(only_slugs) if only_slugs else None

    if not changed:
        report.warnings.append("conteudo identico ao ultimo artefato - nada novo para importar.")
        return report

    from obsv.pricing import componentes_do_openrouter, registra_precos

    observed_at = utcnow_iso()
    releases = releases_aprovados(session, source.id)
    for model in models:
        slug = model.get("id")
        if not slug or (wanted and slug not in wanted):
            continue
        pricing = model.get("pricing") or {}
        architecture = model.get("architecture") or {}
        session.add(
            CatalogModelSnapshot(
                source="openrouter",
                model_slug=slug,
                name=model.get("name"),
                context_length=model.get("context_length"),
                price_prompt_usd=_price(pricing.get("prompt")),
                price_completion_usd=_price(pricing.get("completion")),
                pricing_json={"unit": "USD por token", **pricing},
                modalities_json={
                    "input": architecture.get("input_modalities"),
                    "output": architecture.get("output_modalities"),
                    "tokenizer": architecture.get("tokenizer"),
                },
                supported_parameters_json=model.get("supported_parameters") or [],
                observed_at=observed_at,
                artifact_path=artifact.storage_path,
            )
        )
        # Preco tambem entra com unidade declarada. As colunas de token acima
        # continuam preenchidas: a UI migra depois, com teste em cima delas.
        registra_precos(
            session,
            model_ref=slug,
            observed_at=observed_at,
            componentes=componentes_do_openrouter(pricing),
            source_id=source.id,
            source_artifact_id=artifact.id,
            model_release_id=releases.get(slug),
        )
        report.inserted += 1

    if wanted:
        missing = wanted - {m.get("id") for m in models}
        for slug in sorted(missing):
            report.warnings.append(f"modelo nao encontrado no catalogo: {slug}")

    session.commit()
    return report
