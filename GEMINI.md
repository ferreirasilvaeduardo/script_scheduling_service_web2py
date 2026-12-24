# Script Scheduling Service (SSS) — Atalho de Regras para Agentes (GEMINI.md)

Este arquivo é carregado automaticamente pelo Antigravity no início de toda conversa neste workspace. O `AGENTS.md` (~123 KiB) sofre truncamento na injeção automática após ~24 KB, por volta da §3.2; por isso, a §2 abaixo resume as §3.3 a §9 do `AGENTS.md`. Quando a tarefa tocar execução de processos (§3.2), leia o `AGENTS.md` diretamente.

---

## 1. Ordem de Leitura, Precedência e Regras Críticas

Ordem de leitura: `AGENTS.md`, depois `README.md`.

### Precedência

- `README.md` é a autoridade de negócio, dados e algoritmos; `AGENTS.md` é a autoridade de **como** codificar.
- Conflito entre `AGENTS.md` e `README.md`: **pare e reporte** no campo "Observações" do relatório (`AGENTS.md` §9), sem escolher uma das versões por conta própria.
- `CLAUDE.md` e `GEMINI.md` são só atalhos para os agentes: resumem as regras críticas e não criam regra nova. Divergência deles com `AGENTS.md` ou `README.md`: vale o `AGENTS.md`/`README.md`, e a divergência é reportada.
- `PROJECT_CONTEXT.md` é um resumo do estado do projeto e nunca prevalece sobre os demais.

### Regras Críticas de Execução

O mesmo bloco está no `CLAUDE.md` e no `GEMINI.md`; a fonte de cada regra é a seção citada.

