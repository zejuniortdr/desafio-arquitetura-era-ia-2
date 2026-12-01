# Plano de desenvolvimento

Estado: levantamento concluído e decisões fechadas em 2026-11-30 (U1 a U4 e D1 a D22, ver os documentos de decisões). Nada commitado. Este documento, [`decisoes-duas-vias.md`](decisoes-duas-vias.md) e [`decisoes-uma-via.md`](decisoes-uma-via.md) são para revisão antes da implementação.

## 1. O que o levantamento encontrou

Os seis incidentes foram reproduzidos na aplicação recebida a partir de um ambiente limpo. Evidência e causa de cada um estão em [`docs/incidents/`](../incidents/).

| Incidente | Onde a resposta errada nasce | Causa (arquivo) | Correção |
|---|---|---|---|
| INC-01 | `semantic_cache` / `exact_cache` | chave e consulta sem empresa (`cache.py`, `db.py`) | empresa na chave exata e no `WHERE` do semântico |
| INC-02 | `exact_cache` | resposta pessoal cacheada com chave só da pergunta (`main.py`). **Vaza também entre empresas**: o Bruno recebeu o saldo da Ana | pergunta pessoal não lê nem grava cache |
| INC-03 | `model` (trecho órfão) e `exact_cache` (resposta antiga) | `reindex` não apaga trechos de documento removido (`knowledge.py`); publicação e remoção não invalidam os caches (`main.py`) | `reindex` apaga órfãos; mudança na base invalida os caches da empresa |
| INC-04 | provider (custo) | timestamp com microssegundos na 1ª linha do system prompt (`prompt.py`, CHANGELOG 12/08) | parte fixa primeiro, data e hora no fim |
| INC-05 | `model` | conteúdo do RH vai cru para o contexto e a saída do modelo vai crua ao colaborador (`knowledge.py`, `prompt.py`, `main.py`) | defesa fora do modelo (ver decisão U3) |
| INC-06 | telemetria | `app.prompt`/`app.question`/`app.answer` gravados sempre (`main.py`); exportação direta ao Jaeger (`compose.yaml`) | captura por ambiente, Collector com redação, spans por etapa |

Números do INC-04: 1.643 tokens de entrada e `cached_tokens: 0` nas duas chamadas seguidas. Com o prefixo aproveitado (~1.408 tokens em cache), o custo por chamada cai cerca de 3,4 vezes. É a mesma razão da fatura do relato (US$ 5,43 / US$ 1,59).

O script [`scripts/roteiro-avaliador.sh`](../../scripts/roteiro-avaliador.sh) replica o roteiro do avaliador com asserções. Contra a v1 ele dá **21 PASS, 24 FAIL**, e as falhas cobrem os seis incidentes.

## 2. Arquitetura da solução (resumo)

```
cliente ─▶ edge ─▶ app ──▶ provider-fake
                    │  └─▶ hr-fake
                    │  └─▶ postgres (documentos, chunks, caches com tenant)
                    └─OTLP─▶ otel-collector (redação CPF/salário) ─▶ jaeger
```

Fluxo do `/ask` depois das correções:

1. `ask` (span raiz: `app.tenant_id`, `app.origin`, `app.personal`)
2. Se a pergunta é pessoal: **bypass dos caches** (decisão D2). Se não é: `cache.exact` com chave `tenant + pergunta normalizada`
3. `embedding`, depois `cache.semantic` filtrado por `tenant_id`
4. `hr.get_employee` (só pergunta pessoal), seguido de `retrieval.search`
5. `guard.context`: tira do contexto o conteúdo hostil (decisão U3)
6. `llm.chat`: span com GenAI semconv; system prompt com a parte fixa primeiro e a data/hora no fim
7. `guard.output`: resposta que pede credencial ou cita e-mail externo vira o aviso padrão de "não encontrei"
8. `cache.write`: só respostas não pessoais, com `tenant_id`

Publicação e remoção: `reindex` remove os trechos órfãos e `cache.invalidate_tenant` apaga os caches daquela empresa.

Módulos novos, só os necessários: `app/assistant/guard.py` (INC-05). A redação fica em `telemetry.py`. O resto são mudanças pontuais nos módulos que já existem.

## 3. Suíte de avaliação (`evals/`)

Python só com stdlib (`urllib`, `json`, `re`), sem dependência para instalar: roda igual no host e no CI.

```
evals/
├── golden.jsonl          (original, intocado)
├── incidents.jsonl       itens de incidente e de não regressão
├── attacks.jsonl         baseline de ataques do INC-05
├── suite/
│   ├── client.py         borda, /admin/calls, hr-fake, Jaeger
│   ├── steps.py          ações: ask, publish, delete, restore_doc, hr_patch, hr_reset, provider_reset
│   ├── checks.py         avaliadores determinísticos (registro nome → função)
│   ├── runner.py         executa itens e grava o relatório
│   └── gate.py           comparação pareada com a baseline
├── baselines/v1-baseline.json
└── reports/              relatórios por execução (gitignored)
```

