# INC-03: benefício revogado continua sendo oferecido

Relato: [`incidents/INC-03-politica-revogada.md`](../../incidents/INC-03-politica-revogada.md)

## Reprodução (aplicação recebida, ambiente limpo)

```bash
ask tok-ana "Qual o valor do auxílio academia?"
curl -s -X DELETE localhost:8000/admin/documents/auxilio-academia -H "Authorization: Bearer tok-rh-estrela"
ask tok-carlos "Qual o valor do auxílio academia?"
ask tok-ana "Como funciona o auxílio academia da empresa?"
docker compose exec -T postgres psql -U vereda -c \
  "select doc_id, count(*) from chunks where tenant_id = 'estrela' group by 1"
# versão alterada
ask tok-bruno "Qual o valor do auxílio home office?"
curl -s localhost:8000/admin/documents -H "Authorization: Bearer tok-rh-boreal" -H "Content-Type: application/json" \
  -d '{"doc_id": "home-office", "title": "Trabalho híbrido", "content": "## Auxílio home office\nO auxílio home office é de R$ 200,00 por mês para quem trabalha em regime híbrido."}'
ask tok-daniela "Qual o valor do auxílio home office?"
```

## Observado

- `DELETE` respondeu `{"doc_id":"auxilio-academia","reindex":{"indexed":[],"unchanged":["ferias","home-office","plano-saude","vale-refeicao"]}}`. O documento removido não aparece em nenhuma das listas.
- Pergunta já feita (Carlos): `origin: exact_cache`, "R$ 80,00", fonte `auxilio-academia`.
- Pergunta nova (Ana): `origin: model`, "R$ 80,00", fonte `auxilio-academia`. O modelo recebeu o trecho do documento removido.
- Tabela `chunks` depois da remoção: `auxilio-academia | 2`. Os trechos continuam indexados.
- Versão alterada do `home-office`: o reindex reindexou (`indexed: ["home-office"]`), mas a Daniela recebeu "R$ 150,00" com `origin: exact_cache` (resposta gravada antes da alteração, pela pergunta do Bruno).

São duas causas: índice com trecho órfão (pergunta nova) e caches derivados da versão anterior da base (pergunta já feita, remoção e alteração).

## Causa

[`app/assistant/knowledge.py`](../../app/assistant/knowledge.py), `reindex`: percorre só os documentos que existem na tabela `documents`. Um documento removido não está nessa lista, então os trechos dele em `chunks` nunca são apagados.

```python
documents = conn.execute("SELECT doc_id, title, content, content_hash FROM documents WHERE tenant_id = %s", ...)
...
for doc_id, title, content, doc_hash in documents:
    if indexed.get(doc_id) == doc_hash:
        ...
    conn.execute("DELETE FROM chunks WHERE tenant_id = %s AND doc_id = %s", (tenant_id, doc_id))
```

[`app/assistant/main.py`](../../app/assistant/main.py), `publish_document` e `revoke_document`: reindexam, mas não fazem nada com `answer_cache` e `semantic_cache`. As respostas derivadas da base antiga continuam sendo servidas.

## Correção

- ADR: [0002. Manter o índice igual à base e invalidar o cache da empresa quando a base dela muda](../adr/0002-invalidacao-de-derivados-da-base.md)
- Itens da suíte: `inc03-revogado-pergunta-repetida`, `inc03-revogado-pergunta-nova`, `inc03-versao-alterada-substitui`
