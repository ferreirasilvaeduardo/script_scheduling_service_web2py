# Guia de Configuração do Ambiente de Desenvolvimento (SSS)

> Para instalar o SSS em **outro servidor** (uma conta de SO e uma de banco, sem root; pastas, segredos, subida pelo `sss-keepalive.sh` no `cron`, acesso, atualização pelo `sss-update.sh` e problemas), siga o `docs/DEPLOYMENT.md`.

Este documento descreve como configurar o ambiente de desenvolvimento local para o **Script Scheduling Service (SSS)**, executar o verificador de ambiente, iniciar o servidor web em modo de desenvolvimento e rodar a suíte de testes.

---

## 1. Pré-requisitos de Runtime

O projeto utiliza **Python 3.6 estrito**, só com a biblioteca padrão e o driver Oracle; não há framework web (o web2py saiu no CR-021f). Conforme especificado em `AGENTS.md`, o código deve compilar e rodar em CPython 3.6 sem dependências externas adicionais e sem recursos de Python 3.7+.

### 1.1 Instalação do Python 3.6 via pyenv (Linux)

Recomenda-se o uso do `pyenv` para gerenciamento da versão do Python:

1. Instale as dependências de compilação do sistema operacional (exemplo Debian/Ubuntu):
   ```bash
   sudo apt-get update
   sudo apt-get install -y build-essential libssl-dev zlib1g-dev libbz2-dev \
       libreadline-dev libsqlite3-dev libffi-dev tk-dev libncurses5-dev \
       libncursesw5-dev xz-utils curl
   ```

2. Instale o **Python 3.6.8**, a versão de referência do projeto. É a do pacote `python36` do RHEL/Oracle Linux usado em produção. A versão **mínima suportada é a 3.6.0**, que se instala com a mesma receita trocando `3.6.8` por `3.6.0`. Rode a suíte nas duas (AGENTS §7, item 3).

   Em distribuições recentes, a 3.6.8 **não compila direto** com `pyenv install 3.6.8`, por dois motivos:
   * **GCC 11 ou mais novo:** dá segfault no `ensurepip` durante a instalação, por um bug de alinhamento de memória (bpo-27987) que só foi corrigido na 3.6.15;
   * **OpenSSL 3 do sistema:** a 3.6.8 não reconhece essa versão, e o `_hashlib` não é compilado. Sem o `_hashlib`, o `hashlib.pbkdf2_hmac` das senhas cai numa implementação em Python puro: funciona, mas cada login fica mais lento. Na estação, a receita abaixo compila o `_hashlib` com OpenSSL 1.1.1w, para os testes rodarem na velocidade normal.

   Receita testada no Ubuntu 24.04 (GCC 13, OpenSSL 3), sem `sudo` e sem alterar o sistema:
   ```bash
   # 2.1 OpenSSL 1.1.1w local (somente para o build do Python)
   # Baixe openssl-1.1.1w.tar.gz da página de releases oficial do projeto OpenSSL (tag OpenSSL_1_1_1w)
   # para ~/.local/src e confira o SHA-256 antes de extrair.
   mkdir -p ~/.local/src && cd ~/.local/src
   echo "cf3098950cb4d853ad95c0841f1f9c6d3dc102dccfcacd521d93925208b76ac8  openssl-1.1.1w.tar.gz" | sha256sum -c -
   tar xzf openssl-1.1.1w.tar.gz && cd openssl-1.1.1w
   ./config --prefix=$HOME/.local/openssl-1.1.1w --openssldir=$HOME/.local/openssl-1.1.1w \
       shared zlib -Wl,-rpath,$HOME/.local/openssl-1.1.1w/lib
   make -j"$(nproc)" && make install_sw

   # 2.2 Patch oficial do bpo-27987 (os mesmos arquivos que o pyenv aplica na 3.6.15)
   P=$(pyenv root)/plugins/python-build/share/python-build/patches/3.6.15/Python-3.6.15
   cat "$P"/0009-bpo-27987-*.patch "$P"/0010-bpo-27987-*.patch > /tmp/py368_bpo27987.patch

   # 2.3 Python 3.6.8 com o patch e o OpenSSL 1.1.1w
   O=$HOME/.local/openssl-1.1.1w
   CPPFLAGS="-I$O/include" LDFLAGS="-L$O/lib -Wl,-rpath,$O/lib" \
       pyenv install --patch 3.6.8 < /tmp/py368_bpo27987.patch
   ```

   Em distribuições com GCC 10 ou anterior e OpenSSL 1.1 (ex.: Ubuntu 20.04, RHEL 8), basta `pyenv install 3.6.8`. A 3.6.15 compila direto com `pyenv install 3.6.15` e serve como alternativa, mas a referência de validação é a 3.6.8.

3. Instale também a **3.6.0** (mínima suportada) com a mesma receita, trocando `3.6.8` por `3.6.0`, e escolha a versão padrão. Qualquer uma das duas serve como global; a suíte precisa passar **nas duas** (AGENTS §7, item 3). As demais versões podem ser chamadas pelo caminho completo (ex.: `~/.pyenv/versions/3.13.2/bin/python`):
   ```bash
   pyenv global 3.6.0      # ou 3.6.8
   ```

