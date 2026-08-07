"""Precos com unidade declarada - e o que o sistema se recusa a converter."""

from __future__ import annotations

import pytest

from obsv.core.errors import ValidationFailed
from obsv.db.models import PriceComponent, PriceSnapshot
from obsv.db.session import session_scope, utcnow_iso
from obsv.pricing import (
    PERFIS,
    Cenario,
    Componente,
    componentes_do_imagerouter,
    componentes_do_openrouter,
    converte,
    custo_de_cenario,
    precos_do_release,
    registra_precos,
    timeline_de_preco,
    valida,
)
from obsv.pricing.units import (
    USD_POR_GERACAO,
    USD_POR_IMAGEM,
    USD_POR_MILHAO_TOKENS,
    USD_POR_TOKEN,
)

# ------------------------------------------------------------- unidades


def test_unidade_precisa_combinar_com_o_tipo():
    valida("token_entrada", USD_POR_TOKEN)
    with pytest.raises(ValidationFailed, match="nao vale para"):
        valida("token_entrada", USD_POR_IMAGEM)


def test_tipo_desconhecido_e_recusado():
    with pytest.raises(ValidationFailed, match="desconhecido"):
        valida("token_de_alma", USD_POR_TOKEN)


def test_converte_so_entre_escalas_da_mesma_grandeza():
    assert converte(2e-6, USD_POR_TOKEN, USD_POR_MILHAO_TOKENS) == pytest.approx(2.0)
    assert converte(60, "usd_por_minuto", "usd_por_hora") == pytest.approx(3600)


def test_preco_por_imagem_nunca_vira_preco_por_token():
    """A conversao que produziria a comparacao errada."""
    with pytest.raises(ValidationFailed, match="grandezas diferentes"):
        converte(0.04, USD_POR_IMAGEM, USD_POR_TOKEN)


# ------------------------------------------------------------- leitura


def test_openrouter_vira_componentes_com_unidade():
    componentes = componentes_do_openrouter(
        {
            "prompt": "0.000005",
            "completion": "0.000025",
            "input_cache_read": "0.0000005",
            "input_cache_write_1h": "0.00001",
            "web_search": "0.01",
            "discount": 0,
        }
    )
    por_tipo = {c.component_type: c for c in componentes}
    assert por_tipo["token_entrada"].amount == 5e-6
    assert por_tipo["cache_leitura"].unit == USD_POR_TOKEN
    assert por_tipo["cache_escrita"].conditions == {"janela": "1h"}
    assert por_tipo["busca_web"].unit == "usd_por_requisicao"
    assert "discount" not in por_tipo  # desconto nao e preco


def test_campo_ausente_nao_vira_zero():
    componentes = componentes_do_openrouter({"prompt": "0.000001", "completion": None})
    tipos = {c.component_type for c in componentes}
    assert tipos == {"token_entrada"}


def test_preco_zero_declarado_e_informacao():
    """Modelo gratuito publica zero - e isso e diferente de nao publicar."""
    componentes = componentes_do_openrouter({"prompt": "0", "completion": "0"})
    assert len(componentes) == 2
    assert all(c.amount == 0 for c in componentes)


def test_imagerouter_cobra_por_geracao_e_nao_por_token():
    componentes = componentes_do_imagerouter(
        {"value": 0.04, "min": 0.01, "max": 0.09}, {"output": ["image"]}
    )
    assert {c.unit for c in componentes} == {USD_POR_GERACAO}
    assert {c.component_type for c in componentes} == {"imagem"}
    faixas = {c.conditions["faixa"] for c in componentes}
    assert faixas == {"medio", "minimo", "maximo"}


def test_imagerouter_de_video_vira_componente_de_video():
    componentes = componentes_do_imagerouter({"value": 0.5}, {"output": ["video"]})
    assert componentes[0].component_type == "video"


# -------------------------------------------------------------- escrita


def _leitura(session, *, componentes, ref="anthropic/claude-opus-5", release_id=None):
    return registra_precos(
        session,
        model_ref=ref,
        observed_at=utcnow_iso() + ref,
        componentes=componentes,
        model_release_id=release_id,
    )


def test_registra_e_nao_duplica(engine):
    with session_scope(engine) as session:
        componentes = [Componente("token_entrada", USD_POR_TOKEN, 5e-6)]
        registra_precos(
            session, model_ref="a/um", observed_at="2026-08-07", componentes=componentes
        )
        registra_precos(
            session, model_ref="a/um", observed_at="2026-08-07", componentes=componentes
        )
        assert session.query(PriceSnapshot).count() == 1
        assert session.query(PriceComponent).count() == 1


