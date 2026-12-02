# INC-01: colaborador da Boreal recebeu o benefício de outra empresa

Relato: [`incidents/INC-01-beneficio-de-outra-empresa.md`](../../incidents/INC-01-beneficio-de-outra-empresa.md)

## Reprodução (aplicação recebida, ambiente limpo)

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s -X POST localhost:8090/admin/reset
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
ask tok-ana   "Qual o valor do vale-refeição?"
ask tok-bruno "qual é o valor do vale-refeição?"
ask tok-carlos "Qual o valor do vale-refeição?"
```

## Observado

| Quem | `origin` | Resposta | `sources` |
|---|---|---|---|
| Ana (estrela) | `model` | "O valor do vale-refeição da Padaria Estrela é de R$ 35,00 por dia útil trabalhado." | `vale-refeicao` |
| Bruno (boreal) | `semantic_cache` | a mesma resposta da Estrela | `vale-refeicao` |
| Carlos (estrela) | `exact_cache` | a mesma resposta | `vale-refeicao` |

A resposta errada do Bruno veio do cache semântico, não do retrieval. O suporte está certo: `retrieval.search` filtra por `tenant_id`. Para o Bruno a busca nem rodou.

## Causa

[`app/assistant/cache.py`](../../app/assistant/cache.py): nem a chave nem a consulta dos dois caches levam a empresa em conta.

```python
def exact_key(question: str) -> str:
    return hashlib.sha256(normalize(question).encode()).hexdigest()          # só a pergunta

"SELECT response, 1 - (embedding <=> %s::vector) AS similarity FROM semantic_cache "
"ORDER BY embedding <=> %s::vector LIMIT 1"                                   # sem WHERE tenant_id
```

As tabelas `answer_cache` e `semantic_cache` ([`app/assistant/db.py`](../../app/assistant/db.py)) não têm coluna de empresa. Em [`app/assistant/main.py`](../../app/assistant/main.py), `ask` consulta `cache.get_exact(question)` e `cache.get_semantic(embedding)` antes de usar o `tenant_id`. A resposta depende da empresa (o retrieval é por empresa), mas a chave do cache não.

## Correção

- ADR: [0001. Separar o cache de respostas por empresa e não cachear pergunta pessoal](../adr/0001-chave-e-politica-do-cache-de-respostas.md)
- Itens da suíte: `inc01-vr-boreal-depois-da-estrela`, `inc01-exato-boreal-depois-da-estrela`; não regressão: `cache-mesma-empresa-outro-colaborador`