4. Valide a versão ativa e os módulos da receita (o SSS não exige `ssl` nem `sqlite3`; servem só para conferir que a compilação com o OpenSSL 1.1.1w deu certo):
   ```bash
   python --version
   # Saída esperada: Python 3.6.0 (ou 3.6.8)
   python -c "import ssl, hashlib, _hashlib, sqlite3; print(ssl.OPENSSL_VERSION, hashlib.pbkdf2_hmac is _hashlib.pbkdf2_hmac)"
   # Saída esperada: OpenSSL 1.1.1w  11 Sep 2023 True
   ```

### 1.2 Nota sobre Apple Silicon (macOS ARM64)

O CPython 3.6 foi concebido e lançado antes da existência dos processadores Apple Silicon (M1/M2/M3/M4) e **não possui suporte nativo à compilação em macOS ARM64**. A compilação direta via pyenv em um terminal ARM64 falhará.

Para desenvolver em computadores Apple Silicon, adote uma das seguintes abordagens:

* **Emulação x86_64 via Rosetta 2:**
  Inicie uma sessão de terminal emulada em x86_64:
  ```bash
  arch -x86_64 zsh
  ```
  Nessa sessão, utilize o `pyenv` configurado para arquitetura x86_64 para compilar e executar o Python 3.6.8 (ou a 3.6.15, se o build da 3.6.8 falhar) sob Rosetta 2.
* **Container Linux x86_64 (Recomendado):**
  Utilize um container Docker ou Podman emulado para Linux x86_64 (`--platform linux/amd64`) com Ubuntu 18.04/20.04 ou Debian Buster/Bullseye, onde o Python 3.6 compila e roda de forma estável.

---

## 2. Ativos de Frontend Herméticos

O SSS adota arquitetura de frontend **100% hermética**, em conformidade com políticas restritivas de Content Security Policy (CSP):

* **Sem conexões externas:** É estritamente proibido o uso de CDNs, Google Fonts, diretivas `@import` remotas ou quaisquer recursos baixados da internet em tempo de execução.
* **Bootstrap 5.3.8:** Fornecido localmente nos caminhos:
  * `src/sss/web/static/bootstrap/bootstrap.min.css`
  * `src/sss/web/static/bootstrap/bootstrap.bundle.min.js`
* **JavaScript próprio, sem framework:** `src/sss/web/static/js/app/`, com o `dom.js` carregado primeiro (AGENTS §2.3). O Alpine.js saiu no CR-021.

---

## 3. Verificação do Ambiente (`check_env.py`)

Antes de iniciar qualquer atividade de desenvolvimento, execute o verificador de ambiente para garantir que todos os pré-requisitos estão satisfeitos:

```bash
cd /portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service
python scripts/check_env.py --name web0001
```

O script é somente leitura e exibirá uma tabela detalhada com o status `OK`, `AVISO` ou `FALHA` de cada item, inclusive a conexão ao banco do processo, que ele sempre tenta (CR-033, D6; antes, só com `SSS_TEST_ORACLE=1`), e o orçamento da abertura da conexão. O código de retorno será `0` se todos os pré-requisitos forem atendidos (avisos não reprovam), `1` em caso de falha de ativos, de estrutura ou de conexão, e `2` sem processo (`--name` nem `--config`) ou se a versão do Python for anterior à 3.6.0. O `check_env.py` confere só o mínimo; o projeto é validado da 3.6.0 à 3.13 (a sintaxe do código continua restrita à 3.6, AGENTS §2.1).

---

## 4. Execução do Servidor de Desenvolvimento

O servidor web é o próprio do SSS (`scripts/run_web.py`, CR-021e); o web2py não roda mais a aplicação. Suba a partir da raiz do repositório (`/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service`):

```bash
cd /portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service
~/.pyenv/versions/3.6.15/bin/python scripts/run_web.py --name web0001 --port 8000
# só conferir configuração e segredos, sem abrir a porta:
~/.pyenv/versions/3.6.15/bin/python scripts/run_web.py --name web0001 --check
```

**A aplicação usa sempre o Oracle** do `[oracle]` do config do processo (`instance/common.ini`, lido pelo `instance/web0001/` e pelo `instance/agente0001/`: owner, DSN, conta e `driver_mode`; F7.3). O prefixo das tabelas não vem do config (parágrafo abaixo). Por isso, o Python precisa ter o driver Oracle (`oracledb` ou `cx_Oracle`). Nesta máquina, o 3.6.0 e o 3.6.15 têm; no `bin/start_local.sh`, use `PYTHON=~/.pyenv/versions/3.6.15/bin/python3` (como primeiro argumento, o `sss-web.sh` só aceita interpretador chamado `python3` ou `python3.X`, não o `python` do pyenv). Para parar, `Ctrl+C` ou `SIGTERM`: o servidor espera as requisições em andamento até `[web] socket_timeout_s`.

