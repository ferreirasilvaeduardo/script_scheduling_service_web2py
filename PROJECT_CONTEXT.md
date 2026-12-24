# Contexto e Diretrizes do Projeto

## 1. Visão Geral do Sistema

- **Objetivo do Projeto:** agendar e executar scripts por ambiente, com rastreabilidade total. Nenhuma tarefa roda avulsa: cada execução é um **ticket** que registra de forma imutável o solicitante, o IP, o script, o ambiente, o snapshot das respostas e do `argv`, o agente, o PID, a situação, o código de retorno e o log completo (README §1).
  - Usuários disparam scripts e grupos de execução encadeados (CR-042), acompanham tickets, baixam saídas em disco compartilhado (`[storage] output_base_dir`, Fase 3 — zero BLOB), gerenciam arquivos em disco nos módulos **Upload** (`tbsss_upload_dirs`) e **Entradas de Scripts** (`<input_base_dir>/script_<id>/`, `SCRIPT_INPUT_ACCESS`), leem a documentação em HTML na tela (CR-043/CR-044) e cadastram regras recorrentes (diária, semanal, mensal, CRON).
  - Agentes (`agente0001` e `agente0002` na instalação inicial; nomes obrigatoriamente `agente*`; os ambientes de cada um vêm do vínculo `tbsss_agent_envs`, mantido na tela Agentes por Ambiente e relido a cada ciclo) pegam os tickets da fila, executam o script com a conta do agente (com a credencial do ambiente decifrada só em memória; injetando `SSS_CONTEXT_FILE` → `sss_context.env` com `SSS_WORK_DIR`, `SSS_SCRIPT_INPUT_DIR`, `SSS_OUTPUT_DIR`, `SSS_UPLOAD_DIRS_FILE` → `var/<agente>/upload_dirs.env` e `SSS_PARAMS_CSV` → `var/<agente>/params.csv`), avançam passos de grupos de execução, coletam o log e gravam o resultado.
  - Administradores mantêm usuários, perfis, ambientes, agentes por ambiente, parâmetros, parâmetros compartilhados, scripts, arquivos de scripts, diretórios de Upload, grupos de execução e configurações no banco (`tbsss_settings`), com auditoria de tudo.
  - Dois processos (governança de nomenclatura validada no boot na Fase 2):
    - **Web** (`web*`, ex.: `web0001`): `bin/sss-web.sh` → `scripts/run_web.py`. UI, login, RBAC, tickets, grupos de execução, cadastros, configurações, documentos em HTML, downloads de saídas e exploradores Upload, Entradas de Scripts e Arquivos de Scripts 100% em disco (sem BLOB).
    - **Agente** (`agente*`, ex.: `agente0001` e `agente0002`): `bin/sss-scheduler.sh <nome>` → `scripts/run_scheduler.py`. Desdobro de agendamentos, avanço de grupos de execução (`group_advance.py`), claim da fila, sincronização periódica de `var/<agente>/upload_dirs.env` e `var/<agente>/params.csv` (backup `.bkp/`, retenção configurável em `tbsss_settings`), garantia idempotente de `<input_base_dir>/script_<id>/`, execução, heartbeat, coleta de log e expurgo periódico de `works/ticket_*` (`work_dir_retention_days = 365`), `outputs/.../ticket_*` (`output_retention_days = 730`) e logs de execução (`log_retention_days = 730`). Thread única, com laço de eventos e prazos do relógio monotônico.
    - Os processos coordenam-se **só pelo banco**: claim por `UPDATE` condicional com `rowcount`, heartbeat, *fencing* e detecção de nó offline. O web nunca sinaliza processos do SO.
  - Projeto SSS (Script Scheduling Service); este resumo é de 24/12/2026 (marcos consolidados: prefixo fixo por ambiente em `a75e3c1`, perfis `ADMINISTRADOR`/`OPERADOR`/`CONSULTA` em `11966d7`, `scripts_ambiente/` versionado em `8a4b5ba`, `utilitarios.tar.gz` no pacote em `ae396c7`, Fases 4 e 5 (logs em disco, zero LOBs) em `666a06c`, Arquivos de Scripts em `d56209f`, `upload_dirs.env` e Parâmetros Compartilhados em `46b729b`, Etapa 1 em `d98a2c2`, Etapa 2 em `1644892`, CR-040 a CR-044 em `0117ba2`, desacoplamento de `SSS_ENTRADA_*` em `840d43c`, código de script + `<input_base_dir>/script_<id>/` em `4a1d815` e tela operacional **Entradas de Scripts** + `SCRIPT_INPUT_ACCESS` + `SSS_SCRIPT_INPUT_DIR`) e **não substitui as fontes normativas**: o `README.md` (negócio, dados e algoritmos) e o `AGENTS.md` (regras de código e de entrega), nesta ordem. O `CLAUDE.md` e o `GEMINI.md` são atalhos para os agentes de IA, com o mesmo bloco de regras críticas; o `GEMINI.md` também **resume** as §§3.3–9 do `AGENTS.md` e o mapa arquitetural, porque o `AGENTS.md` é truncado na injeção automática. Os dois não criam regra nova: em divergência, vale o `AGENTS.md`/`README.md`.
- **Stack Tecnológico:**
  - Linguagem / Runtime: **Python 3.6.0 ou superior**, com sintaxe e biblioteca padrão da 3.6.0; testado em 3.6.0, 3.6.8 (referência de produção), 3.6.15 e 3.13.2 (`make test-matrix`); no servidor 3067, 3.8.5.
  - Frameworks / Bibliotecas: **nenhum framework**. Só a biblioteca padrão e o driver Oracle: `python-oracledb` (`< 2.0` no 3.6, `2.x` no 3.7+) e `cx_Oracle 8.3` como contingência. Servidor web, roteador, sessão e templates próprios (`src/sss/web/framework/`). Frontend com Bootstrap 5.3.8 local e JavaScript próprio, sem CDN nem script inline.
  - Banco de Dados: **somente Oracle**, piso **11gR2** (todo SQL roda no 11g) até 23ai; o banco de trabalho (GFPR) é 19c, charset WE8ISO8859P15. Cliente: Instant Client 19 recomendado; outro só avisa (no 3067, cliente 12.2).
  - Infraestrutura / Nuvem: servidores **Linux/Unix POSIX** próprios, sem contêiner; desenvolvimento em WSL (Ubuntu 24.04); servidor 3067 em CentOS 6 (bash 4.1, sem `C.UTF-8`), acessado por bastion SSH. Permanência pelo `crontab` da conta.

---

## 2. Padrões de Arquitetura e Código

