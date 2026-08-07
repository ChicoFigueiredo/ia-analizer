"""Fotografia do mercado: estados, falha parcial, stale e diff.

O invariante mais importante deste arquivo: uma fonte que falhou, que ficou
identica ou que nao tem credencial NAO pode fazer dado anterior desaparecer.
"""

from __future__ import annotations

import json

import httpx
import pytest
import respx
from conftest import FIXTURES

from obsv.db.models import (
    CatalogModelSnapshot,
    ExternalSource,
    SnapshotChange,
    SnapshotRun,
    SnapshotSourceRun,
)
from obsv.db.session import session_scope, utcnow_iso
from obsv.snapshot import (
    calcular_diff,
    detalhe_snapshot,
    estado_das_fontes,
    lista_snapshots,
    mudancas,
    run_snapshot,
)

OPENROUTER_URL = "https://api.test/v1/models"
DEEPSWE_URL = "https://deepswe.datacurve.ai/artifacts/v1.1/leaderboard-live.json"
IMAGEROUTER_URL = "https://api.imagerouter.io/v3/models"


def _payload_openrouter(modelos: list[dict]) -> dict:
    return {"data": modelos}


def _modelo(slug: str, *, prompt: float = 0.000001, contexto: int = 128000) -> dict:
    return {
        "id": slug,
        "name": slug,
        "context_length": contexto,
        "pricing": {"prompt": str(prompt), "completion": str(prompt * 3)},
        "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
        "supported_parameters": ["temperature"],
    }


def _rota_openrouter(modelos: list[dict]) -> None:
    respx.get(OPENROUTER_URL).mock(
        return_value=httpx.Response(
            200,
            json=_payload_openrouter(modelos),
            headers={"content-type": "application/json"},
        )
    )


# ------------------------------------------------------------------- diff


def _snapshot(session, status="partial") -> SnapshotRun:
    linha = SnapshotRun(status=status, started_at=utcnow_iso(), published_at=utcnow_iso())
    session.add(linha)
    session.flush()
    return linha


def _linha_catalogo(session, snapshot_id, slug, *, prompt=1e-6, contexto=128000):
    session.add(
        CatalogModelSnapshot(
            source="openrouter",
            model_slug=slug,
            name=slug,
            context_length=contexto,
            price_prompt_usd=prompt,
            price_completion_usd=prompt * 3,
            observed_at=utcnow_iso() + slug,
            snapshot_id=snapshot_id,
        )
    )


def test_aumento_de_preco_e_severidade_alta(engine):
    with session_scope(engine) as session:
        antes, depois = _snapshot(session), _snapshot(session)
        _linha_catalogo(session, antes.id, "a/modelo-1", prompt=1e-6)
        _linha_catalogo(session, depois.id, "a/modelo-1", prompt=2e-6)
        session.flush()

        calcular_diff(session, depois.id, antes.id, fontes_com_dado_novo={"openrouter"})
        # Entrada e saida subiram: duas mudancas, uma por campo.
        por_campo = {m.field_path: m for m in session.query(SnapshotChange)}
        entrada = por_campo["preco de entrada"]
        assert entrada.severity == "alta"
        assert entrada.change_type == "alterado"
        assert round(entrada.pct) == 100
        assert set(por_campo) == {"preco de entrada", "preco de saida"}


def test_modelo_novo_e_modelo_removido(engine):
    with session_scope(engine) as session:
        antes, depois = _snapshot(session), _snapshot(session)
        _linha_catalogo(session, antes.id, "a/some")
        _linha_catalogo(session, antes.id, "a/fica")
        _linha_catalogo(session, depois.id, "a/fica")
        _linha_catalogo(session, depois.id, "a/novo")
        session.flush()

        calcular_diff(session, depois.id, antes.id, fontes_com_dado_novo={"openrouter"})
        por_chave = {m.entity_key: m for m in session.query(SnapshotChange)}
        assert por_chave["a/novo"].change_type == "adicionado"
        assert por_chave["a/some"].change_type == "removido"
        assert por_chave["a/some"].severity == "alta"
        assert "a/fica" not in por_chave