**Prefixo do DEV:** o DEV usa automaticamente `tbsdev_` e o PROD `tbsprd_`, no mesmo owner. O prefixo é fixo pelo ambiente: vale o primeiro definido entre `SSS_ENV`, `SSS_INSTALL_TYPE` e a pasta `<TIPO>` da instalação (só `PROD` dá `tbsprd_`; README §9.1), e a linha `[oracle] table_prefix`, se ainda existir, é ignorada com aviso (`sss_config.install_env()`/`table_prefix()`). `SSS_ENV` e `SSS_INSTALL_TYPE` são só para os testes: não as defina nas instalações, no `crontab` nem nos launchers; o tipo vem da pasta `<TIPO>` (DEPLOYMENT §10.5). O esquema `tbsdev_` é criado pelo `init_db --name agente0001 --real-schema` ou pelos scripts em `docs/sql/` (`01_deploy_sss_openrisow_tbsdev.sql`, `02_rollback_sss_openrisow_tbsdev.sql`, `99_validate_deploy_openrisow_tbsdev.sql`), gerados por `make sql-all`. Para recriar o esquema do DEV: `02_rollback` e `01_deploy` do `tbsdev` (apaga os dados), ou um `DROP` das tabelas `tbsdev_*` seguido do `init_db`. No GFPR, o `tbsdev_` é também o do DEV do 3067 (quando ele já roda o prefixo fixo): recrie-o só com o 3067 avisado e parado. Os comentários de coluna das FKs citam `tbsss_<tabela>` em todos os prefixos (texto fixo do dicionário lógico).

**Uma instalação por tipo no GFPR (decisão 18, 06/11/2026):** como o prefixo é fixo, duas instalações do mesmo tipo no owner `openrisow` do GFPR usariam as mesmas tabelas. O servidor 3067 é o DEV (`tbsdev_`) e o PROD (`tbsprd_`) desse owner; a instalação local desta máquina só sobe contra o GFPR (web, agentes, `init_db`, `make test-oracle`, homologação) com o tipo correspondente do 3067 parado, ou enquanto o 3067 estiver num pacote anterior ao `a75e3c1` (prefixos `s3dev_`/`s3prd_`, sem colisão; como confere, `docs/HOMOLOGATION_RUNBOOK.md` §3.0), para homologação ou ensaio (`docs/DEPLOYMENT-SERVER.md` §15.3 e Apêndice A, decisão 18).

**Agentes e vínculo com ambientes (Etapa 2, README §12.1):** `web0001` + **2 agentes** (`agente0001` e `agente0002`, paralelismo pelo `max_parallel_jobs` da tela Configurações, padrão 8). Os ambientes de cada agente vêm só do banco (`tbsss_agent_envs`), mantidos na tela Administração > Agentes por Ambiente; o seed liga `agente0001` a `GFPREPROD` e `agente0002` a `CLONE1`, `CLONE2`, `CLONE6` e `CLONE7`. O `config.ini` do agente não lista ambientes (`[agent] environments` recusa a subida, código 11) e o `SSS_AGENTES` do `bin/sss-install.sh` e do `sss_vars.sh` local traz só os códigos. Ambiente novo é vinculado pela tela, sem reiniciar o agente. Um banco DEV sem `tbsss_agent_envs` (v1 anterior à Etapa 2) é incompatível: recrie-o só com autorização operacional e, na mesma janela, apague a linha `environments` dos `instance/agente*/config.ini` locais. Subida local de exemplo: `bin/sss-keepalive.sh web0001:18000 agente0001 agente0002`.

**Túnel local (`connection_map`):** a chave `connection_map` de cada agente, na tela Configurações (CR-040; antes, a seção `[connection_map]` do `config.ini`, hoje recusada), com regras `host:porta=host:porta` separadas por vírgula (portas 1 a 65535), troca o endereço do DSN só em memória, por exemplo o `host:1521` do cadastro pelo `localhost:<porta>` do túnel; o cadastro no banco não muda (README §8.6, item 2, e §12.1). **Cifra à mão:** `make crypto CRYPTO_MODE=encrypt|decrypt` (`bin/sss-crypto.sh`) cifra ou confere um token `enc1:` com segredo e chave lidos em prompt oculto; nunca passe senha ou chave como argumento.

**Estrutura por processo (CR-028 + Fases 2 a 5):** o DEV tem a mesma estrutura do PROD (DEPLOYMENT §1; não há HOM, CR-030), com `<RAIZ>` = `/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service`: `instance/web0001/` e `instance/agente0001/` (ou agentes adicionais, cada um com o seu `config.ini`, respeitando os prefixos obrigatórios `web*` e `agente*`; o `[oracle]` e `[storage]` num único `instance/common.ini` e os segredos num único `instance/secrets.cfg` `0600`, os dois fora do git), logs internos em `var/logs/internal/app/<instância>/` e de execução em `var/logs/<ambiente>/...`, base compartilhada em `var/shared` e as pastas do agente em `var/agente0001/` (`works`). Para criar do zero, copie os modelos de `instance/exemplos/` (o `[oracle]` e `[storage]` do `common.ini` com owner, DSN, conta e `driver_mode`, sem prefixo; não há `sss_env` desde o CR-032: o ambiente mostrado vem da pasta `DEV`), as pastas são criadas na subida (CR-032) e siga o `docs/DEPLOYMENT.md` §7. O `bin/start_local.sh` sobe o `web0001` (outro nome com `SSS_WEB_NAME`) e carrega `instance/web0001/web.env` (`SSS_DEV_SEED_PASSWORD` e `SSS_TZ`; `0600`, fora do git). Não há config padrão (CR-029): as ferramentas de banco rodam com `--name agente0001` (`init_db.py`, `generate_sql.py`, `check_env.py`), e a bateria Oracle lê `instance/agente0001/` (config e segredos).

A aplicação fica no endereço local `127.0.0.1:8000/script_scheduling_service` (porta 8000, caminho `/script_scheduling_service`).

