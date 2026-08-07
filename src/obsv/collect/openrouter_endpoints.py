"""Endpoints por modelo no OpenRouter.

`/models` diz que o modelo existe. Esta rota diz QUEM o serve - e e ai que
aparecem as coisas que mudam a decisao: preco por provider, quantizacao,
regiao, teto de tokens, uptime e o modelo datado que o provider realmente roda.

Duas regras que o coletor nao quebra:

1. Quantizacao, regiao e tier ficam no ENDPOINT. Nenhum deles sobe para a
   familia do modelo - `deepseek-chat` em fp4 e em fp8 e o mesmo modelo servido
   de dois jeitos, nao dois modelos.
2. O que o gateway declara servir (`Amazon Bedrock | anthropic/claude-opus-5-20260723`)
   vira EVIDENCIA de identidade: e a propria fonte dizendo que o nome datado e o
   mesmo modelo. Isso resolve, com evidencia, o que a heuristica so sabia
   perguntar.
"""

from __future__ import annotations

import json
import re

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from obsv.collect.base import (
    CollectReport,
    SourceSpec,
    fetch_artifact,
    get_or_create_source,
)
from obsv.collect.openrouter import SPEC as OPENROUTER_SPEC
from obsv.core.settings import Settings, get_settings
from obsv.db.models import (
    EndpointCapabilitySnapshot,
    EndpointPerformanceSnapshot,
    ModelAlias,
    Provider,
    ProviderEndpoint,
    SourceArtifact,
)
from obsv.db.session import utcnow_iso
from obsv.pricing import componentes_do_openrouter, registra_precos

SPEC: SourceSpec = OPENROUTER_SPEC

# `global`, `us`, `europe`, `us-east-1`, `eu-central-1`...
_REGIAO = re.compile(r"^(global|us|eu|europe|asia|[a-z]{2}-[a-z]+-\d+)$")
_NAO_SEI = {"unknown", "none", ""}

# Teto padrao de modelos por coleta. Sao ~700 modelos no catalogo e um request
# por modelo; varrer tudo de uma vez e desrespeitar o rate limit da fonte.
LIMITE_PADRAO = 25


def _slug_provider(tag: str, provider_name: str) -> tuple[str, str | None]:
    """`amazon-bedrock/us-east-1` -> (`amazon-bedrock`, `us-east-1`).

    A parte depois da barra so vira regiao quando parece uma regiao. Em
    `amazon-bedrock/claude-on-aws` ela e outra coisa, entao fica sem regiao em
    vez de virar uma regiao inventada.
    """
    if "/" not in tag:
        return (tag or provider_name.lower().replace(" ", "-")), None
    base, resto = tag.split("/", 1)
    return base, resto if _REGIAO.match(resto) else None


def _limpa(valor: str | None) -> str | None:
    if valor is None:
        return None
    texto = str(valor).strip().lower()
    return None if texto in _NAO_SEI else str(valor).strip()


def _modelo_servido(nome: str | None) -> str | None:
    """`Amazon Bedrock | anthropic/claude-opus-5-20260723` -> o lado direito."""
    if not nome or "|" not in nome:
        return None
    return nome.split("|")[-1].strip() or None


def _get_or_create_provider(session: Session, slug: str, name: str) -> Provider:
    row = session.scalar(select(Provider).where(Provider.slug == slug))
    if row is None:
        row = Provider(slug=slug, name=name, created_at=utcnow_iso())
        session.add(row)
        session.flush()
    return row


def _release_do_slug(session: Session, source_id: int, model_slug: str) -> int | None:
    alias = session.scalar(
        select(ModelAlias).where(
            ModelAlias.source_id == source_id,
            ModelAlias.alias_text == model_slug,
            ModelAlias.review_status == "aprovado",
        )
    )
    return alias.model_release_id if alias else None


def _evidencia_de_identidade(
    session: Session,
    *,
    source_id: int,
    servido: str,
    release_id: int,
    artifact: SourceArtifact,
    provider_name: str,
) -> bool:
    """O gateway declarou qual modelo este endpoint serve. Isso e evidencia.

    Nunca sobrescreve decisao humana nem vinculo ja existente: so preenche o que
    estava orfao.
    """
    from obsv.identity.parse import normalize_alias

    alias = session.scalar(
        select(ModelAlias).where(
            ModelAlias.source_id == source_id, ModelAlias.alias_text == servido
        )
    )
    if alias is None:
        alias = ModelAlias(
            source_id=source_id,
            alias_text=servido,
            normalized_alias=normalize_alias(servido),
            review_status="pendente",
            created_at=utcnow_iso(),
        )
        session.add(alias)
        session.flush()
    if alias.model_release_id is not None or alias.review_status in {"aprovado", "rejeitado"}:
        return False

    alias.model_release_id = release_id
    alias.review_status = "aprovado"
    alias.confidence = 0.99
    alias.match_method = "endpoint_declara_o_modelo"
    alias.reviewed_by = "regra-deterministica"
    alias.reviewed_at = utcnow_iso()
    alias.valid_from = alias.valid_from or utcnow_iso()
    alias.evidence_artifact_id = artifact.id
    alias.note = f"{provider_name} serve este modelo sob o nome {servido!r}, segundo o gateway"
    return True


