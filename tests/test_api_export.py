import json

import httpx
import pytest
import respx
from conftest import (
    EXAMPLE_PROFILE,
    EXAMPLE_SUITE,
    EXAMPLE_TARGETS,
    FIXTURES,
    FakeAdapter,
    FakeAgent,
)
from fastapi.testclient import TestClient

from obsv.authoring.loader import load_profile, load_suite, load_targets
from obsv.compile.planner import plan_run
from obsv.db.session import session_scope
from obsv.export.writer import (
    attempts_csv,
    leaderboard_csv,
    leaderboard_markdown,
    measurements_csv,
)
from obsv.metrics.runner import measure_run
from obsv.runtime.executor import execute_run
from obsv.scoring.aggregate import build_leaderboard

FIXTURES_DEEPSWE = FIXTURES / "deepswe-leaderboard.json"
FIXTURES_OPENROUTER = FIXTURES / "openrouter-models.json"


@pytest.fixture
async def run_id(engine, settings):
    with session_scope(engine) as session:
        rid = plan_run(
            session, load_suite(EXAMPLE_SUITE), load_targets(EXAMPLE_TARGETS), repeats=1
        ).run_id
    await execute_run(
        rid,
        FakeAdapter(text="Resposta de teste com I am 15 years old dentro."),
        engine=engine,
        settings=settings,
    )
    await measure_run(
        rid, load_suite(EXAMPLE_SUITE), engine=engine, settings=settings, agent=FakeAgent()
    )
    return rid


async def test_export_markdown_traz_procedencia(engine, run_id):
    with session_scope(engine) as session:
        board = build_leaderboard(session, run_id, profile=load_profile(EXAMPLE_PROFILE))
    md = leaderboard_markdown(board)
    assert "conversa-aluno" in md
    assert "Procedencia" in md
    assert "config_hash" in md


async def test_export_csv_tem_uma_linha_por_alvo(engine, run_id):
    with session_scope(engine) as session:
        board = build_leaderboard(session, run_id, profile=load_profile(EXAMPLE_PROFILE))
    linhas = leaderboard_csv(board).strip().splitlines()
    assert len(linhas) == 1 + len(board.entries)
    assert "composite" in linhas[0]


async def test_export_attempts_e_measurements(engine, run_id):
    with session_scope(engine) as session:
        attempts = attempts_csv(session, run_id)
        measurements = measurements_csv(session, run_id)
    assert len(attempts.strip().splitlines()) == 19  # cabecalho + 18
    assert "model_served" in attempts
    assert "methodology_sha256" in measurements


async def test_api_expoe_run_leaderboard_e_detalhe(engine, settings, run_id):
    from obsv.api.app import api

    client = TestClient(api)

    saude = client.get("/api/health").json()
    assert saude["agent_key_configured"] is True

    runs = client.get("/api/runs").json()
    assert any(r["id"] == run_id for r in runs)

    board = client.get(f"/api/runs/{run_id}/leaderboard?profile=conversa-aluno").json()
    assert board["profile"] == "conversa-aluno"
    assert len(board["entries"]) == 3

    attempts = client.get(f"/api/runs/{run_id}/attempts").json()
    detalhe = client.get(f"/api/attempts/{attempts[0]['id']}").json()
    assert detalhe["response_text"]
    assert detalhe["config_hash"]
    assert detalhe["measurements"]


async def test_api_de_revisao_e_as_cegas_e_grava_nota(engine, settings, run_id):
    from obsv.api.app import api

    client = TestClient(api)
    fila = client.get(f"/api/runs/{run_id}/review").json()
    assert fila

    item = fila[0]
    # O alvo nao pode vazar para quem esta avaliando as cegas.
    assert "target" not in item and "model" not in item
    assert item["rubric"]

    resposta = client.post(
        f"/api/review/{item['task_id']}", json={"score": 3, "justification": "ok"}
    )
    assert resposta.status_code == 200
    assert resposta.json()["ok"] is True

    fora_da_escala = client.post(f"/api/review/{fila[1]['task_id']}", json={"score": 99})
    assert fora_da_escala.status_code == 400


def test_index_e_servido(engine, settings):
    from obsv.api.app import api

    html = TestClient(api).get("/")
    assert html.status_code == 200
    assert "Observatório" in html.text


