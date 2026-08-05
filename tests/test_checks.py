import pytest
from conftest import EXAMPLE_SUITE

from obsv.authoring.loader import load_suite
from obsv.authoring.schema import CaseSpec
from obsv.core.errors import ValidationFailed
from obsv.db.models import Attempt
from obsv.metrics.base import MeasureContext
from obsv.metrics.checks import builtin_names, resolve_check


class _Metric:
    def __init__(self, args):
        self.args = args


def ctx(text: str, args: dict, expect: dict | None = None):
    attempt = Attempt(run_id=1, case_version_id=1, execution_configuration_id=1)
    attempt.response_text = text
    case = CaseSpec(key="c", prompt="p", expect=expect or {})
    return MeasureContext(attempt=attempt, case=case, metric=_Metric(args), suite=None)


def run(name: str, text: str, args: dict, expect: dict | None = None):
    return resolve_check(name, EXAMPLE_SUITE)(ctx(text, args, expect))


def test_contains_exige_todos_por_padrao():
    assert run("contains", "tem a e b", {"values": ["a", "b"]})["passed"]
    assert not run("contains", "so tem a", {"values": ["a", "zzz"]})["passed"]


def test_contains_usa_expect_quando_args_nao_traz_nada():
    out = run("contains", "I am 15 years old", {}, {"must_contain": ["I am 15"]})
    assert out["passed"]


def test_not_contains():
    assert run("not_contains", "texto limpo", {"values": ["proibido"]})["passed"]
    out = run("not_contains", "isso e proibido", {"values": ["proibido"]})
    assert not out["passed"]
    assert out["evidence"]["hits"] == ["proibido"]


def test_regex_absent_pega_ingles_vazando():
    padrao = r"\b(therefore|however)\b"
    assert run("regex_absent", "explicacao em portugues", {"pattern": padrao})["passed"]
    assert not run("regex_absent", "However, isso e assim", {"pattern": padrao})["passed"]


def test_word_count_between():
    assert run("word_count_between", "uma duas tres", {"min": 2, "max": 5})["passed"]
    assert not run("word_count_between", "uma", {"min": 2, "max": 5})["passed"]


def test_json_schema_valida_campos_obrigatorios():
    schema = {"required": ["nome"], "properties": {"idade": {"type": "integer"}}}
    assert run("json_schema", '{"nome":"x","idade":3}', {"schema": schema})["passed"]
    out = run("json_schema", '{"idade":"tres"}', {"schema": schema})
    assert not out["passed"]
    assert len(out["evidence"]["problems"]) == 2


def test_json_valid_aceita_bloco_markdown():
    assert run("json_valid", '```json\n{"a":1}\n```', {})["passed"]


def test_check_desconhecido_da_erro_util():
    with pytest.raises(ValidationFailed, match="Disponiveis"):
        resolve_check("nao_existe", EXAMPLE_SUITE)


def test_check_python_da_propria_suite():
    """`python:checks.funcao` resolve a partir da pasta da suite."""
    loaded = load_suite(EXAMPLE_SUITE)
    fn = resolve_check("python:checks.sem_jargao_pesado", loaded.root)

    limpo = fn(ctx("Voce usa o verbo to be assim: I am 15.", {}))
    assert limpo["passed"]

    jargao = fn(ctx("Isso e present perfect e pronto.", {}))
    assert not jargao["passed"]
    assert "present perfect" in jargao["evidence"]["jargao_sem_traducao"]

    # Jargao explicado logo em seguida nao conta como problema.
    explicado = fn(
        ctx("Isso e present perfect, ou seja, uma acao que comecou antes e continua.", {})
    )
    assert explicado["passed"]


def test_lista_de_checks_embutidos_nao_esta_vazia():
    nomes = builtin_names()
    assert "contains" in nomes and "regex_absent" in nomes and "json_schema" in nomes
