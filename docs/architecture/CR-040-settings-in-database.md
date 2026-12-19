# CR-040: configuração no banco, com cadastro na tela web

| Campo | Valor |
|---|---|
| Status | **Encerrado** em 2026-12-18: fases C0 (este documento, `a96a224`), C1 (tabela no registro e no SQL gerado, `0b6435b`), C2 (`RepoSettings` no FAKE e no Oracle, `8e62ce5`), C3 (catálogo, validação, serviço, `MANAGE_SETTINGS` e `SETTINGS_UPDATE`, `18e0091`), C4 (tela, menu e rotas no CT-37, `9fa2425`), C5 (leitura na subida e releitura sem reiniciar, `474f526`), C6 (papel pelo prefixo e recusas com código 11, `e3d8be1`), C7 (caso de homologação CT-39, manuais e runbook, `03702e3`) e P2 (recriação autorizada do DEV) concluídas; o CT-39 passou na rodada oficial de 19/12/2026. Este documento é histórico; o README e o AGENTS descrevem o código |
| Origem | Pedido do responsável pelo produto (18/12/2026): levar para o banco toda configuração e parametrização possível do SSS, com cadastro e gerenciamento por tela web, deixando em arquivo só o mínimo necessário para subir |
| Decisões | D-C1 = A, D-C2 = B, D-C3 = B, D-C4a = B, D-C4b = A, D-C5 = B, regra do padrão sem cadastro, D-C0 = A, D-C5a = A, D-C5b = A, D-C6a = A e D-C6b = A (todas de 18/12/2026, §1) |
| Precedência | Enquanto o CR-040 estiver em andamento, o README e o AGENTS descrevem o **código atual**. Cada fase leva a sua parte deste documento para o README e o AGENTS no mesmo commit do código (§9). Ao fim da C7, este documento vira histórico |

## 1. Decisões

