# Checklist do observatório — estado vivo

**Última atualização:** 6 de agosto de 2026 · branch `feat/observatorio-v2`
**Baseline:** `bun run check` verde — ruff · 199 testes · ESLint + `tsc`

Legenda: `[ ]` não começado · `[~]` em andamento · `[x]` pronto e testado · `[🔒]` bloqueado
(credencial/licença/termos) · `[-]` decidido não fazer, com motivo.

> Regra deste arquivo: um item só vira `[x]` quando tem migration (se precisar), backend, API,
> UI, fixture, teste e documentação — e `bun run check` passou depois dele. Stub não é `[x]`.

---

## 0. Estado agregado

| Fase | Itens | Prontos | Andamento |
|---|---:|---:|---|
| A — fundação | 98 | 82 | `[~]` fatia 1 (identidade) entregue; próxima: providers/endpoints |
| B — catálogo LLM | 39 | 13 | `[~]` Hugging Face, perfil e comparador 2–20 |
| C — leaderboards | 26 | 18 | `[~]` motor, 6 recortes, eixos livres e IC |
| D — multimídia | 31 | 0 | `[ ]` |
| E — EduLingo | 27 | 0 | `[ ]` |
| F — agente | 21 | 0 | `[ ]` |
| G — operação | 17 | 11 | `[~]` scheduler e Docker |
| **total** | **272** | **134** | |

Invariantes que nunca podem regredir (verificados por teste, ver §H):
`spec_sha256` · `config_hash` · retomada de execução · orçamento · cegueira do juiz ·
perfis versionados · cobertura ≠ zero · Pareto · artefato bruto com sha256 · política de
catálogo · procedência de todo número externo.

---

## A. Fundação do observatório

### A1. Identidade canônica  `[x]` — migration `84126b794e87`

**Migration `m04_identidade`**  → entregue como `84126b794e87`

- [x] `model_creator` (slug único, nome, homepage)
- [x] `model_family` (creator + slug único)
- [x] `model_release` (canonical_key único `creator/family/release`, data, versão, licença, open weight, contagem de parâmetros, deprecação)
- [x] `model_variant` (tabela criada; preenchida quando o coletor do Hugging Face existir)
- [x] `model_relation` (tabela criada, com evidência obrigatória; idem)
- [x] `source_entity` (ID da fonte, sem tradução, por fonte+tipo)
- [x] `model_alias` (alias cru, normalizado, release, endpoint, config, validade, confiança, método, revisão, revisor, evidência, `hints_json`)
- [x] `identity_candidate` (proposta com confiança, método, justificativa, evidência)
- [x] `identity_review` (log append-only de decisão humana)
- [x] colunas nuláveis: `catalog_model_snapshot.model_release_id`, `.source_entity_id`
- [x] colunas nuláveis: `benchmark_observation.model_release_id`, `.source_entity_id`, `.execution_configuration_id`
- [x] coluna nulável: `execution_configuration.model_release_id`
- [x] roundtrip `downgrade`+`upgrade` verificado com os dados reais: 1050 fotografias, 102 observações, 36 attempts e 180 medições intactos

> Nota técnica: as colunas entram por `ALTER TABLE ADD COLUMN` direto, não por
> `batch_alter_table`. Batch recria a tabela, e recriar `execution_configuration` significa
> DROP — o que quebra as chaves que `attempt` e `run_target` já apontam para ela.

**Backend `obsv.identity`**

- [x] `normalize_alias()` — forma comparável, sem resolver identidade (ponto vira traço)
- [x] `parse_alias()` — separa creator, família, release, e o que **não** é nome
- [x] regra: `latest` é alias temporal, nunca release canônico
- [x] regra: `preview` continua identificável como release próprio
- [x] regra: `high/max/xhigh/medium/low` é configuração, não nome — com guarda para `qwen-max`
- [x] regra: harness pertence à configuração
- [x] regra: provider não pertence à família
- [x] regra: quantização pertence ao endpoint/artefato
- [x] regra: service tier pertence ao endpoint/configuração
- [x] regra: identificador original da fonte nunca é apagado
- [~] pipeline de casamento da §5.5 — 5 dos 9 degraus: id estruturado, família+release único, variante datada, similaridade textual, decisão humana. Faltam: relações do Hugging Face, comparação de specs, agente LLM
- [x] aprovação automática só com ≥0,98, regra determinística e candidato único
- [x] conflito entre fontes não sobrescreve: vira candidato paralelo na fila
- [x] `obsv identity backfill` idempotente (2ª execução: 0 aliases novos)