- **Compatibilidade:** Python 3.6 estrito. Não use sintaxes modernas proibidas (dataclasses, walrus operator, pos-only args, f-string com `=` do 3.8). F-strings simples são permitidas, porque existem no 3.6 (AGENTS §2.1; CR-034, D8).
- **Banco de Dados Oracle:** SQL 11gR2 estrito, com binds obrigatórios e nomes físicos só por `sql_ident` (AGENTS §3.1 e §4). Prefixo de tabela fixo por ambiente: `tbsdev_` no DEV e `tbsprd_` no PROD. O corte limpo autorizado em 16/12/2026 mantém `SCHEMA_VERSION = 1`, hoje com 24 tabelas (incluindo `tbsss_upload_dirs`, `tbsss_param_records`, `tbsss_agent_envs`, pela exceção de Agentes por Ambiente da Etapa 2, de 17/12/2026, `tbsss_settings`, pela exceção D-C2 do CR-040, de 18/12/2026, e as quatro dos grupos de execução, pela exceção D-G1 do CR-042, de 18/12/2026, com os scripts aditivos `04_add_exec_groups`, `05_add_view_tech_docs` e `06_add_script_input_access` para bancos v1 já criados — 12 scripts oficiais em `docs/sql/`) e zero LOBs, mais a coluna `sort_order` de `tbsss_scripts`, pela exceção D-S1 do CR-041, de 18/12/2026; a exceção autorizada em 17/12/2026 acrescenta, ainda na versão 1, as colunas opcionais `environment_user` e `environment_password_enc` e a CK `ck_tbsss_env_cred` em `tbsss_environments` (esquema v1 anterior sem elas é incompatível e só é recriado com autorização operacional; AGENTS §4.16). Consulte README §11.1 antes de operar um banco existente.
- **Segredos (AGENTS §3.3 e §8; README §4.1):** nenhum segredo em código, `config.ini`, testes ou fixtures. A única exceção no banco é a senha de ambiente, guardada só como token autenticado `enc1:` em `tbsss_environments.environment_password_enc`; a chave fica em `[crypto] master_key` do `secrets.cfg` (mínimo de 32 bytes UTF-8); sem ela, vale a única exceção no código, `DEFAULT_CRYPTO_MASTER_KEY`, mascarada e com WARN na subida (decisão de 17/12/2026; em 3067/PROD use chave própria). Só o agente decifra, em memória, e registra a senha no `masking` antes de qualquer log; senha e token nunca vão para UI, auditoria, log ou `sss_context.env`.
- **Governança de Instâncias (Fase 2):** todo identificador de agente deve iniciar com `agente` (`agente*`) e toda instância web com `web` (`web*`), validado no boot. Os ambientes de cada agente vêm só do banco (`tbsss_agent_envs`, tela Agentes por Ambiente; Etapa 2): `[agent] environments` é recusada (código 11), o papel vem só do prefixo do nome (CR-040 C6) e `SSS_AGENTES` traz só os códigos (README §8.12 e §12.1).
- **CR-040 concluído (AGENTS §4.19):** a configuração fica no banco (`tbsss_settings`, tela Configurações, `MANAGE_SETTINGS`); a especificação `docs/architecture/CR-040-settings-in-database.md` é histórico e o caso de homologação é o `CT-39`. Sem cadastro, vale o padrão do sistema (catálogo `settings_catalog`), e a tela mostra todos os parâmetros configuráveis; no arquivo ficam só `[oracle]`, os caminhos base do `[storage]` (`shared_base_dir`, `input_base_dir`, `output_base_dir`, `log_base_dir`, `script_base_dir`), `[app] name` e, no web, `[web] allowed_origins`.
- **CR-042 concluído (AGENTS §4.20):** grupos de execução encadeados (cada passo é um ticket comum, avançado pelo ciclo do orquestrador do agente em `scheduler/group_advance.py`); a especificação `docs/architecture/CR-042-exec-groups.md` é histórico e o caso de homologação é o `CT-41`. O avanço segue o molde do desdobro (uma transação por execução, `SKIP LOCKED`, `COMMIT` só no `group_advance`), e gravação que junta ticket e execução usa os auxiliares sem `COMMIT` do `RepoTicketsOracle`.
- **CR-043 concluído (AGENTS §4.21):** documentos Markdown em HTML na tela (manual do usuário para todo autenticado; `README.md` e `AGENTS.md` só com `VIEW_TECH_DOCS`), convertidos por `sss.core.markdown_html` (só stdlib, lista fechada de marcas e de arquivos); a especificação `docs/architecture/CR-043-docs-html.md` é histórico. Ao mexer no conversor, no serviço `docs_service`, no controller `docs` ou no menu, rode `make test-mutation-docs` e deixe zero sobreviventes.
- **CR-044 concluído (AGENTS §4.22):** imagens da homologação no manual do usuário, também na tela (`docs/manual/img/`, rota `docs/image/<nome>`, só PNG e só no manual); a especificação `docs/architecture/CR-044-manual-images.md` é histórico e o caso de homologação é o `CT-40`. Os blocos de figura do manual só mudam pela ferramenta `sync_manual_images.py`. As regras do CR-043 continuam, inclusive `make test-mutation-docs` com zero sobreviventes.
- **Entradas de Scripts (AGENTS §3.2 e §4.23; README §5.10.1 e §8.6):** cada script tem pasta de entrada exclusiva `<input_base_dir>/script_<id>/` (`0750`, `[storage] input_base_dir = var/inputs`), criada idempotentemente no cadastro/edição sem tocar em `tbsss_upload_dirs` (sem criação automática de `SSS_ENTRADA_*`). O explorador operacional (`inputs/*`, `platform/input_area.py`, `services/script_inputs_service.py`) exige `SCRIPT_INPUT_ACCESS`, aplica escopo de scripts ativos por perfil (`404` fora do escopo ou inativo), bloqueia symlinks, grava atomicamente até `upload_max_size_mb`, audita `SCRIPT_INPUT_*` em `tbsss_scripts`, e o agente exporta `SSS_SCRIPT_INPUT_DIR` no `sss_context.env`.
- **Perfis e Acesso (RBAC):** Os 3 perfis padrão homologados são `ADMINISTRADOR`, `OPERADOR` e `CONSULTA`. O catálogo tem 21 funcionalidades, inclusive `SCRIPT_INPUT_ACCESS` (módulo `OPERATION`, Entradas de Scripts), `VIEW_PARAM_RECORDS`, `MANAGE_PARAM_RECORDS`, `MANAGE_AGENT_ENVS`, `MANAGE_SETTINGS`, `MANAGE_EXEC_GROUPS` e `VIEW_TECH_DOCS` (estas cinco só no `ADMINISTRADOR` no seed). Usuários padrão: `admin`, `op.prod` e `consulta`.
- **Scripts:** as ferramentas de homologação ficam em `dev/others/homologation/tools/`; em `<RAIZ>/scripts_ambiente/` ficam os scripts dos ambientes (exemplos, `utilitarios/` do seed e `diagnostico/` usados pelos casos de homologação).
- **Segurança & CSP:** Ambiente hermético (AGENTS §2.3). Nenhum `<script>` inline nem atributo de evento inline, nenhum `style=` inline (estilo só por classe CSS), nenhuma CDN nem URL remota. Todos os assets devem ser locais.
- **Relatórios:** Toda entrega deve finalizar com o relatório estrito no padrão de `AGENTS.md` §9, com veredito (PASS/FAIL) e checklist do §8.
- **Modo de Trabalho (AGENTS §1):** primeiro apresente o plano completo de execução e aguarde aprovação antes de modificar arquivos críticos.
- **Decisões (AGENTS §1):** apresente uma decisão por vez, com opções (A, B, ...) e a recomendação técnica justificada.
- **Lacuna documental (AGENTS §1):** se o `README.md` não especifica um comportamento, **pare**, não invente e peça decisão.
- **Escopo estrito (AGENTS §1):** implemente apenas o item solicitado; não refatore nem renomeie código fora do escopo.
- **Idioma (AGENTS §1; `CR-016`, README §2.8):** nomes técnicos novos em **inglês** (módulos, funções, variáveis, rotas, chaves de configuração, tabelas, colunas, binds). Textos de tela, mensagens, logs legíveis, docstrings, comentários e documentação em **português** com acentuação correta. O legado em português fica como está e só muda junto com alteração funcional do mesmo trecho.

