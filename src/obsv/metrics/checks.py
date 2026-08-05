"""Checadores deterministicos.

Sao a camada barata e sem vies do observatorio: rodam local, custam zero, dao
sempre o mesmo resultado. Toda metrica que puder ser deterministica deveria ser.
"""

from __future__ import annotations

import importlib
import json
import re
import sys
import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import Any

from obsv.core.errors import ValidationFailed
from obsv.metrics.base import MeasureContext

CheckFn = Callable[[MeasureContext], "CheckOutcome"]


class CheckOutcome(dict):
    """{value: float, passed: bool, evidence: dict, justification: str|None}"""

    @classmethod
    def make(
        cls,
        passed: bool,
        *,
        value: float | None = None,
        evidence: dict[str, Any] | None = None,
        justification: str | None = None,
    ) -> CheckOutcome:
        return cls(
            value=float(passed) if value is None else float(value),
            passed=passed,
            evidence=evidence or {},
            justification=justification,
        )


_REGISTRY: dict[str, CheckFn] = {}


def check(name: str) -> Callable[[CheckFn], CheckFn]:
    def deco(fn: CheckFn) -> CheckFn:
        _REGISTRY[name] = fn
        return fn

    return deco


def _norm(text: str, ignore_case: bool = True, strip_accents: bool = False) -> str:
    out = text.strip()
    if ignore_case:
        out = out.lower()
    if strip_accents:
        out = "".join(
            c for c in unicodedata.normalize("NFD", out) if unicodedata.category(c) != "Mn"
        )
    return out


def _needles(ctx: MeasureContext, key: str = "values") -> list[str]:
    args = ctx.args
    if "value" in args:
        return [str(args["value"])]
    if key in args:
        return [str(v) for v in args[key]]
    # fallback: usa o que o caso declarou em `expect`
    fallback = ctx.expect.get("must_contain") or ctx.expect.get("contains")
    if fallback:
        return [str(v) for v in (fallback if isinstance(fallback, list) else [fallback])]
    raise ValidationFailed(f"check precisa de `value` ou `{key}` nos args")


@check("contains")
def _contains(ctx: MeasureContext) -> CheckOutcome:
    needles = _needles(ctx)
    ic = ctx.args.get("ignore_case", True)
    sa = ctx.args.get("strip_accents", False)
    hay = _norm(ctx.text, ic, sa)
    found = [n for n in needles if _norm(n, ic, sa) in hay]
    require_all = ctx.args.get("all", True)
    passed = len(found) == len(needles) if require_all else bool(found)
    ratio = len(found) / len(needles) if needles else 0.0
    return CheckOutcome.make(
        passed,
        value=ratio if ctx.args.get("partial") else float(passed),
        evidence={"found": found, "missing": [n for n in needles if n not in found]},
    )


@check("not_contains")
def _not_contains(ctx: MeasureContext) -> CheckOutcome:
    needles = _needles(ctx, "values")
    ic = ctx.args.get("ignore_case", True)
    sa = ctx.args.get("strip_accents", False)
    hay = _norm(ctx.text, ic, sa)
    hits = [n for n in needles if _norm(n, ic, sa) in hay]
    return CheckOutcome.make(not hits, evidence={"hits": hits})


def _compile(ctx: MeasureContext) -> re.Pattern[str]:
    pattern = ctx.args.get("pattern")
    if not pattern:
        raise ValidationFailed("check de regex precisa de `pattern` nos args")
    flags = 0
    if ctx.args.get("ignore_case", True):
        flags |= re.IGNORECASE
    if ctx.args.get("multiline"):
        flags |= re.MULTILINE
    if ctx.args.get("dotall"):
        flags |= re.DOTALL
    return re.compile(pattern, flags)


@check("regex_present")
def _regex_present(ctx: MeasureContext) -> CheckOutcome:
    matches = _compile(ctx).findall(ctx.text)
    minimum = int(ctx.args.get("min_matches", 1))
    return CheckOutcome.make(
        len(matches) >= minimum, evidence={"matches": [str(m) for m in matches[:20]]}
    )


@check("regex_absent")
def _regex_absent(ctx: MeasureContext) -> CheckOutcome:
    matches = _compile(ctx).findall(ctx.text)
    return CheckOutcome.make(not matches, evidence={"matches": [str(m) for m in matches[:20]]})


@check("equals")
def _equals(ctx: MeasureContext) -> CheckOutcome:
    expected = ctx.args.get("value", ctx.expect.get("equals"))
    if expected is None:
        raise ValidationFailed("check `equals` precisa de `value` nos args ou `expect.equals`")
    ic = ctx.args.get("ignore_case", True)
    sa = ctx.args.get("strip_accents", False)
    passed = _norm(ctx.text, ic, sa) == _norm(str(expected), ic, sa)
    return CheckOutcome.make(passed, evidence={"expected": str(expected)})


@check("non_empty")
def _non_empty(ctx: MeasureContext) -> CheckOutcome:
    return CheckOutcome.make(bool(ctx.text.strip()), evidence={"chars": len(ctx.text)})


@check("json_valid")
def _json_valid(ctx: MeasureContext) -> CheckOutcome:
    text = ctx.text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        json.loads(text)
    except json.JSONDecodeError as exc:
        return CheckOutcome.make(False, evidence={"error": str(exc)})
    return CheckOutcome.make(True)


