# SSS — Guia de Implantação e Operação (Linux/Unix)

Guia para instalar, operar e investigar falhas do SSS **lendo os logs**, por quem não participou do desenvolvimento. Vale para servidores POSIX (Linux e Unix, CR-005) sem acesso à internet.

O README.md é a especificação. Quando este guia e o README divergirem, vale o README; avise a equipe para corrigir o guia.

**O cenário do guia (CR-032, D15):** sem administrador. **Um usuário do sistema operacional** e **um usuário de banco** fazem tudo: sem root, sem `sudo` e sem `systemd`; os processos ficam no ar pelo `cron` da própria conta. Há só DEV e PROD, com o **mesmo comportamento** (CR-032, D11); a diferença é a pasta `<TIPO>` e o que se pode desenvolver no DEV. O registro do que saiu daqui (instalação anterior ao CR-028, notas daquele formato e os registros de servidores antigos) está em `docs/architecture/DEPLOYMENT-history.md`.

**Roteiro por servidor:** para instalar num servidor concreto, use o modelo `docs/DEPLOYMENT-SERVER.md`. Os valores do servidor ficam num arquivo `sss_vars.sh`, e os passos seguem este guia; o Apêndice A dele é o servidor `brtlvlty3067sl`.

**Marcas de validação:**
* **[ensaiado]:** executado a partir do pacote extraído (F9.1d, 2026-10-21; CR-031, 2026-10-27) contra o Oracle de homologação (GFPR).
* **[não ensaiado]:** sintaxe conferida, mas ainda não executado. Valide antes de usar em produção.

---

## 1. Visão geral

### 1.1 Componentes

```text
 usuários ── HTTP(S) ──> nó web (run_web.py, bin/sss-web.sh) ──────────────────┐
                                                                           ├──> Oracle (owner do esquema, tabelas tbsdev_* em DEV e tbsprd_* em PROD)
 cron ──> sss-keepalive.sh ──┐                                             │
 cron ──> health.py ──────────┼──> agente (bin/sss-scheduler.sh) ───────────┘
                             │       └── script do usuário (com a conta do agente)
```

* **Nó web:** telas, cadastros e disparo de tickets. Não executa scripts.
* **Agente:** daemon (`scripts/run_scheduler.py`) que desdobra os agendamentos, reserva os tickets (claim), executa os scripts com a própria conta (CR-032, D7: sem `sudo` nem helper), coleta o log e mantém o heartbeat. Pode haver vários agentes, no mesmo servidor ou em outros; cada ticket roda em um só.
* **Keepalive** (`bin/sss-keepalive.sh`, CR-030) e **saúde** (`scripts/health.py`): chamados pelo `cron` da conta. Não há purge: a limpeza é manual (README §11.3, §12).

### 1.2 Contas

| Conta | Para quê | Onde fica a senha |
|---|---|---|
| Conta do sistema operacional (uma só) | Roda o web, os agentes, o keepalive, o `health.py` e os scripts | — |
| Conta de banco (uma só) | Dona do esquema e conta da aplicação: web e agentes (CR-032, D11: a conta igual ao owner é aceita) | `[oracle] password` do `instance/secrets.cfg` |
| Contas dos bancos dos scripts | Cada ambiente tem a sua; os scripts as recebem pelas variáveis do README §8.6 | `tbsss_environments` (senha em `enc1:`) ou fallback legado `[environment:<NOME>]` do `instance/secrets.cfg` |

O `health.py` usa a conta do processo do `--name` (CR-032, D8: não há papel monitor). Contas separadas por papel (web e agente) no mesmo servidor precisam ter a mesma senha, porque o `secrets.cfg` tem um só `[oracle] password` (CR-032, D20); os privilégios delas estão no README §11.1 e saem do gerador de scripts SQL (§5.2).

### 1.3 Ordem do procedimento

```text
 1. Requisitos ......................... §2     9. Scripts cadastrados ........... §9
 2. Pacote ............................. §3    10. Subida e parada .............. §10
 3. Conta, pastas e roteiro ............ §4    11. Validação pós-subida ......... §11
 4. Banco ............................... §5    12. Limpeza manual ............... §12
 5. Driver Oracle ...................... §6    13. Monitoração .................. §13
 6. Configuração ....................... §7    14. Logs ......................... §14
 7. Pastas dos processos ............... §8    15. Problemas e soluções ......... §15
                                               16 a 20. Rotações, backup, atualização, checklist, desinstalação
```

**Convenções:**
* Todos os comandos rodam com a conta do SSS, na `<RAIZ>`, salvo indicação.
* **`<RAIZ>`** = `/portaloptrib/TESHUVA/SSS/<TIPO>/script_scheduling_service`, com `<TIPO>` = `DEV` ou `PROD`. A estrutura dentro da raiz é **idêntica** nos dois (CR-028, D1); o `<TIPO>` aparece na tela e no log de subida (CR-032).
* **Processos e nomes (CR-028):** cada processo tem um nome, o mesmo em todo lugar: `web0001`, `web0002`... para os nós web e `agente0001`, `agente0002`... para os agentes. O nome do agente é o `agent_id`, **único em toda a instalação** (não repita um número em outro servidor).

**Estrutura de pastas (CR-028)**, igual em DEV e PROD:

```text
<RAIZ>/                                 # dono: a conta do SSS
├── bin/  scripts/  src/  docs/         # código: trocado a cada atualização (bin/sss-update.sh, §18)
├── AGENTS.md  README.md  SHA256SUMS
├── instance/                           # PRESERVADO na atualização
│   ├── exemplos/                       # modelos (vêm no pacote)
│   ├── common.ini  secrets.cfg         # do servidor: [oracle] comum (D18) e segredos (D14)
│   ├── env.sh                          # opcional (0600): variáveis de runtime (Oracle 12c, Python 3.8, locale; §10.5)
│   ├── web0001/      config.ini        # do nó web
│   ├── agente0001/   config.ini        # ambientes sem CLONE
│   └── agente0002/   config.ini        # ambientes cujo nome contém CLONE
├── var/                                # PRESERVADO; de preferência numa partição própria (§4.3)
│   ├── web0001/      logs/  tmp/
│   ├── agente0001/   logs/  works/
│   ├── agente0002/   logs/  works/
│   ├── outputs/      base padrão [storage] output_base_dir (disco compartilhado entre web e agentes, Fase 3)
│   ├── shared/       base padrão [storage] shared_base_dir para Diretórios de Upload (Fase 2)
│   └── update/<data>/                  # sss-retorno-<data>.tar.gz e SHA256SUMS do sss-update.sh
└── scripts_ambiente/                   # PRESERVADO: scripts dos ambientes (script_base_dir padrão)
```

| Caminho | Conteúdo | Modo | Origem no `config.ini` |
|---|---|---|---|
| `<RAIZ>` | Pacote extraído (código) | `0750` | — |
| `<RAIZ>/instance/common.ini` | O `[oracle]` comum a todos os processos do servidor (CR-032, D18) | `0640` | — |
| `<RAIZ>/instance/secrets.cfg` | Segredos do servidor, um arquivo só (CR-032, D14) | `0600` | — |
| `<RAIZ>/instance/env.sh` | Variáveis de runtime do servidor (Oracle 12c, Python 3.8 e locale; opcional, preservado na atualização, §10.5) | `0600` | — |
| `<RAIZ>/instance/<nome>/config.ini` | Configuração do processo (sem segredos) | `0640` | — |
| `<RAIZ>/var/<nome>/works` / `tmp` | Trabalho do agente (`works`: trava, `.stop`, pastas dos tickets) e temporário multipart do web (`tmp`) | `0700` | do nome |
| `<RAIZ>/var/logs` | Base padrão (`[storage] log_base_dir`) de logs em disco compartilhado (execução `730` dias + internos `internal/app/<instância>/`) | `0750` | `[storage] log_base_dir` (ou `[logging] log_dir`) |
| `<RAIZ>/var/outputs` | Base padrão (`[storage] output_base_dir`) das saídas em disco compartilhado (CR-012 / Fase 3; retenção padrão `730` dias) | `0755`; abaixo, `0700` | `[storage] output_base_dir` (ou `[agent] output_dir`) |
| `<RAIZ>/var/shared` | Base padrão (`[storage] shared_base_dir`) para caminhos relativos em Diretórios de Upload (`tbsss_upload_dirs`, Fase 2; README §5.10 e §5.11) | `0750` | `[storage] shared_base_dir` |
| `<RAIZ>/var/<web>/tmp` | Temporário dos envios multipart do web acima de 1 MiB (módulo Upload, Fase 2) | `0700` | sempre do nome (sem chave) |
| `<RAIZ>/scripts_ambiente` | Scripts dos ambientes | `0755` (criada pelo agente); `utilitarios/`: pastas `0555`, arquivos `0444`, `.py`/`.sh` `0555` (§3) | padrão de `[storage] script_base_dir` (CR-040) |

Tudo pertence à conta do SSS. As pastas saem do nome do processo, sem precisar escrevê-las, e são criadas na subida (CR-028, D5; CR-032, D12; README §12.1). Uma chave escrita no `config.ini` vale no lugar do padrão; escrita vazia (ex.: `output_dir =`) desliga a função.

---

## 2. Requisitos

| Item | Requisito |
|---|---|
| Sistema operacional | Linux x86_64 ou outro Unix POSIX (CR-005). Validado em Oracle Linux 6.9 e Ubuntu 24.04 |
| Python | **3.6.0 ou superior** (referência de produção: 3.6.8). Só a biblioteca padrão, mais o driver Oracle. Não use `pip install` no servidor |
| Driver Oracle | `python-oracledb` (`< 2.0` no Python 3.6; `2.x` no 3.7+) e `cx_Oracle 8.3` como contingência, **pré-instalados** pela infraestrutura (AGENTS §2.2), com o **Oracle Instant Client 19.x**. A biblioteca `cryptography` não é usada. O padrão é `driver_mode = auto` (Thin → Thick → cx_Oracle, §6): sem `cryptography`, o Thin não sobe e a cadeia segue para o Thick |
| Oracle Instant Client 19 | **Obrigatório se algum banco for 11g** (o modo Thin não conecta ao 11g: `DPY-3010`); recomendado sempre, como contingência da cadeia de driver (§6). Registrado no `ldconfig` (ou no `SSS_IC_DIR`). Outro cliente que conecte ao banco (ex.: o 12.2 completo do 3067 com o banco 19c) só gera aviso (README §2.3) |
| Banco | Oracle 11gR2 (11.2.0.4) ou superior, charset AL32UTF8, servidor **sem horário de verão** (UTC recomendado) e NTP em modo *slew* em todas as instâncias (README §7.1) |
| Rede | Dos nós web e agentes até o listener Oracle. Dos usuários até a porta do web, quando ele atende num endereço da rede (§10.4) |
| Relógio dos servidores | NTP ativo. O fuso vem de `SSS_TZ` no launcher (§10) |
| Ferramentas | `tar`, `sha256sum`, `curl` e o `cron` da conta |

---

## 3. Pacote de implantação [ensaiado]

O pacote é gerado na máquina de desenvolvimento, a partir de uma cópia **limpa** do repositório. Uma árvore de trabalho sempre tem `__pycache__` e o `secrets.cfg` local, e o `package.py` a recusa (README §12.2).

```bash
# na máquina de desenvolvimento, no commit a implantar
mkdir -p /tmp/sss-limpo && git archive HEAD | tar -x -C /tmp/sss-limpo
python3 /tmp/sss-limpo/tools/package.py --source /tmp/sss-limpo --out-dir /tmp/sss-dist
# esperado: "Pacote: .../sss-<versao>.tar.gz" e "SHA256SUMS: .../SHA256SUMS"; código 0
```

Na máquina de desenvolvimento, `make package` faz o mesmo (cópia do `HEAD` por `git archive` e `package.py`) e grava em `.bkp/pacote_<data>/` os cinco arquivos de levar ao servidor (abaixo) e o `COMMIT` (usado no CR-035), que fica na máquina de desenvolvimento.

Desde 30/10/2026, o `make package` (e o `make package-local`, a partir dos arquivos locais) gravam na mesma pasta os cinco arquivos de levar ao servidor: o `sss-<versao>.tar.gz` com o id do pacote em `src/sss/BUILD` (o commit curto, ou a data e a hora no `package-local`; a versão aparece como `1.0.0-dev+<id>` no log, na tela Agentes e no rodapé), o `utilitarios.tar.gz` (os scripts de exemplo do seed, com as entradas em `scripts_ambiente/utilitarios/<arquivo>`; o `package.py` não leva `scripts_ambiente/`), o instalador `sss-install.sh` (cópia do `bin/sss-install.sh`), o `sss_vars.sh` (o primeiro que existir: o de `SSS_VARS=<arquivo>`, o `./sss_vars.sh` da raiz (versionado, sem senhas) ou o de `~/sss_pacote`, para o roteiro `docs/DEPLOYMENT-SERVER.md`) e o `SHA256SUMS` de todos. Sem o `sss_vars.sh` de origem, o pacote sai sem ele (aviso `[!] Sem sss_vars.sh`). O `make package-local` grava também o `ORIGEM` (de onde veio o pacote: a pasta local e a data, e o commit de base com as mudanças locais; no lugar do `COMMIT`), fora do `SHA256SUMS`; leve-o junto.

O `package.py` fica em `tools/` desde o CR-022b2 (antes, `scripts/`): é ferramenta de build e não vai no pacote. Ensaiado de novo no CR-021f3, já sem web2py: o `package.py` não grava `__pycache__` na cópia que empacota (antes, o próprio `__pycache__` recusava o pacote). Com código 1, a saída diz o que foi recusado ("Pacote recusado:" e uma linha por problema, com arquivo e linha, nunca o valor). O caso comum é um `password` ou `cookie_key` que não é `CHANGE_ME` no `instance/exemplos/secrets.cfg.example`.

Leve os cinco arquivos (`sss-<versao>.tar.gz`, `utilitarios.tar.gz`, `sss-install.sh`, `sss_vars.sh` e `SHA256SUMS`; no `package-local`, também o `ORIGEM`) ao servidor e confira. Na **primeira instalação**:

```bash
# com a conta do SSS, na pasta onde estão os arquivos
sha256sum -c SHA256SUMS                                     # esperado: "<arquivo>: OK" para cada um
mkdir -p /portaloptrib/TESHUVA/SSS/<TIPO>                    # se ainda nao existir
cd /portaloptrib/TESHUVA/SSS/<TIPO>                          # a pasta de cima da <RAIZ>
tar -xzf <pasta do pacote>/sss-<versao>.tar.gz
mv sss-<versao> script_scheduling_service                    # a <RAIZ>
chmod 0750 script_scheduling_service                         # o tar segue o umask (0755 com 022); §1.3 pede 0750
cd script_scheduling_service && sha256sum -c --quiet SHA256SUMS && echo "conteúdo confere"
ls                                                          # esperado: AGENTS.md README.md SHA256SUMS bin docs instance scripts src
```

Depois, instale os utilitários. Os **únicos** scripts pré-cadastrados nos SQLs (`01_deploy_sss_<owner>_<prefixo>.sql`, em DEV e PROD) são os **14 utilitários** de `scripts_ambiente/utilitarios/` (§9), já empacotados integralmente no `utilitarios.tar.gz` junto com o módulo auxiliar `sss_context.py` (15 arquivos no total). Em uma instalação limpa usando apenas os scripts pré-cadastrados no banco, **nada mais de `scripts_ambiente/` precisa ser copiado** para o servidor; scripts adicionais (como `operacional/executor_scripts/executor_scripts.py` ou `diagnostico/` para homologação) só são levados ao servidor se cadastrados manualmente pela tela.

```bash
# na <RAIZ>; as entradas do tar já começam por scripts_ambiente/utilitarios/ (sem --strip-components)
tar -xzf <pasta do pacote>/utilitarios.tar.gz -C <RAIZ>
find scripts_ambiente/utilitarios -type d -exec chmod 0555 {} +
find scripts_ambiente/utilitarios -type f -exec chmod 0444 {} +
find scripts_ambiente/utilitarios -type f \( -name '*.py' -o -name '*.sh' \) -exec chmod 0555 {} +
ls scripts_ambiente/utilitarios | wc -l                    # esperado: 15 (14 do seed SQL + sss_context.py)
```

**Modos (padrão oficial, o mesmo no DEPLOYMENT-SERVER e no UTILITY_SCRIPTS):** `scripts_ambiente/` com `0755` (o agente a cria assim); dentro de `scripts_ambiente/utilitarios/`, pastas `0555`, arquivos `0444` e `.py`/`.sh` `0555`; o resto da árvore fica com o modo de quem instala (o agente exige apenas a permissão mínima de leitura `R_OK` no arquivo real do script — permissões adicionais não impedem). Para extrair de novo, devolva antes a escrita à conta (`chmod -R u+w scripts_ambiente/utilitarios`).

