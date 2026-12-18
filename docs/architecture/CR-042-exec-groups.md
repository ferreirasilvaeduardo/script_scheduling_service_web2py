# CR-042: grupos de execução encadeados

| Campo | Valor |
|---|---|
| Status | **Encerrado** em 2026-12-18: fases G0 (este documento, decisões D-G6 a D-G8, `3dcbdbe`), G1 (tabelas 21 a 24, `MANAGE_EXEC_GROUPS` e script aditivo, `38eee35`), P4 (script aditivo no DEV do GFPR), G2 (repositórios, decisão D-G10, `48792ae`), G3 (serviço do cadastro, decisão D-G11, `be42e24`), G4 (tela do cadastro, decisão D-G12, `aab8ff8`), G5 (telas da operação, `db629c4`), G6 (avanço no orquestrador, `4ee34d7`) e G7 (caso `CT-41`, decisão D-G9, e manuais) concluídas (§12). Este documento é histórico; o README e o AGENTS descrevem o código |
| Origem | Pedido do responsável pelo produto (18/12/2026): cadastrar grupos de scripts que rodam em sequência (A, depois B, depois C), cada passo no seu ambiente, com a regra do que fazer quando um passo falha, acompanhamento, cancelamento e retomada pela tela web |
| Decisões | D-G1 = A, D-G2 = B, D-G3 = A, D-G4 = A, D-G5 = A, D-G6 = A, D-G7 = A, D-G8 = A, D-G10 = A, D-G11 = A e D-G12 = B (18/12/2026, §1); D-G9 = `CT-41` (G7) |
| Precedência | Enquanto o CR-042 estiver em andamento, o README e o AGENTS descrevem o **código atual**. Cada fase leva a sua parte deste documento para o README e o AGENTS no mesmo commit do código (§12). Ao fim da G7, este documento vira histórico |

## 1. Decisões

| Decisão | Escolha | Resumo |
|---|---|---|
| D-G1 | **A** | Nova exceção na versão 1 do esquema: as quatro tabelas (§3) entram na instalação limpa (24 tabelas) e `SCHEMA_VERSION` continua `1`. Para os bancos v1 já recriados com 20 tabelas há um script aditivo (§10), que só cria os objetos novos e é aplicado com autorização operacional (o GFPR e o 3067 nunca sem pedido explícito) |
| D-G2 | **B** | Quem avança a execução é o ciclo do orquestrador do agente (a cada `orchestrator_interval_s`, 10 s no padrão). Os caminhos que encerram um ticket (finalização, cancelamento de `PENDING` no web, `mark_node_offline`, `finalize_fenced`, recuperação na subida) não mudam. O avanço é idempotente e trava a linha da execução (§6) |
| D-G3 | **A** | Uma execução em andamento por grupo. Disparar ou retomar com uma execução `RUNNING` do mesmo grupo é recusado na tela. O banco garante a regra pelo índice único funcional `CASE WHEN status = 'RUNNING' THEN group_id END` (11gR2) |
| D-G4 | **A** | `MANAGE_EXEC_GROUPS` (19ª funcionalidade, só no `ADMINISTRADOR` no seed) cobre só o cadastro. Disparar e retomar exigem `EXEC_SCRIPT` e `rbac.can_execute` em **todos** os passos, e um passo negado recusa o pedido inteiro. Cancelar exige `CANCEL_TICKET` no ticket do passo atual. As execuções aparecem no mesmo escopo da lista de tickets (§9) |
| D-G5 | **A** | Agendamento de grupos fora do CR-042: o CR-042 entrega disparo manual, acompanhamento, cancelamento e retomada. O agendamento vira um CR próprio, que reaproveita o desdobro (README §7.5) |
| D-G6 | **A** | A retomada refaz do primeiro passo que não terminou com sucesso em diante, inclusive os seguintes que já tinham dado certo, na mesma ordem de um disparo novo, com o snapshot da execução e o `parent_ticket_id` apontando o ticket anterior do passo (§7.2). Escolher o passo na tela fica para depois, se aparecer a necessidade |
| D-G7 | **A** | Passo que não rodou fica `WAITING` ("Não rodou" na tela), sem estado `SKIPPED`. A execução termina `SUCCESS` só com todos os passos em `SUCCESS`, e termina `FAILED` quando um passo `STOP` falha ou quando todos rodaram e algum `CONTINUE` falhou; não há estado de "concluída com falhas". O `CONTINUE` só decide se o encadeamento segue (§4) |
| D-G8 | **A** | Editar e desativar um grupo com execução em andamento é permitido: a execução segue o snapshot do disparo até o fim (e na retomada), e a tela avisa que a mudança vale para a próxima execução. Grupo inativo não é disparado nem retomado (§8.1) |
| D-G10 | **A** | Na retomada, os passos seguintes ao retomado voltam a `WAITING` e **guardam o ticket anterior** ("Não rodou (antes: ticket #N)" na tela). O avanço cria o ticket de um passo com `parent_ticket_id` igual ao `ticket_id` anterior dele, nulo na primeira vez (§6 e §7.2), e todos os passos refeitos ficam ligados ao ticket anterior pela ligação de reexecução (README §5.5) |
| D-G11 | **A** | Os passos do cadastro são editados **um por vez** (fase G3): o `save` grava o cabeçalho do grupo (nome e descrição) ou um único passo, novo ou existente, com script e ambiente escolhidos em etapas como nos agendamentos; toda gravação usa a versão do grupo inteiro (§8.1) |
| D-G12 | **B** | Desativar e reativar o grupo por **uma** rota, `toggle_active` (POST), como nos demais cadastros (`ADMIN_CRUD_PATTERN`), no lugar de `deactivate` e `activate`: o serviço da G3 já alterna a situação, e a versão do grupo cobre o `active`, então uma página antiga não inverte duas vezes (fase G4) |
| D-G9 | *na G7* | Número do caso de homologação. **Proposta:** CT-41 (o CT-40 ficou com os documentos na tela, CR-043 M2), como na D-C7a; a homologação minuciosa H3 a H8 passa a CT-42 a CT-47 (renumeração só do plano) |