- **Estrutura de Pastas:**
  - `src/sss/`: código-fonte, em camadas:
    - `config/`: config, segredos, logging, caminhos de log;
    - `core/`: regras puras (CRON, recorrência, parâmetros, mascaramento, RBAC, senha, `sql_ident`);
    - `platform/`: primitivas de SO, só POSIX;
    - `persistence/`: driver, DDL, contratos, repositórios `oracle/` e `fake/`;
    - `services/`, `scheduler/` e `web/`;
    - `ui/`: mensagens;
    - `cli/`: ferramentas de operação.
  - `scripts/`: comandos de operação (`run_web`, `run_scheduler`, `init_db`, `generate_sql`, `generate_environment_seed`, `check_env`, `health`, `probe_driver`), que só envolvem `src/sss/cli/`.
  - `bin/`: launchers (`sss-web.sh`, `sss-scheduler.sh`), operação no servidor (`sss-ctl.sh`, `sss-keepalive.sh`, `sss-update.sh`, `sss-stop.sh`, `sss-install.sh`), cifra de token `enc1:` (`sss-crypto.sh`) e o web do DEV (`start_local.sh`, `stop_local.sh`).
  - `tests/`:
    - `unit/`: sem banco;
    - `integration/oracle/`: só com `SSS_TEST_ORACLE=1`;
    - `integration/process/`;
    - `functional/`;
    - `architecture/`: regras lidas no código e nos documentos.
  - `tools/package.py`: pacote de implantação.
  - `scripts_ambiente/`: árvore versionada dos scripts de negócio que o SSS executa (`script_base_dir` padrão do agente, `<RAIZ>/scripts_ambiente`), com `utilitarios/` (vai também no `utilitarios.tar.gz` do pacote) e `diagnostico/`; fora do lint.
  - `dev/`: só desenvolvimento, fora do pacote: `dev/others/` (`homologation/`, com as ferramentas em `tools/`; `web_harness/`; `notas/`); `dev/scripts/` fica vazia (só `.gitkeep`).
  - `docs/`:
    - manuais `DEPLOYMENT.md` (genérico), `DEPLOYMENT-SERVER.md` (roteiro de um servidor; Apêndice A = 3067), `DEV_ENVIRONMENT.md`, `HOMOLOGATION_RUNBOOK.md`, `UTILITY_SCRIPTS.md` e `ADMIN_CRUD_PATTERN.md`;
    - `explain/` (planos EXPLAIN históricos), `prompts/` (roteiros das fases), `sql/` (scripts para o DBA), `architecture/` (histórico dos CRs) e `homologation/` (evidências); catálogo completo no §6.3.
  - `instance/`: `common.ini` (`[oracle]` e os 5 caminhos base de `[storage]`: `shared_base_dir`, `input_base_dir`, `output_base_dir`, `log_base_dir`, `script_base_dir`; retenções e limites de envio ficam no banco em `tbsss_settings`, CR-040), `secrets.cfg` (regular e legível pelo processo, `0600` recomendado; com `[crypto] master_key`, ou a chave padrão do código se ausente) e `<processo>/config.ini`; modelos em `instance/exemplos/` (`web0001/`, `agente0001/`, `agente0002/`). `var/<processo>/`: `works/` (persistente até `work_dir_retention_days = 365`), `.out`/`keepalive.log`/`health.txt` e `tmp/`; `var/logs/`: base padrão `log_base_dir` (logs de execução com retenção `log_retention_days = 730` e logs internos isolados em `internal/app/<instância>/`); `var/outputs/`: base padrão `output_base_dir` de saídas em disco compartilhado (retenção `output_retention_days = 730`); `var/shared/`: base padrão `shared_base_dir` de Upload; `var/inputs/`: base padrão `input_base_dir` das pastas exclusivas de entrada por script (`script_<id>/`, `0750`, gerenciável via `SCRIPT_INPUT_ACCESS` até `upload_max_size_mb = 15360`); `scripts_ambiente/`: base padrão `script_base_dir` gerenciável via `MANAGE_SCRIPT_FILES` (até `script_upload_max_size_mb = 1024`, backups `.bkp/`).
- **Estilo e Convenções:**
  - Nomenclatura: `snake_case` em funções, módulos e arquivos; `PascalCase` em classes. Nomes técnicos (código, banco, configuração, variáveis) **em inglês**; textos de tela, comentários e dados em português (CR-016; legado em português aceito). Imports de `sss` sempre qualificados.
  - Linhas de até 99 colunas. Comentar só o porquê não óbvio. Docstrings curtas em funções públicas.
  - Tipagem: `mypy` **estrito** em todo arquivo novo ou alterado. A dívida antiga está listada no `pyproject.toml` e no `.flake8` e só diminui.
  - Proibido em código (AGENTS §2.1): qualquer recurso de Python 3.7+ (dataclasses, walrus, pos-only, f-string com `=`). F-strings simples são permitidas.
  - SQL:
    - binds sempre; nomes físicos só via `sql_ident` (prefixo fixo pelo ambiente: `tbsdev_` em DEV, `tbsprd_` em PROD; até 30 caracteres);
    - `rowcount` conferido em toda transição; `FOR UPDATE WAIT n` com n ≤ 5;
    - sem sintaxe 12c+; paginação por `ROWNUM`;
    - SQL só em `persistence/oracle/`, `init_db` e `ddl_builder`; fora deles, só a sondagem do driver (`probe_driver`) e as consultas fixas do `db_conn.py` (`SYSDATE` em `db_now`/`health`, `NEXTVAL` da sequence e `schema_version`).
  - Tratamento de Erros:
    - **Logs:** no formato fixo do README §13, aplicação em `log_dir/internal/app/<instância>/AAAA/MM/DD/HH/MI/<log_name>_<PID>[_<n>].log` e execução em `log_dir/<ambiente>/<script>/AAAA/MM/DD/HH/MI/ticket_<id>_<PID>.log` (`config/log_paths.py`, `log_area.py`); todo `except` registra o código ORA e o stack trace antes do `ROLLBACK`; segredos mascarados (na leitura/download Web em tempo real nos logs de execução).
    - **Repositório:** lança exceções de contrato (`RepoNotFound`, `RepoConflict`, `RepoViolation`, `RepoUnavailable`). A `RepoViolation` traz o **nome lógico** da constraint (sempre com `tbsss_`), que o serviço traduz para a mensagem do campo.
    - **Tela:** mensagens do catálogo de `ui_helpers`, em duas partes.
    - **Subida:** o agente sai com códigos 10 a 20 por passo; avisos que não impedem o funcionamento viram WARNING, e não recusa (CR-036).
  - Segurança:
    - **Contas:** conta de SO sem privilégio; o agente recusa root; `umask 077`.
    - **Execução de scripts:** spawn único (`os_platform.start_process`, `shell=False`); ambiente do filho limpo; allowlist de interpretador e `path_guard`.
    - **Web:** CSRF em todo POST; sessão em cookie assinado; nada sensível no HTML.
    - **Segredos:** nenhum segredo em código, `config.ini`, testes ou fixtures; no banco, só a senha de ambiente como token autenticado `enc1:` (`tbsss_environments.environment_password_enc`), com a chave em `[crypto] master_key` ou, sem ela, a chave padrão `DEFAULT_CRYPTO_MASTER_KEY` do código (única exceção, com WARN na subida; 17/12/2026). O web cifra; só o agente decifra, em memória, e registra a senha no `masking` antes de qualquer log (AGENTS §3.3).

---

## 3. Ambiente e Execução

- **Comandos Principais** (toda automação pelo `Makefile`; `make help` lista os 37 alvos; parâmetros na linha do make, com padrões `NAME := agente0001`, `CMD := status`, `OWNER := openrisow`, `PREFIX := tbsdev_` (usado no `make sql`) e `CANDIDATE := thick` (usado no `make probe-driver`)):
  - Instalação de Dependências: **não há `pip install`**. O Python e o driver Oracle são pré-instalados pela infraestrutura; conferência com `make check-deps` (aplicação e ferramentas de DEV) e `make check-env NAME=agente0001`. As ferramentas de lint e tipos ficam no Python 3.11 da máquina de desenvolvimento (`DEV_PYTHON`).
  - Execução Local: `make dev-start PORT=18000` / `make dev-stop` (web do DEV), `make ctl CMD=status|start|stop` (processos da raiz pelo `bin/sss-ctl.sh`), `make health`, `make init-db-dry`.
  - Bateria de Testes:
    - `make test-all` no `PYTHON`;
    - `make test-matrix` em 3.6.0, 3.6.8, 3.6.15 e 3.13.2 (`PYTHONS`);
    - `make test-oracle` com o Oracle real, que exige o DEV local parado e, no GFPR, o DEV do 3067 parado ou ainda no código antigo (`s3dev_`);
    - `make test-unit`, `test-integration`, `test-functional` e `test-architecture` por pasta.
    - Framework: só `unittest`.
  - Linters / Formatação: `make check-all` (portões: `flake8` com zero achados, sem `dev/scripts` e `scripts_ambiente` pelo `extend-exclude` do `.flake8`, e `mypy` estrito); `make format` (isort e autopep8; reescreve arquivos); `make lint-pylint` (fora do portão).
  - SQL e pacote: `make sql` / `make sql-all` (scripts do DBA em `docs/sql`, só ASCII); `make sql-env-seed` (`03_seed_environment_credentials_<owner>_<prefixo>.sql`, só usernames e tokens `enc1:`, lidos do `secrets.cfg` local); `make crypto CRYPTO_MODE=encrypt|decrypt` (token `enc1:` em prompt oculto); `make package-local` (pacote para o servidor em `.bkp/pacote_local_<data>`, com `ORIGEM` e `SHA256SUMS`).
  - Homologação: `make homolog-massa`, `make homolog` (roteiro no navegador, Puppeteer), `make homolog-docx`; acesso ao 3067 por `make tunel-3067 CMD=start`.
