"""Casamento de alias com release canonico.

A ordem das estrategias e a da secao 5.5 da especificacao, da mais forte para a
mais fraca. Duas regras nao negociaveis:

1. Nada e fundido sem confianca E rastreabilidade. Abaixo do limiar, o alias
   fica sem release e vai para a fila - um alias orfao e melhor do que um
   casamento errado apresentado como verdade.
2. Proposta nao e decisao. `propose()` e somente leitura; quem grava vinculo
   canonico e o backfill deterministico (com id estruturado) ou uma pessoa na
   fila. O agente so consegue chegar ate `identity_candidate`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from difflib import SequenceMatcher

from sqlalchemy import select
from sqlalchemy.orm import Session

from obsv.core.errors import ValidationFailed
from obsv.db.models import IdentityCandidate, IdentityReview, ModelAlias, ModelRelease
from obsv.db.session import utcnow_iso
from obsv.identity.parse import ParsedAlias, parse_alias, separa_data
from obsv.identity.registry import (
    canonical_key,
    get_or_create_creator,
    get_or_create_family,
    get_or_create_release,
    releases_da_familia,
    releases_por_familia,
)

# Confianca >= 0,98 com regra deterministica confirmando: aprovacao automatica.
# Entre 0,80 e 0,98: revisao. Abaixo: revisao obrigatoria. (secao 13.5)
AUTO_APROVACAO = 0.98
PISO_SIMILARIDADE = 0.85

DECISOES = ("aprovar", "rejeitar", "adiar")


@dataclass(frozen=True)
class Proposal:
    proposed_key: str | None
    release_id: int | None
    confidence: float
    method: str
    rationale: str
    evidence: dict = field(default_factory=dict)


def propose(session: Session, parsed: ParsedAlias) -> list[Proposal]:
    """Candidatos para um nome ja lido. Somente leitura."""
    if parsed.creator_slug:
        chave = parsed.canonical_key()
        release = session.scalar(select(ModelRelease).where(ModelRelease.canonical_key == chave))
        if release is not None:
            return [
                Proposal(
                    proposed_key=chave,
                    release_id=release.id,
                    confidence=0.99,
                    method="id_estruturado_da_fonte",
                    rationale=(
                        "a fonte publica o identificador no formato fabricante/modelo, "
                        "que e um id e nao um nome de exibicao"
                    ),
                    evidence={"alias": parsed.raw, "chave": chave},
                )
            ]

    indice = releases_por_familia(session)
    exatos = indice.get((parsed.family_slug, parsed.release_slug), [])
    if len(exatos) == 1:
        release = exatos[0]
        return [
            Proposal(
                proposed_key=release.canonical_key,
                release_id=release.id,
                confidence=0.98,
                method="familia_release_unico",
                rationale=(
                    f"familia {parsed.family_slug!r} e release {parsed.release_slug!r} "
                    "batem com exatamente um release conhecido"
                ),
                evidence={"alias": parsed.raw, "chave": release.canonical_key},
            )
        ]
    if len(exatos) > 1:
        # Fabricantes diferentes com a mesma familia e release: casar aqui seria
        # escolher no cara ou coroa. Vai para a fila com as alternativas.
        return [
            Proposal(
                proposed_key=release.canonical_key,
                release_id=release.id,
                confidence=0.60,
                method="familia_release_ambiguo",
                rationale=(
                    f"{len(exatos)} releases compartilham familia e versao; "
                    "sem o fabricante no nome nao da para decidir"
                ),
                evidence={
                    "alias": parsed.raw,
                    "alternativas": [r.canonical_key for r in exatos],
                },
            )
            for release in exatos
        ]

    alvo = parsed.key_sem_fabricante
    melhores: list[Proposal] = []
    for release in session.scalars(select(ModelRelease)):
        candidato = (
            f"{release.family.slug}/{release.release_slug}"
            if release.release_slug
            else release.family.slug
        )
        razao = SequenceMatcher(None, alvo, candidato).ratio()
        if razao >= PISO_SIMILARIDADE:
            melhores.append(
                Proposal(
                    proposed_key=release.canonical_key,
                    release_id=release.id,
                    # Similaridade textual nunca chega ao limiar de aprovacao
                    # automatica: parecido nao e igual.
                    confidence=round(min(razao, 0.90), 4),
                    method="similaridade_textual",
                    rationale=f"semelhanca {razao:.2f} entre {alvo!r} e {candidato!r}",
                    evidence={"alias": parsed.raw, "razao": round(razao, 4)},
                )
            )
    melhores.sort(key=lambda p: p.confidence, reverse=True)
    return melhores[:3]


def register_structured(
    session: Session,
    parsed: ParsedAlias,
    *,
    context_length: int | None = None,
    created_by: str = "backfill",
) -> ModelRelease:
    """Cria o release a partir de um id ESTRUTURADO da fonte.

    Unico caminho automatico para nascer um release canonico. Exige fabricante
    explicito no identificador - se a fonte nao diz quem fez, o observatorio nao
    inventa.
    """
    if not parsed.creator_slug:
        raise ValidationFailed(
            f"{parsed.raw!r} nao traz fabricante no identificador; "
            "criar release canonico a partir disso seria adivinhar."
        )
    creator = get_or_create_creator(session, parsed.creator_slug)
    family = get_or_create_family(session, creator, parsed.family_slug)
    release = get_or_create_release(
        session,
        family,
        parsed.release_slug,
        created_by=created_by,
        context_length=context_length,
    )
    _, data = separa_data(parsed.release_slug)
    if data and not release.release_date:
        release.release_date = data
    return release


def variantes_datadas(session: Session, parsed: ParsedAlias) -> list[ModelRelease]:
    """Releases da mesma familia que diferem so pela data no identificador.

    Vale nos dois sentidos: o nome datado chegando depois do liso, e o liso
    chegando depois do datado.
    """
    if not parsed.creator_slug or not parsed.release_slug:
        return []
    irmaos = releases_da_familia(session, parsed.creator_slug, parsed.family_slug)
    if any(r.release_slug == parsed.release_slug for r in irmaos):
        return []  # o proprio release ja existe: nao ha o que perguntar

    base, data = separa_data(parsed.release_slug)
    saida = []
    for release in irmaos:
        outra_base, outra_data = separa_data(release.release_slug)
        if data and not outra_data and release.release_slug == base:
            saida.append(release)
        elif outra_data and not data and outra_base == parsed.release_slug:
            saida.append(release)
    return saida


def _grava_candidatos(session: Session, alias: ModelAlias, propostas: list[Proposal]) -> None:
    existentes = {
        (c.match_method, c.proposed_key)
        for c in session.scalars(
            select(IdentityCandidate).where(IdentityCandidate.alias_id == alias.id)
        )
    }
    for proposta in propostas:
        if (proposta.method, proposta.proposed_key) in existentes:
            continue
        session.add(
            IdentityCandidate(
                alias_id=alias.id,
                model_release_id=proposta.release_id,
                proposed_key=proposta.proposed_key,
                confidence=proposta.confidence,
                match_method=proposta.method,
                rationale=proposta.rationale,
                evidence_json=proposta.evidence,
                created_at=utcnow_iso(),
            )
        )
    session.flush()


def resolve_alias(
    session: Session,
    alias: ModelAlias,
    *,
    permitir_criar: bool = False,
    context_length: int | None = None,
) -> list[Proposal]:
    """Propoe, registra candidatos e aprova apenas o que a regra permite."""
    parsed = parse_alias(alias.alias_text)
    alias.is_temporal = parsed.is_temporal
    alias.hints_json = dict(parsed.hints)

    if alias.review_status == "aprovado" and alias.model_release_id is not None:
        return []

    datadas = variantes_datadas(session, parsed)
    if datadas:
        # `claude-opus-4-5` e `claude-opus-4-5-20251101` provavelmente sao a
        # mesma versao - e "provavelmente" e exatamente o que a fila existe para
        # resolver. Criar o segundo release aqui duplicaria o catalogo; fundir
        # sem confirmacao inventaria identidade.
        propostas = [
            Proposal(
                proposed_key=outro.canonical_key,
                release_id=outro.id,
                confidence=0.90,
                method="variante_datada",
                rationale=(
                    f"{parsed.normalized!r} e {outro.canonical_key!r} diferem apenas pela "
                    "data no identificador; so o fabricante sabe se e a mesma versao"
                ),
                evidence={"alias": parsed.raw, "chave": outro.canonical_key},
            )
            for outro in datadas
        ]
        _grava_candidatos(session, alias, propostas)
        alias.confidence = propostas[0].confidence
        alias.match_method = propostas[0].method
        alias.review_status = "pendente"
        alias.note = propostas[0].rationale
        return propostas

    if permitir_criar and parsed.creator_slug and not parsed.is_temporal:
        release = register_structured(session, parsed, context_length=context_length)
        propostas = [
            Proposal(
                proposed_key=release.canonical_key,
                release_id=release.id,
                confidence=0.99,
                method="id_estruturado_da_fonte",
                rationale=(
                    "identificador estruturado da fonte (fabricante/modelo); "
                    "release criado ou reaproveitado"
                ),
                evidence={"alias": alias.alias_text, "chave": release.canonical_key},
            )
        ]
    else:
        propostas = propose(session, parsed)

    _grava_candidatos(session, alias, propostas)

    melhor = propostas[0] if propostas else None
    if melhor is None:
        alias.confidence = None
        alias.match_method = None
        alias.review_status = "pendente"
        alias.note = "nenhum release conhecido corresponde a este nome"
        return propostas

    alias.confidence = melhor.confidence
    alias.match_method = melhor.method

    unico = len(propostas) == 1
    if parsed.is_temporal:
        # `latest` aponta para releases diferentes ao longo do tempo. Vincular
        # sozinho congelaria um apontamento movel como se fosse identidade.
        alias.review_status = "pendente"
        alias.note = "alias temporal: aponta para releases diferentes conforme a data"
    elif unico and melhor.confidence >= AUTO_APROVACAO:
        alias.model_release_id = melhor.release_id
        alias.review_status = "aprovado"
        alias.reviewed_by = "regra-deterministica"
        alias.reviewed_at = utcnow_iso()
        alias.valid_from = alias.valid_from or utcnow_iso()
        alias.note = None
    else:
        alias.review_status = "pendente"
        alias.note = melhor.rationale
    return propostas


def apply_decision(
    session: Session,
    alias_id: int,
    *,
    decisao: str,
    release_id: int | None = None,
    reviewer: str = "local",
    note: str | None = None,
) -> ModelAlias:
    """Decisao humana sobre um alias. Append-only: a decisao fica registrada."""
    if decisao not in DECISOES:
        raise ValidationFailed(f"decisao deve ser uma de {DECISOES}, veio {decisao!r}")

    alias = session.get(ModelAlias, alias_id)
    if alias is None:
        raise ValidationFailed(f"alias {alias_id} nao encontrado")

    if decisao == "aprovar":
        if release_id is None:
            raise ValidationFailed("aprovar exige o release escolhido")
        release = session.get(ModelRelease, release_id)
        if release is None:
            raise ValidationFailed(f"release {release_id} nao encontrado")
        alias.model_release_id = release.id
        alias.review_status = "aprovado"
        alias.valid_from = alias.valid_from or utcnow_iso()
    elif decisao == "rejeitar":
        alias.model_release_id = None
        alias.review_status = "rejeitado"
    else:
        alias.review_status = "adiado"

    alias.reviewed_by = reviewer
    alias.reviewed_at = utcnow_iso()
    alias.note = note or alias.note

    session.add(
        IdentityReview(
            alias_id=alias.id,
            decision=decisao,
            model_release_id=alias.model_release_id,
            reviewer=reviewer,
            note=note,
            created_at=utcnow_iso(),
        )
    )
    session.flush()
    return alias


def canonical_key_de(parsed: ParsedAlias) -> str | None:
    if not parsed.creator_slug:
        return None
    return canonical_key(parsed.creator_slug, parsed.family_slug, parsed.release_slug)