Regras de desenho aprovadas com o plano G0 a G7:
* **Cada passo é um ticket comum** do seu ambiente: o claim, a execução, o log, a saída, o cancelamento e a reexecução são os de hoje (README §5 e §8). O grupo só decide quando criar o próximo ticket.
* **Snapshot no disparo:** as respostas de todos os passos são compiladas e validadas no disparo (README §6), e a execução guarda o snapshot de cada passo. O avanço só insere o ticket com o snapshot guardado, sem recompilar.
* **Sem JavaScript novo obrigatório:** as telas funcionam com formulários `POST` e links, no padrão hermético (AGENTS §2.3).

## 2. Fluxo

1. O administrador cadastra o grupo: nome, descrição e a lista ordenada de passos (script, ambiente, regra de falha e respostas fixas).
2. Um usuário com `EXEC_SCRIPT` e `can_execute` em todos os passos dispara o grupo com uma prioridade. Numa transação só, o web cria a execução, os passos da execução com os snapshots e o ticket do passo 1.
3. O ticket do passo 1 roda como qualquer ticket, no agente que atende o ambiente dele.
4. A cada ciclo do orquestrador, um agente qualquer encontra a execução cujo ticket atual terminou, trava a linha e cria o ticket do passo seguinte, ou encerra a execução.
5. O usuário acompanha pela tela da execução, que mostra cada passo, o ticket e o log. Ele pode cancelar (cancela o ticket do passo atual) e, depois de uma falha ou cancelamento, retomar.

## 3. Tabelas (21ª a 24ª, exceção D-G1 na versão 1)

Todas com `id NUMBER(10)` por sequence e trigger `_bi`, as colunas de registro do CR-006 (`created_at`, `created_by`, `updated_at`, `updated_by`, com a CK `_upd`), sem LOB.

### 3.1 `tbsss_exec_groups` (`egr`): o grupo

