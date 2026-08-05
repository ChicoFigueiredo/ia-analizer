"""Hashing canonico.

Duas execucoes so sao comparaveis se a configuracao for identica. Para isso o
hash precisa ser estavel: mesma configuracao escrita em ordem diferente, ou com
chaves nulas explicitas, tem que dar o mesmo hash.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


def _prune(value: Any) -> Any:
    """Remove chaves nulas e normaliza recursivamente.

    `{"seed": None}` e a ausencia de `seed` significam a mesma coisa para o
    provider, entao precisam produzir o mesmo hash.
    """
    if isinstance(value, dict):
        return {k: _prune(v) for k, v in sorted(value.items()) if v is not None}
    if isinstance(value, (list, tuple)):
        return [_prune(v) for v in value]
    return value


def canonical_json(payload: Any) -> str:
    """JSON canonico: chaves ordenadas, sem espacos, sem nulos."""
    return json.dumps(
        _prune(payload),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def config_hash(payload: dict[str, Any]) -> str:
    """Hash determinístico de uma configuracao de execucao."""
    return sha256_text(canonical_json(payload))


def manifest_hash(entries: dict[str, str]) -> str:
    """Hash de um conjunto de arquivos: {caminho_relativo: sha256}.

    Usado para a versao de suite, que engloba suite.yaml + casos + rubricas +
    system prompts. Mudar uma rubrica muda a metodologia, logo muda o hash.
    """
    return sha256_text(canonical_json(entries))