| Decisão | Escolha | Resumo |
|---|---|---|
| D-C1 | **A** | Catálogo no código e tabela chave-valor. O catálogo (§3) define, para cada chave, o escopo, o tipo, a faixa, o padrão e quando o valor passa a valer. A tabela `tbsss_settings` (§4) guarda só o valor. O boot e a tela validam pela mesma função |
| D-C2 | **B** | Nova exceção na versão 1 do esquema: `tbsss_settings` entra na instalação limpa (20 tabelas) e `SCHEMA_VERSION` continua `1`, sem migração. Um banco v1 existente sem a tabela fica incompatível e só é recriado com autorização operacional (o GFPR e o 3067 nunca sem pedido explícito) |
| D-C3 | **B** | Chave que foi para o banco e ainda aparece no `config.ini` ou no `common.ini` recusa a subida com o código 11, e a mensagem aponta a tela Configurações (o mesmo tratamento do `[agent] environments` na Etapa 2) |
| D-C4a | **B** | O papel do processo vem do prefixo do nome (`agente*` = agente, `web*` = web), no Python, no `sss-ctl.sh` e no `sss-keepalive.sh`. O `max_parallel_jobs` vai para o banco, por agente. A seção `[agent]` deixa de existir, também no web |
| D-C4b | **A** | Os caminhos ficam no arquivo: `[storage]` do `common.ini`, com sobrescrita por processo no `[storage]` do `config.ini`. `[agent] output_dir` e `[agent] script_base_dir` saem (código 11, apontando o `[storage]`). A tela só mostra os caminhos. Motivo: o administrador do servidor decide quais pastas o SSS toca; o administrador da aplicação ajusta comportamento. A pasta de log também precisa existir antes de haver banco |
| D-C5 | **B** | Tudo vale sem reiniciar: o agente relê a cada ciclo e o web relê com cache curto. Cada chave passa a valer no próximo uso (coluna "Vale a partir de" do §3) |
| Padrão sem cadastro | regra do usuário | Sem a linha no banco, vale o padrão do catálogo, sem erro e sem aviso. A tabela pode começar vazia; nada precisa ser cadastrado para o sistema funcionar |
| Tela explícita | regra do usuário | A tela lista todos os parâmetros configuráveis, mesmo sem cadastro. Ela diz de forma explícita que um parâmetro não configurado segue o valor padrão do sistema, e mostra esse valor (§5) |
| D-C5a | **A** | Web com o banco fora do ar na subida: sobe com os padrões do catálogo, avisa (WARN) e lê os valores na primeira requisição depois que o banco voltar (cache de 30 s). Com o banco no ar, valor inválido recusa a subida (código 11) |
| D-C5b | **A** | Entre a C5 e a C6 valem só o banco ou o padrão: o valor de uma chave migrada que ainda estiver no `config.ini` ou no `common.ini` é ignorado, com um WARN na subida que lista as chaves e aponta a tela (a recusa com código 11 vem na C6). O `[agent] max_parallel_jobs` continua obrigatório no arquivo do agente só como sinal do papel, até a C6. Depois da recriação do banco (P2), os ajustes que o DEV tinha em arquivo (`env_passthrough`, `connection_map` e `log_level` `DEBUG` dos agentes) são cadastrados pela tela |
| D-C6a | **A** | Ponto P1: os efeitos das pastas vazias deixam de existir. Todo agente recebe `SSS_OUTPUT_DIR` e uma pasta base dos scripts, sempre do `[storage]` (`output_base_dir`, `script_base_dir`); vazio ou omitido vale o padrão (`var/outputs`, `scripts_ambiente`) |
| D-C6b | **A** | Os `instance/agente0001`, `agente0002`, `web0001` e o `instance/common.ini` do DEV local não mudam na C6: são enxugados com a P2 (com autorização), depois de cadastrar pela tela o `env_passthrough`, o `connection_map` e o `log_level` `DEBUG` dos agentes e o `log_level` `DEBUG` do web, com cópia antes |
| D-C7a | **A** | O caso de homologação da tela Configurações é o CT-39; a homologação minuciosa H3 a H8 passa a CT-40 a CT-46 (renumeração só do plano) |
| D-C7b | **A** | A C7 é implementada antes do ensaio; o ensaio do CT-39 roda depois da P2 (autorizada à parte), e o commit da C7 só vem depois do ensaio passar |
| D-C7c | **A** | Defeito da C5 corrigido dentro da C7: o `UploadExplorerService` e o `ScriptFilesService` guardavam o limite de envio da subida; agora releem o valor em vigor a cada uso (`set_max_bytes`), como o `AuthService` |
| D-C0 | **A** | Este documento é a especificação; o README acompanha o código fase a fase, para os testes que comparam o README com o código (`test_config.py`, tabela do §12.1; `test_db_schema.py`, §10) ficarem verdes em todo commit |

Regras de desenho aprovadas com o plano C0 a C7:
* **Escopo fixo por chave:** cada chave tem um escopo só (`GLOBAL`, por agente ou por nó web).
* **Sem herança:** uma chave por agente não herda de `GLOBAL`; ou tem a linha do agente, ou vale o padrão.
* **Voltar ao padrão:** a tela apaga a linha.
* **Permissão:** funcionalidade nova `MANAGE_SETTINGS`, no seed só no perfil `ADMINISTRADOR` (o catálogo passa de 17 para 18 funcionalidades).

## 2. O que fica em arquivo (bootstrap)

