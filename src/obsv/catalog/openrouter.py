"""Fotografia minima do catalogo do gateway.

Serve para duas coisas so: estimar custo ANTES de rodar, e saber contexto e
modalidade de cada modelo. O custo real de cada attempt vem da telemetria da
propria execucao, nunca daqui - preco anunciado e preco cobrado sao coisas
diferentes.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from obsv.core.errors import ProviderError
from obsv.core.hashing import sha256_text
from obsv.core.settings import Settings, get_settings
from obsv.db.models import CatalogModelSnapshot
from obsv.db.session import utcnow_iso


@dataclass
class CatalogReport:
    observed_at: str
    models: int = 0
    inserted: int = 0
    artifact_path: str | None = None
    warnings: list[str] = field(default_factory=list)


def _as_float(value) -> float | None:
    if value in (None, "", "-1"):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed >= 0 else None


async def sync_catalog(
    session: Session,
    *,
    settings: Settings | None = None,
    client: httpx.AsyncClient | None = None,
    only_slugs: list[str] | None = None,
) -> CatalogReport:
    settings = settings or get_settings()
    settings.ensure_dirs()
    own_client = client is None
    client = client or httpx.AsyncClient(timeout=60.0)

    try:
        response = await client.get(f"{settings.base_url.rstrip('/')}/models")
        if response.status_code != 200:
            raise ProviderError(
                f"catalogo indisponivel: HTTP {response.status_code}",
                kind="http_error",
                status=response.status_code,
            )
        body = response.json()
    finally:
        if own_client:
            await client.aclose()

    payload = body.get("data") or []
    observed_at = utcnow_iso()
    raw_text = json.dumps(body, ensure_ascii=False)

    now = datetime.now(UTC)
    directory = settings.raw_dir / "openrouter" / f"{now:%Y/%m/%d}"
    directory.mkdir(parents=True, exist_ok=True)
    artifact = directory / f"models-{sha256_text(raw_text)[:16]}.json"
    artifact.write_text(raw_text, encoding="utf-8")
    try:
        artifact_rel = str(artifact.relative_to(settings.root))
    except ValueError:
        artifact_rel = str(artifact)

    report = CatalogReport(observed_at=observed_at, artifact_path=artifact_rel)
    wanted = set(only_slugs) if only_slugs else None

    for model in payload:
        slug = model.get("id")
        if not slug or (wanted and slug not in wanted):
            continue
        report.models += 1
        pricing = model.get("pricing") or {}
        architecture = model.get("architecture") or {}
        session.add(
            CatalogModelSnapshot(
                source="openrouter",
                model_slug=slug,
                name=model.get("name"),
                context_length=model.get("context_length"),
                price_prompt_usd=_as_float(pricing.get("prompt")),
                price_completion_usd=_as_float(pricing.get("completion")),
                pricing_json=pricing,
                modalities_json={
                    "input": architecture.get("input_modalities"),
                    "output": architecture.get("output_modalities"),
                    "tokenizer": architecture.get("tokenizer"),
                },
                supported_parameters_json=model.get("supported_parameters") or [],
                observed_at=observed_at,
                artifact_path=artifact_rel,
            )
        )
        report.inserted += 1

    if wanted:
        missing = wanted - {m.get("id") for m in payload}
        for slug in sorted(missing):
            report.warnings.append(f"modelo nao encontrado no catalogo: {slug}")

    session.commit()
    return report


@dataclass
class PriceChange:
    model_slug: str
    field: str
    old_value: float | None
    new_value: float | None
    old_observed_at: str
    new_observed_at: str

    @property
    def pct(self) -> float | None:
        if not self.old_value or self.new_value is None:
            return None
        return (self.new_value - self.old_value) / self.old_value * 100


def price_changes(session: Session, *, only_slugs: list[str] | None = None) -> list[PriceChange]:
    """Diff entre as duas fotografias mais recentes de cada modelo."""
    stmt = select(CatalogModelSnapshot).order_by(
        CatalogModelSnapshot.model_slug, CatalogModelSnapshot.observed_at.desc()
    )
    if only_slugs:
        stmt = stmt.where(CatalogModelSnapshot.model_slug.in_(only_slugs))

    by_slug: dict[str, list[CatalogModelSnapshot]] = {}
    for row in session.scalars(stmt):
        by_slug.setdefault(row.model_slug, []).append(row)

    changes: list[PriceChange] = []
    for slug, rows in by_slug.items():
        if len(rows) < 2:
            continue
        new, old = rows[0], rows[1]
        for field_name in ("price_prompt_usd", "price_completion_usd"):
            old_value = getattr(old, field_name)
            new_value = getattr(new, field_name)
            if old_value != new_value:
                changes.append(
                    PriceChange(
                        model_slug=slug,
                        field=field_name,
                        old_value=old_value,
                        new_value=new_value,
                        old_observed_at=old.observed_at,
                        new_observed_at=new.observed_at,
                    )
                )
    return changes
