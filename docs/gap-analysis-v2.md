# Gap analysis v2 — do motor de benchmarks ao observatório

**Data:** 6 de agosto de 2026
**Baseline auditado:** commit `ad7f246` (branch `main`)
**Fonte de requisitos:** `docs/prompts/observatorio_modelos_ia_especificacao_v1.md` (spec funcional v1)
**Fonte do escopo entregue:** `docs/superpowers/specs/2026-08-05-motor-benchmarks-design.md` (v0.1)

> Regra deste documento: nada é marcado como concluído por existir parcialmente.
> "Coletor do OpenRouter existe" **não** significa que endpoints, performance,
> quantização, uso real e modalidades de mídia existam.

---

## 1. Baseline verificado

Executado nesta auditoria, não copiado de documento anterior:

```
bun run lint          → All checks passed! · 63 files already formatted
bun run test          → 102 passed em 23,67s (nenhum teste toca a rede)
bun run panel:lint    → eslint . && tsc --noEmit, sem saída
exit code 0
```

**Banco atual** (`data/observatory.sqlite`, 544 KB + 932 KB de WAL):

| tabela | linhas | | tabela | linhas |
|---|---:|---|---|---:|
| `catalog_model_snapshot` | 1050 | | `measurement` | 180 |
| `benchmark_observation` | 102 | | `attempt` | 36 |
| `human_review_task` | 36 | | `metric_def` | 7 |
| `case_version` | 6 | | `external_source` | 3 |
| `execution_configuration` | 3 | | `run_target` | 3 |
| `source_artifact` | 3 | | `benchmark` / `benchmark_version` / `run` / `suite_version` | 1 |
| `measurement_batch` | 2 | | `catalog_pin` / `score_profile_version` | 0 |

**18 tabelas de domínio.** Três migrations, lineares:
`95933fc58389` (motor) → `2ad7723ae01a` (fontes externas) → `2e8cd4dbf2e9` (marcação de catálogo).

**Dados reais que não podem ser perdidos:** 1 execução própria completa (36 attempts, ~$0,0398
gastos, 180 medições), 3 artefatos brutos em `data/raw/` com sha256, 1050 fotografias de
catálogo, 102 observações do DeepSWE.

**Fontes coletadas hoje:** 3 (`openrouter` /models, `deepswe` leaderboard-live.json,
`imagerouter` /v3/models). **Fontes documentadas e não coletadas:** 2 (`artificial-analysis`,
`llm-stats` — ambas HTTP 401 sem chave).

**Painel:** 6 seções (`/`, `/execucoes`, `/revisao`, `/externos`, `/catalogo`, `/comparar`).
A spec pede 12.

---

## 2. Matriz de gap

Legenda de status: ✅ implementado · 🟡 parcial · ⛔ ausente · 🔒 bloqueado por credencial/termos.
Prioridade: **P0** = fundação, bloqueia outras coisas · **P1** = produto · **P2** = depois.

### 2.1 Identidade canônica — §5, §10.1, §10.10 da spec

| Requisito original | Status | Arquivos atuais | Gap | Migration | Backend | Frontend | Testes | Prio |
|---|---|---|---|---|---|---|---|---|
| `model_creator` / `model_family` / `model_release` / `model_variant` | ⛔ | — | não existe camada de identidade; o "modelo" hoje é a string `model_slug` em `catalog_model_snapshot` e `execution_configuration` | `m04_identidade` | módulo `obsv.identity` (normalizador, extrator creator/family a partir do slug) | página `/identidade` | identidade estável, `latest` nunca vira release, preview preservado | **P0** |
| `model_alias` por fonte, com `valid_from`/`valid_to`/`confidence`/`match_method`/`review_status` | 🟡 | `collect/base.py::normalize_ref` (só baixa caixa e uniformiza separador) | não há tabela; a sugestão é derivada em tempo de request em `api/app.py::_catalog_index` e descartada | `m04_identidade` | `resolve_alias()` com pipeline de 9 estratégias | lista de aliases no perfil do modelo | alias temporal, alias ambíguo, alias aprovado tem precedência | **P0** |
| `source_entity` (ID da fonte, sem tradução) | 🟡 | `benchmark_observation.source_model_ref` guarda o nome cru | só existe para observações de benchmark; catálogo não guarda o `id` da fonte separado do slug | `m04_identidade` | gravar `source_entity` em todo coletor | — | ID da fonte nunca é apagado | **P0** |
| `identity_candidate` / `identity_match` / `identity_review` (fila) | ⛔ | `human_review_task` existe, mas é da avaliação humana de resposta | fila de identidade não existe | `m04_identidade` | `propose_identity()` determinístico; agente só sugere | fila visual em `/identidade` | agente não consegue escrever em tabela canônica | **P0** |
| `model_relation` (lineage, finetune, merge, quantização) | ⛔ | — | — | `m04_identidade` | preenchido pelo coletor do Hugging Face | grafo/linhagem no perfil | relação base_model importada | P1 |

