Por favor, realize uma leitura e mapeamento estrutural completo do repositório para assimilar o contexto técnico, de negócio e as convenções inegociáveis de desenvolvimento do projeto.

Siga rigorosamente a ordem de precedência documental:
1. `AGENTS.md` (autoridade máxima de implementação, padrões de código, restrições e checklist).
2. `README.md` (autoridade máxima de negócio, arquitetura, modelo de dados Oracle e algoritmos).
3. `GEMINI.md` / `CLAUDE.md` / `PROJECT_CONTEXT.md` (resumos operacionais e atalhos).

Instruções para a varredura do workspace:
1. Ignore diretórios temporários, logs, caches e dados locais (como .git, __pycache__, logs/, var/, dev/scripts/, .idea, .vscode e pacotes em .bkp/ ou dist/).
2. Analise as camadas em `src/sss/` (platform, core, config, persistence, ui, services, scheduler, web, cli) e seus contratos em `persistence/contracts/`.
3. Mapeie os entry points de execução em `scripts/` e `bin/` (run_web, run_scheduler, sss-ctl, etc.).
4. Identifique as convenções centrais:
   - Sintaxe estrita Python 3.6 (sem frameworks web e sem dependências extras).
   - Persistência exclusiva Oracle 11gR2+ (prefixos físicos tbsdev_/tbsprd_, binds obrigatórios, regras de 30 caracteres via sql_ident).
   - Camada POSIX isolada para processos (start_process, sem shell=True, sem sudo).
   - Frontend hermético (sem CDNs, sem inline scripts/styles, sem Alpine).
5. Mapeie a organização da suíte de testes em `tests/` (unit, integration/oracle, integration/process, functional, architecture) e os alvos de portão no `Makefile` (make lint, make type-check).

Ao concluir a leitura, confirme a assimilação apresentando um resumo executivo cobrindo:
- Topologia dos dois processos principais (Web vs. Agente Scheduler).
- Estrutura de camadas e fluxo de claim/desdobro de tickets.
- Confirmação das regras de entrega e formato obrigatório de relatório final (§9 do AGENTS.md).


Analyzed AGENTS.md:L150-559
Analyzed README.md:L1-800
Analyzed PROJECT_CONTEXT.md:L1-308
Analyzed Makefile:L1-255
Ran map source, scripts, bin and tests
Analyzed AGENTS.md:L150-559
Analyzed CLAUDE.md:L1-29
Analyzed .flake8:L1-199
Analyzed pyproject.toml:L1-134
Ran list README.md section headings
Analyzed AGENTS.md:L150-559
Analyzed README.md:L1375-1615
Analyzed README.md:L1650-2025
Analyzed README.md:L3045-3100
Ran inspect persistence contract classes and methods
Analyzed README.md:L1967-2136
Analyzed run_web.py:L1-15
Analyzed run_scheduler.py:L1-15
Analyzed scheduler_loop.py:L1-120
Analyzed sql_ident.py:L1-120

Leitura e mapeamento estrutural completos concluídos, respeitando estritamente a precedência documental: [AGENTS.md](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/AGENTS.md) (autoridade de codificação, restrições e entrega) → [README.md](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/README.md) (autoridade de negócio, modelo de dados e algoritmos) → [GEMINI.md](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/GEMINI.md), [CLAUDE.md](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/CLAUDE.md) e [PROJECT_CONTEXT.md](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/PROJECT_CONTEXT.md) (resumos operacionais).

---

### 1. Topologia dos Dois Processos Principais e Entry Points

O SSS opera com **dois processos totalmente separados**, coordenados exclusivamente via banco Oracle (sem comunicação direta nem sinalização de SO pelo nó web):

| Processo | Launcher (`bin/`) | Invólucro (`scripts/`) | Implementação (`src/sss/cli/`) | Responsabilidade e Restrições |
|---|---|---|---|---|
| **Web** (`web0001`, 1..N nós) | [sss-web.sh](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/bin/sss-web.sh) | [run_web.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/scripts/run_web.py) | [run_web.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/cli/run_web.py) | Servidor WSGI próprio (`wsgiref` com limite de threads), UI, autenticação, sessão em cookie assinado, RBAC, criação/cancelamento de tickets, cadastros, saídas/entradas e Pasta de Arquivos (CR-037). Nunca instancia o scheduler nem sinaliza processos. |
| **Agente / Scheduler** (`agente0001`…`0005`) | [sss-scheduler.sh](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/bin/sss-scheduler.sh) | [run_scheduler.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/scripts/run_scheduler.py) | [run_scheduler.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/cli/run_scheduler.py) | **Single-threaded** (`threading.active_count() == 1` validado antes do 1º spawn, seguro para `preexec_fn`). Executa desdobro de agendamentos, claim, spawn de scripts com a conta do agente, heartbeat, coleta de log (`CLOB`), empacotamento de saída (`BLOB`), entrega de entrada, *fencing* e detecção de `NODE_OFFLINE`. |

