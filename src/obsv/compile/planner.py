"""Compilacao: YAML -> matriz de execucao materializada.

Compilar antes de rodar da tres coisas:
  1. voce ve o custo estimado antes de gastar;
  2. a execucao e retomavel (os attempts ja existem como 'pending');
  3. duas execucoes so sao comparaveis se os config_hash baterem.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from obsv import RUNNER_VERSION
from obsv.authoring.loader import LoadedSuite, LoadedTargets
from obsv.authoring.schema import TargetSpec
from obsv.core.errors import SuiteVersionConflict
from obsv.core.hashing import config_hash, sha256_text
from obsv.db.models import (
    Attempt,
    CaseVersion,
    CatalogModelSnapshot,
    ExecutionConfiguration,
    MetricDef,
    Run,
    RunTarget,
    SuiteVersion,
)
from obsv.db.session import utcnow_iso

ADAPTER_VERSION = "openrouter-adapter/0.1.0"

# Estimativa grosseira de tokens quando nao ha tokenizer local.
CHARS_PER_TOKEN = 4.0
DEFAULT_COMPLETION_TOKENS = 600


def register_suite_version(session: Session, loaded: LoadedSuite) -> SuiteVersion:
    """Registra (ou reencontra) a versao imutavel da suite."""
    existing = session.scalar(
        select(SuiteVersion).where(
            SuiteVersion.suite_slug == loaded.spec.suite,
            SuiteVersion.spec_sha256 == loaded.spec_sha256,
        )
    )
    if existing:
        return existing

    clash = session.scalar(
        select(SuiteVersion).where(
            SuiteVersion.suite_slug == loaded.spec.suite,
            SuiteVersion.version == loaded.spec.version,
        )
    )
    if clash:
        raise SuiteVersionConflict(
            f"A suite {loaded.spec.suite!r} versao {loaded.spec.version} ja foi registrada "
            f"com outro conteudo (sha {clash.spec_sha256[:12]}, agora {loaded.spec_sha256[:12]}).\n"
            "Metodologia so e auditavel se a versao for imutavel: incremente `version` "
            "no suite.yaml para registrar esta mudanca como uma nova versao."
        )

    sv = SuiteVersion(
        suite_slug=loaded.spec.suite,
        version=loaded.spec.version,
        name=loaded.spec.name,
        description=loaded.spec.description,
        spec_sha256=loaded.spec_sha256,
        spec_path=str(loaded.spec_path),
        file_manifest_json=loaded.manifest,
        defaults_json=loaded.spec.defaults.model_dump(mode="json"),
        created_at=utcnow_iso(),
    )
    session.add(sv)
    session.flush()

    for case in loaded.cases:
        session.add(
            CaseVersion(
                suite_version_id=sv.id,
                case_key=case.key,
                sha256=loaded.case_sha(case),
                payload_json=case.model_dump(mode="json"),
                tags_json=case.tags,
                source_path=loaded.case_sources.get(case.key),
            )
        )

    for metric in loaded.spec.metrics:
        scale = getattr(metric, "scale", None)
        session.add(
            MetricDef(
                suite_version_id=sv.id,
                metric_key=metric.key,
                metric_type=metric.type,
                label=metric.label,
                higher_is_better=metric.higher_is_better,
                scale_min=scale.min if scale else None,
                scale_max=scale.max if scale else None,
                spec_json=metric.model_dump(mode="json"),
                methodology_sha256=loaded.methodology_sha(metric.key),
            )
        )

    session.flush()
    return sv


def build_config_payload(target: TargetSpec, system_prompt: str | None) -> dict:
    return {
        "adapter": target.adapter,
        "adapter_version": ADAPTER_VERSION,
        "model": target.model,
        "modality": target.modality,
        "sampling": target.sampling.model_dump(mode="json"),
        "reasoning": target.reasoning.model_dump(mode="json"),
        "limits": target.limits.model_dump(mode="json"),
        "routing": target.routing.model_dump(mode="json"),
        "stream": target.stream,
        "extra_body": target.extra_body,
        "system_prompt_sha256": sha256_text(system_prompt) if system_prompt else None,
    }


def register_execution_configuration(
    session: Session, target: TargetSpec, system_prompt: str | None
) -> ExecutionConfiguration:
    payload = build_config_payload(target, system_prompt)
    chash = config_hash(payload)

    existing = session.scalar(
        select(ExecutionConfiguration).where(ExecutionConfiguration.config_hash == chash)
    )
    if existing:
        return existing

    cfg = ExecutionConfiguration(
        config_hash=chash,
        label=target.label,
        model_slug=target.model,
        adapter=target.adapter,
        adapter_version=ADAPTER_VERSION,
        modality=target.modality,
        system_prompt_sha256=payload["system_prompt_sha256"],
        system_prompt_text=system_prompt,
        config_json=payload,
        created_at=utcnow_iso(),
    )
    session.add(cfg)
    session.flush()
    return cfg


def _latest_snapshot(session: Session, model_slug: str) -> CatalogModelSnapshot | None:
    return session.scalar(
        select(CatalogModelSnapshot)
        .where(CatalogModelSnapshot.model_slug == model_slug)
        .order_by(CatalogModelSnapshot.observed_at.desc())
        .limit(1)
    )


def _latest_pricing(session: Session, model_slug: str) -> tuple[float, float] | None:
    row = _latest_snapshot(session, model_slug)
    if row is None or row.price_prompt_usd is None:
        return None
    return (row.price_prompt_usd, row.price_completion_usd or 0.0)


@dataclass
class TargetPlan:
    label: str
    model: str
    config_hash: str
    attempts: int
    estimated_cost_usd: float | None
    pricing_known: bool


@dataclass
class PlanResult:
    run_id: int
    suite_version_id: int
    suite_slug: str
    suite_version: int
    cases: int
    repeats: int
    attempts: int
    estimated_cost_usd: float | None
    targets: list[TargetPlan] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def plan_run(
    session: Session,
    loaded: LoadedSuite,
    targets: LoadedTargets,
    *,
    repeats: int | None = None,
    budget_usd: float | None = None,
    notes: str | None = None,
    initiated_by: str = "cli",
    only_targets: list[str] | None = None,
    only_tags: list[str] | None = None,
) -> PlanResult:
    sv = register_suite_version(session, loaded)
    repeats = repeats or loaded.spec.defaults.repeats

    selected = targets.spec.targets
    if only_targets:
        wanted = set(only_targets)
        selected = [t for t in selected if t.label in wanted]
        missing = wanted - {t.label for t in selected}
        if missing:
            raise ValueError(f"alvos inexistentes em {targets.path}: {sorted(missing)}")
    if not selected:
        raise ValueError("nenhum alvo selecionado")

    case_rows = list(
        session.scalars(select(CaseVersion).where(CaseVersion.suite_version_id == sv.id))
    )
    if only_tags:
        wanted_tags = set(only_tags)
        case_rows = [c for c in case_rows if wanted_tags & set(c.tags_json or [])]
        if not case_rows:
            raise ValueError(f"nenhum caso com as tags {sorted(wanted_tags)}")

    run = Run(
        suite_version_id=sv.id,
        status="planned",
        repeats=repeats,
        budget_usd=budget_usd,
        runner_version=RUNNER_VERSION,
        initiated_by=initiated_by,
        notes=notes,
        created_at=utcnow_iso(),
    )
    session.add(run)
    session.flush()

    warnings: list[str] = []
    seen_hashes: dict[str, str] = {}
    target_plans: list[TargetPlan] = []
    total_cost = 0.0
    any_unknown = False

    for target in selected:
        system_prompt = targets.system_prompt_for(target.label) or loaded.system_prompt
        cfg = register_execution_configuration(session, target, system_prompt)

        if cfg.config_hash in seen_hashes and seen_hashes[cfg.config_hash] != target.label:
            warnings.append(
                f"alvos {seen_hashes[cfg.config_hash]!r} e {target.label!r} tem configuracao "
                "identica - viram o mesmo ponto do grafico."
            )
            continue
        seen_hashes[cfg.config_hash] = target.label

        session.add(RunTarget(run_id=run.id, execution_configuration_id=cfg.id))

        pricing = _latest_pricing(session, target.model)
        if pricing is None:
            any_unknown = True
            if _latest_snapshot(session, target.model) is None:
                # Quase sempre e slug errado. Melhor descobrir agora do que
                # depois de 200 chamadas com 404.
                warnings.append(
                    f"modelo {target.model!r} nao aparece no catalogo local. "
                    "Confira o slug (`obsv catalog sync` atualiza a lista) - "
                    "slug errado so falha na hora da execucao."
                )
            else:
                warnings.append(
                    f"{target.model!r} esta no catalogo mas sem preco publicado - "
                    "o custo estimado nao inclui este alvo."
                )

        est = 0.0
        max_out = target.limits.max_completion_tokens or DEFAULT_COMPLETION_TOKENS
        for case_row in case_rows:
            payload = case_row.payload_json
            text = payload.get("prompt") or "".join(
                m.get("content", "") for m in payload.get("messages", [])
            )
            if system_prompt:
                text += system_prompt
            in_tokens = len(text) / CHARS_PER_TOKEN
            if pricing:
                est += (in_tokens * pricing[0] + max_out * pricing[1]) * repeats
            for r in range(repeats):
                session.add(
                    Attempt(
                        run_id=run.id,
                        case_version_id=case_row.id,
                        execution_configuration_id=cfg.id,
                        repeat_index=r,
                        status="pending",
                    )
                )

        n_attempts = len(case_rows) * repeats
        total_cost += est
        target_plans.append(
            TargetPlan(
                label=target.label,
                model=target.model,
                config_hash=cfg.config_hash,
                attempts=n_attempts,
                estimated_cost_usd=est if pricing else None,
                pricing_known=pricing is not None,
            )
        )

    run.estimated_cost_usd = None if any_unknown and total_cost == 0 else round(total_cost, 6)
    session.flush()

    return PlanResult(
        run_id=run.id,
        suite_version_id=sv.id,
        suite_slug=sv.suite_slug,
        suite_version=sv.version,
        cases=len(case_rows),
        repeats=repeats,
        attempts=len(case_rows) * repeats * len(target_plans),
        estimated_cost_usd=run.estimated_cost_usd,
        targets=target_plans,
        warnings=warnings,
    )