- **Variáveis de Ambiente:**
  - Não há `.env`. A configuração fica em arquivos INI por processo:
    - os modelos estão em `instance/exemplos/` (`common.ini.example`, `secrets.cfg.example`, `env.sh.example`, `web0001/`, `agente0001/` e `agente0002/config.ini.example`);
    - todo comando recebe o processo por `--name <nome>` (sem config padrão, CR-029);
    - o `secrets.cfg` real nunca vai para o git.
  - Variáveis dos launchers (DEPLOYMENT §10.5), em geral carregadas do `sss_vars.sh` do servidor:
    - `PYTHON`, `SSS_TZ`, `SSS_LOCALE` (UTF-8; padrão `C.UTF-8`), `SSS_IC_DIR` (Instant Client) e `ORACLE_HOME`;
    - `SSS_WEB_HOST`: endereço do web no `sss-ctl.sh`; sem ela, só `127.0.0.1`;
    - `SSS_STOP_WAIT_S`: espera do `stop` (padrão 45 s).
  - Prefixo das tabelas: `SSS_ENV`, senão `SSS_INSTALL_TYPE`, senão o nome da pasta `<TIPO>` acima da raiz (`sss_config.install_env()`/`table_prefix()`); `PROD` dá `tbsprd_` e qualquer outro valor dá `tbsdev_`. A chave `[oracle] table_prefix` é ignorada. `SSS_ENV` e `SSS_INSTALL_TYPE` são só para os testes: nas instalações o tipo vem da pasta `<TIPO>`, e nenhuma das duas vai ao `crontab` nem aos launchers (DEPLOYMENT §10.5). A faixa, o título e a cor do ambiente na tela (`env_label`) seguem a mesma regra (`install_env()`).
  - Driver: `[oracle] driver_mode` tem padrão `auto` no código (`sss_config.py`); o recomendado, usado nos modelos (`instance/exemplos/common.ini.example`) e nas instalações, é `thick`.
  - Senhas digitadas: `SSS_INIT_DB_PASSWORD` (dono do esquema, no `init_db`) e `SSS_BOOTSTRAP_ADMIN_PASSWORD` (administrador inicial).
  - Testes e homologação: `SSS_TEST_ORACLE=1` (bateria Oracle) e as `SSS_*` do roteiro de homologação (`dev/others/homologation/README.md`).

---

## 4. Decisões Técnicas e Histórico (Memória Acumulada)

O porquê completo de cada decisão está em `docs/architecture/CR-*.md` (CR-001 a CR-043) e no Apêndice A do `docs/DEPLOYMENT-SERVER.md` (decisões da implantação no 3067).

- **ADR 001 - Somente Oracle, com piso no 11gR2 (CR-002):**
  - *Contexto:* o banco da empresa é Oracle, com instâncias de 11g a 19c.
  - *Decisão Tomada:* SQL 11gR2 escrito à mão nos repositórios, sem camada de dialeto; prefixo de tabela fixo pelo ambiente (`tbsdev_` em DEV, `tbsprd_` em PROD), não parametrizado (`a75e3c1`): um DEV e um PROD convivem no mesmo owner, mas só uma instalação de cada tipo (decisão 18).
  - *Impacto:* proibida sintaxe 12c+ (`FETCH FIRST`, `IDENTITY`, JSON no banco); identificadores ≤ 30 caracteres após o prefixo; o `test_sql_oracle11g` varre o código.
- **ADR 002 - Driver adaptativo (CR-002, F7.0):**
  - *Contexto:* servidores com Pythons e clientes Oracle diferentes; o modo Thin não conecta ao 11g.
  - *Decisão Tomada:* `driver_mode = auto` (padrão do código), que sonda Thin → Thick → cx_Oracle num processo separado e usa o primeiro que conecta; os modelos e as instalações usam `thick`, o recomendado. Cliente fora do 19 só avisa (decisão 10 A); abaixo do 18.1, a sessão segue sem `call_timeout` (11 B).
  - *Impacto:* sem `cryptography` nem `pip`; o driver só é importado em `db_conn` e na sondagem.
- **ADR 003 - Sem framework web e só biblioteca padrão (CR-021):**
  - *Contexto:* o web2py e o Alpine traziam dependências e superfície de ataque num ambiente hermético.
  - *Decisão Tomada:* núcleo web próprio (`wsgiref`, roteador, sessão em cookie assinado, templates); JavaScript sem framework; todos os assets locais.
  - *Impacto:* proibidos CDN, script e estilo inline (CSP); `exec` só no motor de templates.
- **ADR 004 - Somente POSIX, com camada de plataforma (CR-005):**
  - *Contexto:* os agentes rodam em Linux e Unix.
  - *Decisão Tomada:* toda primitiva de SO (spawn, sinais, identidade do processo, lock, locale) em `src/sss/platform/os_platform/`.
  - *Impacto:* nenhum `subprocess` ou sinal fora dessa camada (exceção: a sondagem do driver).
- **ADR 005 - Uma conta de SO e uma conta de banco por servidor (CR-032):**
  - *Contexto:* simplificar a implantação, sem `sudo` nem usuário de execução.
  - *Decisão Tomada:* os scripts rodam com a conta do agente; a conta Oracle pode ser a dona do esquema.
  - *Impacto:* risco aceito (os scripts podem ler os segredos do SSS); quem cadastra script tem o poder da conta.
- **ADR 006 - Nomes técnicos em inglês (CR-016):**
  - *Contexto:* padronizar o código e o banco.
  - *Decisão Tomada:* tabelas, colunas, valores gravados, módulos e configuração em inglês; telas e documentos em português.
  - *Impacto:* a tradução parou no CR-016 (legado em português aceito); nome novo é sempre em inglês.
- **ADR 007 - Avisos no lugar de bloqueios (CR-036, decisões 9 B a 13 A):**
  - *Contexto:* servidores antigos (CentOS 6 sem `C.UTF-8`, Python 2 como `python`, cliente 12.2) recusavam a subida.
  - *Decisão Tomada:* locale substituto, versão de cliente e interpretadores viram WARNING e linhas `AVISO` no `check_env`; o `PATH` do filho inclui a pasta do Python do agente.
  - *Impacto:* o código segue genérico para vários servidores; o que não impede o funcionamento não recusa.
- **ADR 008 - SQL gerado só em ASCII (decisão 16 A):**
  - *Contexto:* o seed em UTF-8, lido pelo sqlplus com `NLS_LANG` WE8MSWIN1252, gravou "GestÃ£o" no banco do 3067.
  - *Decisão Tomada:* `ddl_builder.ascii_sql` grava os literais com acento como `UNISTR('\XXXX')`; comentários e `PROMPT` saem sem acento.
  - *Impacto:* os arquivos de `docs/sql` nunca têm byte acima de 127; o texto chega igual com qualquer `NLS_LANG` e qualquer charset.
- **ADR 009 - Nome lógico da constraint nos erros (batimento de 30/10/2026):**
  - *Contexto:* com prefixo diferente de `tbsss_`, nome repetido mostrava a mensagem genérica nas 5 telas de cadastro.
  - *Decisão Tomada:* `RepoViolation.constraint` sempre com `tbsss_` (`sql_ident.logical_object_name`).
  - *Impacto:* constraint nova que vire mensagem de campo entra no `_FIELD_BY_CONSTRAINT` com `tbsss_`.
- **ADR 010 - Administrador inicial por `--admin-login` (decisão 18 B):**
  - *Contexto:* a opção existia, mas não tinha efeito.
  - *Decisão Tomada:* `--admin-login X` cria X no perfil `ADMINISTRADOR`, além dos 3 usuários do seed (`admin`, `op.prod`, `consulta`), pela mesma lista (`ddl_builder.seed_users`) no `init_db` e no SQL gerado.
  - *Impacto:* login inválido, ou igual a `op.prod` ou `consulta`, sai com código 2 (o perfil `OPERATOR_HML` e o usuário `op.hml` foram aposentados).
