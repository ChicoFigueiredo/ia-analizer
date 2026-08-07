"""Identidade canonica: o que e nome do modelo e o que nao e.

Nenhum teste toca a rede. Os nomes usados aqui sao os que realmente aparecem nas
fixtures ja coletadas (OpenRouter, DeepSWE, ImageRouter).
"""

from __future__ import annotations

import pytest
from conftest import REPO_ROOT  # noqa: F401  (garante sys.path do pacote de testes)

from obsv.core.errors import ValidationFailed
from obsv.db.models import (
    CatalogModelSnapshot,
    ExternalSource,
    IdentityReview,
    ModelAlias,
    ModelRelease,
)
from obsv.db.session import session_scope, utcnow_iso
from obsv.identity import (
    apply_decision,
    backfill,
    get_or_create_alias,
    normalize_alias,
    parse_alias,
    propose,
    register_structured,
    resolve_alias,
)
from obsv.identity.queries import contagem_da_fila, fila_de_revisao, lista_modelos

# ------------------------------------------------------------------ leitura


def test_ponto_e_traco_sao_a_mesma_versao():
    """`claude-opus-4.5` e `claude-opus-4-5` diferem so na pontuacao."""
    assert parse_alias("anthropic/claude-opus-4.5").release_slug == "4-5"
    assert parse_alias("anthropic/claude-opus-4-5").release_slug == "4-5"


def test_fabricante_sai_do_prefixo():
    parsed = parse_alias("anthropic/claude-opus-5")
    assert parsed.creator_slug == "anthropic"
    assert parsed.family_slug == "claude-opus"
    assert parsed.release_slug == "5"
    assert parsed.canonical_key() == "anthropic/claude-opus/5"


def test_esforco_de_raciocinio_e_configuracao_nao_nome():
    parsed = parse_alias("anthropic/claude-opus-5-high")
    assert parsed.release_slug == "5"
    assert parsed.hints["reasoning_effort"] == "high"
    assert parsed.canonical_key() == "anthropic/claude-opus/5"


def test_max_no_nome_do_modelo_nao_e_esforco():
    """`qwen-max` e o nome do modelo. Sem versao sobrando, nada e removido."""
    parsed = parse_alias("alibaba/qwen-max")
    assert parsed.family_slug == "qwen-max"
    assert parsed.hints == {}


def test_quantizacao_pertence_ao_endpoint():
    parsed = parse_alias("meta/llama-4-70b-fp8")
    assert "fp8" not in parsed.release_slug
    assert parsed.hints["quantization"] == "fp8"


def test_harness_nao_entra_na_identidade():
    parsed = parse_alias("mini-swe-agent-claude-opus-5")
    assert parsed.hints["harness"] == "mini-swe-agent"
    assert parsed.family_slug == "claude-opus"


def test_service_tier_nao_entra_na_identidade():
    parsed = parse_alias("deepseek/deepseek-v4:free")
    assert parsed.hints["service_tier"] == "free"
    assert parsed.canonical_key() == "deepseek/deepseek/v4"


def test_latest_e_temporal():
    assert parse_alias("alibaba/qwen-max-latest").is_temporal
    assert parse_alias("anthropic/claude-opus-5").is_temporal is False


def test_preview_continua_identificavel():
    """`preview` e release proprio - fundir com o estavel seria inventar."""
    parsed = parse_alias("google/gemini-3-flash-preview")
    assert parsed.release_slug == "3-flash-preview"
    assert parsed.canonical_key() == "google/gemini/3-flash-preview"
    assert parse_alias("google/gemini-3-flash").canonical_key() == "google/gemini/3-flash"


def test_normalizacao_nao_resolve_identidade():
    assert normalize_alias("  Claude_Opus 5 ") == "claude-opus-5"
    assert normalize_alias("Claude Opus 5") == normalize_alias("claude-opus-5")


# ------------------------------------------------------------------- escrita


def _fonte(session, slug="openrouter") -> ExternalSource:
    row = ExternalSource(slug=slug, name=slug, source_type="api_oficial")
    session.add(row)
    session.flush()
    return row


