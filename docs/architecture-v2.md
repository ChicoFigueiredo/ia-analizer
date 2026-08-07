# Arquitetura v2 — o observatório em volta do motor

**Data:** 7 de agosto de 2026
**Antecessores:** [design v0.1](superpowers/specs/2026-08-05-motor-benchmarks-design.md) ·
[gap analysis](gap-analysis-v2.md)

---

## 1. O desenho em uma frase

Um número só entra no observatório com **procedência** (de qual fonte, em qual fotografia, de
qual artefato), **identidade** (de qual modelo, em qual configuração) e **unidade** (do quê,
por quê). O resto do sistema é consequência disso.

## 2. Camadas

```
                      ┌──────────────── apps/dashboard (Next.js) ────────────────┐
                      │  Início · Modelos · Modelo · Identidade · Comparar       │
                      │  Leaderboards · Fotografias · Fontes · Meus benchmarks   │
                      └───────────────────────┬─────────────────────────────────┘
                                              │ rewrite /api/* (sem CORS, sem URL no bundle)
                      ┌───────────────────────┴─────────────────────────────────┐
                      │                 obsv.api (FastAPI)                       │
                      │  leitura + 4 rotas de curadoria humana                   │
                      └───────────────────────┬─────────────────────────────────┘
        ┌──────────────┬───────────────┬──────┴──────┬───────────────┬────────────────┐
   obsv.snapshot   obsv.identity   obsv.pricing  obsv.leaderboards  obsv.scoring   obsv.metrics
   fotografia,     canônico,       unidade       recortes           perfis,        4 famílias,
   diff, saúde     aliases, fila   declarada     declarados         Pareto         juiz cego
        │               │               │             │                 │              │
        └───────────────┴───────┬───────┴─────────────┴─────────────────┴──────────────┘
                                │
                     ┌──────────┴──────────┐         ┌──────────────────────────┐
                     │  obsv.collect       │         │ obsv.compile / runtime   │
                     │  5 conectores       │         │ matriz, execução, custo  │
                     └──────────┬──────────┘         └────────────┬─────────────┘
                                └──────────────┬──────────────────┘
                                     obsv.db (SQLite + WAL, 40 tabelas)
                                     data/raw/<fonte>/AAAA/MM/DD/*.json (sha256)
```

## 3. As quatro entidades que tudo referencia

| Entidade | Pergunta que responde |
|---|---|
| `model_release` | **qual modelo** é este, independentemente de como cada fonte o chama |
| `provider_endpoint` | **quem serve** este modelo, com qual quantização, região e preço |
| `execution_configuration` | **com quais parâmetros** a chamada foi feita (`config_hash`) |
| `snapshot_run` | **em qual fotografia** o número apareceu |

Um ponto comparável é a combinação dos quatro. É por isso que `claude-opus-5 high` e
`claude-opus-5 max` são dois pontos, e por que o mesmo modelo servido por dois providers com
quantizações diferentes não é "o mesmo preço".

## 4. Fluxo de uma fotografia

```
POST /api/snapshots  (ou o worker, quando a cadência vence)
  └─ snapshot_run(queued → running)
       ├─ congela a lista de fontes habilitadas
       ├─ por fonte: snapshot_source_run + coletor + artefato bruto (sha256)
       │    ├─ ok      → last_success_at, carimba artefatos/linhas com o snapshot
       │    ├─ falha   → last_error; o dado antigo continua valendo
       │    └─ sem chave → skipped (NEEDS_AUTH), continua listada
       ├─ identidade resolvida na própria coleta (alias novo → fila)
       ├─ preço vira componentes com unidade declarada
       ├─ diff contra a fotografia anterior (só fontes com payload novo)
       └─ publica: valid_to da anterior fecha, nada é apagado
```

## 5. Onde mora a metodologia

Nada disso está no banco. Tudo é arquivo versionado em git, porque `git log` é o histórico da
metodologia:

| Arquivo | O que declara |
|---|---|
| `benchmarks/*/suite.yaml` | casos, métricas, rubricas (`spec_sha256` cobre tudo) |
| `benchmarks/profiles/*.yaml` | pesos do score composto, com `version` |
| `catalog-policy.yaml` | o que entra e o que não entra no catálogo |
| `leaderboards/*.yaml` | recortes: o que ordena, o que filtra, com `version` |
| `sources-watch.yaml` | repositórios monitorados no Hugging Face |

O banco guarda **observação**; o arquivo guarda **critério**. Trocar critério sem trocar versão
é recusado.

## 6. As quatro rotas que escrevem

O painel é de leitura por decisão de design. As exceções são curadoria humana, nunca dado
medido:

1. `POST /api/review/{task_id}` — nota da revisão às cegas
2. `POST /api/catalog/pin` — ★/⦸ no catálogo
3. `POST /api/identity/review/{alias_id}` — decisão de identidade
4. `POST /api/snapshots` — disparar a coleta (não escreve dado, dispara o pipeline)

## 7. Concorrência e limites

- **SQLite com WAL**, `foreign_keys=ON`, `busy_timeout=5000`.
- **Uma fotografia por vez.** Dois coletores gravando em paralelo dão `database is locked`, e
  duas fotografias concorrentes tornariam o diff sem sentido.
- **Lotes com aviso.** Endpoints coletam 25 modelos por padrão; o que ficou de fora é dito em
  voz alta, porque lista parcial silenciosa parece completa.
- No Docker, só o **worker** escreve durante a coleta; a API lê.

## 8. Decisões que valem revisitar

| Decisão | Por quê hoje | Quando revisitar |
|---|---|---|
| SVG próprio em vez de ECharts/Plotly | entregou Pareto, escala log, linhas entre configurações e paleta validada para CVD sem biblioteca | quando precisar de zoom, seleção e milhares de pontos |
| SQLite | um desenvolvedor, um processo de escrita, backup é copiar um arquivo | se o worker precisar paralelizar coleta |
| Identidade resolvida na coleta | senão toda atualização reintroduz linha órfã | — |
| Escrita dupla de preço (colunas antigas + componentes) | migrar UI e dado ao mesmo tempo arriscaria o painel inteiro | quando todas as telas lerem componentes |
