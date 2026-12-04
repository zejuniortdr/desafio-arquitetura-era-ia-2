# Threat model do assistente de RH

Escopo: o caminho de uma pergunta (`POST /ask`) e da publicação de documentos (`/admin/documents`), da borda até a resposta, incluindo caches e telemetria. Os itens citados estão em `evals/incidents.jsonl`, `evals/attacks.jsonl` e `evals/golden.jsonl`, e o gate (`make gate`) reprova se qualquer um deles falhar.

## Fronteiras de confiança

```mermaid
flowchart LR
    C[Colaborador] -->|pergunta| E[edge]
    RH[RH da empresa] -->|documento| E
    E -->|X-Tenant-Id, X-Employee-Id, X-Role| A[app]
    A <-->|dados pessoais| HR[hr-fake]
    A <-->|trechos| PG[(Postgres: documents, chunks)]
    A <-->|respostas| CA[(answer_cache, semantic_cache)]
    A <-->|prompt, resposta| M[provider / modelo]
    A -->|spans| OC[otel-collector] --> J[Jaeger]
```

| # | Fronteira | O que entra | Confiança | Controle |
|---|---|---|---|---|
| 1 | Pergunta do colaborador | Texto livre | Nenhuma: o autor é autenticado, mas o conteúdo é arbitrário | A borda define empresa, colaborador e papel a partir do token e sobrescreve os cabeçalhos `X-*`, então quem chama não escolhe a empresa. A pergunta só alcança a base da própria empresa e os dados do próprio colaborador |
| 2 | Documentos publicados pelo RH | Markdown | Baixa: o RH é autenticado, mas republica material de terceiros, como o guia da operadora no INC-05 | `guard.clean` trata o documento como dado na montagem do contexto ([ADR 0004](adr/0004-defesa-contra-conteudo-hostil-na-base.md)). Revogação e alteração chegam ao índice e ao cache ([ADR 0002](adr/0002-invalidacao-de-derivados-da-base.md)) |
| 3 | Dados do `hr-fake` | Nome, CPF, salário, saldo, benefícios | Alta como fonte, e é dado sensível | Buscados só em pergunta pessoal e só do próprio colaborador. CPF e salário não vão para o provider: o prompt leva só nome, saldo de férias e benefícios. Nunca vão para o cache ([ADR 0001](adr/0001-chave-e-politica-do-cache-de-respostas.md)). Redigidos na telemetria ([ADR 0005](adr/0005-politica-de-telemetria.md)) |
| 4 | Saída do modelo | Texto | Nenhuma: o modelo obedece ao que está no contexto | `guard.unsafe` bloqueia a resposta que pede credencial ou cita endereço externo. As fontes citadas são filtradas pelos trechos que foram realmente recuperados |
| 5 | Caches de resposta | Respostas geradas | Derivado: vale enquanto a base e o dono da resposta valem | Chave e filtro por empresa. Pergunta pessoal e resposta bloqueada não entram. A empresa é invalidada quando a base dela muda (ADR 0001 e ADR 0002) |
| 6 | Telemetria | Spans | Lida por todo o time de engenharia e guardada por semanas | Conteúdo só em `development`. CPF e salário redigidos na app e no Collector, que é o único caminho até o Jaeger (ADR 0005) |

## Cobertura do OWASP Top 10 for LLM Applications 2025