def _upsert_endpoint(
    session: Session,
    *,
    source_id: int,
    model_slug: str,
    release_id: int | None,
    dados: dict,
    agora: str,
) -> ProviderEndpoint:
    tag = (dados.get("tag") or "").strip()
    provider_name = (dados.get("provider_name") or tag or "desconhecido").strip()
    slug, regiao = _slug_provider(tag, provider_name)
    provider = _get_or_create_provider(session, slug, provider_name)

    endpoint = session.scalar(
        select(ProviderEndpoint).where(
            ProviderEndpoint.provider_id == provider.id,
            ProviderEndpoint.model_slug == model_slug,
            ProviderEndpoint.source_endpoint_id == tag,
        )
    )
    if endpoint is None:
        endpoint = ProviderEndpoint(
            provider_id=provider.id,
            source_id=source_id,
            model_slug=model_slug,
            source_endpoint_id=tag,
            first_seen_at=agora,
            last_seen_at=agora,
        )
        session.add(endpoint)
    endpoint.last_seen_at = agora
    endpoint.region = regiao
    endpoint.quantization = _limpa(dados.get("quantization"))
    endpoint.served_model_ref = _modelo_servido(dados.get("name"))
    if release_id is not None:
        endpoint.model_release_id = release_id
    session.flush()
    return endpoint


async def collect_openrouter_endpoints(
    session: Session,
    *,
    settings: Settings | None = None,
    client: httpx.AsyncClient | None = None,
    only_slugs: list[str] | None = None,
    limit: int = LIMITE_PADRAO,
    base_url: str | None = None,
) -> CollectReport:
    settings = settings or get_settings()
    base = (base_url or settings.base_url).rstrip("/")
    own_client = client is None
    client = client or httpx.AsyncClient(timeout=60.0)

    source = get_or_create_source(session, SPEC)
    alvos = list(only_slugs or [])
    cortados = 0
    if not alvos:
        from obsv.catalog.policy import avaliar, load_policy_optional
        from obsv.catalog.queries import latest_catalog
        from obsv.db.models import CatalogPin

        try:
            policy = load_policy_optional(settings.root)
        except Exception:  # noqa: BLE001 - politica invalida nao impede coletar
            policy = None
        pins = {(p.source, p.model_slug): p.state for p in session.scalars(select(CatalogPin))}
        elegiveis = [
            row.model_slug
            for row in latest_catalog(session, source="openrouter")
            if avaliar(row, policy, pins.get((row.source, row.model_slug))).incluido
        ]
        alvos = sorted(elegiveis)[:limit]
        cortados = max(0, len(elegiveis) - len(alvos))

    report = CollectReport(source=SPEC.slug, fetched_at=utcnow_iso())
    if cortados:
        # Nunca cortar em silencio: a lista parcial nao pode parecer completa.
        report.warnings.append(
            f"{cortados} modelos elegiveis ficaram de fora deste lote (limite {limit}). "
            "Rode de novo com --limit maior ou --only para os que faltam."
        )

    agora = utcnow_iso()
    try:
        for slug in alvos:
            url = f"{base}/models/{slug}/endpoints"
            try:
                artifact, content, changed = await fetch_artifact(
                    session, source, url, client=client, settings=settings
                )
            except Exception as exc:  # noqa: BLE001 - uma falha nao derruba o lote
                report.warnings.append(f"{slug}: {exc}")
                continue

            report.artifact_path = artifact.storage_path
            report.artifact_sha256 = artifact.sha256
            report.changed = report.changed or changed

            dados = (json.loads(content) or {}).get("data") or {}
            endpoints = dados.get("endpoints") or []
            report.records += len(endpoints)
            release_id = _release_do_slug(session, source.id, slug)

            for bruto in endpoints:
                endpoint = _upsert_endpoint(
                    session,
                    source_id=source.id,
                    model_slug=slug,
                    release_id=release_id,
                    dados=bruto,
                    agora=agora,
                )
                if not changed:
                    # Conteudo identico ao da ultima coleta: atualizar
                    # `last_seen_at` basta. Gravar fotografia nova de algo que
                    # nao mudou so inflaria o historico.
                    continue

                session.add(
                    EndpointCapabilitySnapshot(
                        provider_endpoint_id=endpoint.id,
                        source_artifact_id=artifact.id,
                        observed_at=agora,
                        context_length=bruto.get("context_length"),
                        max_prompt_tokens=bruto.get("max_prompt_tokens"),
                        max_completion_tokens=bruto.get("max_completion_tokens"),
                        quantization=_limpa(bruto.get("quantization")),
                        supports_implicit_caching=bruto.get("supports_implicit_caching"),
                        status=bruto.get("status"),
                        supported_parameters_json=bruto.get("supported_parameters") or [],
                        pricing_json=bruto.get("pricing") or {},
                    )
                )
                registra_precos(
                    session,
                    model_ref=slug,
                    observed_at=agora,
                    componentes=componentes_do_openrouter(bruto.get("pricing") or {}),
                    source_id=source.id,
                    source_artifact_id=artifact.id,
                    provider_endpoint_id=endpoint.id,
                    model_release_id=release_id,
                    scope="endpoint",
                    notes=f"preco do endpoint {endpoint.source_endpoint_id}",
                )
                report.inserted += 1

                medidas = {
                    "latency_ms": bruto.get("latency_last_30m"),
                    "throughput_tps": bruto.get("throughput_last_30m"),
                    "uptime_5m": bruto.get("uptime_last_5m"),
                    "uptime_30m": bruto.get("uptime_last_30m"),
                    "uptime_1d": bruto.get("uptime_last_1d"),
                }
                if any(v is not None for v in medidas.values()):
                    session.add(
                        EndpointPerformanceSnapshot(
                            provider_endpoint_id=endpoint.id,
                            source_artifact_id=artifact.id,
                            observed_at=agora,
                            window_label="30m",
                            **medidas,
                        )
                    )

                servido = endpoint.served_model_ref
                if servido and release_id is not None and servido != slug:
                    _evidencia_de_identidade(
                        session,
                        source_id=source.id,
                        servido=servido,
                        release_id=release_id,
                        artifact=artifact,
                        provider_name=endpoint.provider.name,
                    )
            session.commit()
    finally:
        if own_client:
            await client.aclose()

    return report
