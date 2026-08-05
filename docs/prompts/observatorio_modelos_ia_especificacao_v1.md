# Observatório Local de Modelos de IA
## Especificação funcional e técnica para implementação com Claude Code

**Versão:** 1.0  
**Data da pesquisa:** 4 de agosto de 2026  
**Banco principal:** SQLite  
**Objetivo:** construir um catálogo histórico, auditável e comparável de modelos de linguagem, código, imagem, áudio, vídeo, voz, transcrição, música, multimodalidade e 3D.

---

## 1. Resumo executivo

O produto deve funcionar como um **observatório local de modelos de inteligência artificial**, e não apenas como uma tabela de preços.

Ele deverá:

1. coletar dados de fontes públicas e APIs autenticadas;
2. reconciliar nomes diferentes que representam o mesmo modelo;
3. distinguir modelo, versão, variante, provedor, endpoint e configuração de execução;
4. manter fotografias históricas completas;
5. armazenar preços, capacidades, parâmetros, benchmarks e uso real;
6. executar benchmarks próprios;
7. construir leaderboards filtráveis;
8. exibir relações entre qualidade, preço, velocidade, confiabilidade e uso;
9. permitir perguntas em linguagem natural por meio de um agente conectado ao OpenRouter;
10. preservar a origem e a evidência de cada dado.

A principal conclusão da pesquisa é que **não existe uma nomenclatura universal de modelos entre os sites**. OpenRouter, LLM Stats, Artificial Analysis, Hugging Face, fal.ai, DeepSWE e fornecedores usam identificadores próprios. A base local precisa, portanto, adotar uma identidade canônica interna e manter uma tabela de aliases por fonte.

Outra conclusão importante é que a unidade real de comparação não é apenas o modelo. Em muitos benchmarks, especialmente em agentes de código, o ponto correto do gráfico é:

> modelo + versão + provedor/endpoint + harness + esforço de raciocínio + parâmetros + ferramentas + versão do benchmark

No DeepSWE, por exemplo, o JSON público agrupa os resultados por `harness + model + reasoning_effort`. O mesmo modelo aparece em configurações `max`, `xhigh`, `high`, `medium` e outras, com diferenças relevantes de taxa de sucesso, custo, tokens, tempo e passos do agente.

---

## 2. Decisões de arquitetura

### 2.1 SQLite como catálogo e fonte local de verdade

O SQLite será o banco principal para:

- identidade dos modelos;
- aliases;
- snapshots;
- preços;
- capacidades;
- parâmetros;
- benchmarks;
- métricas próprias;
- uso real;
- notas e classificações;
- rastreabilidade.

Configuração mínima:

```sql
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;
```

Usar:

- **FTS5** para busca textual;
- **JSON1** para campos semiestruturados;
- migrations com Alembic;
- índices explícitos para datas, modelos, fontes e snapshots.

### 2.2 Artefatos grandes fora do SQLite

Não salvar HTML completo, vídeos, respostas enormes, trajetórias de agentes e grandes payloads diretamente em colunas do banco.

Estrutura sugerida:

```text
data/
├── observatory.sqlite
├── raw/
│   ├── openrouter/2026/08/04/...
│   ├── llm-stats/2026/08/04/...
│   ├── deepswe/2026/08/04/...
│   └── ...
├── benchmark-runs/
├── exports/
└── cache/
```

O SQLite armazena:

- caminho relativo;
- hash SHA-256;
- tamanho;
- MIME type;
- URL original;
- data de coleta;
- ETag;
- Last-Modified;
- licença;
- versão do parser.

### 2.3 API first

Ordem obrigatória de aquisição:

1. API oficial;
2. JSON/CSV público e documentado;
3. repositório oficial no GitHub;
4. dataset oficial no Hugging Face;
5. RSS, sitemap ou exportação;
6. HTML estático;
7. navegador automatizado com Playwright;
8. extração por LLM.

O Playwright será **fallback**, não estratégia principal.

Razões:

- APIs são mais estáveis;
- JSON evita erros de leitura de gráficos;
- reduz custo de processamento;
- facilita testes de contrato;
- diminui risco de violação de termos de uso;
- preserva valores exatos e metadados.

---

## 3. Descobertas específicas das fontes pesquisadas

## 3.1 LLM Stats

O LLM Stats possui API oficial. Portanto, o coletor não deve começar por Playwright.

Documentação:

- https://docs.llm-stats.com/api-reference/introduction
- Base documentada: `https://api.llm-stats.com/stats/v1`
- Autenticação: Bearer token

Famílias de endpoints documentadas:

```text
GET /v1/models
GET /v1/models/{id}
GET /v1/benchmarks
GET /v1/scores
GET /v1/rankings
GET /v1/updates
```

Dados disponíveis:

- catálogo de modelos;
- metadados;
- preços;
- scores por categoria;
- detalhes completos de benchmarks;
- rankings;
- atualizações recentes;
- disponibilidade de inferência;
- suporte a streaming, ferramentas e visão.

Limites documentados por endpoint:

| Endpoint | Limite |
|---|---:|
| detalhe de modelo | 120/min |
| rankings | 120/min |
| modelos | 60/min |
| benchmarks | 60/min |
| atualizações | 60/min |
| scores | 30/min |

O endpoint de benchmarks informa, entre outros:

- id;
- nome;
- categorias;
- modalidade;
- nota máxima;
- idioma;
- verificação;
- quantidade de modelos;
- fonte;
- URL;
- descrição;
- paper;
- implementação.

A categoria **Language** do site agrega dezenas de benchmarks e muitos modelos, mas não deve ser tratada como sinônimo de “bom professor conversacional”. Ela reúne tradução, conhecimento multilíngue, gramática e outras tarefas. O observatório deverá importar a categoria, porém construir um índice próprio para o EduLingo.

### Regra de ingestão do LLM Stats

- Usar ID da fonte como `source_entity_id`.
- Não transformar automaticamente o ID do LLM Stats no ID canônico interno.
- Guardar o ranking agregado e todos os benchmarks componentes.
- Registrar se o resultado é verificado, autorrelatado ou agregado.
- Preservar a URL e os links de paper/implementação.
- Fazer smoke test contra a documentação antes de fixar a montagem da URL final.
- Implementar paginação, retry, `Retry-After` e cache.

---

## 3.2 DeepSWE

O DeepSWE possui um JSON público diretamente utilizável:

```text
https://deepswe.datacurve.ai/artifacts/v1.1/leaderboard-live.json
```

Não é necessário usar Playwright para coletar o leaderboard principal.

O JSON pesquisado em 4 de agosto de 2026 contém:

- `generated_at`;
- quantidade de tarefas;
- modelo;
- harness;
- reasoning effort;
- identificador da configuração;
- pass rate;
- pass@1;
- pass@4;
- quantidade de tentativas;
- quantidade de tarefas;
- intervalo de confiança;
- número de execuções;
- custo médio e mediano;
- tokens de entrada e saída;
- duração;
- passos do agente;
- pico de contexto;
- tokens necessários para sucesso.

Exemplo conceitual:

```json
{
  "model": "claude-opus-5",
  "harness": "mini-swe-agent",
  "reasoning_effort": "max",
  "config": "mini_swe_agent_claude_opus_5_max",
  "pass_at_1": 0.7364,
  "mean_cost_usd": 11.83,
  "mean_output_tokens": 117565,
  "mean_agent_steps": 99.04
}
```

### Consequência para o modelo de dados

`reasoning_effort` não pode ser tratado como parte informal do nome. Ele deve ser uma entidade de configuração de execução.

O mesmo vale para:

- harness;
- tools;
- system prompt;
- limite de passos;
- timeout;
- max tokens;
- provider;
- service tier;
- quantização;
- temperatura;
- versão do agente.

### Coleta de detalhes

Além do leaderboard agregado, o projeto deverá procurar e importar, quando publicamente disponíveis:

- página da execução;
- trajectory;
- patch;
- verificador;
- métricas por tarefa;
- erros;
- custo por tentativa;
- tokens;
- tempo;
- resultado final.

### Orientação do gráfico

A imagem enviada mostra o eixo de custo invertido: custos maiores à esquerda e menores à direita.

O padrão do observatório será:

- eixo X: custo crescendo da esquerda para a direita;
- eixo Y: qualidade crescendo de baixo para cima;
- melhor região: canto superior esquerdo;
- escala logarítmica opcional;
- inversão manual opcional para reproduzir fontes externas.

Esse padrão torna intuitiva a leitura “maior qualidade com menor custo”.

---

## 3.3 Artificial Analysis

A Artificial Analysis oferece:

- API gratuita de benchmarks;
- API comercial mais abrangente;
- IDs estáveis;
- métricas de qualidade;
- preço;
- velocidade;
- latência;
- leaderboards de mídia.

Documentação:

- https://artificialanalysis.ai/api-reference
- https://artificialanalysis.ai/data-api

A API gratuita documenta endpoints para:

- LLMs;
- text-to-image;
- image editing;
- text-to-speech;
- text-to-video;
- image-to-video.

Também fornece:

- Elo;
- posição;
- intervalo de confiança;
- número de aparições;
- data de lançamento;
- categorias;
- preço;
- tokens por segundo;
- tempo até o primeiro token.

Regra importante da própria documentação:

> usar `model id` e `creator id` como identificadores primários da fonte, porque nomes e slugs podem mudar.

Isso reforça a necessidade de uma tabela de aliases.

### Uso no observatório

Artificial Analysis será fonte prioritária para:

- qualidade independente;
- comparação entre provedores;
- velocidade;
- latência;
- preço;
- imagem;
- edição de imagem;
- voz;
- vídeo;
- arenas e Elo.

Atribuição é obrigatória para uso da API gratuita. O dashboard deve exibir a fonte.

---

## 3.4 OpenRouter

O OpenRouter será uma das fontes centrais, mas não a única verdade.

Usos:

- catálogo;
- modelo e slug canônico do OpenRouter;
- modalidades;
- contexto;
- parâmetros suportados;
- endpoints;
- provedores;
- quantização;
- preços;
- latência;
- throughput;
- uptime;
- roteamento;
- consumo real;
- custo real;
- fallback;
- service tier;
- reasoning effort;
- geração multimodal.

Documentação principal:

- https://openrouter.ai/docs/guides/overview/models
- https://openrouter.ai/docs/api/api-reference/models/list-all-models-and-their-properties
- https://openrouter.ai/docs/api/api-reference/endpoints/list-all-endpoints-for-a-model
- https://openrouter.ai/docs/api_reference/parameters
- https://openrouter.ai/docs/guides/routing/provider-selection
- https://openrouter.ai/docs/guides/best-practices/reasoning-tokens
- https://openrouter.ai/docs/guides/overview/multimodal/overview

Atualmente o OpenRouter documenta:

- entrada de texto;
- imagem;
- PDF;
- áudio;
- vídeo;
- saída de texto;
- imagem;
- áudio;
- embeddings;
- transcrição;
- geração de vídeo por API dedicada.

### Dados de endpoint

O coletor deve buscar o detalhe de endpoints por modelo e registrar:

- provider name;
- model id;
- quantization;
- context length;
- max prompt tokens;
- max completion tokens;
- parâmetros suportados;
- caching;
- pricing;
- latência p50/p75/p90/p99;
- throughput p50/p75/p90/p99;
- uptime 5m/30m/1d;
- status.

### OpenRouter como fonte de uso real

Toda chamada do benchmark runner e do agente deverá registrar:

- modelo solicitado;
- modelo efetivamente servido;
- endpoint/provedor;
- tier;
- quantização, quando informada;
- tokens de entrada;
- tokens de saída;
- reasoning tokens;
- cache read/write;
- custo;
- latência;
- TTFT;
- duração;
- erro;
- fallback;
- request id;
- suite;
- caso;
- repetição.

### Não assumir identidade universal

Um slug do OpenRouter é uma identidade do gateway, não necessariamente a identidade universal da versão.

Exemplo:

```text
openrouter_model_id = author/model
official_model_id = identificador do fabricante
hf_repo_id = organização/repositório
source_alias = nome exibido na fonte
canonical_release_id = ID interno
```

---

## 3.5 Hugging Face

O Hugging Face deve ser a principal fonte de:

- modelos de pesos abertos;
- repositório;
- model card;
- licença;
- base model;
- finetune;
- adapter;
- merge;
- quantização;
- arquivos;
- configuração;
- parâmetros;
- datasets;
- linguagens;
- tags;
- biblioteca;
- pipeline;
- avaliação publicada;
- data de atualização;
- lineage.

Documentação:

- https://huggingface.co/docs/hub/api
- https://huggingface.co/docs/hub/model-cards
- https://huggingface.co/docs/hub/models

Os Model Cards são Markdown com metadados YAML. Devem ser tratados como fonte do autor do modelo, e não como avaliação independente.

### Dados a importar

- repo id;
- commit hash;
- revision;
- gated/private/public;
- downloads;
- likes;
- pipeline tag;
- library;
- languages;
- license;
- base model;
- base model relation;
- datasets;
- tags;
- safetensors metadata;
- parâmetros inferidos;
- arquivos de quantização;
- README;
- resultados de avaliação;
- data de criação e modificação.

### Regra de versão

Quando o repositório for mutável, registrar o commit SHA em cada snapshot. Nunca usar apenas `main` como referência histórica.

---

## 3.6 fal.ai

A fal.ai possui APIs oficiais para:

- busca de modelos;
- metadados;
- capacidades;
- schemas OpenAPI;
- preços;
- estimativa de custo;
- uso;
- billing events;
- analytics;
- requests;
- ativos.

Documentação:

- https://fal.ai/docs/api-reference/platform-apis/for-models
- https://fal.ai/docs/documentation/model-apis/pricing
- https://fal.ai/docs/documentation/model-apis/overview

A fal.ai documenta mais de mil endpoints de imagem, vídeo, áudio, 3D e multimodalidade.

### Dados relevantes

- endpoint id;
- categoria;
- status;
- capacidades;
- OpenAPI 3.0 do endpoint;
- parâmetros de entrada;
- schema de saída;
- preço e unidade;
- estimativa de custo;
- uso real;
- sucesso/erro;
- latência;
- cold boot;
- duração faturável.

### Decisão técnica

Importar o OpenAPI completo de cada endpoint e gerar parâmetros normalizados automaticamente.

O schema original deve ser preservado. Campos desconhecidos entram em `provider_options_json`.

---

## 3.7 ImageRouter

O provável site lembrado como “OpenRouter de imagem e vídeo” é o **ImageRouter**:

- https://imagerouter.io/
- https://api.imagerouter.io/v3/models

Ele oferece uma interface unificada para modelos de imagem e vídeo, com API compatível em estilo OpenAI.

A API pública de modelos fornece, entre outros:

- id;
- modalidades de entrada e saída;
- preços mínimo, médio e máximo;
- parâmetros suportados;
- opções de parâmetro;
- provedor.

### Observação

O ImageRouter parece voltado principalmente a imagem e vídeo. Para áudio, usar:

- OpenRouter;
- fal.ai;
- Artificial Analysis;
- providers diretos;
- Hugging Face;
- benchmarks próprios.

---

## 3.8 Higgsfield

O Higgsfield oferece:

- geração de imagem;
- vídeo;
- voz;
- edição;
- modelos agregados;
- sistema de créditos;
- MCP;
- CLI;
- histórico de gerações.

Páginas:

- https://higgsfield.ai/
- https://higgsfield.ai/pricing
- https://higgsfield.ai/mcp
- https://higgsfield.ai/cli

O MCP documenta mais de 30 modelos de imagem e vídeo e autenticação pela conta.

### Estratégia

Classificação da fonte:

- **conector autenticado/MCP**;
- não usar scraping como primeira opção;
- coletar o catálogo e o custo em créditos quando permitido;
- registrar a conversão crédito → USD conforme o plano;
- registrar o plano e a data;
- não assumir que um crédito possui valor fixo fora do plano.

### Custo real

Para plataformas por créditos, guardar:

```text
plan_price_usd
plan_credits
effective_credit_price
model_credit_cost
estimated_usd_cost
actual_usage_credit_cost
```

Separar custo marginal e custo efetivo do plano.

---

## 3.9 OpenArt

O OpenArt agrega modelos de:

- imagem;
- vídeo;
- áudio;
- 3D;
- edição;
- workflows;
- MCP.

Páginas:

- https://openart.ai/ai-model/
- https://openart.ai/pricing
- https://openart.ai/blog/

Não foi identificada, nesta pesquisa, uma API REST pública e documentada equivalente às APIs da fal.ai ou OpenRouter.

### Estratégia

1. preferir MCP autenticado, quando autorizado;
2. coletar catálogo público;
3. guardar preços de planos e créditos;
4. não usar o preço por crédito como preço canônico do modelo sem conhecer a regra da geração;
5. usar Playwright apenas após validação dos termos;
6. classificar artigos do blog como fonte editorial, não como benchmark independente.

---

## 3.10 Arena

A Arena, anteriormente conhecida como LMArena/Chatbot Arena, deve ser fonte de preferência humana.

Fontes:

- https://arena.ai/
- https://arena.ai/leaderboard
- https://github.com/lmarena/arena-rank
- https://github.com/lmarena/arena-catalog

Não depender de scraping frágil da interface.

Guardar:

- Arena;
- categoria;
- Elo/rating;
- intervalo de confiança;
- número de votos;
- estilo controlado ou não;
- data;
- variante;
- política de ties;
- metodologia;
- snapshot.

Projetos comunitários que criam snapshots podem ser usados como fonte secundária, nunca como substituto silencioso da fonte oficial.

---

## 4. Matriz de fontes

| Fonte | Dados principais | Acesso preferido | Prioridade | Papel |
|---|---|---|---:|---|
| OpenRouter | catálogo, preços, endpoints, modalidades, uso | API oficial | P0 | operação e custo real |
| LLM Stats | benchmarks, rankings, preços, categorias | API oficial | P0 | agregador de benchmarks |
| DeepSWE | código agêntico, custo, tokens, passos | JSON público | P0 | benchmark especializado |
| Artificial Analysis | qualidade, preço, velocidade, Elo de mídia | API oficial | P0 | avaliação independente |
| Hugging Face | open weights, licença, lineage, cards | Hub API | P0 | identidade de modelos abertos |
| fal.ai | mídia, schemas, preço, uso, analytics | Platform API | P0 | catálogo multimídia |
| ImageRouter | imagem e vídeo | API de modelos | P1 | roteador de mídia |
| Arena | preferência humana | repositórios/dados oficiais | P1 | conversa e preferência |
| Higgsfield | imagem, vídeo, voz, créditos | MCP/conta | P1 | plataforma criativa |
| OpenArt | imagem, vídeo, áudio, 3D | MCP/catálogo | P1 | plataforma criativa |
| Sites oficiais dos fabricantes | specs e preços | API/docs | P0 | fonte primária |
| LiveBench | tarefas objetivas | repo/dataset | P1 | qualidade geral |
| SWE-bench | engenharia de software | repo/dataset | P1 | código |
| Aider Polyglot | edição de código | repo/dados | P1 | código |
| Terminal-Bench | agentes em terminal | repo/dados | P1 | agentes |
| lm-evaluation-harness | suites reproduzíveis | repo | P1 | execução própria |
| Blogs/influenciadores | análises e hipóteses | RSS/HTML | P2 | evidência editorial |

---

## 5. Nomenclatura e identidade canônica

## 5.1 Problema

O mesmo modelo pode aparecer como:

```text
Claude Opus 5
claude-opus-5
anthropic/claude-opus-5
Claude Opus 5 [max]
Claude Opus 5 - high
claude-opus-5:provider-x
```

Esses nomes podem representar:

- o mesmo release;
- releases diferentes;
- alias `latest`;
- endpoint diferente;
- quantização diferente;
- esforço de raciocínio diferente;
- harness diferente;
- variante de serviço;
- configuração de benchmark.

## 5.2 Camadas de identidade

### Creator

Empresa ou organização autora.

```text
Anthropic
OpenAI
Google
DeepSeek
Alibaba
Black Forest Labs
```

### Model family

Família conceitual.

```text
Claude Opus
GPT
Gemini
Qwen
Flux
Kling
```

### Model release

Versão imutável ou datada.

```text
creator + family + release/date/version
```

### Model variant

Variante técnica:

- base;
- instruct;
- chat;
- reasoning;
- mini;
- fast;
- pro;
- preview;
- quantized;
- distilled;
- finetune;
- LoRA;
- merge.

### Provider endpoint

Implementação servida:

```text
provider + endpoint id + region + quantization + service tier
```

### Execution configuration

Parâmetros usados em uma chamada ou benchmark.

### Source alias

Texto exato usado por cada fonte.

## 5.3 Chave canônica interna

Formato sugerido:

```text
creator_slug/family_slug/release_slug
```

Exemplo abstrato:

```text
anthropic/claude-opus/2026-07
```

A chave não deve ser derivada automaticamente do nome de exibição sem validação.

## 5.4 Tabela de aliases

Campos:

```text
id
source_id
source_entity_id
alias_text
normalized_alias
model_release_id
provider_endpoint_id nullable
execution_configuration_id nullable
valid_from
valid_to
confidence
match_method
review_status
reviewed_by
reviewed_at
evidence_artifact_id
```

## 5.5 Estratégia de matching

Ordem:

1. ID oficial exato previamente mapeado;
2. alias exato da fonte;
3. creator + release/date;
4. Hugging Face base model/relation;
5. OpenRouter canonical slug;
6. similaridade textual;
7. comparação de specs;
8. agente LLM;
9. revisão humana.

### Regras

- `latest` é alias temporal, não release.
- `preview` é variante/release própria.
- `max`, `xhigh`, `high`, `medium`, `low` normalmente são configuração, não nome.
- quantização pertence ao endpoint ou artefato.
- harness não pertence ao modelo.
- service tier não pertence ao modelo.
- provedor não deve ser removido da comparação de desempenho.

---

## 6. Configuração de execução como entidade de primeira classe

Uma configuração deve gerar um hash determinístico.

Exemplo:

```json
{
  "model_release_id": 123,
  "provider_endpoint_id": 456,
  "harness": "mini-swe-agent",
  "harness_version": "1.2.0",
  "reasoning": {
    "enabled": true,
    "effort": "high",
    "max_tokens": null,
    "exclude": true
  },
  "sampling": {
    "temperature": 0.2,
    "top_p": 1.0,
    "top_k": null,
    "seed": 42
  },
  "limits": {
    "max_completion_tokens": 64000,
    "max_steps": 120,
    "timeout_seconds": 3600
  },
  "tools": {
    "enabled": true,
    "toolset_version": "edulingo-code-tools-v2"
  },
  "provider_routing": {
    "order": ["provider-a"],
    "allow_fallbacks": false,
    "service_tier": "priority"
  },
  "system_prompt_version": "sha256:..."
}
```

O hash deve usar JSON canônico com chaves ordenadas.

---

## 7. Parâmetros a registrar

A base deve suportar parâmetros conhecidos e campos abertos.

## 7.1 Texto/LLM

- temperature;
- top_p;
- top_k;
- min_p;
- top_a;
- frequency_penalty;
- presence_penalty;
- repetition_penalty;
- max_tokens;
- max_completion_tokens;
- seed;
- stop;
- logit_bias;
- logprobs;
- top_logprobs;
- response_format;
- structured_outputs;
- tools;
- tool_choice;
- parallel_tool_calls;
- verbosity;
- web_search_options;
- reasoning enabled;
- reasoning effort;
- reasoning max tokens;
- reasoning excluded/included;
- context policy;
- prompt caching;
- streaming;
- service tier.

## 7.2 Roteamento

- provider order;
- allowed providers;
- ignored providers;
- fallbacks;
- sort by price/latency/throughput;
- max price;
- preferred max latency;
- required parameters;
- quantization;
- region;
- zero data retention;
- data collection policy;
- BYOK;
- provider-specific headers;
- endpoint pinning.

## 7.3 Imagem

- prompt;
- negative prompt;
- width;
- height;
- size;
- aspect ratio;
- resolution;
- quality;
- number of images;
- steps;
- CFG/guidance;
- seed;
- scheduler;
- sampler;
- output format;
- compression;
- transparent background;
- reference images;
- image strength;
- masks;
- inpainting/outpainting;
- ControlNet;
- LoRA;
- style;
- safety;
- moderation;
- provider options.

