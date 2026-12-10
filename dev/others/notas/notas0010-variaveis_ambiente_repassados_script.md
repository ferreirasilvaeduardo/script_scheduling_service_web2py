Referência de [env_builder.py](file:///portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/scheduler/env_builder.py) e [README.md §8.6](file:///portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/README.md)

Desde o **Corte Limpo (`sss_context.env` — Fase 1)**, o ambiente entregue pelo agente ao processo filho usa **dois canais separados** (o processo filho **não** herda o ambiente completo do daemon, e variáveis sem valor ficam ausentes):

---

### 1. Variáveis no `os.environ` do processo filho (`child_env`)

Apenas variáveis essenciais de SO/runtime, `env_passthrough`, o ponteiro para o arquivo de contexto e valores sigilosos em memória:

| Variável | Valor repassado |
|---|---|
| `PATH` | `/usr/bin:/bin` + pasta do executável Python do agente no final (no 3067: `/usr/bin:/bin:/portaloptrib/TESHUVA/sparta/python3.8/bin`) |
| `HOME` | Pasta descartável do ticket (`var/<agente>/works/ticket_<id>/exec`, também usada como `cwd`) |
| `TMPDIR` | `<HOME>/tmp` |
| `LANG` | Locale UTF-8 efetivo do agente (`C.UTF-8` ou o substituto no CentOS 6, `en_US.utf8`) |
| `LC_ALL` | Mesmo valor de `LANG` |
| `TZ` | Herdado do daemon se definido (ex.: `America/Sao_Paulo`) |
| `PYTHONDONTWRITEBYTECODE` | `1` |
| `PYTHONIOENCODING` | `utf-8` |
| `SSS_CONTEXT_FILE` | Caminho absoluto de `work_dir/ticket_<id>/sss_context.env` (permissão `0600`, apagado após o ticket) |
| `SSS_ENVIRONMENT_CONNECTION` | Connect string completa `usuario/senha@dsn` em memória *(quando há DSN e credencial; mascarada em logs)* |
| `PADRAO_VALOR_RUN_CONEXAO_BD` | Mesmo valor de `SSS_ENVIRONMENT_CONNECTION` *(compatibilidade com scripts legados; mascarada em logs)* |
| `SSS_PARAM_<CODIGO_MAIUSCULO>` | Valor de cada parâmetro marcado com `sensitive = 'Y'` *(exclusivo em memória; omitido se opcional vazio/`None`; `CHECKBOX` como `1`/`0`; nunca em `argv` ou `sss_context.env`)* |

#### Repassadas do Servidor via `[agent] env_passthrough`

Somente variáveis explicitamente listadas em `env_passthrough` no `instance/<agente>/config.ini` (quando existem no ambiente do daemon), como `ORACLE_HOME`, `TNS_ADMIN`, `NLS_LANG` e `LD_LIBRARY_PATH`.

> **Bloqueadas por segurança ([sss_config.py](file:///portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/config/sss_config.py#L19-L32)):** `LD_*` (exceto `LD_LIBRARY_PATH`), `BASH_FUNC_*`, `MALLOC_*`, `PYTHONPATH`, `PYTHONHOME`, `BASH_ENV`, `ENV`, `IFS`, etc., além dos prefixos fixos `SSS_*` (inclui `SSS_CONTEXT_FILE` e `SSS_PARAM_*`), `LC_*` e `PYTHON*`.

---

### 2. Metadados e Diretórios em `sss_context.env` (`SSS_CONTEXT_FILE`)

Gravado pelo executor antes de `.sss_spawn` com modo `0600` e escape seguro via `shlex.quote(str(valor))` (`CHAVE='valor'`), removido automaticamente com `work_dir/ticket_<id>/`. **Não** contém segredos, credenciais nem parâmetros.

#### 2.1 Dados da Execução e do Ticket

| Variável no `sss_context.env` | Quando aparece | Conteúdo |
|---|---|---|
| `SSS_TICKET_ID` | Sempre | ID numérico do ticket |
| `SSS_PARENT_TICKET_ID` | Em reexecuções | ID do ticket original reexecutado |
| `SSS_EXECUTION_TYPE` | Sempre | `MANUAL` ou `AGENDADA` |
| `SSS_REQUESTED_BY` | Quando definido | Login solicitante do ticket |
| `SSS_PRIORITY` | Quando definido | Prioridade do ticket (`1` a `4`) |
| `SSS_STARTED_AT` | Quando definido | Data/hora de início no relógio do banco (`AAAA-MM-DD HH:MM:SS`) |
| `SSS_SCHEDULED_AT` | Quando definido | Data/hora agendada (`AAAA-MM-DD HH:MM:SS`) |
| `SSS_TIMEOUT_SECONDS` | Quando definido | Tempo limite efetivo da execução em segundos |
| `SSS_SCHEDULE_ID` | Em `AGENDADA` | ID da regra de agendamento |
| `SSS_SCHEDULE_NAME` | Em `AGENDADA` | Nome da regra de agendamento |
| `SSS_RECURRENCE` | Em `AGENDADA` | Tipo de recorrência (`ONCE`, `DAILY`, `WEEKLY`, `MONTHLY`, `CRON`) |

#### 2.2 Ambiente, Script, Pastas, Log e Agente

| Variável no `sss_context.env` | Quando aparece | Conteúdo |
|---|---|---|
| `SSS_ENVIRONMENT` | Sempre | Nome do ambiente do ticket (ex.: `GFPREPROD`, `CLONE2`) |
| `SSS_ENVIRONMENT_DESCRIPTION` | Se preenchida | Descrição do ambiente no cadastro |
| `SSS_ENVIRONMENT_DSN` | Se preenchido | DSN do ambiente (sem credencial) |
| `SSS_ENVIRONMENT_USER` | Se há `[environment:<NOME>]` | Usuário de banco configurado em `instance/secrets.cfg` |
| `SSS_SCRIPT_ID` | Quando no snapshot | ID do script no cadastro |
| `SSS_SCRIPT_NAME` | Quando no snapshot | Nome do script no cadastro |
| `SSS_INTERPRETER` | Quando no snapshot | Nome do interpretador cadastrado (`python3`, `python`, `bash`, `sh`) |
| `SSS_SCRIPT_FILE` | Sempre | Caminho real absoluto do arquivo do script |
| `SSS_SCRIPT_DIR` | Sempre | Diretório real do arquivo do script |
| `SSS_SCRIPT_LINK` | Se houver symlink/relativo | Caminho cadastrado (já resolvido na pasta base) quando difere do real |
| `SSS_OUTPUT_DIR` | Se `output_dir` ativo | Pasta de saída do ticket empacotada em `.zip` no fim da execução |
| `SSS_WORK_DIR` | Sempre (Fase 2) | Pasta persistente de trabalho do ticket (`var/<agente>/works/ticket_<id>`, retida por `work_dir_retention_days = 365` dias) |
| `SSS_UPLOAD_DIRS` | Quando há diretórios ativos | Lista CSV com os códigos (`CODE`) dos diretórios ativos cadastrados em `tbsss_upload_dirs` (ex.: `CARGA_FISCAL,TABELAS_NGIN`) |
| `SSS_UPLOAD_<CODE>_DIR` | Para cada diretório ativo | Caminho absoluto em disco do diretório de Upload ativo (ex.: `SSS_UPLOAD_CARGA_FISCAL_DIR='/caminho/completo/carga_fiscal'`) |
| `SSS_SHARED_<CODE>_DIR` / `SSS_SHARED_DIRS` | Se `shared_dirs` (Fase 2) | Diretórios compartilhados opcionais por código |
| `SSS_LOG_DIR` | Quando aberto | Pasta do arquivo de log local do ticket |
| `SSS_LOG_FILE` | Quando aberto | Nome do arquivo de log local (`ticket_<id>_<PID>.log.parcial`) |
| `SSS_AGENT_ID` | Sempre | Nome/ID do agente executor (ex.: `agente0001`) |
| `SSS_AGENT_HOST` | Quando informado | Hostname do servidor do agente |
| `SSS_PLATFORM` | Sempre | `LINUX` ou `UNIX` |
| `SSS_VERSION` | Quando informado | Versão do SSS (ex.: `1.0.0-dev+2612071022`) |

---

### 3. Padrões de Leitura nos Scripts

* **Shell (`sh` / `bash`):**
  ```sh
  if [ -n "${SSS_CONTEXT_FILE:-}" ] && [ -f "$SSS_CONTEXT_FILE" ]; then
      set -a
      . "$SSS_CONTEXT_FILE"
      set +a
  fi
  ```
* **Python 3.6+ (autossuficiente sob `python3 -I`):** incorporar `load_sss_context()` usando `os` + `shlex` (também disponível em `scripts_ambiente/utilitarios/sss_context.py`).
* **Oracle SQL*Plus:** passar `CONNECT` via `stdin` (`sqlplus -s /nolog <<EOF`) para não expor `SSS_ENVIRONMENT_CONNECTION` no `ps -ef`.