**API**

- [x] `GET /api/models` (busca por identidade, cobre alias de qualquer fonte)
- [x] `GET /api/models/{id}`
- [x] `GET /api/models/{id}/aliases`
- [x] `GET /api/identity/review` (fila + contagem)
- [x] `POST /api/identity/review/{id}` (decisão humana — 3ª rota de escrita)

**UI**

- [x] `/identidade` — fila, um caso por vez, com candidatos, confiança e justificativa
- [x] `/modelos` — lista canônica com busca por nome de qualquer fonte
- [x] `/modelo/[id]` — perfil: identidade, aliases, catálogo, externos, execuções próprias
- [x] links no menu
- [ ] coluna de identidade na tela de catálogo (fica para a fatia de providers)

**Testes** — 26 novos, nenhum toca a rede

- [x] `latest` nunca vira release canônico
- [x] `preview` preservado como identidade própria
- [x] esforço de raciocínio não cria release novo (os cinco do DeepSWE viram um modelo só)
- [x] `qwen-max` não perde o `max`
- [x] quantização e tier saem da identidade
- [x] harness não entra na identidade
- [x] alias ambíguo vai para a fila em vez de casar
- [x] variante datada pergunta em vez de duplicar
- [x] decisão humana grava log e sobrevive a novo backfill
- [x] aprovar sem release é recusado
- [x] `propose()` não escreve identidade (é o caminho do agente)
- [x] backfill roda duas vezes sem duplicar
- [x] identificador da fonte sobrevive ao backfill
- [x] nome de exibição não depende da ordem da coleta
- [x] API: modelos, perfil, fila, decisão e decisão inválida

**Docs**

- [x] `docs/model-identity.md`
- [x] README com o estado real e os comandos

**Resultado sobre os dados reais:** 731 aliases · 580 releases · 693 aprovados por regra
determinística · 38 na fila · 993 linhas de catálogo, 90 observações e 3 configurações
vinculadas. `anthropic/claude-opus/5` reúne OpenRouter, ImageRouter e DeepSWE.

### A2. Providers e endpoints  `[x]` — migration `d12ca99220ce`

- [x] migration: `provider`, `provider_endpoint`, `endpoint_alias`, `endpoint_capability_snapshot`, `endpoint_performance_snapshot`
- [x] colunas nuláveis `provider_endpoint_id` em `attempt`, `execution_configuration`, `benchmark_observation`
- [x] coletor `/models/{slug}/endpoints` do OpenRouter, em lote com limite e aviso do que ficou de fora
- [x] capacidades: quantização, contexto, max prompt/completion, parâmetros, caching, status, preço bruto por componente
- [x] performance: uptime 5m/30m/1d; latência e throughput ficam **nulos** porque a fonte não os publica nesta rota
- [x] região extraída do `tag` só quando parece região (`amazon-bedrock/claude-on-aws` não vira região)
- [x] **evidência de identidade**: o gateway declara qual modelo o endpoint serve (`anthropic/claude-opus-5-20260723`), e isso resolve o nome datado com artefato de origem
- [x] UI: card "quem serve este modelo" no perfil, com preço e uptime por provider
- [x] API `GET /api/models/{id}/providers`
- [x] testes (9): provider ≠ fabricante, quantização no endpoint, região só quando é região, evidência do gateway, evidência não sobrescreve decisão humana, percentil ausente não vira zero, segunda coleta não duplica, falha de um modelo não derruba o lote, corte de lote avisa
- [ ] `endpoint_alias` populado (tabela criada; espera uma segunda fonte que nomeie endpoints)
- [ ] endpoint pinning entra no `config_hash` (fica para quando o executor escolher endpoint)
- [ ] `attempt.provider_endpoint_id` preenchido pelo executor a partir do provider que serviu

### A3. Snapshot engine — botão ATUALIZAR FOTOGRAFIA  `[x]` — migration `ea00576cab6e`