---

## 2. Resumo do `AGENTS.md` §3.3 a §9

### 2.1 Segredos e PII (`AGENTS.md` §3.3)

- **Proibido em git, código, `config.ini`, testes ou fixtures:** senhas, hashes reais, `cookie_key`, `master_key`, tokens ou chaves privadas, salvo `DEFAULT_CRYPTO_MASTER_KEY` em `sss_config.py` (AGENTS §3.3). Modelos usam `CHANGE_ME`. No banco, a única exceção é `tbsss_environments.environment_password_enc`, só com o token autenticado `enc1:`; senha em claro nunca é persistida.
- **Arquivos (`CR-032` + Fases 2 a 4 + CR-040 + Entradas de Scripts):** um `instance/secrets.cfg` por servidor (precisa ser regular e legível pelo processo; `0600` recomendado, sem exigir dono nem modo) e um `instance/common.ini` com `[oracle]` e os caminhos base de `[storage]` (`shared_base_dir = var/shared`, `input_base_dir = var/inputs`, `output_base_dir = var/outputs`, `log_base_dir = var/logs`, `script_base_dir = scripts_ambiente` — sobrescrevíveis por instância `web*`/`agente*`; retenções e limites como `work_dir_retention_days = 365`, `output_retention_days = 730`, `log_retention_days = 730`, `upload_max_size_mb = 15360` e `script_upload_max_size_mb = 1024` ficam no banco em `tbsss_settings`, tela Configurações, CR-040). Seções de segredos: `[oracle] password`, `[web] cookie_key` (só o web), `[crypto] master_key` (compartilhada pelos dois papéis) e `[environment:<NOME>]` (só o agente, como fallback legado). A seção do outro papel não é validada nem entregue ao chamador, mas os segredos dela entram no `masking`.
- **Senhas de usuário:** só `src/sss/core/security.py`: PBKDF2-HMAC-SHA256, sal de 16 bytes, **200.000** iterações, comparação com `hmac.compare_digest`. Logout, troca e redefinição de senha, desativação e troca de perfil incrementam `session_epoch`.
- **Credenciais de ambiente:** o par completo de `tbsss_environments` (`environment_user` + `environment_password_enc`) vence; só com os dois nulos vale o `[environment:<NOME>]` legado. Par parcial, token sem `[crypto] master_key` (mínimo de 32 bytes UTF-8) ou ausência de ambas as fontes recusa a subida do agente. Cifra `enc1:` autenticada, sem dependência externa (`sss_config.encrypt_secret`/`decrypt_secret`); senha de 4 a 2.930 bytes UTF-8. O web cifra; só o agente decifra, em memória, e registra senha e conexão completa no `masking` antes de qualquer log. Senha e token nunca vão para UI, auditoria, log ou `sss_context.env`.
- **Mascaramento (`src/sss/core/masking.py`):** todo segredo carregado ou decifrado é registrado, inclusive os de 1 a 3 caracteres (podem ocultar trechos comuns do log, risco aceito no README §14); cada processo registra só os segredos e conexões que conhece, e o web não recebe a senha decifrada pelo agente. Logs da aplicação e mensagens de erro passam pelo filtro na gravação, e logs de execução de tickets passam pelo mascaramento em tempo real (`ticket_masker`) na leitura e download Web; ao reconhecer uma conexão na linha, a máscara oculta o restante da linha depois do usuário (README §4.1 e §8.10).
- **Proibido em logs, HTML ou URL:** senhas, `cookie_key`, hashes de senha, token CSRF, cabeçalho `Cookie` e valores de parâmetros `sensitive = 'Y'`.

