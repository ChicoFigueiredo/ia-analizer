"""Providers e endpoints: quem serve o modelo.

As fixtures sao payloads REAIS do OpenRouter, salvos no dia da implementacao.
Nenhum teste toca a rede.
"""

from __future__ import annotations

import json

import httpx
import pytest
import respx
from conftest import FIXTURES

from obsv.collect.openrouter_endpoints import collect_openrouter_endpoints
from obsv.db.models import (
    CatalogModelSnapshot,
    EndpointCapabilitySnapshot,
    EndpointPerformanceSnapshot,
    ExternalSource,
    ModelAlias,
    ModelRelease,
    Provider,
    ProviderEndpoint,
)
from obsv.db.session import session_scope, utcnow_iso
from obsv.identity import backfill
from obsv.identity.queries import endpoints_do_release

CLAUDE = FIXTURES / "openrouter-endpoints-claude.json"
DEEPSEEK = FIXTURES / "openrouter-endpoints-deepseek.json"

BASE = "https://api.test/v1"


def _prepara(engine, slugs: list[str]) -> None:
    """Catalogo + identidade resolvida, que e o estado antes de coletar endpoint."""
    with session_scope(engine) as session:
        session.add(ExternalSource(slug="openrouter", name="OpenRouter", source_type="api_oficial"))
        for slug in slugs:
            session.add(
                CatalogModelSnapshot(
                    source="openrouter",
                    model_slug=slug,
                    name=slug,
                    context_length=200_000,
                    price_prompt_usd=5e-6,
                    price_completion_usd=25e-6,
                    observed_at=utcnow_iso(),
                )
            )
    with session_scope(engine) as session:
        backfill(session)


def _rota(slug: str, fixture) -> None:
    respx.get(f"{BASE}/models/{slug}/endpoints").mock(
        return_value=httpx.Response(
            200, json=json.loads(fixture.read_text()), headers={"content-type": "application/json"}
        )
    )


@pytest.mark.asyncio
@respx.mock
async def test_coleta_registra_provider_endpoint_e_capacidade(engine, settings):
    _prepara(engine, ["anthropic/claude-opus-5"])
    _rota("anthropic/claude-opus-5", CLAUDE)

    with session_scope(engine) as session:
        report = await collect_openrouter_endpoints(
            session, settings=settings, only_slugs=["anthropic/claude-opus-5"], base_url=BASE
        )

    assert report.records == 9
    with session_scope(engine) as session:
        endpoints = session.query(ProviderEndpoint).all()
        assert len(endpoints) == 9
        # Nove endpoints, mas nao nove fabricantes: provider e quem SERVE.
        assert {p.name for p in session.query(Provider)} == {
            "Amazon Bedrock",
            "Anthropic",
            "Azure",
            "Google",
            "Claude Platform on AWS",
        }
        assert session.query(EndpointCapabilitySnapshot).count() == 9
        # Um release so: provider nao entra na identidade do modelo.
        assert session.query(ModelRelease).count() == 1


@pytest.mark.asyncio
@respx.mock
async def test_quantizacao_fica_no_endpoint(engine, settings):
    """`deepseek-chat` em fp4 e em fp8 e o mesmo modelo servido de dois jeitos."""
    _prepara(engine, ["deepseek/deepseek-chat"])
    _rota("deepseek/deepseek-chat", DEEPSEEK)

    with session_scope(engine) as session:
        await collect_openrouter_endpoints(
            session, settings=settings, only_slugs=["deepseek/deepseek-chat"], base_url=BASE
        )

    with session_scope(engine) as session:
        release = session.query(ModelRelease).one()  # um so
        linhas = endpoints_do_release(session, release.id)
        assert sorted(str(e["quantizacao"]) for e in linhas) == ["None", "fp4", "fp8"]
        # E cada quantizacao tem seu proprio preco.
        precos = {e["quantizacao"]: e["entrada_usd"] for e in linhas}
        assert precos["fp4"] != precos["fp8"]


@pytest.mark.asyncio
@respx.mock
async def test_regiao_so_quando_parece_regiao(engine, settings):
    _prepara(engine, ["anthropic/claude-opus-5"])
    _rota("anthropic/claude-opus-5", CLAUDE)

    with session_scope(engine) as session:
        await collect_openrouter_endpoints(
            session, settings=settings, only_slugs=["anthropic/claude-opus-5"], base_url=BASE
        )

    with session_scope(engine) as session:
        por_tag = {e.source_endpoint_id: e for e in session.query(ProviderEndpoint)}
        assert por_tag["amazon-bedrock/us-east-1"].region == "us-east-1"
        assert por_tag["google-vertex/europe"].region == "europe"
        # `claude-on-aws` nao e regiao - fica nulo em vez de virar uma inventada.
        assert por_tag["amazon-bedrock/claude-on-aws"].region is None


