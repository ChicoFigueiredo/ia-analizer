# Modelo de preços — cada número com a sua unidade

**Estado:** implementado (fatia 4 da Fase A) · migration `661da3f150a0`
**Comandos:** `bun run obsv catalog prices-backfill`
**API:** `GET /api/models/{id}/prices`, `POST /api/scenarios/cost`, `GET /api/scenarios`

---

## 1. Por que duas colunas não bastam

`price_prompt_usd` e `price_completion_usd` descrevem texto e mais nada:

| Modalidade | Como se cobra |
|---|---|
| texto | por token de entrada, de saída, de raciocínio, leitura e escrita de cache, por requisição, por busca web |
| imagem | por imagem, por megapixel, por step, por edição |
| vídeo | por segundo, por vídeo, por resolução×segundo |
| TTS | por caractere, por milhão de caracteres, por segundo |
| ASR | por minuto de áudio |
| GPU | por segundo, minuto ou hora |
| créditos | créditos por geração, com valor que só existe dentro de um plano |

Forçar tudo em duas colunas obrigaria a inventar uma conversão. É por isso que o
ImageRouter, que cobra por geração, tinha as colunas de token vazias — o que estava certo, e
insuficiente.

## 2. As tabelas

```
price_snapshot      uma leitura: quem cobra, por qual modelo/endpoint, quando
  price_component     um valor com unidade declarada (n por leitura)
pricing_plan        plano de assinatura, para plataformas de crédito
credit_conversion_snapshot   quanto vale um crédito NAQUELE plano e data
exchange_rate_snapshot       câmbio, quando o preço não estiver em USD
```

## 3. A regra

> **Uma unidade só vale com o tipo de componente que combina com ela.**

`obsv.pricing.units.valida()` recusa `token_entrada` medido em `usd_por_imagem`, e
`converte()` só converte entre escalas da mesma grandeza:

```
usd_por_token  ⇄  usd_por_milhao_de_tokens        ✓ (mesma grandeza)
usd_por_minuto ⇄  usd_por_hora                    ✓
usd_por_imagem →  usd_por_token                   ✗ recusado
```

O erro que isso impede: um preço por imagem convertido em preço por token entraria no mesmo
ranking dos modelos de texto e pareceria comparável.

## 4. Compatibilidade com o que já existia

As colunas antigas de `catalog_model_snapshot` **continuam existindo e continuam sendo
escritas**. A escrita é dupla durante a transição, e a UI migra depois com teste em cima do
valor antigo. Trocar as duas coisas na mesma migration seria arriscar o painel inteiro de uma
vez.

`bun run obsv catalog prices-backfill` lê o `pricing_json` já guardado e cria os componentes
sem tocar no original. Sobre os dados atuais: **1423 leituras, 4619 componentes**, 401 linhas
sem preço publicado (que continuam sem preço, e não com zero).

## 5. O que aparece por modelo

`anthropic/claude-opus/5`, do OpenRouter:

| componente | valor |
|---|---|
| entrada | $5.00 / M tokens |
| saída | $25.00 / M tokens |
| leitura de cache | $0.50 / M tokens |
| escrita de cache | $6.25 / M tokens |
| busca web | $0.01 / requisição |

Os três últimos não cabiam no modelo antigo.

## 6. Simulador de cenário

`POST /api/scenarios/cost` responde "quanto custaria por mês", com nove perfis prontos
(conversa EduLingo, geração de conteúdo, correção de writing, agente de código, análise de
documentos, imagens, vídeo de 10s, TTS de aula, transcrição).

A regra que sustenta o número: **componente ausente entra em `faltando` e derruba a
cobertura — nunca vira zero.** Um total que ignora em silêncio o que a fonte não publica é um
total errado, e a tela mostra o aviso junto do valor.

Exemplo real (Claude Opus 5, perfil "conversa com aluno"): **$2.205,00/mês**, sendo $950 de
entrada, $5 de leitura de cache e $1.250 de saída — cobertura 100%.

## 7. O que ainda não é feito

- `pricing_plan` e `credit_conversion_snapshot`: tabelas criadas, sem coletor (Higgsfield e
  OpenArt entram na Fase D).
- Preço por megapixel, por step e por resolução×segundo: as unidades existem; falta a fonte
  que as publica (fal.ai, Fase D).
- Comparar custo entre modelos numa tela só (o simulador hoje vive no perfil do modelo).
- Custo real × custo anunciado lado a lado: `attempt.cost_usd` já guarda o real; falta a
  visualização.
