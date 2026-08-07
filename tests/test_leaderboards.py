"""Motor de leaderboard: recorte declarado, procedencia e Pareto."""

from __future__ import annotations

import pytest
import yaml
from conftest import REPO_ROOT

from obsv.core.errors import ValidationFailed
from obsv.db.models import (
    Benchmark,
    BenchmarkObservation,
    BenchmarkVersion,
    CatalogModelSnapshot,
    ExternalSource,
    SourceArtifact,
)
from obsv.db.session import session_scope, utcnow_iso
from obsv.identity import backfill
from obsv.leaderboards import LeaderboardSpec, carrega_definicoes, monta


def _spec(**extra) -> LeaderboardSpec:
    base = {
        "leaderboard": "teste",
        "name": "Teste",
        "version": 1,
        "categoria": "code",
        "origem": "externo",
        "benchmark": "deepswe",
        "metrica": "pass_at_1",
    }
    return LeaderboardSpec.model_validate({**base, **extra})


def _monta_fonte_externa(session, linhas: list[dict]) -> None:
    fonte = ExternalSource(
        slug="deepswe",
        name="DeepSWE",
        source_type="json_publico",
        attribution_text="Dados do leaderboard público DeepSWE.",
    )
    session.add(fonte)
    session.flush()
    artefato = SourceArtifact(
        source_id=fonte.id,
        source_url="https://exemplo/leaderboard.json",
        fetched_at=utcnow_iso(),
        sha256="a" * 64,
        storage_path="data/raw/deepswe/x.json",
    )
    session.add(artefato)
    bench = Benchmark(source_id=fonte.id, slug="deepswe", name="DeepSWE", category="code")
    session.add(bench)
    session.flush()
    versao = BenchmarkVersion(benchmark_id=bench.id, version_label="v1.1")
    session.add(versao)
    session.flush()
    for i, linha in enumerate(linhas):
        session.add(
            BenchmarkObservation(
                benchmark_version_id=versao.id,
                source_artifact_id=artefato.id,
                source_model_ref=linha["ref"],
                normalized_ref=linha["ref"],
                config_label=f"{linha['ref']}-{linha.get('esforco') or 'x'}-{i}",
                reasoning_effort=linha.get("esforco"),
                harness=linha.get("harness", "mini-swe-agent"),
                metric_name="pass_at_1",
                metric_value=linha["valor"],
                metric_unit="ratio",
                cost_usd_mean=linha.get("custo"),
                observed_at=utcnow_iso(),
            )
        )


# ------------------------------------------------------------- definicoes


def test_definicoes_do_repositorio_carregam():
    """Um arquivo invalido deixaria a tela de leaderboards quebrada."""
    definicoes = carrega_definicoes(REPO_ROOT)
    slugs = {d.leaderboard for d in definicoes}
    assert {"code-agentico", "baixo-custo", "ptbr-edulingo"} <= slugs
    assert all(d.version >= 1 for d in definicoes)


def test_origem_externa_exige_benchmark_e_metrica():
    with pytest.raises(Exception, match="exige"):
        LeaderboardSpec.model_validate(
            {
                "leaderboard": "x",
                "name": "X",
                "version": 1,
                "categoria": "code",
                "origem": "externo",
            }
        )


def test_campo_desconhecido_e_recusado(tmp_path):
    pasta = tmp_path / "leaderboards"
    pasta.mkdir()
    (pasta / "x.yaml").write_text(
        yaml.safe_dump(
            {
                "leaderboard": "x",
                "name": "X",
                "version": 1,
                "categoria": "c",
                "origem": "catalogo",
                "campo": "contexto",
                "campo_inventado": 1,
            }
        )
    )
    with pytest.raises(ValidationFailed, match="campo_inventado"):
        carrega_definicoes(tmp_path)


# ---------------------------------------------------------------- montagem


