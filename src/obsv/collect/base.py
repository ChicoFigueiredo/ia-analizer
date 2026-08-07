"""Base dos coletores de fontes publicas.

Regra unica e inegociavel: todo numero que entra aqui aponta para um artefato
bruto com sha256 no disco. Sem isso, "de onde veio esse valor?" nao tem
resposta - e um observatorio que nao responde isso e so mais uma tabela.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from obsv.core.errors import ProviderError
from obsv.core.hashing import sha256_bytes
from obsv.core.settings import Settings, get_settings
from obsv.db.models import ExternalSource, SourceArtifact
from obsv.db.session import utcnow_iso

PARSER_VERSION = "obsv-collect/0.1.0"


@dataclass(frozen=True)
class SourceSpec:
    """Registro de uma fonte. Mora no codigo e e reaplicado no banco a cada coleta.

    `requires_auth` + `auth_env_var` existem para que uma fonte sem credencial
    apareca como NEEDS_AUTH em vez de sumir da lista: ausencia silenciosa e o
    que faz alguem achar que o observatorio ja cobre tudo.
    """

    slug: str
    name: str
    source_type: str
    base_url: str
    terms_url: str | None = None
    attribution_required: bool = True
    attribution_text: str | None = None
    notes: str | None = None
    access_method: str = "api_oficial"
    requires_auth: bool = False
    auth_env_var: str | None = None
    license: str | None = None
    rate_limit_note: str | None = None
    cadence_seconds: int | None = None
    stale_after_seconds: int | None = None
    enabled: bool = True


@dataclass
class CollectReport:
    source: str
    fetched_at: str
    changed: bool = False
    artifact_path: str | None = None
    artifact_sha256: str | None = None
    records: int = 0
    inserted: int = 0
    warnings: list[str] = field(default_factory=list)


def get_or_create_source(session: Session, spec: SourceSpec) -> ExternalSource:
    row = session.scalar(select(ExternalSource).where(ExternalSource.slug == spec.slug))
    if row is None:
        row = ExternalSource(slug=spec.slug, name=spec.name, source_type=spec.source_type)
        session.add(row)
    # Metadados da fonte moram no codigo: reaplicar mantem o banco alinhado.
    row.name = spec.name
    row.source_type = spec.source_type
    row.base_url = spec.base_url
    row.terms_url = spec.terms_url
    row.attribution_required = spec.attribution_required
    row.attribution_text = spec.attribution_text
    row.notes = spec.notes
    row.access_method = spec.access_method
    row.requires_auth = spec.requires_auth
    row.auth_env_var = spec.auth_env_var
    row.license = spec.license
    row.rate_limit_note = spec.rate_limit_note
    row.cadence_seconds = spec.cadence_seconds
    row.stale_after_seconds = spec.stale_after_seconds
    session.flush()
    return row


async def fetch_artifact(
    session: Session,
    source: ExternalSource,
    url: str,
    *,
    client: httpx.AsyncClient,
    settings: Settings | None = None,
) -> tuple[SourceArtifact, bytes, bool]:
    """Baixa, guarda e devolve (artefato, conteudo, mudou?).

    Conteudo identico ao ultimo nao vira artefato novo - `collect` pode rodar
    de hora em hora sem inflar o disco nem duplicar observacoes.
    """
    settings = settings or get_settings()
    settings.ensure_dirs()

    response = await client.get(url, follow_redirects=True)
    if response.status_code != 200:
        raise ProviderError(
            f"{source.slug}: HTTP {response.status_code} em {url}",
            kind="http_error",
            status=response.status_code,
        )

    content = response.content
    digest = sha256_bytes(content)

    existing = session.scalar(
        select(SourceArtifact).where(
            SourceArtifact.source_id == source.id, SourceArtifact.sha256 == digest
        )
    )
    if existing is not None:
        return existing, content, False

    now = datetime.now(UTC)
    directory = settings.raw_dir / source.slug / f"{now:%Y/%m/%d}"
    directory.mkdir(parents=True, exist_ok=True)
    suffix = ".json" if "json" in (response.headers.get("content-type") or "") else ".txt"
    path = directory / f"{digest[:16]}{suffix}"
    path.write_bytes(content)
    try:
        storage_path = str(path.relative_to(settings.root))
    except ValueError:
        storage_path = str(path)

    artifact = SourceArtifact(
        source_id=source.id,
        source_url=url,
        fetched_at=utcnow_iso(),
        http_status=response.status_code,
        etag=response.headers.get("etag"),
        last_modified=response.headers.get("last-modified"),
        sha256=digest,
        size_bytes=len(content),
        mime_type=response.headers.get("content-type"),
        storage_path=storage_path,
        parser_version=PARSER_VERSION,
    )
    session.add(artifact)
    session.flush()
    return artifact, content, True


def releases_aprovados(session: Session, source_id: int) -> dict[str, int]:
    """alias exato -> release canonico, so o que ja foi aprovado.

    Serve para ligar preco e endpoint a identidade quando ela ja existe. Sem
    alias aprovado, o preco entra sem release - e melhor um preco orfao do que
    um preco pendurado no modelo errado.
    """
    from obsv.db.models import ModelAlias

    linhas = session.scalars(
        select(ModelAlias).where(
            ModelAlias.source_id == source_id,
            ModelAlias.review_status == "aprovado",
            ModelAlias.model_release_id.is_not(None),
        )
    )
    return {alias.alias_text: alias.model_release_id for alias in linhas}


def normalize_ref(raw: str) -> str:
    """Forma comparavel de um identificador de modelo.

    NAO e resolucao de identidade - so baixa a caixa e uniformiza separadores,
    para que a sugestao de casamento com o catalogo tenha em que se apoiar.
    """
    out = raw.strip().lower()
    for char in (" ", "_"):
        out = out.replace(char, "-")
    return out


def as_float(value: Any) -> float | None:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None