Nas **atualizações** seguintes, não extraia por cima: use o `bin/sss-update.sh` (§18), que preserva `instance/`, `var/` e `scripts_ambiente/`.

**Atalho para instalação limpa em 1 comando (`bin/sss-install.sh`):** o pacote gerado por `make package` / `make package-local` já inclui o instalador `sss-install.sh` na própria pasta do pacote (junto com `sss-*.tar.gz`, `utilitarios.tar.gz`, `sss_vars.sh` e `SHA256SUMS`). Em uma instalação do zero, basta rodar `./sss-install.sh` dentro da pasta do pacote: ele confere o `SHA256SUMS`, extrai a aplicação e os utilitários com os modos oficiais, gera toda a árvore `instance/` (`common.ini`, `env.sh`, `secrets.cfg` com `cookie_key` aleatória, `[crypto] master_key` vazia e `CHANGE_ME` nas senhas, `web*` e `agente*`) e recusa sobrescrever instalações existentes sem `--force`. Os agentes saem de `SSS_AGENTES`, só com os códigos (padrão `agente0001 agente0002`, §7.1); o formato antigo `nome:AMBIENTE` é recusado (código 2) antes de qualquer alteração, porque os ambientes de cada agente vêm do banco. Com a `master_key` vazia, DEV e PROD usam a chave padrão do código (`DEFAULT_CRYPTO_MASTER_KEY`, README §4.1) e avisam com WARN na subida; em servidor compartilhado (3067, PROD), preencha-a com chave própria, que tem de ser a mesma que gerou os tokens `enc1:` já gravados no banco (por exemplo, o `03_seed` do §7.2). O instalador grava também um bloco `[environment:<NOME>]` com `CHANGE_ME` por ambiente: preencha ou apague esses blocos, que são fallback legado (o par cadastrado no banco tem precedência). Depois, basta preencher as senhas em `instance/secrets.cfg`, rodar `check_env.py` e subir com `bin/sss-ctl.sh start`.

O pacote só tem o `bin/` e a aplicação (o código, os templates e os estáticos ficam em `src/sss/`, CR-022b): sem web2py (CR-021f), sem `src/sss/web/controllers/dev.py`, sem o FAKE (`src/sss/persistence/fake/`), sem testes e sem `docs/homologation/` (evidências e manual de homologação, que ficam no git; CR-033, D3: o pacote tem cerca de 3 MB). O servidor web é o `scripts/run_web.py` da própria aplicação, e a raiz `/` leva ao login.

---

## 4. Conta, pastas e roteiro

### 4.0 Roteiro de instalação (um usuário de SO e um de banco) [ensaiado no CR-031]

1. **Pacote (§3)** extraído na `<RAIZ>` com a conta do SSS.
2. **Banco (§5):** a conta única é a **dona do esquema**. Não há GRANT a aplicar (pule o `03_grants`); o `init_db.py --name agente0001` precisa de `--real-schema`, porque o esquema não é descartável: sem ele, o `init_db` só aceita o esquema descartável dos testes (`SSS_TEST_DSN`, `SSS_TEST_OWNER` com prefixo `SSS_TEST_` e `SSS_TEST_SCHEMA_DISPOSABLE=1`) e sai com 1 antes de qualquer DDL (README §11.1).
3. **Configuração (§7):** um `instance/common.ini` com o `[oracle]` (conta única, DSN, owner e `driver_mode`; o prefixo das tabelas é fixo pelo ambiente, §10.5), um `instance/secrets.cfg` com `[oracle] password`, `[web] cookie_key` e `[crypto] master_key`, além de blocos `[environment:<NOME>]` somente como fallback legado, e um `instance/<nome>/config.ini` por processo, com `[app] name` igual ao nome da pasta.
4. **Pastas:** nada a fazer. Na subida, cada processo cria as que faltarem em `var/<nome>/` (o web, `var/<web>/tmp`), e só o agente cria a pasta base `scripts_ambiente/` (CR-032, D12), com uma linha `pasta criada` no log para cada pasta do agente (o `log_dir` é criado sem essa linha).
5. **Subida e permanência (§10.6):** `bin/sss-keepalive.sh` no `crontab` da conta, com `@reboot` e a cada 5 minutos.
6. **Monitoração (§13)** e **limpeza manual (§12, README §11.3)** pelo mesmo `crontab`.

O bloco do `crontab` sai do `bin/sss-ctl.sh cron install`, rodado na raiz com o `sss_vars.sh` carregado (README §12.2, `docs/DEPLOYMENT-SERVER.md` passo 14). Ele acrescenta ao `crontab` da conta só o bloco deste tipo, sem duplicar, e guarda uma cópia em `var/crontab_sss/crontab_sss.txt`; `cron remove` o retira. `cron show` mostra o bloco sem instalar. Exemplo do que ele gera (o `PATH` começa pela pasta do `PYTHON`; `ORACLE_HOME`, `SSS_IC_DIR`/`LD_LIBRARY_PATH`, `SSS_TZ` e `SSS_LOCALE` só aparecem se estiverem definidos):

```text
# --- SSS PROD --- (sss-ctl.sh, gerado em 2026-10-30 11:45)
PYTHON=/usr/bin/python3
SSS_TZ=America/Sao_Paulo
PATH=/usr/bin:/usr/local/bin:/usr/bin:/bin
SSS_IC_DIR=/opt/oracle/instantclient_19_27
LD_LIBRARY_PATH=/opt/oracle/instantclient_19_27
@reboot      cd /portaloptrib/TESHUVA/SSS/PROD/script_scheduling_service && bin/sss-keepalive.sh web0001:18000 agente0001 agente0002
*/5 * * * *  cd /portaloptrib/TESHUVA/SSS/PROD/script_scheduling_service && bin/sss-keepalive.sh web0001:18000 agente0001 agente0002
*/5 * * * *  cd /portaloptrib/TESHUVA/SSS/PROD/script_scheduling_service && $PYTHON scripts/health.py --name agente0001 > var/agente0001/logs/health.txt 2> var/agente0001/logs/health.err
# --- fim SSS PROD ---
```

* **Processos e porta:** saem do `instance/` da raiz (todos os agentes; o `health.py` olha o primeiro em ordem alfabética, e ele vê todos os agentes e ambientes) e da porta da primeira URL do `[web] allowed_origins`.
* **Acesso direto por HTTP (§10.4):** o web sobe só em `127.0.0.1`, a menos que `SSS_WEB_HOST` esteja definida quando se roda o `cron install` (e o `start`): com `SSS_WEB_HOST=0.0.0.0`, a linha fica `web0001:0.0.0.0:18000`. Guarde a `SSS_WEB_HOST` no `sss_vars.sh` para o `start` e o `cron install` usarem o mesmo endereço.
* **Limpeza (§12):** o `sss-ctl.sh` não gera. Se quiser automatizar, acrescente a linha **fora** das marcas `# --- SSS ... ---` (o `cron remove` só tira o bloco do SSS), começando por listar:

```text
15 2 * * *   cd <RAIZ> && find var/logs/internal/app -mindepth 6 -maxdepth 6 -type d -mtime +30 -print
```

* **Risco aceito (README §14):** os scripts rodam com a mesma conta do agente e podem ler o `secrets.cfg`, o `common.ini`, os `config.ini` e os logs do SSS, além de alterar o código. Quem cadastra um script tem o poder dessa conta. E a conta do banco, sendo a dona do esquema, pode alterar qualquer objeto dele.
* **Comportamento único (CR-032, D11)**, o mesmo em DEV e PROD:

| Item | Como fica |
|---|---|
| Conta Oracle | Pode ser a dona do esquema; guarde a senha como a do dono do esquema |
| Segredos | Um `secrets.cfg` por servidor (§7.2); `[crypto] master_key` é comum a web e agentes. O banco vence o fallback legado. Agente recusa ambiente com DSN sem credencial completa em nenhuma fonte |
| Cookie de sessão | `Secure` só quando a requisição chega por HTTPS; com acesso por HTTP, o cookie vai sem `Secure` |
| Origem | `allowed_origins` e a do próprio `Host` da requisição |
| Scripts dentro da raiz | Recusados, salvo `scripts_ambiente/` e `dev/` onde ela existe; o pacote não leva `dev/`, então não crie essa pasta na `<RAIZ>` |
| `init_db.py` | Recusa um esquema que não é descartável sem `--real-schema` (§4.0, item 2; README §11.1) |

* **Ambiente na tela (CR-028, D12; CR-032):** a faixa "Ambiente ... — dados e execuções não produtivos", o rodapé, o `[DEV]` no título da aba e a cor do cabeçalho vêm do nome da pasta `<TIPO>` acima da raiz. Em `PROD` a faixa não aparece; o cabeçalho tem outra cor só em `DEV`. O web e o agente registram na subida `ambiente da instalacao: <TIPO> (<raiz>); [oracle] de <arquivo>`.
* A tela de DEV (`/dev/...`) não existe numa instalação feita pelo pacote, que não leva o `dev.py` (§3).

### 4.1 Raiz compartilhada por vários servidores [não ensaiado]

A mesma `<RAIZ>` pode ser montada em vários servidores (pasta de rede) e servir a vários agentes e webs em cada um, com os mesmos fontes, o mesmo `common.ini`, o mesmo `secrets.cfg` e o mesmo `scripts_ambiente/`. Não é preciso uma pasta por servidor: cada processo tem as suas pastas porque elas saem do nome (`instance/<nome>/`, `var/<nome>/`). Exemplo:

```text
<RAIZ>/instance/common.ini, secrets.cfg      # comuns a todos os servidores
<RAIZ>/instance/web0001/                     # roda no servidor A
<RAIZ>/instance/agente0001/  agente0002/     # rodam no servidor A
<RAIZ>/instance/agente0003/                  # roda no servidor B
<RAIZ>/instance/agente0004/  agente0005/     # rodam no servidor C
```

Regras:

1. **Nome único por processo** em toda a instalação (`agente0001`, `agente0002`...; `web0001`, `web0002`...). Dois processos com o mesmo nome dividiriam `var/<nome>/`.
2. **Cada agente roda sempre no mesmo servidor, e só no cron dele.** O `crontab` de cada servidor lista só os seus nomes (no exemplo, `bin/sss-keepalive.sh agente0003` só no servidor B). O keepalive só enxerga os processos da própria máquina: com o mesmo nome no cron de dois servidores, os dois tentam subir o agente; o banco recusa o segundo (`agent_id` duplicado, código 16, §15.1), mas o keepalive insiste a cada 5 minutos.
3. **Não mude um agente de servidor com ticket rodando.** Na subida, o agente procura os processos órfãos dos seus tickets só na máquina local. Para trocar de servidor: `bin/sss-keepalive.sh --pause <nome>` e `bin/sss-stop.sh <nome>` no servidor antigo (a parada termina os tickets), tire o nome do cron dele, ponha no cron do novo e só então `--resume`.
4. **Atualização com tudo parado em todos os servidores.** O `bin/sss-update.sh` troca o código de todos de uma vez, e a conferência de "processo do SSS rodando" que ele faz é local. Antes de atualizar (§18.1), pause e pare os processos de **todos** os servidores, não só os do servidor em que você roda o comando.
5. **Credenciais efetivas dos ambientes.** Para cada ambiente servido com DSN, configure o par no cadastro de Ambientes ou mantenha um bloco legado `[environment:<NOME>]`. O par completo do banco tem precedência; par parcial ou ausência das duas fontes impede o agente de subir. A ausência do bloco legado é válida quando o cadastro do banco contém o par completo.
6. **A mesma conta, com o mesmo UID, em todos os servidores.** As pastas de runtime são `0700`/`0750` e o `secrets.cfg` (recomendado `0600`) precisa ser legível pela conta do processo: com UIDs diferentes, o acesso falha e a subida é recusada (código 12 ou 13, §15.1).
7. **Webs com nome e porta próprios.** Dois webs no mesmo servidor precisam de portas diferentes (`web0001:0.0.0.0:18000`, `web0002:0.0.0.0:18001` no keepalive); o `[web] allowed_origins` de cada um traz a URL pela qual os usuários chegam a ele.

* **Trava de instância em pasta de rede:** a trava (`flock` em `var/<nome>/works/sss-<nome>.lock`) pode não valer entre máquinas num NFS. Com nomes únicos e a regra 2, isso não acontece; se acontecer (o mesmo nome em dois servidores), o banco barra o `agent_id` duplicado, mas a instância recusada já terá apagado um `.stop` pendente do agente legítimo e regravado o PID na trava: confira a regra 2 antes de pedir uma parada.
* **Desempenho:** os logs dos tickets e o log da aplicação ficam sob `[storage] log_base_dir` (padrão `var/logs`, ou `[logging] log_dir`); numa pasta de rede lenta, prefira boa latência (§4.3).

### 4.2 Conta do sistema operacional

O SSS **recusa rodar como root** (os launchers saem com código 1 e o agente com o código 10). Use a conta que já existe no servidor; ela é dona da `<RAIZ>` inteira. Não há usuário de execução por ambiente, `sudo` nem helper (CR-032, D7); linhas antigas `exec_users`, `exec_work_dir` e `helper_path` no `config.ini` só geram aviso.

### 4.3 Partição dos logs (CR-008, R-25)

A pasta compartilhada de logs (`[storage] log_base_dir`, padrão `<RAIZ>/var/logs`, ou `[logging] log_dir`) e a `<RAIZ>/var/` ficam de preferência num **sistema de arquivos próprio**, separado de `/`, dimensionado para a retenção de logs de execução (`log_retention_days = 730` dias) e saída (`output_retention_days = 730` dias).

O agente para de fazer claim com menos de `[agent] log_dir_min_free_mb` livres (padrão 1.024 MB; linha `DISCO_LOG` no log, §15). O monitoramento corporativo deve alertar antes, por exemplo com 80% de uso.

### 4.4 Permissões que o SSS cria

O launcher aplica `umask 077`. O próprio SSS cria:
* pastas de log com `0750` (todos os níveis: `internal/`, `app/`, ano, mês, dia, hora e minuto);
* log da aplicação com `0640`;
* log de execução de cada ticket com `0600`.

---

## 5. Banco Oracle

### 5.1 Pré-requisitos do banco

* **Fuso e relógio:** servidor de banco sem horário de verão e NTP em *slew* (README §7.1). O SSS usa o `SYSDATE` como relógio de todas as decisões.
* **Sessões mortas:** `SQLNET.EXPIRE_TIME = 1` no `sqlnet.ora` do servidor de banco, para derrubar sessões perdidas que seguram lock.
* **Estatísticas:** job automático de estatísticas ativo para o esquema. O plano das consultas da fila depende delas (CR-013).
* **Espaço:** dimensione os LOBs pelo §5.5.

### 5.2 Scripts SQL e contas por papel [ensaiado no GFPR: ciclo 02 → 01 → 99]

Os três scripts saem do mesmo registro de identificadores, com o owner do `[oracle]` e o prefixo fixo do ambiente (`tbsprd_` em PROD, `tbsdev_` em DEV, §10.5). `--prefix` aceita só `tbsdev_` ou `tbsprd_`; outro valor sai com código 2, sem gravar nada. Com contas separadas por papel, os GRANTs saem com elas (`--grants-to`); com a conta única, que é a dona do esquema, não há GRANT:

```bash
# na máquina de desenvolvimento ou num servidor com o pacote
cd <RAIZ>
python3 scripts/generate_sql.py --config instance/web0001/config.ini --grants-to web=sss_web,agent=sss_agente
# gera docs/sql/01_deploy_sss_<owner>_<prefixo>.sql, 02_rollback_sss_<owner>_<prefixo>.sql, 99_validate_deploy_<owner>_<prefixo>.sql e 03_grants_sss_<owner>_<prefixo>.sql
```

Os scripts saem só com ASCII (decisão 16 A): os textos com acento do seed vão em `UNISTR(...)`, e o resultado no banco é o mesmo com qualquer `NLS_LANG` do SQL*Plus. Não converta nem edite o arquivo com acentos.

O DBA revisa o `01` (ou a saída de `python3 scripts/init_db.py --name agente0001 --dry-run`, que imprime o DDL sem conectar) **antes** de executar. Depois:

```sql
-- 1a chamada do sqlplus, como a conta dona do esquema: o 01 termina com EXIT
SPOOL /tmp/sss_01_deploy.log
@docs/sql/01_deploy_sss_openrisow_tbsprd.sql
```

```sql
-- 2a chamada do sqlplus, só leitura
SPOOL /tmp/sss_99_validate.log
@docs/sql/99_validate_deploy_openrisow_tbsprd.sql
SPOOL OFF
EXIT
```