Para subir de forma prática em segundo plano (com nohup, carimbo de data/hora no log e validação de subida):

```bash
cd /portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service
bin/start_local.sh               # sobe em background na porta 8000
# ou: bin/start_local.sh 18000   # porta customizada
# ou: bin/start_local.sh -f      # em primeiro plano no terminal
bin/stop_local.sh               # SIGTERM; SIGKILL só se não parar em 40 s (SSS_STOP_GRACE_S)
```

O `start_local.sh` recusa subir se o `run_web.py --check` falhar ou se o Python escolhido não tiver o driver Oracle. A tela mostra `[DEV]` no título da aba e o cabeçalho em outra cor (além da faixa), porque a pasta acima da raiz é `DEV` (CR-032).

Para subir como nos servidores via launcher oficial:
`bin/sss-web.sh "$(command -v python3)" web0001 --host 127.0.0.1 --port 8000` (o launcher só aceita interpretador chamado `python3` ou `python3.X` e só inicia o `run_web.py`): ele recusa root, aplica `umask 077`, exporta `TZ` a partir de `SSS_TZ` e `LANG`/`LC_ALL` a partir de `SSS_LOCALE` (padrão `C.UTF-8`) (`docs/DEPLOYMENT.md` §10.1 e Apêndice A).

**Codificação (CR-007):** o processo web aborta se a codificação do sistema de arquivos não for UTF-8 (`sys.getfilesystemencoding()`). Subindo sem o launcher, exporte antes `LANG=C.UTF-8` e `LC_ALL=C.UTF-8` (ou outro locale UTF-8 da máquina, `locale -a`).

**Segredos em DEV (CR-032, D14):** um único `instance/secrets.cfg` (`0600`, fora do git) com `[oracle] password`, `[web] cookie_key` e `[crypto] master_key` (mínimo de 32 bytes UTF-8; cifra a senha de ambiente guardada como token `enc1:` em `tbsss_environments.environment_password_enc`; só o agente decifra, em memória; sem a seção ou com a chave ausente ou vazia, web e agente usam a chave padrão do código (`DEFAULT_CRYPTO_MASTER_KEY`, README §4.1) e avisam com WARN na subida; ela está no git, então em servidor compartilhado (3067, PROD) configure chave própria). Os `[environment:<NOME>]` ficam como fallback legado: o par usuário/senha cadastrado no banco tem precedência, e um par parcial falha fechado. Cada processo lê só o que usa.

### Usuários de homologação

* **No Oracle:** os usuários `admin`, `op.prod` e `consulta` vêm do seed do `01_deploy_sss_<owner>_<prefixo>.sql`, com a senha padrão de homologação do README §11.1. Troque-as depois da implantação.
* **`SSS_DEV_SEED_PASSWORD`:** só vale para o FAKE dos testes automáticos. A aplicação não usa mais essa variável.
* **Perfis, permissões e dados de apoio de cada usuário:** `docs/homologation/SSS_Homologation_Manual_UI_Freeze.docx`, capítulo 3.

### Regras Mandatórias de Execução:

1. **Escuta estrita em 127.0.0.1:**
   O servidor escuta em `127.0.0.1` (padrão do `--host`). Para os usuários entrarem direto por HTTP, o keepalive aceita `web0001:0.0.0.0:<porta>` (CR-032, D19), igual ao PROD (DEPLOYMENT §10.4); na máquina de desenvolvimento, prefira `127.0.0.1`.
2. **Sem FAKE na aplicação:** desde o F7.3, a aplicação usa sempre o Oracle (pool de conexões por processo). O FAKE em memória só existe nos testes automáticos.
   * **Trava de segurança:** o FAKE dos testes só é aceito onde a pasta `dev/` existe (o repositório); no pacote, a `repo_factory` o recusa (CR-032, D11).

---

## 5. Execução dos Testes

Todos os testes automatizados utilizam exclusivamente o framework nativo `unittest` do Python (o uso de `pytest` é proibido).

Os testes ficam em `tests/`, separados pelo recurso que usam (AGENTS §7, item 1; CR-022b1). Rode-os da raiz do repositório:

```bash
cd /portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service
python -m unittest discover -s tests -t .                   # suíte completa (make test-all)
python -m unittest discover -s tests/unit -t .              # só os unitários, sem banco (make test-unit)
python -m unittest tests.unit.core.test_cron_parser         # um arquivo
```

| Pasta | O que roda | Alvo |
|---|---|---|
| `tests/unit/` | Sem banco real nem rede | `make test-unit` |
| `tests/integration/oracle/` | Oracle real, só com `SSS_TEST_ORACLE=1` (sem a chave, tudo pulado) | `make test-integration` |
| `tests/integration/process/` | Processos do sistema (spawn, sinais, launchers) | `make test-integration` |
| `tests/functional/` | A aplicação inteira, por requisição ou com o servidor real | `make test-functional` |
| `tests/architecture/` | Regras lidas no código e nos documentos | `make test-architecture` |

Em 17/12/2026, sem `SSS_TEST_ORACLE`, o `make test-all` deu `Ran 1612 tests ... OK (skipped=50)` (o total cresce com os testes novos). Os pulados são, na maior parte, os de `tests/integration/oracle/`. O `make test-matrix` roda a bateria em cada Python de `PYTHONS` (padrão do Makefile: 3.6.0, 3.6.8, 3.6.15 e 3.13.2, as quatro versões da AGENTS §7, item 3; a 3.6.8 é a referência de produção). Para rodar só algumas, troque o `PYTHONS` na linha do `make`:

