"""Leitura de um nome de modelo - sem decidir identidade.

Este modulo separa, de um texto qualquer, o que E identidade do modelo
(fabricante, familia, release) do que NAO e:

  esforco de raciocinio  -> configuracao de execucao
  harness                -> configuracao de execucao
  quantizacao            -> endpoint/artefato
  service tier           -> endpoint/configuracao
  `latest`               -> alias temporal, nunca release

Nada aqui grava no banco. Separar leitura de decisao e o que permite testar a
regra sem fixture de banco - e o que impede que um palpite vire verdade.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# `max`, `xhigh`, `high`, `medium`, `low` normalmente sao configuracao, nao nome.
EFFORT_TOKENS = frozenset({"max", "xhigh", "high", "medium", "low", "minimal"})

# Quantizacao pertence ao endpoint ou ao artefato, nunca a familia do modelo.
QUANT_TOKENS = frozenset(
    {
        "fp32", "fp16", "fp8", "bf16", "int8", "int4", "mxfp4",
        "q2", "q3", "q4", "q5", "q6", "q8",
        "awq", "gptq", "gguf", "exl2",
    }
)  # fmt: skip

# Harness nao pertence ao modelo.
HARNESS_TOKENS = frozenset(
    {"mini-swe-agent", "swe-agent", "openhands", "aider", "codex", "claude-code", "cline"}
)

# Roteamento e tier: dizem por onde a chamada passou, nao quem e o modelo.
TIER_TOKENS = frozenset({"nitro", "floor", "free", "online", "priority", "standard", "flex"})

# Alias temporal: aponta para releases diferentes ao longo do tempo.
TEMPORAL_TOKENS = frozenset({"latest", "newest", "current"})

# Sufixos apos `:` que sao raciocinio, nao release.
REASONING_SUFFIXES = frozenset({"thinking", "reasoning"})

_VERSION = re.compile(r"^(?:v?\d+(?:[._]\d+)*[a-z]?|\d{4}-\d{2}-\d{2}|\d{6,8})$")
_DASHES = re.compile(r"-{2,}")
_DATA_COMPACTA = re.compile(r"^(.+?)-(\d{4})(\d{2})(\d{2})$")
_DATA_ISO = re.compile(r"^(.+?)-(\d{4})-(\d{2})-(\d{2})$")


def separa_data(release_slug: str) -> tuple[str, str | None]:
    """`4-5-20251101` -> (`4-5`, `2025-11-01`).

    Um id datado do fabricante e quase sempre a mesma versao que o id sem data
    - mas "quase sempre" nao e evidencia. Separar aqui permite PERGUNTAR, em vez
    de fundir ou duplicar em silencio.
    """
    for padrao in (_DATA_ISO, _DATA_COMPACTA):
        match = padrao.match(release_slug)
        if not match:
            continue
        base, ano, mes, dia = match.groups()
        if 2020 <= int(ano) <= 2100 and 1 <= int(mes) <= 12 and 1 <= int(dia) <= 31:
            return base, f"{ano}-{mes}-{dia}"
    return release_slug, None


def normalize_alias(raw: str) -> str:
    """Forma comparavel de um identificador. NAO resolve identidade.

    O ponto vira traco: `claude-opus-4.5` e `claude-opus-4-5` sao o mesmo numero
    escrito de dois jeitos, e tratar pontuacao como diferenca de identidade
    duplicaria metade do catalogo. O texto original continua guardado intacto em
    `model_alias.alias_text`.
    """
    out = raw.strip().lower().lstrip("@")
    for char in (" ", "_", "."):
        out = out.replace(char, "-")
    return _DASHES.sub("-", out).strip("-")


def _is_version(token: str) -> bool:
    return bool(_VERSION.match(token))


@dataclass(frozen=True)
class ParsedAlias:
    """O que deu para ler do texto - e o que sobrou fora da identidade."""

    raw: str
    normalized: str
    creator_slug: str | None
    family_slug: str
    release_slug: str
    is_temporal: bool = False
    hints: dict[str, str] = field(default_factory=dict)

    @property
    def key_sem_fabricante(self) -> str:
        """`familia/release` - a chave usada quando a fonte omite o fabricante."""
        return f"{self.family_slug}/{self.release_slug}" if self.release_slug else self.family_slug

    def canonical_key(self, creator_slug: str | None = None) -> str | None:
        creator = creator_slug or self.creator_slug
        if not creator or not self.family_slug:
            return None
        if not self.release_slug:
            return f"{creator}/{self.family_slug}"
        return f"{creator}/{self.family_slug}/{self.release_slug}"


def _strip_suffixes(rest: str, hints: dict[str, str]) -> tuple[str, bool]:
    """Sufixos apos `:` sao variante de roteamento do gateway, nao release."""
    temporal = False
    head, *suffixes = rest.split(":")
    for suffix in suffixes:
        token = suffix.strip().lower()
        if not token:
            continue
        if token in TIER_TOKENS:
            hints["service_tier"] = token
        elif token in REASONING_SUFFIXES:
            hints["reasoning"] = token
        elif token in EFFORT_TOKENS:
            hints["reasoning_effort"] = token
        elif token in TEMPORAL_TOKENS:
            temporal = True
        elif token in QUANT_TOKENS:
            hints["quantization"] = token
        else:
            hints.setdefault("variante_da_fonte", token)
    return head, temporal


def _strip_trailing(tokens: list[str], hints: dict[str, str]) -> tuple[list[str], bool]:
    """Remove do FIM o que nao e nome de modelo.

    Guarda de seguranca: so remove enquanto o que sobra ainda contem um token de
    versao. Sem isso, `qwen-max` perderia o `max` e viraria a familia `qwen` -
    e `max` ali e o nome do modelo, nao o esforco de raciocinio.
    """
    temporal = False
    while len(tokens) > 1:
        token = tokens[-1]
        restante = tokens[:-1]
        if token in TEMPORAL_TOKENS:
            tokens = restante
            temporal = True
            continue
        if not any(_is_version(t) for t in restante):
            break
        if token in EFFORT_TOKENS:
            hints["reasoning_effort"] = token
        elif token in QUANT_TOKENS:
            hints["quantization"] = token
        elif token in TIER_TOKENS:
            hints["service_tier"] = token
        else:
            break
        tokens = restante
    return tokens, temporal


def parse_alias(raw: str) -> ParsedAlias:
    """Le o texto e devolve o que ele diz sobre identidade e sobre configuracao."""
    hints: dict[str, str] = {}
    normalized = normalize_alias(raw)

    head, temporal_suffix = _strip_suffixes(normalized, hints)

    creator_slug: str | None = None
    resto = head
    if "/" in head:
        creator_slug, resto = head.split("/", 1)
        creator_slug = creator_slug or None
        # `openrouter/auto` e roteamento, nao fabricante.
        if creator_slug in {"openrouter", "openai-compat"}:
            hints["gateway"] = creator_slug
            creator_slug = None

    for harness in HARNESS_TOKENS:
        if resto.startswith(f"{harness}-"):
            hints["harness"] = harness
            resto = resto[len(harness) + 1 :]

    tokens = [t for t in resto.split("-") if t]
    if not tokens:
        return ParsedAlias(
            raw=raw,
            normalized=normalized,
            creator_slug=creator_slug,
            family_slug=normalized,
            release_slug="",
            is_temporal=temporal_suffix,
            hints=hints,
        )

    tokens, temporal_trailing = _strip_trailing(tokens, hints)

    indice = next((i for i, token in enumerate(tokens) if _is_version(token)), None)
    if indice is None or indice == 0:
        family_tokens, release_tokens = tokens, []
    else:
        family_tokens, release_tokens = tokens[:indice], tokens[indice:]

    return ParsedAlias(
        raw=raw,
        normalized=normalized,
        creator_slug=creator_slug,
        family_slug="-".join(family_tokens),
        release_slug="-".join(release_tokens),
        is_temporal=temporal_suffix or temporal_trailing,
        hints=hints,
    )
