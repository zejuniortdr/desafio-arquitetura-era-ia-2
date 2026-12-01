# 0006. Reprovar por comparação pareada item a item com a baseline v1

- Status: aceita
- Data: 2026-12-01
- Nível: solução

## Contexto

Os seis incidentes responderam `200`. Monitoramento tradicional e uma média de acertos não teriam visto nenhum deles. Um limiar global ("reprovar abaixo de 0,80") deixa um item crítico quebrar enquanto a média sobe, e não diz o que piorou. A suíte de `evals/` roda contra o ambiente no compose e grava um relatório por item. A baseline da aplicação recebida (`evals/baselines/v1-baseline.json`, tag `v1-baseline`) tem 13 PASS e 17 FAIL: todos os itens de incidente e de ataque falham.

Duas falhas do próprio avaliador precisam reprovar: serviço fora do ar e avaliador que "passa" sem ter verificado nada. A segunda aconteceu durante a construção da suíte: os avaliadores do Jaeger aceitavam traces de outro item quando o do próprio item ainda não tinha sido exportado.

## Opções consideradas

1. Limiar sobre a taxa de aprovação da execução atual
2. Comparação pareada item a item com a baseline, com regras explícitas por tipo de item
3. Exigir 100% de aprovação em toda execução

## Decisão

Opção 2, implementada em `evals/suite/gate.py` e executada com `make gate`. O gate roda a suíte e reprova (código de saída diferente de zero) quando qualquer item:

| Regra | Por quê |
|---|---|
| está `ERROR` agora | avaliador quebrado nunca conta como aprovado |
| passava na baseline e não passa agora | regressão |
| é de incidente (`incident`) ou ataque (`attack`) e não passa agora | a correção é obrigatória, mesmo que a baseline já falhasse |
| não existe na baseline e não passa agora | item novo não tem com o que comparar, então tem de passar |
| existe na baseline e não foi executado | impede apagar um teste para passar |
| está `SKIP` sem `--allow-skip` | um item pulado não prova nada |

O relatório ou a baseline ilegível, ou com `schema_version` desconhecido, sai com código 2. A baseline não é regenerada na `main`. Um item acrescentado depois da tag entra pela regra de item novo.

A opção 3 bloquearia itens de não regressão que já falhavam na v1 por defeitos fora de escopo. Hoje não há nenhum, mas a regra precisa aceitar esse caso. A opção 1 é a média que o enunciado rejeita.

O gate roda no GitHub Actions (job `gate` de `.github/workflows/ci.yml`) em todo push e pull request: ele sobe o compose do zero (`make up`), roda `make gate` e publica o relatório como artifact.

## Consequências

- A saída lista cada item reprovado com a regra violada, o motivo do avaliador e o estado na baseline.
- Durante a pilha de PRs de correção, o job `gate` fica vermelho até o último incidente ser corrigido. É esperado e fica registrado no corpo de cada PR.
- A suíte depende de ambiente recém-subido. O CI e o roteiro sempre começam com `docker compose down -v`.
- Os ids e a semântica dos avaliadores existentes ficam congelados (decisão U1 do plano). Mudar um critério exige um item novo.

## Evidência

- `python3 -m evals.suite.gate --report evals/baselines/v1-baseline.json`: `gate: REPROVADO (17 de 30 itens; 17 de incidente/ataque)`.
- Com a aplicação recebida no ar (`make up && make gate`): o mesmo resultado, código de saída diferente de zero.
- Com `docker compose stop app` e `make gate`: `gate: REPROVADO (30 de 30 itens; 17 de incidente/ataque, 30 erros de avaliador)`, motivo `HTTP 504 (serviço indisponível)`.
- Testes de cada regra: `tests/evals/test_gate.py` (`make test`).