- [x] migration: `snapshot_run`, `snapshot_source_run`, `snapshot_change`
- [x] bitemporalidade: `snapshot_id`, `valid_from`, `valid_to`, `source_published_at`
- [x] saúde em `external_source`: `access_method`, `requires_auth`, `auth_env_var`, `cadence_seconds`, `stale_after_seconds`, `last_success_at`, `last_attempt_at`, `last_error`, `retry_after`, `rate_limit_note`, `license`
- [x] estados `queued/running/partial/completed/failed`; `partial` e `completed` são publicadas
- [x] os passos da §9.1, na ordem, com a lista de fontes congelada no início
- [x] fonte que falha **não** apaga dado anterior; vira `com_erro` e a fotografia vira parcial
- [x] fonte sem credencial vira `skipped` com NEEDS_AUTH — não `failed`
- [x] diff de modelo (preço entrada/saída, contexto, modalidade, entrada/saída do catálogo)
- [x] diff de endpoint (preço, quantização, apareceu/sumiu)
- [x] diff de benchmark (valor, apareceu/sumiu)
- [x] severidade: preço +20% e sumiço = alta; queda e contexto = média; novo = info
- [x] `POST /api/snapshots` (em segundo plano, uma por vez), `GET /api/snapshots`, `/{id}`, `/{id}/status`, `/{id}/changes`, `/diff`
- [x] `GET /api/sources` com saúde, `GET /api/sources/{slug}/health`, `POST /api/sources/{slug}/collect` pelo mesmo pipeline
- [x] UI `/snapshots`: botão, progresso por fonte, lista de mudanças com severidade e variação
- [x] UI `/fontes`: estado, acesso, credencial (nome da variável, nunca o valor), último sucesso, último erro, atribuição, termos
- [x] segredo nunca chega ao browser (teste)
- [x] CLI `obsv snapshot create|list|show|diff` e `obsv sources` com saúde
- [x] testes (15): severidade de preço, novo/removido, **fonte sem dado novo não gera remoção**, estado vigente vs carimbado, primeira fotografia, falha parcial, NEEDS_AUTH, payload idêntico, stale, segredo, fonte listada sem chave
- [ ] `as of snapshot` nas telas (`snapshot_para_data()` existe no backend)
- [ ] comparar duas fotografias quaisquer (hoje o diff é sempre contra a anterior; o endpoint recusa pares nunca comparados em vez de inventar)
- [ ] rollback lógico de fotografia

### A4. Preços genéricos  `[x]` — migration `661da3f150a0`

- [x] migration: `price_snapshot`, `price_component`, `pricing_plan`, `credit_conversion_snapshot`, `exchange_rate_snapshot`
- [x] unidades de texto (token, milhão, raciocínio, cache leitura/escrita, requisição, busca web, tool call)
- [x] unidades de imagem (imagem, megapixel, step, edição)
- [x] unidades de vídeo (segundo, vídeo, geração)
- [x] unidades de TTS (caractere, milhão de caracteres, segundo, minuto)
- [x] unidades de ASR (minuto, segundo)
- [x] unidades de GPU (segundo, minuto, hora)
- [x] créditos: `credito` + `creditos_por_geracao`; conversão exige plano e fórmula
- [x] `minimum_charge` e `billing_increment` no componente
- [x] **unidade incompatível com o tipo é recusada** na escrita, não corrigida em silêncio
- [x] conversão só entre escalas da mesma grandeza; imagem→token é recusado
- [x] escrita dupla: colunas antigas continuam preenchidas até a UI migrar
- [x] coletores do OpenRouter (catálogo e endpoint) e do ImageRouter gravam componentes
- [x] `catalog prices-backfill` converte o que já foi coletado (1423 leituras, 4619 componentes)
- [x] timeline append-only por componente
- [x] simulador de cenário com 9 perfis; ausência entra em `faltando` e derruba a cobertura
- [x] API `GET /api/models/{id}/prices`, `GET /api/scenarios`, `POST /api/scenarios/cost`
- [x] UI: card de preço por unidade + simulação mensal no perfil do modelo
- [x] testes (18): unidade × tipo, conversão recusada, ausente ≠ zero, zero declarado é informação, ImageRouter por geração, idempotência, histórico append-only, cenário com e sem cobertura
- [ ] coletor de plano/crédito (Higgsfield, OpenArt — Fase D)
- [ ] custo real × custo anunciado lado a lado

---

## B. Catálogo de LLM  `[~]`

