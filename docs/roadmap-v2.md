# Roadmap v2

**Estado vivo, item a item:** [docs/_atual/_checklist.md](_atual/_checklist.md)
**Origem:** [gap analysis](gap-analysis-v2.md) sobre a especificação v1

---

## Onde estamos

| Fase | Estado | O que entrou |
|---|---|---|
| **A — fundação** | **completa** | identidade canônica, providers/endpoints, motor de fotografia, preços com unidade |
| **B — catálogo LLM** | parcial | Hugging Face, perfil do modelo, comparador 2–20, histórico de preço |
| **C — leaderboards** | parcial | motor declarativo, 6 recortes, scatter com Pareto, Home |
| **D — multimídia** | não começou | depende de credencial (fal.ai) e de adapters |
| **E — EduLingo** | não começou | ELQI, variantes, TTS/ASR |
| **F — agente** | não começou | extração, identidade assistida, assistente |
| **G — operação** | parcial | agendador por cadência, Docker Compose |

## O que vem a seguir, em ordem de valor

### 1. Fechar a Fase B — o que dá para fazer sem credencial

- `model_relation` preenchido quando o card do Hugging Face declara `base_model` **e** o base é
  resolvível (linhagem: finetune, merge, distilação).
- Comparador de **configurações** (`high` × `xhigh` × `max` lado a lado), não só de modelos.
- Custo real × custo anunciado na mesma tela — `attempt.cost_usd` já guarda o real.

### 2. Fase C — o scatter que a especificação descreve

- Eixos X/Y livres (preço, latência, contexto, tokens, Elo, qualquer métrica).
- Intervalos de confiança (o DeepSWE já publica IC 95%, e hoje ele só aparece na tabela).
- Filtro "as of snapshot" nas telas — `snapshot_para_data()` já existe no backend.
- Exportação CSV/JSON/Markdown/PNG com snapshot, filtros e versões no cabeçalho.

### 3. Fase D — multimídia

Precisa de `FAL_KEY` para uso e billing; catálogo e OpenAPI da fal.ai são públicos. O modelo de
preço genérico já aceita as unidades (por imagem, megapixel, step, segundo de vídeo, minuto de
áudio) — falta o conector e os adapters de execução.

### 4. Fase E — EduLingo e idiomas

O ELQI com as 20 dimensões, variantes (pt-BR/pt-PT, en-US/en-GB, es-LATAM/es-ES, fr-FR) e
TTS/ASR. O motor de suites já suporta as quatro famílias de métrica; falta escrever as suites e
os adapters de áudio.

### 5. Fase F — agente

Quatro papéis (`EXTRACTION_MODEL`, `IDENTITY_MODEL`, `JUDGE_MODEL`, `REPORT_MODEL`), tabela
`agent_invocation` com custo e prompt hash, as 15 ferramentas, e o assistente em linguagem
natural. A regra já está no código: `propose()` é somente leitura, e é por ali que o agente
entra — nunca em `model_alias` nem em `model_release`.

### 6. Fase G — o que falta operar

Backup do SQLite com integrity check e teste de restore, FTS5 na busca, testes de contrato
contra API real (separados dos unitários), alertas.

## Bloqueado, e por quê

| Item | Motivo | O que já existe |
|---|---|---|
| LLM Stats | `LLM_STATS_API_KEY` | fonte registrada, estado `needs_auth` visível |
| Artificial Analysis | `ARTIFICIAL_ANALYSIS_API_KEY` | idem, com atribuição já registrada |
| fal.ai (uso/billing) | `FAL_KEY` | idem |
| Uso real da conta OpenRouter | `OPENROUTER_MANAGEMENT_KEY` | telemetria própria já cobre suas execuções |
| Higgsfield · OpenArt | sem API REST pública documentada | — |
| Métricas `llm_judge` contra juiz real | `OBSV_AGENT_API_KEY` | implementado e testado com agente falso |

## O que não vai ser feito, e por quê

- **Scraping onde existe API.** Não é falta de tempo: é a ordem de aquisição da especificação.
- **Ranking universal.** Todo ranking exige um perfil de pesos ou um recorte declarado.
- **Converter unidade entre modalidades.** Preço por imagem não vira preço por token.
- **Fundir identidade sem evidência.** Abaixo de 0,98 de confiança, vai para a fila.