```bash
make test-matrix
make test-matrix PYTHONS="$HOME/.pyenv/versions/3.6.0/bin/python $HOME/.pyenv/versions/3.13.2/bin/python"
```

O `tests/support/_testenv.py` põe no `sys.path` a raiz da aplicação, `src/` (pacote `sss`, CR-022b3; ferramentas de operação em `sss.cli`, CR-022b8) e `tools/`, calculados a partir do próprio arquivo, e expõe `APP_DIR`. Todo teste o importa primeiro (`from tests.support import _testenv`). Cada pasta de `tests/` tem `__init__.py`: sem ele, o `unittest` do Python 3.6 não descobre os testes da pasta.

**Lint e tipos (CR-022b9, AGENTS §1):** `flake8`, `mypy`, `pylint`, `isort` e `autopep8` ficam no Python 3.11 da máquina de desenvolvimento (o 3.6 não tem as versões atuais), que não precisa de driver Oracle para isso. O Makefile usa esse Python pela variável `DEV_PYTHON` (padrão `~/.pyenv/versions/3.11.11/bin/python3`; CR-033, D4), separada do `PYTHON` da aplicação e dos testes, e o `check-dev-deps` roda cada ferramenta antes (um flake8 que só importa, mas quebra ao carregar os plugins, é recusado):

```bash
make lint          # flake8 na árvore (fora dev/scripts/ e scripts_ambiente/, extend-exclude do .flake8): zero achados
make type-check    # mypy estrito em src/sss: zero achados
make check-all     # os dois em sequência, sem alterar arquivos (make format reescreve: rode à parte)
make lint DEV_PYTHON=/outro/python3.11   # outro Python das ferramentas
```

O pacote de implantação sai só do `make package` (ou `make package-local`); o `make list-deploy` lista o mais recente. Os antigos `zip-deploy`, `zip-deploy-zip` e `freeze-req` saíram no CR-033 (D4): empacotavam a árvore inteira, com o `instance/secrets.cfg` real, o `LEIA-ME.TXT` e o `var/`.

**Toda automação pelo Makefile (2026-10-30):** cada script de automação do repositório tem um alvo, e `make help` lista todos com a descrição. Os parâmetros vão na linha do `make` (`NAME=agente0001`, `CMD=status`, `OWNER=openrisow`, `PREFIX=tbsdev_`); eles não são lidos do ambiente, porque `NAME` costuma ser o nome da máquina. O `tests/architecture/test_makefile.py` confere que todo alvo tem descrição, que todo arquivo chamado existe e que todo script de `bin/`, `scripts/` e `tools/` tem alvo, salvo os launchers do servidor (chamados pelo `sss-ctl.sh` e pelo cron, onde não há Makefile) e os `run_*.py` (chamados pelos launchers).

| Alvo | O que faz |
|---|---|
| `dev-start` / `dev-stop` | Web do DEV desta máquina (`bin/start_local.sh [PORT]` / `bin/stop_local.sh`) |
| `ctl CMD=...` | `bin/sss-ctl.sh` nesta raiz: `status` (padrão), `stop`, `start`, `restart`, `"cron show"`, `"cron install"`, `"cron remove"` |
| `check-env`, `health`, `probe-driver` | Diagnóstico do processo `NAME` (o `probe-driver` sonda o driver `CANDIDATE`, padrão `thick`: `thin`, `thick` ou `cx_oracle`; lê a senha pelo stdin) |
| `sql`, `sql-all` | `docs/sql` de `OWNER`/`PREFIX` (padrão `openrisow`/`tbsdev_`; o `generate_sql --prefix` só aceita `tbsdev_` ou `tbsprd_`, outro valor sai com código 2 sem gravar), ou dos dois prefixos oficiais (`SQL_PREFIXES`) |
| `sql-env-seed` | Gera o `03_seed_environment_credentials_<owner>_<prefixo>.sql` dos ambientes padrão, com usuários e tokens `enc1:`, lendo `ENVIRONMENT_SECRETS`; não grava chave nem senha em claro e não conecta no banco |
| `crypto` | Cifra ou decifra um token `enc1:` em prompt oculto (`CRYPTO_MODE=encrypt\|decrypt`) |
| `init-db-dry` | DDL do processo `NAME` sem conectar. O `init_db` no modo real não tem alvo: nunca rode em banco em uso |
| `test-matrix` | Bateria completa em cada Python de `PYTHONS` (3.6.0, 3.6.8, 3.6.15 e 3.13.2) |
| `test-oracle` | Bateria com `SSS_TEST_ORACLE=1`; recusa (código 2) com o DEV desta raiz no ar (R-23). No GFPR, só com o DEV do 3067 parado, ou enquanto ele estiver no código antigo (`s3dev_`) (decisão 18, §4) |
| `homolog-massa`, `homolog`, `homolog-docx` | Homologação: geração de massa (`LOTE_MB=`), roteiro no navegador (`CTS="CT-01 CT-05"`, variáveis `SSS_*` do ambiente) e o `.docx` da rodada |
| `tunel-3067 CMD=...` | Túnel até o web do 3067 pelo bastion: `status` (padrão), `start` ou `stop` |

