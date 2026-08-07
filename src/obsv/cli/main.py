from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from sqlalchemy import func, select

from obsv import __version__
from obsv.agent.client import AgentUnavailable, build_agent
from obsv.authoring.loader import load_profile, load_suite, load_targets
from obsv.catalog.queries import price_changes
from obsv.collect import COLLECTORS, collect
from obsv.compile.planner import plan_run
from obsv.core.errors import ObsvError
from obsv.core.settings import get_settings
from obsv.db.models import (
    Attempt,
    Benchmark,
    BenchmarkObservation,
    BenchmarkVersion,
    HumanReviewTask,
    MeasurementBatch,
    Run,
    SuiteVersion,
)
from obsv.db.session import create_all, get_engine, session_scope
from obsv.export.writer import (
    attempts_csv,
    leaderboard_csv,
    leaderboard_markdown,
    measurements_csv,
)
from obsv.metrics.checks import builtin_names
from obsv.metrics.runner import measure_run, submit_human_score
from obsv.runtime.executor import execute_run
from obsv.runtime.openrouter import OpenRouterAdapter
from obsv.scoring.aggregate import build_leaderboard, register_profile

console = Console()
err = Console(stderr=True)

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Observatorio local de modelos de IA - motor de benchmarks proprios.",
)
suite_app = typer.Typer(no_args_is_help=True, help="Suites declaradas em YAML.")
identity_app = typer.Typer(no_args_is_help=True, help="Identidade canonica e aliases por fonte.")
snapshot_app = typer.Typer(no_args_is_help=True, help="Fotografias do mercado e o que mudou.")
catalog_app = typer.Typer(no_args_is_help=True, help="Catalogo do gateway (precos, contexto).")
review_app = typer.Typer(no_args_is_help=True, help="Fila de revisao humana.")
db_app = typer.Typer(no_args_is_help=True, help="Banco e migrations.")
app.add_typer(suite_app, name="suite")
app.add_typer(identity_app, name="identity")
app.add_typer(snapshot_app, name="snapshot")
app.add_typer(catalog_app, name="catalog")
app.add_typer(review_app, name="review")
app.add_typer(db_app, name="db")


def _fail(message: str) -> None:
    err.print(f"[bold red]erro[/] {message}")
    raise typer.Exit(code=1)


def _suite_path_for_run(session, run_id: int, override: Path | None) -> Path:
    if override:
        return override
    run = session.get(Run, run_id)
    if run is None:
        _fail(f"run {run_id} nao encontrada")
    path = Path(run.suite_version.spec_path)
    if not path.exists():
        _fail(
            f"a suite registrada para a run {run_id} nao esta em {path}. "
            "Passe --suite apontando para o arquivo."
        )
    return path


# ------------------------------------------------------------------ setup


@app.command()
def version() -> None:
    """Mostra a versao."""
    console.print(f"obsv {__version__}")


def _alembic_config():
    from alembic.config import Config

    settings = get_settings()
    cfg = Config(str(settings.root / "alembic.ini"))
    cfg.set_main_option("script_location", str(settings.root / "migrations"))
    cfg.set_main_option("sqlalchemy.url", settings.db_url)
    return cfg


@app.command()
def init() -> None:
    """Cria diretorios de dados e aplica as migrations."""
    from alembic import command
    from alembic.runtime.migration import MigrationContext
    from sqlalchemy import inspect

    settings = get_settings()
    settings.ensure_dirs()
    engine = get_engine(settings)

    inspetor = inspect(engine)
    tabelas = set(inspetor.get_table_names())
    with engine.connect() as conexao:
        versao = MigrationContext.configure(conexao).get_current_revision()

    if tabelas and versao is None:
        # Banco criado antes do controle de versao (ou por um fallback antigo).
        # Carimbar e explicito de proposito: recriar apagaria dado, e seguir sem
        # versao faria a proxima migration falhar sem explicar por que.
        console.print(
            "[yellow]aviso[/] o banco tem tabelas mas nenhuma revisao registrada. "
            "Carimbando em head; se o schema for antigo, rode "
            "[bold]obsv db upgrade[/] depois e confira o resultado."
        )
        command.stamp(_alembic_config(), "head")
    else:
        try:
            command.upgrade(_alembic_config(), "head")
        except Exception as exc:  # noqa: BLE001
            if tabelas:
                # Falhar aqui e melhor do que criar schema por fora: um banco
                # sem versao quebra a proxima migration sem dizer o motivo.
                _fail(f"as migrations falharam e o banco NAO esta vazio: {exc}")
            console.print(f"[yellow]alembic indisponivel ({exc}); criando schema direto[/]")
            create_all(engine)

    console.print(f"[green]ok[/] banco em {settings.db_url}")
    console.print(f"[green]ok[/] dados em {settings.data_dir}")
    for warning in settings.warnings():
        console.print(f"[yellow]aviso[/] {warning}")


@db_app.command("upgrade")
def db_upgrade(revision: Annotated[str, typer.Argument()] = "head") -> None:
    """Aplica migrations ate a revisao indicada."""
    from alembic import command

    get_settings().ensure_dirs()
    command.upgrade(_alembic_config(), revision)
    console.print(f"[green]ok[/] banco em {revision}")


@db_app.command("downgrade")
def db_downgrade(revision: Annotated[str, typer.Argument()]) -> None:
    """Reverte migrations ate a revisao indicada."""
    from alembic import command

    command.downgrade(_alembic_config(), revision)
    console.print(f"[green]ok[/] banco em {revision}")


@db_app.command("current")
def db_current() -> None:
    """Mostra a revisao aplicada."""
    from alembic import command

    command.current(_alembic_config(), verbose=True)


@app.command()
def checks() -> None:
    """Lista os checadores deterministicos disponiveis."""
    console.print(Panel("\n".join(builtin_names()), title="checks embutidos"))
    console.print(
        "Alem destes, use [bold]python:modulo.funcao[/] para um check seu, "
        "resolvido a partir da pasta da suite."
    )


# ------------------------------------------------------------------ suite


@suite_app.command("validate")
def suite_validate(
    path: Annotated[Path, typer.Argument(help="pasta da suite ou suite.yaml")],
) -> None:
    """Valida a suite sem tocar no banco nem gastar nada."""
    try:
        loaded = load_suite(path)
    except ObsvError as exc:
        _fail(str(exc))

    table = Table(title=f"{loaded.spec.name} ({loaded.spec.suite} v{loaded.spec.version})")
    table.add_column("metrica")
    table.add_column("tipo")
    table.add_column("escala")
    table.add_column("melhor")
    for metric in loaded.spec.metrics:
        scale = getattr(metric, "scale", None)
        table.add_row(
            metric.key,
            metric.type,
            f"{scale.min}..{scale.max}" if scale else "-",
            "maior" if metric.higher_is_better else "menor",
        )
    console.print(table)
    console.print(f"casos: [bold]{len(loaded.cases)}[/]")
    console.print(f"arquivos no manifesto: [bold]{len(loaded.manifest)}[/]")
    console.print(f"sha256 da metodologia: [dim]{loaded.spec_sha256}[/]")


