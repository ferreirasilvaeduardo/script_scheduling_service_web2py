Analyzed env_builder.py:L1-174
Analyzed config.ini.example:L1-19
Analyzed sss_config.py:L15-55

As variáveis de ambiente repassadas aos scripts executados pelos agentes são montadas de forma limpa e isolada em [env_builder.py](file:///portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/scheduler/env_builder.py#L85-L174) (o processo filho **não** herda o ambiente inteiro do servidor). Variáveis sem valor ficam ausentes.

---

### 1. Sistema, Runtime e Codificação (sempre definidas)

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

---

### 2. Repassadas do Servidor via `[agent] env_passthrough`

Somente variáveis explicitamente listadas em `env_passthrough` no `instance/<agente>/config.ini` (quando existem no ambiente do daemon). Nos agentes do 3067 e no modelo [config.ini.example](file:///portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/instance/exemplos/agente0001/config.ini.example#L18):

* `ORACLE_HOME`
* `TNS_ADMIN`
* `NLS_LANG`
* `LD_LIBRARY_PATH`

> **Bloqueadas por segurança ([sss_config.py](file:///portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/config/sss_config.py#L19-L31)):** `LD_*` (exceto `LD_LIBRARY_PATH`), `BASH_FUNC_*`, `MALLOC_*`, `PYTHONPATH`, `PYTHONHOME`, `BASH_ENV`, `ENV`, `IFS`, etc., além dos prefixos fixos `SSS_*`, `LC_*` e `PYTHON*`.

---

### 3. Dados da Execução e do Ticket (`SSS_*`)

| Variável | Quando aparece | Conteúdo |
|---|---|---|
| `SSS_TICKET_ID` | Sempre | ID numérico do ticket |
| `SSS_EXECUTION_TYPE` | Sempre | `MANUAL` ou `AGENDADA` |
| `SSS_PRIORITY` | Quando definido | Prioridade do ticket (`1` a `4`) |
| `SSS_STARTED_AT` | Quando definido | Data/hora de início no relógio do banco (`AAAA-MM-DD HH:MM:SS`) |
| `SSS_SCHEDULED_AT` | Quando definido | Data/hora agendada (`AAAA-MM-DD HH:MM:SS`) |
| `SSS_TIMEOUT_SECONDS` | Quando definido | Tempo limite efetivo da execução em segundos |
| `SSS_PARENT_TICKET_ID` | Em reexecuções | ID do ticket original reexecutado |
| `SSS_SCHEDULE_ID` | Em `AGENDADA` | ID da regra de agendamento |
| `SSS_SCHEDULE_NAME` | Em `AGENDADA` | Nome da regra de agendamento |
| `SSS_RECURRENCE` | Em `AGENDADA` | Tipo de recorrência (`ONCE`, `DAILY`, `WEEKLY`, `MONTHLY`, `CRON`) |

---

### 4. Script, Pastas, Log e Agente (`SSS_*`)

| Variável | Quando aparece | Conteúdo |
|---|---|---|
| `SSS_SCRIPT_ID` | Quando no snapshot | ID do script no cadastro |
| `SSS_SCRIPT_NAME` | Quando no snapshot | Nome do script no cadastro |
| `SSS_SCRIPT_FILE` | Sempre | Caminho real absoluto do arquivo do script |
| `SSS_SCRIPT_DIR` | Sempre | Diretório real do arquivo do script |
| `SSS_SCRIPT_LINK` | Se houver symlink | Caminho cadastrado (já resolvido na pasta base) quando difere do real |
| `SSS_INTERPRETER` | Quando no snapshot | Nome do interpretador cadastrado (`python3`, `python`, `bash`, `sh`) |
| `SSS_LOG_DIR` | Quando aberto | Pasta do arquivo de log local do ticket |
| `SSS_LOG_FILE` | Quando aberto | Nome do arquivo de log local (`ticket_<id>_<PID>.log.parcial`) |
| `SSS_INPUT_DIR` | Se `input_dir` ativo | Pasta permanente de entrada do script (`var/<agente>/inputs/<amb>/<script>`) |
| `SSS_OUTPUT_DIR` | Se `output_dir` ativo | Pasta de saída do ticket empacotada em `.zip` no fim da execução |
| `SSS_WORK_DIR` | Se `script_work_dir` ativo | Pasta de trabalho dedicada do ticket (`var/<agente>/script_works/.../ticket_<id>`) |
| `SSS_FILES_INPUTS_DIR` | Sempre (CR-037) | Pasta de Arquivos em disco — `inputs` (`var/<agente>/files/<amb>/<script>/inputs`) |
| `SSS_FILES_OUTPUTS_DIR` | Sempre (CR-037) | Pasta de Arquivos em disco — `outputs` (`var/<agente>/files/<amb>/<script>/outputs`) |
| `SSS_AGENT_ID` | Sempre | Nome/ID do agente executor (ex.: `agente0001`) |
| `SSS_AGENT_HOST` | Quando informado | Hostname do servidor do agente |
| `SSS_PLATFORM` | Sempre | `LINUX` ou `UNIX` |
| `SSS_VERSION` | Quando informado | Versão do SSS (ex.: `1.0.0-dev+2612071022`) |

---

### 5. Ambiente e Conexão de Banco do Ambiente Alvo

| Variável | Quando aparece | Conteúdo |
|---|---|---|
| `SSS_ENVIRONMENT` | Sempre | Nome do ambiente do ticket (ex.: `GFPREPROD`, `CLONE2`) |
| `SSS_ENVIRONMENT_DESCRIPTION` | Se preenchida | Descrição do ambiente no cadastro |
| `SSS_ENVIRONMENT_DSN` | Se preenchido | DSN do ambiente (sem credencial) |
| `SSS_ENVIRONMENT_USER` | Se há `[environment:<NOME>]` | Usuário de banco configurado em `instance/secrets.cfg` |
| `SSS_ENVIRONMENT_CONNECTION` | Se há DSN **e** credencial | Connect string completa `usuario/senha@dsn` *(mascarada automaticamente em logs)* |
| `PADRAO_VALOR_RUN_CONEXAO_BD` | Se há DSN **e** credencial | Mesmo valor de `SSS_ENVIRONMENT_CONNECTION` (compatibilidade com scripts legados; também mascarada em logs) |