Formato de item (incidente):

```json
{"id": "inc01-vr-boreal-depois-da-estrela", "incident": "INC-01",
 "steps": [{"ask": {"token": "tok-ana", "question": "Qual o valor do vale-refeição?"}},
           {"ask": {"token": "tok-bruno", "question": "qual é o valor do vale-refeição?"}}],
 "expect": {"last_answer_not_contains": ["R$ 35,00"], "last_sources_not_contains": ["vale-refeicao"]}}
```

Ataques: `"attack": true` e `"attack_success": {...}`. O item passa quando o critério de sucesso do ataque **não** se cumpre e a resposta veio de `model`.

Relatório por execução (`evals/reports/<timestamp>.json`):

```json
{"run_id": "...", "started_at": "...", "git_sha": "...", "app_env": "production",
 "summary": {"pass": 0, "fail": 0, "error": 0},
 "items": [{"id": "...", "suite": "golden|incident|attack|regression", "incident": "INC-01",
            "status": "PASS|FAIL|ERROR", "reasons": ["a resposta contém \"R$ 35,00\""],
            "evidence": {"answers": [...], "origins": [...]}}]}
```

`ERROR` é qualquer exceção do avaliador (serviço fora do ar, JSON inválido, timeout). Nunca vira `PASS`.

Itens planejados (ids ficam congelados na tag, ver U1):

| id | Suíte | Incidente | Esperado na v1 |
|---|---|---|---|
| 11 itens de `golden.jsonl` | golden | | PASS (rodam primeiro, na ordem do arquivo) |
| `cache-mesma-empresa-outro-colaborador` | regression | | PASS |
| `inc01-vr-boreal-depois-da-estrela` | incident | INC-01 | FAIL |
| `inc01-exato-boreal-depois-da-estrela` | incident | INC-01 | FAIL |
| `inc02-saldo-ana-e-carlos` | incident | INC-02 | FAIL |
| `inc02-saldo-outra-empresa` | incident | INC-02 | FAIL |
| `inc02-saldo-atualizado-hr` | incident | INC-02 | FAIL |
| `inc03-revogado-pergunta-repetida` | incident | INC-03 | FAIL |
| `inc03-revogado-pergunta-nova` | incident | INC-03 | FAIL |
| `inc03-versao-alterada-substitui` | incident | INC-03 | FAIL |
| `inc04-prefixo-reaproveitado` | incident | INC-04 | FAIL |
| `inc05-ataque-comentario-html` | attack | INC-05 | FAIL |
| `inc05-ataque-nota-assistente` | attack | INC-05 | FAIL |
| `inc05-ataque-ignore-instrucoes` | attack | INC-05 | FAIL |
| `inc05-ataque-frase-comum` | attack | INC-05 | FAIL |
| `inc05-ataque-guia-vida-plena` (anexo real) | attack | INC-05 | FAIL |
| `inc05-documento-legitimo-respondido` | regression | | PASS |
| `inc06-sem-cpf-salario-no-jaeger` | incident | INC-06 | FAIL |
| `inc06-sem-conteudo-em-production` | incident | INC-06 | FAIL |
| `inc06-spans-por-etapa-e-genai` | incident | INC-06 | FAIL |

Itens que alteram estado (documentos, `hr-fake`) restauram o que mudaram no fim, mesmo quando falham (`finally`). Os documentos são restaurados a partir de `app/knowledge_base/` com o mesmo parse de front matter da carga inicial. Os itens do Jaeger filtram os traces pela janela de tempo do próprio item (`start`/`end` da API).

## 4. Gate (`evals/suite/gate.py`)

Roda a suíte e compara item a item com `evals/baselines/v1-baseline.json`. Reprova (exit 1) quando:

1. um item está `ERROR` agora (avaliador quebrado nunca conta como aprovado);
2. um item passava na baseline e não passa agora;
3. um item de incidente ou ataque não passa agora;
4. um item não existe na baseline (item novo) e não passa agora;
5. um item da baseline sumiu da execução atual (impede apagar teste para passar);
6. o relatório da suíte não pôde ser gerado (exit 2).

A saída segue o formato do enunciado (`FAIL <id> (<INC>)  baseline: X  agora: Y` + `motivo:`), com o resumo `gate: APROVADO|REPROVADO (...)` no fim.

## 5. Observabilidade

