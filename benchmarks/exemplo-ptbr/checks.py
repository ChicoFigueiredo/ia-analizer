"""Checadores proprios desta suite.

Referenciados no suite.yaml como `python:checks.<funcao>`. O modulo e resolvido
a partir da pasta da suite, entao cada suite pode ter os seus.

A funcao recebe o contexto da medicao e pode devolver:
  bool                  -> passou / nao passou
  numero                -> valor bruto
  dict                  -> {"value": .., "passed": .., "evidence": {..}}
"""

from __future__ import annotations

import re

# Jargao que um aluno A1/A2 nao entende sem traducao.
JARGAO = [
    "present perfect",
    "past participle",
    "gerundio",
    "verbo auxiliar",
    "sujeito oculto",
    "aspecto perfectivo",
    "locucao adverbial",
    "voz passiva",
]

# Se o jargao aparece MAS vem explicado logo em seguida, nao conta como problema.
SINAIS_DE_TRADUCAO = ["ou seja", "quer dizer", "isto e", "isso significa", "na pratica", "="]


def sem_jargao_pesado(ctx) -> dict:
    text = ctx.text.lower()
    encontrados = []
    for termo in JARGAO:
        for match in re.finditer(re.escape(termo), text):
            janela = text[match.end() : match.end() + 120]
            if not any(sinal in janela for sinal in SINAIS_DE_TRADUCAO):
                encontrados.append(termo)
                break

    return {
        "passed": not encontrados,
        "value": 1.0 if not encontrados else 0.0,
        "evidence": {
            "jargao_sem_traducao": encontrados,
            "regra": "jargao vale se vier explicado em ate 120 caracteres",
        },
    }
