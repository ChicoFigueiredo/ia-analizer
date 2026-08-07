# Motor de benchmarks próprios — design

**Data:** 5 de agosto de 2026
**Status:** implementado (v0.1.0)
**Origem:** primeiro subprojeto extraído de `docs/prompts/observatorio_modelos_ia_especificacao_v1.md`

---

## 1. Escopo

A especificação v1 descreve pelo menos seis subsistemas independentes (coletores de dez fontes,
identidade canônica, normalização de preços, snapshots bitemporais, avaliação própria, agente,
dashboard). Não cabe numa spec só.

Este documento cobre **um** subprojeto: o motor que permite declarar benchmarks próprios com
métricas definidas pelo usuário e executá-los contra qualquer modelo de texto do OpenRouter.

### Dentro do escopo

- Suites declaradas em YAML versionado em git.
- Quatro famílias de métrica: telemetria, determinística, LLM-as-judge, revisão humana.
- Agente interno com chave OpenRouter dedicada (DeepSeek V4 Flash pinado).
- Modalidade texto, com contrato de adapter que permite acrescentar áudio/imagem/vídeo depois.
- CLI completa + painel Next.js de leitura.
- Coleta de fontes públicas sem credencial, com procedência por artefato.
- Perfis de peso versionados; nenhum ranking universal.
- Catálogo mínimo do OpenRouter, só para estimar custo antes de executar.

### Fora do escopo desta versão

- Coletores de LLM Stats, Artificial Analysis, Hugging Face, fal.ai, ImageRouter, Arena,
  Higgsfield, OpenArt.
- Identidade canônica entre fontes e tabela de aliases.
- Harness agêntico para o modelo avaliado (sandbox, ferramentas, múltiplos passos).
- Agente que gera suites a partir de linguagem natural.
- Modalidades além de texto.

---

## 2. Decisões e por quê

### 2.1 Suites em YAML versionado, não em banco

O dashboard lê e não edita. A suite é um arquivo em git: diffável, revisável, gerável por script.
Consequência prática: `git log` da pasta `benchmarks/` é o histórico de metodologia.

### 2.2 Compilar antes de executar

`obsv plan` transforma a suite numa matriz materializada de `attempt` com status `pending`.
Isso resolve três problemas de uma vez:

1. o custo estimado aparece antes de gastar;
2. a execução é retomável — `obsv run` só toca em `pending`, então repetir o comando nunca
   cobra duas vezes pela mesma célula;
3. cada linha carrega seu `config_hash`, então duas execuções só são comparáveis quando
   os hashes batem.

### 2.3 Medir é separado de executar

`attempt` guarda o que aconteceu (resposta + telemetria). `measurement` guarda o que aquilo vale.
Trocar uma rubrica e rodar `obsv measure --force` cria um batch novo **sem chamar o modelo
candidato de novo** — custo zero. Os dois batches coexistem, então comparar metodologia antiga
com nova é uma query.

Métrica humana e métrica de juiz entram pela mesma porta (`measurement` com `measurer_type`
diferente). Medir concordância juiz × humano é, portanto, uma query — não um subsistema.

### 2.4 Configuração de execução é entidade de primeira classe

O ponto do gráfico é `modelo + roteamento + sampling + reasoning + limites + system prompt`,
resumido num `config_hash` SHA-256 de JSON canônico. `claude-opus-5 high` e `claude-opus-5 max`
são duas linhas em `execution_configuration` e dois pontos no scatter. É isso que permite
responder "esforço de raciocínio alto compensa o custo?".

O hash normaliza ordem de chaves e trata chave nula como chave ausente — senão duas configurações
idênticas escritas de formas diferentes apareceriam como pontos distintos.

### 2.5 Chave dedicada para o agente

`OBSV_AGENT_API_KEY` é obrigatoriamente diferente de `OPENROUTER_API_KEY`. Não é preciosismo:
é o que garante que o gasto do juiz nunca entre na telemetria de custo do modelo avaliado nem
no painel de billing dos candidatos. O sistema **não herda** a chave silenciosamente — sem a
chave dedicada, métricas `llm_judge` são puladas com aviso explícito.

O modelo do juiz é configurável por papel e sempre pinado (`deepseek/deepseek-v4-flash-0731`,
nunca `-latest`): juiz que muda sozinho invalida comparação histórica.

### 2.6 Perfis de peso versionados

Não existe ranking universal. Ordenar exige um perfil (`benchmarks/profiles/*.yaml`) com
`version`. Trocar peso sem incrementar a versão é recusado — senão um ranking antigo seria
reescrito em silêncio.

O total nunca aparece sozinho: CLI, dashboard e export sempre mostram as dimensões ao lado,
com o desvio entre repetições.

### 2.7 Métrica ausente reduz cobertura, não vira zero

Se `naturalidade` ainda não foi pontuada por ninguém, o score composto cobre 80% dos pesos e
o sistema diz isso. Tratar ausência como zero produziria ranking errado sem avisar.

### 2.8 Normalização

- Métrica com escala declarada (`0..4`) normaliza contra a **própria escala** — comparável
  entre execuções diferentes.
