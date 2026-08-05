import pytest
import yaml
from conftest import EXAMPLE_PROFILE, EXAMPLE_SUITE, EXAMPLE_TARGETS

from obsv.authoring.loader import load_profile, load_suite, load_targets
from obsv.core.errors import ValidationFailed


def test_carrega_a_suite_de_exemplo():
    loaded = load_suite(EXAMPLE_SUITE)
    assert loaded.spec.suite == "exemplo-ptbr"
    assert len(loaded.cases) == 6
    tipos = {m.type for m in loaded.spec.metrics}
    assert tipos == {"telemetry", "deterministic", "llm_judge", "human"}


def test_manifesto_cobre_rubricas_e_system_prompt():
    loaded = load_suite(EXAMPLE_SUITE)
    caminhos = set(loaded.manifest)
    assert "suite.yaml" in caminhos
    assert any(p.startswith("rubrics/") for p in caminhos)
    assert "prompts/system.md" in caminhos


def test_telemetria_infere_direcao_do_campo():
    loaded = load_suite(EXAMPLE_SUITE)
    assert loaded.metric("custo").higher_is_better is False
    assert loaded.metric("latencia").higher_is_better is False


def test_metrica_referenciada_por_caso_precisa_existir(tmp_path):
    (tmp_path / "cases").mkdir()
    (tmp_path / "suite.yaml").write_text(
        yaml.safe_dump(
            {
                "suite": "s",
                "name": "S",
                "version": 1,
                "metrics": [{"key": "a", "type": "telemetry", "field": "cost_usd"}],
                "cases": ["cases/*.yaml"],
            }
        )
    )
    (tmp_path / "cases" / "c.yaml").write_text(
        yaml.safe_dump([{"key": "c1", "prompt": "oi", "metrics": ["inexistente"]}])
    )
    with pytest.raises(ValidationFailed, match="metrica inexistente"):
        load_suite(tmp_path)


def test_campo_de_telemetria_desconhecido_falha(tmp_path):
    (tmp_path / "cases").mkdir()
    (tmp_path / "suite.yaml").write_text(
        yaml.safe_dump(
            {
                "suite": "s",
                "name": "S",
                "version": 1,
                "metrics": [{"key": "a", "type": "telemetry", "field": "vibes"}],
            }
        )
    )
    (tmp_path / "cases" / "c.yaml").write_text(yaml.safe_dump([{"key": "c1", "prompt": "oi"}]))
    with pytest.raises(ValidationFailed, match="telemetria desconhecido"):
        load_suite(tmp_path)


def test_varios_juizes_exigem_modelos_distintos(tmp_path):
    (tmp_path / "cases").mkdir()
    (tmp_path / "rubrics").mkdir()
    (tmp_path / "rubrics" / "r.md").write_text("rubrica")
    (tmp_path / "suite.yaml").write_text(
        yaml.safe_dump(
            {
                "suite": "s",
                "name": "S",
                "version": 1,
                "metrics": [
                    {
                        "key": "q",
                        "type": "llm_judge",
                        "rubric": "rubrics/r.md",
                        "scale": {"min": 0, "max": 4},
                        "judges": 3,
                    }
                ],
            }
        )
    )
    (tmp_path / "cases" / "c.yaml").write_text(yaml.safe_dump([{"key": "c1", "prompt": "oi"}]))
    with pytest.raises(ValidationFailed, match="judges > 1 exige"):
        load_suite(tmp_path)


def test_caso_duplicado_falha(tmp_path):
    (tmp_path / "cases").mkdir()
    (tmp_path / "suite.yaml").write_text(
        yaml.safe_dump(
            {
                "suite": "s",
                "name": "S",
                "version": 1,
                "metrics": [{"key": "a", "type": "telemetry", "field": "cost_usd"}],
            }
        )
    )
    (tmp_path / "cases" / "c.yaml").write_text(
        yaml.safe_dump([{"key": "x", "prompt": "a"}, {"key": "x", "prompt": "b"}])
    )
    with pytest.raises(ValidationFailed, match="duplicado"):
        load_suite(tmp_path)


def test_alvos_e_perfil_carregam():
    targets = load_targets(EXAMPLE_TARGETS)
    assert len(targets.spec.targets) == 3
    profile = load_profile(EXAMPLE_PROFILE)
    assert profile.spec.profile == "conversa-aluno"
    assert sum(profile.spec.weights.values()) == pytest.approx(1.0)