@pytest.mark.asyncio
@respx.mock
async def test_endpoint_declara_o_modelo_e_isso_e_evidencia(engine, settings):
    """O gateway diz que o endpoint serve `claude-opus-5-20260723`.

    Isso resolve, COM evidencia, o nome datado que a heuristica so sabia mandar
    para a fila.
    """
    _prepara(engine, ["anthropic/claude-opus-5"])
    _rota("anthropic/claude-opus-5", CLAUDE)

    with session_scope(engine) as session:
        await collect_openrouter_endpoints(
            session, settings=settings, only_slugs=["anthropic/claude-opus-5"], base_url=BASE
        )

    with session_scope(engine) as session:
        alias = (
            session.query(ModelAlias).filter_by(alias_text="anthropic/claude-opus-5-20260723").one()
        )
        assert alias.review_status == "aprovado"
        assert alias.match_method == "endpoint_declara_o_modelo"
        assert alias.evidence_artifact_id is not None  # aponta para o artefato bruto
        release = session.query(ModelRelease).one()
        assert alias.model_release_id == release.id


@pytest.mark.asyncio
@respx.mock
async def test_evidencia_nao_sobrescreve_decisao_humana(engine, settings):
    from obsv.identity import apply_decision, get_or_create_alias

    _prepara(engine, ["anthropic/claude-opus-5"])
    _rota("anthropic/claude-opus-5", CLAUDE)

    with session_scope(engine) as session:
        fonte = session.query(ExternalSource).one()
        alias, _ = get_or_create_alias(session, fonte, "anthropic/claude-opus-5-20260723")
        apply_decision(session, alias.id, decisao="rejeitar", reviewer="chico")

    with session_scope(engine) as session:
        await collect_openrouter_endpoints(
            session, settings=settings, only_slugs=["anthropic/claude-opus-5"], base_url=BASE
        )

    with session_scope(engine) as session:
        alias = (
            session.query(ModelAlias).filter_by(alias_text="anthropic/claude-opus-5-20260723").one()
        )
        assert alias.review_status == "rejeitado"
        assert alias.reviewed_by == "chico"


@pytest.mark.asyncio
@respx.mock
async def test_percentil_ausente_nao_vira_zero(engine, settings):
    """A fonte nao publica latencia nesta rota. Nulo permanece nulo."""
    _prepara(engine, ["anthropic/claude-opus-5"])
    _rota("anthropic/claude-opus-5", CLAUDE)

    with session_scope(engine) as session:
        await collect_openrouter_endpoints(
            session, settings=settings, only_slugs=["anthropic/claude-opus-5"], base_url=BASE
        )

    with session_scope(engine) as session:
        linhas = session.query(EndpointPerformanceSnapshot).all()
        assert linhas, "uptime existe, entao ha fotografia de performance"
        assert all(linha.latency_ms is None for linha in linhas)
        assert any(linha.uptime_30m is not None for linha in linhas)


@pytest.mark.asyncio
@respx.mock
async def test_segunda_coleta_nao_duplica_fotografia(engine, settings):
    _prepara(engine, ["anthropic/claude-opus-5"])
    _rota("anthropic/claude-opus-5", CLAUDE)

    for _ in range(2):
        with session_scope(engine) as session:
            await collect_openrouter_endpoints(
                session, settings=settings, only_slugs=["anthropic/claude-opus-5"], base_url=BASE
            )

    with session_scope(engine) as session:
        assert session.query(ProviderEndpoint).count() == 9
        assert session.query(EndpointCapabilitySnapshot).count() == 9


@pytest.mark.asyncio
@respx.mock
async def test_falha_de_um_modelo_nao_derruba_o_lote(engine, settings):
    _prepara(engine, ["anthropic/claude-opus-5", "deepseek/deepseek-chat"])
    _rota("deepseek/deepseek-chat", DEEPSEEK)
    respx.get(f"{BASE}/models/anthropic/claude-opus-5/endpoints").mock(
        return_value=httpx.Response(503, text="indisponivel")
    )

    with session_scope(engine) as session:
        report = await collect_openrouter_endpoints(
            session,
            settings=settings,
            only_slugs=["anthropic/claude-opus-5", "deepseek/deepseek-chat"],
            base_url=BASE,
        )

    assert any("claude-opus-5" in aviso for aviso in report.warnings)
    with session_scope(engine) as session:
        assert session.query(ProviderEndpoint).count() == 3  # o deepseek entrou


@pytest.mark.asyncio
@respx.mock
async def test_lote_limitado_avisa_o_que_ficou_de_fora(engine, settings):
    """Corte silencioso faz lista parcial parecer completa."""
    _prepara(engine, ["anthropic/claude-opus-5", "deepseek/deepseek-chat"])
    _rota("anthropic/claude-opus-5", CLAUDE)

    with session_scope(engine) as session:
        report = await collect_openrouter_endpoints(
            session, settings=settings, limit=1, base_url=BASE
        )

    assert any("ficaram de fora" in aviso for aviso in report.warnings)