@suite_app.command("list")
def suite_list(
    directory: Annotated[Path, typer.Argument()] = Path("benchmarks"),
) -> None:
    """Lista suites encontradas no disco e versoes ja registradas."""
    table = Table(title=f"suites em {directory}")
    table.add_column("slug")
    table.add_column("versao (disco)")
    table.add_column("casos")
    table.add_column("registrada?")

    engine = get_engine()
    with session_scope(engine) as session:
        for spec_file in sorted(directory.glob("*/suite.yaml")):
            try:
                loaded = load_suite(spec_file)
            except ObsvError as exc:
                table.add_row(spec_file.parent.name, "[red]invalida[/]", "-", str(exc)[:40])
                continue
            registered = session.scalar(
                select(SuiteVersion).where(
                    SuiteVersion.suite_slug == loaded.spec.suite,
                    SuiteVersion.spec_sha256 == loaded.spec_sha256,
                )
            )
            table.add_row(
                loaded.spec.suite,
                str(loaded.spec.version),
                str(len(loaded.cases)),
                f"sim (id {registered.id})" if registered else "nao",
            )
    console.print(table)


# ---------------------------------------------------------------- catalogo


@catalog_app.command("sync")
def catalog_sync(
    only: Annotated[list[str] | None, typer.Option("--only", help="slug especifico")] = None,
) -> None:
    """Atalho para `obsv collect openrouter`."""
    collect_cmd(source="openrouter", only=only)


@catalog_app.command("list")
def catalog_list(
    source: Annotated[str | None, typer.Option("--source")] = None,
    search: Annotated[str | None, typer.Option("--search", "-s")] = None,
    limit: Annotated[int, typer.Option("--limit", "-n")] = 30,
) -> None:
    """Lista a fotografia mais recente do catalogo."""
    from obsv.catalog.queries import latest_catalog

    engine = get_engine()
    with session_scope(engine) as session:
        rows = latest_catalog(session, source=source, search=search)
        table = Table(title=f"catalogo ({len(rows)} modelos)")
        table.add_column("fonte")
        table.add_column("modelo")
        table.add_column("contexto", justify="right")
        table.add_column("entrada $/M", justify="right")
        table.add_column("saida $/M", justify="right")
        table.add_column("modalidades")
        for row in rows[:limit]:
            modal = row.modalities_json or {}
            table.add_row(
                row.source,
                row.model_slug,
                f"{row.context_length:,}" if row.context_length else "-",
                f"{row.price_prompt_usd * 1e6:.2f}" if row.price_prompt_usd else "-",
                f"{row.price_completion_usd * 1e6:.2f}" if row.price_completion_usd else "-",
                ",".join(modal.get("output") or []) or "-",
            )
        console.print(table)
        if len(rows) > limit:
            console.print(f"[dim]... e mais {len(rows) - limit}. Use --limit.[/]")


@catalog_app.command("prices")
def catalog_prices(
    only: Annotated[list[str] | None, typer.Option("--only")] = None,
) -> None:
    """Diff de preco entre as duas fotografias mais recentes."""
    engine = get_engine()
    with session_scope(engine) as session:
        changes = price_changes(session, only_slugs=only)
    if not changes:
        console.print("nenhuma mudanca de preco entre as duas ultimas fotografias.")
        return
    table = Table(title="mudancas de preco")
    table.add_column("modelo")
    table.add_column("campo")
    table.add_column("antes", justify="right")
    table.add_column("depois", justify="right")
    table.add_column("%", justify="right")
    for change in changes:
        pct = change.pct
        color = "red" if pct and pct > 0 else "green"
        table.add_row(
            change.model_slug,
            change.field.replace("price_", "").replace("_usd", ""),
            f"{change.old_value}",
            f"{change.new_value}",
            f"[{color}]{pct:+.1f}%[/]" if pct is not None else "-",
        )
    console.print(table)


# -------------------------------------------------------------------- plan


@app.command("plan")
def plan_cmd(
    suite: Annotated[Path, typer.Argument(help="pasta da suite ou suite.yaml")],
    targets: Annotated[Path, typer.Option("--targets", "-t", help="YAML de alvos")],
    repeats: Annotated[int | None, typer.Option("--repeats", "-r")] = None,
    budget: Annotated[float | None, typer.Option("--budget", help="teto em USD")] = None,
    target: Annotated[list[str] | None, typer.Option("--target", help="filtra alvo")] = None,
    tag: Annotated[list[str] | None, typer.Option("--tag", help="filtra casos por tag")] = None,
    notes: Annotated[str | None, typer.Option("--notes")] = None,
) -> None:
    """Compila a suite numa matriz de execucao (sem executar nada)."""
    settings = get_settings()
    engine = get_engine(settings)
    try:
        loaded = load_suite(suite)
        loaded_targets = load_targets(targets)
    except ObsvError as exc:
        _fail(str(exc))

    with session_scope(engine) as session:
        try:
            result = plan_run(
                session,
                loaded,
                loaded_targets,
                repeats=repeats,
                budget_usd=budget,
                notes=notes,
                only_targets=target,
                only_tags=tag,
            )
        except (ObsvError, ValueError) as exc:
            _fail(str(exc))

    table = Table(title=f"run {result.run_id} - {result.suite_slug} v{result.suite_version}")
    table.add_column("alvo")
    table.add_column("modelo")
    table.add_column("config_hash")
    table.add_column("attempts", justify="right")
    table.add_column("custo estimado", justify="right")
    for plan in result.targets:
        table.add_row(
            plan.label,
            plan.model,
            plan.config_hash[:12],
            str(plan.attempts),
            f"${plan.estimated_cost_usd:.4f}" if plan.pricing_known else "[yellow]?[/]",
        )
    console.print(table)
    console.print(
        f"{result.cases} casos x {result.repeats} repeticoes x {len(result.targets)} alvos "
        f"= [bold]{result.attempts}[/] execucoes"
    )
    if result.estimated_cost_usd is not None:
        console.print(f"custo estimado total: [bold]${result.estimated_cost_usd:.4f}[/]")
    for warning in result.warnings:
        console.print(f"[yellow]aviso[/] {warning}")
    console.print(f"\nproximo passo: [bold]obsv run {result.run_id}[/]")


# --------------------------------------------------------------------- run


