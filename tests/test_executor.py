import pytest
from conftest import EXAMPLE_SUITE, EXAMPLE_TARGETS, FakeAdapter
from sqlalchemy import func, select

from obsv.authoring.loader import load_suite, load_targets
from obsv.compile.planner import plan_run
from obsv.db.models import Attempt, Run
from obsv.db.session import session_scope
from obsv.runtime.executor import execute_run


def _plan(engine, **kwargs) -> int:
    with session_scope(engine) as session:
        return plan_run(
            session, load_suite(EXAMPLE_SUITE), load_targets(EXAMPLE_TARGETS), **kwargs
        ).run_id


async def test_execucao_grava_resposta_e_telemetria(engine, settings):
    run_id = _plan(engine, repeats=1)
    adapter = FakeAdapter(text="ola aluno")
    report = await execute_run(run_id, adapter, engine=engine, settings=settings)

    assert report.status == "completed"
    assert report.succeeded == 18
    with session_scope(engine) as session:
        attempt = session.scalars(select(Attempt).where(Attempt.run_id == run_id)).first()
    assert attempt.status == "ok"
    assert attempt.response_text == "ola aluno"
    assert attempt.cost_usd == pytest.approx(0.001)
    assert attempt.served_model
    assert attempt.provider_name == "FakeProvider"
    assert attempt.response_sha256
    assert attempt.artifact_path


async def test_rodar_de_novo_nao_reexecuta_nada(engine, settings):
    """A retomada e o que torna `obsv run` seguro de repetir."""
    run_id = _plan(engine, repeats=1)
    primeiro = FakeAdapter()
    await execute_run(run_id, primeiro, engine=engine, settings=settings)
    chamadas_iniciais = len(primeiro.calls)

    segundo = FakeAdapter()
    report = await execute_run(run_id, segundo, engine=engine, settings=settings)

    assert chamadas_iniciais == 18
    assert len(segundo.calls) == 0, "nao pode cobrar duas vezes pela mesma celula"
    assert report.executed == 0


async def test_falha_de_um_caso_nao_derruba_a_run(engine, settings):
    run_id = _plan(engine, repeats=1)
    adapter = FakeAdapter(fail_cases={"aeroporto"})
    report = await execute_run(run_id, adapter, engine=engine, settings=settings)

    assert report.status == "partial"
    assert report.failed == 3  # um caso x tres alvos
    assert report.succeeded == 15
    with session_scope(engine) as session:
        erro = session.scalars(
            select(Attempt).where(Attempt.run_id == run_id, Attempt.status == "error")
        ).first()
    assert erro.error_type == "simulated"


async def test_orcamento_interrompe_e_deixa_o_resto_pendente(engine, settings):
    run_id = _plan(engine, repeats=1)
    adapter = FakeAdapter(cost=0.01)
    report = await execute_run(
        run_id, adapter, engine=engine, settings=settings, budget_usd=0.05, concurrency=1
    )

    assert report.status == "partial"
    assert report.cost_usd >= 0.05
    assert report.skipped_budget > 0
    with session_scope(engine) as session:
        pendentes = session.scalar(
            select(func.count(Attempt.id)).where(
                Attempt.run_id == run_id, Attempt.status == "pending"
            )
        )
        run = session.get(Run, run_id)
    assert pendentes == report.skipped_budget
    assert run.status == "partial"


async def test_retomada_apos_orcamento_completa_a_run(engine, settings):
    run_id = _plan(engine, repeats=1)
    await execute_run(
        run_id,
        FakeAdapter(cost=0.01),
        engine=engine,
        settings=settings,
        budget_usd=0.05,
        concurrency=1,
    )
    report = await execute_run(
        run_id, FakeAdapter(cost=0.01), engine=engine, settings=settings, concurrency=1
    )
    assert report.status == "completed"
    with session_scope(engine) as session:
        pendentes = session.scalar(
            select(func.count(Attempt.id)).where(
                Attempt.run_id == run_id, Attempt.status == "pending"
            )
        )
    assert pendentes == 0


async def test_system_prompt_da_suite_chega_no_provider(engine, settings):
    run_id = _plan(engine, repeats=1)
    adapter = FakeAdapter()
    await execute_run(run_id, adapter, engine=engine, settings=settings)
    messages, _config = adapter.calls[0]
    assert messages[0]["role"] == "system"
    assert "professor de ingles" in messages[0]["content"]