- **ADR 011 - Espera no `stop_ticket` dentro do laço (decisão 19 C):**
  - *Contexto:* a regra proíbe espera dentro de operação do agente.
  - *Decisão Tomada:* aceita a exceção do ticket "talvez iniciado" achado na varredura, que é um caso raro (até `kill_grace_s`, 5 s).
  - *Impacto:* registrada no README §8.1, no AGENTS e na docstring; não usar o padrão em outro lugar.
- **ADR 012 - Toda automação pelo Makefile (30/10/2026):**
  - *Contexto:* scripts de build, teste, operação, SQL e homologação espalhados.
  - *Decisão Tomada:* cada script de automação tem um alvo com descrição `##`; os parâmetros têm atribuição simples (`NAME :=`), porque o ambiente costuma ter `NAME` com o nome da máquina.
  - *Impacto:* o `tests/architecture/test_makefile.py` cobra; os launchers do servidor ficam com o `sss-ctl.sh` e o cron.
- **ADR 013 - Credenciais de ambiente cifradas no banco (Etapa 1, 17/12/2026):**
  - *Contexto:* as senhas dos bancos de ambiente ficavam só no `secrets.cfg` de cada servidor.
  - *Decisão Tomada:* `environment_user` e `environment_password_enc` (token `enc1:` autenticado, só biblioteca padrão) em `tbsss_environments`, com a chave em `[crypto] master_key` (mínimo de 32 bytes UTF-8, a mesma em todos os nós do esquema); o par completo do banco vence e `[environment:<NOME>]` virou fallback legado; par parcial ou token sem chave falha fechado. Entrou na versão 1 do esquema por exceção registrada (AGENTS §4.16).
  - *Impacto:* a senha nunca vai para UI, auditoria, log nem `sss_context.env`; o web não conhece a senha decifrada, e uma senha impressa isolada por um script não é reconhecida por ele (risco aceito, README §14). `make sql-env-seed` gera a carga dos ambientes padrão.
- **Restrições Importantes:**
  - Python 3.6: nada de recurso 3.7+; testar nas 4 versões (3.6.0, 3.6.8, 3.6.15 e 3.13.2) antes de commitar código.
  - **Nunca rodar `init_db` num banco em uso**; nele, só os MERGE do seed. Refazer um esquema é o ciclo `02_rollback` → `01_deploy` → `99_validate`, com autorização, porque apaga os dados.
  - SQL ao DBA em duas chamadas do sqlplus (o `01` termina com `EXIT`).
  - O corte limpo autorizado em 16/12/2026 inclui `tbsss_param_records` na versão 1, com 18 tabelas, e a exceção de Agentes por Ambiente (17/12/2026, Etapa 2) acrescenta `tbsss_agent_envs`, chegando a 19, e a exceção D-C2 do CR-040 (18/12/2026) acrescenta `tbsss_settings`, chegando a 20, e a exceção D-S1 do CR-041 (18/12/2026) acrescenta a coluna `sort_order` em `tbsss_scripts`; a exceção D-G1 do CR-042 (18/12/2026) acrescenta as quatro tabelas dos grupos de execução, chegando a 24, com o script aditivo `04_add_exec_groups` para os bancos de 20 tabelas; a exceção de 17/12/2026 acrescenta, ainda na versão 1, as colunas de credencial e a CK `ck_tbsss_env_cred` em `tbsss_environments` (esquema v1 sem elas é incompatível; o `init_db` detecta e não corrige, e a recriação só com autorização). Alterações posteriores exigem incremento e migração (AGENTS §4.16, README §11). O número de versão, sozinho, não distingue o esquema anterior.
  - Nunca commitar o `LEIA-ME.TXT` nem `instance/secrets.cfg`: usar `git add -A -- . ':!LEIA-ME.TXT'`.
  - Processo de trabalho:
    - plano → aprovação → implementação → testes → documentação → commit e push → pacote;
    - decisões do responsável uma de cada vez, em opções A/B com recomendação (AGENTS §1, como o plano antes de mexer em arquivo crítico);
    - toda entrega termina com o relatório do AGENTS §9;
    - o README e o AGENTS mudam juntos.
  - O código local é a referência (o git é controle pessoal). Transferência ao servidor é feita pela equipe; a instalação do `crontab` no servidor também.

---

## 5. Status Atual e Próximos Passos

- **Funcionalidades Concluídas:**
  - [x] Tickets ponta a ponta: criação com snapshot imutável (`VARCHAR2(4000 CHAR)`, sem LOBs), fila com envelhecimento, claim distribuído, execução, cancelamento, reexecução, logs em disco compartilhado (Fase 4) e timeout.
  - [x] Agendamentos recorrentes (diário, semanal, mensal, CRON próprio) com política de *misfire*.
  - [x] RBAC por perfil × ambiente × script, auditoria completa e cadastros com controle de concorrência.
  - [x] Saídas 100% em disco compartilhado (`[storage] output_base_dir`, retenção 730 dias, streaming ZIP/arquivo sem BLOB — Fase 3), persistência de `SSS_WORK_DIR` (`var/<agente>/works/ticket_<id>/`, retenção 365 dias), módulo **Upload** 100% em disco (`tbsss_upload_dirs`, Explorer + CRUD + `SSS_UPLOAD_*`), e governança de instâncias `agente*`/`web*` (Fases 2 e 3).
  - [x] Alta disponibilidade entre agentes: heartbeat, *fencing* e detecção de nó offline.
  - [x] Implantação por roteiro em servidor real (`docs/DEPLOYMENT-SERVER.md`: transferência manual pela equipe, atualização pelo passo 15.1, esquema refeito pelo 15.2 só com autorização), com `crontab`, `sss-ctl.sh` e `sss-update.sh` com retorno.
  - [x] Prefixo físico fixo por ambiente (`a75e3c1`): `tbsdev_` em DEV e `tbsprd_` em PROD, pela regra `SSS_ENV` → `SSS_INSTALL_TYPE` → pasta `<TIPO>` (fora de `PROD`, sempre `tbsdev_`). Decisão 18 (06/11/2026, DEPLOYMENT-SERVER Apêndice A): **uma instalação por tipo no owner `openrisow` do GFPR**:

    | Instalação | Onde | Prefixo | Situação |
    |---|---|---|---|
    | DEV | servidor 3067 | `tbsdev_` | migração do passo 15.3 escrita, ainda não executada |
    | PROD | servidor 3067 | `tbsprd_` | migração do passo 15.3 escrita, ainda não executada |
    | Locais | máquinas de desenvolvimento | `tbsdev_` | só sobem contra o GFPR (bateria Oracle, homologação, ensaio) com o tipo correspondente do 3067 parado, ou enquanto o 3067 estiver no código antigo (`s3dev_`/`s3prd_`); recriar o `tbsdev_` só com o 3067 avisado |

    Os esquemas aposentados `s3dev_`, `s3prd_`, `tbsss_` e `ssdev_` seguem intactos no owner (`SSS_OUTROS_PREFIXOS`); a remoção é manual (DEPLOYMENT-SERVER §15.3.1).
  - [x] Homologação real automatizada no navegador e batimento completo docs × código (30/10/2026): rodada 4 do DEV do 3067 com 356/356 na primeira passada, já com o pacote do batimento (`docs/homologation/SSS_Homologation_Evidence_2026-10-30_r4.docx`).
  - [x] Etapa 1 da configuração de ambientes (`d98a2c2`, 17/12/2026): credenciais de ambiente cifradas no banco (ADR 013), topologia temporária de 2 agentes (`agente0001` sem `CLONE`, `agente0002` com `CLONE`), `[connection_map]` local do agente (troca só o `host:porta` do DSN em memória) e mascarador reforçado (segredos de 1 a 3 caracteres e conexões nas bordas da leitura e do download de logs).
  - [x] Toda automação pelo `Makefile` (hoje 37 alvos, `make help`), com `make test-matrix` nas 4 versões (3.6.0, 3.6.8, 3.6.15 e 3.13.2).
