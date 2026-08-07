"""Identidade canonica de modelos.

Nao existe nomenclatura universal entre as fontes. Este pacote adota uma
identidade interna (`creator/family/release`) e guarda TODO nome que cada fonte
usa numa tabela de aliases - sem jogar nenhum fora e sem fundir nada que nao
tenha evidencia.
"""

from obsv.identity.backfill import BackfillReport, backfill, get_or_create_alias
from obsv.identity.parse import ParsedAlias, normalize_alias, parse_alias
from obsv.identity.queries import (
    ModeloResumo,
    alias_de_release,
    endpoints_do_release,
    fila_de_revisao,
    lista_modelos,
    perfil_do_modelo,
    repositorios_do_release,
)
from obsv.identity.registry import (
    canonical_key,
    get_or_create_creator,
    get_or_create_entity,
    get_or_create_family,
    get_or_create_release,
)
from obsv.identity.resolve import (
    AUTO_APROVACAO,
    DECISOES,
    Proposal,
    apply_decision,
    propose,
    register_structured,
    resolve_alias,
)

__all__ = [
    "AUTO_APROVACAO",
    "DECISOES",
    "BackfillReport",
    "ModeloResumo",
    "ParsedAlias",
    "Proposal",
    "alias_de_release",
    "apply_decision",
    "backfill",
    "canonical_key",
    "endpoints_do_release",
    "fila_de_revisao",
    "get_or_create_alias",
    "get_or_create_creator",
    "get_or_create_entity",
    "get_or_create_family",
    "get_or_create_release",
    "lista_modelos",
    "normalize_alias",
    "parse_alias",
    "perfil_do_modelo",
    "propose",
    "repositorios_do_release",
    "register_structured",
    "resolve_alias",
]