@app.command("run")
def run_cmd(
    run_id: Annotated[int, typer.Argument()],
    concurrency: Annotated[int | None, typer.Option("--concurrency", "-c")] = None,
    budget: Annotated[float | None, typer.Option("--budget", help="teto em USD")] = None,
) -> None:
    """Executa os attempts pendentes da run (seguro repetir)."""
    settings = get_settings()
    if not settings.candidate_api_key:
        _fail("OPENROUTER_API_KEY nao definida no .env")

    adapter = OpenRouterAdapter(
        settings.candidate_api_key,
        base_url=settings.base_url,
        timeout=settings.http_timeout,
        referer=settings.referer,
        app_title=settings.app_title,
    )

    total = 0
    engine = get_engine(settings)
    with session_scope(engine) as session:
        total = session.scalar(
            select(func.count(Attempt.id)).where(
                Attempt.run_id == run_id, Attempt.status == "pending"
            )
        )
    if not total:
        console.print("nada pendente nesta run.")
        return

    console.print(f"executando {total} attempts pendentes...")

    async def _go():
        try:
            return await execute_run(
                run_id,
                adapter,
                engine=engine,
                settings=settings,
                concurrency=concurrency,
                budget_usd=budget,
                on_progress=lambda label, rep: console.print(
                    f"  [dim]{rep.executed}/{total}[/] {label} [dim](${rep.cost_usd:.4f})[/]"
                ),
            )
        finally:
            await adapter.aclose()

    try:
        report = asyncio.run(_go())
    except ObsvError as exc:
        _fail(str(exc))

    color = {"completed": "green", "partial": "yellow", "failed": "red"}.get(report.status, "white")
    console.print(
        f"[{color}]{report.status}[/] - {report.succeeded} ok, {report.failed} erro, "
        f"custo real ${report.cost_usd:.4f}"
    )
    if report.skipped_budget:
        console.print(
            f"[yellow]{report.skipped_budget} attempts ficaram pendentes[/] "
            "(orcamento atingido). Rode de novo com --budget maior para continuar."
        )
    for message in report.errors[:10]:
        console.print(f"  [red]x[/] {message}")


# ----------------------------------------------------------------- measure


@app.command("measure")
def measure_cmd(
    run_id: Annotated[int, typer.Argument()],
    suite: Annotated[Path | None, typer.Option("--suite")] = None,
    metric: Annotated[list[str] | None, typer.Option("--metric", "-m")] = None,
    force: Annotated[
        bool, typer.Option("--force", help="cria batch novo mesmo se ja medido")
    ] = False,
    concurrency: Annotated[int | None, typer.Option("--concurrency", "-c")] = None,
) -> None:
    """Mede os attempts. Nao chama os modelos candidatos - so o juiz, se houver."""
    settings = get_settings()
    engine = get_engine(settings)
    with session_scope(engine) as session:
        suite_path = _suite_path_for_run(session, run_id, suite)

    try:
        loaded = load_suite(suite_path)
    except ObsvError as exc:
        _fail(str(exc))

    async def _go():
        agent = None
        try:
            agent = build_agent(settings)
        except AgentUnavailable:
            agent = None
        try:
            return await measure_run(
                run_id,
                loaded,
                engine=engine,
                settings=settings,
                metric_keys=metric,
                agent=agent,
                force=force,
                concurrency=concurrency,
                on_progress=lambda msg: console.print(f"  [dim]{msg}[/]"),
            )
        finally:
            if agent is not None:
                await agent.aclose()

    try:
        report = asyncio.run(_go())
    except ObsvError as exc:
        _fail(str(exc))

    console.print(
        f"[green]ok[/] {report.measured} medicoes gravadas (custo do juiz: ${report.cost_usd:.4f})"
    )
    if report.batches:
        console.print(f"batches: [dim]{report.batches}[/]")
    if report.human_tasks_created:
        console.print(
            f"[cyan]{report.human_tasks_created} itens na fila de revisao humana[/] - "
            f"rode `obsv review next {run_id}`"
        )
    for message in report.skipped:
        console.print(f"[yellow]pulado[/] {message}")
    for message in report.errors[:10]:
        console.print(f"  [red]x[/] {message}")


# ------------------------------------------------------------------ review


@review_app.command("list")
def review_list(run_id: Annotated[int, typer.Argument()]) -> None:
    """Mostra o tamanho da fila de revisao humana."""
    engine = get_engine()
    with session_scope(engine) as session:
        rows = session.execute(
            select(HumanReviewTask.metric_key, HumanReviewTask.status, func.count())
            .where(HumanReviewTask.run_id == run_id)
            .group_by(HumanReviewTask.metric_key, HumanReviewTask.status)
        ).all()
    if not rows:
        console.print("fila vazia.")
        return
    table = Table(title=f"fila de revisao - run {run_id}")
    table.add_column("metrica")
    table.add_column("status")
    table.add_column("qtd", justify="right")
    for metric_key, status, count in rows:
        table.add_row(metric_key, status, str(count))
    console.print(table)


@review_app.command("next")
def review_next(
    run_id: Annotated[int, typer.Argument()],
    suite: Annotated[Path | None, typer.Option("--suite")] = None,
    limit: Annotated[int, typer.Option("--limit", "-n")] = 1,
    reviewer: Annotated[str, typer.Option("--reviewer")] = "local",
) -> None:
    """Avalia as proximas respostas da fila - as cegas."""
    engine = get_engine()
    with session_scope(engine) as session:
        suite_path = _suite_path_for_run(session, run_id, suite)
    try:
        loaded = load_suite(suite_path)
    except ObsvError as exc:
        _fail(str(exc))

    with session_scope(engine) as session:
        tasks = list(
            session.scalars(
                select(HumanReviewTask)
                .where(HumanReviewTask.run_id == run_id, HumanReviewTask.status == "pending")
                .order_by(HumanReviewTask.id)
                .limit(limit)
            )
        )
        if not tasks:
            console.print("nada pendente na fila.")
            return

        for task in tasks:
            attempt = task.attempt
            metric = loaded.metric(task.metric_key)
            scale = getattr(metric, "scale", None)
            rubric = loaded.rubrics.get(task.metric_key, "")

            # O nome do modelo NAO aparece: avaliacao as cegas e o ponto todo.
            console.print(
                Panel(
                    attempt.case_version.payload_json.get("prompt")
                    or str(attempt.case_version.payload_json.get("messages")),
                    title=f"caso: {attempt.case_version.case_key}",
                )
            )
            console.print(Panel(attempt.response_text or "", title="resposta (autor oculto)"))
            if rubric:
                console.print(Panel(rubric.strip()[:1500], title=f"rubrica: {task.metric_key}"))

            raw = typer.prompt(
                f"nota para {task.metric_key} [{scale.min}..{scale.max}] (ou 'skip')"
            )
            if raw.strip().lower() in {"skip", "s", ""}:
                task.status = "skipped"
                continue
            try:
                score = float(raw.replace(",", "."))
            except ValueError:
                console.print("[yellow]nota invalida, pulando[/]")
                continue
            justification = typer.prompt("justificativa (opcional)", default="")
            try:
                submit_human_score(
                    session,
                    loaded,
                    task.id,
                    score=score,
                    justification=justification or None,
                    reviewer=reviewer,
                )
            except ObsvError as exc:
                console.print(f"[red]{exc}[/]")
                continue
            console.print("[green]gravado[/]")


@review_app.command("score")
def review_score(
    task_id: Annotated[int, typer.Argument()],
    score: Annotated[float, typer.Option("--score", "-s")],
    justification: Annotated[str | None, typer.Option("--justification", "-j")] = None,
    suite: Annotated[Path | None, typer.Option("--suite")] = None,
    reviewer: Annotated[str, typer.Option("--reviewer")] = "local",
) -> None:
    """Grava uma nota humana direto pelo id da tarefa."""
    engine = get_engine()
    with session_scope(engine) as session:
        task = session.get(HumanReviewTask, task_id)
        if task is None:
            _fail(f"tarefa {task_id} nao encontrada")
        suite_path = _suite_path_for_run(session, task.run_id, suite)

    try:
        loaded = load_suite(suite_path)
    except ObsvError as exc:
        _fail(str(exc))

    with session_scope(engine) as session:
        try:
            submit_human_score(
                session,
                loaded,
                task_id,
                score=score,
                justification=justification,
                reviewer=reviewer,
            )
        except ObsvError as exc:
            _fail(str(exc))
    console.print("[green]ok[/] nota gravada")