* **Demais entry points em `scripts/`** (invólucros fixos que injetam `src/` no `sys.path` e chamam `sss.cli.<nome>.main()`, validados por [test_entry_points.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/tests/architecture/test_entry_points.py)): [init_db.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/scripts/init_db.py), [generate_sql.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/scripts/generate_sql.py), [check_env.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/scripts/check_env.py), [health.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/scripts/health.py) e [probe_driver.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/scripts/probe_driver.py).
* **Scripts operacionais em `bin/`:** [sss-ctl.sh](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/bin/sss-ctl.sh) (`status`/`stop`/`start`/`restart`/`cron`), [sss-keepalive.sh](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/bin/sss-keepalive.sh) (permanência via `crontab` sem root), [sss-stop.sh](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/bin/sss-stop.sh) (cria `.stop` `0600`), [sss-update.sh](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/bin/sss-update.sh) (atualização preservando `instance/<nome>/`, `var/` e `scripts_ambiente/`) e, somente em DEV, [start_local.sh](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/bin/start_local.sh) / [stop_local.sh](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/bin/stop_local.sh).
* **Configuração e segredos:** obrigatória seleção por `--name <nome>` ou `--config` (sem config padrão, CR-029); `[oracle]` compartilhado em `instance/common.ini`, processo em `instance/<nome>/config.ini` e segredos em `instance/secrets.cfg` (`0600`, um por servidor, lido por papel `web`/`agent`).

---

### 2. Estrutura de Camadas (`src/sss/`) e Contratos de Persistência

Hierarquia unidirecional validada por AST em [test_layers.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/tests/architecture/test_layers.py) (imports sempre qualificados `from sss.<camada> import ...`):

```text
platform < core < config < persistence < ui < services < web
                                 ▲
                             scheduler (sem ui, services nem web)
                                 ▲
                                cli (no topo)
```

* **`platform/`:** [os_platform/posix.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/platform/os_platform/posix.py), [os_platform/ticket_files.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/platform/os_platform/ticket_files.py) (`pack`, `clean-output`, `put-input`, `list-input` em processo `sys.executable -I`), [path_guard.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/platform/path_guard.py) e [files_area.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/platform/files_area.py) (CR-037). Somente POSIX e biblioteca padrão.
* **`core/`:** regras puras sem I/O — [sql_ident.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/core/sql_ident.py), [cron_parser.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/core/cron_parser.py), [recurrence.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/core/recurrence.py), [params_compiler.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/core/params_compiler.py), [masking.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/core/masking.py), [rbac.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/core/rbac.py), [security.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/core/security.py) (PBKDF2-HMAC-SHA256, 200k iterações).
* **`config/`:** [sss_config.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/config/sss_config.py), [app_context.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/config/app_context.py), [log_paths.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/config/log_paths.py), [sss_logging.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/config/sss_logging.py).
* **`persistence/`:** [db_conn.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/persistence/db_conn.py) (única porta ao driver Oracle), [ddl_builder.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/persistence/ddl_builder.py), [repo_errors.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/persistence/repo_errors.py), [repo_factory.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/persistence/repo_factory.py) e:
  * **8 contratos abstratos** em `persistence/contracts/`: [`RepoAgents`](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/persistence/contracts/repo_agents.py), [`RepoAudit`](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/persistence/contracts/repo_audit.py), [`RepoCatalog`](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/persistence/contracts/repo_catalog.py), [`RepoInputs`](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/persistence/contracts/repo_inputs.py), [`RepoRbac`](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/persistence/contracts/repo_rbac.py), [`RepoSchedules`](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/persistence/contracts/repo_schedules.py), [`RepoTickets`](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/persistence/contracts/repo_tickets.py) e [`RepoUsers`](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/persistence/contracts/repo_users.py) — com paridade semântica entre `persistence/oracle/` e `persistence/fake/` (FAKE usado só em testes, fora do pacote).
  * **Repositórios batch internos** (somente Oracle, sem FAKE): `scheduler_queue.py`, `scheduler_schedules.py`, `scheduler_log.py`, `scheduler_output.py`, `scheduler_input.py` e `health.py`.