- Telemetria não tem escala natural, então normaliza min-max **dentro do leaderboard** — e por
  isso só vale comparar dentro dele. Com um único alvo, o sistema avisa que o valor normalizado
  não significa nada sozinho.

### 2.9 Avaliação às cegas

O prompt do juiz nunca contém o nome do modelo, e a fila de revisão humana (CLI e API) também
não. Há teste automatizado verificando que nenhum marcador de fabricante vaza para o prompt.

### 2.10 O painel é um app Next.js separado

A primeira entrega serviu uma página HTML direto do FastAPI. Funcionava, mas divergia do
design acordado e criava duas UIs para manter. O painel agora é `apps/dashboard/` — Next.js 16
+ TypeScript + Tailwind + TanStack Query — e a página servida pelo FastAPI foi reduzida a um
índice dos endpoints.

Motivos de fechar em uma UI só:

- toda feature nova custaria o dobro, e a segunda cópia envelheceria primeiro;
- o painel Next fala com a API por rewrite (`/api/*`), então não há CORS nem URL de API no
  bundle do cliente;
- o gráfico é SVG próprio, sem biblioteca: a paleta passou pelo verificador de contraste/CVD,
  e o scatter usa uma cor de série só com a fronteira de Pareto em destaque — evita o teto de
  três séries que o pairlist all-pairs impõe a formas de dispersão.

O custo assumido: sem `bun install` não há painel. A API continua utilizável sozinha (JSON +
OpenAPI em `/docs`), e a CLI cobre o ciclo inteiro sem navegador.

### 2.11 Dados externos entram como observação, nunca como verdade reconciliada

O painel coleta três fontes públicas sem credencial (OpenRouter, DeepSWE, ImageRouter).
Quatro regras que o coletor não quebra:

1. **Todo número aponta para um artefato bruto com sha256 no disco.** Sem isso, "de onde
   veio esse valor?" não tem resposta — e é essa resposta que separa um observatório de
   uma tabela.
2. **Conteúdo idêntico não vira artefato novo.** `collect` é idempotente, então pode rodar
   de hora em hora sem inflar disco nem duplicar observações.
3. **O identificador da fonte é guardado sem tradução.** `claude-opus-5` (DeepSWE) e
   `anthropic/claude-opus-5` (OpenRouter) permanecem strings distintas. A sugestão de
   casamento é derivada na API e rotulada como sugestão — nunca gravada como identidade.
   Reconciliação com evidência é o próximo subprojeto.
4. **Fonte que exige credencial não é coletada.** Artificial Analysis e LLM Stats devolvem
   401; ficam listadas como pendentes para que a ausência seja visível.

Os números externos vivem em telas separadas dos resultados das suites próprias. Harness,
tarefas e metodologia são outros — juntar as duas coisas no mesmo ranking seria a
comparação injusta que o resto do design existe para evitar.

Unidades não são convertidas à força: o ImageRouter cobra por geração, então as colunas de
preço por token ficam vazias em vez de receberem um número inventado.

### 2.12 Curadoria de catálogo em duas camadas

Regra em YAML (`catalog-policy.yaml`) versionada em git, mais marcação manual (★/⦸) no
banco. A regra diz o *critério* e sobrevive a um clone; a marcação resolve o caso a caso
sem editar arquivo. A marcação é sempre exibida com a origem `"marcacao"` — uma escolha
feita num clique nunca se disfarça de critério.

Filtrar não apaga: a coleta continua guardando os 712 modelos, e cada linha carrega o
motivo da decisão. Isso significa uma segunda rota de escrita na API (a primeira é a
revisão humana); ambas são curadoria do usuário, nunca dado medido.

Preço ausente nunca satisfaz um teto de preço — sem preço não dá para afirmar que cabe no
orçamento, e tratar ausência como "passa" produziria uma lista errada em silêncio.

### 2.13 Escala é controle do gráfico, não filtro de dado

O alternador de escala log vive no cabeçalho de cada card, não na barra de filtros do topo.
Filtro de dado é único e global por princípio; escala é propriedade de um eixo específico —
o gráfico do catálogo cruza cinco ordens de grandeza e o das suites vive em três casas
decimais. Um interruptor só para os dois seria acoplamento errado.

Em escala log o eixo usa ticks por década e valores ≤ 0 saem da vista, contados embaixo:
empurrar zero para o mínimo esticaria o eixo por doze décadas por causa de 17 modelos
gratuitos.

### 2.14 Suite imutável por versão

`spec_sha256` cobre `suite.yaml` + todos os casos + rubricas + system prompt. Mudou qualquer
arquivo, mudou a metodologia — e a suite precisa de `version` nova. Medir uma execução com
metodologia diferente da que foi executada é recusado com erro explicando o porquê.

---

## 3. Arquitetura

```
suite.yaml ──compile──▶ matriz ──run──▶ attempts ──measure──▶ measurements ──aggregate──▶ leaderboard
  (sha256)              (config_hash,   (resposta +           (por métrica,              (por perfil
                         pending)        telemetria)           com evidência)             versionado)
```

### Módulos e fronteiras

