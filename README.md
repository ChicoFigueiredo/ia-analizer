# obsv — observatório local de modelos de IA

Catálogo histórico e auditável de modelos de IA, com **benchmarks próprios**: você declara os
casos e as métricas, aponta para qualquer modelo, e o sistema executa, mede, guarda evidência e
compara — sem nunca perder de vista de onde cada número veio.

Duas ideias sustentam o resto:

- **medir é separado de executar** — as respostas ficam gravadas, então trocar uma rubrica e
  recalcular tudo não custa nada com o modelo avaliado;
- **todo número externo aponta para um artefato bruto com sha256** — "de onde veio esse valor?"
  sempre tem resposta.

```
fontes ──fotografia──▶ catálogo + identidade + preços ──▶ leaderboards
suite.yaml ──plan──▶ matriz ──run──▶ respostas ──measure──▶ notas ──score──▶ ranking
```

---

## Estado de cada parte

| Subsistema | Estado | Onde |
|---|---|---|
| Motor de benchmarks próprios (suites, métricas, juiz, revisão humana) | **implementado** | [design v0.1](docs/superpowers/specs/2026-08-05-motor-benchmarks-design.md) |
| Identidade canônica (creator/family/release, aliases, fila de revisão) | **implementado** | [model-identity.md](docs/model-identity.md) |
| Providers e endpoints (quantização, região, preço, uptime) | **implementado** | [model-identity.md](docs/model-identity.md) |
| Fotografia do mercado, diff, saúde das fontes | **implementado** | [snapshot-engine.md](docs/snapshot-engine.md) |
| Preços com unidade declarada + simulador de cenário | **implementado** | [pricing-model.md](docs/pricing-model.md) |
| Leaderboards declarados em YAML | **implementado** | [leaderboards.md](docs/leaderboards.md) |
| Agendador por cadência + Docker Compose | **implementado** | `docker-compose.yml` |
| OpenRouter (catálogo, endpoints, preço) | **implementado** | `src/obsv/collect/` |
| DeepSWE · ImageRouter · Hugging Face | **implementado** | `src/obsv/collect/` |
| OpenRouter — latência e throughput | **parcial**: a fonte não publica nesta rota | — |
| Uso real da conta OpenRouter | **needs auth** `OPENROUTER_MANAGEMENT_KEY` | — |
| LLM Stats · Artificial Analysis | **needs auth** `LLM_STATS_API_KEY`, `ARTIFICIAL_ANALYSIS_API_KEY` | `/fontes` |
| fal.ai (mídia) | **needs auth** `FAL_KEY` | `/fontes` |
| Modalidades de mídia (imagem, vídeo, TTS, ASR) | **planejado** — Fase D | [checklist](docs/_atual/_checklist.md) |
| ELQI e leaderboards de idioma | **planejado** — Fase E | [checklist](docs/_atual/_checklist.md) |
| Agente de extração e assistente em linguagem natural | **planejado** — Fase F | [checklist](docs/_atual/_checklist.md) |

O estado item a item, com o que falta em cada um, está em
[docs/_atual/_checklist.md](docs/_atual/_checklist.md). O gap entre a especificação original e o
que existe está em [docs/gap-analysis-v2.md](docs/gap-analysis-v2.md).

---

## Instalação

