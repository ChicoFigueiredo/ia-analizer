"""Coletor do ImageRouter (catalogo publico de imagem e video).

Entra como catalogo, nao como benchmark: o preco vem por imagem/video, nao por
token, entao ele alimenta a tela de catalogo e nada mais. Avaliar geracao de
midia exige artefato binario e metrica propria - isso e outro subprojeto.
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
)
from obsv.core.settings import Settings, get_settings
from obsv.db.models import CatalogModelSnapshot
from obsv.db.session import utcnow_iso

SPEC = SourceSpec(
    slug="imagerouter",
    name="ImageRouter",
    source_type="api_publica",
    base_url="https://api.imagerouter.io/v3",
    terms_url="https://imagerouter.io/",
    attribution_required=True,
    attribution_text="Catálogo de modelos de imagem e vídeo do ImageRouter.",
    notes="API publica de modelos, sem autenticacao.",
    access_method="api_publica",
    requires_auth=False,
    cadence_seconds=86_400,
)

MODELS_URL = "https://api.imagerouter.io/v3/models"


async def collect_imagerouter(
    session: Session,
    *,
    settings: Settings | None = None,
    client: httpx.AsyncClient | None = None,
    url: str = MODELS_URL,
) -> CollectReport:
    settings = settings or get_settings()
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
    models = payload if isinstance(payload, list) else (payload.get("data") or [])
    report.records = len(models)

    if not changed:
        report.warnings.append("conteudo identico ao ultimo artefato - nada novo para importar.")
        return report

    from obsv.collect.base import releases_aprovados
    from obsv.pricing import componentes_do_imagerouter, registra_precos

    observed_at = utcnow_iso()
    releases = releases_aprovados(session, source.id)
    for model in models:
        slug = model.get("id")
        if not slug:
            continue
        pricing = model.get("pricing") or {}
        architecture = model.get("architecture") or {}
        session.add(
            CatalogModelSnapshot(
                source="imagerouter",
                model_slug=slug,
                name=model.get("provider"),
                context_length=None,
                # Preco por geracao, nao por token: as colunas de token ficam
                # vazias de proposito em vez de receberem um numero errado.
                price_prompt_usd=None,
                price_completion_usd=None,
                pricing_json={
                    "unit": "por geracao (USD)",
                    "min": as_float(pricing.get("min")),
                    "average": as_float(pricing.get("average")),
                    "max": as_float(pricing.get("max")),
                },
                modalities_json={
                    "input": architecture.get("input_modalities"),
                    "output": architecture.get("output_modalities"),
                    "provider": model.get("provider"),
                },
                supported_parameters_json=model.get("supported_parameters") or [],
                observed_at=observed_at,
                artifact_path=artifact.storage_path,
            )
        )
        registra_precos(
            session,
            model_ref=slug,
            observed_at=observed_at,
            componentes=componentes_do_imagerouter(
                {
                    "value": as_float(pricing.get("average")),
                    "min": as_float(pricing.get("min")),
                    "max": as_float(pricing.get("max")),
                },
                {"output": architecture.get("output_modalities")},
            ),
            source_id=source.id,
            source_artifact_id=artifact.id,
            model_release_id=releases.get(slug),
            notes="ImageRouter cobra por geracao; nao existe preco por token aqui.",
        )
        report.inserted += 1

    session.commit()
    return report