- [x] OpenRouter completo (modelo, arquitetura, tokenizer, modalidades, supported_parameters)
- [x] OpenRouter endpoints (ver A2)
- [~] OpenRouter performance — uptime sim; latência e throughput **a fonte não publica** nesta rota
- [ ] OpenRouter uso real da conta `[🔒 OPENROUTER_MANAGEMENT_KEY]`
- [ ] LLM Stats `[🔒 LLM_STATS_API_KEY]`
- [ ] Artificial Analysis `[🔒 ARTIFICIAL_ANALYSIS_API_KEY]`
- [x] **Hugging Face** — repo, **commit SHA obrigatório**, downloads, likes, licença, pipeline, biblioteca, idiomas, parâmetros por dtype, tags, card
- [x] lista de repositórios monitorados explícita e versionada (`sources-watch.yaml`)
- [x] repositório **não** cria identidade canônica; entra como alias para a fila
- [x] repositório enriquece release já resolvido (open_weight, licença, parâmetros) sem sobrescrever
- [x] testes do HF (11): commit obrigatório, licença do card e da tag, sem lista não varre o Hub, casamento com release conhecido, não sobrescreve decisão humana, idempotência
- [x] perfil do modelo `/modelo/[id]` com identidade, aliases, endpoints, pesos abertos, preços, externos e execuções próprias
- [x] histórico de preço (append-only, por componente)
- [ ] `model_relation` preenchido quando o card declara `base_model` **e** o base é resolvível
- [x] comparador 2–20 **modelos** pela identidade canônica (specs, preço por componente, custo por cenário, externos)
- [ ] comparador de **configurações** (high × xhigh × max lado a lado)
- [x] comparador: só campos comuns × mostrar tudo
- [ ] reconciliação canônica com LLM Stats e Artificial Analysis (depende das chaves)

## C. Leaderboards  `[~]`

> **Home entregue** (fora da ordem, porque junta o que as fatias A e B produziram):
> última fotografia com fontes ok/falha/pulada, contagem do catálogo, filas de identidade e
> de revisão, mudanças de severidade alta/média, gasto real acumulado e execuções recentes.
> A barra de execução/perfil some nas telas que não a usam — controle que não faz nada é pior
> do que controle nenhum.

- [x] motor genérico sobre definição versionada (`leaderboards/*.yaml`, com `version`)
- [x] três origens: benchmark externo, catálogo e suite própria
- [x] cada linha carrega a procedência (artefato+sha256+URL, ou run+`config_hash`)
- [x] configuração diferente é linha diferente; nunca média entre esforços
- [x] ausência não vira zero; zero declarado vira "grátis"
- [x] identidade não resolvida usa o nome da fonte **e avisa**
- [x] Pareto sobre (custo, valor), respeitando `maior_e_melhor`
- [x] filtros: creator, modalidade, pesos abertos, contexto mínimo, teto de preço, esforço, harness
- [x] Code · Agentic Code (`code-agentico`, `code-agentico-pass4`)
- [x] Low Cost (`baixo-custo`), contexto longo, Open Weight (`pesos-abertos`)
- [x] PT-BR a partir da suite própria (`ptbr-edulingo`)
- [x] scatter com Pareto, escala log em X **e** em Y, e configurações do mesmo modelo ligadas por linha
- [x] Pareto recalculado nos eixos escolhidos — estrela que aponta a fronteira errada é pior que estrela nenhuma
- [x] CLI `obsv leaderboard` e API `GET /api/leaderboards[/{slug}]`
- [x] testes (10): definições do repositório carregam, campo desconhecido recusado, cada configuração é uma linha, Pareto, procedência, filtro conta quem ficou de fora, benchmark não coletado avisa
- [ ] Language · EN · ES · FR · EduLingo (motor pronto; faltam os dados — Fase E)
- [ ] Image · Video · TTS · ASR · Voice · Multimodal (Fase D)
- [ ] Low Latency (falta a fonte publicar latência)
- [ ] escolha manual de modelos dentro de um leaderboard
- [x] eixos X/Y livres, com direção de "melhor" declarada por eixo
- [ ] zoom, seleção e export PNG/SVG
- [x] intervalos de confiança no scatter, só onde a fonte publica
- [ ] tooltip completo (release, provider, endpoint, harness, snapshot)
- [ ] inversão opcional do eixo, só para reproduzir fonte externa
- [ ] filtro por snapshot/data ("as of")
- [ ] decisão SVG × ECharts — adiada: o SVG entregou Pareto, log e linhas entre configurações sem biblioteca

## D. Multimídia