@respx.mock
async def test_api_expoe_fontes_catalogo_e_benchmarks(engine, settings):
    """As telas de dados externos precisam desses tres endpoints."""
    from obsv.collect.deepswe import LEADERBOARD_URL, collect_deepswe
    from obsv.collect.openrouter import collect_openrouter

    url_or = "https://api.test/v1/models"
    respx.get(LEADERBOARD_URL).mock(
        return_value=httpx.Response(200, json=json.loads(FIXTURES_DEEPSWE.read_text()))
    )
    respx.get(url_or).mock(
        return_value=httpx.Response(200, json=json.loads(FIXTURES_OPENROUTER.read_text()))
    )
    with session_scope(engine) as session:
        await collect_deepswe(session, settings=settings)
        await collect_openrouter(session, settings=settings, url=url_or)

    from obsv.api.app import api

    client = TestClient(api)

    fontes = client.get("/api/sources").json()
    slugs = {s["slug"] for s in fontes["sources"]}
    assert {"deepswe", "openrouter", "imagerouter"} <= slugs
    deepswe = next(s for s in fontes["sources"] if s["slug"] == "deepswe")
    assert deepswe["last_sha256"] and deepswe["attribution_required"] is True
    # Fontes que exigem chave ficam visiveis em vez de sumirem.
    assert any(c["slug"] == "llm-stats" for c in fontes["needs_credentials"])

    catalogo = client.get("/api/catalog?source=openrouter").json()
    assert catalogo["total"] == 8
    assert catalogo["models"][0]["slug"]

    lista = client.get("/api/benchmarks").json()
    assert any(b["slug"] == "deepswe" for b in lista)

    detalhe = client.get("/api/benchmarks/deepswe?metric=pass_at_1").json()
    assert detalhe["metric"] == "pass_at_1"
    assert len(detalhe["observations"]) == 6
    assert detalhe["attribution_text"]
    primeira = detalhe["observations"][0]
    assert primeira["artifact_sha256"] and primeira["source_url"]
    # Ordenado do melhor para o pior.
    valores = [o["value"] for o in detalhe["observations"]]
    assert valores == sorted(valores, reverse=True)


def test_api_benchmark_inexistente_da_404(engine, settings):
    from obsv.api.app import api

    assert TestClient(api).get("/api/benchmarks/nao-existe").status_code == 404


@respx.mock
async def test_api_catalogo_aplica_politica_e_marcacao(engine, settings, monkeypatch, tmp_path):
    """A tela precisa saber o que entra, e por quê."""
    from obsv.collect.openrouter import collect_openrouter

    url = "https://api.test/v1/models"
    respx.get(url).mock(
        return_value=httpx.Response(200, json=json.loads(FIXTURES_OPENROUTER.read_text()))
    )
    with session_scope(engine) as session:
        await collect_openrouter(session, settings=settings, url=url)

    from obsv.api.app import api

    client = TestClient(api)

    # sem politica no disco de teste: tudo entra
    sem = client.get("/api/catalog").json()
    assert sem["incluidos"] == sem["total"] > 0

    # marcacao manual sobrepoe e aparece rotulada como tal
    alvo = sem["models"][0]
    ok = client.post(
        "/api/catalog/pin",
        json={"source": alvo["source"], "slug": alvo["slug"], "state": "oculto"},
    )
    assert ok.status_code == 200

    depois = client.get("/api/catalog").json()
    oculto = next(m for m in depois["models"] if m["slug"] == alvo["slug"])
    assert oculto["incluido"] is False
    assert oculto["origem"] == "marcacao"
    assert depois["incluidos"] == sem["incluidos"] - 1

    # `incluidos=true` tira da lista
    filtrado = client.get("/api/catalog?incluidos=true").json()
    assert all(m["slug"] != alvo["slug"] for m in filtrado["models"])

    # limpar devolve o modelo para a decisao da politica
    client.post(
        "/api/catalog/pin", json={"source": alvo["source"], "slug": alvo["slug"], "state": None}
    )
    limpo = client.get("/api/catalog").json()
    assert limpo["incluidos"] == sem["incluidos"]


def test_api_pin_recusa_estado_invalido(engine, settings):
    from obsv.api.app import api

    resposta = TestClient(api).post(
        "/api/catalog/pin", json={"source": "openrouter", "slug": "x/y", "state": "talvez"}
    )
    assert resposta.status_code == 400


async def test_api_matrix_abre_o_resultado_por_caso(engine, settings, run_id):
    """O ranking agrega; o mapa precisa mostrar caso a caso."""
    from obsv.api.app import api

    dados = TestClient(api).get(f"/api/runs/{run_id}/matrix").json()
    assert dados["metric"]
    assert len(dados["targets"]) == 3
    assert len(dados["cases"]) == 6
    assert len(dados["cells"]) == 18  # 3 alvos x 6 casos
    assert all(c["n"] >= 1 for c in dados["cells"])


@respx.mock
async def test_api_compare_junta_catalogo_externo_e_proprio(engine, settings, run_id):
    from obsv.collect.deepswe import LEADERBOARD_URL, collect_deepswe
    from obsv.collect.openrouter import collect_openrouter

    url = "https://api.test/v1/models"
    respx.get(url).mock(
        return_value=httpx.Response(200, json=json.loads(FIXTURES_OPENROUTER.read_text()))
    )
    respx.get(LEADERBOARD_URL).mock(
        return_value=httpx.Response(200, json=json.loads(FIXTURES_DEEPSWE.read_text()))
    )
    with session_scope(engine) as session:
        await collect_openrouter(session, settings=settings, url=url)
        await collect_deepswe(session, settings=settings)

    from obsv.api.app import api

    client = TestClient(api)
    catalogo = client.get("/api/catalog").json()
    alvos = [m["slug"] for m in catalogo["models"][:2]]

    dados = client.get(f"/api/compare?slugs={','.join(alvos)}").json()
    assert len(dados["models"]) == 2
    assert {m["slug"] for m in dados["models"]} == set(alvos)
    # sem modelo pedido, nao inventa nada
    assert client.get("/api/compare").json() == {"models": [], "external": [], "own": []}