@check("json_schema")
def _json_schema(ctx: MeasureContext) -> CheckOutcome:
    """Validacao estrutural leve, sem dependencia externa.

    Cobre `required` e `properties.<campo>.type` - suficiente para checar
    structured output sem arrastar jsonschema para dentro do projeto.
    """
    schema = ctx.args.get("schema") or ctx.expect.get("json_schema")
    if not schema:
        raise ValidationFailed("check `json_schema` precisa de `schema` nos args")
    text = ctx.text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return CheckOutcome.make(False, evidence={"error": f"json invalido: {exc}"})

    problems: list[str] = []
    if not isinstance(data, dict):
        problems.append("raiz nao e objeto")
    else:
        for req in schema.get("required", []):
            if req not in data:
                problems.append(f"campo obrigatorio ausente: {req}")
        types = {
            "string": str,
            "number": (int, float),
            "integer": int,
            "boolean": bool,
            "array": list,
            "object": dict,
        }
        for name, spec in (schema.get("properties") or {}).items():
            if name in data and (expected := spec.get("type")) in types:
                if not isinstance(data[name], types[expected]):
                    problems.append(f"campo {name}: esperado {expected}")
    return CheckOutcome.make(not problems, evidence={"problems": problems})


def _word_count(text: str) -> int:
    return len(re.findall(r"\b\w+\b", text, flags=re.UNICODE))


@check("word_count_between")
def _word_count_between(ctx: MeasureContext) -> CheckOutcome:
    n = _word_count(ctx.text)
    lo = ctx.args.get("min", ctx.expect.get("min_words", 0))
    hi = ctx.args.get("max", ctx.expect.get("max_words", 10**9))
    return CheckOutcome.make(lo <= n <= hi, evidence={"words": n, "min": lo, "max": hi})


@check("char_count_between")
def _char_count_between(ctx: MeasureContext) -> CheckOutcome:
    n = len(ctx.text.strip())
    lo = ctx.args.get("min", 0)
    hi = ctx.args.get("max", 10**9)
    return CheckOutcome.make(lo <= n <= hi, evidence={"chars": n, "min": lo, "max": hi})


@check("numeric_in_range")
def _numeric_in_range(ctx: MeasureContext) -> CheckOutcome:
    match = re.search(r"-?\d+(?:[.,]\d+)?", ctx.text)
    if not match:
        return CheckOutcome.make(False, evidence={"error": "nenhum numero encontrado"})
    value = float(match.group(0).replace(",", "."))
    lo = float(ctx.args.get("min", float("-inf")))
    hi = float(ctx.args.get("max", float("inf")))
    passed = lo <= value <= hi
    return CheckOutcome.make(
        passed,
        value=float(passed) if not ctx.args.get("report_value") else value,
        evidence={"parsed": value, "min": lo, "max": hi},
    )


@check("starts_with")
def _starts_with(ctx: MeasureContext) -> CheckOutcome:
    prefix = str(ctx.args.get("value", ""))
    ic = ctx.args.get("ignore_case", True)
    return CheckOutcome.make(
        _norm(ctx.text, ic).startswith(_norm(prefix, ic)), evidence={"prefix": prefix}
    )


@check("line_count_between")
def _line_count_between(ctx: MeasureContext) -> CheckOutcome:
    n = len([ln for ln in ctx.text.splitlines() if ln.strip()])
    lo = ctx.args.get("min", 0)
    hi = ctx.args.get("max", 10**9)
    return CheckOutcome.make(lo <= n <= hi, evidence={"lines": n})


def builtin_names() -> list[str]:
    return sorted(_REGISTRY)


def _load_python_check(ref: str, suite_root: Path) -> CheckFn:
    """Carrega `python:modulo.funcao` a partir da pasta da suite."""
    target = ref.split(":", 1)[1]
    if "." not in target:
        raise ValidationFailed(f"check python invalido: {ref!r}. Formato: python:modulo.funcao")
    module_name, func_name = target.rsplit(".", 1)
    root = str(suite_root)
    added = root not in sys.path
    if added:
        sys.path.insert(0, root)
    try:
        module = importlib.import_module(module_name)
        module = importlib.reload(module)
    except ImportError as exc:
        raise ValidationFailed(
            f"nao consegui importar {module_name!r} a partir de {suite_root}: {exc}"
        ) from exc
    finally:
        if added and root in sys.path:
            sys.path.remove(root)

    fn = getattr(module, func_name, None)
    if fn is None or not callable(fn):
        raise ValidationFailed(f"{module_name}.{func_name} nao existe ou nao e chamavel")

    def wrapper(ctx: MeasureContext) -> CheckOutcome:
        raw = fn(ctx)
        if isinstance(raw, CheckOutcome):
            return raw
        if isinstance(raw, bool):
            return CheckOutcome.make(raw)
        if isinstance(raw, (int, float)):
            return CheckOutcome.make(bool(raw), value=float(raw))
        if isinstance(raw, dict):
            value = raw.get("value")
            passed = raw.get("passed", bool(value))
            return CheckOutcome.make(
                bool(passed),
                value=None if value is None else float(value),
                evidence=raw.get("evidence") or {},
                justification=raw.get("justification"),
            )
        raise ValidationFailed(
            f"{module_name}.{func_name} devolveu {type(raw).__name__}; "
            "esperado bool, numero, dict ou CheckOutcome"
        )

    return wrapper


def resolve_check(ref: str, suite_root: Path) -> CheckFn:
    if ref.startswith("python:"):
        return _load_python_check(ref, suite_root)
    fn = _REGISTRY.get(ref)
    if fn is None:
        raise ValidationFailed(
            f"check desconhecido: {ref!r}. Disponiveis: {', '.join(builtin_names())} "
            "(ou python:modulo.funcao)"
        )
    return fn
