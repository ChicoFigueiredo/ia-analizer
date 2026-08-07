"""Definicao declarativa de um leaderboard.

Um leaderboard e um recorte com metodologia explicita: de onde vem o numero,
qual metrica ordena, o que entra e o que fica de fora. Mora em YAML versionado
em git pelo mesmo motivo das suites - `git log` da pasta e o historico da
metodologia, e trocar o criterio sem trocar a versao seria reescrever um
ranking antigo em silencio.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# De onde sai a linha do ranking.
ORIGENS = ("externo", "catalogo", "suite")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Filtros(Strict):
    creator: list[str] = Field(default_factory=list)
    modalidade_saida: list[str] = Field(default_factory=list)
    apenas_pesos_abertos: bool = False
    contexto_min: int | None = None
    preco_entrada_max_por_milhao: float | None = None
    esforco: list[str] = Field(default_factory=list)
    harness: list[str] = Field(default_factory=list)

    def vazio(self) -> bool:
        return not any(
            (
                self.creator,
                self.modalidade_saida,
                self.apenas_pesos_abertos,
                self.contexto_min,
                self.preco_entrada_max_por_milhao,
                self.esforco,
                self.harness,
            )
        )


class LeaderboardSpec(Strict):
    leaderboard: str
    name: str
    version: int = Field(ge=1)
    categoria: str
    descricao: str | None = None
    origem: Literal["externo", "catalogo", "suite"]

    # `externo`: qual benchmark e qual metrica publicada.
    benchmark: str | None = None
    metrica: str | None = None

    # `catalogo`: qual campo ordena (contexto, parametros) e qual componente de
    # preco e o eixo de custo.
    campo: str | None = None
    componente_de_preco: str | None = None

    # `suite`: qual suite e qual perfil de pesos.
    suite: str | None = None
    perfil: str | None = None

    maior_e_melhor: bool = True
    custo: str | None = None
    unidade: str | None = None
    limite: int = 50
    filtros: Filtros = Field(default_factory=Filtros)
    atribuicao: str | None = None

    @model_validator(mode="after")
    def _coerencia(self) -> LeaderboardSpec:
        if self.origem == "externo" and not (self.benchmark and self.metrica):
            raise ValueError("origem 'externo' exige `benchmark` e `metrica`")
        if self.origem == "catalogo" and not self.campo:
            raise ValueError("origem 'catalogo' exige `campo`")
        if self.origem == "suite" and not self.suite:
            raise ValueError("origem 'suite' exige `suite`")
        return self