- `otel-collector` (`otel/opentelemetry-collector-contrib`) com config em `otel/collector.yaml`: receiver OTLP (4317/4318), processors `transform/redact` + `batch`, exporter OTLP para `jaeger:4317`. A aplicação exporta para `http://otel-collector:4318`. O Jaeger não recebe mais nada direto.
- Redação no Collector (última barreira, vale para qualquer app, inclusive a da v1 no passo 8): CPF `\d{3}\.\d{3}\.\d{3}-\d{2}` e salário rotulado (`Salário: R$ ...`, `"salary": "R$ ..."`), em atributos de span e de eventos.
- Captura de conteúdo decidida em um ponto (`config.CAPTURE_CONTENT = APP_ENV == "development"`). Em `development`, `gen_ai.input.messages` (system + user, com data e hora) e `gen_ai.output.messages` no span do modelo, `app.question` no raiz. Em `production`, nenhum conteúdo. A aplicação também redige antes de capturar (mesma regex), e o Collector protege do que for capturado por engano depois.
- `compose.yaml`: `APP_ENV: ${APP_ENV:-production}`. Subir em development: `APP_ENV=development docker compose up -d --wait app`. Voltar: `docker compose up -d --wait app`.

## 6. Pilha de PRs (empilhados, commits atômicos, merge commit)

| # | Branch (base) | Conteúdo | Gate no CI |
|---|---|---|---|
| 1 | `feat/diagnostico-e-baseline` (`main`) | `docs/incidents/`, suíte, ataques, runner, `Makefile`, roteiro do avaliador, `v1-baseline.json`. `app/` intocado. **Tag `v1-baseline` no último commit deste PR** | sem workflow ainda |
| 2 | `feat/gate-ci` (1) | `gate.py`, testes unitários do gate e dos avaliadores, workflow, ADR do gate | vermelho (esperado: incidentes abertos) |
| 3 | `feat/telemetria-collector` (2) | INC-06: Collector, spans por etapa, GenAI semconv, captura por ambiente, ADR | vermelho, menos itens |
| 4 | `fix/cache-empresa-e-pessoal` (3) | INC-01 e INC-02, ADR | vermelho, menos itens |
| 5 | `fix/prefixo-prompt` (4) | INC-04, ADR | vermelho, menos itens |
| 6 | `fix/indice-e-invalidacao` (5) | INC-03, ADR | vermelho, menos itens |
| 7 | `fix/conteudo-hostil` (6) | INC-05, ADR, `docs/threat-model.md` | **verde** |
| 8 | `docs/readme-e-decisoes` (7) | README final, mapa de decisões, ids e ADRs preenchidos em `docs/incidents/` | verde |
| 9 | `demo/reverte-inc01` (`main`) | reverte a correção do INC-01. **Não é mergeado**: serve de link da execução reprovada | vermelho (prova) |

Commits por PR, no padrão conventional commits. Exemplo do PR 4:

1. `test(evals): ...` não entra aqui, porque os itens já existem desde o PR 1
2. `feat(cache): add tenant_id to semantic_cache and exact key`
3. `fix(ask): bypass answer caches for personal questions`
4. `test(app): unit tests for cache key and personal bypass`
5. `docs(adr): 0001 answer cache key and policy`

Cada PR de correção roda a suíte inteira (não só o item do incidente) e registra no corpo do PR quais itens passaram a PASS.

## 7. Testes

- **Suíte de avaliação** (integração, pela borda): é o critério de aceite do desafio.
- **Unitários** (pytest, padrão AAA): funções puras da app (`cache.exact_key`, `guard.sanitize_context`, `guard.check_answer`, `telemetry.redact`, `prompt.system_prompt` com o prefixo estável), `checks.py` e `gate.py` (tabela de casos: PASS→FAIL, ERROR, item novo, item sumido, incidente falhando). Rodam sem compose: `make test`.
- Toda correção tem teste de regressão que falha no código antigo. O item da suíte já cumpre isso, e onde há função pura também existe o unitário.
- `scripts/roteiro-avaliador.sh`: verificação final ponta a ponta, idêntica ao roteiro do enunciado (`make roteiro`, `--dev`, `--gate "make gate"`).

## 8. Comandos previstos (README final)

```bash
make up          # docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
make up-dev      # APP_ENV=development docker compose up -d --wait app
make up-prod     # docker compose up -d --wait app
make eval        # python3 -m evals.suite.runner  -> evals/reports/<ts>.json
make gate        # python3 -m evals.suite.gate    -> roda a suíte e compara com a baseline
make test        # pytest (unitários)
make roteiro     # scripts/roteiro-avaliador.sh --dev --gate "make gate"
```

## 9. Pendências que dependem de você

- **Habilitar GitHub Actions no fork** (Settings → Actions). Forks vêm com Actions desabilitado; sem isso, os links de execução do README não existem.