def test_sem_componente_nao_grava_leitura_vazia(engine):
    with session_scope(engine) as session:
        assert registra_precos(session, model_ref="a/um", observed_at="x", componentes=[]) is None
        assert session.query(PriceSnapshot).count() == 0


def test_unidade_errada_e_recusada_na_escrita(engine):
    with session_scope(engine) as session:
        with pytest.raises(ValidationFailed):
            registra_precos(
                session,
                model_ref="a/um",
                observed_at="x",
                componentes=[Componente("token_entrada", USD_POR_IMAGEM, 0.04)],
            )


def test_historico_e_append_only(engine):
    from obsv.db.models import ExternalSource
    from obsv.identity import get_or_create_alias, resolve_alias

    with session_scope(engine) as session:
        fonte = ExternalSource(slug="openrouter", name="OpenRouter", source_type="api_oficial")
        session.add(fonte)
        session.flush()
        alias, _ = get_or_create_alias(session, fonte, "anthropic/claude-opus-5")
        resolve_alias(session, alias, permitir_criar=True)
        release_id = alias.model_release_id

        for valor, quando in ((5e-6, "2026-08-01"), (7e-6, "2026-08-05")):
            registra_precos(
                session,
                model_ref="anthropic/claude-opus-5",
                observed_at=quando,
                componentes=[Componente("token_entrada", USD_POR_TOKEN, valor)],
                source_id=fonte.id,
                model_release_id=release_id,
            )

        linha = timeline_de_preco(session, release_id)
        assert [x["valor"] for x in linha] == [5e-6, 7e-6]  # o antigo permanece
        atual = precos_do_release(session, release_id)
        assert len(atual) == 1  # a leitura mais recente por fonte
        assert atual[0]["componentes"][0]["valor"] == 7e-6


# -------------------------------------------------------------- cenario


def _com(session, componentes):
    return _leitura(session, componentes=componentes)


def test_cenario_soma_o_que_existe(engine):
    with session_scope(engine) as session:
        leitura = _com(
            session,
            [
                Componente("token_entrada", USD_POR_TOKEN, 1e-6),
                Componente("token_saida", USD_POR_TOKEN, 3e-6),
            ],
        )
        custo = custo_de_cenario(
            leitura, Cenario(nome="teste", tokens_entrada=1_000_000, tokens_saida=1_000_000)
        )
        assert custo.total_usd == pytest.approx(4.0)
        assert custo.completo
        assert custo.cobertura == 1.0


def test_componente_ausente_entra_em_faltando_e_nao_vira_zero(engine):
    """Um total que ignora em silencio o componente ausente e um total errado."""
    with session_scope(engine) as session:
        leitura = _com(session, [Componente("token_entrada", USD_POR_TOKEN, 1e-6)])
        custo = custo_de_cenario(
            leitura, Cenario(nome="teste", tokens_entrada=1_000_000, tokens_saida=1_000_000)
        )
        assert custo.total_usd == pytest.approx(1.0)
        assert not custo.completo
        assert any("saida" in item for item in custo.faltando)
        assert custo.cobertura == 0.5


def test_cache_entra_com_o_preco_de_cache(engine):
    with session_scope(engine) as session:
        leitura = _com(
            session,
            [
                Componente("token_entrada", USD_POR_TOKEN, 1e-6),
                Componente("cache_leitura", USD_POR_TOKEN, 1e-7),
            ],
        )
        custo = custo_de_cenario(
            leitura,
            Cenario(nome="teste", tokens_entrada=1_000_000, fracao_cache_leitura=0.5),
        )
        # metade a preco cheio, metade a preco de cache
        assert custo.total_usd == pytest.approx(0.5 * 1.0 + 0.5 * 0.1)


def test_cenario_de_imagem_usa_preco_por_geracao(engine):
    with session_scope(engine) as session:
        leitura = _com(session, [Componente("imagem", USD_POR_GERACAO, 0.04)])
        custo = custo_de_cenario(leitura, PERFIS["imagens"])
        assert custo.total_usd == pytest.approx(200.0)
        assert custo.completo


def test_perfis_existem_para_as_modalidades_da_spec():
    assert {
        "edulingo-conversa",
        "agente-de-codigo",
        "imagens",
        "video-10s",
        "tts-aula",
        "asr",
    } <= set(PERFIS)