### 2.2 Web (`AGENTS.md` §3.4)

- **Entrada:** valor acima do limite ou fora do formato é **recusado**, nunca truncado; o POST grande demais recebe 413 sem ler o corpo (`src/sss/web/app/security.py`, `_check_size` e `body_limit`).
- **CSRF e sessão:** todo `POST` valida o token CSRF com `hmac.compare_digest`; `GET` nunca altera estado. Sessão só no cookie assinado de `src/sss/web/framework/session.py`, revalidada a cada requisição (`session_epoch`, `session_max_hours`).
- **RBAC no servidor:** toda action começa por guarda (`require_login`, `require_func`); item fora do escopo do usuário responde **404**. Administrador só é alterado por administrador.
- **Saída:** sempre escapada com `{{=x}}`; proibido `XML()` com dado de usuário ou de banco.
- **Regex de parâmetro:** só no subconjunto seguro de `params_compiler.validate_registry_regex`.
- **Telas de consulta:** só `GET`, sem gravação nem auditoria.

### 2.3 Banco Oracle 11gR2 (`AGENTS.md` §3.1 e §4)

- **Onde o SQL pode existir:** `src/sss/persistence/oracle/`, `src/sss/cli/init_db.py` e `src/sss/persistence/ddl_builder.py` (fora deles, só o `SELECT SYSDATE FROM DUAL` de `src/sss/cli/probe_driver.py` e as consultas fixas de `src/sss/persistence/db_conn.py`: `SYSDATE` em `db_now` e `health`, `NEXTVAL` da sequence e `schema_version` da `control`).
- **Sintaxe 12c+ proibida:** `FETCH FIRST`/`OFFSET` (use a subquery de `ROWNUM`), `GENERATED AS IDENTITY` (use `SEQUENCE` + trigger), `LATERAL`, `CROSS/OUTER APPLY`, `WITH FUNCTION`, `JSON_*`/`IS JSON`, `LISTAGG ... ON OVERFLOW`, `DEFAULT seq.NEXTVAL`; identificador com mais de 30 caracteres.
- **Identificadores e binds (`src/sss/core/sql_ident.py`):** todo valor por bind `:nome`; todo nome físico por `sql_ident`. O prefixo físico é fixo: `tbsdev_` ou `tbsprd_`, pela regra de `sss_config.install_env()`/`table_prefix()`: `SSS_ENV`, senão `SSS_INSTALL_TYPE`, senão a pasta `<TIPO>` (só `PROD` dá `tbsprd_`; as duas variáveis só nos testes, nunca nas instalações nem no `crontab`); `[oracle] table_prefix` é ignorada com aviso. `tbsss_` é só o prefixo lógico (`LOGICAL_PREFIX`, documentação e nomes de constraint em `RepoViolation`).
- **Transações e locks:** `autocommit = False`; toda escrita termina em `COMMIT` ou `ROLLBACK` explícito. `FOR UPDATE WAIT n` (n ≤ 5), ou `FOR UPDATE SKIP LOCKED` no desdobro de agendamentos e no NODE_OFFLINE. Timeout de lock, deadlock e *call timeout* vão em WARN sem stack trace.
- **Concorrência:** toda transição de estado é `UPDATE` condicional com checagem de `rowcount` (ignorar é defeito).
- **Fila (`CR-013`):** a seleção de candidatos (`candidates` em `persistence/oracle/scheduler_queue.py`) lê só a janela de `ix_tbsss_tck_queue`, índice baseado em função `(status, environment, priority, GREATEST(scheduled_at, created_at), id, script_id)` (`sql_ident.FBI_TCK_QUEUE_EXPR`); a query repete a expressão textualmente (`FBI_TCK_QUEUE_START`). Proibido `SELECT *` fora do envelope de paginação. Toda FK tem índice com a FK na liderança.
- **Zero LOBs, Saídas e Logs:** desde a Fase 5, o esquema não possui nenhuma coluna LOB (`submitted_params` e `params_json` são `VARCHAR2(4000 CHAR)`, validados em caracteres e bytes UTF-8). Na Fase 3, as saídas de `SSS_OUTPUT_DIR` ficam em disco compartilhado (`output_base_dir`) com streaming pela web (`src/sss/platform/output_area.py`). Na Fase 4, os logs ficam em `<log_base_dir>/<ambiente>/<script>/AAAA/MM/DD/HH/MI/ticket_<id>_<PID>.log` (`0600`) com leitura/mascaramento em streaming direto do disco (`src/sss/platform/log_area.py`).
- **Status do ticket:** `PENDING`, `RUNNING`, `SUCCESS`, `FAILED`, `CANCELLED`.
- **Colunas de registro (`CR-006`):** 22 das 24 tabelas têm `created_at`, `created_by`, `updated_at`, `updated_by`; `tbsss_audit` só tem `created_at` e `tbsss_control` nenhuma. `updated_*` só muda em alteração de negócio. Ator obrigatório.
- **Auditoria:** a ação auditável passa `audit=` ao repositório, gravada na mesma transação.
- **Versão do esquema:** `SCHEMA_VERSION = 1` no corte limpo autorizado, hoje com 24 tabelas (`tbsss_agent_envs` entrou pela exceção da Etapa 2, de 17/12/2026, `tbsss_settings` pela exceção D-C2 do CR-040 e as quatro dos grupos de execução pela exceção D-G1 do CR-042, ambas de 18/12/2026, sem `m0002`; a coluna `sort_order` de `tbsss_scripts` entrou pela exceção D-S1 do CR-041, de 18/12/2026); os 12 scripts oficiais estão em `docs/sql/` (`01_deploy`, `02_rollback`, `04_add_exec_groups`, `05_add_view_tech_docs`, `06_add_script_input_access` e `99_validate` para `tbsdev_` e `tbsprd_`). Exceção autorizada em 17/12/2026: `environment_user`, `environment_password_enc` e `ck_tbsss_env_cred` entram ainda na versão 1, sem `m0002`; esquema v1 anterior sem elas é incompatível (o `init_db` detecta e não corrige; recriação só com autorização operacional). Mudanças posteriores exigem incremento e migração `m0002_*` (AGENTS §4.16).
- **SQL gerado em ASCII (decisão 16 A):** `ddl_builder.ascii_sql` converte acentos em `UNISTR`; `docs/sql/*.sql` só tem bytes ≤ 127.

