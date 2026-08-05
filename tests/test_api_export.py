import pytest
from conftest import EXAMPLE_PROFILE, EXAMPLE_SUITE, EXAMPLE_TARGETS, FakeAdapter, FakeAgent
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