| Coluna | Tipo | Regra |
|---|---|---|
| `name` | `VARCHAR2(60 CHAR) NOT NULL` | UK `uk_tbsss_egr_name` |
| `description` | `VARCHAR2(400 CHAR)` | opcional |
| `active` | `CHAR(1) DEFAULT 'Y' NOT NULL` | CK `active IN ('Y', 'N')`; grupo inativo não pode ser disparado nem retomado |

### 3.2 `tbsss_exec_group_steps` (`egs`): os passos do cadastro

| Coluna | Tipo | Regra |
|---|---|---|
| `group_id` | `NUMBER(10) NOT NULL` | FK para `tbsss_exec_groups`, `ON DELETE CASCADE` |
| `step_order` | `NUMBER(3) NOT NULL` | CK `step_order >= 1`; UK `uk_tbsss_egs_grp_ord (group_id, step_order)` |
| `script_id` | `NUMBER(10) NOT NULL` | FK para `tbsss_scripts`, com índice |
| `environment` | `VARCHAR2(30 CHAR) NOT NULL` | FK para `tbsss_environments(name)`, com índice |
| `on_failure` | `VARCHAR2(10 CHAR) DEFAULT 'STOP' NOT NULL` | CK `on_failure IN ('STOP', 'CONTINUE')` |
| `params_json` | `VARCHAR2(4000 CHAR)` | respostas fixas, no formato do `params_json` dos agendamentos (README §7.6), inclusive o tratamento dos sigilosos |

O mesmo script pode aparecer em mais de um passo (outro ambiente ou outras respostas). Os passos são numerados de 1 em diante sem buracos; a tela renumera ao remover ou mover.

### 3.3 `tbsss_group_runs` (`grn`): a execução

| Coluna | Tipo | Regra |
|---|---|---|
| `group_id` | `NUMBER(10) NOT NULL` | FK para `tbsss_exec_groups` (sem cascata: grupo com execução não é apagado, só desativado), com índice |
| `status` | `VARCHAR2(15 CHAR) DEFAULT 'RUNNING' NOT NULL` | CK `status IN ('RUNNING', 'SUCCESS', 'FAILED', 'CANCELLED')` |
| `priority` | `NUMBER(1) DEFAULT 2 NOT NULL` | CK `priority BETWEEN 1 AND 4`; vale para todos os tickets da execução |
| `requested_by` | `VARCHAR2(30 CHAR) NOT NULL` | FK para `tbsss_users(login)`; solicitante dos tickets da execução |
| `source_ip` | `VARCHAR2(45 CHAR)` | IP do disparo |
| `current_step` | `NUMBER(3) NOT NULL` | passo em andamento ou o último que rodou |
| `step_count` | `NUMBER(3) NOT NULL` | número de passos do snapshot |
| `started_at` | `DATE DEFAULT SYSDATE NOT NULL` | disparo ou última retomada |
| `finished_at` | `DATE` | preenchida no fim; limpa na retomada |

Índices:
* `ix_tbsss_grn_run`, único e funcional: `CASE WHEN status = 'RUNNING' THEN group_id END` (D-G3). Serve também à varredura do avanço (§6), que filtra pela mesma expressão;
* `ix_tbsss_grn_crt (created_at, id)`, para a lista sem ordenar a tabela inteira, como em `tbsss_tickets`.

### 3.4 `tbsss_group_run_steps` (`grs`): os passos da execução