| Arquivo | Fica | Motivo |
|---|---|---|
| `instance/common.ini` | `[oracle] user`, `dsn`, `owner`, `driver_mode`, `call_timeout_ms` | Necessários para conectar. O `call_timeout_ms` vale já na primeira chamada e continua no `critical_config` |
| `instance/common.ini` | `[storage] shared_base_dir`, `output_base_dir`, `log_base_dir`, `script_base_dir` | Caminhos (D-C4b). Cada processo pode sobrescrever no `[storage]` do próprio `config.ini` |
| `instance/agente*/config.ini` | `[app] name` | Identidade e papel (D-C4a). Opcionais: `[oracle]`, `[storage]` e `[logging] log_dir`, como sobrescrita |
| `instance/web*/config.ini` | `[app] name`, `[web] allowed_origins` | Identidade e papel; `allowed_origins` é a proteção CSRF ligada ao proxy e dá a porta ao `sss-ctl.sh`. Opcionais: `[oracle]`, `[storage]` e `[logging] log_dir` |
| `instance/secrets.cfg` | `[oracle] password`, `[web] cookie_key`, `[crypto] master_key` | Segredo não vai para o banco (README §4.1); a única exceção continua sendo o `enc1:` da senha de ambiente |
| `instance/env.sh` e ambiente | `SSS_IC_DIR`, `ORACLE_HOME`, `SSS_TZ`, `SSS_LOCALE`, `PYTHON`, `SSS_ENV` | Lidos pelo shell antes do Python, ou necessários antes do primeiro SQL (prefixo `tbsdev_`/`tbsprd_`) |

Continuam como estão: os valores fixos no código (`sss_config.FIXED`, CR-032 D2), as chaves ignoradas com aviso (`IGNORED_KEYS`, `IGNORED_SECTIONS`) e as renomeadas recusadas (`RENAMED_KEYS`).

Exemplos finais (fase C6):

```ini
; instance/agente0001/config.ini
[app]
name = agente0001
```

```ini
; instance/web0001/config.ini
[app]
name = web0001

[web]
allowed_origins = http://sss.empresa.local:8000
```

## 3. Catálogo das chaves no banco

Cada chave tem também, no catálogo, um nome simples e uma descrição em português para a tela (§5), definidos na C3. Os tipos, as faixas e os padrões são os de hoje (`sss_config.SCHEMA`), salvo o nome `log_level`, que substitui `[logging] level` para a chave ficar única sem a seção. "Vale a partir de" é o próximo uso depois que o processo relê o valor (§6).

### 3.1 Escopo `GLOBAL` (todos os processos)

| Chave | Origem hoje | Padrão | Faixa / formato | Quem usa | Vale a partir de |
|---|---|---|---|---|---|
| `misfire_policy` | `[agent]` (e o `[agent]` parcial do web) | `RUN_ONCE` | `RUN_ONCE` ou `SKIP` | agente e web | próximo desdobro; próxima abertura da tela de agendamentos |
| `script_timeout_s` | `[agent]` | `604800` | 1 a 9.999.999 | agente | próximo ticket iniciado (o `timeout_s` do script continua vencendo) |
| `log_dir_min_free_mb` | `[agent]` | `1024` | 0 a 1.048.576 (0 desliga) | agente | próxima checagem antes do claim |
| `upload_dirs_max_backups` | `[agent]` | `100` | inteiro `>= 1` | agente | próxima sincronização do `upload_dirs.env` |
| `upload_dirs_sync_interval_seconds` | `[agent]` | `30` | inteiro `>= 1` | agente | próximo ciclo |
| `params_max_backups` | `[agent]` | `100` | inteiro `>= 1` | agente | próxima sincronização do `params.csv` |
| `params_sync_interval_seconds` | `[agent]` | `30` | inteiro `>= 1` | agente | próximo ciclo |
| `work_dir_retention_days` | `[storage]` | `365` | 1 a 3.650 | agente | próxima limpeza de pastas |
| `output_retention_days` | `[storage]` | `730` | 1 a 3.650 | agente | próxima limpeza de pastas |
| `log_retention_days` | `[storage]` | `730` | 1 a 3.650 | agente | próxima limpeza de pastas |
| `upload_max_size_mb` | `[storage]` | `15360` | 1 a 1.048.576 | web | próximo envio no módulo Upload |
| `script_upload_max_size_mb` | `[storage]` | `1024` | 1 a 1.048.576 | web | próximo envio em Arquivos de Scripts |
| `log_level` | `[logging] level` | `INFO` | `DEBUG`, `INFO`, `WARN`, `ERROR` | agente e web | próximo registro de log |
| `app_log_max_bytes` | `[logging]` | `10485760` | 1.024 a 1.073.741.824 | agente e web | próxima troca de arquivo do log da aplicação |
| `max_local_log_size_bytes` | `[logging]` | `52428800` | 1.024 a 10.737.418.240 (só alerta, CR-036 D1) | agente | próximo ticket iniciado |
| `session_idle_timeout_s` | `[web]` | `1800` | 1 a 86.400 | web | próxima requisição |
| `session_max_hours` | `[web]` | `12` | 1 a 168 | web | próxima requisição (sessões além do novo limite expiram) |
| `login_max_attempts` | `[web]` | `5` | 1 a 99 | web | próxima tentativa de login |
| `login_lockout_s` | `[web]` | `900` | 1 a 86.400 | web | próximo bloqueio |

