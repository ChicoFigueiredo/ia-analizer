"""Coletor do Hugging Face Hub - pesos abertos, licenca e linhagem.

Duas regras que este coletor nao quebra:

1. **Commit SHA em toda fotografia.** A especificacao e explicita: nunca usar
   apenas `main` como referencia historica. `main` de hoje nao e o `main` de
   ontem, e um numero atribuido ao commit errado e um numero errado.

2. **O repositorio nao cria identidade canonica.** `deepseek-ai/DeepSeek-V3` no
   Hub e `deepseek/deepseek-chat-v3` no gateway sao provavelmente o mesmo
   modelo - e "provavelmente" e o que a fila de identidade existe para resolver.
   O coletor grava o alias e deixa a heuristica propor; nunca funde sozinho.

A lista de repositorios e explicita, em `sources-watch.yaml`. O Hub tem mais de
um milhao de repositorios: varrer tudo nao e coleta, e ruido.
"""

from __future__ import annotations

import json
import os

import httpx
import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from obsv.collect.base import (
    CollectReport,
    SourceSpec,
    fetch_artifact,
    get_or_create_source,
)
from obsv.core.errors import ValidationFailed
from obsv.core.settings import Settings, get_settings
from obsv.db.models import ModelRelease, RepoSnapshot
from obsv.db.session import utcnow_iso

SPEC = SourceSpec(
    slug="huggingface",
    name="Hugging Face Hub",
    source_type="api_oficial",
    base_url="https://huggingface.co/api",
    terms_url="https://huggingface.co/docs/hub/api",
    attribution_required=False,
    attribution_text="Metadados de repositório do Hugging Face Hub.",
    access_method="api_oficial",
    requires_auth=False,
    auth_env_var="HF_TOKEN",
    cadence_seconds=86_400,
    notes="Pesos abertos, licença, lineage e commit SHA dos repositórios monitorados.",
)

WATCH_FILE = "sources-watch.yaml"
LIMITE_PADRAO = 40