# ------------------------------------------------------------------- score


@app.command("score")
def score_cmd(
    run_id: Annotated[int, typer.Argument()],
    profile: Annotated[Path | None, typer.Option("--profile", "-p")] = None,
    suite: Annotated[Path | None, typer.Option("--suite")] = None,
) -> None:
    """Monta o leaderboard da run sob um perfil de pesos."""
    engine = get_engine()
    loaded_profile = None
    if profile:
        try:
            loaded_profile = load_profile(profile)
        except ObsvError as exc:
            _fail(str(exc))

    with session_scope(engine) as session:
        if loaded_profile:
            try:
                register_profile(session, loaded_profile)
            except ValueError as exc:
                _fail(str(exc))
        try:
            board = build_leaderboard(session, run_id, profile=loaded_profile)
        except ValueError as exc:
            _fail(str(exc))

        metric_keys = sorted({k for e in board.entries for k in e.metrics})
        title = f"run {run_id} - {board.suite_slug} v{board.suite_version}"
        if board.profile_slug:
            title += f" | perfil {board.profile_slug} v{board.profile_version}"

        table = Table(title=title)
        table.add_column("#", justify="right")
        table.add_column("alvo")
        table.add_column("modelo")
        table.add_column("score", justify="right")
        table.add_column("cob.", justify="right")
        table.add_column("custo medio", justify="right")
        table.add_column("latencia", justify="right")
        table.add_column("Pareto", justify="center")
        for i, entry in enumerate(board.entries, start=1):
            table.add_row(
                str(i),
                entry.label,
                entry.model_slug,
                f"{entry.composite:.3f}" if entry.composite is not None else "-",
                "-" if entry.coverage is None else f"{entry.coverage:.0%}",
                f"${entry.cost_usd_mean:.5f}" if entry.cost_usd_mean is not None else "-",
                f"{entry.latency_ms_mean / 1000:.1f}s" if entry.latency_ms_mean else "-",
                "[green]*[/]" if entry.pareto else "",
            )
        console.print(table)

        # O total nunca aparece sozinho: as dimensoes vem logo abaixo, com o
        # desvio entre repeticoes, que e o que revela resposta instavel.
        dims = Table(title="dimensoes (media | desvio entre repeticoes)")
        dims.add_column("metrica")
        for entry in board.entries:
            dims.add_column(entry.label, justify="right")
        for key in metric_keys:
            row = [key]
            for entry in board.entries:
                summary = entry.metrics.get(key)
                if summary is None or summary.mean is None:
                    row.append("[dim]sem dado[/]")
                    continue
                cell = f"{summary.mean:.3f}"
                if summary.repeat_stdev:
                    cell += f" [dim]±{summary.repeat_stdev:.2f}[/]"
                row.append(cell)
            dims.add_row(*row)
        console.print(dims)

        if not board.profile_slug:
            console.print(
                "[yellow]sem perfil[/]: nenhuma ordenacao por qualidade foi aplicada. "
                "Use --profile para ranquear."
            )
        console.print("[dim]* = fronteira de Pareto (custo medio x score)[/]")
        for warning in board.warnings:
            console.print(f"[yellow]aviso[/] {warning}")


# ------------------------------------------------------------------ export


@app.command("export")
def export_cmd(
    run_id: Annotated[int, typer.Argument()],
    fmt: Annotated[str, typer.Option("--format", "-f", help="md|csv|attempts|measurements")] = "md",
    profile: Annotated[Path | None, typer.Option("--profile", "-p")] = None,
    out: Annotated[Path | None, typer.Option("--out", "-o")] = None,
) -> None:
    """Exporta leaderboard, attempts ou medicoes."""
    engine = get_engine()
    settings = get_settings()
    loaded_profile = load_profile(profile) if profile else None

    with session_scope(engine) as session:
        if fmt in {"md", "csv"}:
            board = build_leaderboard(session, run_id, profile=loaded_profile)
            content = leaderboard_markdown(board) if fmt == "md" else leaderboard_csv(board)
            suffix = "md" if fmt == "md" else "csv"
            name = f"run-{run_id}-leaderboard.{suffix}"
        elif fmt == "attempts":
            content = attempts_csv(session, run_id)
            name = f"run-{run_id}-attempts.csv"
        elif fmt == "measurements":
            content = measurements_csv(session, run_id)
            name = f"run-{run_id}-measurements.csv"
        else:
            _fail(f"formato desconhecido: {fmt}")

    if out is None:
        settings.ensure_dirs()
        out = settings.exports_dir / name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding="utf-8")
    console.print(f"[green]ok[/] {out}")


# -------------------------------------------------------------------- runs


@app.command("runs")
def runs_cmd(limit: Annotated[int, typer.Option("--limit", "-n")] = 20) -> None:
    """Lista as execucoes."""
    engine = get_engine()
    with session_scope(engine) as session:
        rows = list(session.scalars(select(Run).order_by(Run.id.desc()).limit(limit)))
        table = Table(title="execucoes")
        table.add_column("id", justify="right")
        table.add_column("suite")
        table.add_column("status")
        table.add_column("attempts ok/total", justify="right")
        table.add_column("custo", justify="right")
        table.add_column("medido?")
        table.add_column("criada em")
        for run in rows:
            total = session.scalar(select(func.count(Attempt.id)).where(Attempt.run_id == run.id))
            ok = session.scalar(
                select(func.count(Attempt.id)).where(
                    Attempt.run_id == run.id, Attempt.status == "ok"
                )
            )
            cost = session.scalar(
                select(func.sum(Attempt.cost_usd)).where(Attempt.run_id == run.id)
            )
            batches = session.scalar(
                select(func.count(MeasurementBatch.id)).where(MeasurementBatch.run_id == run.id)
            )
            table.add_row(
                str(run.id),
                f"{run.suite_version.suite_slug} v{run.suite_version.version}",
                run.status,
                f"{ok}/{total}",
                f"${cost:.4f}" if cost else "-",
                f"{batches} batches" if batches else "nao",
                run.created_at[:19],
            )
        console.print(table)