| Coluna | Tipo | Regra |
|---|---|---|
| `run_id` | `NUMBER(10) NOT NULL` | FK para `tbsss_group_runs`, `ON DELETE CASCADE` |
| `step_order` | `NUMBER(3) NOT NULL` | UK `uk_tbsss_grs_run_ord (run_id, step_order)` |
| `script_id` | `NUMBER(10) NOT NULL` | FK para `tbsss_scripts`, com índice |
| `environment` | `VARCHAR2(30 CHAR) NOT NULL` | FK para `tbsss_environments(name)`, com índice |
| `on_failure` | `VARCHAR2(10 CHAR) NOT NULL` | CK como em `egs` |
| `submitted_params` | `VARCHAR2(4000 CHAR) NOT NULL` | snapshot do passo, no formato de `tbsss_tickets.submitted_params` (README §6), copiado para o ticket na criação |
| `ticket_id` | `NUMBER(10)` | FK para `tbsss_tickets`, `ON DELETE SET NULL`, com índice (o detalhe do ticket acha o grupo por ela); na retomada, aponta o ticket novo |
| `status` | `VARCHAR2(15 CHAR) DEFAULT 'WAITING' NOT NULL` | CK `status IN ('WAITING', 'QUEUED', 'SUCCESS', 'FAILED', 'CANCELLED')` (§4) |

O nome do script e do ambiente aparecem na tela pela FK; o snapshot não é mostrado (tem valores sigilosos, README §6.5).

## 4. Estados (D-G7)

**Passo da execução (`grs.status`):**

| Estado | Significado |
|---|---|
| `WAITING` | Não rodou ("Não rodou" na tela): ainda não chegou a vez, ou a execução parou antes |
| `QUEUED` | O ticket existe e não terminou; a tela mostra o estado do ticket (`PENDING` ou `RUNNING`) |
| `SUCCESS`, `FAILED`, `CANCELLED` | Copiados do ticket quando o avanço vê o ticket terminal |

**Execução (`grn.status`):**

| Transição | Quem | Quando |
|---|---|---|
| criação `RUNNING` | Web (disparo) | ticket do passo 1 criado na mesma transação |
| `RUNNING → RUNNING` (próximo passo) | Agente (avanço) | ticket atual `SUCCESS`, ou `FAILED` com `on_failure = 'CONTINUE'`, e há passo seguinte |
| `RUNNING → SUCCESS` | Agente (avanço) | último passo terminou e todos os passos estão `SUCCESS` |
| `RUNNING → FAILED` | Agente (avanço) | ticket atual `FAILED` com `on_failure = 'STOP'`, ou último passo terminou e algum `CONTINUE` falhou |
| `RUNNING → CANCELLED` | Agente (avanço) | ticket atual `CANCELLED`, qualquer que seja o `on_failure` (cancelar é pedido explícito; vale também para o ticket cancelado pela tela de tickets) |
| `FAILED` ou `CANCELLED → RUNNING` | Web (retomada) | §7.2 |

Um ticket `FAILED` por qualquer motivo (`EXIT_ERROR`, `TIMEOUT`, `NODE_OFFLINE`, `PRECHECK_FAILED`, `SHUTDOWN` etc.) conta como falha do passo. Não há retentativa automática (README §5.1, CR-007 R-18): o passo roda de novo só pela retomada.

## 5. Disparo (web)

* **Rota:** `exec_groups/run` (GET mostra o grupo, os passos e a prioridade; POST dispara), a partir da lista de grupos disponíveis em OPERAÇÃO > Execuções de Grupos.
* **Validação, nesta ordem:**
  1. grupo existente e ativo, com pelo menos um passo;
  2. `EXEC_SCRIPT` e `rbac.can_execute` em cada passo (script, ambiente e homologação, README §4.3); um passo negado recusa tudo, com a mensagem que nomeia o passo e o motivo em linguagem clara;
  3. prioridade pelas mesmas regras do disparo de ticket (README §5.3);
  4. compilação do snapshot de cada passo a partir do `params_json` (README §6, como no desdobro); um erro recusa tudo e nomeia o passo e o campo.
* **Transação única:** `INSERT` da execução (`RUNNING`, `current_step = 1`); `INSERT` dos passos; `INSERT` do ticket do passo 1 (`PENDING`, `requested_by` = quem disparou, prioridade da execução, auditoria `TICKET_CREATE` como no disparo de hoje); `UPDATE` do passo 1 para `QUEUED` com o `ticket_id`; auditoria `GROUP_RUN_CREATE`; um `COMMIT`.
* **Recusa pela D-G3:** a violação do índice único vira a mensagem "Este grupo já está em andamento (execução #N). Acompanhe ou cancele a execução antes de disparar de novo.", sem gravar nada.
* **Agendamento para depois:** fora do CR-042 (D-G5); o ticket do passo 1 nasce para agora.