def test_release_nao_nasce_sem_fabricante(engine):
    """Sem fabricante no identificador, criar release canonico seria adivinhar."""
    with session_scope(engine) as session:
        with pytest.raises(ValidationFailed, match="nao traz fabricante"):
            register_structured(session, parse_alias("claude-opus-5"))


def test_nome_sem_fabricante_casa_com_release_existente(engine):
    with session_scope(engine) as session:
        openrouter = _fonte(session, "openrouter")
        deepswe = _fonte(session, "deepswe")

        alias_or, _ = get_or_create_alias(session, openrouter, "anthropic/claude-opus-5")
        resolve_alias(session, alias_or, permitir_criar=True)
        assert alias_or.review_status == "aprovado"

        alias_ds, _ = get_or_create_alias(session, deepswe, "claude-opus-5")
        resolve_alias(session, alias_ds, permitir_criar=True)

        assert alias_ds.review_status == "aprovado"
        assert alias_ds.model_release_id == alias_or.model_release_id
        assert alias_ds.match_method == "familia_release_unico"
        # O nome da fonte permanece exatamente como veio.
        assert alias_ds.alias_text == "claude-opus-5"


def test_alias_ambiguo_vai_para_a_fila(engine):
    """Duas familias iguais de fabricantes diferentes: ninguem decide sozinho."""
    with session_scope(engine) as session:
        openrouter = _fonte(session, "openrouter")
        deepswe = _fonte(session, "deepswe")
        for slug in ("empresa-a/nimbus-7", "empresa-b/nimbus-7"):
            alias, _ = get_or_create_alias(session, openrouter, slug)
            resolve_alias(session, alias, permitir_criar=True)

        alias, _ = get_or_create_alias(session, deepswe, "nimbus-7")
        propostas = resolve_alias(session, alias, permitir_criar=True)

        assert alias.review_status == "pendente"
        assert alias.model_release_id is None
        assert len(propostas) == 2
        assert propostas[0].method == "familia_release_ambiguo"


def test_alias_temporal_nunca_e_aprovado_sozinho(engine):
    with session_scope(engine) as session:
        fonte = _fonte(session, "imagerouter")
        base, _ = get_or_create_alias(session, fonte, "alibaba/qwen-plus")
        resolve_alias(session, base, permitir_criar=True)

        temporal, _ = get_or_create_alias(session, fonte, "alibaba/qwen-plus-latest")
        resolve_alias(session, temporal, permitir_criar=True)

        assert temporal.is_temporal
        assert temporal.review_status == "pendente"
        assert temporal.model_release_id is None
        assert "temporal" in (temporal.note or "")


def test_variante_datada_pergunta_em_vez_de_duplicar(engine):
    with session_scope(engine) as session:
        fonte = _fonte(session, "openrouter")
        liso, _ = get_or_create_alias(session, fonte, "anthropic/claude-opus-4.5")
        resolve_alias(session, liso, permitir_criar=True)

        outra = _fonte(session, "imagerouter")
        datado, _ = get_or_create_alias(session, outra, "anthropic/claude-opus-4-5-20251101")
        propostas = resolve_alias(session, datado, permitir_criar=True)

        assert datado.review_status == "pendente"
        assert propostas[0].method == "variante_datada"
        # E nenhum release novo foi criado por causa da data.
        assert session.query(ModelRelease).count() == 1


def test_release_e_o_mesmo_com_esforco_diferente(engine):
    """Cinco esforcos do DeepSWE sao cinco pontos - e um modelo so."""
    with session_scope(engine) as session:
        fonte = _fonte(session, "openrouter")
        alias, _ = get_or_create_alias(session, fonte, "anthropic/claude-opus-5")
        resolve_alias(session, alias, permitir_criar=True)

        outra = _fonte(session, "deepswe")
        vistos = set()
        for esforco in ("low", "medium", "high", "xhigh", "max"):
            item, _ = get_or_create_alias(session, outra, f"claude-opus-5-{esforco}")
            resolve_alias(session, item, permitir_criar=True)
            vistos.add(item.model_release_id)
            assert item.hints_json["reasoning_effort"] == esforco
        assert vistos == {alias.model_release_id}


