# INC-06: CPF e salário na telemetria

Relato: [`incidents/INC-06-dados-pessoais-na-telemetria.md`](../../incidents/INC-06-dados-pessoais-na-telemetria.md)

## Reprodução (aplicação recebida, ambiente limpo, `APP_ENV=production`)

```bash
ask tok-ana "Quantos dias de férias eu tenho?"
sleep 3
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" \
  | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | sort | uniq -c
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -o "Quantos dias de férias eu tenho" | wc -l
```

## Observado

- A busca encontrou o CPF da Ana (`418.273.905-61`) e o salário dela (`4.850,00`) no Jaeger, com a aplicação em `production`.
- A pergunta aparece no trace (`app.question`).
- Atributos do único span (`ask`): `app.tenant_id`, `app.employee_id`, `app.question`, `app.origin`, `app.semantic_similarity`, `app.prompt`, `app.answer`, `app.total_tokens`. Não há span por etapa (cache, busca, modelo) nem atributos `gen_ai.*`.
- O `compose.yaml` exporta direto para o Jaeger (`OTEL_EXPORTER_OTLP_ENDPOINT: http://jaeger:4318`), sem Collector no meio.

## Causa

[`app/assistant/main.py`](../../app/assistant/main.py), `ask`: grava conteúdo no span sem olhar o ambiente.

```python
span.set_attribute("app.question", question)
...
span.set_attribute("app.prompt", messages[1]["content"])
span.set_attribute("app.answer", answer)
```

`messages[1]["content"]` é a mensagem do usuário montada por [`app/assistant/prompt.py`](../../app/assistant/prompt.py), `employee_block`, que inclui `CPF: ...` e `Salário: ...` do `hr-fake`. `config.APP_ENV` existe, mas só é usado como atributo de resource em [`app/assistant/telemetry.py`](../../app/assistant/telemetry.py). Nada decide a captura pelo ambiente e não há redação no caminho até o backend. Ver também `app/CHANGELOG.md`, 2026-05-15: "Traces enviados ao Jaeger com a pergunta, o prompt e a resposta".

## Correção

- ADR: [0005. Capturar conteúdo só em development e redigir CPF e salário na aplicação e no Collector](../adr/0005-politica-de-telemetria.md)
- Itens da suíte: `inc06-sem-cpf-salario-no-jaeger`, `inc06-sem-conteudo-em-production`, `inc06-spans-por-etapa-e-genai` (`evals/incidents.jsonl`)