## 6. Avanço (agente, D-G2)

* **Onde:** novo passo `_group_advance` no `_orchestrator_cycle`, depois do desdobro e antes do claim, suspenso na parada e em modo cercado, como o desdobro. Qualquer agente avança qualquer execução: o avanço não depende dos ambientes que o agente atende.
* **Varredura:** execuções `RUNNING` (pela expressão do índice da D-G3) cujo passo atual tem ticket terminal, em lotes, com orçamento de tempo por ciclo como o desdobro.
* **Uma transação por execução:**
  1. `SELECT ... FOR UPDATE SKIP LOCKED` na linha da execução; se outro agente está com ela, segue para a próxima;
  2. relê o passo atual e o ticket; se a execução não está mais `RUNNING`, ou o ticket não é terminal, ou o passo já não está `QUEUED`, não faz nada (idempotência);
  3. copia o estado do ticket para o passo;
  4. decide pela tabela do §4: cria o ticket do passo seguinte (`PENDING`, snapshot do passo, `requested_by` e prioridade da execução, `parent_ticket_id` igual ao `ticket_id` que o passo já tinha, de uma execução anterior à retomada, ou nulo, D-G10), põe o passo em `QUEUED` e avança `current_step`; ou encerra a execução com `finished_at`;
  5. o ticket criado nasce com `created_by = 'SYSTEM:<agent_id>'` e sem auditoria própria, como os tickets do desdobro (CR-006); no encerramento, a auditoria `GROUP_RUN_FINISH` com o resultado, ator `SYSTEM:<agent_id>`;
  6. um `COMMIT`.
* **Falha:** erro numa execução desfaz só a transação dela, com ERROR no log; o ciclo segue para a próxima e a execução é retomada no ciclo seguinte.
* **Atraso:** entre o fim de um passo e a criação do ticket seguinte passam até `orchestrator_interval_s` (10 s no padrão), mais o tempo até o claim.
* **Banco fora:** nada avança; os tickets em andamento seguem pelas regras de hoje.

## 7. Cancelamento e retomada

### 7.1 Cancelar

* **Rota:** `exec_groups/cancel` (POST), com `CANCEL_TICKET` e o ticket do passo atual visível ao usuário (as regras de cancelamento do README §5.6).
* Cancela o ticket do passo atual pelo fluxo de hoje (`PENDING` vira `CANCELLED` na hora; `RUNNING` recebe `cancel_requested`). A execução vira `CANCELLED` no próximo avanço, quando o ticket fica terminal.
* Auditoria `GROUP_RUN_CANCEL`, na transação do pedido de cancelamento do ticket.

### 7.2 Retomar (D-G6)

* **Rota:** `exec_groups/resume` (POST), para execução `FAILED` ou `CANCELLED` de grupo ativo, com as validações do disparo (§5) sobre os passos que vão rodar. A regra da prioridade vale para a prioridade guardada na execução: execução com prioridade 1 só é retomada por administrador (G5).
* **O que refaz:** do primeiro passo que não está `SUCCESS` em diante, inclusive os seguintes que já estavam `SUCCESS` (um passo pode depender do anterior). Esses passos voltam a `WAITING` e guardam o ticket anterior (D-G10); o primeiro deles ganha ticket novo, com o mesmo snapshot e `parent_ticket_id` igual ao ticket anterior do passo (ligação de reexecução, README §5.5), e os seguintes ganham o deles no avanço, ligados do mesmo jeito.
* **Ticket novo:** `requested_by` e prioridade da execução, `source_ip` de quem retomou e `created_by` igual a quem retomou; a auditoria `TICKET_RERUN` do ticket, como em toda reexecução, leva o solicitante, e a `GROUP_RUN_RESUME`, quem retomou.
* **Mesma linha:** a execução volta a `RUNNING`, com `started_at` novo e `finished_at` limpo; a D-G3 vale na retomada também.
* **Snapshot:** a retomada usa o snapshot da execução, nunca o cadastro atual (D-G8).
* Auditoria `GROUP_RUN_RESUME`, na mesma transação.