### 2.2 Providers e endpoints — §3.4, §10.2

| Requisito original | Status | Arquivos atuais | Gap | Migration | Backend | Frontend | Testes | Prio |
|---|---|---|---|---|---|---|---|---|
| `provider` / `provider_endpoint` / `endpoint_alias` | ⛔ | `attempt.provider_name` (texto livre do que serviu) | provedor não é entidade; não dá para perguntar "qual endpoint serve melhor" | `m05_providers` | coletor `/models/{slug}/endpoints` | seção no perfil do modelo | endpoint pertence ao provider, quantização ao endpoint | **P0** |
| `endpoint_capability_snapshot` (quantização, contexto, params, caching, tier, região) | ⛔ | — | — | `m05_providers` | idem | tabela de endpoints | quantização não vira parte da família | **P0** |
| `endpoint_performance_snapshot` (latência p50–p99, throughput, uptime) | ⛔ | — | — | `m05_providers` | idem | gráfico de latência | percentis preservados sem média forçada | P1 |

### 2.3 Snapshot engine — §9, §10.4, §18.6

| Requisito original | Status | Arquivos atuais | Gap | Migration | Backend | Frontend | Testes | Prio |
|---|---|---|---|---|---|---|---|---|
| `snapshot_run` / `snapshot_source_run` / `snapshot_change` | ⛔ | `cli/main.py::collect_cmd` roda coletor por coletor, sem agrupar | não existe "fotografia": cada coleta é isolada e sem status agregado | `m06_snapshots` | `obsv.snapshot.engine` com os 13 passos | página `/snapshots` | snapshot completo, snapshot parcial, cancelado | **P0** |
| Botão **ATUALIZAR FOTOGRAFIA** | ⛔ | — | painel é read-only exceto revisão e pin | — | `POST /api/snapshots` (assíncrono) | botão + progresso por fonte | 3ª rota de escrita, autorizada e rotulada | **P0** |
| Estados `queued/running/partial/completed/failed/cancelled/published` | ⛔ | `run.status` cobre só execução de suite | — | `m06_snapshots` | máquina de estados | selo por fonte | transição inválida é recusada | **P0** |
| Fonte que falha não apaga dado anterior; `stale`, `last_success_at`, `retry_after` | 🟡 | `collect` deixa o artefato antigo intacto (bom), mas ninguém registra falha | falha some do sistema: hoje só imprime no terminal | `m06_snapshots` (colunas em `external_source`) | registrar tentativa e erro | selo `stale` com data | fonte 500 não derruba as outras | **P0** |
| Bitemporalidade (`observed_at`, `source_published_at`, `valid_from`, `valid_to`, `snapshot_id`) | 🟡 | `observed_at` e `fetched_at`/`published_at` existem | falta `valid_from`/`valid_to`/`snapshot_id` — não dá para consultar "as of snapshot" | `m06_snapshots` | preencher no publish | seletor de data | consulta as-of devolve o estado antigo | **P0** |
| Diff (preço, contexto, provider, modalidade, alias, deprecação…) | 🟡 | `catalog/queries.py::price_changes` compara as duas últimas fotografias, só preço | 13 dos 14 tipos de mudança não existem | `m06_snapshots` | `diff_snapshots(a, b)` genérico | tela de diff A×B | diff detecta campo que sumiu | **P0** |
| Comparar snapshot A × B | ⛔ | — | — | — | `GET /api/snapshots/diff` | tela | — | P1 |

### 2.4 Fontes — §3, §4

