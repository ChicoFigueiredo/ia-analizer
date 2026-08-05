import pytest
from conftest import EXAMPLE_PROFILE, EXAMPLE_SUITE, EXAMPLE_TARGETS, FakeAdapter, FakeAgent

from obsv.authoring.loader import load_profile, load_suite, load_targets
from obsv.compile.planner import plan_run
from obsv.db.session import session_scope
from obsv.metrics.runner import measure_run
from obsv.runtime.executor import execute_run
from obsv.scoring.aggregate import build_leaderboard, register_profile

RESPOSTA = (
    "Quase la! Em ingles a idade a gente usa com o verbo to be. O certo e I am 15 years old. "
    "Por exemplo: I am 15 and my brother is 12. Quer tentar escrever a sua frase de novo?"
)


async def _board(engine, settings, *, profile=None, judge_score=3.0, repeats=1):
    with session_scope(engine) as session:
        run_id = plan_run(
            session, load_suite(EXAMPLE_SUITE), load_targets(EXAMPLE_TARGETS), repeats=repeats
        ).run_id
    await execute_run(run_id, FakeAdapter(text=RESPOSTA), engine=engine, settings=settings)
    await measure_run(
        run_id,
        load_suite(EXAMPLE_SUITE),
        engine=engine,
        settings=settings,
        agent=FakeAgent(score=judge_score),
    )
    with session_scope(engine) as session:
        return build_leaderboard(session, run_id, profile=profile), run_id


async def test_sem_perfil_nao_ha_score_composto(engine, settings):
    board, _ = await _board(engine, settings)
    assert board.profile_slug is None
    assert all(e.composite is None for e in board.entries)


async def test_com_perfil_ordena_e_reporta_cobertura(engine, settings):
    profile = load_profile(EXAMPLE_PROFILE)
    board, _ = await _board(engine, settings, profile=profile)

    assert board.profile_slug == "conversa-aluno"
    assert all(e.composite is not None for e in board.entries)
    scores = [e.composite for e in board.entries]
    assert scores == sorted(scores, reverse=True)
    # 'naturalidade' e humana e ninguem pontuou ainda: cobertura precisa cair.
    assert all(e.coverage < 1.0 for e in board.entries)
    assert all("naturalidade" in e.missing_metrics for e in board.entries)
    assert any("naturalidade" in w for w in board.warnings)


async def test_metrica_com_escala_normaliza_contra_a_propria_escala(engine, settings):
    board, _ = await _board(
        engine, settings, profile=load_profile(EXAMPLE_PROFILE), judge_score=2.0
    )
    entry = board.entries[0]
    # nota 2 numa escala 0..4 tem que virar 0.5, independente dos outros alvos
    assert entry.metrics["didatica"].normalized == pytest.approx(0.5)


async def test_metrica_menor_e_melhor_inverte_na_normalizacao(engine, settings):
    board, _ = await _board(engine, settings, profile=load_profile(EXAMPLE_PROFILE))
    custos = [(e.metrics["custo"].mean, e.metrics["custo"].normalized) for e in board.entries]
    mais_barato = min(custos)[0]
    for media, normalizado in custos:
        if media == mais_barato:
            assert normalizado == pytest.approx(1.0)


async def test_pareto_marca_apenas_os_nao_dominados(engine, settings):
    board, _ = await _board(engine, settings, profile=load_profile(EXAMPLE_PROFILE))
    pareto = [e for e in board.entries if e.pareto]
    assert pareto
    for dominado in (e for e in board.entries if not e.pareto):
        assert any(
            p.cost_usd_mean <= dominado.cost_usd_mean and p.composite >= dominado.composite
            for p in pareto
        )


async def test_desvio_entre_repeticoes_e_calculado(engine, settings):
    board, _ = await _board(engine, settings, repeats=3)
    # o adapter falso responde sempre igual, entao o desvio precisa ser zero
    assert board.entries[0].metrics["didatica"].repeat_stdev == pytest.approx(0.0)


def test_trocar_peso_sem_versionar_e_recusado(engine, tmp_path):
    import yaml

    caminho = tmp_path / "p.yaml"
    caminho.write_text(
        yaml.safe_dump({"profile": "p", "name": "P", "version": 1, "weights": {"custo": 1.0}})
    )
    with session_scope(engine) as session:
        register_profile(session, load_profile(caminho))

    caminho.write_text(
        yaml.safe_dump({"profile": "p", "name": "P", "version": 1, "weights": {"custo": 0.5}})
    )
    with session_scope(engine) as session, pytest.raises(ValueError, match="Incremente"):
        register_profile(session, load_profile(caminho))


async def test_leaderboard_expoe_a_unidade_da_telemetria(engine, settings):
    """Sem a unidade, o painel mostraria latencia em milissegundo cru."""
    board, _ = await _board(engine, settings, profile=load_profile(EXAMPLE_PROFILE))
    metrics = board.entries[0].metrics
    assert metrics["latencia"].unit == "latency_ms"
    assert metrics["custo"].unit == "cost_usd"
    # Metrica que nao e telemetria nao tem campo de origem.
    assert metrics["tamanho-adequado"].unit is None
