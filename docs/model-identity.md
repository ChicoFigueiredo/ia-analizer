# Identidade canônica de modelos

**Estado:** implementado (fatia 1 da Fase A) · migration `84126b794e87`
**Comandos:** `bun run identity:backfill` · `bun run identity:list` · `bun run identity:review`
**Telas:** `/modelos`, `/modelo/[id]`, `/identidade`

---

## 1. O problema

O mesmo modelo aparece assim nas três fontes que já coletamos:

| fonte | como ela escreve |
|---|---|
| OpenRouter | `anthropic/claude-opus-5` |
| ImageRouter | `anthropic/claude-opus-5` |
| DeepSWE | `claude-opus-5` |

E as variações que *parecem* nome mas não são:

```
claude-opus-5-max          → esforço de raciocínio (configuração)
claude-opus-5:free         → tier de roteamento (endpoint)
llama-4-70b-fp8            → quantização (endpoint)
mini-swe-agent-claude-...  → harness (configuração)
qwen-max-latest            → alias temporal (aponta para versões diferentes)
claude-opus-4-5-20251101   → id datado do fabricante
```

Sem uma identidade interna, "qual modelo é mais barato por tarefa resolvida?" não tem resposta:
o custo está numa fonte, a qualidade em outra, e o nome não bate.

## 2. As camadas

```
model_creator     anthropic
  model_family      claude-opus
    model_release     5                    ← chave canônica: anthropic/claude-opus/5
      model_variant     preview, instruct, quantized…
      model_relation    finetune / merge / distilação (com evidência)

model_alias       todo nome que qualquer fonte já usou, sem tradução
source_entity     o id que a fonte usa, guardado separado do nosso
identity_candidate  proposta com confiança, método e justificativa
identity_review     log append-only das decisões humanas
```

## 3. Regras que o código impõe

| Regra | Onde | O que acontece se for violada |
|---|---|---|
| Release nunca nasce de nome de exibição | `registry.get_or_create_release` | o nome canônico é derivado da chave; o nome da fonte fica no alias |
| Release só nasce de id estruturado (`fabricante/modelo`) | `resolve.register_structured` | sem fabricante, levanta `ValidationFailed` |
| `latest` nunca é aprovado sozinho | `resolve.resolve_alias` | vira `is_temporal` e vai para a fila |
| `preview` continua identificável | `parse.parse_alias` | `3-flash-preview` ≠ `3-flash` |
| Esforço de raciocínio é configuração | `parse.EFFORT_TOKENS` | vai para `hints_json`, não para o release |
| Quantização é do endpoint | `parse.QUANT_TOKENS` | idem |
| Harness é da configuração | `parse.HARNESS_TOKENS` | idem |
| Service tier é do endpoint | `parse.TIER_TOKENS` | idem |
| Id da fonte nunca é apagado | `model_alias.alias_text`, `source_entity.entity_id` | textos são gravados exatamente como vieram |
| Nada funde sem evidência | `resolve.AUTO_APROVACAO` | abaixo de 0,98, ou ambíguo, vai para a fila |
| O agente não escreve identidade | `propose()` é somente leitura | só `resolve_alias` (determinístico) e `apply_decision` (humano) gravam vínculo |

### A guarda do `max`

`qwen-max` é o nome do modelo; `claude-opus-5-max` é esforço de raciocínio. A regra que separa
os dois: um sufixo só é removido **enquanto o que sobra ainda contém um token de versão**.
Em `qwen-max` sobraria só `qwen`, sem versão — então nada é removido.

### Ponto e traço

`claude-opus-4.5` e `claude-opus-4-5` são o mesmo número escrito de dois jeitos. Tratar
pontuação como diferença de identidade duplicaria metade do catálogo, então o normalizador
converte `.` em `-`. O texto original continua intacto em `alias_text`.

### O id datado

`claude-opus-4-5-20251101` (ImageRouter) e `claude-opus-4.5` (OpenRouter) são *provavelmente* a
mesma versão — e "provavelmente" é exatamente o que a fila existe para resolver. O sistema não
cria um segundo release nem funde os dois: propõe `variante_datada` com confiança 0,90 e
pergunta.

## 4. Ordem das estratégias

| # | Método | Confiança | Aprova sozinho? |
|---|---|---:|---|
| 1 | alias já aprovado | 1,00 | — (já está resolvido) |
| 2 | `id_estruturado_da_fonte` (`fabricante/modelo`) | 0,99 | sim |
| 3 | `familia_release_unico` (nome sem fabricante bate com um único release) | 0,98 | sim |
| 3b | `endpoint_declara_o_modelo` (o gateway diz qual modelo o endpoint serve) | 0,99 | sim |
| 4 | `variante_datada` | 0,90 | não |
| 5 | `similaridade_textual` (≥ 0,85) | ≤ 0,90 | não |
| 6 | `familia_release_ambiguo` (dois fabricantes, mesma família e versão) | 0,60 | não |
| 7 | nenhum candidato | — | não |

Limiar de aprovação automática: **0,98 com regra determinística confirmando e candidato único**
— a faixa da seção 13.5 da especificação.

## 5. Resultado sobre os dados reais

Rodando `bun run identity:backfill` sobre o que já estava coletado (338 modelos do OpenRouter,
374 do ImageRouter, 102 observações do DeepSWE):

```
731 entidades de fonte · 731 aliases · 580 releases canônicos
693 aprovados automaticamente · 38 na fila
vinculado: 993 linhas de catálogo, 90 observações, 3 configurações de execução
```

O caso que prova a tese — `obsv identity show anthropic/claude-opus/5`:

```
aliases (3)
  imagerouter  anthropic/claude-opus-5   id_estruturado_da_fonte   0.99
  openrouter   anthropic/claude-opus-5   id_estruturado_da_fonte   0.99
  deepswe      claude-opus-5             familia_release_unico     0.98

benchmarks externos: 10 linhas do DeepSWE, cinco esforços de raciocínio
```

Cinco esforços continuam sendo **cinco pontos** e **um modelo só** — que é a distinção que o
resto do observatório depende para responder "esforço alto compensa o custo?".

## 6. A evidência que veio dos endpoints

`GET /models/{slug}/endpoints` do OpenRouter devolve, para cada provider, o modelo que ele
realmente serve:

```
Amazon Bedrock | anthropic/claude-opus-5-20260723
```

Isso é a **fonte declarando** que o nome datado e o nome liso são o mesmo modelo — exatamente
a pergunta que `variante_datada` deixava na fila. O coletor de endpoints usa isso para aprovar
o alias com `match_method = "endpoint_declara_o_modelo"` e `evidence_artifact_id` apontando
para o JSON bruto no disco.

Duas guardas: só preenche alias órfão (nunca sobrescreve vínculo existente), e nunca toca em
alias que uma pessoa já decidiu.

## 7. O que ainda não é feito

- `model_relation` e `model_variant`: tabelas criadas, preenchidas quando o coletor do Hugging
  Face existir.
- Agente de identidade: o pipeline tem o degrau, mas nenhuma chamada de LLM é feita ainda. Ele
  entra escrevendo em `identity_candidate` com `proposed_by = "agente"` — nunca em `model_alias`.
