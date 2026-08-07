"""Hugging Face: commit SHA, licenca, parametros e linhagem.

Fixtures sao payloads REAIS do Hub, salvos no dia da implementacao.
"""

from __future__ import annotations

import json

import httpx
import pytest
import respx
from conftest import FIXTURES

from obsv.collect.huggingface import collect_huggingface, repositorios_monitorados
from obsv.core.errors import ValidationFailed
from obsv.db.models import ExternalSource, ModelAlias, ModelRelease, RepoSnapshot
from obsv.db.session import session_scope
from obsv.identity import get_or_create_alias, resolve_alias

BASE = "https://hf.test/api"
V3 = FIXTURES / "huggingface-deepseek-v3.json"
QWEN = FIXTURES / "huggingface-qwen3.json"
DISTILL = FIXTURES / "huggingface-distill.json"


def _rota(repo: str, fixture, **extra) -> None:
    dados = json.loads(fixture.read_text())
    dados.update(extra)
    respx.get(f"{BASE}/models/{repo}").mock(
        return_value=httpx.Response(200, json=dados, headers={"content-type": "application/json"})
    )


@pytest.mark.asyncio
@respx.mock
async def test_fotografia_guarda_o_commit(engine, settings):
    _rota("deepseek-ai/DeepSeek-V3", V3)

    with session_scope(engine) as session:
        report = await collect_huggingface(
            session, settings=settings, only_slugs=["deepseek-ai/DeepSeek-V3"], base_url=BASE
        )

    assert report.inserted == 1
    with session_scope(engine) as session:
        linha = session.query(RepoSnapshot).one()
        assert linha.revision == "e815299b0bcbac849fa540c768ef21845365c9eb"
        assert len(linha.revision) == 40  # commit, nao `main`
        assert linha.parameter_count == 684_531_386_000
        assert linha.dtypes_json  # os tipos de peso vieram junto


@pytest.mark.asyncio
@respx.mock
async def test_resposta_sem_commit_e_recusada(engine, settings):
    """Sem commit, a fotografia nao seria historicamente confiavel."""
    dados = json.loads(V3.read_text())
    dados.pop("sha")
    respx.get(f"{BASE}/models/x/y").mock(return_value=httpx.Response(200, json=dados))

    with session_scope(engine) as session:
        report = await collect_huggingface(
            session, settings=settings, only_slugs=["x/y"], base_url=BASE
        )

    assert report.inserted == 0
    assert any("commit SHA" in aviso for aviso in report.warnings)
    with session_scope(engine) as session:
        assert session.query(RepoSnapshot).count() == 0


@pytest.mark.asyncio
@respx.mock
async def test_licenca_vem_do_card_ou_da_tag(engine, settings):
    _rota("Qwen/Qwen3-235B-A22B", QWEN)  # cardData.license
    _rota("deepseek-ai/DeepSeek-R1-Distill-Llama-70B", DISTILL)  # cardData.license = mit

    with session_scope(engine) as session:
        await collect_huggingface(
            session,
            settings=settings,
            only_slugs=["Qwen/Qwen3-235B-A22B", "deepseek-ai/DeepSeek-R1-Distill-Llama-70B"],
            base_url=BASE,
        )

    with session_scope(engine) as session:
        por_repo = {r.repo_id: r for r in session.query(RepoSnapshot)}
        assert por_repo["Qwen/Qwen3-235B-A22B"].license == "apache-2.0"
        assert por_repo["deepseek-ai/DeepSeek-R1-Distill-Llama-70B"].license == "mit"


@pytest.mark.asyncio
@respx.mock
async def test_licenca_so_na_tag_tambem_e_lida(engine, settings):
    dados = json.loads(V3.read_text())
    dados["cardData"] = {}
    dados["tags"] = ["transformers", "license:apache-2.0"]
    respx.get(f"{BASE}/models/a/b").mock(return_value=httpx.Response(200, json=dados))

    with session_scope(engine) as session:
        await collect_huggingface(session, settings=settings, only_slugs=["a/b"], base_url=BASE)
    with session_scope(engine) as session:
        assert session.query(RepoSnapshot).one().license == "apache-2.0"