@catalog_app.command("policy")
def catalog_policy_cmd(
    mostrar: Annotated[str, typer.Option("--mostrar", help="fora | dentro | todos")] = "fora",
    limit: Annotated[int, typer.Option("--limit", "-n")] = 25,
) -> None:
    """Mostra o que a politica deixa entrar - e por que cada modelo ficou de fora."""
    from obsv.catalog.policy import DEFAULT_POLICY_PATH, avaliar, load_policy_optional
    from obsv.catalog.queries import latest_catalog
    from obsv.db.models import CatalogPin

    settings = get_settings()
    try:
        policy = load_policy_optional(settings.root)
    except ObsvError as exc:
        _fail(str(exc))

    if policy is None:
        console.print(f"[yellow]sem {DEFAULT_POLICY_PATH}[/] - todos os modelos coletados entram.")
        return

    console.print(
        f"[bold]{DEFAULT_POLICY_PATH}[/] v{policy.version} · "
        f"{len(policy.incluir)} regra(s) de incluir · {len(policy.excluir)} de excluir · "
        f"{len(policy.monitorados)} monitorado(s)"
    )
    if policy.descricao:
        console.print(f"[dim]{policy.descricao}[/]")

    engine = get_engine(settings)
    with session_scope(engine) as session:
        pins = {
            (pin.source, pin.model_slug): pin.state for pin in session.scalars(select(CatalogPin))
        }
        linhas = []
        dentro = 0
        for row in latest_catalog(session):
            decisao = avaliar(row, policy, pins.get((row.source, row.model_slug)))
            dentro += int(decisao.incluido)
            linhas.append((row, decisao))

    console.print(f"\n[bold]{dentro}[/] de {len(linhas)} modelos entram\n")

    if mostrar == "dentro":
        selecao = [x for x in linhas if x[1].incluido]
    elif mostrar == "todos":
        selecao = linhas
    else:
        selecao = [x for x in linhas if not x[1].incluido]

    if not selecao:
        console.print("[dim]nada a listar com esse filtro.[/]")
        return

    table = Table(title=f"modelos ({mostrar})")
    table.add_column("entra?")
    table.add_column("modelo")
    table.add_column("origem")
    table.add_column("motivo")
    for row, decisao in selecao[:limit]:
        table.add_row(
            "[green]sim[/]" if decisao.incluido else "[red]nao[/]",
            row.model_slug,
            decisao.origem,
            decisao.motivo,
        )
    console.print(table)
    if len(selecao) > limit:
        console.print(f"[dim]... e mais {len(selecao) - limit}. Use --limit.[/]")


# -------------------------------------------------------------- identidade


@identity_app.command("backfill")
def identity_backfill() -> None:
    """Propoe identidade para tudo que ja foi coletado. Seguro repetir."""
    from obsv.identity import backfill

    engine = get_engine()
    with session_scope(engine) as session:
        rel = backfill(session)

    console.print(
        f"[green]ok[/] {rel.entidades} entidades de fonte · "
        f"{rel.aliases_novos} aliases novos ({rel.aliases_existentes} ja existiam)"
    )
    console.print(
        f"     {rel.releases} releases canonicos · [green]{rel.aprovados} aprovados[/] · "
        f"[yellow]{rel.pendentes} na fila[/]"
    )
    console.print(
        f"     vinculado: {rel.catalogo_vinculado} linhas de catalogo, "
        f"{rel.observacoes_vinculadas} observacoes, {rel.configuracoes_vinculadas} configuracoes"
    )
    for aviso in rel.avisos:
        console.print(f"     [yellow]aviso[/] {aviso}")
    if rel.pendentes:
        console.print("\nresolva a fila: [bold]obsv identity review[/]")


@identity_app.command("list")
def identity_list(
    search: Annotated[str | None, typer.Option("--search", "-s")] = None,
    limit: Annotated[int, typer.Option("--limit", "-n")] = 30,
) -> None:
    """Modelos canonicos. A busca cobre o nome de QUALQUER fonte."""
    from obsv.identity.queries import lista_modelos

    engine = get_engine()
    with session_scope(engine) as session:
        modelos = lista_modelos(session, search=search, limit=limit)

    table = Table(title=f"modelos canonicos ({len(modelos)})")
    table.add_column("chave canonica")
    table.add_column("nome")
    table.add_column("aliases", justify="right")
    table.add_column("fontes")
    table.add_column("entrada $/M", justify="right")
    for modelo in modelos:
        table.add_row(
            modelo.canonical_key,
            modelo.display_name,
            str(modelo.aliases),
            ",".join(modelo.fontes) or "-",
            f"{modelo.price_prompt_usd * 1e6:.2f}" if modelo.price_prompt_usd else "-",
        )
    console.print(table)


@identity_app.command("show")
def identity_show(chave: Annotated[str, typer.Argument(help="chave canonica ou id")]) -> None:
    """Perfil de um modelo: aliases, catalogo, externos e execucoes proprias."""
    from obsv.db.models import ModelRelease
    from obsv.identity.queries import perfil_do_modelo

    engine = get_engine()
    with session_scope(engine) as session:
        release_id = None
        if chave.isdigit():
            release_id = int(chave)
        else:
            row = session.scalar(select(ModelRelease).where(ModelRelease.canonical_key == chave))
            release_id = row.id if row else None
        perfil = perfil_do_modelo(session, release_id) if release_id else None

    if perfil is None:
        _fail(f"modelo {chave!r} nao encontrado. Veja: obsv identity list --search")

    console.print(
        Panel(
            f"[bold]{perfil['display_name']}[/]\n"
            f"chave: {perfil['canonical_key']}\n"
            f"fabricante: {perfil['creator_nome']} · familia: {perfil['family_nome']}\n"
            f"contexto: {perfil['context_length'] or '-'} · criado por: {perfil['criado_por']}",
            title="identidade",
        )
    )

    aliases = Table(title=f"aliases ({len(perfil['aliases'])})")
    aliases.add_column("fonte")
    aliases.add_column("nome na fonte")
    aliases.add_column("metodo")
    aliases.add_column("conf.", justify="right")
    aliases.add_column("fora da identidade")
    for alias in perfil["aliases"]:
        aliases.add_row(
            alias["fonte"],
            alias["alias"] + (" [yellow](temporal)[/]" if alias["temporal"] else ""),
            alias["metodo"] or "-",
            f"{alias['confianca']:.2f}" if alias["confianca"] else "-",
            ", ".join(f"{k}={v}" for k, v in (alias["fora_da_identidade"] or {}).items()) or "-",
        )
    console.print(aliases)

    if perfil["externos"]:
        ext = Table(title="benchmarks externos")
        ext.add_column("benchmark")
        ext.add_column("metrica")
        ext.add_column("valor", justify="right")
        ext.add_column("esforco")
        ext.add_column("artefato")
        for linha in perfil["externos"][:15]:
            ext.add_row(
                linha["benchmark"],
                linha["metrica"],
                f"{linha['valor']:.4f}",
                linha["esforco"] or "-",
                linha["artefato_sha256"][:12],
            )
        console.print(ext)

    if perfil["proprios"]:
        own = Table(title="execucoes proprias")
        own.add_column("run")
        own.add_column("suite")
        own.add_column("alvo")
        own.add_column("config_hash")
        for linha in perfil["proprios"]:
            own.add_row(
                str(linha["run_id"]),
                f"{linha['suite']} v{linha['suite_version']}",
                linha["alvo"],
                linha["config_hash"][:12],
            )
        console.print(own)