def test_fonte_sem_dado_novo_nao_gera_remocao(engine):
    """O defeito que so apareceu rodando sobre dados reais.

    Payload identico ao da coleta anterior: o coletor nao insere linha nova.
    Comparar "o que foi carimbado agora" contra "o que foi carimbado antes"
    apagaria o catalogo inteiro em cada fotografia estavel.
    """
    with session_scope(engine) as session:
        antes, depois = _snapshot(session), _snapshot(session)
        for slug in ("a/um", "a/dois", "a/tres"):
            _linha_catalogo(session, antes.id, slug)
        session.flush()

        rel = calcular_diff(session, depois.id, antes.id, fontes_com_dado_novo=set())
        assert rel.total == 0
        assert session.query(SnapshotChange).count() == 0


def test_estado_anterior_vem_do_vigente_nao_do_carimbado(engine):
    """Fonte estavel por duas fotografias: o valor antigo continua valendo."""
    with session_scope(engine) as session:
        um, dois, tres = _snapshot(session), _snapshot(session), _snapshot(session)
        _linha_catalogo(session, um.id, "a/estavel", prompt=1e-6)
        # `dois` nao trouxe nada desta fonte.
        _linha_catalogo(session, tres.id, "a/estavel", prompt=3e-6)
        session.flush()

        calcular_diff(session, tres.id, dois.id, fontes_com_dado_novo={"openrouter"})
        entrada = session.query(SnapshotChange).filter_by(field_path="preco de entrada").one()
        assert entrada.change_type == "alterado"  # e nao "adicionado"
        assert entrada.old_value_json["valor"] == 1e-6


def test_primeira_fotografia_nao_tem_com_que_comparar(engine):
    with session_scope(engine) as session:
        unica = _snapshot(session)
        _linha_catalogo(session, unica.id, "a/um")
        session.flush()
        rel = calcular_diff(session, unica.id, None)
        assert rel.primeira_fotografia
        assert rel.total == 0


# ----------------------------------------------------------------- motor


@pytest.mark.asyncio
@respx.mock
async def test_fotografia_completa_registra_fonte_e_artefato(engine, settings):
    _rota_openrouter([_modelo("a/um"), _modelo("b/dois")])

    rel = await run_snapshot(engine, settings=settings, only=["openrouter"])

    assert rel.status == "completed"
    assert rel.primeira_fotografia
    with session_scope(engine) as session:
        detalhe = detalhe_snapshot(session, rel.snapshot_id)
        assert detalhe["fontes"][0]["status"] == "ok"
        assert detalhe["artefatos"] == 1
        # Toda linha de catalogo sabe em qual fotografia entrou.
        assert session.query(CatalogModelSnapshot).count() == 2
        assert all(
            linha.snapshot_id == rel.snapshot_id and linha.valid_from
            for linha in session.query(CatalogModelSnapshot)
        )


@pytest.mark.asyncio
@respx.mock
async def test_fonte_que_falha_nao_apaga_o_que_ja_existia(engine, settings):
    _rota_openrouter([_modelo("a/um")])
    await run_snapshot(engine, settings=settings, only=["openrouter"])

    respx.get(OPENROUTER_URL).mock(return_value=httpx.Response(503, text="fora do ar"))
    rel = await run_snapshot(engine, settings=settings, only=["openrouter"])

    assert rel.status == "failed"
    assert rel.falhas and "503" in rel.falhas[0].error
    with session_scope(engine) as session:
        # O dado anterior continua la, e nenhuma remocao foi inventada.
        assert session.query(CatalogModelSnapshot).count() == 1
        assert session.query(SnapshotChange).count() == 0
        fonte = session.query(ExternalSource).filter_by(slug="openrouter").one()
        assert fonte.last_error is not None
        assert fonte.last_success_at is not None  # o sucesso antigo permanece


@pytest.mark.asyncio
@respx.mock
async def test_fonte_sem_credencial_e_pulada_e_nao_falha(engine, settings, monkeypatch):
    monkeypatch.delenv("LLM_STATS_API_KEY", raising=False)
    _rota_openrouter([_modelo("a/um")])

    rel = await run_snapshot(engine, settings=settings, only=["openrouter", "llm-stats"])

    assert rel.status == "partial"
    pulada = next(f for f in rel.fontes if f.slug == "llm-stats")
    assert pulada.status == "skipped"
    assert "NEEDS_AUTH" in pulada.error
    assert "LLM_STATS_API_KEY" in pulada.error


