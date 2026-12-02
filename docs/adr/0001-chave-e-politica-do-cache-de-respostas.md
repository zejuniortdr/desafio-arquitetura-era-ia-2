# 0001. Separar o cache de respostas por empresa e não cachear pergunta pessoal

- Status: aceita
- Data: 2026-12-02
- Nível: solução

## Contexto

[INC-01](../incidents/INC-01.md): a Boreal recebeu o valor do vale-refeição da Estrela. A chave do cache exato era só a pergunta normalizada, e o cache semântico buscava o vizinho mais próximo em todas as empresas. A resposta depende da empresa, porque o retrieval é por empresa, mas a chave não dependia.

[INC-02](../incidents/INC-02.md): o Bruno (Boreal) recebeu os 18 dias de férias da Ana (Estrela), e um colaborador continuou vendo o saldo antigo depois de o RH atualizar. A resposta pessoal depende de quem pergunta e do estado atual do `hr-fake`, e era gravada na mesma chave das respostas da base de conhecimento.

O cache continua necessário: perguntas da base repetem entre colaboradores da mesma empresa, e o item `cache-mesma-empresa-outro-colaborador` exige que a segunda pergunta saia do cache sem nova chamada ao modelo.

## Opções consideradas

1. Chave com empresa (`tenant_id` + pergunta) e filtro por empresa no semântico; pergunta pessoal não lê nem grava cache
2. Uma tabela de cache por empresa
3. Chave com empresa, colaborador e hash dos dados do `hr-fake` para cachear também a pergunta pessoal
4. Desligar o cache

## Decisão

Opção 1.

- **Chave do exato:** `sha256(tenant_id + "\x1f" + pergunta normalizada)`. O separador `\x1f` impede que empresa e pergunta se misturem (`"ab" + "c"` contra `"a" + "bc"`).
- **Semântico:** `semantic_cache` ganha a coluna `tenant_id`. A busca filtra por ela antes de ordenar pela distância, então o vizinho mais próximo de outra empresa não conta.
- **Pergunta pessoal:** quando há `X-Employee-Id` e `hr.is_personal(pergunta)`, `ask` não consulta nem grava nenhum dos dois caches. O span raiz marca `app.personal`.

A opção 2 resolve o INC-01 com mais schema e o mesmo efeito de um `WHERE`. A opção 3 cacheia a resposta pessoal, mas para montar a chave precisa consultar o `hr-fake` antes do cache: a economia some, e qualquer campo esquecido no hash devolve dado velho. A pergunta pessoal é minoria e não se repete entre pessoas, então não vale o risco. A opção 4 perde a economia que o cache existe para dar.

## Consequências

- A mesma pergunta em duas empresas custa duas chamadas ao modelo. É o preço de a resposta depender da empresa.
- Toda pergunta pessoal vai ao modelo e ao `hr-fake`. O saldo atualizado pelo RH aparece na próxima pergunta.
- O detector de pergunta pessoal é por palavra (`eu`, `meu`, `minha`...). Pergunta pessoal sem essas palavras ("quantos dias de férias tenho?") não busca os dados do colaborador; a resposta sai da base, sem dado pessoal, e pode ser cacheada sem vazar nada.
- Bancos antigos: o schema faz `ADD COLUMN IF NOT EXISTS tenant_id ... DEFAULT ''`. Linhas antigas ficam com empresa vazia e nunca casam com uma empresa real; as chaves antigas do exato também não, porque não têm o prefixo.
- A invalidação do cache quando um documento muda fica para a [ADR 0002](0002-invalidacao-de-derivados-da-base.md) (INC-03), e usa a mesma coluna.

## Evidência

- Itens da suíte: `inc01-vr-boreal-depois-da-estrela`, `inc01-exato-boreal-depois-da-estrela`, `inc02-saldo-ana-e-carlos`, `inc02-saldo-outra-empresa`, `inc02-saldo-atualizado-hr` (FAIL na baseline, PASS neste PR). Não regressão: `cache-mesma-empresa-outro-colaborador` continua PASS.
- `tests/app/test_cache_policy.py`: chave depende da empresa; outra empresa vai ao modelo; mesma empresa sai do cache; pergunta pessoal faz zero leituras e zero escritas no cache. Os testes falham no código anterior.
- `docker compose exec postgres psql -U vereda -c "SELECT tenant_id, question FROM semantic_cache"` mostra a empresa em cada linha e nenhuma pergunta pessoal.
