# Leaderboards — recortes com metodologia declarada

**Estado:** implementado (Fase C, primeira fatia)
**Definições:** `leaderboards/*.yaml` versionadas em git
**Comandos:** `bun run leaderboard` · `bun run leaderboard <slug>`
**Tela:** `/leaderboards` · **API:** `GET /api/leaderboards`, `GET /api/leaderboards/{slug}`

---

## 1. Não existe ranking universal

Um leaderboard é um recorte: qual número ordena, o que entra, o que fica de fora. Esse
critério mora em YAML versionado pelo mesmo motivo das suites — `git log` da pasta é o
histórico da metodologia, e mudar o critério sem mudar a `version` reescreveria um ranking
antigo em silêncio.

```yaml
leaderboard: code-agentico
name: Código agêntico
version: 1
categoria: code
origem: externo          # externo | catalogo | suite
benchmark: deepswe
metrica: pass_at_1
unidade: taxa de sucesso
maior_e_melhor: true
filtros:
  esforco: [high, xhigh, max]
```

## 2. Três origens, uma forma

| Origem | De onde vem a linha | Eixo de custo |
|---|---|---|
| `externo` | `benchmark_observation` de terceiros | custo médio por tarefa publicado pela fonte |
| `catalogo` | fotografia do catálogo + componentes de preço | preço por milhão de tokens |
| `suite` | score composto da sua execução, sob perfil de pesos | custo real por resposta (telemetria) |

Cada linha carrega a **procedência**: número externo aponta para o artefato bruto com sha256 e
URL; número próprio aponta para `run_id` e `config_hash`. Leaderboard que não se audita é
opinião formatada.

## 3. As três regras do motor

1. **Configuração diferente é linha diferente.** Os cinco esforços do Claude Opus 5 são cinco
   pontos, não uma média — é essa separação que responde "esforço alto compensa o custo?". No
   scatter, configurações do mesmo modelo aparecem ligadas por linha.
2. **Ausência não vira zero.** Modelo sem o dado não entra, e o leaderboard diz quantos ficaram
   de fora e por quê. Zero **declarado** é outra coisa: o modelo é gratuito naquele gateway, e
   a tabela escreve "grátis".
3. **Identidade não resolvida usa o nome da fonte** — e a tela avisa quantas linhas estão
   nessa situação, com link para a fila. Inventar um nome canônico seria pior do que mostrar
   o original.

## 4. Os que existem hoje

| Slug | O quê | Origem |
|---|---|---|
| `code-agentico` | DeepSWE pass@1 × custo por tarefa | externo |
| `code-agentico-pass4` | mesma fonte, pass@4 — outra pergunta, outro ranking | externo |
| `baixo-custo` | preço de entrada por milhão, do mais barato | catálogo |
| `contexto-longo` | janela × preço — quem entrega contexto grande por pouco | catálogo |
| `pesos-abertos` | só com pesos abertos confirmados pelo repositório | catálogo |
| `ptbr-edulingo` | score composto da sua suite `exemplo-ptbr` | suite |

Resultado real do `code-agentico`: Claude Opus 5 nas configurações `max`, `xhigh` e `high`
ocupa a fronteira de Pareto — $11,84, $9,07 e $6,08 por tarefa para 73,6%, 73,2% e 72,8% de
sucesso. Quem quer economizar desce a linha; quem quer o topo paga o dobro por 0,8 ponto.

## 5. O que ainda não é feito

- **Language, EN, ES, FR, Image, Video, TTS, ASR, Voice, Multimodal**: o motor aceita, faltam
  os dados (Fases D e E).
- **Eixos totalmente livres** no scatter: hoje o eixo Y é a métrica do recorte e o X é o custo
  declarado. Escolher qualquer par (latência, throughput, contexto, Elo) é a próxima fatia.
- **Filtro por snapshot** ("as of"): o backend tem `snapshot_para_data()`; o leaderboard ainda
  lê sempre o estado atual.
- **Escolha manual de modelos** dentro de um leaderboard.
- **Exportação** com snapshot, filtros e versões no cabeçalho.
