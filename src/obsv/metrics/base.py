from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from obsv.authoring.loader import LoadedSuite
from obsv.authoring.schema import CaseSpec
from obsv.db.models import Attempt


@dataclass
class MeasureContext:
    attempt: Attempt
    case: CaseSpec
    metric: Any
    suite: LoadedSuite

    @property
    def text(self) -> str:
        return self.attempt.response_text or ""

    @property
    def args(self) -> dict[str, Any]:
        return getattr(self.metric, "args", {}) or {}

    @property
    def expect(self) -> dict[str, Any]:
        return self.case.expect or {}


@dataclass
class MeasurementResult:
    metric_key: str
    measurer_type: str
    measurer_ref: str
    value_raw: float | None = None
    value_text: str | None = None
    passed: bool | None = None
    scale_min: float | None = None
    scale_max: float | None = None
    higher_is_better: bool = True
    justification: str | None = None
    evidence: dict[str, Any] = field(default_factory=dict)
    cost_usd: float | None = None
    error: str | None = None