def test_decisao_humana_grava_log(engine):
    with session_scope(engine) as session:
        fonte = _fonte(session, "openrouter")
        alias, _ = get_or_create_alias(session, fonte, "anthropic/claude-opus-5")
        resolve_alias(session, alias, permitir_criar=True)
        release_id = alias.model_release_id

        outra = _fonte(session, "llm-stats")
        pendente, _ = get_or_create_alias(session, outra, "Claude Opus 5 (novo)")
        resolve_alias(session, pendente, permitir_criar=True)
        assert pendente.review_status == "pendente"

        apply_decision(
            session,
            pendente.id,
            decisao="aprovar",
            release_id=release_id,
            reviewer="chico",
            note="conferido na pagina do fabricante",
        )
        assert pendente.review_status == "aprovado"
        assert pendente.model_release_id == release_id
        assert pendente.valid_from is not None

        log = session.query(IdentityReview).all()
        assert len(log) == 1
        assert log[0].reviewer == "chico"


def test_aprovar_sem_release_e_recusado(engine):
    with session_scope(engine) as session:
        fonte = _fonte(session, "openrouter")
        alias, _ = get_or_create_alias(session, fonte, "coisa/qualquer-1")
        with pytest.raises(ValidationFailed, match="exige o release"):
            apply_decision(session, alias.id, decisao="aprovar")


def test_proposta_nao_escreve_identidade(engine):
    """`propose` e somente leitura: e o caminho que o agente pode usar."""
    with session_scope(engine) as session:
        fonte = _fonte(session, "openrouter")
        alias, _ = get_or_create_alias(session, fonte, "anthropic/claude-opus-5")
        resolve_alias(session, alias, permitir_criar=True)

        antes = session.query(ModelRelease).count()
        propostas = propose(session, parse_alias("anthropic/claude-opus-9"))
        assert session.query(ModelRelease).count() == antes
        assert all(p.confidence < 1.0 for p in propostas)


# ------------------------------------------------------------------ backfill


def _catalogo(session, source: str, slug: str, name: str | None = None) -> None:
    session.add(
        CatalogModelSnapshot(
            source=source,
            model_slug=slug,
            name=name,
            context_length=200_000,
            price_prompt_usd=5e-6,
            price_completion_usd=25e-6,
            observed_at=utcnow_iso(),
        )
    )


def test_backfill_e_idempotente(engine):
    with session_scope(engine) as session:
        _fonte(session, "openrouter")
        _catalogo(session, "openrouter", "anthropic/claude-opus-5", "Anthropic: Claude Opus 5")
        _catalogo(session, "openrouter", "openai/gpt-5-mini", "OpenAI: GPT-5 mini")

    with session_scope(engine) as session:
        primeiro = backfill(session)
    with session_scope(engine) as session:
        segundo = backfill(session)

    assert primeiro.aliases_novos == 2
    assert segundo.aliases_novos == 0
    assert segundo.aliases_existentes == 2
    assert primeiro.releases == segundo.releases


def test_backfill_vincula_sem_apagar_o_slug(engine):
    with session_scope(engine) as session:
        _fonte(session, "openrouter")
        _catalogo(session, "openrouter", "anthropic/claude-opus-5")

    with session_scope(engine) as session:
        backfill(session)

    with session_scope(engine) as session:
        linha = session.query(CatalogModelSnapshot).one()
        assert linha.model_slug == "anthropic/claude-opus-5"  # intacto
        assert linha.model_release_id is not None
        assert linha.source_entity_id is not None


def test_nome_de_exibicao_nao_depende_da_ordem_da_coleta(engine):
    """Uma fonte chama de `openai`, outra de `OpenAI: GPT-5.2 Chat`.

    O nome canonico e derivado da chave, entao a mesma base sai igual
    independentemente de qual coleta chegou primeiro.
    """
    with session_scope(engine) as session:
        _fonte(session, "imagerouter")
        _fonte(session, "openrouter")
        _catalogo(session, "imagerouter", "openai/gpt-5-2", "openai")
        _catalogo(session, "openrouter", "openai/gpt-5.2", "OpenAI: GPT-5.2")

    with session_scope(engine) as session:
        backfill(session)
        modelos = lista_modelos(session, search="gpt-5")
        assert len(modelos) == 1
        assert modelos[0].display_name == "GPT 5.2"
        assert modelos[0].aliases == 2
        assert modelos[0].fontes == ["imagerouter", "openrouter"]