* **`ui/`:** [ui_helpers.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/ui/ui_helpers.py) (catálogo de mensagens em 2 partes e mascaramento de atores) e [ui_menu.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/ui/ui_menu.py).
* **`services/`:** 15 módulos de regra de negócio das telas (`ticket_service`, `schedules_service`, `auth_service`, `admin_*_service`, `files_service`, `input_browse_service`, `output_browse_service`, `audit_service`, `agents_service`, `permissions_service`, `admin_crud`).
* **`scheduler/`:** [scheduler_loop.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/scheduler/scheduler_loop.py), [schedule_expansion.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/scheduler/schedule_expansion.py), [executor.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/scheduler/executor.py), [env_builder.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/scheduler/env_builder.py), [log_pump.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/scheduler/log_pump.py), [output_phase.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/scheduler/output_phase.py), [input_phase.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/scheduler/input_phase.py).
* **`web/`:** `framework/` (12 módulos do núcleo web próprio), `app/` (`bootstrap`, `context`, `errors`, `security`), 14 `controllers/`, `templates/` e `static/` (Bootstrap 5.3.8, fontes Montserrat e JS/CSS locais).
* **`cli/`:** 7 comandos + `migrations/` (pronta para `m0002_*`).

---

### 3. Fluxo de Desdobro de Agendamentos e Claim/Execução de Tickets