| Requisito original | Status | Arquivos atuais | Gap | Migration | Backend | Frontend | Testes | Prio |
|---|---|---|---|---|---|---|---|---|
| OpenRouter `/models` | ✅ | `collect/openrouter.py` | — | — | — | `/catalogo` | `test_collect` | — |
| OpenRouter endpoints por modelo | ⛔ | — | 712 modelos × 1 request; precisa incremental e pacing | `m05_providers` | `collect_openrouter_endpoints` | perfil do modelo | fixture de endpoints | **P0** |
| OpenRouter performance (latência/throughput/uptime) | ⛔ | — | — | `m05_providers` | idem | gráfico | — | P1 |
| OpenRouter uso real (modelo servido, custo, fallback, request id) | 🟡 | `attempt` grava tudo isso **para as suas execuções** | uso da conta (fora do obsv) não é importado; exige `OPENROUTER_MANAGEMENT_KEY` | `m08_uso` | importador incremental de activity | página `/uso` | uso não vira benchmark | P1 |
| DeepSWE leaderboard | ✅ | `collect/deepswe.py` | — | — | — | `/externos` | `test_collect` | — |
| DeepSWE detalhe (trajectory, patch, por tarefa) | ⛔ | — | verificar disponibilidade pública antes | — | coletor de detalhe | — | — | P2 |
| ImageRouter | 🟡 | `collect/imagerouter.py` | preço por geração entra, mas sem `price_component`; sem modalidade estruturada | `m07_precos` | reescrever saída para componentes | catálogo de mídia | unidade não vira token | P1 |
| LLM Stats (`/models`, `/benchmarks`, `/scores`, `/rankings`, `/updates`) | 🔒 | `collect/__init__.py::NEEDS_CREDENTIALS` | HTTP 401 sem `LLM_STATS_API_KEY` | `m06_snapshots` (registro da fonte) | coletor + rate limit por endpoint | `/fontes` mostra NEEDS_AUTH | fixture, sem rede | **P0** quando houver chave |
| Artificial Analysis (LLM, imagem, edição, TTS, vídeo) | 🔒 | idem | HTTP 401 sem `ARTIFICIAL_ANALYSIS_API_KEY`; atribuição obrigatória | idem | coletor + atribuição visível | selo de atribuição | fixture | **P0** quando houver chave |
| Hugging Face (repo, revision, commit SHA, licença, lineage, safetensors) | ⛔ | — | `HF_TOKEN` opcional para público | `m04_identidade` (lineage) | coletor com commit SHA obrigatório | perfil do modelo aberto | nunca usar só `main` | **P0** |
| fal.ai (endpoints, OpenAPI, preço por unidade) | ⛔ | — | `FAL_KEY` para partes da Platform API | `m07_precos` | coletor + guardar OpenAPI cru | catálogo de mídia | parsing de OpenAPI | **P0** |
| Arena / LiveBench / SWE-bench / Aider / Terminal-Bench | ⛔ | — | usar repositório/dataset oficial, nunca scraping da UI | — | um coletor por fonte, mesmo contrato | leaderboards | fixture por fonte | P1 |
| Language: Global-MMLU, MMLU-ProX, Multi-IF, M-IFEval, FLORES-200, WMT | ⛔ | — | licença precisa ser verificada caso a caso | — | coletores de dataset | leaderboard Language | — | P1 |
| PT-BR: Prosa, Open PT LLM Leaderboard, ASSIN2, FaQuAD, ENEM | ⛔ | — | idem | — | idem | leaderboard PT-BR | — | P1 |
| Fontes editoriais (Akita, Simon Willison, Interconnects, …) | ⛔ | — | RSS onde houver; nunca vira benchmark automático | `m09_editorial` | `editorial_*` + classificador de afirmação | tela de evidência editorial | claim editorial não vira observação | P2 |
| Higgsfield / OpenArt (créditos, MCP) | ⛔ | — | sem API REST pública documentada | `m07_precos` | conector autenticado | — | conversão crédito→USD registra plano | P2 |

### 2.5 Preços — §8, §10.5

| Requisito original | Status | Arquivos atuais | Gap | Migration | Backend | Frontend | Testes | Prio |
|---|---|---|---|---|---|---|---|---|
| `price_snapshot` / `price_component` / `pricing_plan` / `credit_conversion_snapshot` | ⛔ | `catalog_model_snapshot.price_prompt_usd` + `price_completion_usd` + `pricing_json` | modelo de preço é bi-dimensional e só serve para texto; imagem/vídeo/TTS/ASR/GPU/crédito não cabem | `m07_precos` | `obsv.pricing` com unidades declaradas | componentes no perfil e no comparador | preço por imagem nunca vira preço por token | **P0** |
| Unidades de imagem/vídeo/áudio/GPU/crédito | ⛔ | ImageRouter deixa colunas de token nulas (correto, mas insuficiente) | — | `m07_precos` | idem | — | cada unidade tem teste | **P0** |
| Histórico append-only de preço | 🟡 | fotografias sucessivas em `catalog_model_snapshot` | funciona por acidente da modelagem; sem `valid_from`/`valid_to` | `m06`+`m07` | timeline de preço | linha histórica | preço antigo permanece após mudança | P1 |
| Preço anunciado × custo real | ✅ | `catalog_model_snapshot` (anunciado) vs `attempt.cost_usd` (telemetria) | manter separado ao generalizar | — | — | — | `test_executor` | — |
| Simulador de cenário (§8.5, §25) | ⛔ | — | — | — | `POST /api/scenarios/cost` | tela de simulação | cenário sem preço não inventa número | P1 |