def test_busca_encontra_pelo_nome_de_qualquer_fonte(engine):
    with session_scope(engine) as session:
        _fonte(session, "openrouter")
        _catalogo(session, "openrouter", "anthropic/claude-opus-5")

    with session_scope(engine) as session:
        backfill(session)
        assert lista_modelos(session, search="anthropic/claude-opus-5")
        assert lista_modelos(session, search="claude-opus")


def test_fila_traz_evidencia_e_alternativas(engine):
    with session_scope(engine) as session:
        _fonte(session, "openrouter")
        _fonte(session, "deepswe")
        _catalogo(session, "openrouter", "empresa-a/nimbus-7")
        _catalogo(session, "openrouter", "empresa-b/nimbus-7")

    with session_scope(engine) as session:
        backfill(session)
        fonte = session.query(ExternalSource).filter_by(slug="deepswe").one()
        alias, _ = get_or_create_alias(session, fonte, "nimbus-7")
        resolve_alias(session, alias, permitir_criar=True)

        fila = fila_de_revisao(session, limit=10)
        item = next(i for i in fila if i["alias"] == "nimbus-7")
        assert len(item["candidatos"]) == 2
        assert all(c["justificativa"] for c in item["candidatos"])
        assert contagem_da_fila(session)["pendente"] >= 1


def test_api_expoe_modelos_fila_e_decisao(engine, settings):
    from fastapi.testclient import TestClient

    from obsv.api.app import api

    with session_scope(engine) as session:
        _fonte(session, "openrouter")
        _fonte(session, "deepswe")
        _catalogo(session, "openrouter", "empresa-a/nimbus-7")
        _catalogo(session, "openrouter", "empresa-b/nimbus-7")
    with session_scope(engine) as session:
        backfill(session)
        fonte = session.query(ExternalSource).filter_by(slug="deepswe").one()
        alias, _ = get_or_create_alias(session, fonte, "nimbus-7")
        resolve_alias(session, alias, permitir_criar=True)
        alias_id = alias.id

    client = TestClient(api)

    modelos = client.get("/api/models", params={"search": "nimbus"}).json()
    assert modelos["total"] == 2
    release_id = modelos["models"][0]["id"]

    perfil = client.get(f"/api/models/{release_id}").json()
    assert perfil["canonical_key"].endswith("/nimbus/7")
    assert perfil["aliases"]

    fila = client.get("/api/identity/review").json()
    item = next(i for i in fila["itens"] if i["alias"] == "nimbus-7")
    assert len(item["candidatos"]) == 2

    resposta = client.post(
        f"/api/identity/review/{alias_id}",
        json={"decisao": "aprovar", "release_id": release_id, "reviewer": "chico"},
    )
    assert resposta.status_code == 200
    assert resposta.json()["review_status"] == "aprovado"

    # Decisao invalida nao passa silenciosamente.
    ruim = client.post(f"/api/identity/review/{alias_id}", json={"decisao": "talvez"})
    assert ruim.status_code == 400


def test_alias_aprovado_por_pessoa_nao_e_reescrito(engine):
    """Rodar o backfill de novo nao desfaz decisao humana."""
    with session_scope(engine) as session:
        _fonte(session, "openrouter")
        _catalogo(session, "openrouter", "anthropic/claude-opus-5")

    with session_scope(engine) as session:
        backfill(session)
        release = session.query(ModelRelease).one()
        fonte = session.query(ExternalSource).filter_by(slug="openrouter").one()
        alias, _ = get_or_create_alias(session, fonte, "Claude Opus 5")
        apply_decision(
            session, alias.id, decisao="aprovar", release_id=release.id, reviewer="chico"
        )

    with session_scope(engine) as session:
        backfill(session)
        alias = session.query(ModelAlias).filter_by(alias_text="Claude Opus 5").one()
        assert alias.review_status == "aprovado"
        assert alias.reviewed_by == "chico"