@identity_app.command("review")
def identity_review(
    limit: Annotated[int, typer.Option("--limit", "-n")] = 10,
    aprovar: Annotated[int | None, typer.Option("--aprovar", help="id do alias")] = None,
    rejeitar: Annotated[int | None, typer.Option("--rejeitar", help="id do alias")] = None,
    release: Annotated[
        int | None, typer.Option("--release", help="id do release escolhido")
    ] = None,
    reviewer: Annotated[str, typer.Option("--reviewer")] = "local",
) -> None:
    """Fila de identidade ambigua. Sem argumento, so lista."""
    from obsv.identity import apply_decision
    from obsv.identity.queries import contagem_da_fila, fila_de_revisao

    engine = get_engine()
    if aprovar or rejeitar:
        with session_scope(engine) as session:
            try:
                alias = apply_decision(
                    session,
                    aprovar or rejeitar,
                    decisao="aprovar" if aprovar else "rejeitar",
                    release_id=release,
                    reviewer=reviewer,
                )
            except ObsvError as exc:
                _fail(str(exc))
            console.print(f"[green]ok[/] alias {alias.alias_text!r} -> {alias.review_status}")
        return

    with session_scope(engine) as session:
        contagem = contagem_da_fila(session)
        itens = fila_de_revisao(session, limit=limit)

    console.print(
        " · ".join(f"{status}: [bold]{total}[/]" for status, total in sorted(contagem.items()))
        or "nada na fila"
    )
    for item in itens:
        titulo = f"[bold]{item['alias']}[/]  [dim]({item['fonte']})[/]"
        if item["temporal"]:
            titulo += "  [yellow]alias temporal[/]"
        linhas = [titulo, f"[dim]{item['motivo'] or ''}[/]", ""]
        if item["fora_da_identidade"]:
            fora = ", ".join(f"{k}={v}" for k, v in item["fora_da_identidade"].items())
            linhas.append(f"fora da identidade: [cyan]{fora}[/]")
        for cand in item["candidatos"]:
            linhas.append(
                f"  release [bold]{cand['release_id']}[/] · {cand['chave']} "
                f"· conf {cand['confianca']:.2f} · {cand['metodo']}"
            )
            linhas.append(f"    [dim]{cand['justificativa']}[/]")
        linhas.append(f"\n[dim]obsv identity review --aprovar {item['alias_id']} --release <id>[/]")
        console.print(Panel("\n".join(linhas), title=f"alias {item['alias_id']}"))


@catalog_app.command("prices-backfill")
def catalog_prices_backfill() -> None:
    """Converte o preco ja coletado em componentes com unidade declarada."""
    from obsv.pricing import backfill_precos

    with session_scope(get_engine()) as session:
        rel = backfill_precos(session)
    console.print(
        f"[green]ok[/] {rel.leituras} leituras de preco · {rel.componentes} componentes · "
        f"{rel.sem_preco} linhas sem preco publicado"
    )


@app.command("leaderboard")
def leaderboard_cmd(
    slug: Annotated[str | None, typer.Argument(help="slug do leaderboard")] = None,
    limit: Annotated[int, typer.Option("--limit", "-n")] = 15,
) -> None:
    """Leaderboards declarados em `leaderboards/*.yaml`."""
    from obsv.leaderboards import carrega_definicoes, monta

    settings = get_settings()
    try:
        definicoes = {d.leaderboard: d for d in carrega_definicoes(settings.root)}
    except ObsvError as exc:
        _fail(str(exc))

    if slug is None:
        table = Table(title="leaderboards")
        table.add_column("slug")
        table.add_column("nome")
        table.add_column("categoria")
        table.add_column("origem")
        for d in definicoes.values():
            table.add_row(d.leaderboard, d.name, d.categoria, d.origem)
        console.print(table)
        console.print("\n[dim]detalhe: obsv leaderboard <slug>[/]")
        return

    spec = definicoes.get(slug)
    if spec is None:
        _fail(f"leaderboard {slug!r} nao existe. Conhecidos: {', '.join(sorted(definicoes))}")

    with session_scope(get_engine(settings)) as session:
        resultado = monta(session, spec)

    table = Table(title=f"{resultado.nome} (v{resultado.versao} · {resultado.origem})")
    table.add_column("#", justify="right")
    table.add_column("modelo")
    table.add_column("config")
    table.add_column(resultado.unidade or "valor", justify="right")
    table.add_column(resultado.custo_unidade or "custo", justify="right")
    table.add_column("Pareto", justify="center")
    table.add_column("procedencia")
    for linha in resultado.linhas[:limit]:
        table.add_row(
            str(linha.posicao),
            linha.nome[:34],
            (linha.configuracao or "-")[:12],
            f"{linha.valor:,.4g}",
            f"{linha.custo:.4g}" if linha.custo is not None else "-",
            "[green]*[/]" if linha.pareto else "",
            linha.procedencia.get("fonte", "-"),
        )
    console.print(table)
    if resultado.atribuicao:
        console.print(f"[dim]{resultado.atribuicao}[/]")
    for aviso in resultado.avisos:
        console.print(f"[yellow]aviso[/] {aviso}")


# ------------------------------------------------------------ fotografia


@snapshot_app.command("create")
def snapshot_create_cmd(
    only: Annotated[
        list[str] | None, typer.Option("--only", help="coletar so estas fontes")
    ] = None,
    endpoints_limit: Annotated[int, typer.Option("--endpoints-limit")] = 25,
) -> None:
    """ATUALIZAR FOTOGRAFIA: coleta tudo, compara com a anterior e publica."""
    from obsv.snapshot import run_snapshot

    settings = get_settings()

    def _progresso(fonte: str, mensagem: str) -> None:
        console.print(f"  [dim]{fonte}[/] {mensagem}")

    relatorio = asyncio.run(
        run_snapshot(
            get_engine(settings),
            settings=settings,
            only=only,
            initiated_by="cli",
            endpoints_limit=endpoints_limit,
            on_progress=_progresso,
        )
    )

    cor = {"completed": "green", "partial": "yellow", "failed": "red"}.get(
        relatorio.status, "white"
    )
    console.print(
        f"\n[{cor}]{relatorio.status}[/] fotografia [bold]{relatorio.snapshot_id}[/] · "
        f"{relatorio.mudancas} mudancas"
    )
    if relatorio.primeira_fotografia:
        console.print("[dim]primeira fotografia: nao havia com o que comparar.[/]")
    for fonte in relatorio.fontes:
        if fonte.status == "ok":
            continue
        marca = "[red]x[/]" if fonte.status == "failed" else "[yellow]-[/]"
        console.print(f"  {marca} {fonte.slug}: {fonte.error}")
    if relatorio.mudancas:
        console.print(f"\nveja o que mudou: [bold]obsv snapshot show {relatorio.snapshot_id}[/]")