Precisa de [uv](https://docs.astral.sh/uv/) (Python) e [bun](https://bun.sh) (painel).

```bash
bun run setup              # venv + deps do painel + migrations + .env
# preencha as duas chaves no .env
bun run snapshot:create    # tira a primeira fotografia de todas as fontes
bun run identity:backfill  # resolve identidade do que foi coletado
```

Ou tudo em contêiner, com o agendador ligado:

```bash
bun run docker:up          # api + worker + painel; SQLite em volume
```

`bun run` é a porta de entrada de tudo: os scripts embrulham a CLI Python, então
você não precisa lembrar de ativar venv nem de qual binário chamar.

### As duas chaves

```bash
OPENROUTER_API_KEY=...     # executa os MODELOS CANDIDATOS (o que você avalia)
OBSV_AGENT_API_KEY=...     # chave DEDICADA do agente interno (juiz, relatórios)
```

Precisam ser diferentes. É isso que garante que o gasto do juiz nunca entre na telemetria de
custo dos modelos avaliados. Sem a segunda chave tudo funciona, exceto métricas `llm_judge`,
que são puladas com aviso.

---

## Ciclo completo

```bash
bun run suite:validate benchmarks/exemplo-ptbr         # valida sem gastar nada
bun run bench:plan benchmarks/exemplo-ptbr \
     -t benchmarks/exemplo-ptbr/targets.yaml           # mostra a matriz e o custo estimado
bun run bench:run 1 --budget 0.50                      # executa (seguro repetir)
bun run bench:measure 1                                # mede (não rechama os candidatos)
bun run review:next 1                                  # pontua às cegas o que é humano
bun run bench:score 1 -p benchmarks/profiles/conversa-aluno.yaml
bun run bench:export 1 --format md
bun run dev                                            # API + painel juntos
```

`bun run demo` faz esse ciclo inteiro na suite de exemplo, pedindo confirmação
antes de gastar.

`bench:run` só toca em execuções pendentes. Se cair no caso 300 de 800, rodar de
novo continua de onde parou e não cobra duas vezes.

---

## Declarando uma suite

Uma suite é uma pasta em `benchmarks/`, versionada em git:

```
benchmarks/minha-suite/
├── suite.yaml          # métricas e configuração
├── cases/*.yaml        # os casos
├── rubrics/*.md        # rubricas dos juízes e da revisão humana
├── prompts/system.md   # system prompt padrão
├── checks.py           # seus checadores em Python
└── targets.yaml        # quais modelos/configurações avaliar
```

### As quatro famílias de métrica

```yaml
metrics:
  # 1. telemetria — sai de graça de toda execução
  - key: custo
    type: telemetry
    field: cost_usd          # ou latency_ms, ttft_ms, output_tokens, reasoning_tokens...

  # 2. determinística — roda local, custo zero, sempre o mesmo resultado
  - key: sem-ingles
    type: deterministic
    check: regex_absent
    args: {pattern: '\b(however|therefore)\b'}

  # 3. determinística com código seu
  - key: sem-jargao
    type: deterministic
    check: 'python:checks.sem_jargao_pesado'

  # 4. juiz LLM — custa dinheiro, usa a chave dedicada, avalia às cegas
  - key: didatica
    type: llm_judge
    rubric: rubrics/didatica.md
    scale: {min: 0, max: 4}
    judges: 2
    models: [deepseek/deepseek-v4-flash-0731, openai/gpt-5-mini]

  # 5. humana — entra na fila de revisão às cegas
  - key: naturalidade
    type: human
    rubric: rubrics/naturalidade.md
    scale: {min: 0, max: 4}
```

`bun run checks` lista os checadores embutidos. Um check próprio recebe o contexto e devolve
`bool`, número ou `dict`:

```python
def sem_jargao_pesado(ctx) -> dict:
    encontrados = [t for t in JARGAO if t in ctx.text.lower()]
    return {"passed": not encontrados, "evidence": {"termos": encontrados}}
```

### Casos

```yaml
- key: a1-erro-verbo
  tags: [a1, gramatica]
  prompt: 'Professor, eu escrevi "I have 15 years old". Ta certo?'
  expect:
    must_contain: ["I am 15"]

- key: multi-turn
  messages:
    - {role: user, content: "como falo bom dia?"}
    - {role: assistant, content: "good morning!"}
    - {role: user, content: "e de noite?"}
```

### Alvos

O alvo não é "o modelo" — é modelo **mais** configuração. Dois esforços de raciocínio
diferentes são dois pontos no gráfico:

```yaml
targets:
  - label: opus-high
    model: anthropic/claude-opus-5
    reasoning: {effort: high}
    sampling: {temperature: 0.2, seed: 42}
    limits: {max_completion_tokens: 4096}
    routing: {order: [anthropic], allow_fallbacks: false}

  - label: opus-max
    model: anthropic/claude-opus-5
    reasoning: {effort: max}
    sampling: {temperature: 0.2, seed: 42}
```

### Perfis de peso

Não existe ranking universal — ordenar exige um perfil, e trocar peso exige nova versão:

```yaml
profile: conversa-aluno
name: Conversa com aluno iniciante
version: 1
weights:
  didatica: 0.30
  naturalidade: 0.20
  custo: 0.10
```

---

## O que o sistema se recusa a fazer

Cada recusa existe para evitar um número sem procedência:

- **Comparar execuções de configurações diferentes.** Cada alvo tem um `config_hash`; o
  leaderboard mostra qual.
- **Medir com metodologia diferente da que rodou.** Se a suite mudou no disco, `measure` para
  e explica.
- **Mudar suite ou perfil sem versionar.** Metodologia só é auditável se a versão for imutável.
- **Tratar métrica ausente como zero.** Ela reduz a *cobertura* do perfil, e isso aparece.
- **Herdar a chave do candidato para o juiz.** Sem chave dedicada, o juiz não roda.
- **Mostrar o nome do modelo para quem avalia** — juiz LLM ou humano.
- **Rodar o mesmo juiz N vezes a temperatura 0 e chamar de concordância.** `judges: 2` exige
  dois modelos distintos.
- **Reconciliar identidade entre fontes sem evidência.** O nome externo fica como veio.
- **Deixar uma marcação manual passar por critério.** ★/⦸ sempre aparecem como "marcação".
- **Apagar dado por causa de filtro.** A política esconde; a coleta guarda tudo.
- **Pôr zero em escala logarítmica.** Os pontos saem da vista e são contados.
- **Coletar fonte que exige credencial sem ter a credencial.**

---

## Comandos

| `bun run …` | CLI equivalente | O que faz |
|---|---|---|
| `setup` | — | venv, deps do painel, migrations, `.env` |
| `dev` | — | sobe API (`:8787`) e painel (`:3000`) juntos |
| `demo` | — | ciclo inteiro na suite de exemplo, com confirmação |
| `api` / `panel` | — | sobe só a API / só o painel |
| `db:upgrade` / `db:current` | `obsv db …` | migrations |
| `collect` / `collect:all` | `obsv collect` | coleta fontes públicas |
| `sources` | `obsv sources` | fontes, última coleta e atribuição |
| `benchmarks` | `obsv benchmarks` | leaderboards externos |
| `catalog:list` / `catalog:prices` | `obsv catalog …` | catálogo e diff de preço |
| `catalog:policy` | `obsv catalog policy` | o que entra, o que não, e por quê |
| `suite:validate` / `suite:list` | `obsv suite …` | valida sem gastar |
| `checks` | `obsv checks` | lista os checadores embutidos |
| `bench:plan` | `obsv plan` | compila a matriz e estima custo |
| `bench:run` | `obsv run` | executa os pendentes |
| `bench:measure` | `obsv measure` | mede (só o juiz custa) |
| `bench:score` | `obsv score` | leaderboard sob um perfil |
| `bench:export` | `obsv export` | md, csv, attempts, measurements |
| `bench:runs` | `obsv runs` | lista execuções |
| `review:list` / `review:next` | `obsv review …` | fila de revisão humana |
| `test` / `lint` / `fmt` | — | pytest e ruff |
| `panel:build` / `panel:lint` | — | build e checagem do painel |
| `check` | — | lint + testes + painel, tudo de uma vez |

Qualquer argumento extra passa direto para a CLI:
`bun run bench:run 3 --budget 0.50 -c 8`.

---

## Dados da internet

`bun run collect all` coleta três fontes públicas, sem credencial nenhuma:

| Fonte | O que traz | Acesso |
|---|---|---|
| **OpenRouter** | catálogo e preços de texto (338 modelos) | API oficial |
| **DeepSWE** (Datacurve) | benchmark de código agêntico — 51 configurações, custo e passos | JSON público |
| **ImageRouter** | catálogo de imagem e vídeo (374 modelos) | API pública |

Cada coleta grava o **payload bruto no disco com sha256** e só cria observações se o
conteúdo mudou — então `collect` pode rodar de hora em hora sem inflar nada. Todo número
externo aponta para o arquivo de onde veio.

```bash
bun run collect all         # as três
bun run collect deepswe     # uma só
bun run sources             # o que já foi coletado e quando
bun run benchmarks deepswe  # leaderboard externo no terminal
bun run catalog:prices      # diff de preço entre as duas últimas fotografias
```

**Artificial Analysis** e **LLM Stats** ficam de fora: as duas devolvem `401` sem chave, e
coletar sem autorização não é uma opção. Elas aparecem listadas no painel como pendentes,
para que a ausência seja visível em vez de silenciosa.

### O DeepSWE prova a tese do projeto

O leaderboard agrupa por `harness + modelo + esforço de raciocínio` — a mesma unidade que o
motor local usa. Nos dados coletados, `claude-opus-5` aparece assim:

| esforço | pass@1 | custo médio |
|---|---:|---:|
| max | 0.7365 | $11.84 |
| xhigh | 0.7315 | $9.07 |
| high | 0.7283 | $6.08 |

Meio ponto percentual de qualidade custa quase o dobro. Se o modelo fosse um ponto só no
gráfico, essa pergunta não teria como ser feita.

### Controle de catálogo

`catalog-policy.yaml`, versionado em git, decide o que aparece nas telas e no comparador.
**Nada é apagado** — a coleta continua guardando tudo; a política só filtra a exibição, e
cada modelo carrega o motivo da decisão.

```yaml
version: 1
incluir:
  - nome: texto até US$ 5/M na entrada
    fonte: openrouter
    modalidade_saida: [text]
    preco_entrada_max_por_milhao: 5.00
excluir:
  - nome: variantes de teste
    slug_contem: ['-preview', ':free']
monitorados:        # sempre entram, ignorando as regras
  - anthropic/claude-opus-5
```

Critérios da mesma regra são **E**; regras diferentes são **OU**. Precedência:

1. oculto na UI → fora, sempre
2. fixado na UI ou em `monitorados` → dentro
3. bate em `excluir` → fora
4. existe `incluir` → dentro só se bater em alguma
5. sem regra → dentro

Na tela do catálogo, ★ fixa e ⦸ oculta um modelo específico. Essas marcações gravam no
banco e **sempre aparecem rotuladas como "marcação"**, nunca como critério — uma escolha
feita num clique não se disfarça de regra. `bun run catalog:policy` mostra o mesmo no
terminal, com o motivo de cada exclusão.

Preço ausente nunca satisfaz um teto: sem preço não dá para afirmar que cabe no orçamento.

### Identidade canônica

O DeepSWE diz `claude-opus-5`; o OpenRouter e o ImageRouter dizem `anthropic/claude-opus-5`.
`bun run identity:backfill` resolve isso com evidência: cria a identidade interna
`anthropic/claude-opus/5` e guarda **todos** os nomes numa tabela de aliases, sem apagar
nenhum.

```bash
bun run identity:backfill              # propõe identidade para tudo que já foi coletado
bun run identity:list --search opus    # busca pelo nome de QUALQUER fonte
bun run identity:show anthropic/claude-opus/5
bun run identity:review                # o que a regra não resolveu sozinha
```

O que **não** é identidade do modelo é separado e registrado: `-max` e `-high` são esforço de
raciocínio (configuração), `-fp8` é quantização (endpoint), `:free` é tier, `mini-swe-agent-`
é harness. `latest` é alias temporal e nunca vira release canônico.

Nada funde sem evidência: abaixo de 0,98 de confiança, ou com mais de um candidato, o alias
fica órfão e vai para a fila em `/identidade`. Sobre os dados já coletados, 693 aliases
casaram por regra determinística e 38 esperam decisão. Detalhes em
[docs/model-identity.md](docs/model-identity.md).

Os números externos também **não se misturam** com os das suas suites: harness, tarefas e
metodologia são outros. Ficam em telas separadas de propósito.

---

## Painel

`bun run dev` sobe a API em `:8787` e o painel Next.js em `:3000`. **Os dois são
necessários**: o painel é só o front e conversa com o FastAPI por rewrite. Subir só o painel
(`bun run panel`) dá `ECONNREFUSED 127.0.0.1:8787` no terminal — e o painel avisa isso na
tela, com o comando para resolver, em vez de fingir que não há dado.

O painel é **Next.js 16 + TypeScript + Tailwind + TanStack Query**, em `apps/dashboard/`. Ele
fala com a API por rewrite (`/api/*` → FastAPI), então não há CORS nem URL de API no bundle.

Oito telas:

- **Meus benchmarks** — scatter qualidade × custo (custo cresce para a direita, melhor região é o
  canto **superior esquerdo**, fronteira de Pareto destacada, configurações do mesmo modelo
  ligadas por linha, escala log opcional), ranking com cobertura do perfil e `config_hash`, e
  dimensões com desvio entre repetições;
- **Execuções** — lista e detalhe: resposta, notas por métrica, justificativa do juiz,
  `request_id`, sha256 da resposta e caminho do artefato bruto;
- **Revisão humana** — um item por vez, às cegas, com a rubrica ao lado;
- **Benchmarks externos** — DeepSWE: scatter pass@1 × custo com Pareto e as configurações
  do mesmo modelo ligadas por linha, mais a tabela com IC 95%, passos e tokens;
- **Catálogo** — os 712 modelos coletados, com a política aplicada e explicada, ★/⦸ por
  modelo, dispersão preço × contexto, procedência de cada fonte e diff de preço;
- **Modelos** — um por identidade canônica, com busca que cobre o nome de qualquer fonte;
- **Modelo (perfil)** — identidade, todos os aliases com método e confiança, catálogo por
  fonte, benchmarks externos com o artefato de origem, e as execuções próprias;
- **Identidade** — fila do que a regra não resolveu sozinha, um caso por vez, com os
  candidatos, a confiança e a justificativa de cada proposta;
- **Comparar modelos** — até 6 modelos lado a lado: specs, barras de preço e contexto,
  resultados externos que casam pelo nome e execuções próprias que os usaram.

Gráficos: qualidade × custo com Pareto, mapa métrica × caso (qual caso derruba qual alvo),
preço × contexto do catálogo, custo por tarefa resolvida nos externos, e barras no
comparador. A **escala log é por gráfico**, no cabeçalho de cada card — os eixos têm
domínios muito diferentes, então um interruptor global seria acoplamento errado.

É read-only por decisão de design: suites e perfis moram em YAML versionado em git. As
únicas rotas de escrita são as três de curadoria humana — nota da revisão às cegas, ★/⦸ do
catálogo e decisão de identidade. Nenhuma delas grava dado medido. A porta `:8787` sozinha serve apenas JSON e um índice
dos endpoints.

O scatter é SVG próprio, sem biblioteca de gráfico: a paleta foi validada pelo verificador de
contraste/CVD e o gráfico usa uma cor de série só, com a fronteira de Pareto em destaque e o
resto recessivo.

---

## Desenvolvimento

```bash
bun run check         # lint Python + 127 testes + lint/typecheck do painel
bun run test          # só os testes (nenhum toca a rede)
bun run db:upgrade    # migrations
```

Design completo em [`docs/superpowers/specs/2026-08-05-motor-benchmarks-design.md`](docs/superpowers/specs/2026-08-05-motor-benchmarks-design.md).
Especificação original do observatório em [`docs/prompts/`](docs/prompts/).