| Módulo | Responsabilidade | Não pode |
|---|---|---|
| `obsv.core` | hash canônico, settings, erros | — |
| `obsv.db` | modelos SQLAlchemy, PRAGMAs, sessão | conhecer regras de negócio |
| `obsv.authoring` | YAML → objetos validados + manifesto de hashes | tocar no banco |
| `obsv.compile` | suite + alvos → matriz + custo estimado | chamar rede |
| `obsv.runtime` | executar e medir telemetria | saber o que é uma métrica |
| `obsv.metrics` | telemetria, determinística, juiz, humana | usar a chave dos candidatos |
| `obsv.scoring` | perfis, normalização, Pareto | executar ou medir |
| `obsv.agent` | agente interno, chave dedicada | escrever em tabela canônica |
| `obsv.collect` | buscar fontes públicas, gravar artefato + sha256 | reconciliar identidade |
| `obsv.catalog` | leitura do catálogo já coletado | tocar a rede |
| `obsv.export` / `obsv.api` / `obsv.cli` | apresentação | conter regra de negócio |
| `apps/dashboard` | painel de leitura (Next.js) | escrever, exceto na revisão humana |

Nota de implementação: os módulos vivem como subpacotes de uma distribuição única
(`src/obsv/*`) em vez de dez pacotes distribuíveis. As fronteiras são as mesmas; o empacotamento
é mais simples para um projeto de um desenvolvedor.

### Tabelas

Motor local: `suite_version`, `case_version`, `metric_def`, `execution_configuration`, `run`,
`run_target`, `attempt`, `measurement_batch`, `measurement`, `human_review_task`,
`score_profile_version`.

Fontes externas: `external_source`, `source_artifact`, `benchmark`, `benchmark_version`,
`benchmark_observation`, `catalog_model_snapshot`.

Chaves de integridade que carregam o design:

- `attempt`: UNIQUE `(run_id, case_version_id, execution_configuration_id, repeat_index)` — retomada.
- `execution_configuration`: UNIQUE `config_hash` — comparabilidade.
- `measurement`: UNIQUE `(batch_id, attempt_id, metric_key, measurer_ref)` — múltiplos juízes
  por métrica sem colisão.
- `suite_version`: UNIQUE `(suite_slug, version)` e `(suite_slug, spec_sha256)` — imutabilidade.

Artefatos brutos (request + response completos) vão para `data/runs/<run_id>/`; o banco guarda
caminho + sha256.

---

## 4. Tratamento de erro

| Situação | Comportamento |
|---|---|
| Um caso falha no provider | `attempt` marcado `error`, run continua, status final `partial` |
| 429 / 5xx / timeout | retry exponencial respeitando `Retry-After`, até 4 tentativas |
| 4xx do cliente | falha imediata, sem gastar retentativa |
| Orçamento estourado | para de agendar, resto fica `pending`, run vira `partial`, retomável |
| Juiz devolve lixo | `measurement` gravado com `error`, sem nota — nunca uma nota inventada |
| Chave do agente ausente | métricas de juiz puladas com aviso; o resto mede normalmente |
| Suite mudou desde a run | `measure` recusa e explica |
| Slug de modelo inexistente | aviso no `plan`, antes de qualquer gasto |

---

## 5. Testes

102 testes no Python, nenhum toca a rede. O painel é coberto por `tsc --noEmit` + ESLint e
foi inspecionado visualmente em modo claro e escuro.

- `test_hashing` — ordem de chaves, chave nula, sensibilidade a `reasoning_effort`.
- `test_authoring` — carga da suite de exemplo, manifesto, erros de validação.
- `test_planner` — matriz, filtro por tag, conflito de versão, colapso de alvos idênticos.
- `test_executor` — telemetria gravada, retomada sem recobrança, falha parcial, orçamento.
- `test_openrouter` — contrato do adapter via `respx`: payload, usage, retry, streaming/TTFT.
- `test_checks` — checadores embutidos e check Python próprio da suite.
- `test_measure` — batches, idempotência, `--force`, cegueira do juiz, fila humana.
- `test_scoring` — normalização por escala, inversão, Pareto, cobertura, versionamento de perfil.
- `test_api_export` — endpoints, cegueira da fila de revisão, CSV/Markdown.
- `test_collect` — coletores contra fixture: idempotência, artefato com hash, IC preservado,
  preço por geração que não vira preço por token, atribuição registrada, HTTP de erro.
- `test_policy` — precedência da política, conjunção dentro da regra e disjunção entre
  regras, teto de preço com valor ausente, marcação sobrepondo critério.

---

## 6. Próximos subprojetos

1. **Identidade canônica e aliases** — reconciliar `claude-opus-5` com `anthropic/claude-opus-5`
   com evidência e fila de revisão. Hoje o casamento é sugestão rotulada.
   Depois: LLM Stats e Artificial Analysis, assim que houver chave.
2. **Modalidades de mídia** — TTS/ASR primeiro (mais próximo do uso de ensino de idiomas).
3. **Harness agêntico** — avaliar o candidato executando ferramentas em múltiplos passos.
4. **Snapshots e diff de mercado** — o "botão tirar fotografia" da spec original.