def repositorios_monitorados(root) -> list[str]:
    """Le a lista explicita de repositorios. Ausente = nada a coletar."""
    caminho = root / WATCH_FILE
    if not caminho.exists():
        return []
    try:
        dados = yaml.safe_load(caminho.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ValidationFailed(f"{WATCH_FILE} invalido: {exc}") from exc
    bloco = (dados.get("huggingface") or {}).get("repos") or []
    if not isinstance(bloco, list):
        raise ValidationFailed(f"{WATCH_FILE}: huggingface.repos precisa ser uma lista")
    return [str(item).strip() for item in bloco if str(item).strip()]


def _licenca(dados: dict) -> str | None:
    card = dados.get("cardData") or {}
    if card.get("license"):
        return str(card["license"])
    # O Hub tambem publica a licenca como tag `license:mit`.
    for tag in dados.get("tags") or []:
        if isinstance(tag, str) and tag.startswith("license:"):
            return tag.split(":", 1)[1]
    return None


def _lista(valor) -> list:
    if valor is None:
        return []
    return list(valor) if isinstance(valor, list) else [valor]


def _parametros(dados: dict) -> int | None:
    total = (dados.get("safetensors") or {}).get("total")
    try:
        return int(total)
    except (TypeError, ValueError):
        return None


def _release_do_repo(session: Session, source_id: int, repo_id: str) -> int | None:
    from obsv.db.models import ModelAlias

    alias = session.scalar(
        select(ModelAlias).where(
            ModelAlias.source_id == source_id,
            ModelAlias.alias_text == repo_id,
            ModelAlias.review_status == "aprovado",
        )
    )
    return alias.model_release_id if alias else None


def _enriquece_release(session: Session, release_id: int, linha: RepoSnapshot) -> None:
    """O repositorio e a fonte do autor sobre licenca e tamanho.

    So preenche o que estiver vazio: nao sobrescreve o que ja foi decidido nem o
    que outra fonte ja tinha afirmado.
    """
    release = session.get(ModelRelease, release_id)
    if release is None:
        return
    if release.open_weight is None:
        release.open_weight = True
    if not release.license and linha.license:
        release.license = linha.license
    if not release.parameter_count and linha.parameter_count:
        release.parameter_count = linha.parameter_count


async def collect_huggingface(
    session: Session,
    *,
    settings: Settings | None = None,
    client: httpx.AsyncClient | None = None,
    only_slugs: list[str] | None = None,
    limit: int = LIMITE_PADRAO,
    base_url: str | None = None,
) -> CollectReport:
    settings = settings or get_settings()
    base = (base_url or SPEC.base_url).rstrip("/")

    token = os.getenv("HF_TOKEN")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    own_client = client is None
    client = client or httpx.AsyncClient(timeout=60.0, headers=headers)

    source = get_or_create_source(session, SPEC)
    report = CollectReport(source=SPEC.slug, fetched_at=utcnow_iso())

    alvos = list(only_slugs or repositorios_monitorados(settings.root))
    if not alvos:
        report.warnings.append(
            f"nenhum repositorio monitorado. Liste-os em {WATCH_FILE} "
            "(huggingface.repos) - o Hub tem mais de um milhao, varrer tudo seria ruido."
        )
        if own_client:
            await client.aclose()
        return report

    cortados = max(0, len(alvos) - limit)
    if cortados:
        report.warnings.append(
            f"{cortados} repositorios ficaram de fora deste lote (limite {limit})."
        )
    alvos = alvos[:limit]

    agora = utcnow_iso()
    try:
        for repo_id in alvos:
            url = f"{base}/models/{repo_id}"
            try:
                artifact, content, changed = await fetch_artifact(
                    session, source, url, client=client, settings=settings
                )
            except Exception as exc:  # noqa: BLE001 - um repo nao derruba o lote
                report.warnings.append(f"{repo_id}: {exc}")
                continue

            report.records += 1
            report.artifact_path = artifact.storage_path
            report.artifact_sha256 = artifact.sha256
            report.changed = report.changed or changed
            if not changed:
                continue

            dados = json.loads(content)
            card = dados.get("cardData") or {}
            revisao = dados.get("sha")
            if not revisao:
                # Sem commit, a fotografia nao seria historicamente confiavel.
                report.warnings.append(f"{repo_id}: resposta sem commit SHA; ignorado")
                continue

            release_id = _release_do_repo(session, source.id, repo_id)
            linha = RepoSnapshot(
                source_id=source.id,
                source_artifact_id=artifact.id,
                model_release_id=release_id,
                repo_id=dados.get("id") or repo_id,
                revision=revisao,
                author=dados.get("author"),
                created_at_source=dados.get("createdAt"),
                last_modified=dados.get("lastModified"),
                downloads=dados.get("downloads"),
                likes=dados.get("likes"),
                pipeline_tag=dados.get("pipeline_tag"),
                library=dados.get("library_name"),
                license=_licenca(dados),
                gated=bool(dados.get("gated")),
                private=bool(dados.get("private")),
                parameter_count=_parametros(dados),
                languages_json=_lista(card.get("language")),
                datasets_json=_lista(card.get("datasets")),
                tags_json=list(dados.get("tags") or []),
                dtypes_json=(dados.get("safetensors") or {}).get("parameters") or {},
                base_model_json=_lista(card.get("base_model")),
                base_model_relation=card.get("base_model_relation"),
                card_json=card,
                observed_at=agora,
            )
            session.add(linha)
            session.flush()
            report.inserted += 1

            # O repo id e mais um nome do modelo. Entra como alias para a
            # heuristica propor - nunca como identidade resolvida.
            from obsv.identity import get_or_create_alias, resolve_alias

            alias, _novo = get_or_create_alias(session, source, linha.repo_id)
            resolve_alias(session, alias, permitir_criar=False)
            if alias.model_release_id and linha.model_release_id is None:
                linha.model_release_id = alias.model_release_id
            if linha.model_release_id:
                _enriquece_release(session, linha.model_release_id, linha)

            if linha.base_model_json and not linha.base_model_relation:
                report.warnings.append(
                    f"{repo_id}: declara base_model sem base_model_relation; "
                    "a linhagem fica registrada sem tipo"
                )
        session.commit()
    finally:
        if own_client:
            await client.aclose()

    return report
