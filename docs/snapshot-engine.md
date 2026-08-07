# Motor de fotografias — o botão ATUALIZAR FOTOGRAFIA

**Estado:** implementado (fatia 3 da Fase A) · migration `ea00576cab6e`
**Comandos:** `bun run snapshot:create` · `snapshot:list` · `snapshot:show` · `snapshot:diff`
**Telas:** `/snapshots`, `/fontes` · **API:** `POST /api/snapshots`, `GET /api/snapshots/…`

---

## 1. O que uma fotografia é

Antes disso, cada `obsv collect` era um evento solto. Não dava para perguntar "o que mudou
desde a semana passada", nem "quais fontes falharam nesta rodada", nem "como estava o preço
deste modelo em julho".

Uma fotografia (`snapshot_run`) agrupa uma passada por **todas** as fontes habilitadas,
carimba tudo o que foi coletado, compara com a fotografia anterior e publica.

```
snapshot_run          a rodada inteira, com estado e contadores
snapshot_source_run   o que aconteceu com CADA fonte dentro dela
snapshot_change       o que mudou em relação à fotografia anterior
```

## 2. Os passos

Na ordem da seção 9.1 da especificação:

1. cria `snapshot_run` (`queued`)
2. **congela** a lista de fontes habilitadas — o que entra na rodada não muda no meio dela
3. dispara os coletores, um por vez
4. registra status individual em `snapshot_source_run`
5. salva o payload bruto com sha256 (já era assim; agora o artefato também sabe a fotografia)
6. valida e normaliza (cada coletor)
7. resolve identidade (aliases e endpoints)
8. calcula o diff contra a anterior
9. publica e fecha a validade da fotografia anterior

## 3. Estados

`queued` → `running` → `completed` | `partial` | `failed` (+ `cancelled`)

| Estado | Quando |
|---|---|
| `completed` | todas as fontes da rodada deram certo |
| `partial` | alguma falhou **ou** foi pulada por falta de credencial |
| `failed` | nenhuma fonte deu certo |

`partial` e `completed` são publicadas — uma fonte que falhou não invalida o que as outras
trouxeram.

## 4. A regra que carrega o subsistema

> **Uma fonte que falha não pode fazer dado anterior desaparecer.**

Três coisas garantem isso:

1. **O coletor não apaga.** Cada coleta insere fotografias novas; nada é sobrescrito.
2. **A falha vira registro, não silêncio.** `snapshot_source_run.error`, mais
   `external_source.last_error` e `last_attempt_at` — enquanto `last_success_at` continua
   apontando para a última coleta que deu certo.
3. **O diff ignora quem não trouxe nada novo.** Só entram no diff as fontes cujo payload veio
   diferente nesta rodada.

### O defeito que a regra 3 evita

Rodando a primeira versão sobre os dados reais, a segunda fotografia acusou **780 remoções**.
Nada tinha sumido: o OpenRouter devolveu o mesmo payload, o coletor (corretamente) não inseriu
linha nenhuma, e o diff — que comparava "o que está carimbado com esta fotografia" contra "o
que estava carimbado com a anterior" — concluiu que o catálogo inteiro havia desaparecido.

Duas correções:

- o estado anterior passou a ser o **vigente até** aquela fotografia, e não o que foi gravado
  nela;
- fonte sem payload novo, que falhou ou que foi pulada **não entra no diff**.

Há um teste com o nome do defeito: `test_fonte_sem_dado_novo_nao_gera_remocao`.

## 5. Bitemporalidade

Quatro perguntas diferentes, quatro campos:

| Campo | Pergunta |
|---|---|
| `observed_at` | quando o observatório viu |
| `source_published_at` | quando a fonte publicou |
| `valid_from` / `valid_to` | desde quando (e até quando) o valor vale |
| `snapshot_id` | em qual fotografia apareceu |

Publicar uma fotografia fecha o `valid_to` das linhas da anterior — sem apagar nenhuma.

## 6. Diff

Detecta hoje:

| Entidade | O que compara |
|---|---|
| modelo | preço de entrada, preço de saída, contexto, modalidade de saída, entrada e saída do catálogo |
| endpoint | preço, quantização, endpoint que apareceu ou sumiu |
| benchmark | valor da métrica, observação nova ou que sumiu |

Severidade: preço subindo mais de 20% e sumiço são **alta**; queda de preço, contexto e
métrica são **média**; entrada nova é **info**.

Endpoints são coletados em lote (25 modelos por padrão), então o diff só compara modelos
presentes nos dois lados: **um modelo que não entrou no lote não sumiu, só não foi olhado.**

## 7. Saúde das fontes

`GET /api/sources` e a tela `/fontes` mostram, por fonte:

| Estado | Significado |
|---|---|
| `ok` | coletada e dentro da cadência |
| `stale` | último sucesso mais velho que `stale_after_seconds` (padrão: 2× a cadência, ou 48h) |
| `com_erro` | última tentativa falhou; o dado antigo continua valendo |
| `needs_auth` | falta a credencial — a fonte **continua listada** |
| `sem_coletor` | conhecida e documentada, coletor ainda não implementado |
| `nunca_coletada` | registrada, nunca rodou |

A lista sai do **registro no código**, não do banco: uma fonte que nunca foi coletada precisa
aparecer assim mesmo. Lista que esconde o que falta parece completa.

**Segredo nunca vai para o browser.** A API devolve o *nome* da variável de ambiente e um
booleano dizendo se ela existe — nunca o valor. Há teste para isso
(`test_saude_nunca_devolve_o_valor_do_segredo`).

## 8. Concorrência

Uma fotografia por vez. SQLite com dois coletores escrevendo em paralelo dá `database is
locked`, e duas fotografias concorrentes tornariam o diff sem sentido. O `POST /api/snapshots`
devolve `em_andamento: true` sem enfileirar uma segunda.

`POST /api/sources/{slug}/collect` usa **o mesmo** pipeline, com a lista de fontes reduzida a
uma — botão manual e coleta individual nunca divergem.

## 9. O que ainda não é feito

- **Scheduler**: a cadência já está declarada por fonte (`cadence_seconds`), mas nada dispara
  sozinho ainda (Fase G).
- **Comparar duas fotografias quaisquer**: hoje o diff é sempre contra a anterior, calculado
  na publicação. `GET /api/snapshots/diff?de=&para=` lê o que foi gravado e recusa
  explicitamente pares que nunca foram comparados, em vez de inventar uma comparação.
- **`as of snapshot` nas telas**: `snapshot_para_data()` existe no backend; as telas ainda
  mostram sempre o estado atual.