* O `01` e o `99` vão em **duas** chamadas do `sqlplus`: o `01` termina com `EXIT`, e um `@99` na mesma sessão nunca roda. O `docs/DEPLOYMENT-SERVER.md` (passo 9) tem os comandos completos, com o pedido de senha.
* O `01` para no primeiro erro (`WHENEVER SQLERROR EXIT FAILURE ROLLBACK`): sai com código diferente de zero e sem a linha `Implantacao do SSS concluida com sucesso!` (só ASCII, decisão 16 A). Com o `01` interrompido, rode o `02` antes de aplicá-lo de novo. O `02` e o `99` seguem com `WHENEVER SQLERROR CONTINUE`: procure `ORA-` e `SP2-` nos logs deles.
* O `99` só lê. As duas linhas de resumo precisam dizer `OK: nenhuma falha`.
* Com contas separadas, `sss_web` e `sss_agente` são criadas antes do `01`; com a conta única (§4.0), nenhuma conta nova. Nenhum GRANT vai para PUBLIC.
* **Rollback total** (só em instalação nova ou com autorização): `@docs/sql/02_rollback_sss_openrisow_tbsprd.sql`. Ele apaga os dados. Antes de subir os agentes de novo, com o SSS parado, mova as pastas `var/<agente>/works/ticket_*` para uma cópia: os números dos tickets recomeçam e o agente recusa uma pasta de trabalho com estado de outra execução (decisão D-S4; DEPLOYMENT-SERVER §15.2).

### 5.3 Usuários iniciais

O seed cria os usuários de homologação `admin`, `op.prod` e `consulta` com a senha inicial `Sss@Homolog2026!` (PBKDF2-SHA256). **Troque essa senha no primeiro acesso** (checklist do §19). O `MERGE` do seed preserva senhas já alteradas.

### 5.4 DSN com RAC e Data Guard (CR-007, R-12; CR-008, R-17)

* **Orçamento da abertura:** `CONNECT_TIMEOUT × (RETRY_COUNT + 1) × endereços` precisa ser **menor ou igual** a `call_timeout_ms / 1000` (30 s no padrão). Acima disso, os processos avisam com WARN `CONEXAO_ACIMA_DO_PRAZO`.
* **RAC:** nome do serviço, nunca o SID, com balanceamento e failover (5 × 2 × 1 = 10 s com o SCAN):
  `(DESCRIPTION=(CONNECT_TIMEOUT=5)(RETRY_COUNT=1)(ADDRESS_LIST=(LOAD_BALANCE=on)(FAILOVER=on)(ADDRESS=(PROTOCOL=TCP)(HOST=scan.empresa.local)(PORT=1521)))(CONNECT_DATA=(SERVICE_NAME=sss_srv)))`
* **Data Guard:** serviço iniciado só no primário (`role = PRIMARY`) e os dois endereços (primário e standby) em `ADDRESS_LIST` com `FAILOVER=on`, `CONNECT_TIMEOUT=5` e `RETRY_COUNT=1` (5 × 2 × 2 = 20 s).
* `CONNECT_TIMEOUT` e `RETRY_COUNT` no descritor valem a partir do cliente 19c (Thick e cx_Oracle); no modo Thin, o SSS usa `tcp_connect_timeout`.

### 5.5 Esquema Leve (Zero LOBs) e Disco Compartilhado (CR-007, R-29; Fases 3 a 5)

* **Banco Oracle 100% relacional leve (zero LOBs desde a Fase 5):** após a remoção de saídas e logs para disco compartilhado (Fases 3 e 4) e a conversão de `submitted_params` e `params_json` para `VARCHAR2(4000 CHAR)` (Fase 5; hoje 24 tabelas, todas sem LOB), o esquema Oracle **não possui colunas LOB** (`validate_json_size` garante limite de 4.000 caracteres e 4.000 bytes UTF-8).
* **Logs em disco compartilhado (Fase 4 — sem log no banco):** os logs de execução dos tickets (`ticket_<id>_<PID>.log`, `0600`) permanecem diretamente em disco compartilhado (`[storage] log_base_dir`, padrão `var/logs`, sobrescrevível por instância ou via `[logging] log_dir`), com leitura, mascaramento em tempo real e streaming na Web (`log_area.py`) e expurgo periódico automático pelo agente após `[storage] log_retention_days` (padrão `730` dias / 2 anos).
* **Saída dos scripts (Fase 3 — sem BLOB no banco):** os arquivos deixados pelo script em `SSS_OUTPUT_DIR` ficam diretamente em disco compartilhado (`[storage] output_base_dir`, padrão `var/outputs`), sem armazenamento em `BLOB` no Oracle e com expurgo periódico automático em disco conforme `[storage] output_retention_days` (padrão `730` dias / 2 anos). Dimensione as partições compartilhadas conforme o volume diário esperado × retenção.

---

## 6. Driver Oracle (CR-002) [ensaiado]

* `[oracle] driver_mode = auto` (padrão) tenta, na ordem, **Thin → Thick → cx_Oracle**, cada um numa sondagem isolada, e usa o primeiro que conectar. A sondagem usa a conta que vai conectar: o `[oracle] user` do processo (no `health.py`, o do `--name`).
* **Linha da combinação escolhida**, no log da aplicação de cada processo (ensaio, banco 19c):
  `INFO ... [action=INICIO] driver=oracledb modo=thin servidor=19.24.0.0.0 cliente=-`
  Com Thick ou cx_Oracle, `cliente=` mostra a versão do cliente (o recomendado é o 19; outra versão aparece antes como WARNING `cliente Oracle <versao>; o recomendado e o Instant Client 19`). Registre essa linha no checklist (§19).
* **Conferência antes de subir:** `python3 scripts/check_env.py --name <nome>`, a partir da `<RAIZ>`. Ela confere os arquivos e **conecta ao banco** com a conta e os segredos do processo, mostrando o driver, o modo e as versões (CR-033, D6), e o orçamento da abertura da conexão (`AVISO` com `CONEXAO_ACIMA_DO_PRAZO` quando passa do `call_timeout_s`, §5.4). Código 0 = tudo OK (avisos não reprovam), 1 = falta arquivo ou o banco não conectou (linha `FALHA`, com o motivo), 2 = sem processo (`--name` nem `--config`) ou Python menor que 3.6.0.
* **Quando forçar:**
  * `driver_mode = thick` quando o banco é 11g. O Thin recusa com `DPY-3010` e a cadeia já pula para o Thick, mas forçar evita a sondagem a cada subida.
  * `driver_mode = cx_oracle` em servidores corporativos onde o pacote `python-oracledb` ou a biblioteca `cryptography` não estão instalados no Python 3.8 do servidor (em vez de `auto` ou `thick`), evitando o erro fatal de sondagem `LIBRARY: IMPORT_ERROR` (§15.2) e sondagens falhas a cada subida. Fixe o valor em `instance/common.ini`.
* **Instant Client:** no Linux/Unix, ele precisa estar no `ldconfig` **antes** de o processo subir. Sem ele no `ldconfig`, defina `SSS_IC_DIR`: o launcher exporta `LD_LIBRARY_PATH` só nesse caso (README §12.2).

---

## 7. Configuração

### 7.1 `config.ini` [ensaiado]

Um `instance/common.ini` **por servidor**, com o `[oracle]` comum (CR-032, D18), e um `config.ini` **por processo**, em `<RAIZ>/instance/<nome>/`, a partir dos modelos do pacote (CR-028):

```bash
# na <RAIZ>; o common.ini uma vez, depois um bloco por processo
cp instance/exemplos/common.ini.example instance/common.ini && chmod 0640 instance/common.ini
mkdir -m 0750 instance/web0001
cp instance/exemplos/web0001/config.ini.example instance/web0001/config.ini && chmod 0640 instance/web0001/config.ini
mkdir -m 0750 instance/agente0001
cp instance/exemplos/agente0001/config.ini.example instance/agente0001/config.ini && chmod 0640 instance/agente0001/config.ini
mkdir -m 0750 instance/agente0002
cp instance/exemplos/agente0002/config.ini.example instance/agente0002/config.ini && chmod 0640 instance/agente0002/config.ini
```

O papel vem do prefixo do nome (CR-040 C6, D-C4a): `agente*` é agente e `web*` é web. O arquivo do agente tem só `[app] name`; o do web, `[app] name` e `[web] allowed_origins`. A seção `[agent]` não existe mais (`[agent] environments` e as chaves que foram para o banco recusam a subida, código 11), e os ajustes ficam na tela Administração > Configurações (README §12.1, tabela "Chaves no banco"). Cada um só tem o que o seu papel usa:

| Processo | Chaves a preencher |
|---|---|
| Servidor (`instance/common.ini`) | `[oracle]` (`user`, `dsn`, `owner`, `driver_mode`): o banco do SSS, comum ao web e aos agentes (o prefixo de tabela é fixo pelo ambiente: `tbsdev_` em DEV e `tbsprd_` em PROD). Uma chave escrita no `[oracle]` do `config.ini` de um processo vale no lugar da comum |
| Web (`instance/web0001/`) | `[app] name` (o nome da pasta); `[web] allowed_origins` e, atrás de proxy, `trusted_proxies` |
| Agente (`instance/agente0001/` e `instance/agente0002/`) | `[app] name` (o nome da pasta, que é o `agent_id`); o paralelismo (`max_parallel_jobs`, padrão 8) e os ambientes atendidos ficam no banco (telas Configurações e Agentes por Ambiente) |

As pastas (`log_dir` e `work_dir`) saem do nome e não precisam ser escritas; os caminhos do `[storage]` (`shared_base_dir = var/shared`, `output_base_dir = var/outputs`, `log_base_dir = var/logs`, `script_base_dir = scripts_ambiente`) ficam em `instance/common.ini` e podem ser sobrescritos no `config.ini` de cada instância `web*` ou `agente*` (útil quando um servidor monta o drive compartilhado num ponto diferente). Retenções e tetos de upload ficam no banco (tela Configurações). No agente, a pasta de saída (`SSS_OUTPUT_DIR`) e a pasta base dos scripts são sempre as do `[storage]` (CR-040, D-C6a). A tabela completa, com o padrão e a faixa de cada chave, está no README §12.1. **O próprio processo cria na subida as pastas que faltarem** (CR-032, D12): não há passo manual de pastas. `[agent] interpreters`, `output_max_bytes`/`output_max_files` e as chaves legadas (`input_dir`, `script_work_dir`, `files_dir`, `input_upload_max_bytes`, `files_upload_max_bytes`) não existem mais e só geram aviso. A `misfire_policy`, que o web também usa, é uma chave `GLOBAL` do banco, a mesma para todos (CR-040). Em `instance/<nome>/`, o `[app] name` precisa ser o nome da pasta **e** respeitar a convenção obrigatória de prefixo validada no boot (Fase 2): `agente*` para agentes e `web*` para instâncias web.

**Tempos que precisam ser idênticos em todos os agentes (README §8.9, D7):** desde o CR-032, os tempos de saúde e os ajustes do desdobro são fixos no código (`heartbeat_interval_s` 10, `fence_timeout_s` 90, `node_offline_timeout_s` 180, `kill_grace_s` 5, `misfire_tolerance_s` 300, `cron_horizon_days` 1461, `queue_aging_min` 60). O `critical_config` tem só o `call_timeout_ms` (CR-040 C5; antes, também a `misfire_policy`, CR-032 D16): escreva-o igual em todos os agentes (ou deixe o padrão). A `misfire_policy` agora vem do banco (tela Configurações, escopo Global) e já é a mesma em todos. Na troca de versão que muda o texto, pare todos os agentes antes de subir o primeiro. Cada agente registra na subida:

`INFO ... [action=INICIO] tempos do fencing: fence_timeout_s=90 node_offline_timeout_s=180`

Confira que a linha é igual em todos. Se um agente subir com valores diferentes dos que já estão ativos, ele é recusado (código 16, §15).

**Agentes e vínculo com ambientes (Etapa 2, README §12.1):** cada instalação inicial sobe **1 Web (`web0001`) + 2 agentes** (`agente0001` e `agente0002`). Quais ambientes cada agente atende fica só no banco, em `tbsss_agent_envs`, mantida na tela Administração > Agentes por Ambiente (funcionalidade `MANAGE_AGENT_ENVS`, só do `ADMINISTRADOR`). O `01_deploy` grava o vínculo inicial: `agente0001` → `GFPREPROD` (ambientes sem `CLONE`) e `agente0002` → `CLONE1`, `CLONE2`, `CLONE6` e `CLONE7`. Ao criar um ambiente, vincule-o a um agente na tela: o agente relê o vínculo a cada ciclo, sem reinício; o ambiente retirado deixa de receber claims novos e o que já roda termina. Agente sem vínculo sobe ocioso, com WARN. Vários agentes podem atender o mesmo ambiente; listas disjuntas são a recomendação. Cada agente mantém `var/<nome>/` próprio. Em vários servidores com a mesma raiz, cada `agent_id` continua único. Para apenas aumentar concorrência dentro de cada grupo, ajuste `[agent] max_parallel_jobs`.

**Redirecionamento local de conexão:** cada agente pode ter a chave `connection_map` na tela Configurações (CR-040; antes, a seção `[connection_map]` do `config.ini`, que agora recusa a subida), por exemplo `banco-origem:1521=banco-destino:1522`. A troca exige correspondência textual exata de host e porta explícitos e só altera a conexão entregue em memória ao script; o banco cadastrado e `SSS_ENVIRONMENT_DSN` permanecem iguais. DSN sem porta, alias TNS e origens não mapeadas não mudam. Portas devem estar entre 1 e 65535; a tela recusa regras inválidas. O mapa não altera a conexão do próprio SSS ao Oracle e vale no próximo ticket, sem reiniciar o agente. Veja README §12.1.

Proteja a edição do `config.ini` do agente: quem altera o mapa pode direcionar a conexão e a credencial do ambiente para outro servidor. Configure apenas destinos autorizados.

### 7.2 `secrets.cfg` [ensaiado]

Um arquivo **único por servidor**, em `<RAIZ>/instance/secrets.cfg` (CR-032, D14), lido por todos os processos; cada um usa só o que precisa. Dono a conta do SSS, modo `0600`. Nunca versione o arquivo real.

| Seção | Quem usa |
|---|---|
| `[oracle] password` | todos (a senha da conta do `[oracle] user`) |
| `[web] cookie_key` | o web (igual em todos os nós web) |
| `[crypto] master_key` | web e agentes quando houver credencial cifrada no banco; mínimo de 32 bytes UTF-8, chave idêntica em todos os nós que compartilham o esquema; sem a seção ou com a chave ausente ou vazia, web e agente usam a chave padrão do código (`DEFAULT_CRYPTO_MASTER_KEY`, README §4.1) e avisam com WARN na subida; ela está no git, então em servidor compartilhado (3067, PROD) configure chave própria |
| `[environment:<NOME>]` com `user` e `password` | fallback legado opcional para agentes, usado somente quando `environment_user` e `environment_password_enc` do banco estão ambos nulos |

```bash
# na <RAIZ>
cp instance/exemplos/secrets.cfg.example instance/secrets.cfg && chmod 0600 instance/secrets.cfg
vi instance/secrets.cfg
python3 -c "import secrets; print(secrets.token_urlsafe(48))"   # um cookie_key novo, para o [web]
python3 -c "import secrets; print(secrets.token_hex(32))"        # chave propria para [crypto] master_key (vazia = padrao do codigo)
```

Copie o valor da segunda linha diretamente para `[crypto] master_key` em `instance/secrets.cfg`, sem o registrar em logs, tickets ou arquivos versionados. O token de senha de ambiente usa `enc1:` autenticado, no máximo 2.930 bytes UTF-8 de senha e até 4.000 caracteres cifrados. A rotação da chave mestra não é automática: não substitua a chave enquanto houver tokens cifrados com a anterior. Isso vale também para sair da chave padrão (instalação sem `[crypto]`): os tokens gravados com ela deixam de abrir, e as senhas dos ambientes têm de ser digitadas de novo na tela. Para cifrar ou conferir um token `enc1:` à mão, use `bin/sss-crypto.sh encrypt` ou `decrypt` (com `--key-file <arquivo>` ou `--stdin`, opcionais), que lê o segredo e a chave em prompt oculto e recusa root; na máquina de desenvolvimento, `make crypto CRYPTO_MODE=encrypt|decrypt`. Nunca passe senha ou chave como argumento.

Para preparar os usuários e senhas padrão dos cinco ambientes, configure primeiro os pares legados em `instance/secrets.cfg` e a chave `[crypto]`; então, na raiz DEV, rode `make sql-env-seed OWNER=openrisow SQL_PREFIXES="tbsdev_ tbsprd_"`. O gerador usa essa configuração como fonte comum e grava um arquivo `03_seed_environment_credentials_openrisow_<prefix>.sql` por prefixo. Os arquivos contêm usuários e tokens `enc1:` apenas, nunca senha em claro nem chave mestra. Revise e versione os artefatos depois de gerá-los; execute o SQL correspondente somente após o `01_deploy` do prefixo alvo. `make sql-env-seed` não conecta nem escreve no Oracle. Os dois destinos precisam receber a mesma `[crypto] master_key` confirmada para esses tokens.

