"""Leitura de preco: componentes, historico e simulacao de cenario."""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from obsv.db.models import PriceComponent, PriceSnapshot, ProviderEndpoint
from obsv.pricing.units import (
    USD_POR_CARACTERE,
    USD_POR_GERACAO,
    USD_POR_IMAGEM,
    USD_POR_MINUTO,
    USD_POR_SEGUNDO,
    USD_POR_TOKEN,
    converte,
)


def leituras_do_release(session: Session, release_id: int) -> list[PriceSnapshot]:
    return list(
        session.scalars(
            select(PriceSnapshot)
            .where(PriceSnapshot.model_release_id == release_id)
            .order_by(PriceSnapshot.observed_at)
        )
    )


def precos_do_release(session: Session, release_id: int) -> list[dict]:
    """A leitura mais recente por (fonte, endpoint), com todos os componentes."""
    mais_recentes: dict[tuple[int | None, int | None], PriceSnapshot] = {}
    for leitura in leituras_do_release(session, release_id):
        mais_recentes[(leitura.source_id, leitura.provider_endpoint_id)] = leitura

    saida = []
    for leitura in mais_recentes.values():
        endpoint = (
            session.get(ProviderEndpoint, leitura.provider_endpoint_id)
            if leitura.provider_endpoint_id
            else None
        )
        saida.append(
            {
                "id": leitura.id,
                "fonte": leitura.source.slug if leitura.source_id else None,
                "modelo_na_fonte": leitura.model_ref,
                "escopo": leitura.scope,
                "provider": endpoint.provider.name if endpoint else None,
                "endpoint": endpoint.source_endpoint_id if endpoint else None,
                "observado_em": leitura.observed_at,
                "componentes": [
                    {
                        "tipo": c.component_type,
                        "unidade": c.unit,
                        "valor": c.amount,
                        "moeda": c.currency,
                        "condicoes": c.conditions_json,
                    }
                    for c in sorted(leitura.components, key=lambda c: c.component_type)
                ],
            }
        )
    return sorted(saida, key=lambda linha: (linha["fonte"] or "", linha["endpoint"] or ""))


def timeline_de_preco(
    session: Session, release_id: int, *, component_type: str = "token_entrada"
) -> list[dict]:
    """Historico append-only de um componente. Nunca sobrescrito."""
    linhas = session.execute(
        select(PriceSnapshot, PriceComponent)
        .join(PriceComponent, PriceComponent.price_snapshot_id == PriceSnapshot.id)
        .where(
            PriceSnapshot.model_release_id == release_id,
            PriceComponent.component_type == component_type,
        )
        .order_by(PriceSnapshot.observed_at)
    ).all()
    return [
        {
            "observado_em": leitura.observed_at,
            "fonte": leitura.source.slug if leitura.source_id else None,
            "valor": componente.amount,
            "unidade": componente.unit,
            "endpoint_id": leitura.provider_endpoint_id,
        }
        for leitura, componente in linhas
    ]


@dataclass
class Cenario:
    """Um perfil de uso mensal. So o que voce declarar entra na conta."""

    nome: str
    requisicoes_mes: int = 0
    tokens_entrada: int = 0
    tokens_saida: int = 0
    tokens_raciocinio: int = 0
    fracao_cache_leitura: float = 0.0
    imagens_mes: int = 0
    segundos_video_mes: int = 0
    minutos_audio_mes: int = 0
    caracteres_tts_mes: int = 0


@dataclass
class CustoDeCenario:
    cenario: str
    total_usd: float = 0.0
    por_componente: dict[str, float] = field(default_factory=dict)
    faltando: list[str] = field(default_factory=list)
    cobertura: float = 0.0
    fonte: str | None = None
    endpoint: str | None = None

    @property
    def completo(self) -> bool:
        return not self.faltando


def _valor(componentes: dict[str, PriceComponent], tipo: str, unidade_alvo: str) -> float | None:
    componente = componentes.get(tipo)
    if componente is None:
        return None
    try:
        return converte(componente.amount, componente.unit, unidade_alvo)
    except Exception:  # noqa: BLE001 - unidade incompativel simplesmente nao serve
        return None