- [ ] fal.ai: endpoints, categoria, status, OpenAPI cru preservado, request/response schema, preço, estimador
- [ ] descoberta automática de parâmetro novo pelo schema (sem migration por parâmetro)
- [ ] OpenRouter mídia (imagem, áudio, vídeo, embeddings, transcrição)
- [ ] Artificial Analysis mídia
- [ ] ImageRouter completo, com componentes de preço
- [ ] modalidades separadas: entrada × saída
- [ ] adapters: imagem, vídeo, TTS, ASR, música, 3D
- [ ] parâmetros por modalidade + `provider_options_json`
- [ ] leaderboards de mídia com normalização (não comparar 480p/5s com 1080p/15s)

## E. EduLingo e linguagem

- [ ] `benchmarks/language/` e `benchmarks/edulingo/`
- [ ] ELQI v1 com as 20 dimensões
- [ ] variantes en-US/en-GB · pt-BR/pt-PT · es-LATAM/es-ES · fr-FR
- [ ] avaliação híbrida: determinístico + juiz + humano (já existe o motor)
- [ ] prevenção de viés: múltiplos juízes, ordem randomizada, acordo medido, test set congelado
- [ ] TTS: naturalidade, pronúncia, sotaque, prosódia, estabilidade, custo/minuto
- [ ] ASR: WER, CER, sotaques, ruído, code-switching, diarização
- [ ] conversa de voz: latência fim a fim, turn taking, barge-in
- [ ] resultado externo e próprio como colunas distintas, nunca a mesma métrica

## F. Agente

- [ ] quatro papéis: `EXTRACTION_MODEL`, `IDENTITY_MODEL`, `JUDGE_MODEL`, `REPORT_MODEL`
- [ ] `agent_invocation`: papel, modelo pinado, prompt sha256, custo, tokens, evidência
- [ ] 15 ferramentas da §13.3
- [ ] o agente **não pode**: escrever identidade canônica, sobrescrever benchmark, inventar valor, remover evidência, substituir coletor
- [ ] assistente em linguagem natural `/assistente`
- [ ] recusa explícita quando a cobertura é insuficiente
- [ ] fontes editoriais + rubrica de confiabilidade
- [ ] claims viram hipótese de teste, nunca benchmark oficial

## G. Operação  `[~]`

- [x] scheduler local com cadência por fonte, usando **o mesmo pipeline** do botão
- [x] só coleta o que venceu — respeitar a cadência é respeitar o rate limit da fonte
- [x] falha não zera o relógio: a fonte continua vencida até dar certo
- [x] fonte sem coletor não entra na agenda (agendar coleta que não existe é prometer o que não se cumpre)
- [x] `obsv snapshot due` mostra o que venceu e quando cada fonte vence de novo
- [x] `docker-compose.yml` com api, worker e dashboard, SQLite em volume nomeado
- [x] Dockerfile da API/worker e do painel — **as duas imagens foram construídas e executadas**
- [x] `OBSV_ROOT` para que política, suites e leaderboards sejam achados dentro do container
- [x] `bun run setup` / `bun run dev` continuam funcionando fora do Docker
- [x] segredos vêm do `.env` do host em tempo de execução; nunca entram na imagem
- [x] testes do agendador (8): vencida, em dia, desabilitada, sem coletor, ciclo coleta só o vencido, ciclo vazio não fotografa, falha continua vencida
- [ ] backup do SQLite + integrity check + teste de restore
- [ ] exportação com snapshot, filtros e versões no cabeçalho
- [ ] FTS5 na busca
- [ ] testes de contrato separados, executáveis contra API real
- [ ] alertas (hoje o painel mostra o estado; não avisa sozinho)
- [ ] edição de cadência pela UI (hoje a cadência vem do registro no código)

---

## I. Documentação  `[~]`

- [x] `docs/gap-analysis-v2.md`
- [x] `docs/_atual/_checklist.md` (este arquivo)
- [x] `docs/architecture-v2.md`
- [x] `docs/model-identity.md`
- [x] `docs/snapshot-engine.md`
- [x] `docs/source-matrix.md`
- [x] `docs/pricing-model.md`
- [x] `docs/leaderboards.md`
- [x] `docs/roadmap-v2.md`
- [x] README com IMPLEMENTADO / PARCIAL / PLANEJADO / NEEDS AUTH por subsistema
- [ ] `docs/edulingo-language.md` (Fase E)
- [ ] `docs/agent.md` (Fase F)