def test_cada_configuracao_e_uma_linha(engine):
    """Cinco esforcos do mesmo modelo sao cinco pontos, nao uma media."""
    with session_scope(engine) as session:
        _monta_fonte_externa(
            session,
            [
                {"ref": "claude-opus-5", "esforco": e, "valor": v, "custo": c}
                for e, v, c in (
                    ("low", 0.58, 1.6),
                    ("medium", 0.68, 3.2),
                    ("high", 0.72, 6.0),
                    ("xhigh", 0.73, 9.0),
                    ("max", 0.736, 11.8),
                )
            ],
        )

    with session_scope(engine) as session:
        resultado = monta(session, _spec())
        assert len(resultado.linhas) == 5
        assert [linha.configuracao for linha in resultado.linhas] == [
            "max",
            "xhigh",
            "high",
            "medium",
            "low",
        ]


def test_pareto_marca_a_fronteira(engine):
    with session_scope(engine) as session:
        _monta_fonte_externa(
            session,
            [
                {"ref": "barato-bom", "valor": 0.70, "custo": 1.0},
                {"ref": "caro-igual", "valor": 0.70, "custo": 5.0},
                {"ref": "caro-melhor", "valor": 0.80, "custo": 8.0},
                {"ref": "caro-pior", "valor": 0.50, "custo": 9.0},
            ],
        )
    with session_scope(engine) as session:
        resultado = monta(session, _spec())
        pareto = {linha.nome for linha in resultado.linhas if linha.pareto}
        assert pareto == {"barato-bom", "caro-melhor"}


def test_linha_carrega_a_procedencia(engine):
    with session_scope(engine) as session:
        _monta_fonte_externa(session, [{"ref": "modelo-x", "valor": 0.5, "custo": 1.0}])
    with session_scope(engine) as session:
        linha = monta(session, _spec()).linhas[0]
        assert linha.procedencia["fonte"] == "deepswe"
        assert linha.procedencia["artefato_sha256"] == "a" * 64
        assert linha.procedencia["url"].startswith("https://")
        assert linha.procedencia["nome_na_fonte"] == "modelo-x"


def test_identidade_nao_resolvida_usa_o_nome_da_fonte_e_avisa(engine):
    with session_scope(engine) as session:
        _monta_fonte_externa(session, [{"ref": "modelo-desconhecido", "valor": 0.5}])
    with session_scope(engine) as session:
        resultado = monta(session, _spec())
        assert resultado.linhas[0].nome == "modelo-desconhecido"
        assert resultado.linhas[0].chave is None
        assert any("identidade ainda nao foi resolvida" in a for a in resultado.avisos)


def test_filtro_por_esforco_conta_quem_ficou_de_fora(engine):
    with session_scope(engine) as session:
        _monta_fonte_externa(
            session,
            [
                {"ref": "a", "esforco": "low", "valor": 0.5},
                {"ref": "b", "esforco": "max", "valor": 0.7},
                {"ref": "c", "esforco": "max", "valor": 0.6},
            ],
        )
    with session_scope(engine) as session:
        resultado = monta(session, _spec(filtros={"esforco": ["max"]}))
        assert len(resultado.linhas) == 2
        assert resultado.fora == 1
        assert any("ficaram de fora" in a for a in resultado.avisos)


def test_benchmark_nao_coletado_avisa_em_vez_de_quebrar(engine):
    with session_scope(engine) as session:
        resultado = monta(session, _spec(benchmark="livebench"))
        assert resultado.linhas == []
        assert any("nao foi coletado" in a for a in resultado.avisos)


def test_leaderboard_de_catalogo_ignora_quem_nao_tem_o_dado(engine):
    with session_scope(engine) as session:
        session.add(ExternalSource(slug="openrouter", name="OpenRouter", source_type="api"))
        session.flush()
        for slug, contexto in (("a/com-contexto", 200_000), ("b/sem-contexto", None)):
            session.add(
                CatalogModelSnapshot(
                    source="openrouter",
                    model_slug=slug,
                    context_length=contexto,
                    price_prompt_usd=1e-6,
                    observed_at=utcnow_iso() + slug,
                )
            )
    with session_scope(engine) as session:
        backfill(session)
    with session_scope(engine) as session:
        resultado = monta(
            session,
            _spec(origem="catalogo", benchmark=None, metrica=None, campo="contexto"),
        )
        assert [linha.nome for linha in resultado.linhas] == ["Com Contexto"]
        assert resultado.fora == 1  # ausencia nao entrou como zero
