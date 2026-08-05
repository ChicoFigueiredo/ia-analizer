"""Testes dos coletores. Nenhum toca a rede: tudo vem de fixture via respx."""

import json

import httpx
import pytest
import respx
from conftest import FIXTURES
from sqlalchemy import func, select

from obsv.catalog.queries import latest_catalog, price_changes
from obsv.collect import collect
from obsv.collect.base import normalize_ref
from obsv.collect.deepswe import LEADERBOARD_URL, collect_deepswe
from obsv.collect.imagerouter import MODELS_URL as IMAGEROUTER_URL
from obsv.collect.imagerouter import collect_imagerouter
from obsv.collect.openrouter import collect_openrouter
from obsv.db.models import (
    Benchmark,
    BenchmarkObservation,
    BenchmarkVersion,
    CatalogModelSnapshot,
    ExternalSource,
    SourceArtifact,
)
from obsv.db.session import session_scope

OPENROUTER_URL = "https://api.test/v1/models"


def fixture(name: str) -> dict | list:
    return json.loads((FIXTURES / name).read_text())


@respx.mock
async def test_deepswe_importa_uma_linha_por_configuracao(engine, settings):
    respx.get(LEADERBOARD_URL).mock(
        return_value=httpx.Response(200, json=fixture("deepswe-leaderboard.json"))
    )
    with session_scope(engine) as session:
        report = await collect_deepswe(session, settings=settings)

    assert report.changed
    assert report.records == 6
    # 6 configuracoes x 2 metricas (pass@1 e pass@4)
    assert report.inserted == 12

    with session_scope(engine) as session:
        bench = session.scalar(select(Benchmark).where(Benchmark.slug == "deepswe"))
        assert bench is not None
        rows = list(
            session.scalars(
                select(BenchmarkObservation).where(BenchmarkObservation.metric_name == "pass_at_1")
            )
        )
    assert len(rows) == 6
    # O mesmo modelo aparece em esforcos diferentes - e cada um e uma linha.
    opus = [r for r in rows if r.source_model_ref == "claude-opus-5"]
    assert len({r.reasoning_effort for r in opus}) == len(opus) > 1


@respx.mock
async def test_deepswe_preserva_intervalo_de_confianca_e_custo(engine, settings):
    respx.get(LEADERBOARD_URL).mock(
        return_value=httpx.Response(200, json=fixture("deepswe-leaderboard.json"))
    )
    with session_scope(engine) as session:
        await collect_deepswe(session, settings=settings)
        obs = session.scalar(
            select(BenchmarkObservation).where(BenchmarkObservation.metric_name == "pass_at_1")
        )
    assert obs.ci_low is not None and obs.ci_high is not None
    assert obs.ci_low < obs.metric_value < obs.ci_high
    assert obs.cost_usd_mean and obs.cost_usd_mean > 0
    assert obs.agent_steps_mean and obs.agent_steps_mean > 0
    # pass@4 nao vem com IC: a fonte so calcula para pass@1.
    with session_scope(engine) as session:
        p4 = session.scalar(
            select(BenchmarkObservation).where(BenchmarkObservation.metric_name == "pass_at_4")
        )
    assert p4.ci_low is None


@respx.mock
async def test_coletar_duas_vezes_nao_duplica(engine, settings):
    """Conteudo identico nao vira artefato novo nem observacao duplicada."""
    respx.get(LEADERBOARD_URL).mock(
        return_value=httpx.Response(200, json=fixture("deepswe-leaderboard.json"))
    )
    with session_scope(engine) as session:
        await collect_deepswe(session, settings=settings)
    with session_scope(engine) as session:
        segundo = await collect_deepswe(session, settings=settings)

    assert segundo.changed is False
    assert segundo.inserted == 0
    assert any("identico" in w for w in segundo.warnings)

    with session_scope(engine) as session:
        artefatos = session.scalar(select(func.count(SourceArtifact.id)))
        observacoes = session.scalar(select(func.count(BenchmarkObservation.id)))
    assert artefatos == 1
    assert observacoes == 12


@respx.mock
async def test_artefato_bruto_e_gravado_com_hash(engine, settings):
    respx.get(LEADERBOARD_URL).mock(
        return_value=httpx.Response(200, json=fixture("deepswe-leaderboard.json"))
    )
    with session_scope(engine) as session:
        report = await collect_deepswe(session, settings=settings)
        artifact = session.scalar(select(SourceArtifact))

    caminho = settings.root / report.artifact_path
    assert caminho.exists(), "o payload bruto precisa existir no disco"
    assert len(artifact.sha256) == 64
    assert artifact.source_url == LEADERBOARD_URL
    assert artifact.size_bytes > 0