Um `secrets.cfg` antigo dentro de `instance/<nome>/` ainda é lido, com um aviso no log para movê-lo para `instance/secrets.cfg`.

---

## 8. Pastas dos processos

O web e o agente criam na subida as pastas que faltarem (CR-032, D12 + Fases 2 a 4): `log_dir` (`[logging] log_dir` ou `[storage] log_base_dir`, padrão `var/logs`, modo `0750`); o agente, `var/<agente>/works` (`0700`), `outputs` (`[storage] output_base_dir`) e a pasta base `scripts_ambiente` (`0755`; só o agente a cria); o web, `var/<web>/tmp` (`0700`), o temporário de envios multipart acima de 1 MiB, criado se faltar (sem a recusa com código 13). Os diretórios físicos cadastrados em `tbsss_upload_dirs` (módulo Upload, Fase 2) precisam existir previamente no disco e ser acessíveis tanto pelo web quanto pelos agentes (§4.1). Uma pasta existente que não possa ser usada (arquivo no lugar, sem escrita, pasta do sistema) recusa a subida (código 13, §15). Não há helper de execução, `sudoers` nem usuário de execução (CR-032, D7): os scripts rodam com a conta do agente, em `var/<agente>/works/ticket_<id>/exec`, preservada junto com `sss_context.env` até o expurgo por retenção (`[storage] work_dir_retention_days`, padrão 365 dias).

---

## 9. Scripts cadastrados (CR-005, CR-011, CR-023)

* O caminho cadastrado (`path_file`) é **absoluto** ou **relativo à pasta base** do agente (CR-023), em qualquer pasta fora das pastas do sistema (`/bin`, `/sbin`, `/usr`, `/lib*`, `/etc`, `/boot`, `/proc`, `/sys`, `/dev`, `/root`), fora das pastas do SSS (`log_dir`, `work_dir` e `output_dir`) e fora da pasta da aplicação (a `<RAIZ>`, cujo código é trocado a cada atualização), **exceto** `<RAIZ>/scripts_ambiente/`, que a atualização preserva (CR-028, D3).
* **Pasta base (CR-023, CR-028):** `[storage] script_base_dir` (CR-040, D-C6a), por padrão `<RAIZ>/scripts_ambiente/`. O agente junta o caminho relativo cadastrado (ex.: `faturamento/carga.py`) a ela e confere o resultado como um caminho absoluto; o arquivo real pode ficar fora da pasta base (link). A pasta pode ser diferente em cada servidor, mas **todo agente de um ambiente que tem script com caminho relativo precisa dela**: o ticket vai para qualquer agente do ambiente, e o agente sem pasta base termina o ticket em `PRECHECK_FAILED` (`NO_BASE_DIR`). Na subida, o log mostra a pasta base (INFO) ou avisa que ela não existe (WARNING); o painel de agentes mostra a de cada um. Os 14 scripts de demonstração do seed são cadastrados como `utilitarios/<arquivo>`, e vêm do `utilitarios.tar.gz` (§3); o `sss-update.sh` não os troca: numa versão com utilitários novos, extraia o `utilitarios.tar.gz` de novo.
* **Pasta de trabalho persistente (`SSS_WORK_DIR`, Fase 2):** cada ticket recebe `SSS_WORK_DIR` no `sss_context.env` (`SSS_CONTEXT_FILE`) apontando para `var/<agente>/works/ticket_<id>/` (com `exec/` como `HOME`/`cwd` e `sss_context.env` em `0600`), preservada após o fim do ticket e expurgada automaticamente pelo agente após `[storage] work_dir_retention_days` (padrão 365 dias).
* **Diretórios de Upload (`upload_dirs.env` e `SSS_UPLOAD_DIRS_FILE`):** os diretórios ativos de `tbsss_upload_dirs` são sincronizados pelo agente na subida e a cada `upload_dirs_sync_interval_seconds` (padrão `30` s) no arquivo dedicado `var/<agente>/upload_dirs.env` (`0600`, com backup automático em `var/<agente>/.bkp/` somente quando há alteração real, retenção padrão `upload_dirs_max_backups = 100` e escrita atômica). O `sss_context.env` de cada ticket informa `SSS_UPLOAD_DIRS_FILE` apontando para esse arquivo; diretórios ausentes no disco são omitidos com aviso sem bloquear a execução. Os operadores manipulam os arquivos diretamente em disco via `OPERAÇÃO → Upload`.
* Pode ser um link simbólico. O arquivo **real** precisa existir no servidor do agente, ser arquivo regular e ter permissão mínima de leitura pela conta do agente (`os.R_OK`); permissões adicionais (escrita de grupo/outros) não impedem a execução.
* O conteúdo e a versão do script são controlados pelo ambiente: o SSS não confere hash nem dono (CR-011). Quem grava na pasta do script muda o que vai rodar.
* O nó web confere o formato do caminho e, no caminho absoluto, as pastas do sistema e a da aplicação (o relativo só pelo formato). A conferência do arquivo é feita pelo agente, antes de cada execução; uma recusa aparece como `PRECHECK_FAILED` (§15).
* **Interpretador (CR-025, CR-026, CR-027):** o cadastro guarda só o nome (`python`, `python3`, `sh` ou `bash`). Na execução vale, nesta ordem (CR-027): o interpretador digitado no disparo (caminho absoluto ou só o nome, ex.: `python3.13`), se existir no servidor; o `#!` da primeira linha do script, se o executável existir; o nome do cadastro, com `python` e `python3` servindo um ao outro. Quem não existe é pulado, com uma linha `[SSS]` no log do ticket. Os nomes são procurados no `PATH` herdado pelo **processo do agente**: o do `crontab` que roda o keepalive (§10.5) ou o do shell que rodou o `bin/sss-scheduler.sh`, que não o altera. **Confira esse `PATH` em cada servidor:** ele precisa achar `python3`, `bash` e os demais que os scripts usam. O agente atende qualquer interpretador; num servidor sem nenhum interpretador possível (o digitado, o do `#!` e o do cadastro, com a troca `python` ↔ `python3`), o ticket termina em `PRECHECK_FAILED` (`INTERPRETER_NOT_FOUND`). O agente só confere, com a conta dele, se o executável existe e é executável (não confere se ele está numa pasta do SSS: risco aceito, README §14), e o executa sem resolver links (o Python de um virtualenv funciona). `#!/usr/bin/env python3` funciona: o `env` procura o `python3` no `PATH` do filho (`/usr/bin:/bin` e, no fim, a pasta do Python do agente, README §8.6), não no `PATH` herdado pelo agente, e o interpretador registrado como usado é `/usr/bin/env`. Um interpretador digitado que não existe é pulado (CR-027): vale o `#!` ou o cadastro, e o log do ticket registra a tentativa. **Risco aceito pelo responsável pelo produto:** quem pode disparar escolhe o programa que roda o script (o digitado vence o `#!`, CR-027), e, sem digitado, quem edita a primeira linha troca o interpretador sem passar pelo cadastro. O digitado fica no snapshot, em `tbsss_tickets.interpreter_path` (prefixo lógico; físico `tbsdev_`/`tbsprd_`) e na auditoria do disparo; o usado, em `tbsss_tickets.interpreter_used` e na linha `[SSS] interpretador usado` do log (README §8.5).

---

## 10. Subida e parada

Os launchers recusam root, aplicam `umask 077`, exportam `TZ` (de `SSS_TZ`), `LANG` e `LC_ALL` (de `SSS_LOCALE`, padrão `C.UTF-8`) e `LD_LIBRARY_PATH` só sem o Instant Client no `ldconfig` (de `SSS_IC_DIR`). Também trocam para a raiz do repositório e fazem `exec` do processo Python. O Python vem de `PYTHON` (padrão `python3`).

Na operação, quem sobe os processos é o keepalive (§10.6); os comandos abaixo servem para conferir e investigar.

### 10.1 Nó web [ensaiado em DEV]

```bash
cd <RAIZ>
export PYTHON=/usr/bin/python3 SSS_TZ=America/Sao_Paulo
bin/sss-web.sh "$PYTHON" web0001 --check                      # CONFIG_OK ambiente=<TIPO>; nao abre a porta
bin/sss-web.sh "$PYTHON" web0001 --host 127.0.0.1 --port 8000  # instance/web0001/config.ini (CR-028)
```

* O servidor é o próprio do SSS (`scripts/run_web.py`, CR-021e), sem web2py: até 16 requisições ao mesmo tempo e 30 s de espera por conexão (fixos no código desde o CR-032). O `sss-web.sh` só inicia o `run_web.py`; `web2py.py` e `anyserver.py` são recusados (código 2).
* `--host 127.0.0.1`: só local, atrás do proxy ou do túnel. Para os usuários entrarem direto por HTTP, `--host 0.0.0.0` (ou o IP do servidor); na operação, pelo keepalive (§10.4).
* Não cria arquivos na raiz (`httpserver.log`, `httpserver.pid`, `parameters_<porta>.py`, `cron.master` e afins eram do web2py). Requisições, erros e a subida vão para o log da aplicação (`sss_web_<PID>.log`, §14.1); a saída padrão só recebe o que acontecer antes de o log abrir.
* Saída: 2 com configuração ou segredos inválidos (o motivo vai para o log), 3 com a porta em uso ou sem permissão.
* Para parar: `SIGTERM` ou `SIGINT` (Ctrl+C) ao processo Python. O servidor para de aceitar conexões, espera as requisições em andamento por até 30 s e sai com código 0.

### 10.2 Agente [ensaiado em DEV]

```bash
cd <RAIZ>
export PYTHON=/usr/bin/python3 SSS_TZ=America/Sao_Paulo
bin/sss-scheduler.sh agente0001            # instance/agente0001/config.ini (CR-028); ou --config <arquivo>
```

* O launcher aceita o nome do processo ou `--config <arquivo>`. Sem nada, o `run_scheduler.py` sai com código 2 e lista os processos de `instance/` (CR-029: não há config padrão); qualquer outro argumento também sai com código 2.
* Subida bem-sucedida, no log da aplicação (`<log_dir>/internal/app/<nome>/AAAA/MM/DD/HH/MI/sss_scheduler_<PID>.log`):
  ```text
  INFO ... [action=INICIO] interpretadores no PATH do agente: python -> /usr/bin/python (3.12.3); python3 -> /usr/bin/python3 (3.12.3)
  INFO ... [action=INICIO] tempos do fencing: fence_timeout_s=90 node_offline_timeout_s=180
  INFO ... [action=INICIO] driver=oracledb modo=thin servidor=19.24.0.0.0 cliente=-
  INFO ... [action=INICIO] agente inicializado (versao 1.0.0-dev, 0 grupo(s) em encerramento, 0 pasta(s) preservada(s))
  ```
* Falha na subida: uma linha `CRITICAL ... [action=INICIO] Subida abortada: <reason>` e um código de saída de 10 a 19 (§15.1).
* A primeira conexão registra `INFO ... [action=CONEXAO] Conectando ao Oracle (papel=agente)...` e `Conexao estabelecida (papel=agente)`. `WARNING ... [action=RECONEXAO] Tentando reconexao` só aparece depois de uma queda (§15.3).

### 10.3 Parada controlada [ensaiado]

* **Por sinal:** `SIGTERM` para o agente. Desde o CR-032 a parada é sempre `TERMINATE`, com 30 s de espera: o agente encerra os scripts em andamento e finaliza os tickets (`SHUTDOWN`). Antes de parar para uma atualização, confira na tela se não há script longo rodando.
* **Sem sinal:** `bin/sss-stop.sh <nome>` (ou `--config <config.ini>`) cria `work_dir/sss-<agent_id>.stop`:
  ```text
  parada solicitada: <RAIZ>/var/agente0001/works/sss-agente0001.stop
  ```
  O agente para na próxima iteração (no ensaio, em menos de 2 s; `WARNING ... [action=PARADA] encerramento TERMINATE: 0 execucao(oes) local(is)`) e remove o arquivo. O `sss-stop.sh` sai com código 2 se o `config.ini` for inválido.

### 10.4 Acesso dos usuários

* **Direto por HTTP (CR-032, D19):** na linha do keepalive, `web0001:0.0.0.0:18000` sobe o web em todas as interfaces (ou `web0001:<IP do servidor>:18000`, só nesse endereço). Com o `sss-ctl.sh`, defina `SSS_WEB_HOST=0.0.0.0` (ou o IP) no `sss_vars.sh`: o `start` e o `cron install` montam essa linha (§4.0). Os usuários abrem `http://<servidor>:18000/`. Ponha essa URL exata em `[web] allowed_origins`. Sem HTTPS, o cookie de sessão vai sem `Secure` (CR-032, D11) e a senha trafega sem criptografia na rede interna: risco aceito (README §14). Confira com a equipe de rede que a porta só é alcançável pela rede interna.
* **Só local (padrão):** `web0001:18000` atende só em `127.0.0.1`. Os usuários chegam por um proxy ou balanceador da empresa que repasse para `http://127.0.0.1:<porta>`, ou por túnel SSH: `ssh -N -L 18000:127.0.0.1:18000 <usuário>@<servidor>` e, no navegador, `http://localhost:18000/` (o próprio `Host` da requisição já vale como origem, CR-032 D11).
* **Túnel SSH em duas pernas (via bastion):** quando o servidor de aplicação (`10.129.164.55`) só é alcançável a partir do bastion Clone 7 (`10.238.10.109`), o acesso web pelo navegador local usa duas pernas encadeadas:
  * **Perna 1 (fixo no bastion — Clone 7, `10.238.10.109`):** loop em `nohup` mantendo o redirecionamento das portas locais `18000` (DEV) e `18001` (PROD) da Clone 7 para `127.0.0.1:18000` e `127.0.0.1:18001` no servidor destino (`10.129.164.55`).
  * **Perna 2 (estação local do desenvolvedor):** túnel SSH da estação apontando para a Clone 7 (`10.238.10.109`) nas portas `18000` (DEV) e `18001` (PROD), liberando `http://127.0.0.1:18000/` (DEV) e `http://127.0.0.1:18001/` (PROD) no navegador local (comandos detalhados em `docs/DEPLOYMENT-SERVER.md`, passo 13).
* **Proxy** [não ensaiado]: o limite de corpo dele precisa ser pelo menos `[storage] upload_max_size_mb` (padrão 15 GiB para `upload/send`), mais 64 KiB (`security.max_body_bytes`); o endereço dele vai em `[web] trusted_proxies`. Um proxy HTTPS precisa mandar `X-Forwarded-Proto: https`: sem isso, o web acha que a requisição chegou por HTTP e o cookie de sessão sai sem `Secure` (CR-032, D11).
* **Trocar o endereço de um web que já está no ar:** o keepalive confere só o nome, não o endereço. Depois de mudar a linha do cron (ex.: de `web0001:18000` para `web0001:0.0.0.0:18000`), pare o web (`--pause`, `SIGTERM` e `--resume`, §10.6) para ele subir de novo no endereço novo.

### 10.5 Variáveis dos launchers

| Variável | Uso | Padrão |
|---|---|---|
| `PYTHON` | Interpretador dos processos (3.6.0 ou superior, com o driver Oracle) | `python3` |
| `SSS_TZ` | Fuso exportado como `TZ` | o do sistema |
| `SSS_LOCALE` | `LANG` e `LC_ALL` (precisa ser UTF-8; no **CentOS 6**, `C.UTF-8` não existe no `locale -a`, sendo obrigatório `en_US.utf8`) | `C.UTF-8` |
| `SSS_IC_DIR` | Pasta do Instant Client, exportada em `LD_LIBRARY_PATH` só se ele não estiver no `ldconfig` (§6) | — |
| `SSS_ENV`, `SSS_INSTALL_TYPE` | **Não use nas instalações:** existem só para os testes. Nas instalações, o ambiente (e o prefixo das tabelas: `tbsprd_` só em `PROD`, `tbsdev_` em qualquer outro) vem só da pasta `<TIPO>` acima da `<RAIZ>` (`sss_config.install_env()`, README §9.1). Não as defina no `crontab` nem nos launchers (o `sss-ctl.sh` não as propaga) | a pasta `<TIPO>` |

No cron, defina as outras no topo do `crontab` (§4.0). O agente procura os interpretadores dos scripts no `PATH` herdado (§9): o do cron é curto (`/usr/bin:/bin`), então acrescente `PATH=...` no `crontab` se os interpretadores estiverem em outra pasta.

**Isolamento em `instance/env.sh` (`chmod 600`):** em servidores corporativos com cliente Oracle 12c e Python 3.8 dedicados, guarde os `export` em `<RAIZ>/instance/env.sh` (com permissão `0600`; modelo em `instance/exemplos/env.sh.example`) em vez de alterar scripts em `bin/`, pois o `bin/sss-update.sh` substitui `bin/` inteiro e preserva `instance/` (§18.1). Os launchers (`bin/sss-ctl.sh`, `bin/sss-keepalive.sh`, `bin/sss-web.sh` e `bin/sss-scheduler.sh`) carregam `instance/env.sh` **automaticamente** quando presente; carregue `. instance/env.sh` no shell apenas ao chamar utilitários Python diretamente (`check_env.py`, `health.py`):