## 7.4 Vídeo

- prompt;
- negative prompt;
- duration;
- FPS;
- resolution;
- width/height;
- aspect ratio;
- seed;
- first frame;
- last frame;
- image reference;
- video reference;
- audio reference;
- motion strength;
- camera motion;
- native audio;
- generate audio;
- number of clips;
- output format;
- quality;
- callback/webhook;
- polling interval;
- provider options.

## 7.5 TTS/voz

- text;
- language;
- locale;
- voice id;
- speaker id;
- model;
- speed;
- pitch;
- style;
- emotion;
- stability;
- similarity;
- pronunciation dictionary;
- sample rate;
- bitrate;
- channels;
- format;
- seed;
- streaming;
- SSML;
- timestamps;
- provider options.

## 7.6 STT/transcrição

- audio format;
- language;
- locale;
- diarization;
- speaker count;
- timestamps;
- word timestamps;
- punctuation;
- translation;
- prompt/hotwords;
- temperature;
- chunking;
- VAD;
- noise reduction.

## 7.7 Música

- prompt;
- lyrics;
- instrumental;
- genre;
- mood;
- BPM;
- key;
- duration;
- language;
- vocals;
- reference audio;
- seed;
- format;
- sample rate.

## 7.8 Embeddings

- dimensions;
- encoding format;
- normalization;
- input type;
- truncation;
- batch size;
- tokenizer;
- context limit.

## 7.9 3D

- input image/text;
- mesh format;
- texture resolution;
- topology;
- polygon count;
- material;
- rigging;
- animation;
- seed;
- output archive.

## 7.10 Campo aberto

Todo endpoint deve possuir:

```text
request_schema_json
response_schema_json
provider_options_json
```

Isso evita migrations a cada parâmetro novo.

---

## 8. Normalização de preços

## 8.1 Problema

Cada modalidade possui unidades diferentes.

Não converter tudo para “preço por token”.

## 8.2 Tabela genérica de componentes de preço

Campos:

```text
price_snapshot_id
provider_endpoint_id
price_component_type
unit
currency
amount
conditions_json
minimum_charge
billing_increment
observed_at
valid_from
valid_to
source_artifact_id
```

## 8.3 Unidades suportadas

### Texto

- USD por token de entrada;
- USD por token de saída;
- USD por reasoning token;
- USD por milhão de tokens;
- cache read;
- cache write;
- request;
- web search;
- tool call.

### Imagem

- USD por imagem;
- USD por megapixel;
- USD por resolução;
- USD por step;
- USD por edição.

### Vídeo

- USD por segundo;
- USD por vídeo;
- USD por resolução × segundo;
- USD por token de vídeo;
- áudio adicional;
- upscale adicional.

### Áudio/TTS

- USD por caractere;
- USD por milhão de caracteres;
- USD por segundo;
- USD por minuto;
- USD por geração.

### STT

- USD por minuto de áudio;
- USD por segundo;
- USD por request.

### GPU

- USD por segundo;
- USD por minuto;
- USD por hora;
- tipo de GPU;
- memória;
- cold start;
- tempo faturável.

### Créditos

- créditos por operação;
- USD efetivo por crédito;
- plano;
- validade;
- bônus;
- limite;
- overage.

## 8.4 Custo real e custo estimado

Guardar separadamente:

- preço anunciado;
- preço estimado;
- custo faturado;
- custo amortizado do plano;
- custo em créditos;
- custo em USD;
- taxa de câmbio;
- custo de falhas;
- custo por resultado válido.

## 8.5 Cenários

O comparador deve calcular:

```text
Custo mensal = volume × distribuição de tarefas × preço/configuração
```

Perfis:

- chat de aluno;
- geração de lição;
- correção de writing;
- agente de código;
- geração de imagens;
- vídeo de 10 segundos;
- TTS de uma aula;
- transcrição;
- lote de documentos;
- curso completo.

---

## 9. Snapshots: o botão “tirar fotografia”

## 9.1 Fluxo

Ao pressionar **Atualizar fotografia**:

1. criar `snapshot_run`;
2. congelar a lista de fontes habilitadas;
3. executar coletores;
4. salvar artefatos brutos;
5. validar schemas;
6. normalizar dados;
7. resolver identidades;
8. acionar o agente somente onde necessário;
9. executar validações;
10. gerar diffs;
11. publicar o snapshot;
12. atualizar views/materializações;
13. gerar relatório.

## 9.2 Estados

```text
queued
running
partial
completed
failed
cancelled
published
```

## 9.3 Snapshot parcial

Uma fonte indisponível não deve apagar dados anteriores.

Mostrar:

- último valor conhecido;
- data da última atualização;
- estado `stale`;
- motivo da falha;
- próxima tentativa.

## 9.4 Bitemporalidade

Campos recomendados:

```text
observed_at
source_published_at
valid_from
valid_to
snapshot_id
```

Isso distingue:

- quando a fonte publicou;
- quando o observatório coletou;
- desde quando o dado é válido;
- em qual fotografia apareceu.

## 9.5 Diff

Registrar:

```text
entity_type
entity_id
field_path
old_value_json
new_value_json
change_type
severity
snapshot_from
snapshot_to
```

Exemplos:

- preço subiu;
- preço caiu;
- contexto aumentou;
- modelo foi depreciado;
- endpoint desapareceu;
- benchmark mudou;
- novo provider;
- nova modalidade;
- alias mudou;
- nova versão.

---

## 10. Modelo de dados mínimo

## 10.1 Identidade

```text
model_creator
model_family
model_release
model_variant
model_alias
model_relation
```

## 10.2 Providers

```text
provider
provider_endpoint
endpoint_alias
endpoint_capability_snapshot
endpoint_performance_snapshot
```

## 10.3 Fontes

```text
source
source_connector
source_artifact
source_claim
source_entity
source_attribution
```

## 10.4 Snapshots

```text
snapshot_run
snapshot_source_run
snapshot_change
```

## 10.5 Preços

```text
price_snapshot
price_component
pricing_plan
credit_conversion_snapshot
exchange_rate_snapshot
```

## 10.6 Benchmarks externos

```text
benchmark
benchmark_version
benchmark_dimension
benchmark_observation
benchmark_configuration
benchmark_evidence
```

## 10.7 Avaliações próprias

```text
eval_suite
eval_suite_version
eval_case
eval_case_version
eval_run
eval_attempt
eval_response
eval_score
eval_judge
human_review
```

## 10.8 Uso real

```text
usage_session
usage_event
usage_cost_component
usage_feedback
usage_task_classification
```

## 10.9 Configuração

```text
execution_configuration
execution_parameter
toolset
harness
system_prompt_version
```

## 10.10 Resolução de identidade

```text
identity_candidate
identity_match
identity_review
```

---

## 11. DDL de referência

Este trecho não substitui as migrations completas, mas define a direção.

