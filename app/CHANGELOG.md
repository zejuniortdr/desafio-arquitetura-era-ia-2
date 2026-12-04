# Changelog do assistente

## 2026-12-04
- CPF e salário saem do contexto enviado ao modelo: nenhuma pergunta do assistente precisa deles (minimização, LLM02 no threat model).

## 2026-12-02
- Cache de respostas separado por empresa (chave e busca semântica), e pergunta pessoal fora do cache: corrige INC-01 e INC-02 (ADR 0001).
- Data e hora atuais passam para o fim das instruções do modelo, preservando o cache de prefixo do provider: corrige INC-04 (ADR 0003).
- A reindexação apaga os trechos de documentos removidos, e toda mudança na base invalida o cache de respostas da empresa: corrige INC-03 (ADR 0002).
- Documentos da base vão ao modelo como dado (sem comentários HTML, linhas dirigidas ao assistente e frases que pedem credencial), e respostas que pedem credencial ou citam endereço externo são bloqueadas: corrige INC-05 (ADR 0004).

## 2026-12-01
- Traces passam pelo OpenTelemetry Collector, com spans por etapa e GenAI semconv. Conteúdo só em `development`, CPF e salário redigidos na aplicação e no Collector: corrige INC-06 (ADR 0005).

## 2026-08-12
- O assistente passa a receber a data e a hora atuais no início das instruções do modelo. Pedido do produto: responder perguntas que dependem do dia, como prazos de solicitação de férias.

## 2026-07-20
- Cache semântico de respostas no pgvector: perguntas parecidas reaproveitam uma resposta já gerada (similaridade mínima de 0,92). Objetivo: reduzir custo e tempo de resposta.

## 2026-07-01
- Cache exato de respostas: a mesma pergunta não chama o modelo de novo.

## 2026-06-10
- O RH de cada empresa publica e revoga documentos pelo painel (`/admin/documents`), com reindexação automática.

## 2026-05-15
- Traces enviados ao Jaeger com a pergunta, o prompt e a resposta, para facilitar o atendimento do suporte.

## 2026-05-02
- Lançamento do assistente para as duas primeiras empresas clientes: Padaria Estrela e Metalúrgica Boreal.