---

## H. Invariantes sob teste (não regredir)

- [x] hash canônico ignora ordem de chave e trata nulo como ausente — `test_hashing`
- [x] suite imutável por versão; medir com metodologia diferente é recusado — `test_measure`
- [x] retomada não recobra a mesma célula — `test_executor`
- [x] orçamento para de agendar e deixa o resto pendente — `test_executor`
- [x] juiz nunca vê o nome do modelo — `test_measure`
- [x] fila humana não revela o alvo — `test_api_export`
- [x] perfil sem incremento de versão é recusado — `test_scoring`
- [x] métrica ausente reduz cobertura em vez de virar zero — `test_scoring`
- [x] preço ausente nunca satisfaz teto de preço — `test_policy`
- [x] artefato idêntico não vira artefato novo — `test_collect`
- [x] preço por geração não vira preço por token — `test_collect`

---

## Log

| Data | O que mudou |
|---|---|
| 2026-08-06 | `docs/gap-analysis-v2.md` — 43 requisitos auditados; baseline 102 testes verde |
| 2026-08-06 | Checklist criado; início da Fase A fatia 1 (identidade canônica) |
| 2026-08-06 | **A1 entregue** — migration `84126b794e87`, `obsv.identity`, 5 rotas, 3 telas, 26 testes. `bun run check` verde com 128 testes |
| 2026-08-07 | **C: eixos livres** no scatter (7 grandezas no DeepSWE), log em X e Y, IC publicado pela fonte e Pareto recalculado nos eixos escolhidos |
| 2026-08-07 | **G: scheduler e Docker** — worker com cadência por fonte pelo mesmo pipeline do botão; imagens de API e painel construídas e executadas de verdade |
| 2026-08-07 | Defeito achado no container: `settings.root` apontava para `site-packages`, então política, suites e leaderboards sumiam. `OBSV_ROOT` resolve |
| 2026-08-07 | Defeito no `obsv init`: o fallback silencioso criava schema por fora e deixava o banco sem revisão, quebrando a próxima migration sem explicar. Agora carimba ou falha explicando |
| 2026-08-07 | **C: motor de leaderboard** com 6 recortes declarados, procedência por linha e scatter com Pareto. Defeito corrigido: preço de catálogo aparecia como `1.00e-8` por token em vez de por milhão |
| 2026-08-07 | Defeito na origem: observações novas do DeepSWE chegavam sem identidade porque só o backfill ligava. Agora o coletor resolve na coleta — senão todo update do leaderboard reintroduz linhas órfãs |
| 2026-08-07 | **Home** (`/`) com fotografia, filas, catálogo, mudanças e gasto; `/meus-benchmarks` passou a ser a tela do ranking |
| 2026-08-07 | **B: comparador 2–20** por identidade canônica, com "só campos comuns", preço por componente e custo mensal por cenário |
| 2026-08-07 | **B: Hugging Face** — coletor com commit SHA obrigatório, lista monitorada versionada, enriquecimento de release sem sobrescrita, 11 testes. `Qwen/Qwen3-235B-A22B` do Hub casou com `qwen/qwen3-235b-a22b` do gateway |
| 2026-08-07 | **A4 entregue** — migration `661da3f150a0`, `obsv.pricing` com unidade declarada, simulador de cenário, 18 testes. 170 testes verdes. **Fase A completa** |
| 2026-08-07 | **A3 entregue** — migration `ea00576cab6e`, motor de fotografia, diff, saúde das fontes, telas `/snapshots` e `/fontes`, 15 testes. 152 testes verdes |
| 2026-08-07 | Defeito grave achado rodando sobre dados reais: a 2ª fotografia acusou 780 remoções falsas porque a fonte devolveu payload idêntico. "Não coletar de novo" não é "sumiu" — corrigido e coberto por teste |
| 2026-08-06 | **A2 entregue** — migration `d12ca99220ce`, coletor de endpoints, 9 testes com payload real do OpenRouter. 137 testes verdes |
| 2026-08-06 | Ganho inesperado: o endpoint declara o modelo datado que serve, então a fonte resolve com evidência o que a heurística só sabia perguntar |
| 2026-08-06 | Defeito encontrado ao rodar sobre dados reais: `4.5` e `4-5` viravam releases diferentes. Corrigido no normalizador; o caso datado (`4-5-20251101`) agora vai para a fila em vez de duplicar |