```sql
CREATE TABLE source (
    id INTEGER PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    source_type TEXT NOT NULL,
    base_url TEXT,
    access_method TEXT NOT NULL,
    attribution_required INTEGER NOT NULL DEFAULT 0,
    terms_url TEXT,
    enabled INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE snapshot_run (
    id INTEGER PRIMARY KEY,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    status TEXT NOT NULL,
    initiated_by TEXT NOT NULL,
    collector_version TEXT,
    notes TEXT
);

CREATE TABLE source_artifact (
    id INTEGER PRIMARY KEY,
    source_id INTEGER NOT NULL REFERENCES source(id),
    snapshot_id INTEGER NOT NULL REFERENCES snapshot_run(id),
    source_url TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    published_at TEXT,
    http_status INTEGER,
    etag TEXT,
    last_modified TEXT,
    sha256 TEXT NOT NULL,
    mime_type TEXT,
    storage_path TEXT NOT NULL,
    parser_version TEXT,
    license TEXT,
    UNIQUE(source_id, sha256)
);

CREATE TABLE model_creator (
    id INTEGER PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL
);

CREATE TABLE model_family (
    id INTEGER PRIMARY KEY,
    creator_id INTEGER NOT NULL REFERENCES model_creator(id),
    slug TEXT NOT NULL,
    name TEXT NOT NULL,
    UNIQUE(creator_id, slug)
);

CREATE TABLE model_release (
    id INTEGER PRIMARY KEY,
    family_id INTEGER NOT NULL REFERENCES model_family(id),
    canonical_key TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    release_date TEXT,
    version_label TEXT,
    immutable INTEGER NOT NULL DEFAULT 0,
    open_weight INTEGER,
    license TEXT,
    parameter_count INTEGER,
    active_parameter_count INTEGER,
    deprecated_at TEXT
);

CREATE TABLE model_alias (
    id INTEGER PRIMARY KEY,
    source_id INTEGER NOT NULL REFERENCES source(id),
    source_entity_id TEXT,
    alias_text TEXT NOT NULL,
    normalized_alias TEXT NOT NULL,
    model_release_id INTEGER REFERENCES model_release(id),
    provider_endpoint_id INTEGER,
    execution_configuration_id INTEGER,
    confidence REAL,
    match_method TEXT,
    review_status TEXT NOT NULL DEFAULT 'pending',
    valid_from TEXT,
    valid_to TEXT
);

CREATE TABLE provider (
    id INTEGER PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL
);

CREATE TABLE provider_endpoint (
    id INTEGER PRIMARY KEY,
    provider_id INTEGER NOT NULL REFERENCES provider(id),
    model_release_id INTEGER REFERENCES model_release(id),
    source_endpoint_id TEXT NOT NULL,
    region TEXT,
    quantization TEXT,
    service_tier TEXT,
    UNIQUE(provider_id, source_endpoint_id)
);

CREATE TABLE execution_configuration (
    id INTEGER PRIMARY KEY,
    config_hash TEXT NOT NULL UNIQUE,
    model_release_id INTEGER REFERENCES model_release(id),
    provider_endpoint_id INTEGER REFERENCES provider_endpoint(id),
    harness_name TEXT,
    harness_version TEXT,
    reasoning_effort TEXT,
    temperature REAL,
    seed INTEGER,
    max_completion_tokens INTEGER,
    max_steps INTEGER,
    timeout_seconds INTEGER,
    config_json TEXT NOT NULL
);

CREATE TABLE price_snapshot (
    id INTEGER PRIMARY KEY,
    snapshot_id INTEGER NOT NULL REFERENCES snapshot_run(id),
    provider_endpoint_id INTEGER NOT NULL REFERENCES provider_endpoint(id),
    component_type TEXT NOT NULL,
    unit TEXT NOT NULL,
    currency TEXT NOT NULL DEFAULT 'USD',
    amount REAL NOT NULL,
    conditions_json TEXT,
    observed_at TEXT NOT NULL,
    source_artifact_id INTEGER REFERENCES source_artifact(id)
);

CREATE TABLE benchmark (
    id INTEGER PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    category TEXT,
    modality TEXT,
    language TEXT,
    official_url TEXT
);

CREATE TABLE benchmark_version (
    id INTEGER PRIMARY KEY,
    benchmark_id INTEGER NOT NULL REFERENCES benchmark(id),
    version_label TEXT NOT NULL,
    release_date TEXT,
    harness TEXT,
    methodology_hash TEXT,
    UNIQUE(benchmark_id, version_label)
);

CREATE TABLE benchmark_observation (
    id INTEGER PRIMARY KEY,
    snapshot_id INTEGER NOT NULL REFERENCES snapshot_run(id),
    benchmark_version_id INTEGER NOT NULL REFERENCES benchmark_version(id),
    model_release_id INTEGER REFERENCES model_release(id),
    provider_endpoint_id INTEGER REFERENCES provider_endpoint(id),
    execution_configuration_id INTEGER REFERENCES execution_configuration(id),
    metric_name TEXT NOT NULL,
    metric_value REAL NOT NULL,
    metric_unit TEXT,
    higher_is_better INTEGER NOT NULL DEFAULT 1,
    ci_low REAL,
    ci_high REAL,
    sample_count INTEGER,
    reported_by TEXT,
    verification_status TEXT,
    source_artifact_id INTEGER REFERENCES source_artifact(id)
);

CREATE TABLE usage_event (
    id INTEGER PRIMARY KEY,
    occurred_at TEXT NOT NULL,
    gateway TEXT NOT NULL,
    requested_model TEXT,
    served_model TEXT,
    model_release_id INTEGER REFERENCES model_release(id),
    provider_endpoint_id INTEGER REFERENCES provider_endpoint(id),
    execution_configuration_id INTEGER REFERENCES execution_configuration(id),
    task_type TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    reasoning_tokens INTEGER,
    cache_read_tokens INTEGER,
    cache_write_tokens INTEGER,
    latency_ms REAL,
    ttft_ms REAL,
    duration_ms REAL,
    cost_usd REAL,
    success INTEGER NOT NULL,
    error_type TEXT,
    request_metadata_json TEXT
);
```

---

## 12. Coletores

Cada coletor implementará a mesma interface:

```python
class Collector(Protocol):
    source_slug: str

    async def discover(self, context) -> list[RemoteResource]: ...
    async def fetch(self, resource, context) -> RawArtifact: ...
    async def parse(self, artifact, context) -> list[SourceClaim]: ...
    async def normalize(self, claims, context) -> NormalizeResult: ...
    async def validate(self, result, context) -> ValidationResult: ...
```

### Requisitos

- idempotência;
- paginação;
- retry exponencial;
- respeito a rate limit;
- circuit breaker;
- ETag/Last-Modified;
- cache;
- checksum;
- schema validation;
- contract tests;
- métricas;
- logs;
- dry-run;
- modo incremental;
- full refresh;
- coleta por modelo selecionado;
- coleta por fonte;
- coleta total.

### Comandos

```bash
observatory source list
observatory collect openrouter
observatory collect llm-stats
observatory collect deepswe
observatory collect all
observatory snapshot create
observatory snapshot diff <A> <B>
observatory model resolve
observatory benchmark run <suite>
observatory export markdown
observatory export csv
```

---

## 13. Agente de pesquisa e extração

## 13.1 Princípio

O agente não substitui coletores determinísticos.

Usar o agente para:

- páginas não estruturadas;
- tabelas difíceis;
- artigos;
- blogs;
- changelogs;
- reconciliação ambígua;
- classificação de afirmações;
- produção de resumo;
- sugestão de mapeamento.

## 13.2 Modelo configurável

Não fixar para sempre um modelo específico.

Configuração:

```text
EXTRACTION_MODEL=
IDENTITY_MODEL=
JUDGE_MODEL=
REPORT_MODEL=
```

Todos via OpenRouter ou provider escolhido.

Requisitos:

- usar versão fixa;
- registrar model id;
- registrar provider;
- registrar prompt hash;
- registrar custo;
- registrar tokens;
- registrar resposta;
- exigir JSON Schema;
- permitir fallback controlado;
- não permitir escrita direta em tabelas canônicas.

## 13.3 Ferramentas do agente

```text
fetch_source_artifact
search_source_artifacts
extract_claims
find_model_candidates
compare_model_specs
resolve_alias_candidate
get_model_timeline
get_source_reliability
validate_numeric_claim
create_review_item
generate_snapshot_report
```

## 13.4 JSON de extração

```json
{
  "claims": [
    {
      "subject_text": "nome na fonte",
      "claim_type": "benchmark_score",
      "metric": "pass_at_1",
      "value": 0.73,
      "unit": "ratio",
      "benchmark": "DeepSWE",
      "configuration": {
        "reasoning_effort": "high",
        "harness": "mini-swe-agent"
      },
      "evidence": {
        "artifact_id": 123,
        "location": "row 2 / column pass_at_1",
        "quote": "trecho curto"
      },
      "confidence": 0.96
    }
  ]
}
```

## 13.5 Aprovação

- confiança ≥ 0,98 e regra determinística confirmada: aprovação automática;
- 0,80–0,98: revisão amostral;
- < 0,80: revisão obrigatória;
- conflitos entre fontes: nunca sobrescrever; criar ocorrência paralela.

---

## 14. Benchmarks de linguagem para o EduLingo

## 14.1 Problema

MMLU e rankings genéricos de Language não medem adequadamente:

- conversa natural;
- didática;
- correção de aluno;
- controle de nível;
- variação regional;
- continuidade;
- segurança pedagógica;
- qualidade de explicação.

## 14.2 Fontes externas recomendadas

### Multilíngue

- Global-MMLU;
- Multilingual MMLU;
- MMLU-ProX;
- Multi-IF;
- M-IFEval;
- WMT24++;
- FLORES-200;
- MEGA;
- IFMTBench;
- benchmarks de tradução com COMET/xCOMET;
- benchmarks de instrução multi-turn.

### Português brasileiro

- Prosa;
- Open Portuguese LLM Leaderboard;
- lm-evaluation-harness-pt;
- ASSIN2;
- BLUEX/BLUEX v2;
- ENEM;
- FaQuAD;
- HatEBR;
- OAB;
- CAPITU e outros benchmarks culturais, quando disponíveis e licenciados.

O Prosa é especialmente relevante por usar conversas reais, multi-turn, em português brasileiro, com rubricas binárias e filtragem por múltiplos juízes.

## 14.3 EduLingo Language Quality Index

Nome provisório:

```text
ELQI — EduLingo Language Quality Index
```

Nunca mostrar apenas o score total. Exibir dimensões.

### Dimensões

1. compreensão;
2. fluência;
3. naturalidade;
4. gramática;
5. vocabulário;
6. expressões idiomáticas;
7. tradução;
8. correção de erros;
9. qualidade da explicação;
10. adequação ao CEFR;
11. memória multi-turn;
12. seguimento de instruções;
13. role-play;
14. sensibilidade cultural;
15. variante regional;
16. segurança;
17. latência;
18. custo;
19. confiabilidade;
20. consistência entre repetições.

### Idiomas e variantes

- inglês americano;
- inglês britânico;
- português brasileiro;
- português europeu, separado;
- espanhol latino-americano;
- espanhol europeu;
- francês da França;
- outras variantes futuras.

### Casos do EduLingo

- aluno A1 pede explicação simples;
- aluno comete erro gramatical;
- professor precisa corrigir sem humilhar;
- diálogo de aeroporto;
- ocupações;
- países;
- saudação;
- listening;
- writing;
- vocabulário;
- tradução com restrição;
- criação de quiz;
- rubrica de avaliação;
- manutenção de personagem;
- continuidade de aula.

### Avaliação híbrida

Usar três camadas:

1. checadores determinísticos;
2. LLM-as-judge com rubrica;
3. avaliação humana por pares.

### Prevenção de viés

- usar mais de um judge;
- não usar o mesmo modelo como candidato e juiz único;
- ocultar o nome do modelo;
- randomizar a ordem;
- guardar a justificativa;
- medir acordo;
- calibrar com humanos;
- congelar o test set privado.

## 14.4 Áudio para idiomas

Criar leaderboards separados para:

### TTS

- naturalidade;
- pronúncia;
- sotaque;
- intelligibility;
- prosódia;
- emoção;
- estabilidade;
- velocidade;
- custo por minuto;
- latência;
- consistência de voz.

### ASR

- WER;
- CER;
- sotaques;
- ruído;
- code-switching;
- timestamps;
- diarização;
- custo por minuto;
- latência.

### Conversa de voz

- tempo fim a fim;
- interrupção;
- turn taking;
- barge-in;
- estabilidade;
- custo por minuto;
- qualidade pedagógica.

---

## 15. Benchmarks próprios de código

Suites:

- geração de função;
- bug fix;
- refatoração;
- edição multifarquivo;
- testes;
- migrations;
- SQL;
- TypeScript;
- Python;
- C#;
- Java;
- Docker;
- Kubernetes;
- GitHub Actions;
- compreensão de repositório;
- uso de ferramentas;
- recuperação de erro.

Métricas:

- sucesso;
- testes aprovados;
- regressões;
- patch size;
- arquivos tocados;
- tempo;
- custo;
- tokens;
- passos;
- tool calls;
- tentativas;
- custo por sucesso;
- intervenção humana;
- qualidade do diff.

---

## 16. Benchmark de mídia

## 16.1 Imagem

- prompt adherence;
- anatomia;
- texto na imagem;
- consistência de personagem;
- edição;
- referência;
- estilo;
- realismo;
- diversidade;
- tempo;
- custo;
- resolução;
- segurança.

## 16.2 Vídeo

- fidelidade ao prompt;
- movimento;
- temporal consistency;
- personagens;
- câmera;
- física;
- sincronização labial;
- áudio nativo;
- duração;
- resolução;
- custo por segundo;
- falhas;
- tempo de fila;
- tempo total.

## 16.3 Áudio/música

- qualidade;
- ruído;
- fidelidade;
- pronúncia;
- emoção;
- estrutura;
- repetição;
- duração;
- custo;
- direitos/licença;
- consistência.

## 16.4 Comparação justa

Um ponto de vídeo deve conter:

```text
modelo
provider
endpoint
modo
duração
resolução
fps
aspect ratio
áudio
seed
parâmetros
preço
data
```

Não comparar um vídeo 480p de 5 segundos com um 1080p de 15 segundos sem normalização e filtros.

---

## 17. Leaderboards e gráficos

## 17.1 Unidade do ponto

Cada ponto do gráfico representa:

```text
model_release
+ provider_endpoint
+ execution_configuration
+ benchmark_version
+ snapshot
```

## 17.2 Gráfico qualidade × custo

Padrão:

- X: custo crescente da esquerda para a direita;
- Y: qualidade crescente para cima;
- melhor região: superior esquerda;
- Pareto frontier;
- escala linear/log;
- intervalos de confiança;
- labels opcionais;
- tooltip completo.

## 17.3 Configurações ligadas

Quando o mesmo release possuir esforços diferentes:

- usar uma linha ligando os pontos;
- manter um ponto por configuração;
- mostrar `max`, `xhigh`, `high`, `medium`, `low`;
- não fundir resultados;
- permitir “melhor configuração” ou “todas”.

## 17.4 Eixos selecionáveis

### X

- preço de input;
- preço de output;
- custo médio por tarefa;
- custo mediano;
- custo por sucesso;
- tokens;
- tempo;
- TTFT;
- throughput;
- passos;
- falhas;
- contexto;
- custo por minuto;
- custo por imagem;
- custo por segundo de vídeo.

### Y

- benchmark;
- score composto;
- idioma;
- código;
- satisfação;
- Elo;
- confiabilidade;
- naturalidade;
- taxa de sucesso;
- velocidade;
- qualidade humana.

## 17.5 Filtros

- modelos;
- creators;
- providers;
- release;
- modalidade;
- idioma;
- benchmark;
- esforço;
- harness;
- quantização;
- região;
- open weight;
- licença;
- contexto;
- preço;
- data;
- snapshot;
- verified/self-reported;
- ferramenta;
- service tier.

## 17.6 Pareto

Marcar:

- fronteira de Pareto;
- modelos dominados;
- melhor barato;
- melhor qualidade;
- melhor equilibrado;
- melhor por perfil.

## 17.7 Score composto

Não criar ranking universal obrigatório.

Perfis configuráveis:

```text
EduLingo Conversation
EduLingo Content Authoring
Coding Agent
Document Analysis
Cheap Batch
Low Latency
Image Generation
Video Generation
TTS
ASR
```

Cada perfil possui pesos versionados.

Exemplo:

```text
EduLingo Conversation
30% qualidade linguística
20% didática
15% multi-turn
10% latência
10% custo
10% confiabilidade
5% segurança
```

## 17.8 Histórico

- seletor “as of snapshot”;
- comparação entre duas datas;
- animação temporal;
- linha de preço;
- linha de score;
- mudança de ranking;
- timeline de releases;
- alertas.

---

## 18. Dashboard

## 18.1 Home

- modelos monitorados;
- endpoints;
- fontes;
- data do último snapshot;
- novas versões;
- alterações de preço;
- falhas de coleta;
- gasto real;
- top custo-benefício por perfil.

## 18.2 Catálogo

Tabela com:

- modelo;
- release;
- creator;
- modalities;
- contexto;
- open weight;
- licença;
- providers;
- preço mínimo;
- score;
- idiomas;
- atualizado em.