### 2.6 Configuração de execução — §6, §7, §15 do briefing

| Requisito original | Status | Arquivos atuais | Gap | Migration | Backend | Frontend | Testes | Prio |
|---|---|---|---|---|---|---|---|---|
| `config_hash` canônico; config é o ponto do gráfico | ✅ | `core/hashing.py`, `db/models.py::ExecutionConfiguration` | **não mexer** | — | — | — | `test_hashing` | — |
| Sampling / reasoning / limites / routing | ✅ | `authoring/schema.py::Sampling, Reasoning, Limits, Routing` | — | — | — | — | `test_planner` | — |
| Parâmetros de LLM faltantes (`min_p`, `logit_bias`, `logprobs`, `tools`, `tool_choice`, `service_tier`, `verbosity`…) | 🟡 | `Routing` cobre order/allow_fallbacks/sort | vários campos da §7.1/§7.2 não são declaráveis | — (vive em `config_json`) | ampliar os modelos Pydantic | — | hash muda quando o parâmetro muda | P1 |
| Parâmetros de imagem/vídeo/TTS/ASR/3D | ⛔ | `modality` existe e default é `"text"` | adapters de mídia não existem | — | `provider_options_json` + schema por modalidade | — | parâmetro desconhecido não é descartado | P1 |
| Ligação com `model_release` e `provider_endpoint` | ⛔ | só `model_slug` textual | — | `m04`+`m05` (colunas nulas) | preencher progressivamente | — | config antiga sem release continua válida | **P0** |

### 2.7 Uso real — §10.8, §24 do briefing

| Requisito original | Status | Arquivos atuais | Gap | Migration | Backend | Frontend | Testes | Prio |
|---|---|---|---|---|---|---|---|---|
| `usage_session` / `usage_event` / `usage_cost_component` / `usage_feedback` / `usage_task_classification` | ⛔ | `attempt` cobre apenas execuções de suite | uso real do EduLingo/produção não entra | `m08_uso` | importador + classificador de tarefa | página `/uso` | uso real nunca vira benchmark | P1 |
| custo/sucesso, tokens/sucesso, fallback rate, provider share | 🟡 | `scoring/aggregate.py` calcula `cost_per_success` **dentro de uma run** | não existe para uso real | `m08_uso` | agregações | eixo do gráfico | — | P1 |

### 2.8 Agente — §13, §16–17 do briefing

| Requisito original | Status | Arquivos atuais | Gap | Migration | Backend | Frontend | Testes | Prio |
|---|---|---|---|---|---|---|---|---|
| Chave dedicada, modelo pinado, JSON Schema, sem escrita canônica | ✅ | `agent/client.py`, `core/settings.py` | **não mexer** | — | — | — | `test_measure` | — |
| Quatro papéis: `EXTRACTION_MODEL` / `IDENTITY_MODEL` / `JUDGE_MODEL` / `REPORT_MODEL` | 🟡 | `judge_model` e `report_model` em `Settings` | faltam extraction e identity | — | dois campos + validação de pin | — | papel sem chave é pulado com aviso | **P0** |
| Registro de custo/tokens/prompt hash de cada chamada do agente | 🟡 | custo volta em `AgentResult`, gravado só em `measurement.cost_usd` | chamada de extração/identidade não tem onde ser gravada | `m10_agente` | tabela `agent_invocation` | — | toda chamada tem procedência | **P0** |
| 15 ferramentas (`fetch_source_artifact`, `find_model_candidates`, …) | ⛔ | — | — | — | camada de tools | — | ferramenta não escreve canônico | P1 |
| Assistente em linguagem natural | ⛔ | — | — | — | `POST /api/assistant/query` | tela `/assistente` | recusa responder sem cobertura | P1 |

