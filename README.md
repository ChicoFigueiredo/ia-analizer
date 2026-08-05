# obsv — observatório local de modelos de IA

Motor de benchmarks próprios: **você declara os casos e as métricas, aponta para qualquer modelo
do OpenRouter, e o sistema executa, mede, guarda evidência e compara.**

A ideia central é que medir é separado de executar. As respostas ficam gravadas, então trocar
uma rubrica e recalcular tudo **não custa nada com o modelo avaliado**.

```
suite.yaml ──plan──▶ matriz ──run──▶ respostas ──measure──▶ notas ──score──▶ leaderboard
```

---

## Instalação

```bash
uv venv --python 3.12
uv pip install -e ".[dev]"
cp .env.example .env       # preencha as duas chaves
obsv init                  # cria data/ e aplica as migrations
obsv catalog sync          # baixa preços/contexto para estimar custo
```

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
obsv suite validate benchmarks/exemplo-ptbr            # valida sem gastar nada
obsv plan benchmarks/exemplo-ptbr \
     -t benchmarks/exemplo-ptbr/targets.yaml           # mostra a matriz e o custo estimado
obsv run 1 --budget 0.50                               # executa (seguro repetir)
obsv measure 1                                         # mede (não rechama os candidatos)
obsv review next 1                                     # pontua às cegas o que é humano
obsv score 1 -p benchmarks/profiles/conversa-aluno.yaml
obsv export 1 --format md
obsv serve                                             # dashboard em :8787
```

`obsv run` só toca em execuções pendentes. Se cair no caso 300 de 800, rodar de novo continua
de onde parou e não cobra duas vezes.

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

`obsv checks` lista os checadores embutidos. Um check próprio recebe o contexto e devolve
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

---

## Comandos

| Comando | O que faz |
|---|---|
| `obsv init` / `obsv db upgrade` | prepara banco e migrations |
| `obsv catalog sync` / `catalog prices` | fotografia do catálogo e diff de preço |
| `obsv suite validate` / `suite list` | valida sem gastar |
| `obsv plan` | compila a matriz e estima custo |
| `obsv run` | executa os pendentes |
| `obsv measure` | mede (só o juiz custa) |
| `obsv review list/next/score` | fila de revisão humana |
| `obsv score` | leaderboard sob um perfil |
| `obsv export` | md, csv, attempts, measurements |
| `obsv runs` / `obsv checks` | listagens |
| `obsv serve` | dashboard de leitura |

---

## Dashboard

`obsv serve` sobe em `http://127.0.0.1:8787`:

- leaderboard com cobertura do perfil e `config_hash` de cada alvo;
- scatter qualidade × custo — custo cresce para a direita, melhor região é o canto **superior
  esquerdo**, fronteira de Pareto em verde, configurações do mesmo modelo ligadas por linha;
- dimensões com desvio entre repetições;
- detalhe de cada execução: resposta, notas, justificativa do juiz, `request_id`, sha256 e
  caminho do artefato bruto;
- fila de revisão humana às cegas (única tela que escreve).

---

## Desenvolvimento

```bash
pytest                # 66 testes, nenhum toca a rede
ruff check . && ruff format --check .
alembic upgrade head
```

Design completo em [`docs/superpowers/specs/2026-08-05-motor-benchmarks-design.md`](docs/superpowers/specs/2026-08-05-motor-benchmarks-design.md).
Especificação original do observatório em [`docs/prompts/`](docs/prompts/).