## 18.3 Perfil do modelo

- identidade;
- aliases;
- releases;
- lineage;
- specs;
- modalidades;
- endpoints;
- parâmetros;
- preços;
- benchmarks;
- idioma;
- código;
- mídia;
- uso real;
- notas;
- evidências;
- timeline.

## 18.4 Comparador

Selecionar 2–20 modelos/configurações.

Visualizações:

- tabela;
- radar;
- scatter;
- Pareto;
- barras;
- linha histórica;
- custo por cenário;
- diferenças.

## 18.5 Leaderboards

- Language;
- PT-BR;
- EN;
- ES;
- FR;
- Code;
- Agentic Code;
- Image;
- Video;
- TTS;
- ASR;
- Multimodal;
- Low Cost;
- Low Latency;
- EduLingo.

## 18.6 Snapshots

- executar fotografia;
- progresso;
- status por fonte;
- diff;
- erros;
- dados stale;
- relatório;
- rollback lógico.

## 18.7 Fontes

- conector;
- método;
- rate limit;
- autenticação;
- atribuição;
- última coleta;
- health;
- termos;
- licença.

## 18.8 Revisão

Fila para:

- aliases ambíguos;
- conflito de métricas;
- extração por LLM;
- mudanças severas;
- modelos não identificados;
- preço sem unidade;
- benchmark sem versão.

## 18.9 Uso real

- gasto diário/mensal;
- tokens;
- modelos;
- providers;
- tarefas;
- sucesso;
- latência;
- custo por sucesso;
- fallback;
- erros;
- orçamento.

---

## 19. API interna

### Modelos

```text
GET /api/models
GET /api/models/{id}
GET /api/models/{id}/aliases
GET /api/models/{id}/prices
GET /api/models/{id}/benchmarks
GET /api/models/{id}/timeline
```

### Comparação

```text
POST /api/compare
POST /api/scenarios/cost
GET /api/leaderboards
GET /api/pareto
```

### Snapshots

```text
POST /api/snapshots
GET /api/snapshots
GET /api/snapshots/{id}
GET /api/snapshots/{id}/status
GET /api/snapshots/diff
```

### Fontes

```text
GET /api/sources
POST /api/sources/{id}/collect
GET /api/sources/{id}/health
```

### Benchmarks

```text
GET /api/benchmarks
POST /api/evals/runs
GET /api/evals/runs/{id}
```

### Agente

```text
POST /api/assistant/query
POST /api/assistant/extract
POST /api/assistant/resolve-identity
```

---

## 20. Stack recomendada

## Backend

```text
Python 3.12+
FastAPI
Pydantic
SQLAlchemy 2
Alembic
httpx
tenacity
Typer
APScheduler ou Celery/Dramatiq
selectolax
Playwright como fallback
```

## Frontend

```text
Next.js
TypeScript
TanStack Query
TanStack Table
Plotly ou ECharts
Tailwind
shadcn/ui
```

Plotly/ECharts são preferíveis para:

- scatter interativo;
- milhões de combinações filtráveis;
- Pareto;
- tooltips;
- zoom;
- log scale;
- linhas entre configurações;
- exportação.

## Infra

```text
Docker Compose
api
dashboard
worker
scheduler
```

Opcional:

- Redis para fila;
- Parquet para exportações grandes;
- DuckDB apenas como engine analítica auxiliar;
- SQLite permanece como base local principal.

---

## 21. Estrutura do repositório

```text
ai-model-observatory/
├── apps/
│   ├── api/
│   ├── dashboard/
│   └── worker/
├── packages/
│   ├── database/
│   ├── domain/
│   ├── collectors/
│   ├── identity/
│   ├── pricing/
│   ├── benchmarks/
│   ├── scoring/
│   ├── agent/
│   └── charts/
├── collectors/
│   ├── openrouter/
│   ├── llm_stats/
│   ├── artificial_analysis/
│   ├── deepswe/
│   ├── huggingface/
│   ├── fal/
│   ├── imagerouter/
│   ├── arena/
│   ├── higgsfield/
│   └── openart/
├── benchmarks/
│   ├── language/
│   ├── edulingo/
│   ├── code/
│   ├── image/
│   ├── video/
│   ├── tts/
│   └── asr/
├── prompts/
│   ├── extraction/
│   ├── identity/
│   ├── judge/
│   └── reports/
├── data/
├── migrations/
├── tests/
│   ├── unit/
│   ├── contract/
│   ├── integration/
│   └── fixtures/
├── docker-compose.yml
├── pyproject.toml
└── README.md
```

---

## 22. Influenciadores, blogs e fontes editoriais

## 22.1 Regra

Conteúdo editorial gera:

- insight;
- hipótese;
- claim;
- referência;
- prioridade de teste.

Não gera automaticamente um benchmark canônico.

## 22.2 Fontes técnicas prioritárias

- OpenRouter Blog/Docs;
- Artificial Analysis Articles/Methodology;
- Hugging Face Blog e Daily Papers;
- fal.ai Blog/Changelog;
- DataCurve/DeepSWE;
- SWE-bench;
- LiveBench;
- Aider;
- Terminal-Bench;
- LM Evaluation Harness;
- blogs dos fabricantes;
- papers e repositórios oficiais.

## 22.3 Analistas internacionais

- Simon Willison;
- Nathan Lambert / Interconnects;
- Sebastian Raschka / Ahead of AI;
- Latent Space;
- Paul Gauthier / Aider;
- SemiAnalysis;
- pesquisadores de benchmarks e open models.

## 22.4 Brasil e português

- Fábio Akita / AkitaOnRails;
- Filipe Deschamps;
- Maritaca AI;
- pesquisadores do Open Portuguese LLM Leaderboard;
- grupos de NLP em português;
- publicações acadêmicas brasileiras.

## 22.5 Mídia generativa

- Artificial Analysis;
- fal.ai;
- Hugging Face;
- Replicate;
- Runway Research;
- Higgsfield Blog;
- OpenArt Blog;
- blogs dos fabricantes de modelos de imagem, vídeo e áudio.

## 22.6 Rubrica de confiabilidade editorial

Campos:

```text
author
publisher
published_at
updated_at
sponsorship_disclosed
affiliate_links
methodology_present
dataset_linked
code_linked
sample_size
reproducible
conflicts_of_interest
corrections_policy
source_reliability_score
```

O agente deve separar:

- fato;
- opinião;
- previsão;
- propaganda;
- resultado reproduzível;
- experiência pessoal;
- comparação patrocinada.

---

## 23. Segurança, licença e conformidade

- chaves somente no backend;
- secrets via `.env` local ou secret manager;
- nunca expor management key no browser;
- criptografar dados sensíveis;
- limitar retenção de prompts reais;
- anonimizar conteúdo do EduLingo;
- registrar termos e licença de cada fonte;
- cumprir atribuição;
- respeitar rate limits;
- respeitar robots.txt;
- não contornar login;
- não automatizar páginas proibidas;
- não redistribuir datasets sem licença;
- permitir exclusão de payloads;
- auditoria de acesso;
- backup do SQLite;
- integrity check;
- testes de restore.

---

## 24. Cadência

| Fonte/dado | Cadência inicial |
|---|---:|
| OpenRouter modelos | 6h |
| OpenRouter endpoints/preço | 6h |
| uso OpenRouter | por chamada |
| LLM Stats | diária |
| DeepSWE | diária |
| Artificial Analysis | diária |
| Hugging Face monitorados | diária |
| fal.ai catálogo/preço | diária |
| ImageRouter | diária |
| Arena | diária/semanal |
| Higgsfield/OpenArt | diária ou manual |
| blogs/RSS | diária |
| benchmark próprio rápido | semanal |
| benchmark caro | mensal ou por release |

A cadência deve ser configurável por fonte.

---

## 25. Roadmap

## Fase 0 — fundação

- repositório;
- Docker;
- SQLite;
- migrations;
- domain model;
- logging;
- source registry;
- snapshot engine;
- testes.

## Fase 1 — catálogo de texto

- OpenRouter;
- LLM Stats;
- Artificial Analysis LLM;
- Hugging Face;
- aliases;
- preços;
- comparação;
- primeiro dashboard.

## Fase 2 — código e configs