### 2.4 Camada Web e Repositórios (`AGENTS.md` §5)

- **Núcleo web próprio (`src/sss/web/framework/`, `CR-021`):** sem web2py (`gluon` proibido) e sem Alpine.js. Módulos: `app`, `errors`, `markup`, `multipart`, `request`, `response`, `routing`, `server`, `session`, `static`, `storage`, `template`.
- **Montagem (`src/sss/web/app/`):** `bootstrap` (configuração, registro dos controllers, views e o `Application`), `context` (requisição por thread), `security` (hooks e guardas) e `errors`. Controllers em `src/sss/web/controllers/` são finos: validam a requisição, chamam `src/sss/services/` e renderizam.
- **Repositórios:** contratos em `src/sss/persistence/contracts/repo_*.py`, exceções em `src/sss/persistence/repo_errors.py`, obtidos só pelo `repo_factory`. Paridade de semântica entre `persistence/oracle/` e `persistence/fake/` (`test_repo_contract.py`); os `oracle/scheduler_*.py` e `oracle/health.py` são do agente e da ferramenta `health`, sem FAKE.

### 2.5 Logging e Robustez (`AGENTS.md` §6)

- **Caminhos de log só por `src/sss/config/log_paths.py`:** aplicação em `log_dir/internal/app/<instância>/AAAA/MM/DD/HH/MI/<log_name>_<PID>[_<n>].log` (troca por tamanho, sem expurgo automático desde o `CR-030`); execução em `log_dir/<ambiente>/<pasta do script>/AAAA/MM/DD/HH/MI/ticket_<id>_<PID>.log` (`0600`, expurgo periódico conforme `log_retention_days` na tela Configurações, CR-040, padrão 730 dias).
- **Laço do agente (`src/sss/scheduler/scheduler_loop.py`):** thread única, sem espera dentro das operações, nada bloqueia além de `call_timeout_ms`; fence conferido a cada iteração e após cada chamada ao banco; claim e desdobro param ao gastar `heartbeat_interval_s / 2`. Exceção documentada: `os_platform.stop_ticket` pode aguardar até `kill_grace_s` (5 s) na reconciliação.
- **Relógios:** regra de negócio e agendamento usam o `SYSDATE` do Oracle; prazos internos usam `time.monotonic()`. Proibido `datetime.now()` em agendamento, heartbeat ou timeout.
- **Exceções:** todo `except` registra contexto e stack trace; proibido `except:` ou `except Exception: pass` silenciosos.