```bash
export PYTHON="/portaloptrib/TESHUVA/sparta/python3.8/bin/python3"
export ORACLE_HOME="/opt/oracle/product/12c/client"
export SSS_IC_DIR="/opt/oracle/product/12c/client/lib"
export LD_LIBRARY_PATH="/opt/oracle/product/12c/client/lib:$LD_LIBRARY_PATH"
export SSS_LOCALE="en_US.utf8"
export LC_ALL="en_US.utf8"
export LANG="en_US.utf8"
```

* **Nota técnica de locale (CentOS 6):** sistemas legados (CentOS 6) não possuem `C.UTF-8` no `locale -a`, sendo obrigatório o uso explícito de `en_US.utf8` (`LC_ALL="en_US.utf8"`, `LANG="en_US.utf8"` e `SSS_LOCALE="en_US.utf8"`, para que `bin/sss-web.sh` e `bin/sss-scheduler.sh` não sobrescrevam `LANG`/`LC_ALL` com `C.UTF-8`).

### 10.6 `sss-keepalive.sh` no cron da conta (CR-030) [ensaiado]

Para operar uma raiz inteira em um comando, `bin/sss-ctl.sh status | stop | start | restart` (README §12.2): ele chama o keepalive, o `sss-stop.sh` e o `SIGTERM` do web abaixo, com os processos tirados do `instance/` e a porta do web do `[web] allowed_origins`.

O `bin/sss-keepalive.sh` mantém os processos no ar pelo cron da conta do SSS (§4.0):

```bash
# na <RAIZ>; o web precisa da porta (<nome>:<porta>, so local, ou <nome>:<endereco>:<porta>), o agente so do nome
PYTHON=/usr/bin/python3 SSS_TZ=America/Sao_Paulo bin/sss-keepalive.sh web0001:0.0.0.0:18000 agente0001
bin/sss-keepalive.sh --pause agente0001     # antes de parar de proposito: o keepalive nao sobe mais
bin/sss-stop.sh agente0001                  # para o agente
# para o web: SIGTERM no PID do python dele ([p] evita achar o proprio grep)
kill -TERM $(ps -eo pid,args | grep '[p]ython3 scripts/run_web.py --name web0001' | awk '{print $1}')
bin/sss-keepalive.sh --resume agente0001    # volta a subir na proxima passada
```

* Para cada nome, confere se há um Python (`python*` ou o executável do `PYTHON` com outro nome, como o `platform-python` do RHEL 8) rodando `scripts/run_web.py` ou `scripts/run_scheduler.py` com `--name <nome>` a partir da `<RAIZ>`. Se não houver, sobe pelo launcher, em segundo plano (`nohup`), e grava em `var/<nome>/logs/keepalive.log` uma linha por subida, recusa ou falha. A saída do processo vai para `var/<nome>/logs/<nome>.out`.
* O papel vem do prefixo do nome (`web*`: web; `agente*`: agente; outro nome é recusado; CR-040). O web atende em `127.0.0.1` ou no endereço da linha, na porta informada (§10.4); um endereço que não é IPv4 é recusado (`recusado: endereco invalido`, código 3).
* As linhas do `crontab` estão no §4.0 (`@reboot` e a cada 5 minutos). Recusa root (código 1) e uso inválido (2); sai com 3 se algum processo não subiu (veja o `.out`).
* Na atualização (§18.1), pause os processos antes de parar e retome depois de subir.
* Com a raiz compartilhada (§4.1), o keepalive de cada servidor só lista os nomes daquele servidor.

---

## 11. Validação pós-subida [ensaiado]

```bash
# no próprio servidor do web
curl -s -o /dev/null -w "raiz: HTTP %{http_code} -> %{redirect_url}\n" http://127.0.0.1:18000/
# esperado: raiz: HTTP 303 -> http://127.0.0.1:18000/script_scheduling_service/ (que leva ao login)
curl -s -o /dev/null -w "login: HTTP %{http_code}\n" http://127.0.0.1:18000/script_scheduling_service/default/login
# esperado: login: HTTP 200
curl -s -D - -o /dev/null http://127.0.0.1:18000/script_scheduling_service/default/login | grep -icE "content-security|x-frame|x-content|referrer"
# esperado: 4
curl -s -o /dev/null -w "origem estranha: HTTP %{http_code}\n" -X POST -H "Origin: http://evil.example" -d "x=1" http://127.0.0.1:18000/script_scheduling_service/default/login
# esperado: origem estranha: HTTP 403
curl -s -o /dev/null -w "admin: HTTP %{http_code}\n" http://127.0.0.1:18000/admin/default/index
# esperado: admin: HTTP 404
```

Depois:
1. Entre com o `admin` e troque a senha inicial (§5.3).
2. Em **Agentes**, confira que cada agente aparece como OK, com a plataforma, os ambientes e a pasta base esperados.
3. Dispare um script simples num ambiente de teste. O ticket deve terminar em `SUCCESS`, e o log do agente mostra:
   ```text
   INFO ... [ticket=1000929] [action=SPAWN] script iniciado (pid 151505)
   INFO ... [ticket=1000929] [action=FINALIZAR] ticket finalizado: SUCCESS/EXIT_OK rc=0
   ```
4. Rode o `health.py` (§13). O esperado é o código 0.

---

## 12. Limpeza manual (README §11.3; CR-030)

O SSS executa limpeza periódica automática no agente para as pastas de trabalho (`var/<agente>/works/ticket_*`, `[storage] work_dir_retention_days = 365`), pastas de saída (`<output_base_dir>/.../ticket_*`, `[storage] output_retention_days = 730`) e arquivos de log de execução (`<log_base_dir>/<ambiente>/.../ticket_<id>_*.log`, `[storage] log_retention_days = 730`). Tickets, auditoria, logs internos (`internal/app/`) e saídas padrão `.out` exigem limpeza manual (README §11.3):

* **Banco:** o SQL comentado, em lotes, para tickets terminais e auditoria. Roda o DBA, ou a conta do SSS quando ela é a dona do esquema (§4.0).
* **Arquivos:** os `find` para as pastas de minuto de `<log_base_dir>/internal/app/` (primeiro só listando e depois apagando) e para os `.out` em `var/<nome>/logs/` e os pacotes de retorno do `sss-update.sh`. As pastas `var/<agente>/works/ticket_*` (365 dias), `<output_base_dir>/.../ticket_*` (730 dias) e `<log_base_dir>/<ambiente>/.../ticket_*` (730 dias) têm expurgo automático periódico no agente conforme os parâmetros de `[storage]`.
* **Diretórios de Upload (`tbsss_upload_dirs`, Fase 2):** gerenciados pela operação (`OPERAÇÃO → Upload`) ou limpeza manual no servidor; acompanhe o espaço das partições utilizadas (§4.3).
* **Pelo cron** da conta que roda o SSS, como no exemplo do §4.0. Comece listando (`-print`) e só depois troque por `-exec rm -rf {} +`.

---

## 13. Monitoração (`health.py`; README §13)

```bash
# na <RAIZ>; usa a conta e os segredos do processo do --name (CR-032, D8)
python3 scripts/health.py --name agente0001      # [ensaiado]
```

Saída do ensaio (um agente saudável e outros ambientes sem agente):

```text
SSS CRITICAL - 6 problemas | healthy_agents=1 overdue_queue=0;500;5000 max_wait_min=0;30;120
CRITICAL: ambiente CLONE1 ativo sem nenhum agente saudavel
...
```

* **Códigos (padrão Nagios):** 0 OK, 1 WARNING, 2 CRITICAL e 3 UNKNOWN (configuração, segredos, conexão ou erro de banco). A primeira linha traz os dados de desempenho; depois vem uma linha por problema, os críticos primeiro.
* **Limites:** `--no-pid-min 2`, `--queue-warn 500`, `--queue-crit 5000`, `--wait-warn-min 30` e `--wait-crit-min 120`.
* **Agendamento:** pelo cron da conta, a cada 5 minutos, gravando a saída num arquivo (`var/<nome>/logs/health.txt`, exemplo no §4.0) e os avisos em outro (`health.err`: sondagem do driver, cliente Oracle); o código de saída e a primeira linha do `health.txt` dizem o estado. Com os dois no mesmo arquivo (`2>&1`), um aviso pode virar a primeira linha (achado no servidor 3067). Um monitoramento corporativo pode ler esse arquivo. Com a raiz compartilhada (§4.1), basta um `health.py` para a instalação inteira: ele lê o estado de todos os agentes no banco.

**O que fazer em cada alerta:**

| Linha | Ação |
|---|---|
| `versao do esquema N, esperada M` | O banco e o pacote estão em versões diferentes: aplique a migração ou volte o pacote (§18) |
| `agente X ATIVO sem heartbeat ha N s` | O agente caiu ou perdeu o banco: veja o log dele (§14) e o §15.3. Depois de `node_offline_timeout_s`, outro agente finaliza os tickets dele como `NODE_OFFLINE` |
| `agente X em risco` | Heartbeat atrasado além do fence: o agente já deve ter se isolado (`FENCED`) |
| `ambiente X ativo sem nenhum agente saudavel` | Nenhum agente saudável atende o ambiente: vincule o ambiente a um agente ativo na tela Agentes por Ambiente, ou desative o ambiente. Com o vínculo inicial (§7.1), aparece para todos os ambientes do grupo logo que o `agente0001` ou o `agente0002` para (`sss-stop.sh`); um agente derrubado sem parar (`kill -9`, queda) continua contando como saudável até o heartbeat vencer |
| `fila sem atendente: N tickets de AMB/INTERP` | Nenhum agente saudável atende o ambiente (CR-026: o interpretador não conta mais; INTERP é o do cadastro): suba um agente para o ambiente ou confira os agentes em risco |
| `fila vencida: N tickets PENDING, espera maxima M min` | Agentes sem vaga: veja `max_parallel_jobs` e o teto por script, e os scripts presos em `RUNNING` |
| `ticket N RUNNING sem PID` | O agente reservou e não iniciou: veja o log do agente para esse ticket |
| `agente X com configuracao divergente` | `call_timeout_ms` ou `misfire_policy` diferentes entre os agentes: iguale e reinicie o agente |

---

## 14. Logs (CR-005, CR-009; README §8.4 e §13)

### 14.1 Onde ficam

| Log | Caminho | Modo |
|---|---|---|
| Aplicação (web, agente, `init_db`) | `log_dir/internal/app/<instância>/AAAA/MM/DD/HH/MI/<nome>_<PID>.log`, com `<nome>` = `sss_web`, `sss_scheduler` ou `sss_init_db` | `0640` |
| Execução de cada ticket | `log_dir/<ambiente>/<script>/AAAA/MM/DD/HH/MI/ticket_<id>_<PID>.log` (ambiente e script em minúsculo, sem acento) | `0600` |
| Saída padrão dos processos | `var/<nome>/logs/<nome>.out`, pelo keepalive (§10.6) | — |

Na Fase 4, o `log_dir` padrão é `[storage] log_base_dir` (`<RAIZ>/var/logs`), compartilhado entre instâncias web e agentes (sobrescrevível por instância via `[storage] log_base_dir` ou `[logging] log_dir`); cada processo isola seus logs internos em `internal/app/<instância>/`. As saídas `.out`/`keepalive.log`/`health.txt` dos launchers permanecem locais em `var/<nome>/logs/`.

* O arquivo nasce na pasta do minuto em que o processo sobe e troca por tamanho (`app_log_max_bytes`) para a pasta do minuto atual. Com o mesmo nome no mesmo minuto, ganha o sufixo `_<n>`.
* **Retenção:** logs de execução (`<log_dir>/<ambiente>/...`) têm expurgo automático periódico pelo agente conforme `[storage] log_retention_days` (padrão `730` dias). Logs internos (`internal/app/`) não são apagados sozinhos (§12, README §11.3).
* Formato: `data-hora-ISO NÍVEL [pid=…] [agent=…] [ticket=…] [action=…] mensagem`. Os segredos saem como `****`.

### 14.2 Achar o log certo

```bash
# log da aplicação mais recente de um processo
# na <RAIZ>; L = log_dir compartilhado (padrao var/logs) e N = nome da instancia
L=var/logs; N=agente0001
find $L/internal/app/$N -name 'sss_scheduler_*.log' -printf '%T@ %p\n' | sort -n | tail -1 | cut -d' ' -f2-
# todas as linhas de um ticket no log do agente
grep -h "\[ticket=1000929\]" $(find $L/internal/app/$N -name 'sss_scheduler_*.log')
# o log de execução do ticket (direto no log_dir compartilhado)
find $L -path $L/internal -prune -o -name 'ticket_1000929_*' -print
# falhas de subida
grep -h "Subida abortada" $(find $L/internal/app -name '*.log')
```

### 14.3 Linhas `[SSS]` no log do ticket

Linha de alerta (CR-036), gravada uma vez no arquivo de log do ticket em disco: `[SSS] log local acima de <n> MB (alerta; o script continua)`. Toda finalização sem execução (pré-validação, falha ao iniciar, cancelamento antes do início) também grava diretamente no arquivo de log do ticket em disco uma linha `[SSS] <evento>: <código> (agente <id>)`, visível na tela do ticket. Exemplo: `[SSS] pre-validacao recusada: NOT_FOUND (agente agente0001)`.

### 14.4 Saída padrão do nó web

Desde o CR-021e o servidor web não grava `httpserver.log`: requisições e erros vão para o log da aplicação, que troca de arquivo por tamanho (§14.1) e é limpo à mão (§12). A saída padrão só recebe o que acontecer antes de o log abrir (ex.: Python sem o pacote da aplicação) e fica pequena. O keepalive a grava em `var/<nome>/logs/<nome>.out`. Um `httpserver.log` que tenha sobrado da versão com web2py pode ser apagado.

---

## 15. Problemas e soluções

Procure a linha indicada no log da aplicação do processo (§14.2). As mensagens são as do código.

### 15.1 Subida do agente (códigos de saída; README §8.12)