O laço principal em [`Agent`](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/scheduler/scheduler_loop.py#L116) é **single-threaded**, orientado a prazos de `time.monotonic()` sem `sleep`/`wait()` bloqueante dentro das operações (única exceção aceita: `stop_ticket` para "talvez iniciado", até `kill_grace_s = 5 s`), com checagem de *fence* a cada iteração e após cada chamada ao banco, e orçamento máximo de `heartbeat_interval_s / 2` para desdobro, claim e log pump.

#### A. Ciclo 1 — Desdobro de Agendamentos ([schedule_expansion.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/scheduler/schedule_expansion.py))
1. **Leitura paginada** de regras vencidas (`active = 'Y' AND next_run_at <= SYSDATE`) por `ix_tbsss_sch_next` com `ROWNUM <= :batch_size`.
2. **Lock não bloqueante** por regra: `SELECT id ... FOR UPDATE SKIP LOCKED` (regras travadas por outro agente são puladas).
3. **Na mesma transação** (ordem de locks: `schedules` → `tickets`):
   * Revalida `rbac.can_execute` do `user_id` (falha pausa a regra com `rbac.pause_reason_for`, auditado como `SCHEDULE_PAUSE`; prioridade 1 sem admin é rebaixada para 2).
   * Avalia recorrência e *misfire* (`recurrence.evaluate_trigger`, `RUN_ONCE`/`SKIP`, conclusão e `cron_error`).
   * Verifica sobreposição em `last_ticket_id` (`PENDING`/`RUNNING` → avanço sem ticket + `SKIP_OVERLAP` ou `SKIP_OVERLAP_PRESO`).
   * Compila e valida o snapshot v7 a partir de `params_json`.
   * **Reserva otimista** (`WHERE id = :id AND active = 'Y' AND next_run_at = :old_date` com bind `DATE` sem microssegundos), checa `rowcount = 1`, insere ticket (`PENDING`, `scheduled_at` = ocorrência) e `ticket_answer` (índice único `ix_tbsss_tck_occur` previne duplicatas). `COMMIT` único por regra.

#### B. Ciclo 2 — Seleção, Claim em 3 Passos e Execução ([scheduler_loop.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/scheduler/scheduler_loop.py) + [executor.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/scheduler/executor.py))
1. **Seleção de candidatos (CR-013):** verifica `execucoes_locais < max_parallel_jobs` e espaço livre em `log_dir`/`output_dir`. Executa 3 leituras curtas usando `ix_tbsss_tck_queue (status, environment, priority, GREATEST(scheduled_at, created_at), id, script_id)`: catálogo de scripts e tetos → `RUNNING` por `(script_id, environment)` → janela `UNION ALL` por ambiente × prioridade (1..4) com `ROWNUM <= :batch_size` e ordenação final por prioridade efetiva (com envelhecimento `queue_aging_min`).
2. **Claim em 3 passos (uma transação, ordem de locks `scripts` → `tickets`):**
   1. `SELECT id, max_parallel_env FROM scripts WHERE id = :script_id FOR UPDATE WAIT 5` (timeout de lock → `ROLLBACK` + WARN sem stack trace).
   2. `SELECT COUNT(*)` de `RUNNING` para `(script_id, environment)` — se `>= max_parallel_env`, `ROLLBACK` e próximo candidato.
   3. `UPDATE tickets SET status = 'RUNNING', agent_id = :agent_id, started_at = SYSDATE, heartbeat_at = SYSDATE, log_output = EMPTY_CLOB(), log_offset_chars = 0, updated_at = SYSDATE, updated_by = :actor WHERE id = :ticket_id AND status = 'PENDING' AND cancel_requested = 'N' RETURNING started_at INTO :started_at`. Checa `rowcount = 1` → `COMMIT` **antes** do spawn e insere no mapa local.
3. **Pré-validação, Spawn e Registro de PID:**
   * Valida snapshot v5/v6/v7, `path_guard` (caminho absoluto ou relativo a `script_base_dir`, fora de pastas de sistema/SSS/aplicação), ordem de interpretador (CR-027: digitado → `#!` → cadastro `python`↔`python3`/`sh`/`bash`), script/ambiente ativos e `rbac.can_execute` do solicitante. Relê `cancel_requested`.
   * Cria diretórios (`work_dir/ticket_<id>/exec`, `output_dir`, `input_dir`, `script_work_dir`, `files_dir`) e abre `ticket_<id>.log.parcial`.
   * Grava marcador `.sss_spawn` (`0600` atômico) → `os_platform.start_process` (`Popen`, `shell=False`, `start_new_session=True`, `close_fds=True`, `stdin=DEVNULL`, `stdout=log_fd`, `stderr=STDOUT`, `env` limpo de `env_builder`, `preexec_fn=_child_limits`).
   * Renomeia log para `ticket_<id>_<PID>.log`, grava `.sss_proc` **antes** do banco e executa `UPDATE` de `process_id`, `process_start`, `script_path`, `interpreter_used`.
4. **Acompanhamento, HA e Finalização:**
   * **Heartbeat** (a cada 10 s, fixo): renova `heartbeat_at` dos tickets e de `agents`; mede `last_hb_ok` no **início** da transação; trava de salto de relógio (`> 30 s`).
   * **Log pump:** `DBMS_LOB.WRITEAPPEND` idempotente em blocos de até 8.000 chars com conferência atômica de `log_offset_chars` e mascaramento por ticket (`masking.Masker`).
   * **Self-fencing (`fence_timeout_s = 90 s`):** se `now_monotonic - last_hb_ok > fence_timeout_s`, encerra todos os grupos via máquina de estados (`SIGTERM` → `kill_grace_s = 5 s` → `SIGKILL`), suspende claims e grava `CRITICAL FENCED`. Invariantes I1–I4 limitam `call_timeout_ms <= 40.000`.
   * **`NODE_OFFLINE` (`node_offline_timeout_s = 180 s`):** outro agente saudável marca tickets de outros agentes com `heartbeat_at` vencido via `FOR UPDATE SKIP LOCKED` + `executemany`.
   * **Finalização:** encerra grupo (inclusive netos) → empacota saída (`output_phase` etapa 1, ainda ocupando vaga) → flush final do log → grava `.sss_result` → `UPDATE` condicional de finalização (`rowcount` checado; falha de banco vira finalização pendente) → grava saída em fatias de 1 MiB (`output_phase` etapa 2, fora do mapa) → limpa `work_dir/ticket_<id>/`.

---

### 4. Convenções Centrais, Suíte de Testes e Portões de Qualidade

* **Python 3.6.0+ estrito:** sintaxe 3.6.0 (proibidos `dataclasses`, `:=`, `/`, f-string `=`, generics nativos, `X | Y`, `from __future__ import annotations`, módulos removidos no 3.13); proibido `pip install` ou frameworks web; driver Oracle (`python-oracledb`/`cx_Oracle`, sem `cryptography`) importado só em [db_conn.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/persistence/db_conn.py) e [probe_driver.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/cli/probe_driver.py).
* **Oracle 11gR2+:** SQL apenas em `src/sss/persistence/oracle/`, `init_db.py` e `ddl_builder.py` (exceto sondagem e consultas fixas de `db_conn`); binds `:param`; nomes físicos só via `sql_ident` (≤ 30 chars; prefixo fixo `tbsdev_`/`tbsprd_`; nome lógico `tbsss_` em `RepoViolation.constraint`); paginação `ROWNUM`; `SCHEMA_VERSION = 1` congelada (próxima mudança exige `SCHEMA_VERSION = 2` + `m0002_*`); SQL gerado em `docs/sql/` 100% ASCII (`UNISTR`).
* **Frontend hermético:** sem CDN, sem URL externa, sem `<script>`/`style=`/evento inline, sem `innerHTML`, sem Alpine.js; componentes `data-component` registrados via `SSS.component`, eventos por delegação (`data-action`), texto via `textContent` e templates `<template>`; CSRF obrigatório em todo `POST`.
* **Idioma (CR-016):** nomes técnicos novos em inglês; telas, mensagens, logs legíveis, comentários e docstrings em português.
* **Suíte de testes (`unittest`, `pytest` proibido):**
  * `tests/unit/<camada>/` (`make test-unit`) — sem banco/rede (FAKE/mocks).
  * `tests/integration/oracle/` (`make test-oracle` com `SSS_TEST_ORACLE=1`, exigindo DEV parado) e `tests/integration/process/` (`make test-integration`).
  * `tests/functional/` (`make test-functional`) — aplicação montada e servidor real.
  * `tests/architecture/` (`make test-architecture`) — 12 suítes estáticas (compatibilidade 3.6, SQL 11g, camadas, entrypoints, componentes frontend, contraste WCAG AA, catraca de dívida, Makefile, `DEPLOYMENT.md`, layout do pacote).
  * `make test-matrix` — valida em Python 3.6.0, 3.6.8, 3.6.15 e 3.13.2.
* **Portões no [Makefile](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/Makefile):** `make check-all` = `make lint` (`flake8`, 99 colunas, [.flake8](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/.flake8)) + `make type-check` (`mypy --strict` em `src/sss`, [pyproject.toml](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/pyproject.toml)), ambos com zero achados e catraca de dívida apenas decrescente ([test_quality_debt.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/tests/architecture/test_quality_debt.py)).

---

### 5. Confirmação das Regras de Entrega

Confirmadas todas as regras operacionais de desenvolvimento:
1. **Escopo estrito** ao subitem solicitado, sem refatorações paralelas.
2. **Fail-fast documental** diante de qualquer lacuna ou conflito entre [README.md](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/README.md) e [AGENTS.md](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/AGENTS.md).
3. **Plano antes de modificar arquivos críticos**, aguardando aprovação, e **decisões apresentadas uma por vez** (opções A, B… + recomendação justificada).
4. **Validação integral do Checklist §8** e encerramento estrito com o **Relatório de Execução do §9** do [AGENTS.md](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/AGENTS.md) em toda entrega.

```text
==================================================
RELATÓRIO DE EXECUÇÃO
==================================================
1. Arquivos Criados:
   - (nenhum — tarefa somente de leitura e mapeamento estrutural)

2. Arquivos Alterados:
   - (nenhum — tarefa somente de leitura e mapeamento estrutural)

3. Testes Executados:
   - (nenhum — tarefa somente de leitura e mapeamento sem alteração de código)

4. Checklist §8:
   - Todos os itens OK | Itens não aplicáveis: todos os itens de codificação, SQL, processos, web, migração e execução de testes (tarefa exclusivamente de leitura e mapeamento documental/estrutural) | Itens violados: nenhum

5. Veredito:
   - PASS

6. Observações / Anomalias:
   - Nenhum conflito normativo bloqueante encontrado entre AGENTS.md e README.md.
   - Ponto de atenção informativo: o comentário inline em src/sss/core/sql_ident.py (linha 50) ainda menciona "aberta ate a primeira producao", porém prevalece a regra normativa de AGENTS.md §4.16 e PROJECT_CONTEXT.md de que a SCHEMA_VERSION = 1 está congelada desde a ida a PROD no servidor 3067 (30/10/2026), exigindo incremento para 2 e migração m0002_* em qualquer futura alteração de esquema.
==================================================
```