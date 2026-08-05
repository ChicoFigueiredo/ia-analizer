from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from obsv.authoring.schema import (
    CaseSpec,
    HumanMetric,
    LlmJudgeMetric,
    ProfileSpec,
    SuiteSpec,
    TargetsSpec,
)
from obsv.core.errors import ValidationFailed
from obsv.core.hashing import canonical_json, manifest_hash, sha256_bytes, sha256_text


def _read_yaml(path: Path) -> Any:
    if not path.exists():
        raise ValidationFailed(f"arquivo nao encontrado: {path}")
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValidationFailed(f"YAML invalido em {path}: {exc}") from exc


def _fmt_pydantic(path: Path, exc: ValidationError) -> ValidationFailed:
    lines = [f"{path}:"]
    for err in exc.errors():
        loc = ".".join(str(p) for p in err["loc"]) or "(raiz)"
        lines.append(f"  - {loc}: {err['msg']}")
    return ValidationFailed("\n".join(lines))


@dataclass
class LoadedSuite:
    spec: SuiteSpec
    cases: list[CaseSpec]
    root: Path
    spec_path: Path
    manifest: dict[str, str]
    spec_sha256: str
    rubrics: dict[str, str] = field(default_factory=dict)
    system_prompt: str | None = None
    case_sources: dict[str, str] = field(default_factory=dict)

    def metric(self, key: str):
        for m in self.spec.metrics:
            if m.key == key:
                return m
        raise KeyError(key)

    def metrics_for(self, case: CaseSpec) -> list[str]:
        allowed = [m.key for m in self.spec.metrics]
        selected = case.metrics or self.spec.defaults.metrics or allowed
        return [k for k in selected if k in allowed]

    def case_sha(self, case: CaseSpec) -> str:
        return sha256_text(canonical_json(case.model_dump(mode="json")))

    def methodology_sha(self, metric_key: str) -> str:
        """Hash da metodologia de UMA metrica: definicao + rubrica."""
        m = self.metric(metric_key)
        payload = {
            "definition": m.model_dump(mode="json"),
            "rubric": self.rubrics.get(metric_key, ""),
        }
        return sha256_text(canonical_json(payload))


def _resolve_rel(root: Path, target: Path) -> str:
    try:
        return target.relative_to(root).as_posix()
    except ValueError:
        return target.as_posix()


