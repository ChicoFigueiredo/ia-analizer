"""Unidades de preco - e o que nao se converte.

Cada modalidade cobra de um jeito. Texto por token, imagem por imagem ou por
megapixel, video por segundo, TTS por caractere, ASR por minuto, GPU por hora, e
algumas plataformas por credito.

A regra central: **uma unidade so vale com o tipo de componente que combina com
ela**. Gravar "USD por imagem" num componente de token seria produzir um numero
que parece comparavel e nao e - exatamente o erro que este modulo existe para
tornar impossivel.
"""

from __future__ import annotations

from obsv.core.errors import ValidationFailed

# --------------------------------------------------------------- unidades

USD_POR_TOKEN = "usd_por_token"
USD_POR_MILHAO_TOKENS = "usd_por_milhao_de_tokens"
USD_POR_REQUISICAO = "usd_por_requisicao"
USD_POR_CHAMADA_DE_FERRAMENTA = "usd_por_chamada_de_ferramenta"
USD_POR_IMAGEM = "usd_por_imagem"
USD_POR_MEGAPIXEL = "usd_por_megapixel"
USD_POR_STEP = "usd_por_step"
USD_POR_SEGUNDO = "usd_por_segundo"
USD_POR_MINUTO = "usd_por_minuto"
USD_POR_HORA = "usd_por_hora"
USD_POR_VIDEO = "usd_por_video"
USD_POR_CARACTERE = "usd_por_caractere"
USD_POR_MILHAO_CARACTERES = "usd_por_milhao_de_caracteres"
USD_POR_GERACAO = "usd_por_geracao"
CREDITOS_POR_GERACAO = "creditos_por_geracao"
CREDITOS_POR_SEGUNDO = "creditos_por_segundo"

# ----------------------------------------------------------------- tipos

TIPOS_DE_TEXTO = {
    "token_entrada": {USD_POR_TOKEN, USD_POR_MILHAO_TOKENS},
    "token_saida": {USD_POR_TOKEN, USD_POR_MILHAO_TOKENS},
    "token_raciocinio": {USD_POR_TOKEN, USD_POR_MILHAO_TOKENS},
    "cache_leitura": {USD_POR_TOKEN, USD_POR_MILHAO_TOKENS},
    "cache_escrita": {USD_POR_TOKEN, USD_POR_MILHAO_TOKENS},
    "token_entrada_audio": {USD_POR_TOKEN, USD_POR_MILHAO_TOKENS},
    "token_entrada_imagem": {USD_POR_TOKEN, USD_POR_MILHAO_TOKENS, USD_POR_IMAGEM},
    "requisicao": {USD_POR_REQUISICAO},
    "busca_web": {USD_POR_REQUISICAO},
    "chamada_de_ferramenta": {USD_POR_CHAMADA_DE_FERRAMENTA, USD_POR_REQUISICAO},
}

TIPOS_DE_MIDIA = {
    "imagem": {USD_POR_IMAGEM, USD_POR_MEGAPIXEL, USD_POR_STEP, USD_POR_GERACAO},
    "edicao_de_imagem": {USD_POR_IMAGEM, USD_POR_MEGAPIXEL, USD_POR_GERACAO},
    "video": {USD_POR_SEGUNDO, USD_POR_VIDEO, USD_POR_GERACAO},
    "audio_saida": {USD_POR_SEGUNDO, USD_POR_MINUTO, USD_POR_CARACTERE, USD_POR_MILHAO_CARACTERES},
    "audio_entrada": {USD_POR_SEGUNDO, USD_POR_MINUTO},
    "musica": {USD_POR_SEGUNDO, USD_POR_GERACAO},
    "modelo_3d": {USD_POR_GERACAO},
    "gpu": {USD_POR_SEGUNDO, USD_POR_MINUTO, USD_POR_HORA},
    "credito": {CREDITOS_POR_GERACAO, CREDITOS_POR_SEGUNDO},
}

COMPATIBILIDADE: dict[str, set[str]] = {**TIPOS_DE_TEXTO, **TIPOS_DE_MIDIA}
TIPOS = tuple(COMPATIBILIDADE)

# Unidades que sao a mesma coisa em outra escala. So estas podem ser
# convertidas; qualquer outra conversao e recusada.
_EQUIVALENTES: dict[tuple[str, str], float] = {
    (USD_POR_TOKEN, USD_POR_MILHAO_TOKENS): 1e6,
    (USD_POR_MILHAO_TOKENS, USD_POR_TOKEN): 1e-6,
    (USD_POR_CARACTERE, USD_POR_MILHAO_CARACTERES): 1e6,
    (USD_POR_MILHAO_CARACTERES, USD_POR_CARACTERE): 1e-6,
    (USD_POR_SEGUNDO, USD_POR_MINUTO): 60.0,
    (USD_POR_MINUTO, USD_POR_SEGUNDO): 1 / 60.0,
    (USD_POR_MINUTO, USD_POR_HORA): 60.0,
    (USD_POR_HORA, USD_POR_MINUTO): 1 / 60.0,
    (USD_POR_SEGUNDO, USD_POR_HORA): 3600.0,
    (USD_POR_HORA, USD_POR_SEGUNDO): 1 / 3600.0,
}


def valida(component_type: str, unit: str) -> None:
    """Recusa a combinacao que nao existe, com a lista do que era aceitavel."""
    if component_type not in COMPATIBILIDADE:
        raise ValidationFailed(
            f"tipo de componente desconhecido: {component_type!r}. "
            f"Conhecidos: {', '.join(sorted(COMPATIBILIDADE))}"
        )
    aceitas = COMPATIBILIDADE[component_type]
    if unit not in aceitas:
        raise ValidationFailed(
            f"unidade {unit!r} nao vale para {component_type!r}. "
            f"Aceitas: {', '.join(sorted(aceitas))}. "
            "Converter entre modalidades produziria um numero que parece "
            "comparavel e nao e."
        )


def converte(valor: float, de: str, para: str) -> float:
    """So entre unidades equivalentes. Entre modalidades, recusa."""
    if de == para:
        return valor
    fator = _EQUIVALENTES.get((de, para))
    if fator is None:
        raise ValidationFailed(
            f"nao existe conversao de {de!r} para {para!r}: sao grandezas diferentes. "
            "Um preco por imagem nao vira preco por token."
        )
    return valor * fator


def por_milhao(valor: float, unidade: str) -> float | None:
    """Valor em USD por milhao de tokens, quando a unidade for de token."""
    try:
        return converte(valor, unidade, USD_POR_MILHAO_TOKENS)
    except ValidationFailed:
        return None