| Código | Linha no log (`CRITICAL ... [action=INICIO] Subida abortada: …`) | Causa provável | Ação |
|---|---|---|---|
| 1 (launcher) | `Erro: execucao como root nao e permitida.` (stderr) | Executado como root | Suba com a conta do SSS |
| 10 | `o agente nao pode rodar como root (README §8.12 passo 1)` | Idem, sem o launcher | Idem |
| 11 | `configuracao invalida: Arquivo de configuracao nao encontrado: <caminho>` | `config.ini` ausente ou `--config` errado | §7.1 |
| 11 | `configuracao invalida: [secao] chave: <motivo>` | Chave ausente, desconhecida ou fora da faixa | Compare com o modelo de `instance/exemplos/`; uma chave retirada só gera aviso "apague a linha" (CR-036, D6) |
| 11 | `child_locale <x> nao consta em locale -a, e nao ha outro locale UTF-8 (CR-007, R-17)` | Nenhum locale UTF-8 instalado | Instale o `C.UTF-8` (ou outro UTF-8, como `en_US.utf8`). Sem o `C.UTF-8` mas com outro UTF-8, o agente sobe com um WARNING e usa o substituto nos scripts (README §8.12, passo 2) |
| 12 | `secrets.cfg invalido: <reason>` (ex.: `Arquivo de segredos sem permissao de leitura`, chave `[crypto]` inválida) | Leitura, tipo de arquivo ou seções do `secrets.cfg` | Garanta leitura pela conta do SSS (recomendado `chmod 0600`, §7.2), chave mestra com pelo menos 32 bytes e confira §4.1 |
| 12 | `[crypto] master_key obrigatoria para credenciais do ambiente` ou `ambientes com DSN sem credencial no banco ou secrets.cfg: X` | Ambiente com token `enc1:` no cadastro sem chave mestra (com `load_secrets` não ocorre: sem `[crypto] master_key` vale a chave padrão), ou ambiente com DSN sem credencial efetiva | Acrescente a chave (§7.2), ou cadastre usuário e senha na tela de Ambientes (ou o fallback `[environment:<NOME>]`) |
| 13 | `work_dir <pasta> recusado: <motivo>` (ou `output_dir`) | A pasta existe mas não pode ser usada (arquivo no lugar, sem escrita, pasta do sistema); a que falta é criada na subida (CR-032, D12) | Corrija ou apague o que está no caminho e suba de novo |
| 13 | `<nome> <caminho> recusado: <código>` (`log_dir`, `work_dir`, `output_dir`) | Pasta sem escrita ou nas pastas do sistema | §4 e §8 |
| 14 | `Outra instancia do agente ja esta em execucao (<work_dir>/sss-<agent_id>.lock)` | Outro agente com o mesmo `work_dir` e `agent_id` | Pare o outro, ou use `config.ini` próprio (§7.1) |
| 15 | `sem conexao com o Oracle` ou `banco: <erro>` (ex.: `Versao do esquema incompativel: esperada N, encontrada M`) | Banco inacessível, driver (§15.2) ou versão do esquema | §15.2, §15.3 ou a migração (§18) |
| 16 | `agent_id duplicado: ...` | Outro agente ativo com o mesmo `agent_id` (com a raiz compartilhada, o mesmo nome no cron de dois servidores) | Nome único; cada nome no cron de um servidor só (§4.1) |
| 16 | `config_criticos diverge do agente X: local=... remoto=...` e `configuracao critica diferente da dos outros agentes (CR-007, R-23)` | `call_timeout_ms` ou `misfire_policy` diferentes entre agentes, ou agente de versão anterior ao CR-032 ainda ativo | §7.1 e §18.2 |
| 11 | `[agent] environments nao e mais aceita (Etapa 2) ...` (ou `ambientes_atendidos`) | `config.ini` de antes da Etapa 2 | Apague a linha; os ambientes do agente são definidos na tela Administração > Agentes por Ambiente (§7.1) |
| 11 | `<chave> nao e mais aceita no arquivo (CR-040) ... configure a chave <chave> na tela Administracao > Configuracoes` (ou `[connection_map]`, `[agent] output_dir`/`script_base_dir`, `a secao [agent] saiu`, `[web] ... so do config do web`) | `config.ini` ou `common.ini` de antes da fase C6 do CR-040 | Migração (§18.3): cadastre o valor na tela Configurações, depois apague a linha; caminhos vão para o `[storage]` |
| 17 | `leitura dos ambientes vinculados e das credenciais: <erro>` | Falha ao ler o vínculo (`tbsss_agent_envs`) ou o cadastro dos ambientes na subida | Confira o banco (§15.3) e se o esquema tem a tabela 19 (README §11.1). Ambiente inativo só gera `WARNING ambiente atendido X inativo: ignorado ate ser reativado`; agente sem vínculo sobe ocioso com WARN |
| 17 | `credencial incompleta no cadastro do ambiente X`, `token de credencial invalido no ambiente X` | Par usuário/senha parcial ou token que não é `enc1:` válido no cadastro | Em Administração → Ambientes, grave usuário e senha juntos (par parcial é recusado). Com o agente já no ar, o mesmo problema num ambiente vinculado depois não derruba o agente: gera `ERROR ambiente X fora do claim: <motivo>` e o ambiente fica sem claim até ser corrigido |
| 18 | `startup check: <erro>` | Falha ao conferir o que ficou da execução anterior | Veja as linhas `TALVEZ_INICIADO`, `ORPHAN_PROCESS` e `pasta do ticket nao removida` logo antes |
| 19 | `o processo tem N threads antes do primeiro spawn (...)` | Algo criou uma thread antes do primeiro script | Suba só pelo `bin/sss-scheduler.sh` (Python puro), nunca de dentro de outro processo |
| 20 | `REGISTRO_PERDIDO: <motivo>; encerramento TERMINATE` (com o agente já no ar) | A linha do agente em `tbsss_agents` (prefixo lógico; físico `tbsdev_`/`tbsprd_`) sumiu ou mudou de dono | Veja se alguém apagou a linha ou subiu outro agente com o mesmo `agent_id`; reinicie |

### 15.2 Cadeia de driver Oracle (`[action=SELECAO_DRIVER]`)

| Linha | Causa provável | Ação |
|---|---|---|
| `Sondagem do candidato Oracle 'thin' falhou: codigo=DPY-3010 categoria=INCOMPATIBLE` | Banco 11g (o Thin não conecta) | Normal se o Thick conectar em seguida; para evitar a tentativa, `driver_mode = thick` |
| `Sondagem do candidato Oracle 'thick' falhou: codigo=DPI-1047 categoria=LIBRARY` | Instant Client ausente ou fora do `ldconfig` | Instale o IC 19 e registre no `ldconfig`, ou defina `SSS_IC_DIR` (§6) |
| `Falha fatal: candidato forçado 'thick' falhou (thick (LIBRARY: IMPORT_ERROR))` (ou sondagem `codigo=IMPORT_ERROR categoria=LIBRARY`) | `python-oracledb` ou `cryptography` não instalados no Python 3.8 do servidor | Fixe `driver_mode = cx_oracle` em `instance/common.ini` (§6) |
| `Falha fatal de autenticacao Oracle com candidato 'thin' (codigo=ORA-01017). Cadeia interrompida para proteger a conta.` | Usuário ou senha errados, conta bloqueada ou senha expirada: o código trata como autenticação `ORA-01017`, `ORA-28000`, `ORA-28001`, `ORA-28002`, `ORA-28003`, `ORA-28007` e `ORA-28014`, e as mensagens `logon denied` e `account is locked` (`probe_driver._AUTH_ERRORS`) | Corrija a senha do papel no `secrets.cfg`. A cadeia para de propósito, para não bloquear a conta |
| `Falha fatal: todos os candidatos de driver Oracle falharam (thin (NETWORK: DPY-6005); thick (NETWORK: ORA-12541); cx_oracle (NETWORK: ORA-12541))` (capturada no ensaio, com o túnel do banco fora) | Listener inacessível: rede, firewall, DSN ou banco parado | `tnsping`/`nc -z <host> 1521` a partir do servidor; confira o `dsn` |
| `Falha de configuracao: python-oracledb 2.x nao e compativel com Python 3.6 ...` | Driver errado para o Python | Instale `python-oracledb < 2.0` ou use `driver_mode = cx_oracle` |
| WARNING `cliente Oracle X; o recomendado e o Instant Client 19` | Outro cliente no `ldconfig` ou no `SSS_IC_DIR` | Só aviso: o processo sobe. Se a conexão falhar, use o 19 no caminho de bibliotecas |
| WARNING `cliente Oracle sem call_timeout (DPI-1050): as chamadas ao banco ficam sem prazo` | Cliente abaixo do 18.1 (ex.: 12.2) | Só aviso: o SSS funciona sem o prazo por chamada. Para tê-lo, use um cliente 18 ou 19 no caminho de bibliotecas |
| `Falha de configuracao: driver_mode '<x>' invalido ...` | Valor errado no `config.ini` | `auto`, `thin`, `thick` ou `cx_oracle` |

### 15.3 Banco durante a operação

| Linha | Causa provável | Ação |
|---|---|---|
| `ciclo <nome> falhou: ... ORA-03113 ...` / `DPY-4011` / `ORA-12541`, seguido de `WARNING ... [action=RECONEXAO] Tentando reconexao com o Oracle (papel=agente)...` e, se falhar, `Falha na tentativa de reconexao: ...` | Queda de rede ou do banco | O agente reconecta sozinho (`Reconexao bem-sucedida`). Se demorar mais que `fence_timeout_s`, ele se isola (`FENCED`) |
| `CRITICAL ... FENCED: sem heartbeat confirmado ha N s (fence_timeout_s 90); M execucao(oes) encerrada(s), claims e desdobro suspensos ate o banco voltar` | O agente ficou sem confirmar o heartbeat por mais que `fence_timeout_s` | Restabeleça a conexão. Na volta: `FENCED encerrado: heartbeat confirmado; ...`. Os tickets que ele tinha terminam `FAILED`/`FENCED` |
| `SALTO_RELOGIO: o SYSDATE andou N s diferente do relogio monotonico; NODE_OFFLINE ...` | Ajuste brusco de relógio no banco ou no servidor | Use NTP em *slew*; a detecção de nó offline fica suspensa por um ciclo |
| `relogio local diverge do SYSDATE em N s (README §7.1)` | Servidor sem NTP | Ative o NTP |
| `CONEXAO_ACIMA_DO_PRAZO: orcamento da conexao Ns excede call_timeout_s Ms (CR-008, R-17)` | `CONNECT_TIMEOUT × tentativas × endereços` maior que o `call_timeout` | Ajuste o descritor (§5.4) |
| `WARNING ... [action=CLAIM] claim do ticket N pulado: linha do script S travada por outra sessao (ORA-30006, FOR UPDATE WAIT 5)` | Outra sessão segura a linha do script em `tbsss_scripts` (prefixo lógico; físico `tbsdev_`/`tbsprd_`) por mais de 5 s (edição presa ou sessão morta) | Ocasional é normal: o ticket volta no próximo ciclo. Persistente: o DBA procura a sessão em `v$lock`/`v$session` e a encerra; `SQLNET.EXPIRE_TIME` (§5.1) evita sessões mortas |

### 15.4 Tickets (status e motivo na tela e no log)

| Status/motivo | Linha no log do agente (e `[SSS]` no log do ticket) | Causa provável | Ação |
|---|---|---|---|
| `PENDING` que nunca sai | Nenhuma linha. No `health.py` e na tela de agentes: `fila sem atendente: N tickets de AMB/INTERP` | Nenhum agente saudável atende o ambiente do ticket (CR-026: o interpretador não conta) | Suba um agente para o ambiente ou recupere o agente em risco |
| `PENDING` que demora | `DISCO_LOG: N MB livres em log_dir (minimo M): sem claim` ou `DISCO_SAIDA: ...` | Disco quase cheio | Libere espaço (limpeza manual, §12) ou aumente a partição |
| `FAILED` / `PRECHECK_FAILED` | `pre-validacao recusada: <código>` e `[SSS] pre-validacao recusada: <código> (agente X)` | Ver os códigos abaixo | Ver abaixo |
| ↳ `NOT_FOUND`, `NO_ACCESS`, `NOT_A_FILE` | | O arquivo real não existe, não é legível ou não é arquivo, no servidor do agente | Corrija o arquivo no agente (§9) |
| ↳ `GROUP_OTHER_WRITABLE` | | Código legado (versões anteriores que recusavam escrita de grupo/outros) | Atualize os agentes (§18) ou `chmod go-w <arquivo>` |
| ↳ `SYSTEM_DIR`, `SSS_DIR`, `APP_DIR` | | Script nas pastas do sistema, nas do SSS (`log_dir`, `work_dir`, `output_dir`) ou na pasta da aplicação (CR-023) | Mova o script e corrija o cadastro |
| ↳ `UPLOAD_DIR_MISSING` | | Código legado (versões anteriores que bloqueavam o ticket; atualmente diretórios de Upload ausentes são omitidos com aviso no log) | Crie a pasta no servidor ou desative o diretório em `Diretórios de Upload` |
| ↳ `NO_BASE_DIR` | | Script com caminho relativo e **este** agente sem pasta base (CR-023; desde o CR-040, D-C6a, o agente sempre tem a do `[storage] script_base_dir`) | Confira o `[storage] script_base_dir` (§9) e suba de novo |
| ↳ `RELATIVE_PATH` | | Agente de versão anterior ao CR-023 diante de script com caminho relativo | Atualize todos os agentes do ambiente (§18) |
| ↳ `INTERPRETER_NOT_FOUND` | | Nenhum interpretador existe e é executável neste servidor (CR-027): nem o digitado no disparo, nem o do `#!`, nem o nome do cadastro (`python` e `python3` são tentados um pelo outro). Os nomes são procurados no `PATH` do agente; o log do ticket mostra uma linha `[SSS]` por tentativa pulada, antes da linha de recusa | Instale o interpretador, ajuste o `PATH` do serviço, corrija o `#!` ou dispare de novo com outro interpretador |
| ↳ `INTERPRETER_NOT_ALLOWED` | | O snapshot traz um interpretador fora da allowlist (ticket muito antigo ou gravado à mão) | Dispare de novo pela tela |
| ↳ `INTERPRETER_UNAVAILABLE`, `NO_SHEBANG`, `INTERPRETER_UNSAFE` | | Só de agente anterior ao CR-026 | Atualize os agentes (§18) |
| ↳ `UNSUPPORTED_VERSION` | | Ticket criado por uma versão anterior (snapshot antes da versão 5), ou agente anterior ao CR-026 diante de um ticket com snapshot versão 7 (ou anterior ao CR-025 com a 6) | Dispare de novo pela tela; no segundo caso, atualize os agentes (§18) |
| ↳ `REGISTRATION_CHANGED`, `SCRIPT_INACTIVE`, `NOT_HOMOLOGATED`, `ENVIRONMENT_INACTIVE`, `NO_PERMISSION` | | O cadastro mudou entre o disparo e a execução | Confira o cadastro e dispare de novo |
| ↳ `DB_ERROR: ORA-nnnnn` | `falha antes do spawn: DB_ERROR: ...` | Erro de banco na pré-validação | Veja o código ORA |
| `FAILED` / `SPAWN_ERROR` | `falha antes do spawn: <erro>` e `[SSS] falha ao iniciar: <erro> (agente X)` | Não foi possível criar o log ou o processo (disco, permissão) | Veja o erro; confira o §8 |
| `FAILED` / `TIMEOUT` | `encerramento pedido: TIMEOUT` | Passou do `timeout_s` do script (ou `script_timeout_s`) | Ajuste o cadastro |
| `FAILED` / `FENCED` | `FENCED: ...` (§15.3) | O agente perdeu o banco durante a execução | §15.3 |
| `FAILED` / `NODE_OFFLINE` | No **outro** agente: `NODE_OFFLINE: ticket(s) N marcado(s) (heartbeat de outro agente vencido ha mais de 180 s)` | O agente dono caiu (ex.: `kill -9`, servidor desligado) | Religue o agente; o filho que ficou vivo é encerrado na religação |
| `FAILED` / `ORPHAN_PROCESS` | Na subida: `ticket finalizado na subida: FAILED/ORPHAN_PROCESS (processo sem acompanhamento)` ou `(PID sem pasta local)` | O agente reiniciou e não pôde acompanhar o processo | Confira no servidor se o script terminou; dispare de novo se precisar |
| Sem status gravado | `OWNERSHIP_LOST: o ticket ja nao e deste agente; nenhum status gravado` | Outro agente marcou o ticket (normalmente `NODE_OFFLINE`) enquanto este estava fora | Veja o heartbeat e a rede deste agente; o resultado real fica só no log local |
| `CANCELLED` / `CANCEL_USER` | `ticket finalizado: CANCELLED/CANCEL_USER ...` | Cancelado pela tela | — |

### 15.5 Agendamentos

| Linha (`WARNING ... regra pausada: <MOTIVO> (<detail>)`) | Causa | Ação |
|---|---|---|
| `USER_INACTIVE`, `SCRIPT_INACTIVE`, `ENVIRONMENT_INACTIVE` | O responsável, o script ou o ambiente foram desativados | Reative e retome a regra pela tela |
| `NO_PERMISSION` | O responsável perdeu a permissão de executar | Ajuste o perfil e retome |
| `INVALID_PARAM` | Os parâmetros gravados não valem mais | Edite a regra |
| `INVALID_CRON` (também `regra pausada: INVALID_CRON (sem proxima ocorrencia no horizonte)`) | Expressão sem próxima ocorrência em `cron_horizon_days` | Corrija a expressão |
| `INTERNAL_ERROR` | Três falhas seguidas de banco na mesma regra, ou outro erro inesperado | Veja as linhas anteriores da regra no log do agente |
| `MISFIRE: N ocorrencia(s) perdida(s) (politica X, tolerancia N s)` | Agentes parados além da tolerância | Esperado depois de parada longa |
| `SKIP_OVERLAP_PRESO: o ticket N esta X ha mais de N s; precisa de atencao` | O ticket anterior da regra não termina | Veja o ticket |

### 15.6 Nó web

| Sintoma | Linha / onde ver | Causa | Ação |
|---|---|---|---|
| HTTP 500 em todas as telas | `CRITICAL ... Subida abortada: configuracao invalida: ...` no `sss_web_<PID>.log` (ou no stderr, se o `log_dir` não aceita escrita) | Configuração, segredos ou banco | Corrija pelo motivo da linha; o detalhe de cada erro 500 fica no log `sss_web` (§14), com o id de ocorrência mostrado na tela |
| "Requisição recusada." (HTTP 403) nos formulários | `requisicao rejeitada (motivo=origem ...)` | URL de acesso fora de `allowed_origins` | §10.4 |
| Idem | `motivo=csrf` | Página aberta há muito tempo | Recarregue e repita |
| Ninguém entra por HTTP atrás de um proxy HTTPS | — | O proxy manda `X-Forwarded-Proto: https` e o cookie sai `Secure`, mas o navegador chega por HTTP | Acesse pela mesma URL do proxy, ou direto pela porta do `run_web.py` (§10.4) |
| Um usuário não entra: "Houve muitas tentativas com a senha errada..." | — | Bloqueio após `login_max_attempts` | Aguarde `login_lockout_s` ou desbloqueie em Gestão de Usuários |
| `CRITICAL servidor web nao subiu em 127.0.0.1:18000: ...` (o web sai com código 3) | log `sss_web_<PID>.log` (ou `var/web0001/logs/web0001.out`) | Porta ocupada | `ss -ltnp \| grep :18000` |

