"""Leitura do catalogo ja coletado.

A escrita mora em `obsv.collect`. Aqui so se consulta o que ja foi coletado -
por isso nada neste modulo toca a rede.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from obsv.db.models import CatalogModelSnapshot


@dataclass
class PriceChange:
    model_slug: str
    source: str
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


def _snapshots_by_slug(
    session: Session, *, source: str | None = None, only_slugs: list[str] | None = None
) -> dict[tuple[str, str], list[CatalogModelSnapshot]]:
    stmt = select(CatalogModelSnapshot).order_by(
        CatalogModelSnapshot.model_slug, CatalogModelSnapshot.observed_at.desc()
    )
    if source:
        stmt = stmt.where(CatalogModelSnapshot.source == source)
    if only_slugs:
        stmt = stmt.where(CatalogModelSnapshot.model_slug.in_(only_slugs))

    grouped: dict[tuple[str, str], list[CatalogModelSnapshot]] = {}
    for row in session.scalars(stmt):
        grouped.setdefault((row.source, row.model_slug), []).append(row)
    return grouped


def latest_catalog(
    session: Session, *, source: str | None = None, search: str | None = None
) -> list[CatalogModelSnapshot]:
    """Fotografia mais recente de cada modelo."""
    grouped = _snapshots_by_slug(session, source=source)
    rows = [items[0] for items in grouped.values()]
    if search:
        needle = search.lower()
        rows = [
            r for r in rows if needle in r.model_slug.lower() or needle in (r.name or "").lower()
        ]
    return sorted(rows, key=lambda r: (r.source, r.model_slug))


def catalog_sources(session: Session) -> list[tuple[str, int, str]]:
    """(fonte, modelos, observado_em) da fotografia mais recente de cada fonte."""
    rows = session.execute(
        select(
            CatalogModelSnapshot.source,
            func.count(func.distinct(CatalogModelSnapshot.model_slug)),
            func.max(CatalogModelSnapshot.observed_at),
        ).group_by(CatalogModelSnapshot.source)
    ).all()
    return [(source, count, observed) for source, count, observed in rows]


def price_changes(
    session: Session, *, only_slugs: list[str] | None = None, source: str | None = None
) -> list[PriceChange]:
    """Diff entre as duas fotografias mais recentes de cada modelo."""
    changes: list[PriceChange] = []
    for (src, slug), rows in _snapshots_by_slug(
        session, source=source, only_slugs=only_slugs
    ).items():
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
                        source=src,
                        field=field_name,
                        old_value=old_value,
                        new_value=new_value,
                        old_observed_at=old.observed_at,
                        new_observed_at=new.observed_at,
                    )
                )
    return sorted(changes, key=lambda c: c.model_slug)