### 3.2 Escopo por agente (o escopo é o nome `agente*`)

| Chave | Origem hoje | Padrão | Faixa / formato | Vale a partir de |
|---|---|---|---|---|
| `max_parallel_jobs` | `[agent]` (obrigatória) | `8` (o do instalador) | 1 a 999 | próxima abertura de vagas; baixar o número não interrompe o que roda, só deixa de abrir vagas |
| `env_passthrough` | `[agent]` | vazio | lista CSV, sem as variáveis bloqueadas nem as chaves fixas do README §8.6 | próximo ticket iniciado |
| `python_isolated` | `[agent]` | `false` | `true` ou `false` | próximo ticket iniciado |
| `child_umask` | `[agent]` | `0027` | `^[0-7]{2,3}[2367]$` | próximo ticket iniciado |
| `extra_path` | `[agent]` | vazio | diretórios absolutos separados por `:` | próximo ticket iniciado |
| `connection_map` | seção `[connection_map]` | vazio | regras `origem=destino` separadas por `,`; cada lado `host:porta` com as regras de hoje (README §12.1: host ASCII, porta 1 a 65535, origem sem repetição) | próximo ticket iniciado |

### 3.3 Escopo por nó web (o escopo é o nome `web*`)

| Chave | Origem hoje | Padrão | Faixa / formato | Vale a partir de |
|---|---|---|---|---|
| `trusted_proxies` | `[web]` | vazio | lista CSV, como hoje | próxima requisição |

## 4. Tabela `tbsss_settings` (20ª tabela, exceção D-C2 na versão 1)

* **Colunas:** `id NUMBER(10)` (sequence e trigger `_bi`, como as demais), `scope VARCHAR2(30 CHAR) NOT NULL`, `setting_key VARCHAR2(64 CHAR) NOT NULL`, `setting_value VARCHAR2(1000 CHAR) NOT NULL`, `created_at DATE DEFAULT SYSDATE NOT NULL`, `created_by VARCHAR2(40 CHAR) NOT NULL`, `updated_at DATE`, `updated_by VARCHAR2(40 CHAR)` (colunas de registro, CR-006).
* **Abreviação:** `stg` (`sq_tbsss_settings`, `tr_tbsss_stg_bi`, `pk_tbsss_settings`).
* **Restrições:**
  * UK `uk_tbsss_stg_scope_key (scope, setting_key)`;
  * CK `ck_tbsss_stg_scope`: `scope = 'GLOBAL'` ou `REGEXP_LIKE(scope, '^(agente[a-z0-9_-]{0,24}|web[a-z0-9_-]{0,27})$')`, a regra dos nomes na subida;
  * CK `ck_tbsss_stg_upd` (colunas de registro).
