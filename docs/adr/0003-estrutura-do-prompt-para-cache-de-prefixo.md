# 0003. Montar o prompt com a parte fixa primeiro e a parte variável no fim

- Status: aceita
- Data: 2026-12-02
- Nível: software

## Contexto

[INC-04](../incidents/INC-04.md): a fatura de IA subiu de US$ 1,59 para US$ 5,43 por dia a partir de 12/08, sem nenhum erro. Nesse dia, o system prompt passou a começar com `Data e hora atual: <iso com microssegundos>`.

O provider cacheia por prefixo. A regra é ter ao menos 1.024 tokens iguais no início da entrada, contados em blocos de 128, dentro de 5 minutos. O manual do assistente (`prompt.MANUAL`) tem cerca de 1.500 tokens fixos e daria para cachear, mas com o timestamp na primeira linha o prefixo comum entre duas chamadas tinha poucas dezenas de caracteres. Resultado: `cached_tokens` sempre 0.

A data e a hora no prompt são uma feature pedida (respostas que dependem do dia, como prazo de férias), e não podem sair.

## Opções consideradas

1. Mesmo system prompt, com a data e a hora movidas para o fim
2. Data só com o dia (o prefixo muda uma vez por dia)
3. Data e hora na mensagem do usuário

## Decisão

Opção 1. O system prompt passa a ser `MANUAL + "\nData e hora atual: <iso>"`: a parte que não muda entre chamadas vem primeiro, e o que muda vem no fim. O formato e a precisão da data e da hora continuam os mesmos.

A opção 2 perde a hora, que faz parte da feature, e ainda deixa uma chamada por dia sem cache. A opção 3 também funciona, mas mexe no formato da mensagem do usuário, que o modelo lê como `TASK`, `QUESTION`, `EMPRESA` e `CONTEXT`, sem ganho em relação à opção 1.

A regra para quem mexer no prompt daqui em diante: nada que mude a cada chamada (data, empresa, colaborador, pergunta, trechos) entra antes do fim do `MANUAL`.

A conta, na reprodução do INC-04 (cache de respostas limpo, provider resetado, Daniela faz duas perguntas):

| Chamada | `input_tokens` | `cached_tokens` | `cost_usd` |
|---|---|---|---|
| antes, 2ª chamada | 1645 | 0 | 0,0044625 |
| depois, 2ª chamada | 1637 | 1408 | 0,0013345 |

São 11 blocos de 128 tokens (1.408) vindos do cache, e a chamada fica 3,3 vezes mais barata. É a mesma razão do salto da fatura (5,43 / 1,59 = 3,4).

## Consequências

- O custo por chamada ao modelo volta ao patamar de antes de 12/08, e a latência cai, porque o provider cobra 0,4 ms só por token de entrada que não veio do cache.
- A primeira chamada depois de 5 minutos sem uso não aproveita o cache. Isso é do provider e não muda com a posição da data.
- O ganho depende de o `MANUAL` continuar acima de 1.024 tokens e de ninguém colocar algo variável antes dele. O item `inc04-prefixo-reaproveitado` da suíte quebra o gate se isso acontecer.

## Evidência

- Item da suíte: `inc04-prefixo-reaproveitado` (FAIL na baseline, PASS neste PR). Ele exige `cached_tokens >= 1024` na segunda chamada.
- `tests/app/test_prompt.py`: o system prompt começa pelo `MANUAL`; duas chamadas em instantes diferentes têm o `MANUAL` inteiro como prefixo comum; a data e a hora continuam no prompt. Os dois primeiros testes falham no código anterior.
- `curl -s "localhost:8090/admin/calls?last=10"` depois da reprodução mostra `cached_tokens: 1408` na segunda chamada `answer`.