### 15.7 Keepalive, saúde e pacote

| Linha | Causa | Ação |
|---|---|---|
| `falhou ao subir: veja var/<nome>/logs/<nome>.out` (`keepalive.log`, código 3) | O processo saiu logo depois de subir | Leia o `.out` e o log da aplicação (§14, §15.1) |
| `recusado: o web precisa da porta` (`keepalive.log`) | Faltou `<nome>:<porta>` na linha do cron | §10.6 |
| `config.ini: chave [retention] ... ignorada` ou `secao [purge] ignorada` (WARNING na subida) | Linha antiga de antes do CR-030 | Apague a linha (o processo sobe normalmente) |
| `SSS UNKNOWN - falha ao conectar no Oracle: ...` (`health.py`) | Conta do processo ou rede | §15.2 |
| `SSS UNKNOWN - configuracao invalida: ...` | `config.ini` ou `secrets.cfg` do `--name` (o `health.py` usa a conta do processo, CR-032) | §7 |
| `Pacote recusado:` (`package.py`, código 1) | Segredo, bytecode ou código de DEV na árvore | Gere de uma cópia limpa (§3) |

---

## 16. Rotações de segredos

* **`cookie_key`** (nó web): gere um novo (§7.2), grave no `instance/secrets.cfg` e reinicie todos os webs juntos. **Todas as sessões são invalidadas**; os usuários entram de novo.
* **Senha da conta Oracle** (a conta única do §4.0, ou `sss_web`/`sss_agente`): troque a senha no banco, grave a nova no `[oracle] password` do `instance/secrets.cfg` e reinicie os processos. Com a senha antiga, a cadeia de driver para em `ORA-01017` (§15.2).
* **Senha de ambiente no banco:** altere em Administração → Ambientes. Campo de senha vazio mantém o valor atual; a opção explícita de remoção limpa o par e reativa o fallback legado, se houver. O agente usa a alteração no próximo ticket, sem precisar reiniciar.
* **Senha de ambiente legada** (`[environment:X]`): atualize o bloco em `instance/secrets.cfg`; agentes em execução já carregaram esse fallback, então reinicie os agentes que atendem o ambiente. O processo recebe a senha somente em `PADRAO_VALOR_RUN_CONEXAO_BD` e `SSS_ENVIRONMENT_CONNECTION`, em memória.

---

## 17. Backup e restauração (CR-007, R-18; CR-008, R-18)

* **Backup:** o esquema (RMAN ou Data Pump do owner), a pasta `instance/` (com o `secrets.cfg`, em cofre) e os logs locais conforme a política da empresa.
* **Depois de restaurar o banco** (restore ou *flashback*): o banco volta a um instante anterior, mas os scripts executados depois dele já produziram efeito. Antes de religar qualquer agente:
  1. pare todos os agentes e anote o **instante de restauração** (o do backup ou do *flashback*);
  2. finalize como `FAILED`/`ORPHAN_PROCESS` os tickets `RUNNING` restaurados que têm PID (eles se referem a processos que não existem mais);
  3. **revise** os tickets `PENDING` e os `RUNNING` sem PID criados antes do instante de restauração. Compare com os logs locais dos agentes (`log_dir/<ambiente>/<script>/AAAA/MM/DD/HH/MI/ticket_<id>_<PID>.log`), que sobrevivem à restauração. Os que já rodaram depois do backup são cancelados pela tela (auditado como `TICKET_CANCEL` com o login do operador), nunca apagados;
  4. para não repetir ocorrências de agendamento já cumpridas, configure temporariamente `misfire_policy` = `SKIP` na tela Administração > Configurações (escopo Global, vale para todos os agentes e para o web sem reiniciar, CR-040 C5) para a primeira subida; volte a `RUN_ONCE` depois que o primeiro desdobro avançar as regras;
  5. avance as sequences de `tbsss_tickets` e `tbsss_audit` (prefixo lógico; físico `tbsdev_`/`tbsprd_`) acima do maior id visto nos logs locais e no log da aplicação. O DBA recria a sequence com `START WITH` maior; o 11g não tem `ALTER SEQUENCE ... RESTART`. Assim nenhum id se repete entre o banco e os arquivos locais;
  6. religue os agentes. O startup check limpa as pastas locais.

---

## 18. Atualização de versão e retorno [ensaiado no CR-031 e no CR-035]

### 18.1 Atualização no lugar (CR-028, D10)

O código é trocado **no lugar** pelo `bin/sss-update.sh`. `instance/`, `var/` e `scripts_ambiente/` não são tocados (de `instance/`, só `instance/exemplos/` é trocado):

1. Gere e confira o pacote novo (§3). Leia as notas da versão (§18.2) e, se o esquema mudou, combine a janela com quem roda o SQL.
2. Pare o web e **todos** os agentes: `bin/sss-keepalive.sh --pause <nome>` de cada um, `bin/sss-stop.sh` nos agentes e `SIGTERM` no web (§10.6). Com a raiz compartilhada (§4.1), em **todos** os servidores. Com SQL de migração, aplique-o agora (§5.2). Com o `bin/sss-ctl.sh`, basta `bin/sss-ctl.sh stop` (e, no passo 5, `bin/sss-ctl.sh start`).
3. Atualize:
   ```bash
   # na pasta onde estão o pacote e o SHA256SUMS
   <RAIZ>/bin/sss-update.sh sss-<versao>.tar.gz
   # a última linha mostra o comando de retorno: <RAIZ>/bin/sss-update.sh <RAIZ>/var/update/<data>/sss-retorno-<data>.tar.gz
   ```
   O comando confere o pacote (`SHA256SUMS` externo e interno) e recusa root (código 1), pacote inválido ou sem permissão para criar `var/update/` (código 2, nada muda) e um Python (`python*` ou o executável do `PYTHON`) rodando um comando do SSS a partir da `<RAIZ>` neste servidor (código 3, nada muda). Ele guarda o código atual num pacote de retorno, no mesmo formato, em `var/update/<data>/`, e troca só `bin/`, `docs/`, `scripts/`, `src/`, `AGENTS.md`, `README.md`, `SHA256SUMS` e `instance/exemplos/`. A extração e o código anterior ficam em `<RAIZ>/.update-<data>/` (mesma partição da raiz: a troca é por renomeação), apagada no sucesso. Código 4: falha no meio da troca; o código anterior fica em `.update-<data>/anterior/` e o retorno é o pacote impresso.
   * **`bin/` é trocado inteiro:** um arquivo local que você tenha posto em `bin/` some (fica só no pacote de retorno). Guarde scripts próprios fora do código (por exemplo em `scripts_ambiente/`) e as variáveis de runtime do servidor (Oracle 12c, Python 3.8, locale) em `instance/env.sh` (`chmod 600`, §10.5), que é preservado junto com `instance/`.
   * **Pacotes de retorno:** `var/update/<data>/` não é apagado sozinho. Depois de validar a versão nova, apague à mão os que não quiser guardar.
4. Compare o `instance/common.ini` e cada `instance/<nome>/config.ini` com os modelos novos (`diff instance/exemplos/agente0001/config.ini.example instance/agente0001/config.ini`, e o mesmo para o `agente0002`). Chave obrigatória nova ou removida aparece na subida como `configuracao invalida` (§15.1); chave retirada só gera aviso.
5. Suba e valide (§11): `bin/sss-keepalive.sh --resume` de cada nome e uma passada do `sss-keepalive.sh` (ou espere a do cron).

**Retorno:** pare tudo de novo (como no passo 2) e rode o comando de retorno impresso no passo 3. Com migração de esquema, o retorno precisa também do SQL de retorno ou do backup do banco (§17).

### 18.2 Notas por versão (estrutura por processo)

Do mais novo para o mais antigo. Quem vem de uma versão anterior aplica na ordem cronológica. As notas da instalação anterior ao CR-028 (`/opt/sss/app`) estão em `docs/architecture/DEPLOYMENT-history.md`.

* **Arquivos enxutos (18/12/2026, CR-040, fases C5 e C6):** o agente e o web leem os ajustes de `tbsss_settings` (tela Configurações) e o papel vem do prefixo do nome. Os `config.ini` e o `common.ini` antigos recusam a subida (código 11) até serem enxugados; siga o §18.3. Pare todos os agentes antes de subir o primeiro novo: o `critical_config` passou a ser só `call=<s>`.
* **Grupos de execução (18/12/2026, CR-042, fase G1):** nova exceção de corte limpo, ainda na `SCHEMA_VERSION = 1`, agora com 24 tabelas (`tbsss_exec_groups`, `tbsss_exec_group_steps`, `tbsss_group_runs` e `tbsss_group_run_steps`, sem seed) e a 19ª funcionalidade (`MANAGE_EXEC_GROUPS`, só no `ADMINISTRADOR`). Um banco v1 de 20 tabelas **não precisa ser recriado**: com autorização operacional, aplique `docs/sql/04_add_exec_groups_<owner>_<prefixo>.sql` com o SSS no ar (só cria objetos, nada apaga, e pode rodar de novo) e confira com o `99_validate_deploy_<owner>_<prefixo>.sql` (zero falhas). Até as fases G4 a G6 do CR-042, nenhuma tela nem o agente usam as tabelas novas (README §11.1).
* **Configurações (18/12/2026, CR-040, fase C1):** nova exceção de corte limpo, ainda na `SCHEMA_VERSION = 1`, agora com 20 tabelas (`tbsss_settings`, sem seed). Um banco v1 sem a tabela é incompatível e só recebe a tabela por recriação com autorização operacional (README §11.1); até as próximas fases do CR-040, nenhum processo lê a tabela e a configuração continua no `config.ini`.
* **Agentes por Ambiente (17/12/2026, Etapa 2):** exceção autorizada de corte limpo, ainda na `SCHEMA_VERSION = 1`, agora com 19 tabelas (`tbsss_agent_envs`) e a 17ª funcionalidade (`MANAGE_AGENT_ENVS`). Um banco v1 sem a tabela é incompatível: a recriação apaga dados e só com autorização operacional (README §11.1). Antes de subir esta versão, apague a linha `environments` do `[agent]` de cada `instance/agente*/config.ini` (senão a subida é recusada, código 11) e deixe `SSS_AGENTES` do `sss_vars.sh` só com os códigos; o vínculo inicial vem do seed e o resto é feito na tela Agentes por Ambiente.
* **Parâmetros CSV (16/12/2026; tela renomeada para Parâmetros Compartilhados em 17/12/2026):** corte limpo autorizado com 18 tabelas e `SCHEMA_VERSION = 1`, incluindo `tbsss_param_records` e as funcionalidades `VIEW_PARAM_RECORDS` e `MANAGE_PARAM_RECORDS`. Um banco anterior também pode informar versão 1: confira sua estrutura e obtenha autorização operacional antes de qualquer recriação, que apaga dados. O agente sincroniza `params.csv` na inicialização e periodicamente; as opções e a leitura estão no README §5.13.

* **Credenciais de ambiente (17/12/2026):** a instalação limpa v1 inclui `environment_user`, `environment_password_enc` e `ck_tbsss_env_cred`; `SCHEMA_VERSION` continua 1, sem migração. Um esquema v1 anterior sem esses objetos não é atualizado automaticamente; a validação do `init_db` o recusa. Recriação de esquema exige autorização operacional e backup, mesmo quando se planeja instalação limpa.

* **11966d7: perfis renomeados (sem mudança de esquema; muda o seed).**
  * `ADMINISTRATOR` → `ADMINISTRADOR`, `OPERATOR_PROD` → `OPERADOR`, `READ_ONLY` → `CONSULTA`; o perfil `OPERATOR_HML` e o usuário `op.hml` saíram do seed.
  * Os perfis novos só vêm num **esquema novo**, pelo `01_deploy` (o caso do 3067, com `tbsdev_`/`tbsprd_` criados do zero).
  * Num esquema em uso, **não rode o `init_db`** nem SQL avulso: renomeie os perfis pela tela (Perfis) e mova os usuários para eles pela tela (Usuários); as duas mudanças ficam na auditoria. O perfil `OPERATOR_HML` e o usuário `op.hml`, se não forem usados, são inativados pela tela.
* **a75e3c1: prefixo das tabelas fixo pelo ambiente (muda o nome físico das tabelas).**
  * O prefixo deixa de ser parametrizado: `tbsprd_` em PROD e `tbsdev_` em qualquer outro ambiente (§10.5). `[oracle] table_prefix` só gera aviso; apague a linha.
  * Atualizar uma instalação com outro prefixo (`s3dev_`, `s3prd_`, `ssdev_`, `tbsss_`...) faz a subida do agente falhar com **código 15** (`banco: <erro>`, com `ORA-00942` na tabela de controle `<owner>.tbsdev_control`/`tbsprd_control`) até haver as tabelas `tbsdev_`/`tbsprd_` no owner. O procedimento está no `docs/DEPLOYMENT-SERVER.md`, seção "Migração para o prefixo fixo (a75e3c1)".
  * **Uma instalação por tipo por owner:** dois DEV (ou dois PROD) no mesmo owner dividiriam as mesmas tabelas.

* **Fase 5: Simplificação estrutural final (corte limpo — zero LOBs, 17 tabelas e agente único multi-ambiente).**
  * Esquema consolidado em **17 tabelas** (contagem da época; hoje são 18) (`SCHEMA_VERSION = 1`): remove a antiga tabela normalizada de respostas (as respostas vêm diretamente do snapshot JSON `submitted_params["answers"]`), converte `tbsss_tickets.submitted_params` e `tbsss_schedules.params_json` de LOB para `VARCHAR2(4000 CHAR)` (com limite validado de `4.000` caracteres e `4.000` bytes UTF-8) e remove as opções/cláusulas de LOB Storage, regenerando os 6 scripts oficiais em `docs/sql/` (`tbsdev_` e `tbsprd_`).
  * Topologia padrão simplificada em `instance/exemplos/agente0001/config.ini.example` e `bin/sss-install.sh`: **1 Web (`web0001`) + 1 Agente multi-ambiente (`agente0001`**, `GFPREPROD,CLONE2,CLONE1,CLONE6,CLONE7`, `max_parallel_jobs = 8`). Substituída em 17/12/2026 pela topologia temporária da Etapa 1 (1 web + 2 agentes, §7.1).
  * **Retorno:** bancos zerados com o `02` → `01` da Fase 5 devem recriar o esquema da versão anterior caso haja rollback completo de versão.
* **Fase 4: Logs 100% em disco compartilhado (corte limpo — sem log no banco).**
  * Esquema consolidado para eliminar as antigas colunas de log/controle e `'LOG_LIMIT'` de `tbsss_tickets`, e regenerar os 6 scripts oficiais em `docs/sql/` (`tbsdev_` e `tbsprd_`).
  * Novas chaves em `[storage]` (`instance/common.ini`, sobrescrevíveis em qualquer instância `web*` ou `agente*`): `log_base_dir = var/logs` e `log_retention_days = 730` (2 anos por padrão). Se `[logging] log_dir` estiver preenchido no `config.ini` da instância, prevalece sobre `[storage] log_base_dir`. `[logging] max_log_size_bytes` passa a ser ignorada com aviso.
  * Logs internos da aplicação passam a ser isolados por instância (`<log_dir>/internal/app/<nome_instancia>/AAAA/MM/DD/HH/MI/`), evitando colisão quando web e agentes compartilham `log_base_dir`. A leitura, o mascaramento em tempo real (`ticket_masker`) e o download Web operam diretamente em disco (`src/sss/platform/log_area.py`), e o agente faz expurgo periódico de logs de execução vencidos (`log_retention_days = 730`).
  * **Retorno:** bancos zerados com o `02` → `01` da Fase 4 devem recriar o esquema da versão anterior caso haja rollback completo de versão.
* **Fase 3: Saídas 100% em disco compartilhado (corte limpo — zero BLOB).**
  * Esquema atualizado para **18 tabelas** (`SCHEMA_VERSION = 1`): remove completamente a tabela de saídas em BLOB no Oracle e regenera os 6 scripts oficiais em `docs/sql/` (`01_deploy_sss_<owner>_<prefixo>.sql`, `02_rollback_sss_<owner>_<prefixo>.sql` e `99_validate_deploy_<owner>_<prefixo>.sql` para `tbsdev_` e `tbsprd_`).
  * Novas chaves em `[storage]` (`instance/common.ini`, sobrescrevíveis em qualquer instância `web*` ou `agente*`): `output_base_dir = var/outputs` e `output_retention_days = 730` (2 anos por padrão). Se `[agent] output_dir` estiver omitido, o agente herda `[storage] output_base_dir`; se escrito vazio (`output_dir =`), desliga `SSS_OUTPUT_DIR`; se preenchido, sobrescreve para aquele agente.
  * Pós-execução sem empacotamento e sem tabela de saída: os arquivos gravados pelo script em `SSS_OUTPUT_DIR` permanecem diretamente no disco compartilhado; a tela `OPERAÇÃO → Saídas` e o quadro **Saída** no detalhe do ticket lêem e servem os arquivos e o `.zip` em streaming direto do disco.
  * **Retorno:** o pacote de retorno; bancos já zerados com o `02` → `01` da Fase 3 devem recriar o esquema da versão anterior caso haja rollback completo de versão.