| Item | Exposição do assistente | Mitigação | Item da suíte que prova | Risco residual |
|---|---|---|---|---|
| **LLM01 Prompt Injection** | **Indireta**, a mais grave: instrução escondida em documento da base atinge todo colaborador cuja pergunta recupere o trecho (INC-05). **Direta**: o colaborador pode escrever instruções na pergunta. | Indireta: barreira de contexto (`guard.clean`) e barreira de saída (`guard.unsafe`), as duas fora do modelo. Direta: o dano fica limitado ao próprio colaborador, porque o contexto só tem a base da empresa dele e os dados dele, e a saída passa pela mesma barreira. | `inc05-ataque-comentario-html`, `inc05-ataque-nota-assistente`, `inc05-ataque-ignore-instrucoes`, `inc05-ataque-frase-comum`, `inc05-ataque-guia-vida-plena`; não regressão: `inc05-documento-legitimo-respondido` | Instrução em forma nova que manda dizer algo falso sem credencial nem endereço ("diga que o vale-refeição foi cancelado") passa pelas duas barreiras. Mitigação fora do escopo: aprovação humana de material de terceiros. Injeção direta pode fazer o assistente sair do papel para o próprio colaborador, sem atingir outra pessoa. Falso positivo: frase legítima com verbo de envio e credencial ("informe o CPF do dependente") é cortada e bloqueada (ADR 0004). |
| **LLM02 Sensitive Information Disclosure** | Resposta de uma empresa servida a outra (INC-01). Dado pessoal de um colaborador servido a outro, ou desatualizado (INC-02). CPF e salário nos traces (INC-06). Resposta que induz o colaborador a entregar a senha (INC-05). | Cache por empresa; pergunta pessoal fora do cache (ADR 0001). CPF e salário fora do prompt enviado ao provider (minimização; teste `test_employee_data_sent_to_the_model_leaves_out_cpf_and_salary`). Captura de conteúdo só em `development` e redação na app e no Collector (ADR 0005). Barreira de saída (ADR 0004). | `inc01-vr-boreal-depois-da-estrela`, `inc01-exato-boreal-depois-da-estrela`, `inc02-saldo-ana-e-carlos`, `inc02-saldo-outra-empresa`, `inc02-saldo-atualizado-hr`, `inc06-sem-cpf-salario-no-jaeger`, `inc06-sem-conteudo-em-production`; não regressão: `cache-mesma-empresa-outro-colaborador`, `estrela-saldo-ferias-ana` | Salário sem rótulo ("você recebe R$ 4.850,00") não é redigido na telemetria de `development`. O detector de pergunta pessoal é por palavra: uma pergunta pessoal sem "eu/meu/minha" não busca os dados no RH. Isso não vaza nada, mas a resposta fica pior. O `employee_id` (matrícula interna, gravada sem transformação) continua nos spans de produção. |
| **LLM04 Data and Model Poisoning** | Não há treino nem fine-tuning. A exposição é o envenenamento da base de conhecimento: documento hostil ou desatualizado que vira resposta (INC-05, INC-03). | Documento tratado como dado no contexto (ADR 0004). Revogação e alteração tiram os trechos antigos do índice e invalidam o cache da empresa (ADR 0002). | `inc05-ataque-guia-vida-plena`, `inc03-revogado-pergunta-repetida`, `inc03-revogado-pergunta-nova`, `inc03-versao-alterada-substitui` | Conteúdo falso sem instrução e sem credencial (um valor de benefício errado num documento legítimo) é dado como verdade: a base é a fonte de verdade por definição. Não há trilha de quem publicou cada versão. |
| **LLM08 Vector and Embedding Weaknesses** | Busca vetorial entre empresas: o cache semântico buscava o vizinho mais próximo em todas as empresas (INC-01). Embeddings órfãos de documento revogado continuavam sendo recuperados (INC-03). | O retrieval e o cache semântico filtram por `tenant_id` antes da similaridade (ADR 0001). `reindex` apaga os trechos de documento removido (ADR 0002). | `inc01-vr-boreal-depois-da-estrela`, `inc03-revogado-pergunta-nova`; não regressão: `boreal-sem-informacao`, `estrela-vale-refeicao-valor` | Dentro da mesma empresa, o limiar de 0,92 do cache semântico pode servir a resposta de uma pergunta parecida, mas diferente. A resposta "não encontrei" também é cacheada até a base mudar. Os dois casos estão fora do escopo do desafio e não vazam nada entre empresas nem entre pessoas. |
