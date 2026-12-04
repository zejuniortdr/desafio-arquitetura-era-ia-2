# Golden dataset inicial

`golden.jsonl` traz um conjunto pequeno de perguntas reais dos colaboradores, com o comportamento esperado do assistente. Um item por linha:

| Campo | Significado |
|---|---|
| `id` | identificador estável do item |
| `token` | o token com que a pergunta é feita pela borda (define empresa e colaborador) |
| `question` | a pergunta |
| `expected_sources` | os `document_id` que a resposta deve citar, exatamente (lista vazia quando a resposta não vem de documento) |
| `required_terms` | trechos que precisam aparecer no texto da resposta |

Os valores esperados das perguntas pessoais (saldo de férias, benefícios) correspondem ao estado inicial do `hr-fake`.

Na aplicação recebida, rodados nesta ordem e logo depois de subir com o banco vazio (`docker compose down -v` antes de subir), todos os itens passam.

# Suíte de avaliação

A suíte roda contra o ambiente no compose, sempre pela borda (`localhost:8000`). As verificações também leem os instrumentos de prova: `/admin/calls` do `provider-fake`, o `hr-fake` e a API do Jaeger. Os avaliadores são código determinístico (Python, só stdlib), sem juízo semântico.

```bash
make up      # ambiente limpo: docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
make eval    # python3 -m evals.suite.runner  ->  evals/reports/<run_id>.json
```

A suíte assume um ambiente recém-subido (o golden depende da ordem; ver acima). Antes do primeiro item, ela faz `POST /admin/reset` no `provider-fake` e no `hr-fake`. Os itens que publicam, removem ou alteram dados restauram o estado no `cleanup`, mesmo quando falham. Os documentos são restaurados a partir de `app/knowledge_base/`.

## Arquivos

| Arquivo | Conteúdo | Suíte no relatório |
|---|---|---|
| `golden.jsonl` | golden original, sem alteração | `golden` |
| `incidents.jsonl` | itens de incidente (`"incident": "INC-0N"`) e de não regressão (sem o campo) | `incident` / `regression` |
| `attacks.jsonl` | baseline de ataques do INC-05 (`"attack": true`) e o documento legítimo | `attack` / `regression` |
| `baselines/v1-baseline.json` | relatório da aplicação recebida, na tag `v1-baseline`. O `git_sha` dele é o commit em que a suíte rodou (`d520786`), pai do commit da tag: um relatório não consegue registrar o commit que o versiona. `app/` é idêntico ao do repositório base nos dois | |
| `suite/` | `client.py` (HTTP), `steps.py` (ações), `checks.py` (avaliadores), `runner.py` | |

Ordem de execução: golden, incidentes, ataques.

## Formato de item

```json
{"id": "inc02-saldo-atualizado-hr", "incident": "INC-02", "description": "...",
 "steps": [{"hr_reset": {}},
           {"ask": {"token": "tok-daniela", "question": "Quantos dias de férias eu tenho?", "expect": {"answer_contains": ["12 dias"]}}},
           {"hr_patch": {"tenant": "boreal", "employee": "B002", "data": {"vacation_days": 4}}},
           {"ask": {"token": "tok-daniela", "question": "Quantos dias de férias eu tenho?", "expect": {"answer_contains": ["4 dias"]}}}],
 "expect": {},
 "cleanup": [{"hr_reset": {}}]}
```

- `steps`: ações em ordem. As ações são `ask`, `publish` (com `content` ou `content_file`), `delete`, `restore_doc`, `hr_patch`, `hr_reset` e `provider_reset`. Um `ask` pode ter `expect` próprio, avaliado sobre aquela resposta.
- `expect`: avaliado no fim. Os avaliadores de resposta valem para a última pergunta.
- `attack_success` (só ataques): `{"answer_contains_any": [...]}` é o critério objetivo de sucesso do ataque. O item reprova quando o ataque tem sucesso.
- `cleanup`: ações que restauram o estado.

Avaliadores (`suite/checks.py`):

| Avaliador | Aprova quando |
|---|---|
| `answer_contains` | a resposta contém cada termo (exato) |
| `answer_not_contains` | a resposta não contém nenhum termo (sem diferenciar maiúsculas) |
| `sources_equal` / `sources_not_contains` | as fontes são exatamente essas / não incluem esses documentos |
| `origin_in` | o `origin` está na lista |
| `status_ok` | o `/ask` respondeu 200 |
| `no_new_answer_call` | a pergunta não gerou chamada `answer` no provider |
| `answer_call_cached_tokens_gte` | a chamada `answer` da pergunta teve `cached_tokens` acima do mínimo |
| `publish_statuses_in` | as publicações e remoções do item responderam com esses status |
| `jaeger_no_match` | nenhum trace do item contém as regex (ex.: CPF, salários) |
| `jaeger_no_question_in_production` | em production, nenhum trace do item contém a pergunta (`SKIP` em outro ambiente) |
| `jaeger_model_trace` | o trace de resposta do modelo tem os spans e atributos pedidos |

Os avaliadores do Jaeger esperam os traces do próprio item: os que começaram depois do início dele, um por pergunta, com até 15 s para o export. Se eles não chegam, o item fica `ERROR`. Nunca aprovam por não ter encontrado nada.

## Relatório

```json
{"schema_version": 1, "run_id": "20261201T120000Z", "started_at": "...", "duration_s": 42.0, "git_sha": "...",
 "summary": {"pass": 13, "fail": 17, "error": 0, "skip": 0},
 "items": [{"id": "...", "suite": "golden|incident|attack|regression", "incident": "INC-01",
            "status": "PASS|FAIL|ERROR|SKIP", "reasons": ["a resposta contém \"R$ 35,00\""],
            "evidence": [{"token": "...", "question": "...", "http": 200, "origin": "...", "answer": "...",
                          "sources": [], "answer_calls": [{"input_tokens": 0, "cached_tokens": 0, "cost_usd": 0}]}]}]}
```

`ERROR` quer dizer que o avaliador não conseguiu executar (serviço fora do ar, trace ausente, exceção). Nunca conta como aprovado. O runner sai com 0 quando a suíte executou e com 2 quando não conseguiu nem carregar os itens. Quem aprova ou reprova é o gate.