### 2.9 Leaderboards, gráficos e comparador — §17, §18, §19–22 do briefing

| Requisito original | Status | Arquivos atuais | Gap | Migration | Backend | Frontend | Testes | Prio |
|---|---|---|---|---|---|---|---|---|
| Leaderboard da suite própria com perfil versionado, cobertura e Pareto | ✅ | `scoring/aggregate.py`, `app/page.tsx` | **não mexer** | — | — | — | `test_scoring` | — |
| Motor genérico de leaderboard (Language, PT-BR, Code, Image, TTS, ASR, Low Cost…) | ⛔ | leaderboard só existe por `run_id` | — | — | `obsv.leaderboards` sobre definição YAML | menu de leaderboards | leaderboard sem dado avisa | P1 |
| Eixo X/Y selecionáveis, cor, tamanho, zoom, IC, export | 🟡 | `components/ScatterPlot.tsx` (log opcional, Pareto, rótulo seletivo) | eixos são fixos por tela; sem zoom, IC, export | — | `GET /api/pareto` genérico | migrar motor de gráfico (avaliar ECharts) | eixo log com valor ≤ 0 | P1 |
| Configurações do mesmo release ligadas por linha | 🟡 | `ScatterQualityCost.tsx` passa `group` | só liga dentro de uma run própria; DeepSWE não tem release resolvido | depende de `m04` | — | — | high→xhigh→max conectado | P1 |
| Custo cresce à esquerda→direita; melhor = superior esquerdo; inversão opcional | ✅ | `ScatterPlot.tsx` | falta o toggle de inversão para reproduzir fonte externa | — | — | toggle | — | P2 |
| Comparador 2–20 modelos/configurações | 🟡 | `app/comparar/page.tsx` (máx. 6, por slug de catálogo) | não compara *configurações*; busca por slug e não por identidade; sem radar/histórico/cenário; sem "só campos comuns" | depende de `m04` | `POST /api/compare` | reescrever tela | ausência nunca vira zero | P1 |
| Perfil do modelo (página individual) | ⛔ | — | 12 blocos da §18.3 | depende de `m04`+`m05`+`m07` | `GET /api/models/{id}` e derivadas | `/modelo/[id]` | — | **P0** (depois da identidade) |
| Home com resumo do último snapshot | ⛔ | `/` é o leaderboard da suite | — | depende de `m06` | `GET /api/home` | nova home | — | P1 |
| Menu com 12 seções | 🟡 | `Nav.tsx` com 6 | faltam Home, Modelo, Leaderboards, Snapshots, Fontes, Identidade, Uso real, Assistente | — | — | — | — | P1 |
| Export CSV/JSON/Markdown com snapshot+filtros+versões | 🟡 | `export/writer.py` (leaderboard md/csv, attempts, measurements) | não carrega snapshot nem filtros; sem PNG/SVG | — | cabeçalho de procedência no export | botão de export | export declara a fotografia | P1 |

### 2.10 Operação — §23, §24, §27–28 do briefing

| Requisito original | Status | Arquivos atuais | Gap | Migration | Backend | Frontend | Testes | Prio |
|---|---|---|---|---|---|---|---|---|
| Scheduler local com cadência por fonte | ⛔ | — | precisa usar o **mesmo** pipeline do botão | `m06_snapshots` (`cadence_seconds`) | APScheduler no worker | edição de cadência em `/fontes` | scheduler idempotente | P1 |
| `docker-compose.yml` (api, dashboard, worker) | ⛔ | `scripts/*.sh` para dev local | `bun run setup`/`dev` precisa continuar funcionando | — | Dockerfile por serviço, SQLite em volume | — | build sobe e responde `/api/health` | P1 |
| Credenciais opcionais por fonte, com estado NEEDS_AUTH | 🟡 | `NEEDS_CREDENTIALS` é um dict literal em código | não há mapeamento fonte→variável de ambiente nem estado no banco | `m06_snapshots` | `auth_env_var`, `requires_auth` | painel de fontes | segredo nunca chega ao browser | **P0** |
| Backup, integrity check, restore | ⛔ | — | — | — | `obsv db backup/check` | — | restore de fixture | P2 |
| FTS5 para busca textual | ⛔ | busca é `LIKE` em `catalog/queries.py` | — | `m11_busca` | tabela virtual + triggers | busca do comparador | — | P2 |
| Testes de contrato contra API real, separados dos unitários | ⛔ | todos os 102 testes usam fixture (correto) | falta a suíte explícita `-m contract` | — | marcador pytest + `bun run test:contract` | — | — | P1 |