@snapshot_app.command("scheduler")
def snapshot_scheduler(
    intervalo: Annotated[
        int, typer.Option("--intervalo", help="segundos entre verificacoes")
    ] = 300,
    ciclos: Annotated[
        int | None, typer.Option("--ciclos", help="para depois de N verificacoes")
    ] = None,
    endpoints_limit: Annotated[int, typer.Option("--endpoints-limit")] = 25,
) -> None:
    """Tira fotografia quando a cadencia de alguma fonte vence.

    Usa o MESMO pipeline do botao do painel: se tivesse caminho proprio, os dois
    divergiriam e o dado agendado passaria a seguir regras diferentes.
    """
    from obsv.snapshot import loop

    settings = get_settings()
    console.print(
        f"agendador ativo · verifica a cada {intervalo}s · "
        f"{'para apos ' + str(ciclos) + ' ciclos' if ciclos else 'sem limite de ciclos'}"
    )

    def _ciclo(report) -> None:
        if not report.vencidas:
            console.print("[dim]nada venceu neste ciclo[/]")
            return
        console.print(
            f"[green]fotografia {report.snapshot_id}[/] ({report.status}) · "
            f"{report.mudancas} mudancas · venceram: " + ", ".join(v.slug for v in report.vencidas)
        )

    try:
        asyncio.run(
            loop(
                get_engine(settings),
                settings=settings,
                intervalo=intervalo,
                max_ciclos=ciclos,
                endpoints_limit=endpoints_limit,
                on_ciclo=_ciclo,
            )
        )
    except KeyboardInterrupt:
        console.print("\n[yellow]agendador interrompido[/]")


@snapshot_app.command("due")
def snapshot_due() -> None:
    """O que venceu e quando cada fonte vence de novo."""
    from obsv.snapshot import fontes_vencidas, proxima_janela

    with session_scope(get_engine()) as session:
        vencidas = fontes_vencidas(session)
        janela = proxima_janela(session)

    table = Table(title="cadencia das fontes")
    table.add_column("fonte")
    table.add_column("venceu?")
    table.add_column("proxima janela")
    table.add_column("motivo")
    vencidas_por_slug = {v.slug: v for v in vencidas}
    for slug, quando in sorted(janela.items()):
        venceu = slug in vencidas_por_slug
        table.add_row(
            slug,
            "[yellow]sim[/]" if venceu else "nao",
            quando or "-",
            vencidas_por_slug[slug].motivo if venceu else "",
        )
    console.print(table)


@snapshot_app.command("list")
def snapshot_list_cmd(limit: Annotated[int, typer.Option("--limit", "-n")] = 15) -> None:
    """Fotografias ja tiradas."""
    from obsv.snapshot import lista_snapshots

    with session_scope(get_engine()) as session:
        linhas = lista_snapshots(session, limit=limit)

    if not linhas:
        console.print("nenhuma fotografia ainda. Rode: [bold]obsv snapshot create[/]")
        return
    table = Table(title="fotografias")
    table.add_column("id", justify="right")
    table.add_column("status")
    table.add_column("fontes ok/total", justify="right")
    table.add_column("mudancas", justify="right")
    table.add_column("iniciada por")
    table.add_column("quando")
    for linha in linhas:
        cor = {"completed": "green", "partial": "yellow", "failed": "red"}.get(
            linha["status"], "white"
        )
        table.add_row(
            str(linha["id"]),
            f"[{cor}]{linha['status']}[/]",
            f"{linha['fontes_ok']}/{linha['fontes_total']}",
            str(linha["mudancas"]),
            linha["iniciado_por"],
            (linha["started_at"] or "")[:19],
        )
    console.print(table)


@snapshot_app.command("show")
def snapshot_show_cmd(
    snapshot_id: Annotated[int, typer.Argument()],
    severity: Annotated[str | None, typer.Option("--severidade", help="alta|media|info")] = None,
    limit: Annotated[int, typer.Option("--limit", "-n")] = 25,
) -> None:
    """Detalhe de uma fotografia: fontes, falhas e o que mudou."""
    from obsv.snapshot import detalhe_snapshot, mudancas

    with session_scope(get_engine()) as session:
        detalhe = detalhe_snapshot(session, snapshot_id)
        if detalhe is None:
            _fail(f"fotografia {snapshot_id} nao encontrada")
        linhas = mudancas(session, snapshot_id, severity=severity, limit=limit)

    console.print(
        Panel(
            f"status: [bold]{detalhe['status']}[/]\n"
            f"fontes: {detalhe['fontes_ok']} ok · {detalhe['fontes_falharam']} falharam · "
            f"{detalhe['fontes_puladas']} puladas\n"
            f"artefatos: {detalhe['artefatos']} · mudancas: {detalhe['mudancas']}\n"
            f"inicio: {detalhe['started_at']}  ·  publicada: {detalhe['published_at']}",
            title=f"fotografia {snapshot_id}",
        )
    )

    fontes = Table(title="fontes")
    fontes.add_column("fonte")
    fontes.add_column("status")
    fontes.add_column("registros", justify="right")
    fontes.add_column("motivo / aviso")
    for fonte in detalhe["fontes"]:
        cor = {"ok": "green", "failed": "red", "skipped": "yellow"}.get(fonte["status"], "white")
        aviso = fonte["erro"] or ("; ".join(fonte["avisos"])[:70] if fonte["avisos"] else "")
        fontes.add_row(
            fonte["fonte"], f"[{cor}]{fonte['status']}[/]", str(fonte["registros"]), aviso
        )
    console.print(fontes)

    if not linhas:
        console.print("[dim]nenhuma mudanca registrada nesta fotografia.[/]")
        return
    tabela = Table(title="o que mudou")
    tabela.add_column("sev")
    tabela.add_column("tipo")
    tabela.add_column("chave")
    tabela.add_column("campo")
    tabela.add_column("antes", justify="right")
    tabela.add_column("depois", justify="right")
    tabela.add_column("%", justify="right")
    for m in linhas:
        cor = {"alta": "red", "media": "yellow"}.get(m["severidade"], "dim")
        tabela.add_row(
            f"[{cor}]{m['severidade']}[/]",
            m["tipo"],
            m["chave"][:44],
            m["campo"] or m["mudanca"],
            str(m["antes"])[:18],
            str(m["depois"])[:18],
            f"{m['pct']:+.0f}%" if m["pct"] is not None else "-",
        )
    console.print(tabela)


@snapshot_app.command("diff")
def snapshot_diff_cmd(
    de: Annotated[int, typer.Argument()],
    para: Annotated[int, typer.Argument()],
    limit: Annotated[int, typer.Option("--limit", "-n")] = 40,
) -> None:
    """Mudancas gravadas quando `para` foi comparada com `de`."""
    from obsv.db.models import SnapshotChange
    from obsv.snapshot import mudancas

    with session_scope(get_engine()) as session:
        registrado = session.scalar(
            select(func.count(SnapshotChange.id)).where(
                SnapshotChange.snapshot_id == para, SnapshotChange.snapshot_from == de
            )
        )
        if not registrado:
            _fail(
                f"a fotografia {para} nao foi comparada com a {de}. O diff e calculado "
                "na publicacao, sempre contra a fotografia anterior."
            )
        linhas = mudancas(session, para, limit=limit)

    console.print(f"[bold]{len(linhas)}[/] mudancas de {de} para {para}")
    for m in linhas:
        cor = {"alta": "red", "media": "yellow"}.get(m["severidade"], "dim")
        console.print(
            f"  [{cor}]{m['severidade']:<5}[/] {m['tipo']:<9} {m['chave'][:40]:<40} "
            f"{m['campo'] or m['mudanca']}: {m['antes']} -> {m['depois']}"
        )


