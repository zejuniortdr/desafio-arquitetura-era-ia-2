# 0002. Manter o índice igual à base e invalidar o cache da empresa quando a base dela muda

- Status: aceita
- Data: 2026-12-02
- Nível: solução

## Contexto

[INC-03](../incidents/INC-03.md): a Estrela revogou o documento do auxílio academia, e o assistente continuou respondendo "R$ 80,00" com o documento como fonte. A Boreal publicou uma nova versão do home office, e a Daniela continuou recebendo o valor antigo.

São duas causas, e as duas estão no estado derivado da base de conhecimento:

- **Índice:** `knowledge.reindex` percorria só os documentos que ainda existem. Os trechos de um documento removido ficavam em `chunks`, e o retrieval continuava a entregá-los ao modelo. Por isso a pergunta nova também errava.
- **Cache de respostas:** publicar ou remover não mexia em `answer_cache` nem em `semantic_cache`. Respostas geradas com a base antiga continuavam sendo servidas, tanto depois da remoção quanto depois da alteração.

A [ADR 0001](0001-chave-e-politica-do-cache-de-respostas.md) já separou o cache por empresa (coluna `tenant_id`), e esta decisão usa essa coluna.

## Opções consideradas

1. Índice: `reindex` apaga os trechos de todo documento que saiu da base. Cache: quando a base de uma empresa muda, apagar o cache de respostas dela
2. Índice: apagar os trechos só na rota `DELETE`. Cache: o mesmo da opção 1
3. Cache: versão da base da empresa na chave do cache
4. Cache: apagar só as respostas que citam o documento alterado

## Decisão

Opção 1.

- **Índice.** `reindex` compara a base (`doc_id → hash`) com o índice (`doc_id → hash dos trechos`) numa função pura, `knowledge.plan`, que devolve `changed`, `unchanged` e `removed`. Os documentos em `changed` são reindexados, e os trechos dos documentos em `removed` são apagados. O resumo devolvido pelas rotas ganha o campo `removed`: o contrato só ganha um campo, nada sai. Fazer isso no `reindex`, e não na rota, deixa a operação idempotente e cobre qualquer caminho que remova documento.
- **Cache.** Se `changed` ou `removed` não estiver vazio, `cache.invalidate(tenant_id)` apaga as entradas da empresa nos dois caches (span `cache.invalidate`). Publicar de novo um documento sem mudança não invalida nada.

A opção 3 deixa as entradas velhas no banco até alguém limpá-las. A opção 4 não cobre um documento novo que muda uma resposta antiga: um "não encontrei" que agora tem resposta, ou uma pergunta que passa a ter outra fonte mais específica. Quando a base muda, qualquer resposta derivada dela é suspeita.

## Consequências

- A primeira pergunta de cada tipo depois de uma publicação vai ao modelo. O RH publica poucas vezes por dia, então o custo é recalcular o cache de uma empresa, e as outras empresas não são afetadas.
- Não há janela de inconsistência entre o índice e o cache dentro de uma requisição de publicação: a invalidação roda depois da reindexação, na mesma chamada.
- Uma pergunta que esteja em andamento durante a publicação pode gravar no cache uma resposta montada com a base antiga. A janela é de uma chamada ao modelo. Aceito pelo volume; se virar problema, a correção é gravar no cache junto com a versão da base vista na leitura.

## Evidência

- Itens da suíte: `inc03-revogado-pergunta-repetida`, `inc03-revogado-pergunta-nova`, `inc03-versao-alterada-substitui` (FAIL na baseline, PASS neste PR).
- `tests/app/test_knowledge.py`: `plan` lista os documentos removidos, os novos e os alterados; `apply` invalida o cache da empresa só quando algo mudou. Os testes falham no código anterior.
- A reprodução do INC-03, rodada num ambiente limpo:
  - O `DELETE` responde `"removed": ["auxilio-academia"]`, e `chunks` fica com 0 trechos do documento.
  - Na pergunta repetida (Carlos) e na pergunta nova (Ana), a resposta é "Não encontrei essa informação nos documentos da sua empresa.", sem fontes.
  - Depois da nova versão do `home-office`, a Daniela recebe "R$ 200,00".