- DeepSWE JSON;
- SWE-bench;
- Aider;
- Terminal-Bench;
- execution configuration;
- reasoning effort;
- Pareto;
- custo por sucesso.

## Fase 3 — mídia

- fal.ai;
- OpenRouter image/video/audio;
- ImageRouter;
- Artificial Analysis media;
- Higgsfield;
- OpenArt;
- normalização de unidades.

## Fase 4 — EduLingo

- ELQI;
- PT-BR;
- EN;
- ES;
- FR;
- Prosa;
- M-IFEval;
- Multi-IF;
- benchmarks internos;
- TTS/ASR.

## Fase 5 — agente

- extração;
- identidade;
- relatórios;
- consulta natural;
- revisão humana;
- leitura de blogs.

## Fase 6 — operação

- orçamento;
- alertas;
- snapshots programados;
- backup;
- exportações;
- API;
- documentação.

---

## 26. Épicos e critérios de aceite

## Épico 1 — Identidade

- [ ] model creator/family/release/variant implementados;
- [ ] aliases por fonte;
- [ ] `latest` temporal;
- [ ] fila de revisão;
- [ ] histórico;
- [ ] nenhuma fusão sem evidência.

## Épico 2 — Snapshot

- [ ] botão cria fotografia;
- [ ] status por fonte;
- [ ] raw artefacts;
- [ ] hash;
- [ ] diff;
- [ ] snapshot parcial;
- [ ] dados stale;
- [ ] relatório.

## Épico 3 — Preço

- [ ] múltiplas unidades;
- [ ] histórico append-only;
- [ ] crédito;
- [ ] USD;
- [ ] custo real;
- [ ] custo por sucesso;
- [ ] simulador.

## Épico 4 — Benchmarks

- [ ] fonte;
- [ ] versão;
- [ ] metodologia;
- [ ] config;
- [ ] intervalo de confiança;
- [ ] verificação;
- [ ] comparação justa.

## Épico 5 — Leaderboard

- [ ] eixo de custo normal por padrão;
- [ ] log scale;
- [ ] Pareto;
- [ ] filtro de modelos;
- [ ] configs ligadas;
- [ ] snapshots;
- [ ] exportação PNG/CSV/Markdown.

## Épico 6 — EduLingo

- [ ] quatro idiomas;
- [ ] variantes;
- [ ] conversa multi-turn;
- [ ] correção;
- [ ] didática;
- [ ] CEFR;
- [ ] TTS;
- [ ] ASR;
- [ ] custo e latência.

## Épico 7 — Agente

- [ ] versão fixa;
- [ ] JSON Schema;
- [ ] evidência;
- [ ] custo registrado;
- [ ] sem escrita canônica direta;
- [ ] revisão;
- [ ] prompts versionados.

---

## 27. Definition of Done

Uma entrega só estará pronta quando:

1. possuir migration;
2. possuir testes unitários;
3. possuir teste de contrato da fonte;
4. possuir fixture;
5. ser idempotente;
6. armazenar raw artifact;
7. registrar provenance;
8. registrar snapshot;
9. tratar rate limit;
10. tratar falha parcial;
11. documentar termos/licença;
12. aparecer no painel;
13. permitir exportação;
14. possuir log e métricas;
15. não sobrescrever histórico.

---

## 28. Prompt de implementação para Claude Code

```text
Você está implementando o projeto AI Model Observatory.

Leia integralmente esta especificação antes de alterar código.

Objetivo:
Construir um observatório local, histórico e auditável de modelos de IA usando SQLite, FastAPI, Python e Next.js. O sistema coletará modelos de linguagem, código, imagem, vídeo, áudio, TTS, STT, multimodalidade e 3D.

Princípios obrigatórios:
- API first.
- SQLite é o catálogo local.
- Dados históricos são append-only.
- Modelo, release, endpoint e configuração são entidades distintas.
- Todo número possui fonte, data, unidade e evidência.
- O mesmo modelo em reasoning efforts diferentes gera pontos diferentes.
- Nenhum alias é fundido sem confiança e rastreabilidade.
- LLM extraction nunca escreve diretamente nas tabelas canônicas.
- Raw artifacts devem ser preservados com SHA-256.
- O dashboard usa custo crescente da esquerda para a direita.
- O melhor quadrante padrão é superior esquerdo.
- Toda fonte deve suportar snapshot e diff.

Primeira milestone:
1. criar o monorepo;
2. configurar Docker Compose;
3. criar banco e migrations;
4. implementar source registry;
5. implementar snapshot engine;
6. implementar OpenRouter collector;
7. implementar LLM Stats collector;
8. implementar DeepSWE collector pelo JSON público;
9. implementar aliases e identity review;
10. criar catálogo;
11. criar perfil do modelo;
12. criar comparador qualidade x custo;
13. criar Pareto frontier;
14. criar testes;
15. documentar execução.

Não implemente scraping com Playwright quando houver API ou JSON.
Não use nomes de modelo como chave universal.
Não misture benchmark de versões ou configurações diferentes.
Não invente campos ausentes.
Não converta crédito em USD sem registrar plano e fórmula.
Não calcule score composto sem perfil e pesos versionados.

Antes de cada milestone:
- produzir plano;
- listar arquivos;
- listar migrations;
- listar testes;
- listar riscos;
- pedir aprovação apenas quando houver decisão irreversível.

Após cada milestone:
- rodar lint;
- rodar typecheck;
- rodar testes;
- rodar migration do zero;
- criar snapshot de fixture;
- demonstrar diff;
- documentar comandos.
```

---

## 29. Bookmarks recomendados

### Catálogos e APIs

- OpenRouter: https://openrouter.ai/
- OpenRouter Docs: https://openrouter.ai/docs/
- LLM Stats: https://llm-stats.com/
- LLM Stats API: https://docs.llm-stats.com/api-reference/introduction
- Artificial Analysis: https://artificialanalysis.ai/
- Artificial Analysis API: https://artificialanalysis.ai/api-reference
- Hugging Face: https://huggingface.co/models
- fal.ai: https://fal.ai/
- fal Platform API: https://fal.ai/docs/api-reference/platform-apis/for-models
- ImageRouter: https://imagerouter.io/
- ImageRouter Models: https://api.imagerouter.io/v3/models
- Higgsfield: https://higgsfield.ai/
- Higgsfield MCP: https://higgsfield.ai/mcp
- OpenArt Models: https://openart.ai/ai-model/
- Arena: https://arena.ai/leaderboard

### Benchmarks

- DeepSWE: https://deepswe.datacurve.ai/
- DeepSWE JSON: https://deepswe.datacurve.ai/artifacts/v1.1/leaderboard-live.json
- SWE-bench: https://www.swebench.com/
- LiveBench: https://livebench.ai/
- lm-evaluation-harness: https://github.com/EleutherAI/lm-evaluation-harness
- Prosa: https://github.com/maritaca-ai/Prosa
- M-IFEval: https://github.com/lightblue-tech/M-IFEval
- Multi-IF: https://github.com/facebookresearch/Multi-IF
- Open Portuguese LLM Leaderboard: https://github.com/eduagarcia/lm-evaluation-harness-pt

---

## 30. Resultado esperado

Ao final, o sistema deverá responder com evidência a perguntas como:

- Qual modelo tem melhor relação custo-benefício para conversar com alunos brasileiros?
- Qual modelo corrige writing em inglês com melhor didática?
- Qual modelo é melhor em português brasileiro, espanhol e francês?
- Qual modelo de código custa menos por issue resolvida?
- O reasoning effort alto compensa o custo?
- Qual endpoint serve o mesmo modelo com melhor latência?
- Qual modelo multimodal aceita vídeo?
- Qual modelo gera vídeo com áudio nativo?
- Qual provedor ficou mais caro?
- Qual modelo melhorou desde o último snapshot?
- Quais resultados são independentes e quais são autorrelatados?
- Qual modelo foi mais barato no uso real do EduLingo?
- Qual modelo está na fronteira de Pareto?
- Qual comparação foi feita sob parâmetros equivalentes?
- De onde veio cada número?

O produto será valioso justamente porque cada resposta poderá ser auditada até a fonte, o snapshot, a versão do modelo, o endpoint e a configuração de execução.