- **Tarefas Pendentes / Em Progresso:**
  - [x] **CR-040 (concluído em 18/12/2026):** configuração no banco com tela web (`docs/architecture/CR-040-settings-in-database.md`; decisões D-C0 a D-C7c). Fases C0 (especificação), C1 (tabela `tbsss_settings`), C2 (`RepoSettings`), C3 (catálogo e serviço), C4 (tela Administração > Configurações) e C5 (agente e web leem na subida e releem sem reiniciar; web sobe sem banco com os padrões, D-C5a) e C6 (papel pelo prefixo do nome; chaves do banco, `[agent]` e `[connection_map]` no arquivo recusam a subida, código 11; pasta de saída e base dos scripts sempre do `[storage]`, D-C6a; arquivos locais do DEV enxugados só na P2, D-C6b) e C7 (caso CT-39 da tela Configurações, manuais e runbook; limites de envio do Upload e dos Arquivos de Scripts relidos sem reiniciar, D-C7c; commit só depois do ensaio, D-C7b) e P2 (recriação autorizada do DEV) feitas; o CT-39 entrou na rodada oficial de 19/12/2026 (861/861). Os processos precisam da tabela `tbsss_settings`.
  - [x] **CR-041 (concluído em 18/12/2026):** ordem de exibição dos scripts (`tbsss_scripts.sort_order`, padrão 100, 0 a 99999; decisões D-S1 a D-S3). Fase S1 (coluna, cadastro, árvore de Rodar um script e disparo, `88f4ad7`), recriação autorizada do DEV (P3) e S2 (conferências no CT-16, manuais e runbook) feitas.
  - [x] **CR-042 (concluído em 18/12/2026):** grupos de execução encadeados (`docs/architecture/CR-042-exec-groups.md`; decisões D-G1 a D-G12, com D-G9 = `CT-41`). Fases G0 (especificação, `3dcbdbe`), G1 (tabelas 21 a 24, `MANAGE_EXEC_GROUPS` e aditivo `04_add_exec_groups`, `38eee35`), P4 (aditivo no DEV do GFPR), G2 (repositórios, `48792ae`), G3 (serviço do cadastro, `be42e24`), G4 (tela do cadastro, `aab8ff8`), G5 (tela da operação, `db629c4`), G6 (avanço no ciclo do orquestrador, `4ee34d7`) e G7 (caso `CT-41`, seção 6.5 do manual do usuário, manuais e runbook, ensaio no DEV 41/41, CT-41 26/26).
  - [x] **CR-043 (concluído em 18/12/2026):** documentos Markdown em HTML na tela (`docs/architecture/CR-043-docs-html.md`; decisões D-M1 a D-M4). Fases M0 (especificação) e M1 (conversor, serviço, tela, `VIEW_TECH_DOCS` como 20ª funcionalidade, aditivo `05_add_view_tech_docs` e `make test-mutation-docs`) feitas, P5 (aditivo aplicado no DEV do GFPR em 18/12/2026, 0 FALHA no `99_validate`) e M2 (caso `CT-40`, ensaio 40/40, seção 6.4 do manual do usuário) também. Entrou entre a G3 e a G4 do CR-042 (D-M2).
  - [x] **CR-044 (concluído em 19/12/2026):** imagens da homologação no manual do usuário, também na tela (`docs/architecture/CR-044-manual-images.md`, agora histórico; decisões D-I1 a D-I5). I0 especificação, I1 conversor, I2 serviço e rota `docs/image` (mutação 40/40), I3 ferramenta `sync_manual_images.py` e 103 imagens em `docs/manual/img/`, I4 `CT-40` com as imagens (`CT-37` com 107 rotas); ensaio do `CT-40` no DEV do 3067 em 19/12/2026 (pacote `2612191828`, `PREPARO CT-40 ENCERRAMENTO`: 11/11, 52/52 e 4/4; `evidence_20261219_3067_dev_cr044`).
  - [x] **Desacoplamento de `SSS_ENTRADA_*` + `script_<id>` + Tela Entradas de Scripts (23–24/12/2026):** removida a criação/bloqueio/sincronização automática de diretórios `SSS_ENTRADA_*` em `tbsss_upload_dirs` (`840d43c`); exibido o código (`id`) do script em **Gestão de Scripts** com criação idempotente de `<input_base_dir>/script_<id>/` (`0750`, `[storage] input_base_dir = var/inputs`, `4a1d815`); adicionada a tela operacional **Entradas de Scripts** (`inputs/*`, `platform/input_area.py`, `services/script_inputs_service.py`), 21ª funcionalidade `SCRIPT_INPUT_ACCESS` (só `ADMINISTRADOR` no seed, aditivo `06_add_script_input_access`), auditoria `SCRIPT_INPUT_*` em `tbsss_scripts`, atalho na edição de script e variável `SSS_SCRIPT_INPUT_DIR` no `sss_context.env` do agente (`b2cabc5`). Homologação automática local de **24/12/2026** sobre o esquema `tbsdev_` limpo no GFPR (51 casos: `PREPARO`, `CT-01`..`CT-47`, novo `CT-49` e `ENCERRAMENTO`, `CT-37` com 113 rotas, `CT-46` com 24 telas): **919/919 verificações OK e 188 figuras** na primeira passada (`docs/homologation/SSS_Homologation_Evidence_2026-12-24.docx`, `dev/others/homologation/evidence_20261224/results.json`). Manuais em `docs/manual/` atualizados com a rodada `20261224` (`MANUAL_DO_USUARIO.md`, 107 imagens em `docs/manual/img/`, `SSS_Manual_do_Usuario.docx`, `MANUAL_CASOS_DE_TESTE_MANUAIS.md`, `SSS_Manual_Casos_de_Teste_Manuais_DEV.docx` e `SSS_Manual_Tecnico_e_DER.docx` com os DERs das 24 tabelas).
  - [x] Bateria completa validada em 24/12/2026 (`b2cabc5`): `make check-all` (0 achados em 202 arquivos), `make test-mutation-docs` (40/40 mortos, 0 sobreviventes), `make test-all` (2.047 OK, 67 pulados do Oracle real) e `make test-matrix` (2.047 OK em 3.6.0, 3.6.8, 3.6.15 e 3.13.2).
  - [x] **Etapa 2 (concluída em 17/12/2026, `1644892`):** vínculo agente ↔ ambiente pelo banco (`tbsss_agent_envs`, 19ª tabela; `MANAGE_AGENT_ENVS`, 17ª funcionalidade, só no `ADMINISTRADOR`; tela Agentes por Ambiente; ação de auditoria `AGENT_ENVS_UPDATE`). O agente relê o vínculo a cada ciclo, sobe ocioso sem vínculo e recusa `[agent] environments` (código 11); `SSS_AGENTES` só com códigos. O v1 sem a tabela é incompatível: banco antigo só com recriação autorizada (o DEV do GFPR já foi recriado).
  - [ ] **Etapa 3:** tratamento da senha da aplicação (`[oracle] password`) e do `[web] cookie_key`.
  - [ ] Executar no 3067 a migração para o prefixo fixo (DEPLOYMENT-SERVER §15.3), com autorização e o SSS parado.
  - [ ] O `init_db` ainda não aplica migrações (`src/sss/cli/migrations/` vazia); a primeira mudança de esquema depois do congelamento da versão 1 traz a `m0002_*`.
  - [ ] Decidir se o charset AL32UTF8 do README §2.2 é exigência ou recomendação: o GFPR é WE8ISO8859P15 e o SSS funciona nele.
  - [ ] Opcional: o `init_db --generate-sql` passar a usar as contas do config nos GRANTs, como o `generate_sql.py --name`.
  - [ ] Rodar `make test-oracle` (bateria Oracle) com o DEV local parado e o DEV do 3067 parado (ou ainda no código antigo), depois da correção das constraints.
  - [ ] Teste real dos três drivers (F8.2) e roteiro E2E com agentes POSIX (F9.2, `docs/prompts/F9_2_e2e.md`).
  - [ ] Trocar a senha da conta Oracle usada no 3067 (apareceu numa conversa) e ajustar os `secrets.cfg`.
  - [ ] Atualizar o `~/sss_pacote/sss_vars.sh` real com o `SSS_AGENTE_HEALTH` em ordem alfabética (modelo do DEPLOYMENT-SERVER).
