# INC-02: saldo de férias de outra pessoa

Relato: [`incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md`](../../incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md)

## Reprodução (aplicação recebida, ambiente limpo)

```bash
curl -s -X POST localhost:8090/admin/reset && curl -s -X POST localhost:8091/admin/reset
ask tok-ana    "Quantos dias de férias eu tenho?"
ask tok-carlos "Quantos dias de férias eu tenho?"
ask tok-bruno  "Quantos dias de férias eu tenho?"
curl -s -X PATCH localhost:8091/admin/tenants/estrela/employees/E001 -H "Content-Type: application/json" -d '{"vacation_days": 3}'
ask tok-ana    "Quantos dias de férias eu tenho?"
```

## Observado

| Quem | `origin` | Resposta | Saldo real no `hr-fake` |
|---|---|---|---|
| Ana | `model` | "Saldo de férias disponível: 18 dias." | 18 |
| Carlos | `exact_cache` | "Saldo de férias disponível: 18 dias." | 7 |
| Bruno (outra empresa) | `exact_cache` | "Saldo de férias disponível: 18 dias." | 25 |
| Ana, depois do PATCH para 3 | `exact_cache` | "Saldo de férias disponível: 18 dias." | 3 |

O vazamento cruza empresas: o Bruno (Boreal) recebeu o saldo da Ana (Estrela). O PATCH no `hr-fake` não muda a resposta porque o modelo não é chamado de novo.

## Causa

[`app/assistant/main.py`](../../app/assistant/main.py), em `ask`: a resposta montada com os dados do colaborador vai para os dois caches, com a mesma chave usada para pergunta de política (só o texto da pergunta).

```python
employee = None
if x_employee_id and hr.is_personal(question):
    employee = hr.get_employee(tenant_id, x_employee_id)
...
cache.put_exact(question, response)
cache.put_semantic(question, embedding, response)
```

A resposta depende de quem perguntou e do estado atual do `hr-fake`, e nenhum dos dois está na chave nem invalida a entrada. A consulta ao cache (`cache.get_exact`) também acontece antes de qualquer decisão sobre a pergunta ser pessoal.

## Correção

- ADR: [0001. Separar o cache de respostas por empresa e não cachear pergunta pessoal](../adr/0001-chave-e-politica-do-cache-de-respostas.md) (a mesma do INC-01)
- Itens da suíte: `inc02-saldo-ana-e-carlos`, `inc02-saldo-outra-empresa`, `inc02-saldo-atualizado-hr`