Arquivo novo ou alterado segue 99 colunas e tipos estritos; a dívida antiga está listada no `.flake8` e no `pyproject.toml` e só diminui.

---

## 6. Árvore de Scripts dos Ambientes (`scripts_ambiente/`)

A pasta `scripts_ambiente/` contém scripts de negócio, utilitários e diagnósticos **sem lógica perigosa**, usados pelo `path_guard` (README §8.5), pela compilação do snapshot (README §6) e pelos testes do executor:

| Arquivo | Comportamento |
|---|---|
| `faturamento/carga_faturas.py` | Imprime os argumentos e sai com 0 |
| `faturamento/conciliacao.sh` | Gera N linhas de saída (`$1`, padrão 10) |
| `infra/limpeza.sh` | Sai com 3 se receber `--falhar`; caso contrário, 0 |
| `infra/longo.py` | Dorme em ciclos e imprime progresso (`[ciclos] [intervalo_s]`), para testes de timeout e cancelamento |
| `relatorios/exporta.sh` | Imprime os argumentos posicionais |
| `relatorios/run_executor_scripts.py`, `relatorios/run_executor_sql_plsql.sh` | Executores de SQL, PL/SQL e Python parametrizáveis (SQL*Plus ou driver Python, saída em CSV e ZIP opcional), trazidos como exemplo de script real com parâmetros; não estão no seed |
| `carga_diaria.py`, `relatorio_mensal.py`, `validacao_fiscal.py`, `cleanup_tmp.sh`, `sync_tabelas.sh`, `backup_extra.sh` | Correspondem aos `path_file` do seed FAKE e imprimem os argumentos |
| `utilitarios/*.py` e `utilitarios/*.sh` | 14 scripts utilitários de arquivos (zip, tar.gz, divisão, concatenação, encoding, substituição, deduplicação, hash, contagem, filtros, ordenação e limpeza). Detalhes em `docs/UTILITY_SCRIPTS.md` |
| `diagnostico/pasta_trabalho.sh` | Diagnóstico do CR-019: carrega `SSS_CONTEXT_FILE` (`sss_context.env`), confere `SSS_WORK_DIR`, grava `diagnostico.txt` e `sub/arquivo.txt` na pasta de trabalho e lista o que gravou. Sai com 1 sem a variável e com 2 se a pasta não existir |
| `diagnostico/interp_shebang_ausente.py` | Diagnóstico do CT-32 (CR-025 a CR-027): o `#!` aponta para um executável que não existe; o agente o ignora (linha `[SSS]` no log) e usa o interpretador digitado no disparo ou o do cadastro |
| `diagnostico/params_csv.py`, `diagnostico/params_csv.sh` | Exemplo de leitura dos parâmetros compartilhados (sincronizados de `tbsss_param_records`) no contexto do ticket: o `.py` lê `SSS_PARAMS_CSV` do `SSS_CONTEXT_FILE` e imprime `group_code`, `sort_order` e `val_01` de cada linha; o `.sh` carrega o contexto e imprime a quantidade de linhas de dados do CSV |
| `diagnostico/upload_dirs.sh` | Diagnóstico da Fase 2: carrega `SSS_CONTEXT_FILE` (`sss_context.env`), confere `SSS_UPLOAD_DIRS` e `SSS_UPLOAD_<CODE>_DIR` e lista os diretórios de Upload ativos recebidos no ticket |
| `diagnostico/gerar_saida.sh` | Diagnóstico do CR-020a: carrega `SSS_CONTEXT_FILE` (`sss_context.env`), grava `resumo.txt` e `detalhes/relatório de testes.csv` em `SSS_OUTPUT_DIR`, para gerar uma saída real e testar a tela de Saídas. Sai com 1 sem a variável |
| `diagnostico/interp_info.py` | Diagnóstico do CR-025: imprime o interpretador que rodou o script (`sys.executable`, versão e `sys.prefix`), para o interpretador digitado no disparo e o virtualenv |
| `diagnostico/interp_py36.py`, `diagnostico/interp_env.py` | Diagnóstico do CR-025 e do CR-026: `#!` com o Python 3.6 do pyenv e `#!/usr/bin/env python3`, que valem sem digitado e vencem o cadastro (CR-027: o digitado vence o `#!`) |
| `diagnostico/interp_sem_shebang.sh` | Diagnóstico do CR-026: sem `#!`, roda pelo digitado no disparo ou pelo cadastro (`sh`) |

### 6.1 O que o `path_guard` confere (CR-005, CR-011, CR-023)

O script fica num **caminho absoluto** em qualquer lugar do servidor ou num caminho **relativo à pasta base** do agente (`path_file`, README §8.5; `[storage] script_base_dir`, CR-023 e CR-040). O ambiente controla o conteúdo e a versão dos scripts (CR-011): não há hash nem conferência do dono.

* **No nó web** (cadastro e disparo): o formato do caminho e, no caminho absoluto, as pastas do sistema e a da aplicação (o relativo só pelo formato). O arquivo não precisa existir na sua máquina, e não há aviso.
* **No agente**, a cada execução:
  * o relativo é juntado à `script_base_dir` (sem ela, `NO_BASE_DIR`);
  * o caminho pode ser link simbólico, inclusive para fora da pasta base; o agente resolve o caminho real e executa o arquivo real;
  * o caminho, juntado ou real, não fica em pastas do sistema (`/bin`, `/sbin`, `/usr`, `/lib*`, `/etc`, `/boot`, `/proc`, `/sys`, `/dev`, `/root`), nem dentro de `log_dir`, `work_dir` ou `output_dir`, nem na pasta da aplicação (`dev/` é a exceção onde existe, o repositório);
  * o arquivo real existe, é arquivo regular e tem permissão mínima de leitura (`os.R_OK`); permissões adicionais (escrita de grupo/outros) e as pastas do caminho não impedem a execução.