### 2.6 Testes e Portões (`AGENTS.md` §1 e §7)

- **Portões:** `make lint` (flake8, 99 colunas) e `make type-check` (mypy estrito), zero achados; a dívida em `.flake8` e `pyproject.toml` **só diminui** (`tests/architecture/test_quality_debt.py`).
- **Suíte (`unittest`; `pytest` proibido):** `make test-unit`, `make test-integration` (o Oracle real só com `SSS_TEST_ORACLE=1`), `make test-functional`, `make test-architecture`, `make test-matrix` (3.6.0, 3.6.8, 3.6.15 e 3.13.2).
- **Com `SSS_TEST_ORACLE=1` e na homologação local:** pare o DEV local antes (`make ctl CMD=stop`) para não disputar a fila; no GFPR, só com o DEV do 3067 parado, ou enquanto ele estiver no código antigo (`s3dev_`) (AGENTS §7, item 2).

### 2.7 Checklist (§8) e Relatório (§9)

Antes de concluir, valide todos os itens do §8 do `AGENTS.md` e **encerre a resposta com o bloco exato do §9**:

```text
==================================================
RELATÓRIO DE EXECUÇÃO
==================================================
1. Arquivos Criados:
   - caminho/do/arquivo1.ext

2. Arquivos Alterados:
   - caminho/do/arquivo2.ext

3. Testes Executados:
   - tests/unit/<camada>/test_exemplo.py (OK / FALHA / NÃO TESTADO: motivo)

4. Checklist §8:
   - Todos os itens OK | Itens não aplicáveis: <lista> | Itens violados: <lista>

5. Veredito:
   - PASS | FAIL | NÃO TESTADO

6. Observações / Anomalias:
   - Lacunas ou conflitos do README encontrados (bloqueantes)
   - Riscos e pontos de atenção
==================================================
```

