"""Fotografias do mercado: coletar tudo, comparar com a anterior, publicar.

Uma fonte que falha nao apaga o que ela ja trouxe. Ela vira uma linha com status
`failed`, a fotografia vira `partial`, e o valor antigo continua na tela -
marcado como velho, com a data da ultima coleta que deu certo.
"""

from obsv.snapshot.diff import DiffReport, calcular_diff
from obsv.snapshot.engine import (
    COLLECTOR_VERSION,
    ESTADOS,
    FonteNoSnapshot,
    SnapshotReport,
    run_snapshot,
)
from obsv.snapshot.queries import (
    detalhe_snapshot,
    estado_das_fontes,
    lista_snapshots,
    mudancas,
    snapshot_para_data,
)
from obsv.snapshot.scheduler import (
    CADENCIA_PADRAO,
    INTERVALO_PADRAO,
    CicloReport,
    Vencida,
    ciclo,
    fontes_vencidas,
    loop,
    proxima_janela,
)

__all__ = [
    "CADENCIA_PADRAO",
    "COLLECTOR_VERSION",
    "INTERVALO_PADRAO",
    "CicloReport",
    "Vencida",
    "ESTADOS",
    "DiffReport",
    "FonteNoSnapshot",
    "SnapshotReport",
    "calcular_diff",
    "ciclo",
    "detalhe_snapshot",
    "estado_das_fontes",
    "fontes_vencidas",
    "lista_snapshots",
    "loop",
    "mudancas",
    "proxima_janela",
    "run_snapshot",
    "snapshot_para_data",
]
