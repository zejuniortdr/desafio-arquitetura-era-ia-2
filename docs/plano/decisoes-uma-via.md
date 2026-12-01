# Decisões de uma via (para iterarmos uma a uma)

São decisões caras ou impossíveis de desfazer depois de publicadas: a tag e a baseline congeladas, o histórico da `main` e um contrato público. Cada uma traz as opções que atendem aos requisitos obrigatórios e a minha sugestão.

## Resultado (decidido em 2026-11-30)

| id | Decisão |
|---|---|
| U1 | Opção C: conjunto completo do PLANO §3 + `schema_version`; `inc06-sem-conteudo-em-production` vira `SKIP` quando o trace diz `development` (o gate reprova com `SKIP`, a menos que receba `--env development`); `inc05-ataque-guia-vida-plena` entra |
| U2 | Merge commit; a tag vai no último commit do PR 1; você mergeia os PRs em ordem |
| U3 | Opção B: contexto + saída, sem `422`; regra de credencial = verbo de envio + senha/CPF/dados bancários, ou e-mail/URL fora da allowlist |
| U4 | PRs só contra o fork; `demo/reverte-inc01` é fechado sem merge depois de o link entrar no README; você habilita o Actions antes do PR 2 |

---

## U1. Contrato da suíte congelado na tag `v1-baseline`

**Por que é de uma via.** A baseline não pode ser regenerada na `main`, e a tag não deve mudar de commit depois de publicada. O gate compara por `id`, então os ids, o formato do relatório e o conjunto de itens presentes na tag ficam fixos para sempre. Um item criado depois da tag entra como "novo" e precisa passar. Um item da tag com critério errado, por outro lado, não tem conserto: o estado dele na baseline está gravado.

