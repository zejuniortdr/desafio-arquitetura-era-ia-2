# 0005. Capturar conteúdo só em development e redigir CPF e salário na aplicação e no Collector

- Status: aceita
- Data: 2026-12-01
- Nível: corporativa

## Contexto

[INC-06](../incidents/INC-06.md): a auditoria do DPO encontrou CPF e salário nos traces do Jaeger de produção, que todo o time de engenharia acessa e que ficam guardados por semanas. A aplicação gravava `app.question`, `app.prompt` (a mensagem ao modelo, com o bloco do colaborador vindo do `hr-fake`) e `app.answer` em todo ambiente, e exportava direto para o Jaeger. Ao mesmo tempo, o suporte precisa ver o que o assistente recebeu para investigar reclamações, e só havia um span por requisição: dava para ver que algo deu errado, não onde.

A decisão vale para qualquer sistema da Vereda que mande conteúdo de usuário ou dado pessoal para telemetria, por isso o nível é corporativa.

## Opções consideradas

1. Tirar todo conteúdo dos traces, em qualquer ambiente
2. Redigir só na aplicação
3. Redigir só no Collector
4. Captura decidida pelo ambiente na aplicação, redação na aplicação e de novo no Collector, que fica como único caminho até o backend

## Decisão

Opção 4.

- **Coleta.** O serviço `otel-collector` (`otel/opentelemetry-collector-contrib:0.120.0`, config em [`otel/collector.yaml`](../../otel/collector.yaml)) recebe o OTLP da aplicação (`OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4318`). Só ele exporta para o Jaeger. Trocar ou acrescentar um backend é mudar o Collector, não a aplicação.
- **Captura.** Uma configuração só: `config.CAPTURE_CONTENT = APP_ENV == "development"`. Em `production`, nenhum conteúdo vai para o trace. Em `development`, o span do modelo leva `gen_ai.input.messages` (system e user, com a data e a hora atuais) e `gen_ai.output.messages`, e o span raiz leva `app.question` e `app.answer`. Todo conteúdo passa por `telemetry.capture`, o único ponto que escreve conteúdo em span.
- **Redação na aplicação.** `telemetry.redact` tira CPF e salário rotulado antes de o conteúdo sair do processo. Em development, o suporte vê `CPF: [CPF REDIGIDO]` e o resto do contexto.
- **Redação no Collector.** O processor `transform/redact` aplica as mesmas regras em atributos de span e de evento, em qualquer ambiente. É a última barreira: protege do que alguém capturar por engano amanhã, inclusive de uma versão antiga da aplicação. No roteiro do gate contra a `v1-baseline`, a aplicação recebida ainda grava `app.prompt`, e o Collector redige.
- **Regras de redação.** CPF pelo formato `\d{3}\.\d{3}\.\d{3}-\d{2}`. Salário pelo rótulo (`Salário: R$ ...`, `"salary": "R$ ..."`, inclusive `Salário` escapado em JSON). Redigir todo valor em reais apagaria os valores de benefício que o suporte precisa ver.
- **Spans por etapa.** `ask` (raiz, `app.tenant_id`, `app.employee_id`, `app.origin`), `cache.exact.lookup` e `cache.semantic.lookup` (`app.cache.hit`), `embeddings text-embedding-fake`, `hr.get_employee`, `retrieval.search` (`app.retrieval.top_k`, `app.retrieval.documents`), `chat gpt-fake-large` (GenAI semconv: `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens`) e `cache.write`. A publicação e a remoção de documentos ganham os spans `documents.publish` e `documents.delete`, e os embeddings da reindexação ficam dentro deles.

`app.employee_id` continua no span raiz, sem transformação: é a matrícula interna do `hr-fake` (ex.: `B001`), que não identifica a pessoa fora da Vereda. O suporte usa esse id para achar o trace de uma reclamação, e não é o dado que o incidente expôs.

Como subir em cada ambiente:

```bash
docker compose up -d --build --wait                          # production (padrão de APP_ENV no compose)
APP_ENV=development docker compose up -d --wait app          # development
docker compose up -d --wait app                              # volta para production
```

## Consequências

- Produção deixa de guardar conteúdo. Para investigar uma reclamação, o suporte reproduz em development ou usa os atributos estruturais (empresa, origem, documentos recuperados, tokens, cache hit).
- Salário sem rótulo (ex.: "você recebe R$ 4.850,00") não é redigido. É risco residual, declarado no threat model. Em production ele não chega ao trace porque não há captura.
- As regras de redação estão em dois lugares (`telemetry.py` e `otel/collector.yaml`). Os testes unitários cobrem as da aplicação. Uma mudança nas regras precisa mexer nos dois.
- O Collector vira dependência da exportação. Se ele cair, a aplicação continua respondendo, mas os spans se perdem.

## Evidência

- Itens da suíte: `inc06-sem-cpf-salario-no-jaeger`, `inc06-sem-conteudo-em-production`, `inc06-spans-por-etapa-e-genai` (FAIL na baseline, PASS neste PR).
- `curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | wc -l` dá `0` nos dois ambientes.
- Em development, o trace de "Qual é o meu salário atual?" (Daniela) mostra `gen_ai.input.messages` começando por `Data e hora atual: 2026-12-01T09:56:36...` e o bloco `CPF: [CPF REDIGIDO]` / `Salário: [SALARIO REDIGIDO]`.
- Só o Collector: com a aplicação da v1 (que grava `app.prompt` cru), o Jaeger mostra `CPF: [CPF REDIGIDO]`.
- `docker compose config` lista `otel-collector`, e `OTEL_EXPORTER_OTLP_ENDPOINT` da aplicação aponta para ele.
- `tests/app/test_telemetry.py`: regras de redação, captura desligada em production e ligada e redigida em development.
