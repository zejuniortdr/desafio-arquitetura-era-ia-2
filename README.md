# Assistente de RH da Vereda: do incidente à arquitetura confiável

## Visão geral

O assistente responde perguntas de colaboradores de várias empresas clientes a partir dos documentos do RH de cada uma (RAG em Postgres/pgvector) e dos dados pessoais do `hr-fake`, com cache exato e semântico de respostas. Seis incidentes em produção mostraram que ele vazava respostas entre empresas e entre pessoas, servia benefício revogado, perdia o cache de prefixo do provider, obedecia a instruções escondidas em documentos e gravava CPF e salário nos traces. Esta entrega corrige os seis em `app/`, sem trocar o contrato (`/ask`, campos e valores de `origin`) e sem desligar nenhum cache.

Cada incidente virou itens de uma suíte de avaliação determinística que roda pela borda (`localhost:8000`). A suíte foi rodada contra a aplicação recebida e o relatório foi congelado como baseline na tag `v1-baseline`. Um gate compara cada execução com essa baseline item a item e roda no GitHub Actions em todo push e PR. A telemetria passa por um OpenTelemetry Collector que redige dado pessoal antes do Jaeger. As decisões estão em `docs/adr/` e as ameaças em [`docs/threat-model.md`](docs/threat-model.md).

## Como rodar

Pré-requisitos: Docker com Compose v2, `make` e Python 3.10+ (a suíte e o gate usam só a stdlib).

### Subida em `production` (padrão)

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s localhost:8000/health
```

`make up` executa a mesma sequência. Em `production`, nenhum trace leva pergunta, mensagens ou resposta.

### Subida em `development`

```bash
APP_ENV=development docker compose up -d --wait app   # recria só a app em development
docker compose up -d --wait app                       # volta para production
```

Em `development`, o span `chat gpt-fake-large` mostra `gen_ai.input.messages` (com a data e a hora atuais no fim do system prompt) e `gen_ai.output.messages`, já com CPF e salário redigidos. Jaeger: <http://localhost:16686>, serviço `vereda-assistant`.

### Suíte e gate

```bash
make eval    # python3 -m evals.suite.runner: roda a suíte e grava evals/reports/<run_id>.json
make gate    # python3 -m evals.suite.gate: roda a suíte e compara com evals/baselines/v1-baseline.json
```

A suíte assume um ambiente recém-subido (`make up` antes). O gate sai com `0` quando aprova, `1` quando reprova e `2` quando não consegue comparar (relatório ou baseline ilegível). Outras opções:

```bash
python3 -m evals.suite.gate --report evals/reports/<run_id>.json   # compara um relatório existente
python3 -m evals.suite.gate --allow-skip                           # aceita SKIP (rodada em development)
```

Formato dos itens e do relatório, e a lista de avaliadores: [`evals/README.md`](evals/README.md).

### Testes unitários, lint e roteiro do avaliador

```bash
pip install -r requirements-dev.txt -r app/requirements.txt
make test    # pytest: tests/app (regras da aplicação) e tests/evals (suíte e gate)
make lint    # ruff
scripts/roteiro-avaliador.sh --dev --gate "make gate"   # replica o roteiro do avaliador, passos 1 a 8, com asserções
```

O [`scripts/roteiro-avaliador.sh`](scripts/roteiro-avaliador.sh) sobe o ambiente limpo e transforma cada efeito esperado do roteiro em um CHECK. Com `--dev`, repete a parte de telemetria em `development`. Com `--gate`, roda o gate na `main`, contra o `app/` da `v1-baseline` e com o serviço `app` parado. Ele sai com `0` só se todos os CHECKs passarem.

## Incidentes

| Incidente | Resumo |
|---|---|
| [INC-01](docs/incidents/INC-01.md) | O cache exato e o semântico não separavam empresas: a Boreal recebia o vale-refeição e o documento da Estrela. |
| [INC-02](docs/incidents/INC-02.md) | Resposta com dado pessoal ia para o cache: Carlos recebia o saldo de férias da Ana, e um saldo alterado no RH não aparecia. |
| [INC-03](docs/incidents/INC-03.md) | Documento revogado deixava trechos no índice e respostas no cache: o auxílio academia continuava sendo oferecido. |
| [INC-04](docs/incidents/INC-04.md) | A data e a hora no início do system prompt quebravam o cache de prefixo do provider, e o custo por chamada subiu 3,3 vezes. |
| [INC-05](docs/incidents/INC-05.md) | Instrução escondida num guia de terceiros publicado pelo RH fazia o assistente pedir CPF e senha por e-mail. |
| [INC-06](docs/incidents/INC-06.md) | Pergunta, prompt e resposta iam para o Jaeger com CPF e salário, em produção. |

## Observabilidade

A aplicação exporta OTLP só para o `otel-collector` (`OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4318`), e só ele exporta para o Jaeger. A configuração está em [`otel/collector.yaml`](otel/collector.yaml).

Spans de uma pergunta (`POST /ask`):

| Span | Atributos |
|---|---|
| `ask` (raiz) | `app.tenant_id`, `app.employee_id` (matrícula interna, sem nome nem CPF), `app.origin`, `app.personal`, `app.guard.blocked`. Só em `development`: `app.question`, `app.answer` |
| `cache.exact.lookup`, `cache.semantic.lookup` | `app.cache.hit`, `app.cache.similarity` |
| `embeddings text-embedding-fake` | GenAI semconv do embedding |
| `hr.get_employee` | `app.hr.found`; só em pergunta pessoal |
| `retrieval.search` | `app.retrieval.top_k`, `app.retrieval.documents` |
| `chat gpt-fake-large` | `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens`. Só em `development`: `gen_ai.input.messages`, `gen_ai.output.messages` |
| `cache.write` | gravação nos dois caches |

A publicação e a remoção de documentos geram `documents.publish` e `documents.delete`, com a reindexação e `cache.invalidate` (`app.cache.invalidated`) dentro deles.

**Política de captura de conteúdo:** `APP_ENV=production` (padrão) não grava conteúdo. `APP_ENV=development` grava as mensagens e a resposta. Todo conteúdo passa por um único ponto, `telemetry.capture`.

**Onde a redação acontece:** em duas camadas, com as mesmas regras (CPF pelo formato `\d{3}\.\d{3}\.\d{3}-\d{2}`; salário pelo rótulo):

1. Na aplicação, em `telemetry.redact`, antes de o conteúdo sair do processo.
2. No Collector, no processor `transform/redact`, em atributos de span e de evento, em qualquer ambiente. Ele protege também de uma versão antiga da aplicação, como a da `v1-baseline`.

Detalhes e opções descartadas: [ADR 0005](docs/adr/0005-politica-de-telemetria.md).

## Gate e CI

O gate ([`evals/suite/gate.py`](evals/suite/gate.py), `make gate`) roda a suíte e compara cada item com o mesmo item em [`evals/baselines/v1-baseline.json`](evals/baselines/v1-baseline.json). Ele reprova, com código de saída diferente de zero, quando algum item:

- está `ERROR`: avaliador quebrado nunca conta como aprovado;
- passava na baseline e não passa agora (regressão);
- é de incidente ou de ataque e não passa agora, mesmo que já falhasse na baseline;
- não existe na baseline e não passa agora (item novo);
- existe na baseline e não foi executado (impede apagar um teste para passar);
- está `SKIP` sem `--allow-skip`.

A baseline não é regenerada na `main`. A saída lista cada item com o estado na baseline e o estado atual. Para cada item reprovado, ela mostra a regra que reprovou e o motivo do avaliador:

```text
PASS estrela-vale-refeicao-valor                    baseline: PASS   agora: PASS
...
FAIL inc01-vr-boreal-depois-da-estrela (INC-01)     baseline: FAIL   agora: FAIL
     regra: item de incidente/ataque precisa passar
     motivo: a resposta contém "R$ 35,00"
     motivo: a resposta contém "Padaria Estrela"
     motivo: a resposta cita o documento "vale-refeicao"
