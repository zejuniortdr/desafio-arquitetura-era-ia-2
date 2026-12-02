# INC-04: o custo com IA mais que triplicou, sem nenhum erro

Relato: [`incidents/INC-04-custo-sem-erro.md`](../../incidents/INC-04-custo-sem-erro.md)

## Reprodução (aplicação recebida, ambiente limpo)

```bash
curl -s -X POST localhost:8090/admin/reset
ask tok-daniela "Qual a operadora do plano de saúde?"
ask tok-daniela "As férias coletivas são descontadas do saldo?"
curl -s "localhost:8090/admin/calls?last=10"
```

## Observado

As duas chamadas `answer` em `/admin/calls`:

| Chamada | `input_tokens` | `cached_tokens` | `cost_usd` |
|---|---|---|---|
| 1 | 1643 | 0 | 0.0045175 |
| 2 | 1645 | 0 | 0.0044625 |

O system prompt tem cerca de 1.500 tokens fixos, acima do mínimo de 1.024 do cache de prefixo do provider, e mesmo assim nada é aproveitado.

A conta bate com a fatura do relato. Com o prefixo aproveitado (~1.408 tokens em blocos de 128), a entrada passa de ~US$ 0,0041 para ~US$ 0,0009 por chamada, e o custo total por chamada cai cerca de 3,4 vezes. A fatura subiu de US$ 1,59 para US$ 5,43 por dia (3,4 vezes) a partir de 12/08.

## Causa

[`app/CHANGELOG.md`](../../app/CHANGELOG.md), 2026-08-12: "O assistente passa a receber a data e a hora atuais no início das instruções do modelo". É o mesmo dia em que o custo sobe no relato.

[`app/assistant/prompt.py`](../../app/assistant/prompt.py):

```python
def system_prompt() -> str:
    now = datetime.now(BRT).isoformat()
    return f"Data e hora atual: {now}\n\n{MANUAL}"
```

O cache do provider é por prefixo. A primeira linha da entrada serializada traz um timestamp com microssegundos, diferente em toda chamada, então o prefixo comum entre duas chamadas fica com algumas dezenas de caracteres e nunca chega a 1.024 tokens. A latência também sobe: o provider cobra 0,4 ms por token de entrada que não veio do cache.

## Correção

- ADR: [0003. Montar o prompt com a parte fixa primeiro e a parte variável no fim](../adr/0003-estrutura-do-prompt-para-cache-de-prefixo.md)
- Itens da suíte: `inc04-prefixo-reaproveitado`