@respx.mock
async def test_openrouter_normaliza_precos_e_modalidades(engine, settings):
    respx.get(OPENROUTER_URL).mock(
        return_value=httpx.Response(200, json=fixture("openrouter-models.json"))
    )
    with session_scope(engine) as session:
        report = await collect_openrouter(session, settings=settings, url=OPENROUTER_URL)
        rows = latest_catalog(session, source="openrouter")

    assert report.inserted == 8
    assert len(rows) == 8
    com_preco = [r for r in rows if r.price_prompt_usd is not None]
    assert com_preco, "ao menos um modelo precisa ter preco por token"
    assert all(r.pricing_json.get("unit") == "USD por token" for r in rows)


@respx.mock
async def test_imagerouter_nao_finge_preco_por_token(engine, settings):
    """Preco por geracao nao vira preco por token - as colunas ficam vazias."""
    respx.get(IMAGEROUTER_URL).mock(
        return_value=httpx.Response(200, json=fixture("imagerouter-models.json"))
    )
    with session_scope(engine) as session:
        report = await collect_imagerouter(session, settings=settings)
        rows = latest_catalog(session, source="imagerouter")

    assert report.inserted == 6
    assert all(r.price_prompt_usd is None for r in rows)
    assert all(r.price_completion_usd is None for r in rows)
    assert all("geracao" in (r.pricing_json.get("unit") or "") for r in rows)
    assert any("image" in (r.modalities_json.get("output") or []) for r in rows)


@respx.mock
async def test_fonte_registra_atribuicao(engine, settings):
    respx.get(LEADERBOARD_URL).mock(
        return_value=httpx.Response(200, json=fixture("deepswe-leaderboard.json"))
    )
    with session_scope(engine) as session:
        await collect_deepswe(session, settings=settings)
        source = session.scalar(select(ExternalSource).where(ExternalSource.slug == "deepswe"))
    assert source.attribution_required is True
    assert source.attribution_text
    assert source.terms_url


@respx.mock
async def test_http_de_erro_vira_erro_explicito(engine, settings):
    respx.get(LEADERBOARD_URL).mock(return_value=httpx.Response(503, text="indisponivel"))
    with session_scope(engine) as session, pytest.raises(Exception, match="HTTP 503"):
        await collect_deepswe(session, settings=settings)


async def test_coletor_desconhecido_lista_os_disponiveis(engine):
    with session_scope(engine) as session, pytest.raises(KeyError, match="Disponiveis"):
        await collect("nao-existe", session)


def test_normalize_ref_nao_resolve_identidade():
    """Normalizar e so uniformizar caixa e separador - nao e reconciliar."""
    assert normalize_ref("Claude Opus 5") == "claude-opus-5"
    assert normalize_ref("GPT_5_Mini") == "gpt-5-mini"
    # Prefixo de autor continua diferente: sao refs distintas, de propósito.
    assert normalize_ref("anthropic/claude-opus-5") != normalize_ref("claude-opus-5")


def test_diff_de_preco_entre_duas_fotografias(engine):
    with session_scope(engine) as session:
        session.add(
            CatalogModelSnapshot(
                source="openrouter",
                model_slug="x/y",
                price_prompt_usd=1e-6,
                price_completion_usd=2e-6,
                observed_at="2026-08-01T00:00:00+00:00",
            )
        )
        session.add(
            CatalogModelSnapshot(
                source="openrouter",
                model_slug="x/y",
                price_prompt_usd=2e-6,
                price_completion_usd=2e-6,
                observed_at="2026-08-02T00:00:00+00:00",
            )
        )
    with session_scope(engine) as session:
        changes = price_changes(session)

    assert len(changes) == 1
    change = changes[0]
    assert change.field == "price_prompt_usd"
    assert change.pct == pytest.approx(100.0)


@respx.mock
async def test_versao_do_benchmark_vem_da_data_da_fonte(engine, settings):
    payload = fixture("deepswe-leaderboard.json")
    respx.get(LEADERBOARD_URL).mock(return_value=httpx.Response(200, json=payload))
    with session_scope(engine) as session:
        await collect_deepswe(session, settings=settings)
        version = session.scalar(select(BenchmarkVersion))
    assert version.version_label.startswith("live-")
    assert version.task_count == payload["n_tasks_in_set"]
    assert version.unit_note