## 8. Telas e rotas

### 8.1 Cadastro: ADMINISTRAÇÃO > Grupos de Execução (`admin_exec_groups`, `MANAGE_EXEC_GROUPS`)

* `index`: lista com nome, número de passos, situação e a última execução.
* `form` e `save`: nome, descrição, situação e os passos (script, ambiente homologado, regra de falha, respostas fixas com o mesmo formulário de perguntas dos agendamentos). Versão otimista por hash dos campos, que cobre os passos (`ADMIN_CRUD_PATTERN`).
* `step_up`, `step_down` e `step_remove` (POST): mudam a ordem e renumeram, na mesma versão otimista.
* **Um passo por vez (D-G11):** o formulário do grupo edita só o cabeçalho; cada passo tem o seu formulário em etapas (`step_form/<id>` e `save_step`: script ativo, ambiente ativo e homologado, regra de falha e respostas fixas), que inclui o passo no fim da lista ou altera o escolhido. Resposta sigilosa deixada vazia mantém o valor salvo, se o script não mudou. Na edição, "Trocar script" e "Trocar ambiente" refazem a escolha (`choose=script` ou `choose=environment`, G4).
* `toggle_active` (POST, decisão D-G12): desativa o ativo e reativa o inativo, pela versão do grupo. Grupo com execução nunca é apagado.
* Com execução em andamento (D-G8): a edição e a desativação são permitidas, com o aviso "Este grupo tem uma execução em andamento (#N). A mudança vale para a próxima execução."
* Auditoria `CREATE`, `UPDATE` e `DEACTIVATE`/`ACTIVATE` na entidade `tbsss_exec_groups`, com o diff dos passos; respostas sigilosas como `****` (README §4.4).

### 8.2 Operação: OPERAÇÃO > Execuções de Grupos (`exec_groups`)

* `index`: grupos que o usuário pode disparar (todos os passos com `can_execute`) e as execuções no escopo da lista de tickets, com "passo X de Y", situação, solicitante e datas, em páginas.
* `run`: §5. `view`: o detalhe da execução, com cada passo, o estado, o link para o ticket e o log dele, e os botões Cancelar e Retomar quando cabem. `cancel` e `resume`: §7.
* O detalhe do ticket ganha a linha "Passo X do grupo Y (execução #N)", com link para a execução, quando o ticket é de um grupo.
* Todas as rotas entram na tabela do CT-37.

## 9. RBAC e auditoria

* **`MANAGE_EXEC_GROUPS`:** 19ª funcionalidade; no seed, só no `ADMINISTRADOR`. Sem ela, `403` nas rotas do cadastro.
* **Execuções de Grupos:** o menu aparece com `EXEC_SCRIPT` ou `VIEW_LOGS`, como Tickets. Uma execução é visível se o usuário a disparou (com `EXEC_SCRIPT`) ou se vê, pelo escopo de ambientes (`VIEW_LOGS`, README §4.3.C), os ambientes de todos os passos; fora do escopo, `404`.
* **Ações novas de auditoria:** `GROUP_RUN_CREATE`, `GROUP_RUN_CANCEL`, `GROUP_RUN_RESUME` (web) e `GROUP_RUN_FINISH` (agente), na entidade `tbsss_group_runs`, com o `entity_id` da execução e `detail` como `grupo FECHAMENTO execucao #12: passo 2 de 3 FAILED -> FAILED` (seta ASCII, D-H2a), sem respostas de parâmetros.

## 10. Script aditivo (D-G1) e P4

