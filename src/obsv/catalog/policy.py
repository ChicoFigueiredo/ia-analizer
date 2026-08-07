"""Politica de catalogo: o que entra e o que fica de fora.

Duas camadas, de proposito:

- **Regra em YAML** (`catalog-policy.yaml`), versionada em git. Diz o *criterio*
  e sobrevive a um `git clone`. E o que responde "por que esse modelo sumiu?".
- **Marcacao na UI** (fixar / ocultar), gravada no banco. Resolve o caso a caso
  sem editar arquivo, mas fica sempre subordinada e visivel.

Nenhuma das duas apaga dado: a coleta continua guardando tudo. A politica so
decide o que aparece nas telas e no comparador - e sempre diz qual regra
decidiu.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from obsv.core.errors import ValidationFailed
from obsv.core.hashing import canonical_json, sha256_text

DEFAULT_POLICY_PATH = "catalog-policy.yaml"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Regra(Strict):
    """Um criterio. Todos os campos presentes precisam bater (E); regras se somam (OU)."""

    nome: str | None = None
    fonte: str | None = None
    autor: list[str] | None = None
    slug_contem: list[str] | None = None
    slug_igual: list[str] | None = None
    modalidade_entrada: list[str] | None = None
    modalidade_saida: list[str] | None = None
    preco_entrada_max_por_milhao: float | None = None
    preco_saida_max_por_milhao: float | None = None
    contexto_min: int | None = None
    contexto_max: int | None = None

    @model_validator(mode="after")
    def _nao_vazia(self) -> Regra:
        campos = self.model_dump(exclude_none=True)
        campos.pop("nome", None)
        if not campos:
            raise ValueError("regra sem nenhum criterio casaria com tudo")
        return self

    def rotulo(self) -> str:
        if self.nome:
            return self.nome
        partes = []
        for campo, valor in self.model_dump(exclude_none=True).items():
            if campo == "nome":
                continue
            partes.append(f"{campo}={valor}")
        return " e ".join(partes)


class CatalogPolicy(Strict):
    version: int = Field(ge=1)
    descricao: str | None = None
    incluir: list[Regra] = Field(default_factory=list)
    excluir: list[Regra] = Field(default_factory=list)
    monitorados: list[str] = Field(default_factory=list)

    def sha256(self) -> str:
        return sha256_text(canonical_json(self.model_dump(mode="json")))


@dataclass
class Decisao:
    incluido: bool
    motivo: str
    origem: str  # "politica" | "marcacao" | "padrao"


def _autor(slug: str) -> str:
    return slug.split("/", 1)[0] if "/" in slug else ""


def _modalidades(modalidades_json: dict[str, Any] | None, chave: str) -> list[str]:
    valores = (modalidades_json or {}).get(chave) or []
    return [str(v).lower() for v in valores]


def _casa(regra: Regra, modelo: Any) -> bool:
    slug = (modelo.model_slug or "").lower()

    if regra.fonte is not None and modelo.source != regra.fonte:
        return False
    if regra.autor is not None and _autor(slug) not in [a.lower() for a in regra.autor]:
        return False
    if regra.slug_igual is not None and slug not in [s.lower() for s in regra.slug_igual]:
        return False
    if regra.slug_contem is not None and not any(
        termo.lower() in slug for termo in regra.slug_contem
    ):
        return False

    if regra.modalidade_entrada is not None:
        entrada = _modalidades(modelo.modalities_json, "input")
        if not any(m.lower() in entrada for m in regra.modalidade_entrada):
            return False
    if regra.modalidade_saida is not None:
        saida = _modalidades(modelo.modalities_json, "output")
        if not any(m.lower() in saida for m in regra.modalidade_saida):
            return False

    # Preco ausente nunca satisfaz um teto: sem preco nao da para afirmar que
    # cabe no orcamento.
    if regra.preco_entrada_max_por_milhao is not None:
        if modelo.price_prompt_usd is None:
            return False
        if modelo.price_prompt_usd * 1e6 > regra.preco_entrada_max_por_milhao:
            return False
    if regra.preco_saida_max_por_milhao is not None:
        if modelo.price_completion_usd is None:
            return False
        if modelo.price_completion_usd * 1e6 > regra.preco_saida_max_por_milhao:
            return False

    if regra.contexto_min is not None:
        if modelo.context_length is None or modelo.context_length < regra.contexto_min:
            return False
    if regra.contexto_max is not None:
        if modelo.context_length is None or modelo.context_length > regra.contexto_max:
            return False

    return True


def avaliar(modelo: Any, politica: CatalogPolicy | None, marcacao: str | None = None) -> Decisao:
    """Decide se um modelo entra, e diz quem decidiu.

    Precedencia:
      1. oculto na UI  -> fora, sempre
      2. fixado na UI ou monitorado no YAML -> dentro, ignorando as regras
      3. bate em alguma regra de `excluir` -> fora
      4. ha regras de `incluir` -> dentro so se bater em alguma
      5. sem politica -> dentro
    """
    if marcacao == "oculto":
        return Decisao(False, "ocultado manualmente", "marcacao")
    if marcacao == "fixado":
        return Decisao(True, "fixado manualmente", "marcacao")

    if politica is None:
        return Decisao(True, "sem politica definida", "padrao")

    if modelo.model_slug in politica.monitorados:
        return Decisao(True, "na lista de monitorados", "politica")

    for regra in politica.excluir:
        if _casa(regra, modelo):
            return Decisao(False, f"excluir: {regra.rotulo()}", "politica")

    if politica.incluir:
        for regra in politica.incluir:
            if _casa(regra, modelo):
                return Decisao(True, f"incluir: {regra.rotulo()}", "politica")
        return Decisao(False, "nao bate em nenhuma regra de incluir", "politica")

    return Decisao(True, "sem regra de incluir; tudo entra por padrao", "politica")


def load_policy(path: str | Path) -> CatalogPolicy:
    caminho = Path(path)
    if not caminho.exists():
        raise ValidationFailed(f"politica nao encontrada em {caminho}")
    try:
        bruto = yaml.safe_load(caminho.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValidationFailed(f"YAML invalido em {caminho}: {exc}") from exc
    if not isinstance(bruto, dict):
        raise ValidationFailed(f"{caminho}: esperado um mapa YAML")
    try:
        return CatalogPolicy.model_validate(bruto)
    except ValidationError as exc:
        linhas = [f"{caminho}:"]
        for erro in exc.errors():
            local = ".".join(str(p) for p in erro["loc"]) or "(raiz)"
            linhas.append(f"  - {local}: {erro['msg']}")
        raise ValidationFailed("\n".join(linhas)) from exc


def load_policy_optional(root: Path, nome: str = DEFAULT_POLICY_PATH) -> CatalogPolicy | None:
    """Carrega a politica se existir. Ausencia nao e erro: sem ela, tudo entra."""
    caminho = root / nome
    return load_policy(caminho) if caminho.exists() else None