* **Sem LOB e sem índice além da PK e da UK.** O escopo entra pelo nome, sem FK para `tbsss_agents`: a linha pode existir antes da primeira subida do agente, como em `tbsss_agent_envs`.
* **Valor vazio não é gravado:** "vazio" é o padrão das chaves de lista, e voltar a ele apaga a linha.
* **Seed:** nenhuma linha. O seed só inclui a funcionalidade `MANAGE_SETTINGS` e o vínculo dela com o `ADMINISTRADOR`.
* **Privilégios:** web com `SELECT`, `INSERT`, `UPDATE`, `DELETE` e `SELECT` na sequence; agente com `SELECT`.

## 5. Tela Configurações (`admin_settings`, `MANAGE_SETTINGS`)

* **Menu:** Administração > Configurações. Sem `MANAGE_SETTINGS`, `403` em todas as rotas.
* **Parâmetros explícitos (pedido do usuário, 18/12/2026):** a tela lista **todas** as chaves do catálogo (§3) de cada escopo, inclusive as que não têm linha no banco. Só as chaves do catálogo podem ser cadastradas; não há campo de chave livre.
* **Texto fixo no topo da tela:** "Estes são os parâmetros do sistema que podem ser configurados por aqui. Um parâmetro que não for configurado segue o valor padrão do sistema, mostrado em cada linha."
* **`admin_settings/index` (GET):** lista agrupada por escopo.
  * Global.
  * Cada agente conhecido: os de `tbsss_agents`, os de `tbsss_agent_envs` e os que já têm linha.
  * Cada nó web que já tem linha, mais o nó atual.
  * Um campo para outro código `agente*` ou `web*`, validado pela mesma regra da CK.
* **Colunas de cada chave:**
  * nome simples e descrição, em português;
  * a chave técnica;
  * o valor padrão do sistema;
  * o valor em vigor;
  * a situação: "Não configurado: segue o padrão do sistema (`<valor>`)" ou "Configurado", com quem alterou e quando;
  * a faixa aceita;
  * "Vale a partir de".
* **Formulário de uma chave:** mostra o padrão do sistema ao lado do campo. Para chave configurada, o botão "Voltar ao padrão" diz o valor que vai passar a valer.
* **Quadro "Arquivos" (só leitura):** os caminhos em vigor do `[storage]`, o `[oracle]` sem senha e o `allowed_origins` do nó web atual. Dos agentes, o que eles publicam em `tbsss_agents` (hoje o `script_base_dir`).
* **`admin_settings/form` (GET):** recebe o escopo e a chave.
* **`admin_settings/save` (POST):** valida pela mesma função do boot (§6) e usa versão otimista (o valor lido, ou a ausência de linha). Conflito: a mensagem padrão de conflito, sem gravar.
* **`admin_settings/reset` (POST):** "Voltar ao padrão"; apaga a linha, com a mesma versão otimista.
* **Hermético:** sem `<script>` inline, sem `style=` e sem atributo de evento (AGENTS §2.3). A tela entra na tabela de rotas do CT-37.

## 6. Leitura, validação e recusa

* **Função única de validação**, no catálogo junto do `sss_config`, usada pelo boot, pela releitura e pelo serviço da tela.
* **Ordem de leitura de um valor:** linha do escopo da chave; sem linha, o padrão do catálogo.
* **Boot do agente e do web**, depois de conectar e conferir a versão do esquema (README §8.12 passo 6):
  * lê de uma vez as linhas do escopo `GLOBAL` e do próprio nome;
  * valor inválido: CRITICAL com escopo, chave e motivo, e a subida é recusada com o código 11;
  * linha com chave fora do catálogo: WARN, e a linha é ignorada.
* **Releitura:**
  * o agente relê a cada ciclo do laço, numa consulta só, como o vínculo de ambientes (Etapa 2, D5);
  * o web relê com cache de 30 segundos por processo.
* **Valor inválido na releitura** (gravado por fora da tela): o processo mantém o último valor válido e grava um WARN, uma vez por chave e valor.
* **Banco indisponível na releitura:** valem os últimos valores lidos, sem novo erro além dos que o laço já registra.
* **Log de boot:** até a primeira leitura, o nível e o tamanho do log da aplicação são os padrões do catálogo.
* **`critical_config`** passa a ser só `call=<call_timeout_s>`: a `misfire_policy` vem do banco e é a mesma para todos.