- **Dívidas Técnicas / Cuidados:**
  - **Riscos aceitos** (README §14):
    - web por HTTP sem TLS na rede interna;
    - scripts com a conta do agente;
    - usuários do seed na senha inicial no 3067 (decisão 15);
    - scripts sem hash nem conferência de dono;
    - interpretador escolhido no disparo e `#!`;
    - processo que escapa do `killpg` por double-fork;
    - segredos curtos conhecidos podem ocultar trechos comuns dos logs;
    - senha de ambiente cifrada é desconhecida do web: impressa isolada por um script, não é reconhecida na leitura do log.
  - **Pontos frágeis — não refatorar sem os testes de arquitetura e de HA:**
    - o laço do agente (`scheduler_loop`): orçamento por ciclo, fence, finalização pendente;
    - o claim em três passos;
    - a coleta de log por offset em caracteres;
    - o `stop_ticket` (exceção 19 C).
  - Dívida de lint e tipos listada no `.flake8` e no `pyproject.toml`: só diminui (`test_quality_debt.py`).
  - `test_ha_agentes_reais` (CRON) pode estourar o prazo sob carga na bateria completa (passa isolado).
  - A bateria Oracle disputa o banco com o DEV local e com o DEV do 3067 (mesmo `tbsdev_` no GFPR, quando ele já roda o prefixo fixo): pare os dois antes (R-23) e confira `find var -maxdepth 2` antes e depois.
  - O 3067 não comporta o Instant Client 19 (exige glibc 2.14); segue com o cliente 12.2, sem `call_timeout`. Ali, as invariantes I3 e I4 dependem da rede e do `SQLNET.EXPIRE_TIME`.

### 5.1 Pendências de código

Comportamento atual, já documentado no README como tal; qualquer mudança só por CR:

- **Rede no desdobro** (README §7.5, passo 8): o erro de rede é contado, mas relançado; a regra **nunca** é pausada por rede, nem na 3ª falha seguida (só erro de banco que não é de rede chega ao `INTERNAL_ERROR`).
- **Avanço depois de `DUPLICATE_OCCURRENCE`** (§7.5, CR-008 R-31): o avanço sem ticket recalcula a decisão com um novo `SYSDATE`, e não usa a `:new_date` do passo 3; se o minuto virou, o `next_date` pode ser outro.
- **Agenda** (§7.7): "será pulada" mede o atraso pela vencida **mais antiga** (o daemon usa a mais recente), e o "Será pausada" só aparece quando não há aviso de sobreposição ("Pode ser pulada").
- **Falha depois do `Popen`** (§8.4, CR-008 R-01): o grupo é encerrado com 10 s entre SIGTERM e SIGKILL (`executor.DEFAULT_GRACE_S`), e não com o `kill_grace_s`.
- **Parada do agente** (§8.11): o `SHUTDOWN` espera até `kill_grace_s + 5` s; o ticket que não terminar fica `RUNNING` e é resolvido pelo startup check da subida seguinte.
- **Releitura do cancelamento** (§8.4, CR-007 R-28): `cancel_requested` é relido uma vez, antes de criar as pastas; o pedido que chega depois fica para a varredura, com o script já iniciado.
- **Perfis antigos após o MERGE** (README §4.3, D.1): num banco em uso, o seed não remove nada; `ADMINISTRATOR`, `OPERATOR_PROD`, `READ_ONLY`, `OPERATOR_HML` e `op.hml` ficam ao lado dos novos, e a limpeza é manual (§11.3).

---

## 6. Mapa Detalhado de Módulos, Esquema Oracle e Documentação

### 6.1 Hierarquia de Camadas e Módulos (`src/sss/`)

A ordem das camadas é verificada estaticamente por AST em `tests/architecture/test_layers.py` (`platform < core < config < persistence < ui < services < web`; `scheduler` acima de `persistence`; `cli` no topo):

| Camada (`src/sss/`) | Módulos Principais | Responsabilidade |
|---|---|---|
| `platform/` | `os_platform/` (`posix.py`), `path_guard.py`, `upload_area.py`, `input_area.py`, `output_area.py`, `log_area.py`, `script_area.py` | Primitivas POSIX isoladas (spawn `start_process` sem shell, grupos de processo, sinais, lock de instância, identidade de PID, locale), guarda de caminhos e interpretadores e operações POSIX em disco dos módulos Upload (Fase 2), Entradas de Scripts (`<input_base_dir>/script_<id>/`), Saídas (Fase 3), Logs de execução (Fase 4) e Arquivos de Scripts. |
| `core/` | `sql_ident.py`, `cron_parser.py`, `recurrence.py`, `params_compiler.py`, `masking.py`, `rbac.py`, `markdown_html.py`, `security.py` | Regras puras sem I/O: registro dos identificadores Oracle (≤ 30 caracteres, prefixo fixo, nome lógico `tbsss_`), CRON de 5 campos, ocorrências e *misfire*, compilação de parâmetros e snapshot, mascaramento de segredos (inclusive curtos) e de conexões, RBAC, conversor Markdown→HTML seguro (CR-043/044) e senha `PBKDF2-HMAC-SHA256` com 200.000 iterações. |
| `config/` | `sss_config.py`, `settings_catalog.py`, `settings_runtime.py`, `app_context.py`, `sss_logging.py`, `log_paths.py` | Leitura e validação de `instance/common.ini` (`[oracle]` e os 5 caminhos base de `[storage]`), `instance/<nome>/config.ini` (prefixo obrigatório `agente*`/`web*`) e `instance/secrets.cfg` (invariantes I1–I4, prefixo pelo ambiente, `[crypto]` e cifra `enc1:` em `encrypt_secret`/`decrypt_secret`), catálogo e aplicação em memória das 26 configurações no banco (`tbsss_settings`, incl. `connection_map`, CR-040), contexto do processo, caminhos de log e saída, e logger por minuto. |
| `persistence/` | `db_conn.py`, `ddl_builder.py`, `repo_errors.py`, `repo_factory.py`, `contracts/` (`repo_agent_envs`, `repo_agents`, `repo_audit`, `repo_catalog`, `repo_exec_groups`, `repo_group_runs`, `repo_param_records`, `repo_rbac`, `repo_schedules`, `repo_settings`, `repo_tickets`, `repo_upload_dirs`, `repo_users`), `oracle/`, `fake/` | Sondagem e conexão adaptativa (Thin → Thick → cx_Oracle), DDL, seed, aditivos (`04`/`05`/`06`) e validação (`ascii_sql` com `UNISTR`), exceções de contrato (`RepoNotFound`, `RepoConflict`, `RepoViolation`, `RepoUnavailable`), escolha do backend e implementações paritárias em Oracle 11gR2 (inclusive os `scheduler_*.py` do agente) e em memória (FAKE). |
| `ui/` | `ui_helpers.py`, `ui_menu.py` | Catálogo de mensagens em duas partes, rótulos de situações e motivos, mascaramento de atores e menu conforme o perfil (incluindo seção AJUDA, CR-043). |
| `services/` | `auth_service.py`, `ticket_service.py`, `schedules_service.py`, `exec_groups_service.py`, `output_browse_service.py`, `upload_explorer_service.py`, `script_inputs_service.py`, `script_files_service.py`, `docs_service.py`, `settings_reload_service.py`, `audit_service.py`, `agents_service.py`, `permissions_service.py`, `admin_crud.py`, `admin_{users,profiles,environments,agent_envs,parameters,param_records,scripts,upload_dirs,settings,exec_groups}_service.py` | Regras das telas: orquestração dos repositórios, RBAC, tradução de `RepoViolation` (constraint lógica `tbsss_*`), exploradores em disco (Upload, Entradas de Scripts, Arquivos de Scripts, Saídas), documentos em HTML, releitura de configurações (CR-040), grupos de execução (CR-042) e auditoria transacional. |
| `scheduler/` | `scheduler_loop.py`, `executor.py`, `env_builder.py`, `upload_dirs_sync.py`, `params_csv_sync.py`, `schedule_expansion.py`, `group_advance.py` | Agente (thread única, prazos monotônicos): startup check, sincronização periódica de `var/<agente>/upload_dirs.env` e `var/<agente>/params.csv` (`0600`, backup `.bkp/` em alteração real com timestamp + PID e retenção configurável em `tbsss_settings`), desdobro dos agendamentos, avanço de grupos de execução (`group_advance.py`), claim, garantia idempotente de `<input_base_dir>/script_<id>/` (`0750`), execução e encerramento escalonado, ambiente limpo do filho em dois canais (`sss_context.env` `0600` em `SSS_CONTEXT_FILE` com `SSS_WORK_DIR`, `SSS_SCRIPT_INPUT_DIR`, `SSS_OUTPUT_DIR`, `SSS_UPLOAD_DIRS_FILE` e `SSS_PARAMS_CSV` + `SSS_PARAM_*` e credenciais apenas em memória no `os.environ`), gravação direta do log integral em disco (`0600`), manutenção de `SSS_OUTPUT_DIR` em disco compartilhado e expurgo periódico de `works/ticket_*` (`365d`), `outputs/.../ticket_*` (`730d`) e logs de execução (`730d`). |
| `web/` | `framework/` (`app`, `errors`, `markup`, `multipart`, `request`, `response`, `routing`, `server`, `session`, `static`, `storage`, `template`), `app/` (`bootstrap`, `context`, `errors`, `security`), `controllers/` (22), `templates/`, `static/` | Servidor HTTP próprio, roteamento, multipart em streaming para disco, sessão em cookie assinado, motor de templates, guarda CSRF/Origin/CSP; 22 controllers (`default`, `tickets`, `logs`, `schedules`, `exec_groups`, `outputs`, `upload`, `inputs`, `script_files`, `docs`, `audit`, `dev`, `admin_users`, `admin_profiles`, `admin_environments`, `admin_agent_envs`, `admin_parameters`, `admin_param_records`, `admin_scripts`, `admin_upload_dirs`, `admin_settings`, `admin_exec_groups`); templates `.html` e `.load`; Bootstrap 5.3.8 e JS/CSS locais. |
| `cli/` | `run_web.py`, `run_scheduler.py`, `init_db.py`, `generate_sql.py`, `generate_environment_seed.py`, `check_env.py`, `health.py`, `probe_driver.py`, `migrations/` (vazia) | Ferramentas de operação chamadas pelos invólucros de `scripts/<nome>.py` (`test_entry_points.py`). |