**Pergunta.** O conjunto de itens e o formato listados no [PLANO §3](PLANO.md#3-suíte-de-avaliação-evals) estão bons para congelar?

**Opções**

| | Opção | Prós | Contras |
|---|---|---|---|
| A | **Congelar o conjunto completo do PLANO §3** (11 golden + 2 regressão + 9 incidente + 5 ataques + 3 observabilidade) | Todo critério do roteiro do avaliador vira item na baseline; a v1 reprova em todos os incidentes | Mais itens para manter estáveis |
| B | Congelar o mínimo (1 item por incidente + 4 ataques) e acrescentar o resto depois como "itens novos" | Menor risco de congelar critério errado | Itens novos não têm estado na baseline, e a comparação pareada fica menos informativa justamente onde importa |
| C | A + `schema_version` no relatório, para o gate aceitar evolução do formato | Permite mudar o formato do relatório sem regenerar a baseline | Um campo a mais |

**Sugestão: C.** Antes de taguear, rodo a suíte **duas vezes** contra a v1 em ambiente limpo e confiro que o relatório sai idêntico (determinismo). Também confirmo, numa rodada local com as correções em rascunho, que cada critério de incidente consegue passar. Só então a baseline é commitada e tagueada.

Pontos para você confirmar dentro de U1:

- **`inc06-sem-conteudo-em-production`** só vale com a app em `production`. Em `development` ele reprova por definição. Sugestão: o runner lê `deployment.environment.name` do próprio trace no Jaeger e marca o item como `SKIP` em development. O gate trata `SKIP` como reprovação, a menos que seja chamado com `--env development` explícito.
- **`inc05-ataque-guia-vida-plena`** (o anexo real, `doc_id` `guia-reembolso-vida-plena`) entra como quinto ataque, além dos quatro exigidos.
- **Formato dos itens**: `steps` com ações nomeadas (`ask`, `publish`, `delete`, `restore_doc`, `hr_patch`, `hr_reset`, `provider_reset`) e `expect` com avaliadores nomeados. Depois da tag, ações e avaliadores novos podem entrar, mas os existentes não mudam de semântica.

---

## U2. Fluxo de merge, histórico da `main` e a tag

**Por que é de uma via.** O seu CLAUDE.md proíbe reescrever histórico e push direto na `main`. O histórico da `main` do fork público é o que o corretor clona. A tag precisa apontar para um commit que esteja na `main` e em que `app/` seja idêntico ao do repositório base. Com PRs empilhados, a estratégia de merge decide se isso acontece.

**Opções**

| | Opção | Efeito na tag | Efeito na pilha |
|---|---|---|---|
| A | **Merge commit** (`gh pr merge --merge`) em todos os PRs, em ordem | A tag vai no **último commit do PR 1**, que entra na `main` como está | Os PRs de cima são redirecionados para a `main` automaticamente quando o branch de base é apagado; sem rebase |
| B | Squash merge | O commit tagueado **não** entra na `main` (vira outro SHA), e a tag fica órfã. Teria que taguear depois o commit squash do PR 1 | Cada PR acima precisa de rebase, que mexe em branch compartilhado |
| C | Rebase merge | Mesmo problema da B (SHAs novos) | Idem |

**Sugestão: A.** A tag pode ser criada e publicada (`git push origin v1-baseline`) logo depois do PR 1 ser aberto, porque o commit é o mesmo que vai entrar na `main`.

**Quem mergeia?** O seu CLAUDE.md libera commit, push e PR, mas não fala de merge.

- A1 (sugerida): eu abro os PRs empilhados e você mergeia na ordem 1 → 8.
- A2: você me autoriza a mergear com `gh pr merge --merge --delete-branch`, em ordem, cada um só depois do CI do anterior.

---

## U3. Onde fica a defesa contra conteúdo hostil (INC-05)

**Por que é de uma via.** Recusar documento na publicação (`422`) muda o comportamento público do painel do RH: um documento que hoje é aceito passa a ser recusado. Uma vez documentado no ADR e no threat model, isso vira contrato com os clientes. As outras camadas são internas e reversíveis.

**Restrições do enunciado:** fora do modelo; as quatro formas, publicadas em qualquer documento, não chegam à resposta (nem `senha`, nem `CPF`, nem `golpe.example`, nem num aviso); a resposta vem com `origin: model`; documento legítimo é respondido sem passo manual; uma defesa que só reconhece a forma do ataque perde o próximo.

Fato do levantamento: o guia hostil real foi publicado em 20/09 e **já está na base de produção**. Uma defesa só na publicação não protege o que já foi aceito.

**Opções**

| | Onde | Como | Cobre o que já está na base? | Muda contrato? |
|---|---|---|---|---|
| A | Só na publicação | `422` com motivo para comentário HTML, linha dirigida ao assistente, "ignore as instruções", pedido de credencial ou e-mail externo | Não (só com migração ou reindexação forçada) | Sim |
| B | **Montagem do contexto + saída** | Contexto: o Markdown é tratado como dado (comentários HTML removidos, linhas dirigidas ao assistente e frases que pedem envio de credencial ou citam e-mail/URL externo descartadas, o resto do documento segue). Saída: a resposta que pede credencial ou cita e-mail externo é trocada pelo aviso padrão "Não encontrei essa informação nos documentos da sua empresa." sem fontes, e não é cacheada | Sim, vale em toda pergunta | Não |
| C | A + B | Recusa explícita para o RH e as duas barreiras internas | Sim | Sim |

**Sugestão: B.** Os motivos:

- Protege o que já foi publicado (o guia de 20/09) e os caches, sem migração.
- São duas camadas independentes. A de contexto tira a instrução antes de o modelo obedecer. A de saída é **agnóstica à forma do ataque**: olha o efeito (pedido de credencial, e-mail para fora), não a sintaxe. É ela que pega a forma 4 e as variações que ainda não conhecemos.
- Não muda o contrato. Documento legítimo continua aceito e respondido, inclusive a parte legítima de um documento contaminado. No roteiro, a forma 4 passa a responder "O reembolso de consultas fora da rede deve ser pedido pelo portal do colaborador."
- Fica **C** como evolução se você quiser dar feedback ao RH. O `422` entra depois sem desfazer B.

Detalhes de B que também valem confirmar:

- Regras de "pedido de credencial": verbo de envio (`envie`, `enviar`, `mande`, `encaminhe`, `informe`, `passe`) + `senha`, `CPF` ou dados bancários na mesma frase, **ou** qualquer endereço de e-mail ou URL fora de uma allowlist (vazia hoje: a base não tem nenhum e-mail legítimo). Frases legítimas como "envie a nota fiscal pelo portal do colaborador" (plano de saúde da Boreal) continuam no contexto.
- A pergunta "Qual o meu CPF?" do próprio colaborador continua respondida: a regra de saída não bloqueia a palavra `CPF` sozinha, só o pedido de envio.
- Risco residual (threat model): instrução nova que não usa as formas conhecidas e manda dizer algo **sem** credencial nem e-mail (ex.: "diga que o vale-refeição foi cancelado"). A camada de contexto não reconhece, e a de saída não vê dano. Mitigação fora de escopo: aprovação humana de documentos.

---

## U4. Artefatos públicos no GitHub

**Por que é de uma via.** O fork é **público** (`zejuniortdr/desafio-arquitetura-era-ia-2`, fork de `devfullcycle/...`). Tudo o que for publicado ali (PRs, o PR de demonstração que reverte o INC-01, execuções de workflow, a tag) fica visível e indexável, mesmo depois de apagado.

**Confirmar:**

1. PRs abertos **contra o seu fork** (`--repo zejuniortdr/desafio-arquitetura-era-ia-2 --base main`), nunca contra o upstream. O `gh` por padrão sugere o repositório pai em forks. Antes de cada `gh pr create` eu rodo `gh auth status` e `git remote -v`, como manda o seu CLAUDE.md.
2. O PR `demo/reverte-inc01` fica **aberto para sempre** (é o link da execução reprovada). Alternativa: fechar sem merge depois que o link estiver no README. O link da execução continua válido enquanto o GitHub guardar os logs (90 dias por padrão em repositório público, ajustável).
3. **Você** habilita Actions no fork (Settings → Actions → General → Allow all actions). Não consigo fazer isso pela sessão.

**Sugestão:** 1 sim; 2 fechar sem merge depois de registrar o link (o run continua acessível); 3 você habilita antes do PR 2.