---

## 3. Mapa Rápido

### 3.1 Camadas de `src/sss/` (`tests/architecture/test_layers.py`)

Uma camada só importa as que estão abaixo dela, sempre com import qualificado (`from sss.<camada> import <módulo>`): `platform` < `core` < `config` < `persistence` < `ui` < `services` < `web`; o `scheduler` fica acima de `persistence` e não importa `ui`, `services` nem `web`; o `cli` fica no topo.

```text
platform     input_area, upload_area, output_area, log_area, script_area, path_guard, os_platform/ (posix)
core         cron_parser, markdown_html, masking, params_compiler, rbac, recurrence, security, sql_ident
config       app_context, log_paths, settings_catalog, settings_runtime, sss_config, sss_logging
persistence  db_conn, ddl_builder, repo_errors, repo_factory, contracts/, oracle/, fake/
ui           ui_helpers, ui_menu
services     admin_crud, admin_*_service (incl. agent_envs, exec_groups, param_records, settings,
             upload_dirs), agents, audit, auth, docs, exec_groups, output_browse, permissions,
             schedules, script_files, script_inputs, settings_reload, ticket, upload_explorer (*_service)
web          framework/, app/, controllers/ (22), templates/, static/
scheduler    scheduler_loop, executor, env_builder, upload_dirs_sync, params_csv_sync,
             schedule_expansion, group_advance
cli          run_web, run_scheduler, init_db, generate_sql, generate_environment_seed,
             check_env, health, probe_driver, migrations/  -> invocados por scripts/<nome>.py
```

### 3.2 Banco e Seed

- **24 tabelas (`sql_ident.TABLES`):** as 17 tabelas anteriores, `tbsss_param_records`, `tbsss_agent_envs` (vínculo agente ↔ ambiente, Etapa 2), `tbsss_settings` (configurações por escopo, CR-040) e `tbsss_exec_groups`, `tbsss_exec_group_steps`, `tbsss_group_runs` e `tbsss_group_run_steps` (grupos de execução, CR-042); a lista completa está no README §10.
- **Credenciais em `tbsss_environments`:** `connection` só com o DSN (`ck_tbsss_env_connection` recusa `@`); `environment_user VARCHAR2(128 CHAR)` e `environment_password_enc VARCHAR2(4000 CHAR)` opcionais, preenchidos ou nulos juntos (`ck_tbsss_env_cred`); README §4.1 e §10.
- **21 funcionalidades RBAC:** as 14 anteriores mais `VIEW_PARAM_RECORDS`, `MANAGE_PARAM_RECORDS`, `MANAGE_AGENT_ENVS` (tela Agentes por Ambiente), `MANAGE_SETTINGS` (Configurações, CR-040), `MANAGE_EXEC_GROUPS` (Grupos de Execução, CR-042), `VIEW_TECH_DOCS` (Documentação técnica, CR-043; o manual do usuário não exige funcionalidade) e `SCRIPT_INPUT_ACCESS` (Entradas de Scripts, módulo `OPERATION`, aditivo `06_add_script_input_access`); catálogo completo no README §4.3.D.
- **Perfis do seed (`ddl_builder.DEFAULT_PROFILES`):** `ADMINISTRADOR` tem as 21 funcionalidades; `OPERADOR` e `CONSULTA` mantêm as permissões descritas no README §4.3.D.1.
- **Driver (`[oracle] driver_mode`):** padrão `auto` (Thin → Thick → cx_Oracle por sondagem); recomendado `thick`.

