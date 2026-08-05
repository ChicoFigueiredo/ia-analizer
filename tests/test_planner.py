import pytest
import yaml
from conftest import EXAMPLE_SUITE, EXAMPLE_TARGETS
from sqlalchemy import func, select

from obsv.authoring.loader import load_suite, load_targets
from obsv.compile.planner import plan_run, register_suite_version
from obsv.core.errors import SuiteVersionConflict
from obsv.db.models import Attempt, ExecutionConfiguration
from obsv.db.session import session_scope


def test_plano_materializa_a_matriz(engine):
    loaded = load_suite(EXAMPLE_SUITE)
    targets = load_targets(EXAMPLE_TARGETS)
    with session_scope(engine) as session:
        result = plan_run(session, loaded, targets, repeats=2)
        total = session.scalar(
            select(func.count(Attempt.id)).where(Attempt.run_id == result.run_id)
        )
    assert result.cases == 6
    assert len(result.targets) == 3
    assert total == 6 * 2 * 3 == result.attempts


def test_todos_os_attempts_nascem_pendentes(engine):
    loaded = load_suite(EXAMPLE_SUITE)
    targets = load_targets(EXAMPLE_TARGETS)
    with session_scope(engine) as session:
        result = plan_run(session, loaded, targets, repeats=1)
        statuses = set(
            session.scalars(select(Attempt.status).where(Attempt.run_id == result.run_id))
        )
    assert statuses == {"pending"}


def test_filtro_por_tag_reduz_os_casos(engine):
    loaded = load_suite(EXAMPLE_SUITE)
    targets = load_targets(EXAMPLE_TARGETS)
    with session_scope(engine) as session:
        result = plan_run(session, loaded, targets, repeats=1, only_tags=["role-play"])
    assert result.cases == 1


def test_alterar_a_suite_sem_versionar_e_recusado(engine, tmp_path):
    """Metodologia so e auditavel se a versao for imutavel."""
    (tmp_path / "cases").mkdir()
    suite_file = tmp_path / "suite.yaml"
    base = {
        "suite": "s",
        "name": "S",
        "version": 1,
        "metrics": [{"key": "custo", "type": "telemetry", "field": "cost_usd"}],
    }
    suite_file.write_text(yaml.safe_dump(base))
    (tmp_path / "cases" / "c.yaml").write_text(yaml.safe_dump([{"key": "c1", "prompt": "oi"}]))

    with session_scope(engine) as session:
        register_suite_version(session, load_suite(tmp_path))

    (tmp_path / "cases" / "c.yaml").write_text(
        yaml.safe_dump([{"key": "c1", "prompt": "prompt diferente"}])
    )
    with session_scope(engine) as session, pytest.raises(SuiteVersionConflict, match="incremente"):
        register_suite_version(session, load_suite(tmp_path))


def test_mesma_suite_inalterada_reaproveita_a_versao(engine):
    loaded = load_suite(EXAMPLE_SUITE)
    with session_scope(engine) as session:
        primeira = register_suite_version(session, loaded).id
    with session_scope(engine) as session:
        segunda = register_suite_version(session, load_suite(EXAMPLE_SUITE)).id
    assert primeira == segunda


def test_reasoning_diferente_gera_configuracoes_diferentes(engine, tmp_path):
    """O ponto do grafico e a configuracao, nao o modelo."""
    targets_file = tmp_path / "targets.yaml"
    targets_file.write_text(
        yaml.safe_dump(
            {
                "targets": [
                    {"label": "m-high", "model": "x/y", "reasoning": {"effort": "high"}},
                    {"label": "m-max", "model": "x/y", "reasoning": {"effort": "max"}},
                ]
            }
        )
    )
    loaded = load_suite(EXAMPLE_SUITE)
    with session_scope(engine) as session:
        result = plan_run(session, loaded, load_targets(targets_file), repeats=1)
        n_configs = session.scalar(select(func.count(ExecutionConfiguration.id)))
    assert n_configs == 2
    assert len({t.config_hash for t in result.targets}) == 2


def test_alvos_identicos_colapsam_e_avisam(engine, tmp_path):
    targets_file = tmp_path / "targets.yaml"
    targets_file.write_text(
        yaml.safe_dump(
            {
                "targets": [
                    {"label": "a", "model": "x/y", "sampling": {"temperature": 0.1}},
                    {"label": "b", "model": "x/y", "sampling": {"temperature": 0.1}},
                ]
            }
        )
    )
    with session_scope(engine) as session:
        result = plan_run(session, load_suite(EXAMPLE_SUITE), load_targets(targets_file))
    assert len(result.targets) == 1
    assert any("configuracao identica" in w for w in result.warnings)


def test_avisa_quando_o_modelo_nao_esta_no_catalogo(engine, tmp_path):
    targets_file = tmp_path / "targets.yaml"
    targets_file.write_text(
        yaml.safe_dump({"targets": [{"label": "fantasma", "model": "nao/existe"}]})
    )
    with session_scope(engine) as session:
        result = plan_run(session, load_suite(EXAMPLE_SUITE), load_targets(targets_file))
    assert any("nao aparece no catalogo" in w for w in result.warnings)
