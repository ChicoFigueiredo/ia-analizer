# Matriz de fontes

**Regra de aquisição, na ordem:** API oficial → JSON/CSV público → repositório oficial →
dataset oficial → RSS/sitemap → HTML estático → navegador automatizado → extração por LLM.

Playwright é **fallback**, nunca estratégia. Nenhuma fonte deste projeto usa scraping onde
existe API — e nenhuma é coletada sem autorização.

---

## 1. O que é coletado hoje

| Fonte | Acesso | Cadência | O que traz | Atribuição |
|---|---|---:|---|---|
| **OpenRouter** `/models` | API oficial pública | 6h | catálogo, contexto, modalidades, parâmetros suportados, preço | — |
| **OpenRouter** `/models/{id}/endpoints` | API oficial pública | 6h | provider, região, quantização, tetos, uptime, preço por endpoint | — |
| **DeepSWE** | JSON público | 24h | pass@1, pass@4, IC 95%, custo, tokens, passos, por configuração | obrigatória |
| **ImageRouter** | API pública | 24h | catálogo de imagem e vídeo, preço por geração | obrigatória |
| **Hugging Face Hub** | API oficial | 24h | commit SHA, licença, parâmetros, downloads, linhagem, idiomas | — |

## 2. Registradas, ainda não coletadas

Aparecem em `/fontes` com o estado e o motivo. **Uma lista que esconde o que falta parece
completa** — por isso elas continuam visíveis.

| Fonte | Estado | O que falta | Documentação |
|---|---|---|---|
| Artificial Analysis | `needs_auth` | `ARTIFICIAL_ANALYSIS_API_KEY` (HTTP 401 sem chave); atribuição obrigatória | https://artificialanalysis.ai/api-reference |
| LLM Stats | `needs_auth` | `LLM_STATS_API_KEY` (HTTP 401 sem chave) | https://docs.llm-stats.com/api-reference/introduction |
| fal.ai | `needs_auth` | `FAL_KEY` para uso/billing; o catálogo e o OpenAPI são públicos | https://fal.ai/docs/api-reference/platform-apis/for-models |
| Uso real da conta OpenRouter | `needs_auth` | `OPENROUTER_MANAGEMENT_KEY` | https://openrouter.ai/docs |

## 3. Documentadas, sem conector ainda

| Fonte | Por quê | Fase |
|---|---|---|
| Arena (preferência humana) | usar repositório/dados oficiais, nunca scraping da interface | C/E |
| LiveBench · SWE-bench · Aider Polyglot · Terminal-Bench | repositório ou dataset oficial | C |
| Global-MMLU · MMLU-ProX · Multi-IF · M-IFEval · FLORES-200 · WMT | licença precisa ser verificada dataset a dataset | E |
| Prosa · Open PT LLM Leaderboard · ASSIN2 · FaQuAD · ENEM · BLUEX | idem, e alguns exigem acordo de uso | E |
| Higgsfield · OpenArt | **sem API REST pública documentada**; MCP autenticado quando autorizado | D |
| Blogs e influenciadores | RSS onde houver; vira hipótese de teste, nunca benchmark | F |

## 4. O que o registro guarda por fonte

```
slug · nome · tipo de acesso · base_url · termos_url
requires_auth · auth_env_var          (o NOME da variável, nunca o valor)
attribution_required · attribution_text · license · rate_limit_note
cadence_seconds · stale_after_seconds
last_attempt_at · last_success_at · last_error · retry_after
```

E por coleta: `source_artifact` com URL, sha256, tamanho, MIME, ETag, Last-Modified,
`parser_version` e o caminho do arquivo bruto em `data/raw/<fonte>/AAAA/MM/DD/`.

## 5. Estados de saúde

| Estado | Significado |
|---|---|
| `ok` | coletada e dentro da cadência |
| `stale` | último sucesso mais velho que o limite (2× a cadência, ou 48h) |
| `com_erro` | última tentativa falhou; **o dado antigo continua valendo**, com a data em que foi visto |
| `needs_auth` | falta credencial — continua listada |
| `sem_coletor` | conhecida e documentada, conector ainda não implementado |
| `nunca_coletada` | registrada, nunca rodou |

## 6. Conformidade

- Chaves só no backend. A API devolve o **nome** da variável de ambiente e um booleano dizendo
  se ela existe — nunca o valor. Há teste.
- Atribuição obrigatória aparece na tela junto do dado (DeepSWE, ImageRouter, Artificial
  Analysis).
- Termos e licença ficam gravados por fonte e por artefato.
- Rate limit respeitado por cadência declarada e por lote (endpoints: 25 modelos por padrão,
  com aviso do que ficou de fora).
- Nada é coletado sem autorização: fonte que responde 401 fica registrada como pendente.