### 3.3 Instalação

- **Raiz:** `/portaloptrib/TESHUVA/SSS/<TIPO>/script_scheduling_service` (DEV e PROD). Configuração em `instance/<nome>/config.ini` (modelos em `instance/exemplos/`); dados em `var/<nome>/` e áreas compartilhadas em `var/logs`, `var/outputs`, `var/shared` e `var/inputs`.
- **Processos padrão (README §12.1):** `web0001`, `agente0001` e `agente0002`, ambos com `max_parallel_jobs = 8` (tela Configurações, CR-040) e sem `[agent]` ou `[connection_map]` no `config.ini` (recusados, código 11). O vínculo agente ↔ ambiente fica em `tbsss_agent_envs`, mantido na tela Agentes por Ambiente (`MANAGE_AGENT_ENVS`) e relido pelo agente a cada ciclo; o seed (`DEFAULT_AGENT_ENVS`) liga `agente0001` a `GFPREPROD` e `agente0002` aos `CLONE*` (`CLONE1,CLONE2,CLONE6,CLONE7`), conferido por `test_deployment_doc.py`. Agente sem vínculo sobe ocioso, com WARN. O redirecionamento de `host:porta` inicial do DSN em memória fica na chave `connection_map` do agente em `tbsss_settings` (tela Configurações, CR-040; README §12.1 e §8.6).
- **Cifra pela linha de comando:** `make crypto CRYPTO_MODE=encrypt|decrypt` (`bin/sss-crypto.sh`) cifra ou decifra um token `enc1:` em prompt oculto (só o `Makefile` o descreve).
- **Scripts:** as ferramentas de homologação ficam em `dev/others/homologation/tools/`; em `<RAIZ>/scripts_ambiente/` ficam os scripts dos ambientes (exemplos, `utilitarios/` do seed e `diagnostico/` usados pelos casos de homologação).

### 3.4 Documentação (`docs/`)

- **Manuais:** `DEPLOYMENT.md` (normativo, testado por `test_deployment_doc.py`), `DEPLOYMENT-SERVER.md`, `DEV_ENVIRONMENT.md`, `HOMOLOGATION_RUNBOOK.md`, `UTILITY_SCRIPTS.md`, `ADMIN_CRUD_PATTERN.md`.
- **`docs/explain/`:** 6 planos EXPLAIN: `AUDIT_AGENTS.md`, `CATALOG.md`, `RBAC_USERS.md`, `SCHEDULER.md`, `SCHEDULES.md`, `TICKETS.md` (planos históricos de 19–20/10/2026, tirados com o prefixo físico `tbsss_` e o driver Thin; leia `TBSSS_*` como `{prefixo}`).
- **`docs/architecture/`:** os CRs e `DEPLOYMENT-history.md`.
- **`docs/sql/`:** 12 scripts oficiais (2 prefixos `tbsdev`/`tbsprd` × 6 arquivos): `01_deploy_sss_<owner>_<prefixo>.sql`, `02_rollback_sss_<owner>_<prefixo>.sql`, `04_add_exec_groups_<owner>_<prefixo>.sql`, `05_add_view_tech_docs_<owner>_<prefixo>.sql`, `06_add_script_input_access_<owner>_<prefixo>.sql` e `99_validate_deploy_<owner>_<prefixo>.sql` (gerados pelo `generate_sql`, 100% ASCII). O `make sql-env-seed` gera à parte `03_seed_environment_credentials_<owner>_<prefixo>.sql` (só usernames e tokens `enc1:`, lidos do `secrets.cfg` local; exige `[crypto] master_key`; README §11.1).