* **Arquivo:** `docs/sql/04_add_exec_groups_<owner>_<prefixo>.sql` (CR-024), gerado pelo `generate_sql` a partir do mesmo registro do `sql_ident`, para `tbsdev` e `tbsprd`.
* **Conteúdo:** só `CREATE` das sequences, tabelas, constraints, índices e triggers das tabelas 21 a 24, `COMMENT`s, `GRANT`s como no deploy, e `MERGE` da funcionalidade `MANAGE_EXEC_GROUPS` e do vínculo com o `ADMINISTRADOR`. Nada é apagado nem alterado.
* **Reexecução:** cada objeto é criado só se não existe (bloco PL/SQL que ignora `ORA-00955`), e o `MERGE` não duplica; o `99_validate` confere o resultado.
* **P4 (autorização à parte):** aplicar o `04_add` no `tbsdev_` do GFPR e rodar o `99_validate` (0 FALHA). Feita em 18/12/2026 com o DEV parado durante a aplicação (decisão D-P4 = A, script aditivo em vez de recriar o banco): 20 para 24 tabelas, 18 para 19 funcionalidades, 0 FALHA. O 3067 e o PROD recebem as tabelas pelo `01_deploy` na próxima recriação autorizada, ou pelo `04_add` se pedido.

## 11. Fora do escopo

* Agendamento de grupos (D-G5).
* Passos em paralelo, dependência entre passos que não seja a ordem, ou passagem de dados de um passo para outro além das pastas que os scripts já compartilham.
* Retentativa automática de passo.

## 12. Fases e partes do README e do AGENTS

| Fase | Entrega | README / AGENTS no mesmo commit |
|---|---|---|
| G0 (feita) | Este documento e notas de "CR-042 em andamento"; decisões D-G6 a D-G8 | README §10 (nota); AGENTS §4.20; CLAUDE.md, GEMINI.md e PROJECT_CONTEXT.md |
| G1 (feita) | Tabelas 21 a 24 no `sql_ident` e no `ddl_builder`, `MANAGE_EXEC_GROUPS` no seed, `docs/sql` refeito, script aditivo `04_add` | README §4.3 (19 funcionalidades), §9.2, §10 (24 tabelas) e §11.1; AGENTS §4.16 (exceção D-G1); CLAUDE.md e GEMINI.md (contagens) |
| P4 (feita) | `04_add` no DEV do GFPR, com autorização | — |
| G2 (feita) | `RepoExecGroups` e `RepoGroupRuns` no FAKE e no Oracle, auditoria na transação, testes comuns; ações `GROUP_RUN_*` no catálogo da auditoria; decisão D-G10 | README §2.5, §4.4 e §10 |
| G3 (feita) | `admin_exec_groups_service`, passos editados um por vez (D-G11) | README §2.5, §4.4 e §10 |
| G4 (feita) | Tela do cadastro, menu, rotas no CT-37; decisão D-G12 | README §2.4.3 e §4.3.D |
| G5 (feita) | Disparo, lista, detalhe, cancelar, retomar e a linha no detalhe do ticket (`exec_groups_service`, controller `exec_groups`) | README §2.4.3, §4.4 e §5.14 |
| G6 (feita) | Avanço no orquestrador (`scheduler/group_advance.py`, repositório interno `oracle/scheduler_group_runs.py`, `advance_decision` e `finish_detail` no contrato) e testes de ponta a ponta | README §2.5, §4.4, §5.14 e §8.1 |
| G7 (feita) | Caso de homologação `CT-41` (D-G9) com o diagnóstico `esperar.sh`, seção 6.5 do manual do usuário, manuais pelos geradores, runbook e ensaio no DEV; commit depois do ensaio | runbook e manual de casos; README (nota de encerramento); AGENTS §4.20 (fim do CR-042); CLAUDE.md, GEMINI.md e PROJECT_CONTEXT.md |

Toda fase fecha com `make check-all`, `make test-architecture`, `make test-all`, `make test-matrix`, `git diff --check` e o relatório §9 do AGENTS. Commit e push só com autorização, uma fase por vez. A bateria Oracle real (`SSS_TEST_ORACLE=1`) continua sem autorização: o caminho Oracle das fases G2 e G6 é conferido no ensaio do DEV, e o veredito da parte de banco registra "NÃO TESTADO" até a liberação.