@pytest.mark.asyncio
@respx.mock
async def test_segunda_fotografia_detecta_o_que_mudou(engine, settings):
    _rota_openrouter([_modelo("a/um", prompt=1e-6), _modelo("a/some")])
    await run_snapshot(engine, settings=settings, only=["openrouter"])

    _rota_openrouter([_modelo("a/um", prompt=5e-6), _modelo("a/novo")])
    rel = await run_snapshot(engine, settings=settings, only=["openrouter"])

    # `a/um` mudou entrada e saida (duas linhas), mais um modelo novo e um sumido.
    assert rel.mudancas == 4
    with session_scope(engine) as session:
        por_chave = {m["chave"]: m for m in mudancas(session, rel.snapshot_id)}
        assert por_chave["a/um"]["severidade"] == "alta"
        assert por_chave["a/novo"]["mudanca"] == "adicionado"
        assert por_chave["a/some"]["mudanca"] == "removido"


@pytest.mark.asyncio
@respx.mock
async def test_payload_identico_nao_inventa_mudanca(engine, settings):
    _rota_openrouter([_modelo("a/um")])
    await run_snapshot(engine, settings=settings, only=["openrouter"])
    rel = await run_snapshot(engine, settings=settings, only=["openrouter"])

    assert rel.mudancas == 0
    with session_scope(engine) as session:
        assert session.query(SnapshotChange).count() == 0


@pytest.mark.asyncio
@respx.mock
async def test_estados_da_fotografia(engine, settings):
    _rota_openrouter([_modelo("a/um")])
    rel = await run_snapshot(engine, settings=settings, only=["openrouter"])
    with session_scope(engine) as session:
        linhas = lista_snapshots(session)
        assert linhas[0]["status"] == "completed"
        assert linhas[0]["published_at"]
        assert linhas[0]["iniciado_por"] == "cli"
        assert session.query(SnapshotSourceRun).count() == 1
    assert rel.status in {"completed", "partial", "failed"}


# ------------------------------------------------------------ saude das fontes


@pytest.mark.asyncio
@respx.mock
async def test_fonte_fica_stale_quando_o_sucesso_envelhece(engine, settings):
    _rota_openrouter([_modelo("a/um")])
    await run_snapshot(engine, settings=settings, only=["openrouter"])

    with session_scope(engine) as session:
        fonte = session.query(ExternalSource).filter_by(slug="openrouter").one()
        fonte.last_success_at = "2020-01-01T00:00:00+00:00"

    with session_scope(engine) as session:
        estados = {e["slug"]: e for e in estado_das_fontes(session)}
        assert estados["openrouter"]["estado"] == "stale"
        assert estados["openrouter"]["idade_segundos"] > 0


def test_saude_nunca_devolve_o_valor_do_segredo(engine, settings, monkeypatch):
    monkeypatch.setenv("LLM_STATS_API_KEY", "segredo-que-nao-pode-vazar")
    with session_scope(engine) as session:
        from obsv.collect import ensure_sources

        ensure_sources(session)

    with session_scope(engine) as session:
        estados = estado_das_fontes(session)
        texto = json.dumps(estados, ensure_ascii=False)
        assert "segredo-que-nao-pode-vazar" not in texto
        llm = next(e for e in estados if e["slug"] == "llm-stats")
        assert llm["auth_env_var"] == "LLM_STATS_API_KEY"  # o NOME, nunca o valor
        assert llm["auth_configurada"] is True


def test_fontes_com_credencial_ficam_listadas_mesmo_sem_chave(engine, settings):
    """Ausencia silenciosa faz o catalogo parecer completo."""
    with session_scope(engine) as session:
        from obsv.collect import ensure_sources

        ensure_sources(session)
    with session_scope(engine) as session:
        estados = {e["slug"]: e for e in estado_das_fontes(session)}
        assert "artificial-analysis" in estados
        assert estados["artificial-analysis"]["estado"] == "needs_auth"
        assert estados["artificial-analysis"]["atribuicao_obrigatoria"] is True


@pytest.mark.asyncio
@respx.mock
async def test_deepswe_entra_na_fotografia_com_artefato(engine, settings):
    respx.get(DEEPSWE_URL).mock(
        return_value=httpx.Response(
            200,
            json=json.loads((FIXTURES / "deepswe-leaderboard.json").read_text()),
            headers={"content-type": "application/json"},
        )
    )
    rel = await run_snapshot(engine, settings=settings, only=["deepswe"])
    assert rel.status == "completed"
    with session_scope(engine) as session:
        detalhe = detalhe_snapshot(session, rel.snapshot_id)
        assert detalhe["artefatos"] == 1
        assert detalhe["fontes"][0]["registros"] > 0