### 2.11 EduLingo e linguagem — §14, §13–14 do briefing

| Requisito original | Status | Arquivos atuais | Gap | Migration | Backend | Frontend | Testes | Prio |
|---|---|---|---|---|---|---|---|---|
| Suite PT-BR de exemplo | 🟡 | `benchmarks/exemplo-ptbr/` (2 casos, 7 métricas) | é uma prova de conceito, **não** é o ELQI | — | — | — | `test_authoring` | — |
| ELQI com 20 dimensões | ⛔ | — | 18 dimensões faltando | — | `benchmarks/edulingo/` | leaderboard ELQI | rubrica versionada | P1 |
| Variantes en-US/en-GB, pt-BR/pt-PT, es-LATAM/es-ES, fr-FR | ⛔ | — | — | — | `benchmarks/language/` | filtro de variante | variante não é fundida | P1 |
| TTS / ASR / conversa de voz | ⛔ | adapter é só texto (`modality` default `"text"`) | precisa de adapter de áudio | — | `obsv.runtime.tts`, `obsv.runtime.asr` | leaderboards | WER calculado sem rede | P1 |
| Resultado externo e próprio nunca fingidos como a mesma métrica | ✅ | telas separadas, `benchmark_observation` vs `measurement` | manter ao juntar num comparador de colunas | — | — | colunas rotuladas por procedência | — | — |

---

## 3. Proposta de migrations

Todas incrementais, `down_revision` encadeado a partir de `2e8cd4dbf2e9`. **Nenhuma tabela
existente é removida ou renomeada.** Colunas novas em tabelas existentes entram sempre
`NULL`-áveis, para que as 1050 fotografias e as 102 observações atuais continuem válidas
enquanto a identidade é resolvida progressivamente.

| # | Revisão | Tabelas novas | Alterações em tabelas existentes |
|---|---|---|---|
| M1 | `m04_identidade` | `model_creator`, `model_family`, `model_release`, `model_variant`, `model_relation`, `model_alias`, `source_entity`, `identity_candidate`, `identity_review` | `catalog_model_snapshot` += `model_release_id?`, `source_entity_id?`; `benchmark_observation` += `model_release_id?`, `execution_configuration_id?`; `execution_configuration` += `model_release_id?` |
| M2 | `m05_providers` | `provider`, `provider_endpoint`, `endpoint_alias`, `endpoint_capability_snapshot`, `endpoint_performance_snapshot` | `attempt` += `provider_endpoint_id?`; `execution_configuration` += `provider_endpoint_id?`; `benchmark_observation` += `provider_endpoint_id?` |
| M3 | `m06_snapshots` | `snapshot_run`, `snapshot_source_run`, `snapshot_change` | `source_artifact` += `snapshot_id?`, `license?`; `catalog_model_snapshot` += `snapshot_id?`, `valid_from?`, `valid_to?`; `benchmark_observation` += `snapshot_id?`, `source_published_at?`; `external_source` += `access_method`, `requires_auth`, `auth_env_var?`, `cadence_seconds?`, `last_success_at?`, `last_attempt_at?`, `last_error?`, `retry_after?`, `rate_limit_note?`, `license?` |
| M4 | `m07_precos` | `price_snapshot`, `price_component`, `pricing_plan`, `credit_conversion_snapshot`, `exchange_rate_snapshot` | — (colunas antigas de preço **permanecem** e continuam sendo escritas até a UI migrar) |
| M5 | `m08_uso` | `usage_session`, `usage_event`, `usage_cost_component`, `usage_feedback`, `usage_task_classification` | — |
| M6 | `m09_editorial` | `editorial_source`, `editorial_author`, `editorial_item`, `editorial_claim`, `editorial_evidence` | — |
| M7 | `m10_agente` | `agent_invocation` (papel, modelo pinado, prompt sha256, custo, tokens, artefato de evidência) | — |
| M8 | `m11_busca` | tabela virtual FTS5 + triggers sobre catálogo e aliases | — |

**Backfill, não destruição.** Um comando idempotente `obsv identity backfill` lê as 1050
fotografias e as 102 observações e **propõe** aliases com `review_status = 'pending'`. Nenhum
`model_release` é criado a partir de nome de exibição sem validação — é exatamente o erro que a
spec proíbe na §5.3. O que a heurística não resolver fica na fila.