# ------------------------------------------------------------------ coleta


@app.command("collect")
def collect_cmd(
    source: Annotated[str, typer.Argument(help="openrouter | deepswe | imagerouter | all")],
    only: Annotated[list[str] | None, typer.Option("--only", help="slug especifico")] = None,
    limit: Annotated[
        int, typer.Option("--limit", help="modelos por lote nos coletores por modelo")
    ] = 25,
) -> None:
    """Coleta dados de uma fonte publica (ou de todas)."""
    settings = get_settings()
    engine = get_engine(settings)
    alvos = sorted(COLLECTORS) if source == "all" else [source]

    for slug in alvos:
        if slug not in COLLECTORS:
            _fail(
                f"coletor desconhecido: {slug!r}. "
                f"Disponiveis: {', '.join(sorted(COLLECTORS))} (ou 'all')"
            )
        kwargs = {"settings": settings}
        if only and slug in {"openrouter", "openrouter-endpoints", "huggingface"}:
            kwargs["only_slugs"] = only
        if slug in {"openrouter-endpoints", "huggingface"}:
            kwargs["limit"] = limit
        with session_scope(engine) as session:
            try:
                report = asyncio.run(collect(slug, session, **kwargs))
            except ObsvError as exc:
                console.print(f"[red]x[/] {slug}: {exc}")
                continue

        if report.changed:
            console.print(
                f"[green]ok[/] {slug}: {report.inserted} registros de {report.records} "
                f"lidos  [dim]sha {report.artifact_sha256[:12]}[/]"
            )
        else:
            console.print(f"[dim]={slug}: sem mudanca desde a ultima coleta[/]")
        console.print(f"     artefato: [dim]{report.artifact_path}[/]")
        for warning in report.warnings:
            console.print(f"     [yellow]aviso[/] {warning}")


@app.command("sources")
def sources_cmd() -> None:
    """Fontes registradas, saude e atribuicao exigida."""
    from obsv.snapshot import estado_das_fontes

    with session_scope(get_engine()) as session:
        estados = estado_das_fontes(session)

    cores = {
        "ok": "green",
        "stale": "yellow",
        "com_erro": "red",
        "needs_auth": "yellow",
        "sem_coletor": "dim",
        "nunca_coletada": "dim",
    }
    table = Table(title="fontes")
    table.add_column("slug")
    table.add_column("estado")
    table.add_column("o que traz")
    table.add_column("acesso")
    table.add_column("ultimo sucesso")
    table.add_column("atribuicao")
    for e in estados:
        cor = cores.get(e["estado"], "white")
        table.add_row(
            e["slug"],
            f"[{cor}]{e['estado']}[/]",
            (e["traz"] or "-")[:44],
            e["acesso"] or "-",
            (e["ultimo_sucesso"] or "nunca")[:19],
            "obrigatoria" if e["atribuicao_obrigatoria"] else "-",
        )
    console.print(table)

    pendentes = [e for e in estados if e["estado"] in {"needs_auth", "sem_coletor"}]
    if pendentes:
        console.print("\n[yellow]o que falta para cobrir todas as fontes[/]:")
        for e in pendentes:
            if e["estado"] == "needs_auth":
                console.print(f"  · {e['slug']} — defina [bold]{e['auth_env_var']}[/] no .env")
            else:
                console.print(f"  · {e['slug']} — coletor ainda nao implementado")

    com_erro = [e for e in estados if e["ultimo_erro"]]
    for e in com_erro:
        console.print(f"  [red]x[/] {e['slug']}: {e['ultimo_erro'][:100]}")


@app.command("benchmarks")
def benchmarks_cmd(
    slug: Annotated[str | None, typer.Argument()] = None,
    metric: Annotated[str, typer.Option("--metric", "-m")] = "pass_at_1",
    limit: Annotated[int, typer.Option("--limit", "-n")] = 20,
) -> None:
    """Leaderboards externos ja coletados."""
    engine = get_engine()
    with session_scope(engine) as session:
        if slug is None:
            table = Table(title="benchmarks externos")
            table.add_column("slug")
            table.add_column("nome")
            table.add_column("categoria")
            table.add_column("observacoes", justify="right")
            for bench in session.scalars(select(Benchmark).order_by(Benchmark.slug)):
                total = session.scalar(
                    select(func.count(BenchmarkObservation.id))
                    .join(
                        BenchmarkVersion,
                        BenchmarkObservation.benchmark_version_id == BenchmarkVersion.id,
                    )
                    .where(BenchmarkVersion.benchmark_id == bench.id)
                )
                table.add_row(bench.slug, bench.name, bench.category or "-", str(total))
            console.print(table)
            console.print("\n[dim]detalhe: obsv benchmarks <slug>[/]")
            return

        bench = session.scalar(select(Benchmark).where(Benchmark.slug == slug))
        if bench is None:
            _fail(f"benchmark {slug!r} nao coletado. Rode: obsv collect {slug}")

        version = session.scalar(
            select(BenchmarkVersion)
            .where(BenchmarkVersion.benchmark_id == bench.id)
            .order_by(BenchmarkVersion.id.desc())
            .limit(1)
        )
        rows = list(
            session.scalars(
                select(BenchmarkObservation)
                .where(
                    BenchmarkObservation.benchmark_version_id == version.id,
                    BenchmarkObservation.metric_name == metric,
                )
                .order_by(BenchmarkObservation.metric_value.desc())
            )
        )
        table = Table(title=f"{bench.name} · {version.version_label} · {metric}")
        table.add_column("#", justify="right")
        table.add_column("modelo (nome da fonte)")
        table.add_column("esforco")
        table.add_column(metric, justify="right")
        table.add_column("IC 95%", justify="right")
        table.add_column("custo medio", justify="right")
        table.add_column("passos", justify="right")
        for i, obs in enumerate(rows[:limit], start=1):
            ci = (
                f"±{(obs.ci_high - obs.ci_low) / 2:.3f}"
                if obs.ci_low is not None and obs.ci_high is not None
                else "-"
            )
            table.add_row(
                str(i),
                obs.source_model_ref,
                obs.reasoning_effort or "-",
                f"{obs.metric_value:.4f}",
                ci,
                f"${obs.cost_usd_mean:.2f}" if obs.cost_usd_mean else "-",
                f"{obs.agent_steps_mean:.0f}" if obs.agent_steps_mean else "-",
            )
        console.print(table)
        console.print(f"[dim]fonte: {bench.official_url} · {len(rows)} configuracoes[/]")
        console.print(
            "[dim]nomes sao os da fonte; identidade nao foi reconciliada com o catalogo local.[/]"
        )


# ------------------------------------------------------------------- serve


@app.command("serve")
def serve_cmd(
    host: Annotated[str, typer.Option("--host")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port")] = 8787,
) -> None:
    """Sobe a API de leitura (JSON). O painel e o app Next.js em apps/dashboard."""
    import uvicorn

    console.print(f"API em http://{host}:{port}  ·  painel: [bold]bun run dev[/]")
    uvicorn.run("obsv.api.app:api", host=host, port=port, log_level="info")


if __name__ == "__main__":
    app()
