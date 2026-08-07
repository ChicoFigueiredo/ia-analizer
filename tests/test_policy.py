"""Politica de catalogo: precedencia, criterios e explicacao da decisao."""

import pytest
import yaml
from conftest import EXAMPLE_SUITE  # noqa: F401  (garante sys.path do pacote de testes)

from obsv.catalog.policy import CatalogPolicy, avaliar, load_policy
from obsv.core.errors import ValidationFailed
from obsv.db.models import CatalogModelSnapshot


def modelo(
    slug="anthropic/claude-opus-5",
    *,
    source="openrouter",
    entrada=5e-6,
    saida=25e-6,
    contexto=200_000,
    saida_modal=("text",),
    entrada_modal=("text", "image"),
):
    return CatalogModelSnapshot(
        source=source,
        model_slug=slug,
        price_prompt_usd=entrada,
        price_completion_usd=saida,
        context_length=contexto,
        modalities_json={"input": list(entrada_modal), "output": list(saida_modal)},
        observed_at="2026-08-06T00:00:00+00:00",
    )


def politica(**kwargs) -> CatalogPolicy:
    return CatalogPolicy.model_validate({"version": 1, **kwargs})


def test_sem_politica_tudo_entra():
    decisao = avaliar(modelo(), None)
    assert decisao.incluido
    assert decisao.origem == "padrao"


def test_sem_regras_tudo_entra():
    assert avaliar(modelo(), politica()).incluido


def test_incluir_vira_lista_branca():
    p = politica(incluir=[{"autor": ["anthropic"]}])
    assert avaliar(modelo("anthropic/claude-opus-5"), p).incluido
    fora = avaliar(modelo("openai/gpt-5-mini"), p)
    assert not fora.incluido
    assert "nao bate em nenhuma regra" in fora.motivo


def test_excluir_vence_incluir():
    p = politica(
        incluir=[{"autor": ["anthropic"]}],
        excluir=[{"slug_contem": ["-preview"]}],
    )
    assert not avaliar(modelo("anthropic/claude-6-preview"), p).incluido


def test_monitorado_ignora_as_regras():
    p = politica(
        incluir=[{"autor": ["anthropic"]}],
        excluir=[{"slug_contem": ["gpt"]}],
        monitorados=["openai/gpt-5-mini"],
    )
    decisao = avaliar(modelo("openai/gpt-5-mini"), p)
    assert decisao.incluido
    assert decisao.motivo == "na lista de monitorados"


def test_oculto_vence_tudo():
    p = politica(monitorados=["anthropic/claude-opus-5"])
    decisao = avaliar(modelo(), p, marcacao="oculto")
    assert not decisao.incluido
    assert decisao.origem == "marcacao"


def test_fixado_entra_mesmo_fora_das_regras():
    p = politica(incluir=[{"autor": ["google"]}])
    decisao = avaliar(modelo("openai/gpt-5-mini"), p, marcacao="fixado")
    assert decisao.incluido
    assert decisao.origem == "marcacao"


def test_teto_de_preco_usa_valor_por_milhao():
    p = politica(incluir=[{"preco_entrada_max_por_milhao": 6.0}])
    assert avaliar(modelo(entrada=5e-6), p).incluido  # $5/M
    assert not avaliar(modelo(entrada=15e-6), p).incluido  # $15/M


def test_preco_ausente_nunca_satisfaz_um_teto():
    """Sem preco nao da para afirmar que cabe no orcamento."""
    p = politica(incluir=[{"preco_entrada_max_por_milhao": 100.0}])
    assert not avaliar(modelo(entrada=None), p).incluido


def test_contexto_minimo():
    p = politica(incluir=[{"contexto_min": 100_000}])
    assert avaliar(modelo(contexto=200_000), p).incluido
    assert not avaliar(modelo(contexto=32_000), p).incluido
    assert not avaliar(modelo(contexto=None), p).incluido


def test_modalidade_de_saida():
    p = politica(incluir=[{"modalidade_saida": ["image"]}])
    assert not avaliar(modelo(saida_modal=("text",)), p).incluido
    assert avaliar(modelo(saida_modal=("image",)), p).incluido


def test_criterios_da_mesma_regra_sao_conjuncao():
    p = politica(incluir=[{"autor": ["anthropic"], "contexto_min": 500_000}])
    # autor bate, contexto nao: a regra inteira falha
    assert not avaliar(modelo("anthropic/claude-opus-5", contexto=200_000), p).incluido


def test_regras_diferentes_sao_disjuncao():
    p = politica(incluir=[{"autor": ["google"]}, {"contexto_min": 100_000}])
    assert avaliar(modelo("anthropic/claude-opus-5", contexto=200_000), p).incluido


def test_motivo_nomeia_a_regra_quando_ela_tem_nome():
    p = politica(excluir=[{"nome": "variantes de teste", "slug_contem": ["-preview"]}])
    decisao = avaliar(modelo("google/gemini-3-flash-preview"), p)
    assert decisao.motivo == "excluir: variantes de teste"


def test_regra_sem_criterio_e_recusada():
    with pytest.raises(Exception, match="casaria com tudo"):
        politica(incluir=[{"nome": "tudo"}])


def test_arquivo_com_campo_desconhecido_falha(tmp_path):
    caminho = tmp_path / "p.yaml"
    caminho.write_text(yaml.safe_dump({"version": 1, "incluirr": []}))
    with pytest.raises(ValidationFailed, match="incluirr"):
        load_policy(caminho)


def test_politica_do_repositorio_e_valida():
    """O arquivo versionado precisa carregar - senao o painel abre quebrado."""
    from conftest import REPO_ROOT

    p = load_policy(REPO_ROOT / "catalog-policy.yaml")
    assert p.version >= 1
    assert p.sha256()