**Compatibilidade durante a transição:** enquanto `model_release_id` for nulo, todas as telas
atuais continuam funcionando pelo `model_slug`, como hoje.

---

## 4. Fases e dependências

```
A. fundação ──┬─▶ B. catálogo LLM ──┬─▶ C. leaderboards ──┐
              │                     │                     ├─▶ F. agente ──▶ G. operação
              └─▶ D. multimídia ────┴─▶ E. EduLingo ──────┘
```

| Fase | Entrega | Depende de | Migrations |
|---|---|---|---|
| **A** | identidade + aliases + providers/endpoints + snapshot engine + preços genéricos + telas de snapshot e revisão | — | M1–M4 |
| **B** | OpenRouter completo, LLM Stats, Artificial Analysis, Hugging Face, perfil do modelo, comparador 2–20, histórico de preço | A (identidade resolve nomes; preço genérico recebe as unidades) | — |
| **C** | motor de leaderboard, eixos arbitrários, filtro por snapshot, Pareto, comparação histórica | A + B | — |
| **D** | fal.ai, mídia do OpenRouter, AA media, ImageRouter completo, leaderboards de imagem/vídeo/TTS/ASR | A (preço genérico é pré-requisito duro) | — |
| **E** | benchmarks de linguagem, PT-BR/EN/ES/FR, Prosa, ELQI v1, voz | C + D (voz precisa de adapter de mídia) | — |
| **F** | extração, apoio à identidade, relatórios, consulta natural, claims editoriais | A + B | M6, M7 |
| **G** | scheduler, Docker Compose, backup, integrity, health | A (scheduler usa o pipeline de snapshot) | — |

---

## 5. O que fica intacto

Não recebe uma linha de alteração nesta fase — é o núcleo que já funciona e está coberto por
teste:

- `core/hashing.py` — hash canônico de configuração;
- `authoring/` — schema e loader de suite, `spec_sha256`, manifesto de arquivos;
- `compile/planner.py` — matriz materializada, retomada, custo estimado;
- `runtime/openrouter.py` e `runtime/executor.py` — adapter, telemetria, retry, orçamento;
- `metrics/` — quatro famílias, cegueira do juiz, fila humana;
- `scoring/aggregate.py` — perfis versionados, cobertura, normalização, Pareto;
- `agent/client.py` — chave dedicada, modelo pinado, JSON Schema;
- `catalog/policy.py` — política de curadoria e precedência;
- os 102 testes existentes.

## 6. O que será generalizado (sem reescrita)

| Componente | Hoje | Depois | Como sem quebrar |
|---|---|---|---|
| `collect/base.py` | função `fetch_artifact` + helpers | `Collector` com `discover/fetch/parse/normalize/validate` (§12) | os 3 coletores atuais passam a implementar o protocolo mantendo o corpo; `fetch_artifact` continua sendo a base |
| `external_source` | metadados fixos no código | registry com auth, cadência, health, licença | colunas novas nulas; `get_or_create_source` reaplica |
| Preço | duas colunas de token | `price_component` por unidade | colunas antigas continuam preenchidas até a UI migrar |
| `_catalog_index` (sugestão de casamento) | derivada no request e descartada | `model_alias` persistido com evidência e revisão | a sugestão continua existindo como fallback rotulado enquanto a fila não é resolvida |
| `ScatterPlot.tsx` | eixos fixos por tela, SVG próprio | eixos selecionáveis, zoom, IC, export | decisão técnica ECharts × SVG fica **no início da Fase C**, com o custo medido, não por apego |
| `api/app.py` | 1 arquivo, ~890 linhas, 16 rotas | routers por domínio (`models`, `snapshots`, `sources`, `identity`, `assistant`) | mesma URL, mesmo contrato; só muda o arquivo |
| `Nav.tsx` | 6 seções | 12 | drawer já suporta |

---

## 7. Riscos técnicos