def custo_de_cenario(leitura: PriceSnapshot, cenario: Cenario) -> CustoDeCenario:
    """Quanto custaria o mes, com o preco anunciado desta leitura.

    O que a fonte nao publicou entra em `faltando` - nunca vira zero. Um total
    que ignora em silencio o componente ausente e um total errado.
    """
    componentes = {c.component_type: c for c in leitura.components}
    resultado = CustoDeCenario(
        cenario=cenario.nome,
        fonte=leitura.source.slug if leitura.source_id else None,
    )

    exigencias: list[tuple[str, str, float, str]] = []
    if cenario.tokens_entrada:
        entrada = cenario.tokens_entrada * (1 - cenario.fracao_cache_leitura)
        cacheado = cenario.tokens_entrada * cenario.fracao_cache_leitura
        exigencias.append(("token_entrada", USD_POR_TOKEN, entrada, "tokens de entrada"))
        if cacheado:
            exigencias.append(("cache_leitura", USD_POR_TOKEN, cacheado, "leitura de cache"))
    if cenario.tokens_saida:
        exigencias.append(("token_saida", USD_POR_TOKEN, cenario.tokens_saida, "tokens de saida"))
    if cenario.tokens_raciocinio:
        exigencias.append(
            ("token_raciocinio", USD_POR_TOKEN, cenario.tokens_raciocinio, "raciocinio")
        )
    if cenario.requisicoes_mes and "requisicao" in componentes:
        exigencias.append(
            ("requisicao", "usd_por_requisicao", cenario.requisicoes_mes, "requisicoes")
        )
    if cenario.imagens_mes:
        unidade = (
            USD_POR_IMAGEM
            if componentes.get("imagem") and componentes["imagem"].unit == USD_POR_IMAGEM
            else USD_POR_GERACAO
        )
        exigencias.append(("imagem", unidade, cenario.imagens_mes, "imagens"))
    if cenario.segundos_video_mes:
        exigencias.append(
            ("video", USD_POR_SEGUNDO, cenario.segundos_video_mes, "segundos de video")
        )
    if cenario.minutos_audio_mes:
        exigencias.append(
            ("audio_entrada", USD_POR_MINUTO, cenario.minutos_audio_mes, "minutos de audio")
        )
    if cenario.caracteres_tts_mes:
        exigencias.append(
            ("audio_saida", USD_POR_CARACTERE, cenario.caracteres_tts_mes, "caracteres de TTS")
        )

    atendidas = 0
    for tipo, unidade, quantidade, rotulo in exigencias:
        preco = _valor(componentes, tipo, unidade)
        if preco is None:
            resultado.faltando.append(f"{rotulo}: a fonte nao publica preco de {tipo}")
            continue
        custo = preco * quantidade
        resultado.por_componente[tipo] = round(custo, 6)
        resultado.total_usd += custo
        atendidas += 1

    resultado.total_usd = round(resultado.total_usd, 6)
    resultado.cobertura = atendidas / len(exigencias) if exigencias else 0.0
    return resultado


PERFIS: dict[str, Cenario] = {
    "edulingo-conversa": Cenario(
        nome="EduLingo — conversa com aluno",
        requisicoes_mes=100_000,
        tokens_entrada=200_000_000,
        tokens_saida=50_000_000,
        fracao_cache_leitura=0.05,
    ),
    "edulingo-conteudo": Cenario(
        nome="EduLingo — geração de conteúdo",
        requisicoes_mes=5_000,
        tokens_entrada=15_000_000,
        tokens_saida=10_000_000,
    ),
    "correcao-de-writing": Cenario(
        nome="Correção de writing",
        requisicoes_mes=20_000,
        tokens_entrada=20_000_000,
        tokens_saida=12_000_000,
    ),
    "agente-de-codigo": Cenario(
        nome="Agente de código",
        requisicoes_mes=2_000,
        tokens_entrada=60_000_000,
        tokens_saida=8_000_000,
        tokens_raciocinio=4_000_000,
        fracao_cache_leitura=0.4,
    ),
    "analise-de-documento": Cenario(
        nome="Análise de documentos",
        requisicoes_mes=10_000,
        tokens_entrada=100_000_000,
        tokens_saida=3_000_000,
    ),
    "imagens": Cenario(nome="Geração de imagens", imagens_mes=5_000),
    "video-10s": Cenario(nome="Vídeo de 10 segundos", segundos_video_mes=10_000),
    "tts-aula": Cenario(nome="TTS de uma aula", caracteres_tts_mes=3_000_000),
    "asr": Cenario(nome="Transcrição", minutos_audio_mes=20_000),
}