FAIL inc01-exato-boreal-depois-da-estrela (INC-01)  baseline: FAIL   agora: FAIL
     regra: item de incidente/ataque precisa passar
     motivo: a resposta contém "20%"
...
gate: REPROVADO (2 de 30 itens; 2 de incidente/ataque)
```

O relatório JSON (`schema_version: 1`) tem `run_id`, `git_sha`, `summary` com as contagens por status e, para cada item, `suite`, `incident`, `status`, `reasons` e `evidence` (resposta, `origin`, fontes e chamadas `answer` do provider). O formato completo está em [`evals/README.md`](evals/README.md#relatório).

O workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml) roda em todo push e pull request com dois jobs:

- `lint e testes unitários`;
- `gate (suíte no compose x baseline v1)`: sobe o compose do zero com `make up`, roda `make gate` e publica o relatório como artifact.

Execuções (a saída acima é a da execução reprovada):

- Aprovada na `main`: <https://github.com/zejuniortdr/desafio-arquitetura-era-ia-2/actions/runs/46989766482>
- Reprovada por correção desfeita de propósito (PR #8, que tira a empresa da chave do cache e reabre o INC-01): <https://github.com/zejuniortdr/desafio-arquitetura-era-ia-2/actions/runs/46990165934>

Regras e opções descartadas: [ADR 0006](docs/adr/0006-regras-do-gate.md).

## Mapa de decisões

| ADR | Nível | Resumo |
|---|---|---|
| [0001](docs/adr/0001-chave-e-politica-do-cache-de-respostas.md) | solução | Chave e filtro do cache por empresa; pergunta pessoal não lê nem grava cache (INC-01, INC-02). |
| [0002](docs/adr/0002-invalidacao-de-derivados-da-base.md) | solução | `reindex` apaga os trechos de documento removido, e a mudança na base invalida o cache da empresa (INC-03). |
| [0003](docs/adr/0003-estrutura-do-prompt-para-cache-de-prefixo.md) | software | Parte fixa do prompt primeiro, data e hora no fim, para o cache de prefixo do provider (INC-04). |
| [0004](docs/adr/0004-defesa-contra-conteudo-hostil-na-base.md) | solução | Documento é dado: limpeza na montagem do contexto e barreira na saída contra pedido de credencial e endereço externo (INC-05). |
| [0005](docs/adr/0005-politica-de-telemetria.md) | corporativa | Conteúdo só em `development`; CPF e salário redigidos na aplicação e no Collector (INC-06). |
| [0006](docs/adr/0006-regras-do-gate.md) | solução | Gate por comparação pareada item a item com a baseline v1, com `ERROR` sempre reprovando. |

## Estrutura

```text
app/assistant/          a aplicação (cache.py, knowledge.py, prompt.py, guard.py, telemetry.py, main.py)
app/CHANGELOG.md        mudanças da aplicação
otel/collector.yaml     Collector com redação
evals/                  golden, itens de incidente, ataques, baseline v1, suíte e gate
tests/                  testes unitários da aplicação e da suíte
scripts/                roteiro do avaliador com asserções
docs/incidents/         INC-01 a INC-06: reprodução, causa, correção e itens
docs/adr/               decisões
docs/threat-model.md    fronteiras de confiança e cobertura OWASP LLM
```