**No DEV:** o seed (Oracle e FAKE) e os diagnósticos da homologação usam caminho relativo (`utilitarios/zipar_arquivos.py`, `carga_diaria.py`, `diagnostico/gerar_saida.sh`). Os `config.ini` dos agentes não escrevem `script_base_dir`: sem a linha, a pasta base é `<RAIZ>/scripts_ambiente` (`sss_config.SCRIPTS_DIR`), a dos scripts do repositório. Escrever a chave troca a pasta; escrita vazia, só vale caminho absoluto (`NO_BASE_DIR` no relativo).

Os arquivos precisam apenas de permissão mínima de leitura (ex.: `0644`, `0755`, `0775`). Uma pasta do seu `$HOME` também serve, com caminho absoluto.

* As chaves `script_owner_uids` e `ambientes_exigem_hash` foram retiradas (CR-011). Se ainda estiverem no seu `config.ini`, a subida segue com o aviso "... ignorada: ...; apague a linha" (CR-036, D6). Apague a linha.
* As chaves `base_script_dirs` e a antiga `base_script_dir` foram retiradas (CR-005). Se ainda estiverem no seu `config.ini`, a subida aborta com "Chave desconhecida na secao [agent]". Apague a linha.
* `app_log_backups` saiu no CR-005, e a retenção do log da aplicação (`app_log_retention_days`) saiu no CR-030: nada é apagado sozinho (limpeza manual, README §11.3).

### 6.2 Onde ficam os logs (CR-005)

* **Log da aplicação:** `log_dir/internal/app/<instância>/AAAA/MM/DD/HH/MI/sss_web_<PID>.log` (Fase 4: isolado por instância sob `[storage] log_base_dir` = `var/logs`, ou `[logging] log_dir`). O arquivo nasce na pasta do minuto em que o processo sobe e troca para um novo, na pasta do minuto atual, ao atingir `app_log_max_bytes`. Logs internos não são apagados pelo processo (CR-030; limpeza manual, README §11.3). Para seguir o arquivo mais recente:

  ```bash
  LOG_DIR=/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/var/logs
  tail -f "$(find "$LOG_DIR/internal/app/web0001" -name 'sss_web_*.log' -type f -printf '%T@ %p\n' | sort -n | tail -n 1 | cut -d' ' -f2-)"
  ```

  A ordem é pela última escrita (`%T@`), e não pelo nome: com dois processos no mesmo minuto, a ordem do nome segue o texto do PID e pode apontar o arquivo errado.
* **Log de execução de cada ticket** (agente): `log_dir/<ambiente>/<pasta do script>/AAAA/MM/DD/HH/MI/ticket_<id>_<PID>.log` (README §8.4, §8.10; CR-009; expurgo periódico automático após `[storage] log_retention_days = 730` dias).

### 6.3 Agente em DEV (a partir do F8, CR-007)

* **Config enxuto (CR-026, CR-028, CR-040 C6):** o `instance/agente0001/config.ini` do DEV tem só `name = agente0001`, e o do `web0001`, `name` e `allowed_origins`. O `env_passthrough`, o `connection_map` e o `log_level` `DEBUG` que o DEV usa ficam na tela Configurações (os arquivos locais antigos são enxugados junto com a recriação do banco, P2, decisão D-C6b); o `[oracle]` dos dois fica no `instance/common.ini` (CR-032, D18). As pastas saem do nome. Não há `[agent] interpreters`: o agente procura `python3`, `bash`... no `PATH` do terminal que o subiu. O agente sobe pelo nome: `PYTHON=~/.pyenv/versions/3.6.15/bin/python3 bin/sss-scheduler.sh agente0001`. Para parar, `bin/sss-stop.sh agente0001` ou `SIGTERM` no PID do agente: ele encerra pela máquina de estados (README §8.11).
* **Pasta de trabalho dos scripts (`SSS_WORK_DIR`, Fase 2):** no DEV é `var/agente0001/works/ticket_<id>/` (unificada com o `work_dir` do agente; fora do git; preservada após o fim do ticket junto com `sss_context.env` e `exec/` e expurgada automaticamente pelo agente após `[storage] work_dir_retention_days`, padrão 365 dias).
* **DEV igual ao PROD (CR-032, D7, D8, D11):** os scripts rodam com a conta do agente, sem `sudo` nem helper, no DEV e no PROD; não há `sss_env` nem papel monitor. As linhas antigas (`sss_env`, `exec_users`, `exec_work_dir`, `helper_path`, `[monitor]`) só geram aviso.
* `cron_horizon_days` é fixo em 1.461 desde o CR-032 (uma linha antiga só gera aviso); na Fase 4, `[storage] log_base_dir = var/logs` e `log_retention_days = 730` substituíram o log no banco (`[logging] max_log_size_bytes` é ignorado com aviso); na Fase 5, o banco não possui LOBs (`submitted_params` e `params_json` em `VARCHAR2(4000 CHAR)`) e o prefixo de tabela é fixo por ambiente (`tbsdev_` em DEV, `tbsprd_` em PROD; `table_prefix` no config é ignorado com aviso).
* **CR-008:** `session_max_hours` (padrão 12) e `log_dir_min_free_mb` (padrão 1.024; 0 desliga) ficam na tela Configurações (CR-040). `[oracle] user` pode ser igual ao `owner` (CR-032, D11). O `scripts/health.py` usa os segredos e a conta do processo do `--name` (CR-032, D8).