## 7. Arquivos enxutos (recusa com código 11, D-C3)

* **Papel pelo prefixo do nome:** `agente*` é agente, `web*` é web, e outro nome recusa a subida (código 11).
  * O agente aceita as seções `[app]`, `[oracle]`, `[storage]` e `[logging]`; o web aceita essas e `[web]`.
  * `[web]` no config do agente é recusada; `[agent]` em qualquer config, também, salvo quando só tem chaves ignoradas (essas continuam só com aviso).
* **Chaves que foram para o banco:** recusadas com o código 11 e a mensagem "configure na tela Administração > Configurações (CR-040)". São todas as chaves do §3 nas seções de origem:
  * `[agent]` `max_parallel_jobs`, `script_timeout_s`, `misfire_policy`, `log_dir_min_free_mb`, `env_passthrough`, `python_isolated`, `child_umask`, `extra_path`, `upload_dirs_max_backups`, `upload_dirs_sync_interval_seconds`, `params_max_backups` e `params_sync_interval_seconds`;
  * `[logging]` `level`, `app_log_max_bytes` e `max_local_log_size_bytes`;
  * `[web]` `session_idle_timeout_s`, `session_max_hours`, `login_max_attempts`, `login_lockout_s` e `trusted_proxies`;
  * `[storage]` `work_dir_retention_days`, `output_retention_days`, `log_retention_days`, `upload_max_size_mb` e `script_upload_max_size_mb`;
  * a seção `[connection_map]`.
* **`[agent] output_dir` e `[agent] script_base_dir`:** recusadas com o código 11 e a mensagem "use [storage] output_base_dir / script_base_dir".
* **`sss-ctl.sh` e `sss-keepalive.sh`:** decidem o papel pelo prefixo do nome, sem ler o arquivo.
* **`sss-install.sh`:** deixa de gravar `[agent]`, `SSS_MAX_PARALLEL` e os blocos `[environment:X]` com `CHANGE_ME` no `secrets.cfg`.
* **`sss_vars.sh`:** perde o `SSS_MAX_PARALLEL` e a variável sem uso `SSS_PORTA_DEV`. As outras cinco que o código não lê (`SSS_SERVIDOR`, `SSS_CONTA`, `SSS_NOMES_AGENTES`, `SSS_OUTROS_PREFIXOS`, `SSS_AGENTE_HEALTH`) ficam, porque os comandos do `DEPLOYMENT-SERVER.md` as usam (conferência do servidor, laços dos agentes, `health.py`, esquemas aposentados).

## 8. Auditoria e RBAC

* **`MANAGE_SETTINGS`:** nova funcionalidade, a 18ª do catálogo. No seed, só no `ADMINISTRADOR`.
* **Ação `SETTINGS_UPDATE`:**
  * entidade `tbsss_settings`, `entity_id` nulo;
  * `detail` `<escopo> <chave>: <antes> -> <depois>`, com `padrao (<valor>)` quando não há linha;
  * exemplo: `agente0001 max_parallel_jobs: padrao (8) -> 4`, e na volta `agente0001 max_parallel_jobs: 4 -> padrao (8)`;
  * gravada na mesma transação da alteração; a seta é ASCII (decisão D-H2a);
  * gravar o mesmo valor não grava nem audita.
* **Escrita e consulta:** só a tela grava. O agente só lê, e consultar não audita.

## 9. Fases e partes do README e do AGENTS

