"""Agendador: so coleta o que venceu, e pelo mesmo caminho do botao."""

from __future__ import annotations

import httpx
import pytest
import respx

from obsv.db.models import ExternalSource, SnapshotRun
from obsv.db.session import session_scope, utcnow_iso
from obsv.snapshot import ciclo, fontes_vencidas, loop, proxima_janela

OPENROUTER_URL = "https://api.test/v1/models"


def _rota() -> None:
    respx.get(OPENROUTER_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "a/um",
                        "name": "Um",
                        "context_length": 128000,
                        "pricing": {"prompt": "0.000001", "completion": "0.000003"},
                        "architecture": {"output_modalities": ["text"]},
                    }
                ]
            },
            headers={"content-type": "application/json"},
        )
    )


def _fonte(session, slug: str, *, cadencia: int | None, ultimo: str | None) -> None:
    session.add(
        ExternalSource(
            slug=slug,
            name=slug,
            source_type="api_oficial",
            cadence_seconds=cadencia,
            last_success_at=ultimo,
        )
    )


def test_nunca_coletada_vence(engine):
    with session_scope(engine) as session:
        vencidas = {v.slug: v for v in fontes_vencidas(session)}
        assert "openrouter" in vencidas
        assert vencidas["openrouter"].motivo == "nunca coletada"


def test_dentro_da_cadencia_nao_vence(engine):
    with session_scope(engine) as session:
        fontes_vencidas(session)  # registra as fontes conhecidas
    with session_scope(engine) as session:
        fonte = session.query(ExternalSource).filter_by(slug="openrouter").one()
        fonte.last_success_at = utcnow_iso()
        fonte.cadence_seconds = 21_600

    with session_scope(engine) as session:
        vencidas = {v.slug for v in fontes_vencidas(session)}
        assert "openrouter" not in vencidas


def test_fora_da_cadencia_vence_com_o_motivo(engine):
    with session_scope(engine) as session:
        fontes_vencidas(session)
    with session_scope(engine) as session:
        fonte = session.query(ExternalSource).filter_by(slug="openrouter").one()
        fonte.last_success_at = "2020-01-01T00:00:00+00:00"
        fonte.cadence_seconds = 3600

    with session_scope(engine) as session:
        vencida = next(v for v in fontes_vencidas(session) if v.slug == "openrouter")
        assert "cadencia" in vencida.motivo
        assert vencida.idade_segundos and vencida.idade_segundos > 3600


def test_fonte_desabilitada_nunca_vence(engine):
    with session_scope(engine) as session:
        fontes_vencidas(session)
    with session_scope(engine) as session:
        session.query(ExternalSource).filter_by(slug="openrouter").one().enabled = False

    with session_scope(engine) as session:
        assert "openrouter" not in {v.slug for v in fontes_vencidas(session)}


def test_fonte_sem_coletor_nao_entra_na_agenda(engine):
    with session_scope(engine) as session:
        agenda = proxima_janela(session)
        # Artificial Analysis esta registrada, mas nao tem coletor: agendar uma
        # coleta que nao existe seria prometer o que nao se cumpre.
        assert "artificial-analysis" not in agenda
        assert "openrouter" in agenda


@pytest.mark.asyncio
@respx.mock
async def test_ciclo_coleta_so_o_que_venceu(engine, settings):
    _rota()
    with session_scope(engine) as session:
        fontes_vencidas(session)
    with session_scope(engine) as session:
        # DeepSWE e ImageRouter em dia; so o OpenRouter vencido.
        for slug in ("deepswe", "imagerouter", "huggingface"):
            fonte = session.query(ExternalSource).filter_by(slug=slug).one()
            fonte.last_success_at = utcnow_iso()
            fonte.cadence_seconds = 86_400

    report = await ciclo(engine, settings=settings)

    assert report.coletou
    assert {v.slug for v in report.vencidas} == {"openrouter"}
    with session_scope(engine) as session:
        snapshot = session.query(SnapshotRun).one()
        assert snapshot.initiated_by == "scheduler"
        # Uma fonte no lote: as outras nao foram nem tentadas.
        assert snapshot.sources_total == 1


@pytest.mark.asyncio
@respx.mock
async def test_ciclo_sem_vencidas_nao_tira_fotografia(engine, settings):
    with session_scope(engine) as session:
        fontes_vencidas(session)
    with session_scope(engine) as session:
        for fonte in session.query(ExternalSource):
            fonte.last_success_at = utcnow_iso()
            fonte.cadence_seconds = 86_400

    report = await ciclo(engine, settings=settings)

    assert not report.coletou
    with session_scope(engine) as session:
        assert session.query(SnapshotRun).count() == 0


@pytest.mark.asyncio
@respx.mock
async def test_quem_deu_certo_sai_da_fila_e_quem_falhou_continua(engine, settings):
    """Falha nao pode zerar o relogio: a fonte continua vencida ate dar certo."""
    _rota()  # so o OpenRouter responde; as outras vao falhar
    ciclos = await loop(engine, settings=settings, intervalo=0, max_ciclos=2)

    assert len(ciclos) == 2
    assert "openrouter" in {v.slug for v in ciclos[0].vencidas}
    # No segundo ciclo o OpenRouter ja esta em dia; as que falharam continuam.
    assert "openrouter" not in {v.slug for v in ciclos[1].vencidas}
    assert {v.slug for v in ciclos[1].vencidas}