### 6.2 Esquema do Banco de Dados Oracle (24 Tabelas, 21 Funcionalidades e Vínculo Agente ↔ Ambiente)

* **Dimensões do DDL (`SCHEMA_VERSION = 1`):** 24 tabelas, 24 sequences, 26 triggers, índices explícitos e constraints em 100% ASCII (12 scripts oficiais em `docs/sql/`: `01_deploy_sss`, `02_rollback_sss`, `04_add_exec_groups`, `05_add_view_tech_docs`, `06_add_script_input_access` e `99_validate_deploy` para `openrisow_tbsdev` e `openrisow_tbsprd`), com **zero LOBs**.
* **Perfis e usuários do seed:** perfis `ADMINISTRADOR`, `OPERADOR` e `CONSULTA`; usuários `admin`, `op.prod` e `consulta` (`ddl_builder.seed_users`).
* **As 24 Tabelas** (registro em `src/sss/core/sql_ident.py`, `TABLES`; nome físico `{prefixo}<nome>`, nome lógico `tbsss_<nome>`). Colunas próprias abaixo; 22 tabelas têm também as colunas de registro `created_at`, `created_by`, `updated_at` e `updated_by`, a `audit` só `created_at` e a `control` nenhuma:
  1. `environments` — `id`, `name`, `description`, `connection` (só o DSN), `environment_user`, `environment_password_enc` (token `enc1:`; os dois preenchidos ou nulos juntos, `ck_tbsss_env_cred`), `active`, `is_production`.
  2. `profiles` — `id`, `name`, `description`, `is_admin`, `perm_version`, `active`.
  3. `features` — `id`, `code`, `name`, `module`, `description`, `active`.
  4. `profile_feature` — `id`, `profile_id`, `feature_id`.
  5. `profile_env` — `id`, `profile_id`, `environment_id`.
  6. `scripts` — `id`, `name`, `description`, `script_group` (`VARCHAR2(50 CHAR) NOT NULL`), `category` (`VARCHAR2(50 CHAR) NOT NULL`), `stage` (`VARCHAR2(50 CHAR) NOT NULL`), `sort_order` (`NUMBER(5) DEFAULT 100 NOT NULL`, CR-041), `interpreter`, `path_file`, `param_type`, `max_parallel_env`, `timeout_s`, `active`.
  7. `profile_script` — `id`, `profile_id`, `script_id`.
  8. `script_env` — `id`, `script_id`, `environment_id`.
  9. `users` — `id`, `login`, `name`, `password_hash`, `profile_id`, `failed_attempts`, `locked_until`, `last_login_at`, `password_changed_at`, `session_epoch`, `active`.
  10. `parameters` — `id`, `code`, `param_flag`, `label`, `description`, `component_type`, `options_json`, `default_value`, `validation_regex`, `sensitive`, `active`.
  11. `script_param` — `id`, `script_id`, `parameter_id`, `sort_order`, `required`, `default_value_override`.
  12. `schedules` — `id`, `name`, `script_id`, `environment`, `user_id`, `priority`, `recurrence_type`, `cron_expression`, `run_time`, `week_days`, `month_day`, `params_json`, `start_date`, `end_date`, `next_run_at`, `last_run_at`, `last_ticket_id`, `pause_reason`, `active`.
  13. `tickets` — `id`, `script_id`, `environment`, `requested_by`, `source_ip`, `agent_id`, `process_id`, `process_start`, `script_path`, `interpreter_path`, `interpreter_used`, `status`, `priority`, `cancel_requested`, `status_reason`, `parent_ticket_id`, `schedule_id`, `submitted_params`, `return_code`, `scheduled_at`, `started_at`, `heartbeat_at`, `finished_at`.
  14. `agents` — `id`, `code`, `hostname`, `daemon_pid`, `version`, `environments`, `platform`, `script_base_dir`, `status`, `started_at`, `heartbeat_at`, `critical_config`.
  15. `audit` — `id`, `actor`, `source_ip`, `action`, `entity`, `entity_id`, `detail`.
  16. `control` — `id`, `schema_version`, `version_applied_at`, `version_applied_by`.
  17. `upload_dirs` — `id`, `code`, `name`, `path`, `allow_upload`, `allow_download`, `allow_delete`, `active`.
  18. `param_records` — `id`, `group_code`, `active`, `sort_order`, `description`, `val_01` a `val_10`.
  19. `agent_envs` — `id`, `agent_code`, `environment_id` (UK `agent_code` + `environment_id`; FK para `environments` com `ON DELETE CASCADE`).
  20. `settings` — `id`, `scope`, `setting_key`, `setting_value` (UK `scope` + `setting_key`; CK do escopo `GLOBAL`, `agente*` ou `web*`; sem FK e sem seed; CR-040, gravada só pela tela Configurações e lida pelo agente e pelo web desde a C5).
  21. `exec_groups` — `id`, `name`, `description`, `active` (UK `name`; CR-042, grupos de execução).
  22. `exec_group_steps` — `id`, `group_id`, `step_order`, `script_id`, `environment`, `on_failure` (`STOP`/`CONTINUE`), `params_json` (UK `group_id` + `step_order`; FK para o grupo com `ON DELETE CASCADE`).
  23. `group_runs` — `id`, `group_id`, `status`, `priority`, `requested_by`, `source_ip`, `current_step`, `step_count`, `started_at`, `finished_at` (índice único funcional de uma execução `RUNNING` por grupo, D-G3).
  24. `group_run_steps` — `id`, `run_id`, `step_order`, `script_id`, `environment`, `on_failure`, `submitted_params`, `ticket_id`, `status` (`WAITING`, `QUEUED`, `SUCCESS`, `FAILED`, `CANCELLED`).
* **As 21 Funcionalidades (`features`, seed):**
  * Operação (`OPERATION`): `EXEC_SCRIPT`, `VIEW_LOGS`, `CANCEL_TICKET`, `DOWNLOAD_OUTPUT`, `UPLOAD_ACCESS`, `SCRIPT_INPUT_ACCESS`.
  * Administração e Governança (`ADMIN`): `MANAGE_USERS`, `MANAGE_PROFILES`, `MANAGE_ENVIRONMENTS`, `MANAGE_AGENT_ENVS`, `MANAGE_SCRIPTS`, `MANAGE_SCRIPT_FILES`, `MANAGE_PARAMETERS`, `VIEW_PARAM_RECORDS`, `MANAGE_PARAM_RECORDS`, `MANAGE_SCHEDULES`, `MANAGE_UPLOAD_DIRS`, `MANAGE_SETTINGS`, `MANAGE_EXEC_GROUPS`, `VIEW_TECH_DOCS`, `VIEW_AUDIT` (`ddl_builder.FEATURE_CATALOG`). O manual do usuário na tela (CR-043) não exige funcionalidade.