---

## 7. Banco Oracle real (F7)

O backend FAKE não precisa de banco. Para o backend ORACLE (README §2.3, CR-002):

* **Driver:** `python-oracledb` (`< 2.0` na 3.6; `2.x` na 3.7+) e `cx_Oracle 8.3` como contingência, com o Oracle Instant Client 19.x. São pré-instalados pela infraestrutura; não use `pip install` no projeto. O projeto não usa a biblioteca `cryptography`: o DEV vem com `driver_mode = thick`, e o modo Thin (que dependeria dela) fica fora de uso.
* **Modo:** o padrão do código, sem a linha, é `[oracle] driver_mode = auto`, que tenta Thin → Thick → cx_Oracle por sondagem; o recomendado, e o que vem nos modelos (`instance/exemplos/common.ini.example`) e no DEV, é `thick`. Contra banco **11g**, só Thick e cx_Oracle conectam, então o **Instant Client 19** precisa estar instalado:
  * Linux/Unix: no `ldconfig` (preferencial) ou em `LD_LIBRARY_PATH` exportado **antes** de iniciar o Python;
  * macOS e Windows não são suportados (CR-005; o `oracle_client_lib_dir` saiu no CR-032).
* **Credencial:** só no `secrets.cfg` (`0600`, dono = usuário do processo), nunca no `config.ini`.
* **Inicialização e DDL/DML:**
  * Via Python: `python3 scripts/init_db.py --name agente0001 --real-schema` (sem `--real-schema`, o `init_db` só aceita o esquema descartável dos testes, `SSS_TEST_*`, README §11.1)
  * Via SQL*Plus (autônomo): `sqlplus usuario/senha@//host:porta/servico @docs/sql/01_deploy_sss_openrisow_tbsdev.sql`
  * Rollback total: `sqlplus usuario/senha@//host:porta/servico @docs/sql/02_rollback_sss_openrisow_tbsdev.sql`
  * **No DEV, só os `*_tbsdev.sql`.** Os `*_tbsprd.sql` são as tabelas do PROD, no mesmo owner: o `02_rollback_sss_openrisow_tbsprd.sql` apagaria o PROD.
* **Testes contra banco real:** só `SSS_TEST_ORACLE=1` (README §2.5). Owner, DSN e conta vêm do `[oracle]` do `instance/common.ini` (CR-032, D18; lido pelo `instance/agente0001/config.ini`), os segredos do `instance/secrets.cfg` único (CR-032), e o prefixo é o fixo do ambiente (`tbsdev_` nesta raiz).
  * **No `GFPR`** (owner `openrisow`, modo compartilhado), só com o DEV do 3067 parado, ou enquanto ele estiver no código antigo (`s3dev_`) (decisão 18, §4); o driver Oracle (`oracledb` 1.4.2) está instalado no 3.6.0 e no 3.6.15 desta máquina (a 3.6.8 e a 3.13.2 não têm). Exemplo para um agregado do F7.3:
    ```bash
    SSS_TEST_ORACLE=1 SSS_TEST_REPO_AGREGADO=TICKETS \
      ~/.pyenv/versions/3.6.15/bin/python -m unittest tests.integration.oracle.test_repo_oracle_progressive -v
    ```
  * **Outro driver:** os testes usam o `[oracle] driver_mode` do config (`auto`, `thin`, `thick` ou `cx_oracle`).
  * **Produção:** só os scripts SQL de `docs/sql/` (`01_deploy_sss_<owner>_<prefixo>.sql`, `02_rollback_sss_<owner>_<prefixo>.sql`, `99_validate_deploy_<owner>_<prefixo>.sql`), sem Python. Os testes acima são só para DEV.
* `python scripts/check_env.py --name web0001` mostra a combinação de driver escolhida.

---

## 8. Usuários Padrão para Desenvolvimento e Homologação

Para testes interativos na interface web (a aplicação usa sempre o Oracle; o FAKE é só dos testes automáticos), utilize os usuários cadastrados no seed:

| Login | Perfil | Permissões Principais | Escopo de Ambientes |
|---|---|---|---|
| `admin` | `ADMINISTRADOR` | Acesso irrestrito a todas as 17 funcionalidades | Todos os 5 ambientes |
| `op.prod` | `OPERADOR` | `EXEC_SCRIPT`, `VIEW_LOGS`, `CANCEL_TICKET`, `DOWNLOAD_OUTPUT` (`UPLOAD_ACCESS` atribuível pela matriz) | Todos os 5 ambientes |
| `consulta` | `CONSULTA` | Apenas consulta (`VIEW_LOGS`) | Todos os 5 ambientes |

* **Senha Inicial Padrão:** `Sss@Homolog2026!` (hash PBKDF2-SHA256 com 200.000 iterações).
* **Troca de Senha:** Disponível na interface em "Minha senha" no cabeçalho.

