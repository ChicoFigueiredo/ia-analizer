import pytest
from conftest import EXAMPLE_SUITE, EXAMPLE_TARGETS, FakeAdapter, FakeAgent
from sqlalchemy import select

from obsv.authoring.loader import load_suite, load_targets
from obsv.compile.planner import plan_run
from obsv.db.models import HumanReviewTask, Measurement, MeasurementBatch
from obsv.db.session import session_scope
from obsv.metrics.runner import measure_run, submit_human_score
from obsv.runtime.executor import execute_run

RESPOSTA = (
    "Quase la! Em ingles a gente nao 'tem' idade, a gente 'e' a idade. "
    "Entao o certo e I am 15 years old. Por exemplo: I am 15 and my sister is 12. "
    "Tenta escrever de novo a sua frase com essa estrutura?"
)


async def _run_pronta(engine, settings, *, repeats=1, text=RESPOSTA):
    with session_scope(engine) as session:
        run_id = plan_run(
            session, load_suite(EXAMPLE_SUITE), load_targets(EXAMPLE_TARGETS), repeats=repeats
        ).run_id
    await execute_run(run_id, FakeAdapter(text=text), engine=engine, settings=settings)
    return run_id


async def test_medicao_grava_telemetria_e_deterministicas(engine, settings):
    run_id = await _run_pronta(engine, settings)
    loaded = load_suite(EXAMPLE_SUITE)
    report = await measure_run(run_id, loaded, engine=engine, settings=settings, agent=FakeAgent())

    assert report.measured > 0
    with session_scope(engine) as session:
        tipos = set(
            session.scalars(
                select(Measurement.measurer_type)
                .join(MeasurementBatch, Measurement.batch_id == MeasurementBatch.id)
                .where(MeasurementBatch.run_id == run_id)
            )
        )
    assert {"telemetry", "deterministic", "judge"} <= tipos


async def test_medir_de_novo_nao_duplica_sem_force(engine, settings):
    run_id = await _run_pronta(engine, settings)
    loaded = load_suite(EXAMPLE_SUITE)
    primeiro = await measure_run(
        run_id, loaded, engine=engine, settings=settings, agent=FakeAgent()
    )
    segundo = await measure_run(run_id, loaded, engine=engine, settings=settings, agent=FakeAgent())

    assert primeiro.measured > 0
    assert segundo.measured == 0
    assert any("ja medido" in s for s in segundo.skipped)


async def test_force_cria_batch_novo_preservando_o_antigo(engine, settings):
    """Trocar a rubrica nao apaga a medicao anterior - ela vira historico."""
    run_id = await _run_pronta(engine, settings)
    loaded = load_suite(EXAMPLE_SUITE)
    await measure_run(run_id, loaded, engine=engine, settings=settings, agent=FakeAgent(score=2.0))
    await measure_run(
        run_id, loaded, engine=engine, settings=settings, agent=FakeAgent(score=4.0), force=True
    )
    with session_scope(engine) as session:
        batches = list(
            session.scalars(
                select(MeasurementBatch).where(
                    MeasurementBatch.run_id == run_id, MeasurementBatch.kind == "judge"
                )
            )
        )
    assert len(batches) == 2


async def test_juiz_nao_ve_o_nome_do_modelo(engine, settings):
    """Avaliacao as cegas: se o juiz sabe quem respondeu, a nota vale menos."""
    run_id = await _run_pronta(engine, settings)
    agent = FakeAgent()
    await measure_run(
        run_id, load_suite(EXAMPLE_SUITE), engine=engine, settings=settings, agent=agent
    )
    assert agent.prompts
    for prompt in agent.prompts:
        texto = prompt["system"] + prompt["user"]
        for marcador in ("gemini", "gpt-5", "deepseek", "openai/", "google/"):
            assert marcador not in texto.lower()


async def test_medicao_so_roda_sobre_attempts_bem_sucedidos(engine, settings):
    with session_scope(engine) as session:
        run_id = plan_run(
            session, load_suite(EXAMPLE_SUITE), load_targets(EXAMPLE_TARGETS), repeats=1
        ).run_id
    await execute_run(
        run_id,
        FakeAdapter(text=RESPOSTA, fail_cases={"aeroporto"}),
        engine=engine,
        settings=settings,
    )
    report = await measure_run(
        run_id, load_suite(EXAMPLE_SUITE), engine=engine, settings=settings, agent=FakeAgent()
    )
    with session_scope(engine) as session:
        medidos = set(
            session.scalars(
                select(Measurement.attempt_id)
                .join(MeasurementBatch, Measurement.batch_id == MeasurementBatch.id)
                .where(MeasurementBatch.run_id == run_id)
            )
        )
    assert report.measured > 0
    assert len(medidos) == 15  # 18 - 3 que falharam


async def test_juiz_quebrado_vira_erro_registrado_nao_nota(engine, settings):
    run_id = await _run_pronta(engine, settings)
    report = await measure_run(
        run_id,
        load_suite(EXAMPLE_SUITE),
        engine=engine,
        settings=settings,
        agent=FakeAgent(fail=True),
        metric_keys=["didatica"],
    )
    assert report.errors
    with session_scope(engine) as session:
        m = session.scalars(select(Measurement).where(Measurement.metric_key == "didatica")).first()
    assert m.value_raw is None
    assert m.error


async def test_metrica_humana_cria_fila_e_aceita_nota(engine, settings):
    run_id = await _run_pronta(engine, settings)
    loaded = load_suite(EXAMPLE_SUITE)
    report = await measure_run(run_id, loaded, engine=engine, settings=settings, agent=FakeAgent())
    assert report.human_tasks_created == 18

    with session_scope(engine) as session:
        task = session.scalars(select(HumanReviewTask)).first()
        medicao = submit_human_score(session, loaded, task.id, score=3.0, justification="soa bem")
        assert medicao.value_raw == 3.0
        assert task.status == "done"


async def test_nota_humana_fora_da_escala_e_recusada(engine, settings):
    run_id = await _run_pronta(engine, settings)
    loaded = load_suite(EXAMPLE_SUITE)
    await measure_run(run_id, loaded, engine=engine, settings=settings, agent=FakeAgent())
    with session_scope(engine) as session:
        task = session.scalars(select(HumanReviewTask)).first()
        with pytest.raises(Exception, match="fora da escala"):
            submit_human_score(session, loaded, task.id, score=99.0)


async def test_medir_com_suite_alterada_e_recusado(engine, settings, tmp_path):
    """Medir com metodologia diferente da executada produz numero sem procedencia."""
    import shutil

    run_id = await _run_pronta(engine, settings)
    copia = tmp_path / "suite-copia"
    shutil.copytree(EXAMPLE_SUITE, copia)
    rubrica = copia / "rubrics" / "didatica.md"
    rubrica.write_text(rubrica.read_text() + "\n\nCriterio novo adicionado depois.\n")

    with pytest.raises(Exception, match="mudou desde a run"):
        await measure_run(
            run_id, load_suite(copia), engine=engine, settings=settings, agent=FakeAgent()
        )