| Fase | Entrega | README / AGENTS no mesmo commit |
|---|---|---|
| C0 | Este documento e notas curtas de "CR-040 em andamento" | README §10 e §12.1 (nota); AGENTS (nota); CLAUDE.md, GEMINI.md e PROJECT_CONTEXT.md |
| C1 (feita) | `tbsss_settings` no `sql_ident` e no `ddl_builder`; `init_db`, `generate_sql`; v1 com 20 tabelas. O banco instalado continua com 19 até a recriação autorizada (P2), que precisa vir antes de a C2 ou a C5 entrarem em uso | README §9.2 (abreviação `stg`), §10 (tabela 20) e §11.1; AGENTS §4.16 (exceção D-C2) |
| C2 (feita) | `RepoSettings` no FAKE e no Oracle (listar, gravar, apagar e auditar na mesma transação); bateria Oracle real em `test_repo_settings_oracle.py`, só com owner descartável | README §2.5 se o contrato do repositório mudar |
| C3 (feita) | Catálogo (`src/sss/config/settings_catalog.py`, com nome simples, descrição, faixa e "Vale a partir de" de cada chave), validação única com texto canônico, `admin_settings_service`, `MANAGE_SETTINGS` no seed | README §4.3 (18 funcionalidades), §4.4 (`SETTINGS_UPDATE`); AGENTS §8 |
| C4 (feita) | Tela, menu e rotas no CT-37. O texto canônico ganhou o limite de 1.000 caracteres da coluna, e o `bool` virou escolha `true`/`false` na tela | README §2.4.3 |
| C5 (feita) | Leitura no boot e releitura (agente por ciclo, web com cache); `critical_config` só com `call`. Módulos `settings_runtime` (lógica pura) e `settings_reload_service` (web); `scheduler_queue.settings` no agente | README §8.12 (passos 6 a 8) e §7.4 |
| C6 (feita) | Papel pelo prefixo, recusas do §7, instalador, `sss-ctl.sh`, `sss-keepalive.sh`, modelos de `instance/exemplos/`, `DEPLOYMENT*.md`, `instance/*/config.ini` do DEV local (adiado para a P2, D-C6b); roteiro de migração no DEPLOYMENT §18.3 | README §12.1 (tabela de chaves de arquivo e tabela do catálogo) e §12.2; AGENTS (papel pelo prefixo, chaves no banco) |
| C7 (feita) | Caso de homologação da tela, CT-39 (D-C7a): padrão sem cadastro, gravação, voltar ao padrão, valor fora da faixa, efeito sem reiniciar (limite do Upload), auditoria e `403`; as rotas já estão no CT-37 desde a C4. Manuais do usuário, técnico e de casos, roteiro e runbook sem as chaves antigas de arquivo. Correção dos limites de envio relidos sem reiniciar (D-C7c). Commit só depois do ensaio, que roda após a P2 (D-C7b) | runbook e manual de casos; README §2.4.3 (limites do Upload e dos Arquivos de Scripts) e AGENTS §4.19 |

Toda fase fecha com `make check-all`, `make test-architecture`, `make test-all`, `git diff --check` e o relatório §9 do AGENTS. A partir da C5 também roda `make test-matrix`. Commit e push só com autorização, uma fase por vez.

## 10. Pontos em aberto (decididos na fase indicada, um por vez)

| # | Ponto | Fase |
|---|---|---|
| P1 | Hoje `[agent] output_dir =` vazio desliga o `SSS_OUTPUT_DIR` de um agente, e `[agent] script_base_dir =` vazio aceita só caminho absoluto. Com as duas chaves fora (D-C4b), decidir se o mesmo efeito vem do `[storage]` vazio no config do agente ou se deixa de existir | C6: decidido, D-C6a (deixa de existir) |
| P2 | Quando recriar o banco do DEV local (GFPR, compartilhado) e o do 3067/PROD para a v1 com 20 tabelas (D-C2); até lá, o DEV local segue no código anterior | depois da C6, com autorização |
| P3 | Testes Oracle reais (`SSS_TEST_ORACLE=1`): hoje não autorizados; o veredito da parte de banco é "NÃO TESTADO" até a liberação | C1 a C5 |
| P4 | Testes de mutação: o `Makefile` não tem alvo hoje; entram só se pedidos | qualquer fase |