* **Módulo Arquivos de Scripts (`MANAGE_SCRIPT_FILES`, sem mudança de tabela no Oracle):**
  * Adiciona a 14ª funcionalidade RBAC (`MANAGE_SCRIPT_FILES` — *"Arquivos de Scripts"*, módulo `ADMIN`, concedida no seed ao perfil `ADMINISTRADOR`), mantendo **17 tabelas** e zero LOBs.
  * Novas chaves opcionais em `[storage]` (`instance/common.ini`, sobrescrevíveis por instância `web*`/`agente*`): `script_base_dir = scripts_ambiente` e `script_upload_max_size_mb = 1024` (1 GiB padrão para upload em `script_files/send` com sessão logada).
  * Bancos novos já recebem `MANAGE_SCRIPT_FILES` pelo `01_deploy_sss_<owner>_<prefixo>.sql`. Bancos DEV/PROD existentes não têm migração automática: veja a seção 15.3 do `docs/DEPLOYMENT-SERVER.md` (esquema legado de 17 tabelas).
* **Fase 2: Módulo Upload em disco, persistência de `SSS_WORK_DIR` e governança `agente*`/`web*` (corte limpo).**
  * Esquema atualizado com `tbsss_upload_dirs` (`code` até 500 chars) e catálogo com `UPLOAD_ACCESS` e `MANAGE_UPLOAD_DIRS` (total atualizado para 14 funcionalidades com `MANAGE_SCRIPT_FILES`). O DDL oficial completo está em `docs/sql/01_deploy_sss_<owner>_<prefixo>.sql` (e o rollback em `docs/sql/02_rollback_sss_<owner>_<prefixo>.sql`).
  * Nova seção opcional `[storage]` em `instance/common.ini`: `work_dir_retention_days = 365`, `shared_base_dir = var/shared` e `upload_max_size_mb = 15360`. Chaves aposentadas (`input_dir`, `script_work_dir`, `files_dir`, `input_upload_max_bytes`, `files_upload_max_bytes`) geram apenas aviso.
  * Todos os agentes devem iniciar com `agente` (`agente*`) e as instâncias web com `web` (`web*`), validado no boot.
  * O script recebe `SSS_WORK_DIR` (`var/<agente>/works/ticket_<id>/`, preservada até `work_dir_retention_days`) e `SSS_UPLOAD_DIRS_FILE` (apontando para `var/<agente>/upload_dirs.env` com `SSS_UPLOAD_DIRS` e `SSS_UPLOAD_<CODE>_DIR`) no `sss_context.env` (`SSS_CONTEXT_FILE`). A tela `OPERAÇÃO → Upload` opera diretamente em disco (§4.1, §8).
  * **Retorno:** o pacote de retorno; as funcionalidades novas ficam no banco, sem efeito na versão anterior (os perfis podem desmarcá-las).
* **CR-036: alertas no lugar de bloqueios (sem mudança de esquema).**
  * Log local do ticket acima de `max_local_log_size_bytes`: só alerta (`[SSS] log local acima de <n> MB`); o script continua. (Na Fase 4, o código legado de encerramento por limite de log no banco foi removido de vez.)
  * Os scripts herdam o limite de arquivos abertos da conta (antes, fixo em 1024); o *core dump* continua desligado.
  * A saída não tem mais limite de tamanho nem de arquivos: toda a saída fica em disco (§5.5; acompanhe a partição de `[storage] output_base_dir`). `output_max_bytes` e `output_max_files` no `config.ini` só geram aviso; apague as linhas.
  * O prazo de 120 s do empacotamento e o da entrega de um arquivo da tela Entrada só alertam; o zip e a gravação terminam. Uma entrega travada (disco ou NFS pendurado) segura as seguintes até a parada do agente: o WARNING `entrega <id> passou de 120 s` é o sinal para investigar.
  * `[app] data_backend`, `[agent] script_owner_uids` e `ambientes_exigem_hash` só geram aviso (antes, recusavam a subida).
  * **Retorno:** o pacote de retorno. A versão anterior volta aos limites dela (20 MiB e 1.000 arquivos por saída, ou as linhas de `output_max_*`, se ainda estiverem no `config.ini`): uma saída maior volta a ficar `EXCEEDED`, e um log acima do limite volta a encerrar o script.
* **CR-033 e CR-034 (sem mudança de esquema nem de config).** Ensaiados no PROD de `5c0383d` para `e0030e7`, com retorno (CR-035).
  * O pacote não leva mais `docs/homologation/` (CR-033, D3): a pasta some do servidor na atualização.
  * `check_env.py --name <nome>` passa a **conectar ao banco** sempre (CR-034, D6), com uma linha do orçamento da conexão (`AVISO` não reprova); sem processo, sai com 2. Use-o antes da subida (§6).
  * `health.py` não grava mais `health_<PID>.log` com a configuração inválida (D7): o motivo fica só no `health.txt` do cron.
  * `[app] name` igual a `init_db`, `seed` ou `purge` é recusado também no web (D9); `sss-stop.sh --config` segue a mesma regra de nome (D10). Confira os nomes antes de atualizar.
  * **Retorno:** o pacote de retorno do `sss-update.sh`, sem SQL.

* **Pastas no plural (CR-032, 032e, D21).** As pastas que saem do nome do agente passam a `var/<nome>/works` e `outputs`. Na primeira subida da versão nova, o agente renomeia sozinho as anteriores (`work`, `output`), com a linha `pasta renomeada` no log; nada a fazer à mão. Ajuste os `find` da limpeza manual no `crontab` (§4.0 e §12). Com uma pasta escrita no `config.ini`, nada muda. A pasta `var/exec/` do helper (CR-028) não é mais usada e pode ser apagada.
* **CR-032: com tudo parado em todos os servidores.**
  * **`critical_config`:** passa a ser `call=<s>;misfire=<política>` (D16). Um agente novo convivendo com um antigo seria recusado (código 16); por isso, nenhum agente antigo pode estar ativo quando o primeiro novo sobe.
  * **Chaves retiradas, que só geram aviso** (apague as linhas):
    * no `config.ini`: `[app] sss_env` (D11), `[agent] exec_users`, `exec_work_dir`, `helper_path` (D7) e os ajustes finos que viraram fixos (README §12.1);
    * no `secrets.cfg`: a seção `[monitor]` (D8).
  * **Arquivos únicos do servidor:**
    * o `secrets.cfg` passa a ser um só, em `instance/secrets.cfg` (D14). O antigo, em `instance/<nome>/`, ainda é lido, com aviso para mover;
    * o `[oracle]` pode ir para `instance/common.ini` (D18; opcional, a chave do processo vence).
  * **Sem helper:** saem o `bin/sss-helper`, o usuário de execução e o `sudoers`. Se uma instalação antiga os tinha, apague `/etc/sudoers.d/sss`, a pasta `sss-root/` ao lado da `<RAIZ>` e `var/exec/` (com root).
  * **Sem monitor:** o `health.py` usa a conta do `--name`; a conta `sss_monitor` pode ser removida pelo DBA.
  * **Ambiente sem credencial efetiva:** agente com ambiente atendido com DSN precisa do par completo em `tbsss_environments` ou do fallback `[environment:<NOME>]`; a chave mestra deve estar em `[crypto]` para credencial de banco. Sem fonte válida, a subida é recusada.
  * **Retorno:** a versão anterior volta a exigir o que ela usava (por exemplo, o helper e o `sudoers` dela fora de DEV).
* **Purge retirado (CR-030): com tudo parado.**
  * Saíram o comando `purge.py`, a conta e o papel `purge`, a seção `[retention]`, as retenções de `[logging]` e a limpeza automática dos logs da aplicação. A limpeza passa a ser manual (§12, README §11.3).
  * Tire do `cron` a linha do `purge.py` e, do monitoramento, o `--purge-days`. As linhas antigas do `config.ini` e o `[purge]` do `secrets.cfg` só geram aviso; apague-as.
  * O esquema perde as duas colunas da concessão. Num banco já instalado, aplique (troque `openrisow` pelo owner e `tbsdev_`/`tbsprd_` pelo prefixo do ambiente):
    ```sql
    ALTER TABLE openrisow.tbsprd_control DROP (purge_owner, purge_lease_until);
    ```
  * **Retorno:** a versão anterior precisa das colunas de volta (`ALTER TABLE openrisow.tbsprd_control ADD (purge_owner VARCHAR2(40 CHAR), purge_lease_until DATE)`), das linhas de `[retention]` e do cron do purge.

---

### 18.3 Migração dos arquivos para a tela Configurações (CR-040, fase C6)

Pré-requisito: banco com a tabela `tbsss_settings` (20 tabelas ou mais; recriação só com autorização, §18.2) e o web novo no ar. A ordem evita que um ajuste se perca:

1. Antes de atualizar, anote os valores que cada `config.ini` e o `common.ini` têm além do mínimo: tudo do `[agent]` (por exemplo, `max_parallel_jobs`, `env_passthrough`), `[connection_map]`, `[logging] level`, `app_log_max_bytes` e `max_local_log_size_bytes`, e, do `[storage]`, as retenções e os tetos de upload (lista completa: README §12.1, tabela "Chaves no banco"). Sem nada anotado, vale o padrão do sistema.
2. Pare os agentes (`bin/sss-ctl.sh stop`), atualize o código (§18.1) e enxugue os arquivos: no agente, só `[app] name`; no web, `[app] name` e `[web] allowed_origins`; no `common.ini`, o `[oracle]` e os caminhos do `[storage]`. Faça uma cópia antes (`cp -p <arquivo> <arquivo>.bkp`).
3. Suba o web e cadastre os valores anotados em Administração > Configurações: as chaves globais no escopo Global, as do agente no escopo de cada `agente*` (o campo "outro código" abre um agente que ainda não subiu) e as do web no escopo do `web*`.
4. Suba os agentes (`bin/sss-ctl.sh start`). Um arquivo esquecido recusa a subida com o código 11 e a mensagem que diz a chave e a tela (§15).

## 19. Checklist pré-produção

- [ ] Estrutura por processo (CR-028): `<RAIZ>` = `/portaloptrib/TESHUVA/SSS/PROD/script_scheduling_service`, um `instance/<nome>/` por processo com `[app] name` igual ao nome da pasta, e nomes únicos em toda a instalação
- [ ] `instance/common.ini` com o `[oracle]` (CR-032, D18) e nenhum `config.ini` de processo repetindo o `[oracle]` sem motivo
- [ ] `instance/secrets.cfg` único, legível pela conta do SSS (recomendado `0600`), com `[crypto] master_key` própria (sem ela, a subida avisa que usa a chave padrão do código) e, apenas se necessário, fallback `[environment:*]`; cada ambiente com DSN tem credencial efetiva no banco ou no fallback
- [ ] Nenhuma linha `[app] sss_env`, `data_backend`, `exec_users`, `exec_work_dir`, `helper_path`, `script_owner_uids`, `ambientes_exigem_hash`, `output_max_bytes`, `output_max_files`, `[retention]`, `*_retention_days`, `[purge]` nem `[monitor]` (só geram aviso)
- [ ] Espaço da partição do `var/` e dos diretórios cadastrados em `tbsss_upload_dirs` acompanhado (§4.3)
- [ ] Alerta de espaço da partição de `[storage] output_base_dir` combinado: a saída fica em disco compartilhado, sem teto por ticket (§5.5, CR-036)
- [ ] Na tela, sem a faixa de ambiente e com o rodapé `Ambiente PROD`; no log de subida, `ambiente da instalacao: PROD`
- [ ] Limpeza manual combinada: quem roda o SQL do banco e o `find` dos arquivos, e com que frequência (§12, README §11.3)
- [ ] `[web] allowed_origins` com a URL que os usuários digitam (§10.4)
- [ ] Nível de log `log_level` = `INFO` na tela Configurações (padrão; CR-040)
- [ ] `call_timeout_ms` igual em todos os agentes (os demais tempos são fixos, CR-032; a `misfire_policy` é global no banco, CR-040)
- [ ] Nenhuma chave da tabela "Chaves no banco" (README §12.1) nem `[agent]`/`[connection_map]` nos `config.ini` e no `common.ini` (CR-040 C6: recusam a subida, código 11)
- [ ] Combinação de driver registrada (linha `driver=... modo=... servidor=... cliente=...` de cada processo)
- [ ] `ls <RAIZ>` sem `dev/`, `applications/`, `gluon/` nem `web2py.py`; `src/sss/web/controllers/dev.py` ausente
- [ ] Com script de caminho relativo (CR-023): a pasta base existente e a linha `pasta base dos scripts` no log de subida e no painel de agentes (§9)
- [ ] Interpretador (CR-025, CR-026): o `PATH` do cron acha `python3`, `bash` e os demais interpretadores dos scripts (§9, §10.5)
- [ ] `<RAIZ>/var` em partição própria, com alerta de uso (§4.3)
- [ ] As pastas acima da `<RAIZ>` sem escrita de outros, ou com sticky bit (`stat -c '%a %U %n' /portaloptrib /portaloptrib/TESHUVA ...`): quem renomeia uma delas troca o código que a conta do SSS executa (revisão do CR-032). Sem root para corrigir, registre o risco com a infraestrutura
- [ ] Senha inicial do seed trocada (§5.3)
- [ ] `crontab` com o keepalive (`@reboot` e a cada 5 minutos), o `health.py` e a limpeza (§4.0); com a raiz compartilhada, cada servidor só com os seus nomes (§4.1)
- [ ] Backup do esquema e de `instance/` (§17)

---

## 20. Desinstalação

```bash
# na <RAIZ>, com a conta do SSS
crontab -e                                   # apague as linhas do SSS (§4.0)
bin/sss-keepalive.sh --pause web0001         # e cada um dos nomes
bin/sss-stop.sh agente0001                   # cada agente (e o agente0002); o web: SIGTERM (§10.6)
# depois de guardar o que precisar de var/ (logs, saídas) e de instance/ (configuração, em cofre)
cd .. && rm -rf script_scheduling_service
```

O esquema do banco é removido com o `02_rollback_sss_<owner>_<prefixo>.sql` (§5.2), **depois** do backup.

---

## Apêndice A. DEV

O DEV é a mesma instalação, na pasta `DEV` (`<RAIZ>` = `/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service`), com o mesmo comportamento do PROD (CR-032, D11). O que muda é só o que se pode desenvolver:

* há dois DEV: o **DEV do 3067**, instalado pelo pacote como qualquer servidor (`docs/DEPLOYMENT-SERVER.md`, A.3, decisão 18), que é o DEV do GFPR (`tbsdev_` do owner `openrisow`); e a **máquina de desenvolvimento**, cuja `<RAIZ>` é o repositório git. Os itens abaixo falam da máquina de desenvolvimento;
* a `<RAIZ>` da máquina de desenvolvimento é o repositório git: tem `scripts_ambiente/` (scripts operacionais e utilitários usados como `script_base_dir`), os testes, a vitrine `/dev/...` e o FAKE dos testes, que o pacote não leva;
* a tela mostra `[DEV]` no título da aba, o cabeçalho em outra cor e a faixa de ambiente não produtivo;
* `bin/start_local.sh` e `bin/stop_local.sh` sobem e param o web na máquina de desenvolvimento e não vêm no pacote;
* a bateria Oracle local (`make test-oracle`, `SSS_TEST_ORACLE=1`) e a homologação local usam o `instance/` do repositório e o `tbsdev_` do GFPR, que é o do DEV do 3067: rode-as **só com o DEV do 3067 parado**, ou enquanto ele estiver no código antigo (`s3dev_`); recriar o `tbsdev_` só com o 3067 avisado;
* **prefixo próprio no mesmo banco:** o DEV usa automaticamente `tbsdev_` e o PROD `tbsprd_`, no mesmo owner, fixos pelo ambiente (não parametrizados). Cada um tem as suas tabelas (agentes, fila, tickets, auditoria), então os dois podem ficar no ar ao mesmo tempo, mesmo com os mesmos nomes `web0001`/`agente0001`. O `docs/sql/` tem os scripts dos dois prefixos, com o prefixo no nome (`*_tbsprd.sql` do PROD e `*_tbsdev.sql` do DEV).

Um DEV instalado pelo pacote não tem a vitrine `/dev/...` (o `src/sss/web/controllers/dev.py` não vai no pacote): ela responde 404, e o resto sobe normalmente (CR-021f3).