* **Mapeamento Padrão de Processos × Ambientes:**
  * `web0001` → servidor web da instalação.
  * Vínculo inicial (README §12.1; seed `ddl_builder.DEFAULT_AGENT_ENVS` em `tbsss_agent_envs`), alterável pela tela Agentes por Ambiente sem reiniciar o agente:
    * `agente0001` → `GFPREPROD` (ambientes sem `CLONE`);
    * `agente0002` → `CLONE1`, `CLONE2`, `CLONE6` e `CLONE7` (paralelismo de cada um pelo `max_parallel_jobs` da tela Configurações, padrão 8).
  * O `config.ini` do agente tem só `[app] name` (CR-040 C6; `[agent]`, inclusive `environments`, é recusada, código 11); `SSS_AGENTES` do `sss_vars.sh` e o padrão do `bin/sss-install.sh` trazem só os códigos. Seed, instalador e `instance/exemplos/` são conferidos por `test_deployment_doc.py`.

### 6.3 Catálogo Completo da Pasta `docs/`

* **Manuais Principais (`docs/*.md`):**
  * `docs/DEPLOYMENT.md` — manual geral normativo de implantação e operação em produção (validado por `test_deployment_doc.py`).
  * `docs/DEPLOYMENT-SERVER.md` — runbook passo a passo para implantação em servidor único (`web0001` + `agente0001`/`agente0002`, pelo `SSS_AGENTES` só com códigos) e Apêndice A com histórico de decisões do servidor `brtlvlty3067sl`.
  * `docs/DEV_ENVIRONMENT.md` — guia do ambiente de desenvolvimento local: pré-requisitos e compilação dos Pythons 3.6, ferramentas de lint e tipos no 3.11 (`DEV_PYTHON`), assets herméticos, `check_env`, servidor de desenvolvimento, testes, árvore `scripts_ambiente/`, Oracle real e usuários padrão.
  * `docs/HOMOLOGATION_RUNBOOK.md` — roteiro de homologação manual e automatizada (o `results.json` de cada rodada é versionado, por exceção no `.gitignore`).
  * `docs/UTILITY_SCRIPTS.md` — catálogo das ferramentas e scripts utilitários.
  * `docs/ADMIN_CRUD_PATTERN.md` — padrão arquitetural das 5 telas administrativas.
* **Planos de execução (`docs/explain/`):** 6 planos EXPLAIN reais das consultas dos repositórios Oracle, históricos (19–20/10/2026, prefixo físico `tbsss_` e driver Thin; leia `TBSSS_*` como `{prefixo}`): `AUDIT_AGENTS.md`, `CATALOG.md`, `RBAC_USERS.md`, `SCHEDULES.md` e `TICKETS.md` (agregados da F7.3) e `SCHEDULER.md` (repositório do agente, F8.3a).
* **Histórico de Change Requests (`docs/architecture/`):**
  * `CR-001` a `CR-005`: separação web/daemon, somente Oracle 11gR2 com driver adaptativo, catálogo de parâmetros, linguagem simples em duas partes, agente somente POSIX e logs por minuto.
  * `CR-006` a `CR-010`: colunas de auditoria nas 21 tabelas, hardening de HA/fencing/orçamento (`SCHEMA_VERSION`), fechamento da revisão R2, reserva da pasta `internal` e variáveis `SSS_*` dos scripts.
  * `CR-011` a `CR-015`: retirada de hash/dono de script e de credencial em parâmetro, pasta de saída (`SSS_OUTPUT_DIR` + BLOB zip), índice e busca de fila escalável, pasta de entrada (`SSS_INPUT_DIR`) e padronização de nomes em inglês.
  * `CR-016` a `CR-020`: código e banco em inglês (`CR-016a..e`), melhorias de UX no catálogo/menu/disparo (`CR-017`, `CR-018`), pasta de trabalho (`SSS_WORK_DIR`, `CR-019`) e telas de Saídas e Entrada via banco (`CR-020a..d`).
  * `CR-021` e `CR-022`: remoção completa do `web2py` e do Alpine.js com framework próprio (`CR-021a..f`) e reorganização no pacote `src/sss/` com portões `flake8` + `mypy` estrito (`CR-022a..b9`).
  * `CR-023` a `CR-027`: `script_base_dir` e caminhos relativos, interpretador informado no disparo ou `#!`, simplificação dos interpretadores (`python3`, `python`, `sh`, `bash`) e ordem de precedência (digitado → `#!` → cadastro).
  * `CR-028` a `CR-035`: estrutura `instance/<nome>/` e `var/<nome>/` com `sss-update.sh`, obrigatoriedade de `--name`/`--config`, retirada do purge e criação do `sss-keepalive.sh`, correções de `check_env`/`init_db`/`generate_sql` e simplificação de uma conta de SO e uma conta Oracle por servidor (`CR-032`).
  * `CR-036` a `CR-039`: alertas no lugar de bloqueios extremos (`CR-036`), Pasta de Arquivos só em disco (`files/<ambiente>/<script>/{inputs,outputs}`, `CR-037`), CR-036 e CR-037 no PROD (`CR-038`) e PROD com um agente por ambiente, com ensaio e homologação (`CR-039`).
  * `CR-040` (concluído): configuração no banco (`tbsss_settings`) com a tela Configurações; caso de homologação `CT-39`.
  * `CR-041` (concluído): ordem de exibição dos scripts (`tbsss_scripts.sort_order`, padrão 100); conferências no `CT-16`.
  * `CR-042` (concluído): grupos de execução encadeados, avançados pelo ciclo do orquestrador do agente; caso de homologação `CT-41`.
  * `CR-043` (concluído): documentos Markdown (manual do usuário, `README.md` e `AGENTS.md`) em HTML na tela, menu AJUDA e `VIEW_TECH_DOCS`; caso de homologação `CT-40`.
  * `CR-044` (concluído): imagens da homologação no manual do usuário em HTML (`docs/manual/img/`, rota `docs/image/<nome>`, ferramenta `sync_manual_images.py`); conferências no `CT-40`.
  * `DEPLOYMENT-history.md` — arquivo histórico de revisões anteriores do guia de implantação.
* **Scripts SQL para o DBA (`docs/sql/`):**
  * 2 conjuntos (`tbsdev` e `tbsprd`, owner `openrisow`) × 6 arquivos = 12 scripts oficiais: `01_deploy_sss_<owner>_<prefixo>.sql`, `02_rollback_sss_<owner>_<prefixo>.sql`, `04_add_exec_groups_<owner>_<prefixo>.sql`, `05_add_view_tech_docs_<owner>_<prefixo>.sql`, `06_add_script_input_access_<owner>_<prefixo>.sql` e `99_validate_deploy_<owner>_<prefixo>.sql` (ex.: `01_deploy_sss_openrisow_tbsdev.sql`), gerados por `make sql-all` em ASCII puro (`UNISTR`). O `make sql-env-seed` grava também em `docs/sql/` o `03_seed_environment_credentials_<owner>_<prefixo>.sql` (usernames e tokens `enc1:`, nunca a chave nem senha em claro); hoje nenhum está no repositório.
* **Roteiros de Fases e Evidências de Homologação (`docs/prompts/` e `docs/homologation/`):**
  * `docs/prompts/` (`00_INDEX.md`, `F0_1_environment_skeleton.md` a `F9_2_e2e.md`, `UI_FREEZE.md`) — prompts históricos de construção incremental do SSS.
  * `docs/homologation/*.docx` e `*.md` — relatórios e evidências de homologação automatizada (mais recente: `SSS_Homologation_Evidence_2026-12-24.docx`, rodada local completa de 51 casos, 919/919 e 188 figuras, incluindo `CT-49` Entradas de Scripts; `results.json` em `dev/others/homologation/evidence_20261224/`).