@pytest.mark.asyncio
@respx.mock
async def test_repositorio_nao_cria_identidade_canonica(engine, settings):
    """O repo id e mais um nome. Fundir sozinho seria inventar identidade."""
    _rota("maritaca-ai/sabia-7b", V3, id="maritaca-ai/sabia-7b")

    with session_scope(engine) as session:
        await collect_huggingface(
            session, settings=settings, only_slugs=["maritaca-ai/sabia-7b"], base_url=BASE
        )

    with session_scope(engine) as session:
        assert session.query(ModelRelease).count() == 0  # nenhum release nasceu daqui
        alias = session.query(ModelAlias).one()
        assert alias.alias_text == "maritaca-ai/sabia-7b"
        assert alias.review_status == "pendente"
        assert alias.model_release_id is None


@pytest.mark.asyncio
@respx.mock
async def test_casa_com_release_ja_conhecido_e_enriquece(engine, settings):
    """`Qwen/Qwen3-235B-A22B` no Hub e `qwen/qwen3-235b-a22b` no gateway."""
    with session_scope(engine) as session:
        gateway = ExternalSource(slug="openrouter", name="OpenRouter", source_type="api_oficial")
        session.add(gateway)
        session.flush()
        alias, _ = get_or_create_alias(session, gateway, "qwen/qwen3-235b-a22b")
        resolve_alias(session, alias, permitir_criar=True)

    _rota("Qwen/Qwen3-235B-A22B", QWEN)
    with session_scope(engine) as session:
        await collect_huggingface(
            session, settings=settings, only_slugs=["Qwen/Qwen3-235B-A22B"], base_url=BASE
        )

    with session_scope(engine) as session:
        assert session.query(ModelRelease).count() == 1
        release = session.query(ModelRelease).one()
        # O repositorio e a fonte do autor sobre licenca e tamanho.
        assert release.open_weight is True
        assert release.license == "apache-2.0"
        assert release.parameter_count == 235_093_634_560
        linha = session.query(RepoSnapshot).one()
        assert linha.model_release_id == release.id


@pytest.mark.asyncio
@respx.mock
async def test_enriquecer_nao_sobrescreve_o_que_ja_existia(engine, settings):
    with session_scope(engine) as session:
        gateway = ExternalSource(slug="openrouter", name="OpenRouter", source_type="api_oficial")
        session.add(gateway)
        session.flush()
        alias, _ = get_or_create_alias(session, gateway, "qwen/qwen3-235b-a22b")
        resolve_alias(session, alias, permitir_criar=True)
        release = session.get(ModelRelease, alias.model_release_id)
        release.license = "licenca-decidida-por-uma-pessoa"

    _rota("Qwen/Qwen3-235B-A22B", QWEN)
    with session_scope(engine) as session:
        await collect_huggingface(
            session, settings=settings, only_slugs=["Qwen/Qwen3-235B-A22B"], base_url=BASE
        )
    with session_scope(engine) as session:
        assert session.query(ModelRelease).one().license == "licenca-decidida-por-uma-pessoa"


@pytest.mark.asyncio
@respx.mock
async def test_sem_lista_de_monitorados_nao_varre_o_hub(engine, settings, tmp_path):
    """O Hub tem mais de um milhao de repositorios: sem lista, nao se coleta."""
    import dataclasses

    sem_lista = dataclasses.replace(settings, root=tmp_path)
    with session_scope(engine) as session:
        report = await collect_huggingface(session, settings=sem_lista, base_url=BASE)
    assert report.records == 0
    assert any("monitorado" in aviso for aviso in report.warnings)


@pytest.mark.asyncio
@respx.mock
async def test_segunda_coleta_nao_duplica(engine, settings):
    _rota("Qwen/Qwen3-235B-A22B", QWEN)
    for _ in range(2):
        with session_scope(engine) as session:
            await collect_huggingface(
                session, settings=settings, only_slugs=["Qwen/Qwen3-235B-A22B"], base_url=BASE
            )
    with session_scope(engine) as session:
        assert session.query(RepoSnapshot).count() == 1


def test_lista_do_repositorio_e_valida():
    from conftest import REPO_ROOT

    repos = repositorios_monitorados(REPO_ROOT)
    assert repos and all("/" in repo for repo in repos)


def test_arquivo_invalido_e_recusado(tmp_path):
    (tmp_path / "sources-watch.yaml").write_text("huggingface:\n  repos: nao-e-lista\n")
    with pytest.raises(ValidationFailed, match="precisa ser uma lista"):
        repositorios_monitorados(tmp_path)
