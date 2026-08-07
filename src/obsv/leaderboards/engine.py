"""Monta um leaderboard a partir da definicao.

Tres regras atravessam o arquivo:

1. **Cada linha carrega a procedencia.** Numero externo aponta para o artefato
   bruto; numero proprio aponta para a run e o `config_hash`. Sem isso o ranking
   nao e auditavel, e um ranking que nao se audita e so uma opiniao formatada.

2. **Configuracao diferente e linha diferente.** `claude-opus-5 high` e
   `claude-opus-5 max` sao dois pontos; fundir seria esconder justamente a
   pergunta "esforco alto compensa o custo?".

3. **Ausencia nao vira zero.** Modelo sem o dado simplesmente nao entra, e o
   leaderboard diz quantos ficaram de fora e por que.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from obsv.core.errors import ValidationFailed
from obsv.db.models import (
    Benchmark,
    BenchmarkObservation,
    BenchmarkVersion,
    CatalogModelSnapshot,
    ModelRelease,
    Run,
)
from obsv.leaderboards.schema import LeaderboardSpec

PASTA_PADRAO = "leaderboards"


@dataclass
class Linha:
    posicao: int
    release_id: int | None
    chave: str | None
    nome: str
    configuracao: str | None
    valor: float
    unidade: str | None
    custo: float | None
    custo_unidade: str | None
    pareto: bool = False
    # Grandezas numericas conhecidas desta linha, para o grafico deixar o
    # usuario escolher os eixos. Chave ausente = a fonte nao publica; nunca
    # entra como zero.
    eixos: dict = field(default_factory=dict)
    ic_low: float | None = None
    ic_high: float | None = None
    procedencia: dict = field(default_factory=dict)
    detalhe: dict = field(default_factory=dict)


@dataclass
class Resultado:
    slug: str
    nome: str
    categoria: str
    descricao: str | None
    origem: str
    versao: int
    maior_e_melhor: bool
    unidade: str | None
    custo_unidade: str | None
    linhas: list[Linha] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    fora: int = 0
    atribuicao: str | None = None
    eixos: list[str] = field(default_factory=list)


def carrega_definicoes(root) -> list[LeaderboardSpec]:
    pasta = root / PASTA_PADRAO
    if not pasta.exists():
        return []
    saida = []
    for caminho in sorted(pasta.glob("*.yaml")):
        try:
            dados = yaml.safe_load(caminho.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise ValidationFailed(f"{caminho.name}: YAML invalido: {exc}") from exc
        try:
            saida.append(LeaderboardSpec.model_validate(dados))
        except Exception as exc:  # noqa: BLE001 - erro de schema vira erro do projeto
            raise ValidationFailed(f"{caminho.name}: {exc}") from exc
    return saida


def _marca_pareto(linhas: list[Linha], maior_e_melhor: bool) -> None:
    """Fronteira sobre (custo, valor). Sem custo, nao ha fronteira a marcar."""
    pontos = [linha for linha in linhas if linha.custo is not None]
    for linha in pontos:
        melhor = lambda a, b: a >= b if maior_e_melhor else a <= b  # noqa: E731
        estrito = lambda a, b: a > b if maior_e_melhor else a < b  # noqa: E731
        dominado = any(
            outro is not linha
            and outro.custo <= linha.custo
            and melhor(outro.valor, linha.valor)
            and (outro.custo < linha.custo or estrito(outro.valor, linha.valor))
            for outro in pontos
        )
        linha.pareto = not dominado


def _passa_nos_filtros(spec: LeaderboardSpec, release: ModelRelease | None, extra: dict) -> bool:
    filtros = spec.filtros
    if filtros.vazio():
        return True
    if filtros.creator and (release is None or release.family.creator.slug not in filtros.creator):
        return False
    if filtros.apenas_pesos_abertos and not (release and release.open_weight):
        return False
    if filtros.contexto_min:
        contexto = extra.get("contexto") or (release.context_length if release else None)
        if contexto is None or contexto < filtros.contexto_min:
            return False
    if filtros.esforco and extra.get("esforco") not in filtros.esforco:
        return False
    if filtros.harness and extra.get("harness") not in filtros.harness:
        return False
    if filtros.modalidade_saida:
        saidas = set(extra.get("modalidade_saida") or [])
        if not saidas & set(filtros.modalidade_saida):
            return False
    if filtros.preco_entrada_max_por_milhao is not None:
        preco = extra.get("preco_entrada")
        if preco is None or preco * 1e6 > filtros.preco_entrada_max_por_milhao:
            return False
    return True


def _de_benchmark_externo(session: Session, spec: LeaderboardSpec, res: Resultado) -> list[Linha]:
    bench = session.scalar(select(Benchmark).where(Benchmark.slug == spec.benchmark))
    if bench is None:
        res.avisos.append(
            f"benchmark {spec.benchmark!r} ainda nao foi coletado — rode "
            f"`bun run collect {spec.benchmark}`"
        )
        return []
    versao = session.scalar(
        select(BenchmarkVersion)
        .where(BenchmarkVersion.benchmark_id == bench.id)
        .order_by(BenchmarkVersion.id.desc())
        .limit(1)
    )
    if versao is None:
        res.avisos.append(f"benchmark {spec.benchmark!r} sem versao coletada")
        return []

    res.atribuicao = spec.atribuicao or bench.source.attribution_text
    linhas: list[Linha] = []
    for obs in session.scalars(
        select(BenchmarkObservation).where(
            BenchmarkObservation.benchmark_version_id == versao.id,
            BenchmarkObservation.metric_name == spec.metrica,
        )
    ):
        release = session.get(ModelRelease, obs.model_release_id) if obs.model_release_id else None
        extra = {"esforco": obs.reasoning_effort, "harness": obs.harness}
        if not _passa_nos_filtros(spec, release, extra):
            res.fora += 1
            continue
        linhas.append(
            Linha(
                posicao=0,
                release_id=obs.model_release_id,
                chave=release.canonical_key if release else None,
                # Sem identidade resolvida, o nome da FONTE e o que se pode
                # mostrar - inventar um nome canonico seria pior.
                nome=release.display_name if release else obs.source_model_ref,
                configuracao=obs.reasoning_effort or obs.config_label,
                valor=obs.metric_value,
                unidade=obs.metric_unit or spec.unidade,
                custo=obs.cost_usd_mean,
                custo_unidade="USD por tarefa",
                ic_low=obs.ci_low,
                ic_high=obs.ci_high,
                eixos={
                    "metrica": obs.metric_value,
                    "custo_por_tarefa": obs.cost_usd_mean,
                    "custo_por_sucesso": (
                        obs.cost_usd_mean / obs.metric_value
                        if obs.cost_usd_mean and obs.metric_value
                        else None
                    ),
                    "tokens_de_saida": obs.output_tokens_mean,
                    "duracao_segundos": obs.duration_seconds_mean,
                    "passos_do_agente": obs.agent_steps_mean,
                    "tarefas": obs.task_count,
                },
                procedencia={
                    "fonte": bench.source.slug,
                    "benchmark": bench.slug,
                    "versao": versao.version_label,
                    "nome_na_fonte": obs.source_model_ref,
                    "artefato_sha256": obs.artifact.sha256,
                    "url": obs.artifact.source_url,
                    "identidade_resolvida": obs.model_release_id is not None,
                },
                detalhe={
                    "harness": obs.harness,
                    "ic_low": obs.ci_low,
                    "ic_high": obs.ci_high,
                    "tarefas": obs.task_count,
                    "passos": obs.agent_steps_mean,
                },
            )
        )
    return linhas


def _por_milhao(valor: float | None) -> float | None:
    """Preco de token vira preco por milhao.

    Nao e conversao entre grandezas - e a mesma grandeza em outra escala, e e a
    escala em que se le preco de modelo. `1.00e-8` na tela nao informa ninguem.
    """
    from obsv.pricing.units import USD_POR_MILHAO_TOKENS, USD_POR_TOKEN, converte

    return None if valor is None else converte(valor, USD_POR_TOKEN, USD_POR_MILHAO_TOKENS)


def _de_catalogo(session: Session, spec: LeaderboardSpec, res: Resultado) -> list[Linha]:
    from obsv.pricing import precos_do_release

    ultimos: dict[int, CatalogModelSnapshot] = {}
    for linha in session.scalars(
        select(CatalogModelSnapshot)
        .where(CatalogModelSnapshot.model_release_id.is_not(None))
        .order_by(CatalogModelSnapshot.observed_at)
    ):
        ultimos[linha.model_release_id] = linha

    linhas: list[Linha] = []
    for release_id, snapshot in ultimos.items():
        release = session.get(ModelRelease, release_id)
        if release is None:
            continue

        componentes = {}
        for leitura in precos_do_release(session, release_id):
            if leitura["escopo"] != "modelo":
                continue
            for componente in leitura["componentes"]:
                componentes.setdefault(componente["tipo"], componente)

        extra = {
            "contexto": snapshot.context_length or release.context_length,
            "modalidade_saida": (snapshot.modalities_json or {}).get("output"),
            "preco_entrada": (componentes.get("token_entrada") or {}).get("valor"),
        }
        if not _passa_nos_filtros(spec, release, extra):
            res.fora += 1
            continue

        valor = {
            "contexto": extra["contexto"],
            "parametros": release.parameter_count,
            "preco_entrada": _por_milhao(extra["preco_entrada"]),
        }.get(spec.campo)
        if valor is None:
            res.fora += 1
            continue

        custo = None
        if spec.componente_de_preco:
            componente = componentes.get(spec.componente_de_preco)
            custo = _por_milhao(componente["valor"]) if componente else None

        linhas.append(
            Linha(
                posicao=0,
                release_id=release_id,
                chave=release.canonical_key,
                nome=release.display_name,
                configuracao=None,
                valor=float(valor),
                unidade=spec.unidade,
                custo=custo,
                custo_unidade="USD por milhão de tokens" if custo is not None else None,
                eixos={
                    "contexto": extra["contexto"],
                    "parametros": release.parameter_count,
                    "preco_entrada": _por_milhao(extra["preco_entrada"]),
                    "preco_saida": _por_milhao((componentes.get("token_saida") or {}).get("valor")),
                },
                procedencia={
                    "fonte": snapshot.source,
                    "observado_em": snapshot.observed_at,
                    "artefato": snapshot.artifact_path,
                    "identidade_resolvida": True,
                },
                detalhe={
                    "contexto": extra["contexto"],
                    "licenca": release.license,
                    "open_weight": release.open_weight,
                    # Zero declarado e informacao: o modelo e gratuito naquele
                    # gateway, e isso e diferente de "a fonte nao publicou".
                    "gratuito": valor == 0 if spec.campo == "preco_entrada" else None,
                },
            )
        )
    return linhas


def _de_suite(session: Session, spec: LeaderboardSpec, res: Resultado) -> list[Linha]:
    from obsv.authoring.loader import load_profile
    from obsv.core.settings import get_settings
    from obsv.scoring.aggregate import build_leaderboard

    run = session.scalar(
        select(Run)
        .join(Run.suite_version)
        .where(Run.suite_version.has(suite_slug=spec.suite))
        .order_by(Run.id.desc())
        .limit(1)
    )
    if run is None:
        res.avisos.append(f"nenhuma execucao da suite {spec.suite!r} ainda")
        return []

    perfil = None
    if spec.perfil:
        caminho = get_settings().root / "benchmarks" / "profiles" / f"{spec.perfil}.yaml"
        if caminho.exists():
            perfil = load_profile(caminho)
        else:
            res.avisos.append(f"perfil {spec.perfil!r} nao encontrado; ranking sem pesos")

    board = build_leaderboard(session, run.id, profile=perfil)
    res.avisos.extend(board.warnings)

    linhas: list[Linha] = []
    for entry in board.entries:
        if entry.composite is None:
            res.fora += 1
            continue
        linhas.append(
            Linha(
                posicao=0,
                release_id=None,
                chave=None,
                nome=entry.label,
                configuracao=entry.config_hash[:12],
                valor=entry.composite,
                unidade="score composto",
                custo=entry.cost_usd_mean,
                custo_unidade="USD por resposta",
                eixos={
                    "score": entry.composite,
                    "custo_por_resposta": entry.cost_usd_mean,
                    "custo_por_sucesso": entry.cost_per_success,
                    "latencia_ms": entry.latency_ms_mean,
                    "ttft_ms": entry.ttft_ms_mean,
                    "cobertura": entry.coverage,
                },
                procedencia={
                    "fonte": "suite propria",
                    "suite": board.suite_slug,
                    "suite_version": board.suite_version,
                    "run_id": run.id,
                    "perfil": board.profile_slug,
                    "perfil_version": board.profile_version,
                    "config_hash": entry.config_hash,
                    "identidade_resolvida": True,
                },
                detalhe={
                    "modelo": entry.model_slug,
                    "cobertura": entry.coverage,
                    "attempts_ok": entry.attempts_ok,
                },
            )
        )
    return linhas


def monta(session: Session, spec: LeaderboardSpec) -> Resultado:
    resultado = Resultado(
        slug=spec.leaderboard,
        nome=spec.name,
        categoria=spec.categoria,
        descricao=spec.descricao,
        origem=spec.origem,
        versao=spec.version,
        maior_e_melhor=spec.maior_e_melhor,
        unidade=spec.unidade,
        custo_unidade=None,
        atribuicao=spec.atribuicao,
    )

    if spec.origem == "externo":
        linhas = _de_benchmark_externo(session, spec, resultado)
    elif spec.origem == "catalogo":
        linhas = _de_catalogo(session, spec, resultado)
    else:
        linhas = _de_suite(session, spec, resultado)

    linhas.sort(key=lambda linha: linha.valor, reverse=spec.maior_e_melhor)
    _marca_pareto(linhas, spec.maior_e_melhor)
    for posicao, linha in enumerate(linhas[: spec.limite], start=1):
        linha.posicao = posicao

    resultado.linhas = linhas[: spec.limite]
    resultado.custo_unidade = next(
        (linha.custo_unidade for linha in resultado.linhas if linha.custo_unidade), None
    )
    resultado.eixos = sorted(
        {
            chave
            for linha in resultado.linhas
            for chave, valor in linha.eixos.items()
            if valor is not None
        }
    )
    if resultado.fora:
        resultado.avisos.append(
            f"{resultado.fora} candidatos ficaram de fora por filtro ou por falta do dado — "
            "ausencia nao entra como zero"
        )
    nao_resolvidos = sum(
        1 for linha in resultado.linhas if not linha.procedencia.get("identidade_resolvida")
    )
    if nao_resolvidos:
        resultado.avisos.append(
            f"{nao_resolvidos} linhas usam o nome da fonte porque a identidade ainda nao foi "
            "resolvida — veja a fila em /identidade"
        )
    return resultado
