"""Criacao e busca das entidades canonicas de identidade.

Uma regra atravessa este arquivo: `model_release` NUNCA nasce de um nome de
exibicao. So nasce de um identificador estruturado de fonte (`fabricante/modelo`,
que e um id, nao um titulo) ou de uma decisao humana na fila de revisao. E o que
a especificacao exige na secao 5.3, e e o que impede que "Claude Opus 5" e
"claude-opus-5" virem dois modelos diferentes - ou pior, que virem o mesmo sem
que ninguem tenha verificado.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from obsv.db.models import (
    ExternalSource,
    ModelCreator,
    ModelFamily,
    ModelRelease,
    SourceEntity,
)
from obsv.db.session import utcnow_iso

_SIGLAS = {"ai", "ml", "llm", "gpt", "hf", "qwq", "sd", "xai", "tts", "asr", "3d"}


def titulo(slug: str) -> str:
    """`claude-opus` -> `Claude Opus`. So para exibicao; a chave e o slug."""
    partes = []
    for parte in slug.replace("_", "-").split("-"):
        if not parte:
            continue
        partes.append(parte.upper() if parte.lower() in _SIGLAS else parte.capitalize())
    return " ".join(partes) or slug


def titulo_release(slug: str) -> str:
    """`4-5` -> `4.5`; `5-fast` -> `5 Fast`. Numeros vizinhos voltam a ser versao."""
    partes: list[str] = []
    for parte in slug.split("-"):
        if not parte:
            continue
        if parte.isdigit() and partes and partes[-1].replace(".", "").isdigit():
            partes[-1] = f"{partes[-1]}.{parte}"
        elif parte.isdigit() or parte[0].isdigit():
            partes.append(parte)
        else:
            partes.append(titulo(parte))
    return " ".join(partes)


def canonical_key(creator_slug: str, family_slug: str, release_slug: str) -> str:
    if not release_slug:
        return f"{creator_slug}/{family_slug}"
    return f"{creator_slug}/{family_slug}/{release_slug}"


def get_or_create_creator(session: Session, slug: str, name: str | None = None) -> ModelCreator:
    row = session.scalar(select(ModelCreator).where(ModelCreator.slug == slug))
    if row is None:
        row = ModelCreator(slug=slug, name=name or titulo(slug), created_at=utcnow_iso())
        session.add(row)
        session.flush()
    return row


def get_or_create_family(
    session: Session, creator: ModelCreator, slug: str, name: str | None = None
) -> ModelFamily:
    row = session.scalar(
        select(ModelFamily).where(ModelFamily.creator_id == creator.id, ModelFamily.slug == slug)
    )
    if row is None:
        row = ModelFamily(
            creator_id=creator.id,
            slug=slug,
            name=name or titulo(slug),
            created_at=utcnow_iso(),
        )
        session.add(row)
        session.flush()
    return row


def get_or_create_release(
    session: Session,
    family: ModelFamily,
    release_slug: str,
    *,
    created_by: str = "backfill",
    context_length: int | None = None,
) -> ModelRelease:
    """O nome de exibicao e NOSSO, derivado da chave canonica.

    Cada fonte escreve o nome do seu jeito - uma chama de "OpenAI: GPT-5.2 Chat"
    e outra so de "openai". Herdar o nome da primeira fonte que chegou faria o
    catalogo depender da ordem da coleta. Os nomes das fontes continuam todos
    guardados, em `source_entity.display_name` e em `model_alias.alias_text`.
    """
    row = session.scalar(
        select(ModelRelease).where(
            ModelRelease.family_id == family.id, ModelRelease.release_slug == release_slug
        )
    )
    if row is None:
        chave = canonical_key(family.creator.slug, family.slug, release_slug)
        row = ModelRelease(
            family_id=family.id,
            canonical_key=chave,
            release_slug=release_slug,
            display_name=f"{family.name} {titulo_release(release_slug)}".strip(),
            version_label=release_slug or None,
            context_length=context_length,
            created_by=created_by,
            created_at=utcnow_iso(),
        )
        session.add(row)
        session.flush()
    elif context_length and not row.context_length:
        row.context_length = context_length
    return row


def get_or_create_entity(
    session: Session,
    source: ExternalSource,
    entity_id: str,
    *,
    entity_type: str = "model",
    display_name: str | None = None,
    payload: dict | None = None,
) -> SourceEntity:
    """O id da fonte, guardado sem traducao - inclusive quando muda de nome."""
    row = session.scalar(
        select(SourceEntity).where(
            SourceEntity.source_id == source.id,
            SourceEntity.entity_type == entity_type,
            SourceEntity.entity_id == entity_id,
        )
    )
    agora = utcnow_iso()
    if row is None:
        row = SourceEntity(
            source_id=source.id,
            entity_type=entity_type,
            entity_id=entity_id,
            display_name=display_name,
            payload_json=payload or {},
            first_seen_at=agora,
            last_seen_at=agora,
        )
        session.add(row)
        session.flush()
    else:
        row.last_seen_at = agora
        if display_name:
            row.display_name = display_name
    return row


def releases_da_familia(
    session: Session, creator_slug: str, family_slug: str
) -> list[ModelRelease]:
    return list(
        session.scalars(
            select(ModelRelease)
            .join(ModelFamily, ModelRelease.family_id == ModelFamily.id)
            .join(ModelCreator, ModelFamily.creator_id == ModelCreator.id)
            .where(ModelCreator.slug == creator_slug, ModelFamily.slug == family_slug)
        )
    )


def releases_por_familia(session: Session) -> dict[tuple[str, str], list[ModelRelease]]:
    """Indice (familia, release) -> releases, para casar nome sem fabricante."""
    indice: dict[tuple[str, str], list[ModelRelease]] = {}
    for release in session.scalars(select(ModelRelease)):
        indice.setdefault((release.family.slug, release.release_slug), []).append(release)
    return indice