| # | Risco | Consequência | Mitigação |
|---|---|---|---|
| R1 | **Fusão errada de identidade** — `claude-opus-5` (DeepSWE, sem fabricante no nome) casar com o release errado | comparação inválida apresentada como verdade; é o pior defeito possível neste produto | nada é fundido sem `confidence` + `match_method` + evidência; abaixo de 0,98 vai para fila; agente sugere e nunca escreve |
| R2 | **SQLite com escrita concorrente** — snapshot em worker + painel lendo | `database is locked` | WAL já ligado; escrita concentrada no worker, `busy_timeout`, transações curtas; nunca duas fotografias simultâneas |
| R3 | **Volume de requests do OpenRouter** — endpoints de 712 modelos por fotografia | rate limit, fotografia que nunca termina | só modelos que a política deixa entrar + monitorados; ETag/Last-Modified; incremental por padrão, full refresh explícito |
| R4 | **Credenciais ausentes** (AA, LLM Stats, HF, fal) | metade da Fase B fica parada | conector implementado + fixture + teste **antes** da chave; estado NEEDS_AUTH visível; nunca coletar sem autorização |
| R5 | **Migração de preço** para componentes | UI atual quebra | escrita dupla durante a transição; UI migra depois, com teste em cima do valor antigo |
| R6 | **Trocar o motor de gráfico** | regressão visual e de acessibilidade num painel que já passou por verificação de contraste/CVD | avaliar com protótipo de uma tela; só migra se resolver zoom+IC+export com bundle aceitável; a paleta validada é requisito, não a biblioteca |
| R7 | **Escopo** — 43 requisitos, 8 migrations | entrega grande que não fecha | uma fatia vertical por vez, cada uma com migration+backend+API+UI+teste+doc e `bun run check` verde |
| R8 | **Licença de dataset** (Prosa, ENEM, ASSIN2…) | redistribuição indevida | verificar licença por dataset antes de coletar; registrar em `external_source.license`; não redistribuir |

---

## 8. BLOCKED — registrado, não escondido

| Item | Motivo | Fonte | Alternativa enquanto isso |
|---|---|---|---|
| Artificial Analysis | HTTP 401; exige `ARTIFICIAL_ANALYSIS_API_KEY` e atribuição visível | https://artificialanalysis.ai/api-reference | conector + fixture prontos; estado NEEDS_AUTH no painel |
| LLM Stats | HTTP 401; exige `LLM_STATS_API_KEY` | https://docs.llm-stats.com/api-reference/introduction | idem |
| fal.ai (uso/billing) | exige `FAL_KEY`; catálogo/OpenAPI é público | https://fal.ai/docs/api-reference/platform-apis/for-models | coletar só a parte pública |
| Uso real da conta OpenRouter | exige `OPENROUTER_MANAGEMENT_KEY` | OpenRouter | telemetria própria (`attempt`) já cobre as suas execuções |
| Higgsfield / OpenArt | sem API REST pública documentada | pesquisa da spec §3.8/§3.9 | MCP autenticado quando autorizado; nunca scraping antes de validar termos |
| Métricas `llm_judge` contra juiz real | `OBSV_AGENT_API_KEY` não configurada | — | implementado e testado com agente falso; basta criar a chave dedicada |

---

## 9. Primeiro vertical slice

**Fase A, fatia 1 — identidade canônica com fila de revisão.**

Escolhida porque é o item que o briefing marca como prioridade máxima, e porque quase tudo
depois depende dela: perfil do modelo, comparador por identidade, leaderboards que juntam
fontes, diff de alias, e o próprio snapshot (que resolve identidade no passo 8).

| Etapa | Entrega |
|---|---|
| Migration | `m04_identidade` — 9 tabelas novas + colunas nulas em 3 tabelas existentes |
| Backend | `obsv.identity`: normalização, extração creator/family, pipeline determinístico de casamento (ID oficial → alias aprovado → creator+release → slug canônico → specs), `propose_identity()`, `obsv identity backfill` |
| API | `GET /api/models`, `GET /api/models/{id}`, `GET /api/models/{id}/aliases`, `GET /api/identity/review`, `POST /api/identity/review/{id}` |
| UI | `/identidade` — fila de casos ambíguos, um por vez, com evidência ao lado e as alternativas; aliases visíveis no catálogo |
| Fixtures | nomes reais já coletados: 338 slugs do OpenRouter, 102 refs do DeepSWE, 374 do ImageRouter |
| Testes | alias temporal (`latest` nunca vira release), `preview` preservado, `high/max/xhigh` é configuração e não nome, quantização pertence ao endpoint, ambiguidade vai para fila, agente não escreve canônico, backfill idempotente |
| Docs | `docs/model-identity.md` + README com estado real |

**Critério de pronto:** encontrar um modelo pelo nome de qualquer uma das três fontes já
coletadas, ver todos os seus aliases, e nenhum casamento gravado sem evidência ou revisão.

Fatias seguintes da Fase A, na ordem: providers/endpoints → snapshot engine (botão
**ATUALIZAR FOTOGRAFIA**) → preços genéricos.