def load_suite(path: str | Path) -> LoadedSuite:
    """Carrega uma suite e congela sua metodologia num manifesto de hashes.

    O manifesto cobre suite.yaml + todos os casos + rubricas + system prompt.
    Mudou qualquer arquivo, muda o `spec_sha256` - e a suite precisa de nova
    `version`.
    """
    spec_path = Path(path).resolve()
    if spec_path.is_dir():
        spec_path = spec_path / "suite.yaml"
    root = spec_path.parent

    raw = _read_yaml(spec_path)
    if not isinstance(raw, dict):
        raise ValidationFailed(f"{spec_path}: o arquivo precisa ser um mapa YAML")
    try:
        spec = SuiteSpec.model_validate(raw)
    except ValidationError as exc:
        raise _fmt_pydantic(spec_path, exc) from exc

    manifest: dict[str, str] = {_resolve_rel(root, spec_path): sha256_bytes(spec_path.read_bytes())}

    # ---- casos
    case_files: list[Path] = []
    for pattern in spec.cases:
        matched = sorted(root.glob(pattern))
        if not matched:
            raise ValidationFailed(f"{spec_path}: nenhum caso casou com o padrao {pattern!r}")
        case_files.extend(matched)

    seen: set[str] = set()
    cases: list[CaseSpec] = []
    case_sources: dict[str, str] = {}
    for cf in case_files:
        rel = _resolve_rel(root, cf)
        if rel in manifest:
            continue
        manifest[rel] = sha256_bytes(cf.read_bytes())
        doc = _read_yaml(cf)
        docs = doc if isinstance(doc, list) else [doc]
        for entry in docs:
            if not isinstance(entry, dict):
                raise ValidationFailed(f"{cf}: cada caso precisa ser um mapa YAML")
            try:
                case = CaseSpec.model_validate(entry)
            except ValidationError as exc:
                raise _fmt_pydantic(cf, exc) from exc
            if case.key in seen:
                raise ValidationFailed(f"caso duplicado: {case.key!r} (em {rel})")
            seen.add(case.key)
            cases.append(case)
            case_sources[case.key] = rel

    if not cases:
        raise ValidationFailed(f"{spec_path}: a suite nao tem nenhum caso")

    # ---- referencias de metrica nos casos
    known = {m.key for m in spec.metrics}
    for case in cases:
        for ref in case.metrics or []:
            if ref not in known:
                raise ValidationFailed(
                    f"caso {case.key!r} referencia metrica inexistente: {ref!r}. "
                    f"Metricas da suite: {sorted(known)}"
                )
    for ref in spec.defaults.metrics or []:
        if ref not in known:
            raise ValidationFailed(f"defaults.metrics referencia metrica inexistente: {ref!r}")

    # ---- rubricas
    rubrics: dict[str, str] = {}
    for metric in spec.metrics:
        rubric_ref = getattr(metric, "rubric", None)
        if not rubric_ref:
            if isinstance(metric, LlmJudgeMetric):
                raise ValidationFailed(f"metrica {metric.key!r}: llm_judge exige `rubric`")
            continue
        rpath = (root / rubric_ref).resolve()
        if not rpath.exists():
            raise ValidationFailed(f"metrica {metric.key!r}: rubrica nao encontrada em {rpath}")
        rel = _resolve_rel(root, rpath)
        manifest[rel] = sha256_bytes(rpath.read_bytes())
        rubrics[metric.key] = rpath.read_text(encoding="utf-8")
    for metric in spec.metrics:
        if isinstance(metric, HumanMetric) and metric.rubric is None:
            rubrics.setdefault(metric.key, "")

    # ---- system prompt padrao da suite
    system_prompt: str | None = None
    if spec.defaults.system_prompt:
        sp = (root / spec.defaults.system_prompt).resolve()
        if not sp.exists():
            raise ValidationFailed(f"defaults.system_prompt nao encontrado em {sp}")
        manifest[_resolve_rel(root, sp)] = sha256_bytes(sp.read_bytes())
        system_prompt = sp.read_text(encoding="utf-8")

    return LoadedSuite(
        spec=spec,
        cases=cases,
        root=root,
        spec_path=spec_path,
        manifest=manifest,
        spec_sha256=manifest_hash(manifest),
        rubrics=rubrics,
        system_prompt=system_prompt,
        case_sources=case_sources,
    )


@dataclass
class LoadedTargets:
    spec: TargetsSpec
    root: Path
    path: Path
    system_prompts: dict[str, str] = field(default_factory=dict)

    def system_prompt_for(self, label: str) -> str | None:
        return self.system_prompts.get(label)


def load_targets(path: str | Path) -> LoadedTargets:
    tpath = Path(path).resolve()
    raw = _read_yaml(tpath)
    if isinstance(raw, list):
        raw = {"targets": raw}
    if not isinstance(raw, dict):
        raise ValidationFailed(f"{tpath}: esperado um mapa com a chave `targets`")
    try:
        spec = TargetsSpec.model_validate(raw)
    except ValidationError as exc:
        raise _fmt_pydantic(tpath, exc) from exc

    root = tpath.parent
    prompts: dict[str, str] = {}
    for target in spec.targets:
        if target.system_prompt_text:
            prompts[target.label] = target.system_prompt_text
        elif target.system_prompt:
            sp = (root / target.system_prompt).resolve()
            if not sp.exists():
                raise ValidationFailed(
                    f"alvo {target.label!r}: system_prompt nao encontrado em {sp}"
                )
            prompts[target.label] = sp.read_text(encoding="utf-8")

    return LoadedTargets(spec=spec, root=root, path=tpath, system_prompts=prompts)


@dataclass
class LoadedProfile:
    spec: ProfileSpec
    path: Path
    sha256: str


def load_profile(path: str | Path) -> LoadedProfile:
    ppath = Path(path).resolve()
    raw = _read_yaml(ppath)
    if not isinstance(raw, dict):
        raise ValidationFailed(f"{ppath}: esperado um mapa YAML")
    try:
        spec = ProfileSpec.model_validate(raw)
    except ValidationError as exc:
        raise _fmt_pydantic(ppath, exc) from exc
    return LoadedProfile(
        spec=spec,
        path=ppath,
        sha256=sha256_text(canonical_json(spec.model_dump(mode="json"))),
    )
