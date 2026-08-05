"""Agregacao e ranking.

Regras que o modulo se recusa a quebrar:
  - nao existe ranking universal: ordenar exige um perfil de pesos versionado;
  - o total nunca aparece sozinho - as dimensoes vem junto;
  - metrica ausente reduz a cobertura do perfil e isso e reportado, nunca
    silenciosamente tratado como zero.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from obsv.authoring.loader import LoadedProfile
from obsv.db.models import (
    Attempt,
    ExecutionConfiguration,
    Measurement,
    MeasurementBatch,
    MetricDef,
    Run,
    ScoreProfileVersion,
)
from obsv.db.session import utcnow_iso


@dataclass
class MetricSummary:
    metric_key: str
    measurer_type: str
    higher_is_better: bool
    # Para telemetria, o campo de origem (cost_usd, latency_ms...). E o que
    # permite ao painel formatar segundo em vez de milissegundo cru.
    unit: str | None
    n: int
    mean: float | None
    stdev: float | None = None
    repeat_stdev: float | None = None
    scale_min: float | None = None
    scale_max: float | None = None
    normalized: float | None = None
    errors: int = 0
    pass_rate: float | None = None


@dataclass
class LeaderboardEntry:
    label: str
    model_slug: str
    config_hash: str
    execution_configuration_id: int
    attempts_ok: int
    attempts_error: int
    cost_usd_total: float
    cost_usd_mean: float | None
    latency_ms_mean: float | None
    ttft_ms_mean: float | None
    metrics: dict[str, MetricSummary] = field(default_factory=dict)
    composite: float | None = None
    # None quando nao ha perfil: cobertura so significa alguma coisa em
    # relacao a um conjunto de pesos.
    coverage: float | None = None
    missing_metrics: list[str] = field(default_factory=list)
    pareto: bool = False
    cost_per_success: float | None = None


@dataclass
class Leaderboard:
    run_id: int
    suite_slug: str
    suite_version: int
    profile_slug: str | None
    profile_version: int | None
    entries: list[LeaderboardEntry]
    warnings: list[str] = field(default_factory=list)
    batches_used: dict[str, int] = field(default_factory=dict)


def register_profile(session: Session, loaded: LoadedProfile) -> ScoreProfileVersion:
    spec = loaded.spec
    existing = session.scalar(
        select(ScoreProfileVersion).where(
            ScoreProfileVersion.profile_slug == spec.profile,
            ScoreProfileVersion.sha256 == loaded.sha256,
        )
    )
    if existing:
        return existing

    clash = session.scalar(
        select(ScoreProfileVersion).where(
            ScoreProfileVersion.profile_slug == spec.profile,
            ScoreProfileVersion.version == spec.version,
        )
    )
    if clash:
        raise ValueError(
            f"perfil {spec.profile!r} versao {spec.version} ja existe com outros pesos "
            f"(sha {clash.sha256[:12]}). Incremente `version` no arquivo do perfil - "
            "trocar peso sem versionar reescreve a historia dos rankings."
        )

    row = ScoreProfileVersion(
        profile_slug=spec.profile,
        version=spec.version,
        name=spec.name,
        sha256=loaded.sha256,
        weights_json=spec.weights,
        spec_path=str(loaded.path),
        created_at=utcnow_iso(),
    )
    session.add(row)
    session.flush()
    return row


def _latest_batches(session: Session, run_id: int) -> dict[str, int]:
    rows = session.scalars(
        select(MeasurementBatch)
        .where(MeasurementBatch.run_id == run_id)
        .order_by(MeasurementBatch.id)
    )
    latest: dict[str, int] = {}
    for batch in rows:
        latest[batch.kind] = batch.id
    return latest


def _telemetry_field(metric_def: MetricDef) -> str | None:
    """Campo de telemetria por tras da metrica, quando houver.

    O YAML escreve `field`, mas o dump do Pydantic grava pelo nome do atributo
    (`field_name`). Aceitar os dois evita depender de qual lado gerou o JSON.
    """
    spec = metric_def.spec_json or {}
    return spec.get("field") or spec.get("field_name")


def _mean(values: list[float]) -> float | None:
    return statistics.fmean(values) if values else None


def _stdev(values: list[float]) -> float | None:
    return statistics.stdev(values) if len(values) > 1 else 0.0 if values else None


def build_leaderboard(
    session: Session,
    run_id: int,
    *,
    profile: LoadedProfile | None = None,
    batch_overrides: dict[str, int] | None = None,
) -> Leaderboard:
    run = session.get(Run, run_id)
    if run is None:
        raise ValueError(f"run {run_id} nao encontrada")

    batches = _latest_batches(session, run_id)
    batches.update(batch_overrides or {})
    batch_ids = list(batches.values())

    metric_defs = {
        m.metric_key: m
        for m in session.scalars(
            select(MetricDef).where(MetricDef.suite_version_id == run.suite_version_id)
        )
    }

    attempts = list(
        session.scalars(select(Attempt).where(Attempt.run_id == run_id).order_by(Attempt.id))
    )
    configs = {
        c.id: c
        for c in session.scalars(
            select(ExecutionConfiguration).where(
                ExecutionConfiguration.id.in_({a.execution_configuration_id for a in attempts})
            )
        )
    }

    measurements: list[Measurement] = []
    if batch_ids:
        measurements = list(
            session.scalars(select(Measurement).where(Measurement.batch_id.in_(batch_ids)))
        )
    by_attempt: dict[int, list[Measurement]] = defaultdict(list)
    for m in measurements:
        by_attempt[m.attempt_id].append(m)

    warnings: list[str] = []

    # attempt -> metrica -> nota (media entre juizes, quando ha mais de um)
    attempt_scores: dict[int, dict[str, float]] = defaultdict(dict)
    attempt_pass: dict[int, dict[str, bool]] = defaultdict(dict)
    metric_errors: dict[str, int] = defaultdict(int)
    for attempt_id, items in by_attempt.items():
        grouped: dict[str, list[Measurement]] = defaultdict(list)
        for m in items:
            if m.error:
                metric_errors[m.metric_key] += 1
                continue
            grouped[m.metric_key].append(m)
        for key, group in grouped.items():
            values = [m.value_raw for m in group if m.value_raw is not None]
            if values:
                attempt_scores[attempt_id][key] = statistics.fmean(values)
            passes = [m.passed for m in group if m.passed is not None]
            if passes:
                attempt_pass[attempt_id][key] = all(passes)

    # agrupa por alvo
    per_config: dict[int, list[Attempt]] = defaultdict(list)
    for attempt in attempts:
        per_config[attempt.execution_configuration_id].append(attempt)

    entries: list[LeaderboardEntry] = []
    for config_id, group in per_config.items():
        cfg = configs[config_id]
        ok = [a for a in group if a.status == "ok"]
        errored = [a for a in group if a.status == "error"]
        costs = [a.cost_usd for a in ok if a.cost_usd is not None]
        latencies = [a.latency_ms for a in ok if a.latency_ms is not None]
        ttfts = [a.ttft_ms for a in ok if a.ttft_ms is not None]

        entry = LeaderboardEntry(
            label=cfg.label,
            model_slug=cfg.model_slug,
            config_hash=cfg.config_hash,
            execution_configuration_id=config_id,
            attempts_ok=len(ok),
            attempts_error=len(errored),
            cost_usd_total=round(sum(costs), 6) if costs else 0.0,
            cost_usd_mean=_mean(costs),
            latency_ms_mean=_mean(latencies),
            ttft_ms_mean=_mean(ttfts),
        )

        # por caso, para medir consistencia entre repeticoes
        by_case: dict[tuple[int, str], list[float]] = defaultdict(list)
        for key in metric_defs:
            values: list[float] = []
            for attempt in ok:
                if (v := attempt_scores.get(attempt.id, {}).get(key)) is not None:
                    values.append(v)
                    by_case[(attempt.case_version_id, key)].append(v)
            if not values:
                continue
            per_case_std = [
                s
                for (case_id, mkey), vals in by_case.items()
                if mkey == key and len(vals) > 1 and (s := statistics.stdev(vals)) is not None
            ]
            passes = [
                p for attempt in ok if (p := attempt_pass.get(attempt.id, {}).get(key)) is not None
            ]
            md = metric_defs[key]
            entry.metrics[key] = MetricSummary(
                metric_key=key,
                measurer_type=md.metric_type,
                higher_is_better=md.higher_is_better,
                unit=_telemetry_field(md),
                n=len(values),
                mean=_mean(values),
                stdev=_stdev(values),
                repeat_stdev=_mean(per_case_std) if per_case_std else None,
                scale_min=md.scale_min,
                scale_max=md.scale_max,
                errors=metric_errors.get(key, 0),
                pass_rate=(sum(passes) / len(passes)) if passes else None,
            )

        entry.cost_per_success = None
        entries.append(entry)

    # ---- normalizacao
    # Metrica com escala declarada normaliza contra a propria escala (comparavel
    # entre runs). Telemetria nao tem escala natural, entao normaliza min-max
    # dentro deste leaderboard - e por isso so vale comparar dentro dele.
    for key, md in metric_defs.items():
        present = [e for e in entries if key in e.metrics and e.metrics[key].mean is not None]
        if not present:
            continue
        if md.scale_min is not None and md.scale_max is not None:
            span = md.scale_max - md.scale_min
            for e in present:
                raw = e.metrics[key].mean
                norm = (raw - md.scale_min) / span if span else 1.0
                e.metrics[key].normalized = norm if md.higher_is_better else 1 - norm
        else:
            values = [e.metrics[key].mean for e in present]
            lo, hi = min(values), max(values)
            span = hi - lo
            for e in present:
                if span == 0:
                    e.metrics[key].normalized = 1.0
                    continue
                norm = (e.metrics[key].mean - lo) / span
                e.metrics[key].normalized = norm if md.higher_is_better else 1 - norm
            if len(present) < 2:
                warnings.append(
                    f"metrica {key!r} usa normalizacao relativa mas so tem um alvo - "
                    "o valor normalizado nao significa nada sozinho."
                )

    # ---- composicao por perfil
    if profile is not None:
        weights = profile.spec.weights
        unknown = [k for k in weights if k not in metric_defs]
        if unknown:
            warnings.append(
                f"perfil {profile.spec.profile!r} referencia metricas que nao existem "
                f"nesta suite: {sorted(unknown)}"
            )
        total_weight = sum(w for k, w in weights.items() if k in metric_defs)
        for e in entries:
            covered = 0.0
            acc = 0.0
            missing: list[str] = []
            for key, w in weights.items():
                if key not in metric_defs:
                    continue
                summary = e.metrics.get(key)
                if summary is None or summary.normalized is None:
                    missing.append(key)
                    continue
                acc += w * summary.normalized
                covered += w
            e.missing_metrics = missing
            e.coverage = covered / total_weight if total_weight else 0.0
            e.composite = (acc / covered) if covered else None
            if missing:
                warnings.append(
                    f"{e.label}: sem dados para {sorted(missing)} - score composto "
                    f"cobre {e.coverage:.0%} dos pesos do perfil."
                )
            if e.composite is not None and e.cost_usd_mean:
                e.cost_per_success = e.cost_usd_total / e.attempts_ok if e.attempts_ok else None

        entries.sort(key=lambda e: (e.composite is None, -(e.composite or 0)))
    else:
        entries.sort(key=lambda e: e.label)

    # ---- fronteira de Pareto (custo medio x score composto)
    pareto_points = [e for e in entries if e.composite is not None and e.cost_usd_mean is not None]
    for e in pareto_points:
        dominated = any(
            other is not e
            and other.cost_usd_mean <= e.cost_usd_mean
            and other.composite >= e.composite
            and (other.cost_usd_mean < e.cost_usd_mean or other.composite > e.composite)
            for other in pareto_points
        )
        e.pareto = not dominated

    return Leaderboard(
        run_id=run_id,
        suite_slug=run.suite_version.suite_slug,
        suite_version=run.suite_version.version,
        profile_slug=profile.spec.profile if profile else None,
        profile_version=profile.spec.version if profile else None,
        entries=entries,
        warnings=warnings,
        batches_used=batches,
    )
