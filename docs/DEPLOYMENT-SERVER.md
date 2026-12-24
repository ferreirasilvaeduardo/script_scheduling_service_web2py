# SSS — Roteiro de implantação por servidor (modelo)

Roteiro passo a passo, auditável, para instalar o Script Scheduling Service num servidor Linux, em uma ou mais instalações independentes (por exemplo, **DEV** e **PROD**), cada uma com 1 web e N agentes (na topologia temporária da Etapa 1, 2 agentes: `agente0001` com os ambientes sem `CLONE` e `agente0002` com os `CLONE`; README §12.1 e DEPLOYMENT §7.1). Serve para qualquer servidor: tudo o que muda de um servidor para outro fica num único arquivo de valores, o `sss_vars.sh` (passo 0), e os comandos dos passos leem esse arquivo. O guia geral é o `docs/DEPLOYMENT.md`.

* Cada passo diz o que conferir antes de seguir. Se uma conferência falhar, **pare** e resolva antes do passo seguinte.
* **Senhas:** nenhuma senha aparece neste documento nem no `sss_vars.sh`. As senhas de banco vão do cofre direto para o `secrets.cfg` no servidor (passo 8.2), nunca por e-mail, chat ou arquivo intermediário. As senhas dos ambientes ficam no banco só como token `enc1:` em `tbsss_environments` (passo 9), cifradas com a `[crypto] master_key` do `secrets.cfg`.
* **Exemplo preenchido:** o Apêndice A traz os valores, os achados e as decisões do servidor `brtlvlty3067sl` (29/10/2026; prefixo fixo e uma instalação por tipo desde 06/11/2026, decisão 18).
* **Atalho automatizado para instalação limpa (`sss-install.sh`):** os passos 5, 7, 8 e 10 (conferir `SHA256SUMS`, extrair `sss-*.tar.gz` e `utilitarios.tar.gz` com os modos oficiais, criar `var/shared/carga_fiscal` e gerar `instance/common.ini`, `instance/env.sh`, `instance/secrets.cfg`, `web*` e `agente*`) podem ser executados em **um único comando** rodando `./sss-install.sh` dentro da pasta do pacote levado ao servidor (use `--tipo DEV` ou `--tipo PROD` para um único tipo, e `--force` somente para reinstalar do zero com os processos parados). Ele gera a `cookie_key` aleatória e deixa a `[crypto] master_key` vazia, que vale a chave padrão do código (passo 8.2, inclusive o cuidado com tokens já cifrados com outra chave) e não faz o passo 9 (banco). Em seguida, preencha as senhas (`CHANGE_ME`) em `instance/secrets.cfg`, faça o passo 9 e siga com os passos 11 (`check_env.py`), 12 (`bin/sss-ctl.sh start`) e 14 (`bin/sss-ctl.sh cron install`).

---

## 0. Valores da implantação (`sss_vars.sh`)

Na máquina de origem, crie o arquivo e preencha cada `<...>` (o Apêndice A tem um exemplo completo). Na origem, ele também pode ficar na raiz do repositório (`./sss_vars.sh`, versionado e sem senhas), que o `make package` usa antes do de `~/sss_pacote` (passo 4.2). A parte de baixo (Python e cliente Oracle) é preenchida depois da pré-checagem no servidor (passo 3).

```bash
mkdir -m 0700 -p ~/sss_pacote && cat > ~/sss_pacote/sss_vars.sh <<'EOF'
# Valores de uma implantação do SSS (DEPLOYMENT-SERVER). SEM SENHAS. Carregue com: . ~/sss_pacote/sss_vars.sh
SSS_SERVIDOR='<hostname>'                       # o que o comando `hostname` mostra no servidor
SSS_CONTA='<conta do SO>'                       # a conta que roda o SSS (sem root)
SSS_BASE='<pasta base>'                         # as raízes ficam em $SSS_BASE/<TIPO>/script_scheduling_service
SSS_TIPOS="DEV PROD"                          # as instalações deste servidor (nomes de pasta: DEV, PROD)
SSS_DB_USER='<conta Oracle>'                    # conta única, dona do esquema (DEPLOYMENT §4.0)
SSS_OWNER='<owner>'                             # owner do esquema (em geral, a própria conta)
SSS_DSN_DEV='<DSN do DEV>'                    # ex.: (DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST=h)(PORT=1521))(CONNECT_DATA=(SID=s)))
SSS_DSN_PROD='<DSN do PROD>'
SSS_OUTROS_PREFIXOS="<esquemas aposentados no owner, ou vazio>"   # ex.: "s3dev_ s3prd_ tbsss_ ssdev_"; nunca tocados
SSS_PORTA_DEV='<porta>'                         # lida pela sss_tipo (PORT); a porta do web vem do allowed_origins
SSS_PORTA_PROD='<porta>'
SSS_WEB=web0001
SSS_AGENTES='<agente ...>'                   # só os códigos (Etapa 2): agente0001 agente0002; os ambientes de cada um vêm do banco
SSS_AMBIENTES='<AMBIENTE ...>'                # ambientes cadastrados, só para os blocos [environment:] do secrets.cfg: GFPREPROD CLONE1 CLONE2 CLONE6 CLONE7
SSS_TZ=America/Sao_Paulo
# --- preenchidos depois do passo 3 (pré-checagem no servidor) ---
PYTHON='<interpretador escolhido no passo 3.2>'
ORACLE_HOME='<ORACLE_HOME do cliente, ou vazio>'
SSS_IC_DIR='<pasta do libclntsh, vazio se estiver no ldconfig>'
SSS_DRIVER_MODE=auto                          # auto | thick | cx_oracle | thin (DEPLOYMENT §6)
SSS_LOCALE='<locale UTF-8 do passo 3.1, vazio para C.UTF-8>'

# --- derivados: não altere abaixo desta linha ---
SSS_NOMES_AGENTES=$(printf '%s ' $SSS_AGENTES)   # o bin/sss-install.sh recusa o formato antigo nome:AMBIENTE
SSS_AGENTE_HEALTH=$(printf '%s\n' $SSS_NOMES_AGENTES | sort | head -1)   # o 1o em ordem alfabetica, como o sss-ctl.sh
[ -n "$SSS_LOCALE" ] || unset SSS_LOCALE
export PYTHON SSS_TZ ORACLE_HOME SSS_IC_DIR SSS_LOCALE
if [ -n "$SSS_IC_DIR" ]; then
  case ":${LD_LIBRARY_PATH:-}:" in *":$SSS_IC_DIR:"*) ;; *) export LD_LIBRARY_PATH="$SSS_IC_DIR${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}";; esac
fi
# sss_tipo DEV|PROD: acerta T, R (raiz), PREFIX, P (prefixo sem _), PORT e DSN do tipo.
# O prefixo e fixo pelo tipo, como no codigo (sss_config.table_prefix): PROD -> tbsprd_, qualquer outro -> tbsdev_.
sss_tipo() {
  case " $SSS_TIPOS " in *" $1 "*) ;; *) echo "tipo invalido: $1 (use: $SSS_TIPOS)"; return 1;; esac
  T=$1; R=$SSS_BASE/$T/script_scheduling_service
  case $T in PROD) PREFIX=tbsprd_;; *) PREFIX=tbsdev_;; esac
  eval "PORT=\$SSS_PORTA_$T; DSN=\$SSS_DSN_$T"
  P=${PREFIX%_}; export T R PREFIX P PORT DSN
  echo "tipo=$T raiz=$R prefixo=$PREFIX porta=$PORT"
}
EOF
chmod 0600 ~/sss_pacote/sss_vars.sh && vi ~/sss_pacote/sss_vars.sh
```

Conferência (em toda sessão nova, na origem e no servidor, comece por carregar o arquivo):

```bash
. ~/sss_pacote/sss_vars.sh
grep -nE "^[A-Z_]+=['\"]?<" ~/sss_pacote/sss_vars.sh || echo "tudo preenchido"   # o que ainda falta (antes do passo 3, só a parte de baixo)
echo "agentes: $SSS_NOMES_AGENTES | ambientes: $SSS_AMBIENTES | health: $SSS_AGENTE_HEALTH"
for t in $SSS_TIPOS; do sss_tipo $t; done
```

* **As instalações não se misturam:** cada raiz tem as suas pastas (`var/`, `instance/`) e cada tipo tem as suas tabelas. Os mesmos nomes de processo em raízes diferentes não conflitam: o keepalive e o `sss-stop.sh` trabalham só na raiz de onde são chamados.
* **Prefixo fixo por tipo (desde o `a75e3c1`):** o prefixo físico das tabelas não é mais escolhido. O código o fixa pelo ambiente: `tbsdev_` no DEV e `tbsprd_` no PROD, pela pasta `<TIPO>` acima da raiz (só `PROD` dá `tbsprd_`; `sss_config.install_env()`/`table_prefix()`). As variáveis `SSS_ENV` e `SSS_INSTALL_TYPE` existem só para os testes: não as defina no `crontab` nem nos launchers (o `sss-ctl.sh` não as propaga; DEPLOYMENT §10.5). Um `[oracle] table_prefix` no `common.ini` é ignorado, com aviso. O `scripts/generate_sql.py --prefix` só aceita `tbsdev_` e `tbsprd_` (outro valor: código 2). A função `sss_tipo` deriva o `PREFIX` do tipo do mesmo jeito.
* **Uma instalação por tipo em cada owner:** como o prefixo não muda, duas instalações do mesmo tipo no mesmo owner usariam as mesmas tabelas. Num owner, existe no máximo um DEV (`tbsdev_`) e um PROD (`tbsprd_`). No GFPR (owner `openrisow`), esse DEV e esse PROD são os do servidor do Apêndice A; as instalações locais (máquinas de desenvolvimento) deixam de subir contra o GFPR (decisão 18).
* **Esquemas aposentados:** `SSS_OUTROS_PREFIXOS` lista os prefixos de esquemas antigos que ainda estão no owner (de antes do prefixo fixo). Este roteiro **nunca** os toca: o passo 4.1 confere que os scripts gerados não os citam. A remoção deles é manual, à parte (passo 15.3.1).

---

## 1. Antes de começar

* Janela combinada e acesso ao cofre com: a senha da conta `$SSS_DB_USER` e as contas (usuário e senha) dos bancos de cada ambiente de `SSS_AMBIENTES`, que vão para o banco do SSS como token `enc1:` (passo 9) ou, como fallback legado, para o `secrets.cfg` (passo 8.2).
* Na máquina de origem: a pasta da aplicação de referência. O pacote sai dos arquivos dela como estão, sem git, sem config e sem senha locais. Também: Python 3.6 ou superior, `make`, `rsync` e `tar`.
* Abra um registro da execução (passo 17) e anote cada conferência com o resultado.

---

## 2. Acesso ao servidor

Os passos 3 e 6 a 16 rodam numa sessão de terminal no servidor, com a conta `$SSS_CONTA`, aberta pelo meio habitual da equipe (bastion, VPN). O `sss_vars.sh` chega ao servidor no passo 5. Até lá, use os valores do arquivo da origem:

```bash
hostname; whoami                              # esperado: os valores de SSS_SERVIDOR e SSS_CONTA
```

---

## 3. Pré-checagem no servidor (só leitura)

Nada é criado nem alterado neste passo. Os resultados preenchem a parte de baixo do `sss_vars.sh` (na origem; ele é levado no passo 5).

### 3.1 Conta, sistema, disco e locale

```bash
BASE=<SSS_BASE do sss_vars.sh>
id; uname -a; ldd --version | head -1
df -h "$(dirname "$BASE")"                    # espaço para as raízes, os logs e as saídas (DEPLOYMENT §4.3)
ls -ld "$BASE" "$(dirname "$BASE")"           # a base existe e é da conta, ou a pasta de cima é gravável por ela
ls -la "$BASE" 2>/dev/null                    # as pastas DEV/, PROD/ não podem existir com conteúdo
ls /proc/self/cwd >/dev/null && echo "proc OK" # o keepalive usa /proc
locale -a 2>/dev/null | grep -i -E '^(c|en_US|pt_BR)\.utf-?8$'
```

* `SSS_LOCALE`: vazio se aparecer `C.utf8` (o padrão dos launchers é `C.UTF-8`); senão, `en_US.utf8` ou `pt_BR.utf8`. O SSS exige codificação UTF-8. **Nota técnica (CentOS 6):** sistemas legados (CentOS 6) não possuem `C.UTF-8` no `locale -a`, sendo obrigatório o uso explícito de `en_US.utf8` (`SSS_LOCALE="en_US.utf8"`, `LC_ALL="en_US.utf8"` e `LANG="en_US.utf8"`).

### 3.2 Python

O SSS precisa de Python 3.6.0 ou superior, indicado na variável `PYTHON` (qualquer nome de executável; o keepalive também reconhece o `platform-python` do RHEL 8). Só o primeiro argumento opcional do `bin/sss-web.sh` exige o nome `python3` ou `python3.X`.

```bash
for p in python3 python3.6 python3.8 python3.9 python3.11 python3.12; do
  command -v "$p" >/dev/null 2>&1 && echo "$p -> $("$p" -c 'import sys; print(sys.version.split()[0], sys.executable)')"
done
ls -d /usr/bin/python3* /usr/local/bin/python3* /opt/*/bin/python3* 2>/dev/null
```

Escolha um (ele vira o `PYTHON` do `sss_vars.sh`) e confira:

```bash
PYTHON=<caminho escolhido>
"$PYTHON" -c "import sys; assert sys.version_info >= (3, 6, 0); import zlib, hmac, secrets, json, configparser, zipfile; print('stdlib OK')"
"$PYTHON" -c "import _hashlib" 2>/dev/null && echo "_hashlib OK" || echo "SEM _hashlib (PBKDF2 em Python puro)"
"$PYTHON" -c "import hashlib, time; t=time.time(); hashlib.pbkdf2_hmac('sha256', b'a', b'b', 200000); print('PBKDF2 200000: %.1f s' % (time.time()-t))"
```

Para onde apontam os nomes `python` e `python3` do cadastro de scripts (o agente os procura no `PATH` dele; o `crontab` do passo 14 põe a pasta do `PYTHON` na frente):

```bash
for i in python python3; do printf '%s -> ' $i; p=$(PATH="$(dirname "$PYTHON"):$PATH" command -v $i) && echo "$p ($("$p" -V 2>&1))" || echo "nao existe"; done
```

* `stdlib OK` é obrigatório. Sem ele, **pare**: o Python não serve.
* Se `python` for o Python 2, cadastre os scripts Python 3 como `python3` (o `python` do cadastro rodaria no 2). O agente também avisa na subida: `WARNING ... o interpretador "python" do cadastro e o Python 2.x`.
* PBKDF2 acima de 3 s: cada login demora isso. Registre e prefira outro Python, se houver.

### 3.3 Driver e cliente Oracle

```bash
"$PYTHON" -c "import oracledb; print('oracledb', oracledb.__version__)" 2>&1 | tail -1
"$PYTHON" -c "import cx_Oracle; print('cx_Oracle', cx_Oracle.version)" 2>&1 | tail -1
"$PYTHON" -c "import ssl" 2>/dev/null && echo "ssl OK (modo thin possivel)" || echo "SEM ssl: so thick ou cx_oracle"
ldconfig -p 2>/dev/null | grep -c libclntsh; echo "ORACLE_HOME=$ORACLE_HOME"
ls "$ORACLE_HOME"/lib/libclntsh.so* /opt/oracle/instantclient*/libclntsh.so* /usr/lib/oracle/*/client64/lib/libclntsh.so* 2>/dev/null
LIB=<pasta do libclntsh encontrada acima>
LD_LIBRARY_PATH="$LIB" "$PYTHON" -c "import cx_Oracle; print('cx_Oracle cliente', cx_Oracle.clientversion())" 2>&1 | tail -1
LD_LIBRARY_PATH="$LIB" "$PYTHON" -c "import oracledb; oracledb.init_oracle_client(lib_dir='$LIB'); print('oracledb thick cliente', oracledb.clientversion())" 2>&1 | tail -1
command -v sqlplus && sqlplus -V
```

* Precisa de um driver que carregue o cliente (ou do `oracledb` com `ssl`, no modo Thin). Sem nenhum, **pare**: o driver é instalado pela infraestrutura (DEPLOYMENT §2, sem `pip install` no servidor).
* `SSS_IC_DIR` = a pasta do `libclntsh` quando ele não está no `ldconfig` (a contagem acima deu 0); `ORACLE_HOME` = o do cliente completo, se for o caso. Em servidores corporativos onde `python-oracledb` ou `cryptography` não estão instalados no Python 3.8 do servidor, fixe `SSS_DRIVER_MODE=cx_oracle` (em vez de `auto` ou `thick`) para evitar o erro fatal de sondagem `LIBRARY: IMPORT_ERROR` (`thick (LIBRARY: IMPORT_ERROR)`) e avisos repetidos de `thin`/`thick`.
* Sem `sqlplus`, o banco é criado pelo `init_db.py` (passo 9, alternativa).

### 3.4 Banco, portas e instalação anterior

```bash
DSN=<SSS_DSN_DEV ou SSS_DSN_PROD>
H=$(echo "$DSN" | sed -n 's/.*HOST=\([^)]*\).*/\1/p'); PT=$(echo "$DSN" | sed -n 's/.*PORT=\([^)]*\).*/\1/p')
timeout 5 bash -c "echo > /dev/tcp/$H/$PT" && echo "banco $H:$PT alcancavel" || echo "banco $H:$PT INALCANCAVEL"
(ss -ltnp 2>/dev/null || netstat -ltnp 2>/dev/null) | grep -E ':(<porta DEV>|<porta PROD>)\b' || echo "portas livres"
for pid in $(ps -eo pid,args | grep -E '[r]un_web|[r]un_scheduler|[w]eb2py' | awk '{print $1}'); do
  echo "$pid $(readlink /proc/$pid/cwd) :: $(tr '\0' ' ' < /proc/$pid/cmdline)"
done
crontab -l 2>/dev/null | grep -n -i sss || echo "crontab sem SSS"
```

* Repita a primeira linha com o DSN de cada tipo. Banco inalcançável: **pare** e peça a liberação da rota.
* Porta ocupada ou SSS antigo no ar: o passo 6 trata disso antes de subir qualquer coisa.

Preencha agora, **na origem**, a parte de baixo do `sss_vars.sh` (`PYTHON`, `ORACLE_HOME`, `SSS_IC_DIR`, `SSS_DRIVER_MODE`, `SSS_LOCALE`).

---

## 4. Scripts SQL e pacote na máquina de origem

### 4.1 Geração dos scripts SQL

Os scripts saem do registro de identificadores do código, com o owner e o prefixo fixo de cada tipo (`tbsdev_`, `tbsprd_`; DEPLOYMENT §5.2). O owner e o prefixo vêm da linha de comando (`--prefix` só aceita os dois oficiais): não é preciso config, banco nem senha, e o comando não conecta. Com a conta única, dona do esquema, nenhum GRANT é gerado: o fim do `01` diz "conta nao informada; nenhum GRANT gerado".

```bash
. ~/sss_pacote/sss_vars.sh
ORIGEM=<pasta da aplicação de referência>     # ex.: /portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service
cd "$ORIGEM"
for t in $SSS_TIPOS; do sss_tipo $t >/dev/null
  python3 scripts/generate_sql.py --owner "$SSS_OWNER" --prefix "$PREFIX" --out-dir docs/sql
done
OUTROS=$(echo $SSS_OUTROS_PREFIXOS | tr ' ' '|'); O=$(echo "$SSS_OWNER" | tr A-Z a-z)
for t in $SSS_TIPOS; do sss_tipo $t >/dev/null
  echo "== $P"
  grep -c "WHENEVER SQLERROR EXIT FAILURE ROLLBACK" docs/sql/01_deploy_sss_${O}_$P.sql                  # esperado: 1
  if [ -n "$OUTROS" ]; then                                                                              # sem esquemas aposentados, nada a conferir
    grep -E -i "$OUTROS" docs/sql/01_deploy_sss_${O}_$P.sql | grep -vc "COMMENT ON COLUMN"              # esperado: 0
    grep -E -ic "$OUTROS" docs/sql/02_rollback_sss_${O}_$P.sql                                          # esperado: 0
  fi
  grep -oE "[a-z_0-9]*${P}_[a-z_0-9]*" docs/sql/01_deploy_sss_${O}_$P.sql | awk '{ if (length($0) > m) m = length($0) } END { print "maior identificador:", m }'   # até 30
  grep -ic "GRANT .* TO PUBLIC" docs/sql/01_deploy_sss_${O}_$P.sql                                      # esperado: 0
  sha256sum docs/sql/*_${O}_$P.sql                                                                       # registre no passo 17
done
```

* O `tbsss_` (nome lógico das tabelas no dicionário) aparece no `01` de `tbsdev_` e de `tbsprd_` só nos `COMMENT ON COLUMN` das FKs (texto, sem efeito): por isso o filtro da segunda conferência, já que `tbsss_` é um dos esquemas aposentados do GFPR.
* O DBA pode revisar o `01` antes da janela. No servidor, o mesmo comando, rodado na `<RAIZ>` com `--out-dir /tmp/sql_conferencia`, gera arquivos idênticos aos do pacote (mesmo `sha256`).

### 4.2 Pacote

Um comando gera os seis arquivos do passo 5 (com o `sss_vars.sh` do primeiro que existir: o de `SSS_VARS=<arquivo>`, o `./sss_vars.sh` da raiz (versionado, sem senhas) ou o de `~/sss_pacote`):

```bash
cd "$ORIGEM"
make package-local
PKG=$(ls -d .bkp/pacote_local_* | tail -1); ls -l "$PKG"; cat "$PKG/ORIGEM"
tar -tzf "$PKG"/sss-*.tar.gz | grep -E '__pycache__|secrets\.cfg$|common\.ini$|config\.ini$' || echo "sem cache e sem segredos"
for t in $SSS_TIPOS; do sss_tipo $t >/dev/null; tar -tzf "$PKG"/sss-*.tar.gz | grep -c "_$P\.sql$"; done   # esperado: 3 por tipo (4 se houver o 03_seed_environment_credentials em docs/sql/)
tar -xzOf "$PKG"/sss-*.tar.gz --wildcards '*/src/sss/BUILD'      # o id do pacote (AAMMDDHHMM)
```

Esperado: `ORIGEM`, `SHA256SUMS`, `sss-<versao>.tar.gz`, `sss-install.sh`, `sss_vars.sh` e `utilitarios.tar.gz`, com o `sha256sum -c` já conferido pelo próprio `make`.

* O `make package-local` copia só o que vai para o servidor (`bin`, `docs`, `instance/exemplos`, `scripts`, `src`, `AGENTS.md`, `README.md`; e `tools`, só para o build, fora do pacote), sem caches e sem `docs/homologation`, e passa a cópia pelo `tools/package.py`. Esse script só usa a biblioteca padrão e recusa o pacote com `__pycache__`, `*.pyc`, `secrets.cfg` real, senha fora do `CHANGE_ME` dos modelos, link simbólico ou restos do web2py. O código de DEV (`dev/`, `controllers/dev.py`, o FAKE) e os testes ficam de fora sem aviso. Os `instance/<nome>/` da origem (com senhas reais) nunca entram.
* O id do pacote (`src/sss/BUILD`) aparece na versão (`1.0.0-dev+<id>`): no log de subida, na tela Agentes e no rodapé. Com o `make package` (git), o id é o commit curto.
* O `ORIGEM` registra a pasta e a hora do pacote. Se a pasta tiver um `.git`, ele também cita o commit de base, só como informação: a referência são os arquivos.
* Os scripts de exemplo do seed ficam em `scripts_ambiente/utilitarios/` do repositório, que o `sss-<versao>.tar.gz` não leva: por isso o `utilitarios.tar.gz` separado, com as entradas `scripts_ambiente/utilitarios/<arquivo>`. Só essa pasta vai ao servidor; o resto de `scripts_ambiente/` (exemplos de árvore, `bkp/`) é só do repositório.

---

## 5. Transferência dos arquivos para o servidor

**É necessário levar ao servidor os seis arquivos da pasta `$PKG` do passo 4.2:**

| Arquivo | Conteúdo |
|---|---|
| `sss-<versao>.tar.gz` | A aplicação, com os scripts SQL de `tbsdev_` e `tbsprd_` em `docs/sql/` |
| `utilitarios.tar.gz` | Os 14 scripts de exemplo do seed (passo 10) |
| `sss-install.sh` | O instalador assistido da instalação limpa (atalho dos passos 5, 7, 8 e 10) |
| `sss_vars.sh` | Os valores desta implantação (sem senhas) |
| `SHA256SUMS` | As impressões digitais dos quatro arquivos acima |
| `ORIGEM` | A pasta e a hora em que o pacote foi gerado |

O destino é `~/sss_pacote` da conta `$SSS_CONTA` no servidor. A transferência é feita pela equipe, pelo meio habitual. Os arquivos não têm senha, mas não os deixe em pasta compartilhada de um servidor intermediário. No servidor, antes e depois:

```bash
mkdir -m 0700 -p ~/sss_pacote                                 # antes da transferência
cd ~/sss_pacote && ls -l && sha256sum -c SHA256SUMS && cat ORIGEM   # depois
chmod 0600 sss_vars.sh && . ~/sss_pacote/sss_vars.sh && for t in $SSS_TIPOS; do sss_tipo $t; done
[ "$(hostname)" = "$SSS_SERVIDOR" ] && [ "$(whoami)" = "$SSS_CONTA" ] && echo "servidor e conta conferem"
```

Esperado: `OK` nos quatro arquivos, o mesmo `ORIGEM` do passo 4.2 e `servidor e conta conferem`. Um `FAILED` é arquivo corrompido ou trocado no caminho: transfira de novo. Apague a cópia intermediária, se ela ficou em outro servidor.

**Daqui em diante, toda sessão no servidor começa com `. ~/sss_pacote/sss_vars.sh`.**

---

## 6. Instalação anterior do SSS no servidor

**Registros da execução:** os logs do `sqlplus`, os `.sql` montados e as cópias do `crontab` ficam em `~/sss_registro` (crie agora com `mkdir -m 0700 -p ~/sss_registro`), nunca em `~/sss_pacote`: uma nova transferência pode trocar a pasta do pacote inteira e apagaria esses registros.

Se o passo 3.4 mostrou processos do SSS (`web2py.py`, `run_web.py`, `run_scheduler.py`) de outra pasta, decida antes (registre a decisão no passo 17): parar e manter os arquivos (recomendado), ou deixar no ar quando não houver conflito de porta nem de pasta. Para parar, **sem apagar nada**:

```bash
crontab -l > ~/sss_registro/crontab_antes_$(date +%Y%m%d_%H%M%S).txt 2>/dev/null; crontab -l 2>/dev/null | grep -n -i -E 'sss|web2py'
for pid in $(ps -eo pid,args | grep -E '[r]un_web|[r]un_scheduler|[w]eb2py' | awk '{print $1}'); do
  echo "$pid $(readlink /proc/$pid/cwd) :: $(tr '\0' ' ' < /proc/$pid/cmdline)"
done
kill -TERM <PID da instalação antiga>         # um por um, depois de conferir a pasta (cwd) acima
sleep 5; ps -eo pid,args | grep -E '[r]un_web|[r]un_scheduler|[w]eb2py'   # esperado: nada da instalação antiga
```

Se o `crontab` tiver linhas da instalação antiga, comente-as (`crontab -e`, `#` no início). Os arquivos antigos ficam onde estão.

---

## 7. Extração nas raízes

```bash
. ~/sss_pacote/sss_vars.sh
umask 027                                     # o tar segue o umask; uma conta com 002 deixaria o código gravável pelo grupo
for t in $SSS_TIPOS; do sss_tipo $t
  [ -e "$R" ] && { echo "JA EXISTE: $R (pare e confira)"; break; }
  mkdir -p "$(dirname "$R")" && cd "$(dirname "$R")"
  tar -xzf ~/sss_pacote/sss-*.tar.gz && mv sss-*/ script_scheduling_service && chmod 0750 script_scheduling_service
  (cd "$R" && sha256sum -c --quiet SHA256SUMS && echo "$T: conteudo confere" && ls)
done
```

Esperado em cada tipo: `conteudo confere` e `AGENTS.md README.md SHA256SUMS bin docs instance scripts src`.

---

## 8. Configuração (em cada raiz)

Rode os blocos 8.1 a 8.5 uma vez para cada tipo, na mesma sessão, começando por:

```bash
. ~/sss_pacote/sss_vars.sh; sss_tipo DEV && cd "$R"            # depois, sss_tipo PROD
umask 027
sss_grava() {  # sss_grava <arquivo> <modo>: grava o stdin; se o arquivo já existe e muda, guarda o anterior
  local f=$1 m=$2 tmp; tmp=$(mktemp "$f.XXXXXX") || return 1
  cat > "$tmp"; chmod "$m" "$tmp"
  if [ ! -e "$f" ]; then mv "$tmp" "$f"; echo "criado: $f"
  elif cmp -s "$tmp" "$f"; then rm -f "$tmp"; echo "sem mudanca: $f"
  else cp -p "$f" "$f.antes_$(date +%Y%m%d_%H%M%S)"; diff "$f" "$tmp"; mv "$tmp" "$f"; echo "atualizado: $f (anterior guardado em $f.antes_*)"; fi
}
```

**Pode rodar de novo:** as pastas são criadas com `mkdir -p`; cada `config.ini` passa pelo `sss_grava` (criado, sem mudança, ou atualizado com a cópia anterior guardada e a diferença na tela); o `secrets.cfg` que já existe nunca é recriado (as senhas digitadas e a `cookie_key` ficam).

### 8.1 `instance/common.ini` (o banco)

```bash
sss_grava instance/common.ini 0640 <<EOF
; common.ini do servidor (CR-032 + Fases 2 e 3; CR-040 C6): [oracle] e os caminhos do [storage], comuns ao web e aos agentes. Senha no instance/secrets.cfg; retencoes e tetos de upload na tela Configuracoes.
[oracle]
user = $SSS_DB_USER
dsn = $DSN
owner = $SSS_OWNER
driver_mode = $SSS_DRIVER_MODE

[storage]
shared_base_dir = var/shared
output_base_dir = var/outputs
log_base_dir = var/logs
script_base_dir = scripts_ambiente
EOF
cat instance/common.ini
```

Sem `table_prefix`: o prefixo sai do tipo (`tbsdev_` ou `tbsprd_`, passo 0); a chave, se aparecer, é ignorada com aviso.

Com `auto`, cada processo testa Thin → Thick → cx_Oracle na subida e fica com o primeiro que conectar (DEPLOYMENT §6). Um driver não instalado falha na hora e deixa no log uma linha `WARNING ... Sondagem do candidato Oracle '<candidato>' falhou: codigo=IMPORT_ERROR categoria=LIBRARY`. Em servidores corporativos sem `python-oracledb` ou `cryptography` no Python 3.8, **fixe `driver_mode = cx_oracle`** em `instance/common.ini` (em vez de `auto` ou `thick`): com `thick` a ausência do `python-oracledb` causa erro fatal `LIBRARY: IMPORT_ERROR`, e com `auto` a sondagem falha em `thin` e `thick` a cada subida. Só um erro de senha interrompe a cadeia no modo `auto`.

### 8.2 `instance/secrets.cfg` (senhas e chave da sessão)

O arquivo fica na raiz de cada tipo, com modo `0600` e dono `$SSS_CONTA`. É o único lugar com senhas. O bloco abaixo o cria, **só se ele ainda não existir**, com uma `cookie_key` nova (própria de cada tipo, sem aparecer na tela), a `[crypto] master_key` vazia, um bloco por ambiente de `SSS_AMBIENTES` e `CHANGE_ME` no lugar das senhas. Os blocos `[environment:<NOME>]` são fallback legado: valem só para o ambiente sem usuário e senha no cadastro do banco (passo 9); apague os que não usar. A `master_key` cifra os tokens `enc1:`. Vazia, vale a chave padrão do código (`DEFAULT_CRYPTO_MASTER_KEY` em `src/sss/config/sss_config.py`, README §4.1), com WARN na subida; para chave própria (recomendada no 3067 e em PROD), preencha-a com pelo menos 32 bytes UTF-8, igual à que gerou os tokens já gravados no banco (por exemplo, o `03_seed` do passo 9), sem a registrar em log ou arquivo versionado:

```bash
if [ -e instance/secrets.cfg ]; then
  echo "ja existe: instance/secrets.cfg (mantido; para um ambiente novo, acrescente o bloco com o vi)"
  for e in $SSS_AMBIENTES; do grep -q "^\[environment:$e\]" instance/secrets.cfg || echo "  falta o bloco [environment:$e]"; done
else
  ( umask 077
    { printf '[oracle]\npassword = CHANGE_ME\n\n[web]\ncookie_key = %s\n' "$("$PYTHON" -c 'import secrets; print(secrets.token_urlsafe(48))')"
      printf '\n[crypto]\n# Vazia = usa DEFAULT_CRYPTO_MASTER_KEY de src/sss/config/sss_config.py (WARN na subida).\nmaster_key =\n'
      for e in $SSS_AMBIENTES; do printf '\n[environment:%s]\nuser = CHANGE_ME\npassword = CHANGE_ME\n' "$e"; done
    } > instance/secrets.cfg ) && echo "criado: instance/secrets.cfg"
fi
vi instance/secrets.cfg                       # troque cada CHANGE_ME pelo valor do cofre
stat -c '%a %U %n' instance/secrets.cfg       # esperado: 600 <SSS_CONTA> instance/secrets.cfg
grep -c CHANGE_ME instance/secrets.cfg        # esperado: 0
grep -c '^\[crypto\]' instance/secrets.cfg                    # esperado: 1
grep -c '^\[environment:' instance/secrets.cfg; echo $SSS_AMBIENTES | wc -w   # iguais, ou menos blocos se os ambientes tiverem credencial no banco
```

### 8.3 Web (`instance/$SSS_WEB/config.ini`)

```bash
mkdir -p -m 0750 instance/$SSS_WEB
sss_grava instance/$SSS_WEB/config.ini 0640 <<EOF
; config.ini do no web (CR-028). Banco no instance/common.ini; segredos no instance/secrets.cfg.
[app]
name = $SSS_WEB

[web]
allowed_origins = http://127.0.0.1:$PORT
EOF
```

`allowed_origins` é a URL que o navegador mostra. Com acesso por túnel ou proxy (passo 13) com outro endereço, use o endereço que o usuário digita. Se a instância `web*` acessar os drives compartilhados de saídas ou logs por pontos de montagem distintos do `common.ini`, adicione `[storage]` com `output_base_dir = /ponto/de/montagem/outputs` e/ou `log_base_dir = /ponto/de/montagem/logs` no `config.ini` dela (ou `[logging] log_dir = ...`).

### 8.4 Os agentes (`instance/<agente>/config.ini`)

```bash
for name in $SSS_NOMES_AGENTES; do
  mkdir -p -m 0750 instance/$name
  sss_grava instance/$name/config.ini 0640 <<EOF
; config.ini do agente (CR-028; CR-040 C6): so o nome, que e o agent_id e da o papel. Banco no instance/common.ini;
; segredos no instance/secrets.cfg; ajustes (max_parallel_jobs, env_passthrough...) na tela Configuracoes.
[app]
name = $name
EOF
done
grep -H "^\[agent\]\|^\[connection_map\]" instance/*/config.ini || echo "ok: nenhum config com [agent] ou [connection_map]"
```

Esperado: `ok: nenhum config com [agent] ou [connection_map]`. O config do agente tem só o nome (CR-040 C6): `[agent]`, `[connection_map]` e as chaves que foram para o banco recusam a subida (código 11). Depois do passo 9, cadastre na tela Administração > Configurações, no escopo de cada agente, o `env_passthrough` (por exemplo, `ORACLE_HOME, TNS_ADMIN, NLS_LANG, LD_LIBRARY_PATH`) e, se quiser outro paralelismo, o `max_parallel_jobs` (padrão 8). Quais ambientes cada agente atende fica no banco, em `tbsss_agent_envs`: o `01_deploy` (passo 9) grava o vínculo inicial (`agente0001` → `GFPREPROD`; `agente0002` → `CLONE1`, `CLONE2`, `CLONE6` e `CLONE7`) e o resto se faz na tela Administração > Agentes por Ambiente, sem reiniciar o agente (README §12.1). Se o servidor alcança o banco de um ambiente por outro endereço (túnel), cadastre na mesma tela a chave `connection_map` do agente (`host:porta=host:porta`, separadas por vírgula): ela troca o endereço só em memória, sem mudar o cadastro (DEPLOYMENT §7.1). Não escreva `agent_id` nem pastas: tudo sai do nome (DEPLOYMENT §7.1); a pasta de saída e a pasta base dos scripts são as do `[storage]` (`output_base_dir`, `script_base_dir`), e o `[logging] log_dir` omitido herda `[storage] log_base_dir` (sobrescrevíveis no `[storage]` do `config.ini` do agente caso os pontos de montagem difiram entre servidores).

### 8.5 `instance/env.sh` (isolamento de variáveis de runtime)

Crie `instance/env.sh` com permissão `chmod 600` (modelo em `instance/exemplos/env.sh.example`) para abrigar as variáveis de ambiente específicas do Oracle 12c, do Python 3.8 e do locale (`en_US.utf8` obrigatório no CentOS 6, que não possui `C.UTF-8` no `locale -a`). Como `bin/sss-update.sh` substitui toda a pasta `bin/` e preserva `instance/`, manter essas variáveis em `instance/env.sh` garante que elas não sejam sobrescritas nas atualizações:

```bash
sss_grava instance/env.sh 0600 <<'EOF'
export PYTHON="/portaloptrib/TESHUVA/sparta/python3.8/bin/python3"
export ORACLE_HOME="/opt/oracle/product/12c/client"
export SSS_IC_DIR="/opt/oracle/product/12c/client/lib"
export LD_LIBRARY_PATH="/opt/oracle/product/12c/client/lib:$LD_LIBRARY_PATH"
export SSS_LOCALE="en_US.utf8"
export LC_ALL="en_US.utf8"
export LANG="en_US.utf8"
EOF
chmod 600 instance/env.sh
stat -c '%a %U %n' instance/env.sh            # esperado: 600 <SSS_CONTA> instance/env.sh
. instance/env.sh
```

* `bin/sss-ctl.sh`, `bin/sss-keepalive.sh`, `bin/sss-web.sh` e `bin/sss-scheduler.sh` carregam `instance/env.sh` **automaticamente** (evitando falha caso o operador esqueça o `source` em uma nova sessão SSH ou no cron). Carregue `. instance/env.sh` no shell apenas quando rodar comandos Python diretos (`check_env.py`, `health.py`). O `SSS_LOCALE="en_US.utf8"` garante que os processos propaguem `en_US.utf8` em vez de `C.UTF-8`.

---

## 9. Banco: um esquema por tipo

Um esquema por tipo: `tbsdev_` para o DEV e `tbsprd_` para o PROD. O `01_deploy` só cria objetos do seu prefixo. **Nunca rode aqui nada contra os esquemas de `SSS_OUTROS_PREFIXOS`** (aposentados, passo 0).

Os comandos vão num arquivo `.sql`, e o `sqlplus` pede a senha no terminal (`-L`: uma tentativa só). Em cada tipo, primeiro a conferência de que o prefixo está vazio (esperado `0`; com as 24 tabelas (ou um esquema mais antigo, de 18 a 20 tabelas) já criadas, siga o passo 15.2 para recriação limpa ou 15.3 se reaproveitar sem mudança de esquema):

```bash
. ~/sss_pacote/sss_vars.sh; sss_tipo DEV && cd "$R"            # depois, sss_tipo PROD
O=$(echo "$SSS_OWNER" | tr A-Z a-z)
cat > ~/sss_registro/${P}_00_vazio.sql <<EOF
SELECT COUNT(*) FROM all_tables WHERE owner = UPPER('$SSS_OWNER') AND table_name LIKE UPPER('$P') || '\_%' ESCAPE '\';
EXIT
EOF
```

```bash
sqlplus -L "$SSS_DB_USER@$DSN" @$HOME/sss_registro/${P}_00_vazio.sql   # sozinha: pede a senha
```

Conferência de que a DDL do pacote é a do código instalado (só leitura, sem senha): os três `sha256` aparecem duas vezes, iguais aos do passo 4.1.

```bash
"$PYTHON" scripts/generate_sql.py --owner "$SSS_OWNER" --prefix "$PREFIX" --out-dir /tmp/sql_conferencia_$$ >/dev/null && sha256sum /tmp/sql_conferencia_$$/*_${P}.sql docs/sql/*_${O}_${P}.sql; rm -rf /tmp/sql_conferencia_$$
```

Os scripts são só ASCII (decisão 16 A): o `NLS_LANG` da conta não muda o texto gravado. Conferência, esperado `0`:

```bash
LC_ALL=C grep -c '[^ -~]' docs/sql/*_${O}_${P}.sql | grep -v ':0$' | wc -l
```

Depois, a implantação. O `01` termina com `EXIT`, por isso a validação (`99`) roda numa segunda chamada. **Cole a linha do `sqlplus` sozinha:** ele lê a senha do terminal, e uma linha colada junto depois dela seria lida como senha (`SP2-0306: Invalid option`, sem conectar). A saída fica só no `SPOOL` (`SET TERMOUT OFF`); o pedido de senha continua visível:

```bash
cat > ~/sss_registro/${P}_01.sql <<EOF
SET TERMOUT OFF
SPOOL $HOME/sss_registro/${P}_01_deploy.log
@$R/docs/sql/01_deploy_sss_${O}_${P}.sql
EOF
```

```bash
sqlplus -L "$SSS_DB_USER@$DSN" @$HOME/sss_registro/${P}_01.sql; echo "codigo $?"   # sozinha; esperado: 0
```

```bash
grep -c -E 'ORA-|SP2-' ~/sss_registro/${P}_01_deploy.log       # esperado: 0
grep -i 'concluida com sucesso' ~/sss_registro/${P}_01_deploy.log
```

Com código diferente de 0, leia a tela (senha errada: `ORA-01017`) e `tail -25 ~/sss_registro/${P}_01_deploy.log` (o comando que falhou) antes de qualquer outra coisa. Sem o log, o login falhou e nada foi criado.

A validação, só leitura:

```bash
cat > ~/sss_registro/${P}_99.sql <<EOF
SET TERMOUT OFF
SPOOL $HOME/sss_registro/${P}_99_validate.log
@$R/docs/sql/99_validate_deploy_${O}_${P}.sql
EOF
```

```bash
sqlplus -L "$SSS_DB_USER@$DSN" @$HOME/sss_registro/${P}_99.sql; echo "codigo $?"   # sozinha
```

```bash
grep -E 'ORA-|SP2-' ~/sss_registro/${P}_99_validate.log | grep -vc 'esta secao falha com'   # esperado: 0 (o aviso impresso pelo proprio 99 cita ORA-00942)
grep -c 'FALHA' ~/sss_registro/${P}_99_validate.log             # esperado: 0
grep 'OK: nenhuma falha' ~/sss_registro/${P}_99_validate.log     # esperado: as duas linhas de resumo
```

* O `01` para no primeiro erro (`WHENEVER SQLERROR EXIT FAILURE ROLLBACK`). Se ele parar, guarde o log, rode o `02_rollback_sss_${O}_${P}.sql` (só o do prefixo deste passo) e repita.
* **Sem `sqlplus`:** `"$PYTHON" scripts/init_db.py --name $SSS_AGENTE_HEALTH --real-schema` cria o mesmo esquema e o seed, com a conta e os segredos do agente (passo 11 antes, para conferir o acesso). `--dry-run` imprime o DDL sem conectar.
* **Credenciais dos ambientes:** com o `[crypto]` do passo 8.2, gere na origem o `03_seed_environment_credentials_${O}_${P}.sql` com `make sql-env-seed` (DEPLOYMENT §7.2; só usuários e tokens `enc1:`) e rode-o com o `sqlplus` somente depois do `01` deste prefixo; ou cadastre usuário e senha de cada ambiente na tela de Ambientes. Sem credencial no banco nem fallback no `secrets.cfg`, o agente recusa a subida (código 12, DEPLOYMENT §15.1).
* O `01` já traz o seed (`MERGE` idempotente): os perfis `ADMINISTRADOR`, `OPERADOR` e `CONSULTA` e os usuários `admin`, `op.prod` e `consulta`, com a senha inicial do DEPLOYMENT §5.3. Ela é trocada no passo 13.

---

## 10. Árvore de scripts (`script_base_dir`)

A pasta base é a padrão, `<RAIZ>/scripts_ambiente/`, preservada pela atualização (DEPLOYMENT §9). Os **únicos** scripts pré-cadastrados nos SQLs (`01_deploy_sss_<owner>_<prefixo>.sql`) de DEV e PROD são os **14 utilitários** de `scripts_ambiente/utilitarios/` — já entregues no `utilitarios.tar.gz` junto com o auxiliar `sss_context.py` (**15 arquivos no total**). Portanto, numa implantação limpa com apenas os scripts do SQL, **não é necessário copiar mais nenhum script** do repositório; outros arquivos (`operacional/`, `diagnostico/` de homologação, etc.) só vão ao servidor se forem cadastrados manualmente ou usados na bateria do `HOMOLOGATION_RUNBOOK.md`. O agente exige que o arquivo real não tenha escrita para grupo nem para outros (README §8.5). **Modos (padrão oficial, o mesmo no DEPLOYMENT §1.3/§3 e no UTILITY_SCRIPTS):** `scripts_ambiente/` com `0755` (o agente a cria assim); dentro de `scripts_ambiente/utilitarios/`, pastas `0555`, arquivos `0444` e `.py`/`.sh` `0555`; o resto da árvore fica com o modo de quem instala (o agente só exige arquivo não gravável por grupo nem por outros). Os modos de `utilitarios/` atendem a regra e também impedem que a própria conta altere os scripts sem querer. O `utilitarios.tar.gz` traz as entradas `scripts_ambiente/utilitarios/<arquivo>` e é extraído na `<RAIZ>` como está. Em cada tipo:

```bash
. ~/sss_pacote/sss_vars.sh; sss_tipo DEV && cd "$R"            # depois, sss_tipo PROD
if [ -d scripts_ambiente/utilitarios ]; then
  echo "ja existe: scripts_ambiente/utilitarios (mantido; para trocar, veja abaixo)"
else
  tar -xzf ~/sss_pacote/utilitarios.tar.gz -C .
fi
ls scripts_ambiente/utilitarios | wc -l                        # esperado: 15 (14 do seed SQL + sss_context.py)
find scripts_ambiente/utilitarios -type f -exec chmod 0444 {} +
find scripts_ambiente/utilitarios -type f \( -name '*.py' -o -name '*.sh' \) -exec chmod 0555 {} +
find scripts_ambiente/utilitarios -type d -exec chmod 0555 {} +
find scripts_ambiente/utilitarios -perm /022 | wc -l           # esperado: 0
```

Para trocar um script depois: `chmod u+w` na pasta e no arquivo, troque, e volte para `0444` (ou `0555` nos `.py`/`.sh`) e `0555` na pasta.

---

## 11. Conferências antes de subir

Em cada tipo:

```bash
. ~/sss_pacote/sss_vars.sh; sss_tipo DEV && cd "$R"            # depois, sss_tipo PROD
for n in $SSS_WEB $SSS_NOMES_AGENTES; do echo "== $n"; "$PYTHON" scripts/check_env.py --name $n; echo "codigo $?"; done
bin/sss-web.sh "$PYTHON" $SSS_WEB --check                     # esperado: CONFIG_OK ambiente=<TIPO>
```

* `check_env`: código 0 em todos (avisos não reprovam). A saída mostra o driver, o modo e as versões. Registre-a. Código 1: falta arquivo ou o banco não conectou (veja a linha `FALHA`). Código 2: Python menor que 3.6.0 ou nome errado.
* Nos agentes, o `check_env` também mostra o que a subida vai avisar: `Locale dos scripts` (o `C.UTF-8` ou o substituto, `AVISO`), `Interpretadores` (`python` e `python3` do `PATH`; `AVISO` se `python` for o 2) e `Cliente Oracle` (`AVISO` fora do 19; abaixo do 18.1, sem `call_timeout`). Assim, o servidor se mostra compatível antes de subir.
* O `check_env` já roda o `scripts/probe_driver.py` para cada candidato, com a senha do processo: as linhas `Sondagem do candidato Oracle '<candidato>' falhou` e o `Selecionado: modo=...` da tabela são o resultado da sondagem. **Não rode o `probe_driver.py` à mão:** ele é um auxiliar interno que lê a senha da entrada padrão até o fim, e fica esperando o terminal (as linhas coladas depois dele seriam lidas como senha).
* O `check_env.py` e o `health.py` rodam direto no Python. Com o cliente fora do `ldconfig`, eles usam o `LD_LIBRARY_PATH` que o `sss_vars.sh` monta a partir do `SSS_IC_DIR`. Os launchers (`sss-web.sh`, `sss-scheduler.sh`) o montam sozinhos.

---

## 12. Subida

Em cada tipo, pelo `bin/sss-ctl.sh` (os processos saem do `instance/`; a porta do web, do `[web] allowed_origins`):

```bash
. ~/sss_pacote/sss_vars.sh; sss_tipo DEV && cd "$R"            # depois, sss_tipo PROD
bin/sss-ctl.sh start; echo "codigo $?"                         # esperado: 0
sleep 15
bin/sss-ctl.sh status                                          # cada processo "no ar (pid ...)"
(ss -ltnp 2>/dev/null || netstat -ltnp 2>/dev/null) | grep ":$PORT\b"   # esperado: 127.0.0.1:<porta> LISTEN
grep -h "pasta criada\|interpretadores\|driver=\|agente inicializado\|Subida abortada" var/agente*/logs/internal/app/*/*/*/*/*/sss_scheduler_*.log | tail -n 20
"$PYTHON" scripts/health.py --name $SSS_AGENTE_HEALTH 2>/dev/null; echo "codigo $?"   # esperado: SSS OK ... healthy_agents=<N>, codigo 0
```

* Código 3: algum processo não subiu. Veja `var/<nome>/logs/<nome>.out`, o `keepalive.log` e o DEPLOYMENT §15.
* Cada agente cria as suas pastas em `var/<nome>/` na primeira subida e se cadastra na tabela de agentes (`AGENT_START` na auditoria). A linha `agente inicializado (versao 1.0.0-dev+<id>, ...)` mostra o pacote que está rodando.

---

## 13. Validação

No servidor, em cada tipo:

```bash
. ~/sss_pacote/sss_vars.sh; sss_tipo DEV                       # depois, sss_tipo PROD
U=http://127.0.0.1:$PORT
curl -s -o /dev/null -w "raiz: HTTP %{http_code}\n" $U/                                                 # 303
curl -s -o /dev/null -w "login: HTTP %{http_code}\n" $U/script_scheduling_service/default/login          # 200
curl -s -D - -o /dev/null $U/script_scheduling_service/default/login | grep -icE "content-security|x-frame|x-content|referrer"   # 4
curl -s -o /dev/null -w "origem estranha: HTTP %{http_code}\n" -X POST -H "Origin: http://evil.example" -d "x=1" $U/script_scheduling_service/default/login   # 403
```

Na estação do usuário: o web atende só em `127.0.0.1` do servidor. O navegador chega a ele por túnel SSH ou por um proxy da empresa (DEPLOYMENT §10.4). Quando o servidor destino (`10.129.164.55`) só é acessível pelo bastion Clone 7 (`10.238.10.109`), o acesso web pelo navegador local usa uma **arquitetura de túneis SSH em duas pernas**:

* **Perna 1 (fixo no bastion — Clone 7, `10.238.10.109`):** loop em `nohup` redirecionando as portas locais `18000` (DEV) e `18001` (PROD) para `127.0.0.1:18000` e `127.0.0.1:18001` do servidor destino (`10.129.164.55`):
  ```bash
  # executado na Clone 7 (10.238.10.109)
  nohup bash -c 'while true; do ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -L 127.0.0.1:18000:127.0.0.1:18000 -L 127.0.0.1:18001:127.0.0.1:18001 mastersafgf@10.129.164.55; sleep 5; done' >/tmp/sss_tunnel.log 2>&1 < /dev/null &
  ```
* **Perna 2 (estação local do desenvolvedor):** túnel SSH da estação apontando para a Clone 7 (`10.238.10.109`) nas portas `18000` (DEV) e `18001` (PROD):
  ```bash
  # executado na estação local do desenvolvedor
  ssh -N -L 18000:127.0.0.1:18000 -L 18001:127.0.0.1:18001 mastersafgf@10.238.10.109
  ```

Com as duas pernas ativas, abra no navegador local `http://127.0.0.1:18000/` (DEV, com faixa amarela "AMBIENTE DEV") e `http://127.0.0.1:18001/` (PROD, sem faixa).

Em cada tipo:
1. Entre com `admin` e troque a senha inicial. Troque também as de `op.prod` e `consulta`, ou inative os que não forem usados.
2. **Agentes:** todos `OK`, cada um com o seu ambiente, o hostname `$SSS_SERVIDOR` e a pasta base `<RAIZ>/scripts_ambiente`.
3. **Teste de execução:** crie um arquivo (`printf 'a\nb\nc\n' > $SSS_BASE/$T/teste_sss.txt`) e dispare `contar_linhas_arquivo` no ambiente do `$SSS_AGENTE_HEALTH` com esse caminho. O ticket termina em `SUCCESS` nesse agente, e o log mostra 3 linhas.
4. `health.py` com código 0 (passo 12).

---

## 14. Permanência (`crontab` da conta)

Um bloco por tipo, gerado pelo `bin/sss-ctl.sh cron` a partir do ambiente de quem roda (o `sss_vars.sh` carregado). O `cron install`, quando acrescenta o bloco, guarda a cópia na própria raiz em `var/crontab_sss/crontab_sss.txt` (o `var/` é preservado pelo `sss-update.sh` e não vai no pacote); com o bloco já no `crontab`, nada muda, nem a cópia. O bloco tem as variáveis, o keepalive com `@reboot` e a cada 5 minutos, e um `health.py` com os avisos em `health.err`. O bloco começa em `# --- SSS <TIPO> ---` e termina em `# --- fim SSS <TIPO> ---`, para instalar ou retirar um tipo sem tocar no outro nem nas tarefas de outros sistemas. Em cada tipo que o cron deve manter no ar:

```bash
. ~/sss_pacote/sss_vars.sh; sss_tipo DEV && cd "$R"            # depois, sss_tipo PROD
crontab -l > ~/sss_registro/crontab_antes_$(date +%Y%m%d_%H%M%S).txt 2>/dev/null
bin/sss-ctl.sh cron show                     # revise o bloco
bin/sss-ctl.sh cron install                  # acrescenta, so se o bloco do tipo ainda nao estiver no crontab
crontab -l | grep -c "cd $(cd "$R" && pwd -P) && bin/sss-keepalive.sh"      # esperado: 2 (o bloco grava o caminho fisico, sem link simbolico)
```

O `PATH` do cron é curto (`/usr/bin:/bin`); os agentes o herdam e procuram nele os interpretadores dos scripts (DEPLOYMENT §9). Por isso o bloco põe a pasta do `PYTHON` na frente: sem ela, num servidor em que o `python3` não está em `/usr/bin` (o 3067), todo script `python3` terminaria em `INTERPRETER_NOT_FOUND` depois do primeiro reboot. Se os scripts usarem outros interpretadores, acrescente a pasta deles com `crontab -e`. As variáveis valem para as linhas abaixo delas: com os mesmos valores nos blocos de cada tipo, a ordem dos blocos não importa.

* **Trocar o bloco de um tipo:** `bin/sss-ctl.sh cron remove` e `bin/sss-ctl.sh cron install`. **Retirar:** `bin/sss-ctl.sh cron remove`.
* Depois de 5 minutos, `bin/sss-ctl.sh status` mostra cada processo no ar e o `health` com `SSS OK ...` (a primeira linha do `health.txt`, que o monitoramento lê; os avisos vão para o `health.err`). Nenhum processo aparece em dobro: o keepalive só sobe o que caiu.
* A limpeza dos logs e saídas antigos é manual (README §11.3). Para agendá-la, use a linha `find` do DEPLOYMENT §4.0, uma para cada raiz, começando só com `-print`.

---

## 15. Operação no dia a dia

Sempre a partir da raiz certa (`. ~/sss_pacote/sss_vars.sh; sss_tipo <TIPO> && cd "$R"`):

```bash
bin/sss-ctl.sh status                        # cada processo (no ar com o pid, parado, pausado) e o health
bin/sss-ctl.sh stop                          # pausa todos, para os agentes e o web desta raiz e espera sair
bin/sss-ctl.sh start                         # retira a pausa e sobe pelo keepalive
bin/sss-ctl.sh restart                       # stop e start
bin/sss-keepalive.sh --pause <agente>; bin/sss-stop.sh <agente>   # um processo só (o cron não o sobe)
bin/sss-keepalive.sh --resume <agente>                              # volta na próxima passada do cron
```

Um agente parado deixa o ambiente dele sem atendimento: o `health.py` dá `CRITICAL: ambiente X ativo sem nenhum agente saudavel` até ele voltar (DEPLOYMENT §13). O `sss-ctl.sh` só age nesta raiz (o web e os agentes de cada raiz têm os mesmos nomes).

### 15.1 Atualização de versão (`sss-update.sh`)

Pacote novo gerado e transferido como nos passos 4.2 e 5 (os mesmos seis arquivos em `~/sss_pacote`, conferidos com `sha256sum -c`). Em cada tipo. O `sss-update.sh` troca só o código (`bin/`, `docs/`, `scripts/`, `src/`, `AGENTS.md`, `README.md`, `SHA256SUMS`, `instance/exemplos/`); `instance/`, `var/` e `scripts_ambiente/` ficam como estão (DEPLOYMENT §18.1).

```bash
. ~/sss_pacote/sss_vars.sh; sss_tipo PROD && cd "$R"            # ou sss_tipo DEV
bin/sss-ctl.sh stop; echo "codigo $?"                            # esperado: parado ..., codigo 0
bin/sss-update.sh ~/sss_pacote/sss-*.tar.gz; echo "codigo $?"    # esperado: 0; a última linha é o comando de retorno
sha256sum -c --quiet SHA256SUMS && echo "$T: conteudo confere"
bin/sss-ctl.sh start; echo "codigo $?"                           # um tipo que deve ficar parado pula esta linha
```

* **Primeira atualização de uma raiz sem o `bin/sss-ctl.sh`** (instalação anterior a 30/10/2026): copie-o do pacote novo antes do `stop`: `tar -xzOf ~/sss_pacote/sss-*.tar.gz --wildcards '*/bin/sss-ctl.sh' > bin/sss-ctl.sh && chmod 0755 bin/sss-ctl.sh` (a atualização o troca depois pelo mesmo arquivo).
* Depois, as conferências do passo 12. **Retorno:** `bin/sss-ctl.sh stop` e o comando impresso na última linha do `sss-update.sh` (`bin/sss-update.sh <RAIZ>/var/update/<data>/sss-retorno-<data>.tar.gz`).

### 15.2 Refazer o esquema de um tipo (apaga os dados)

Só com autorização, um tipo de cada vez. O `02_rollback` apaga as tabelas e os dados do prefixo `$P` deste tipo (usuários, cadastros, tickets e auditoria); o seed volta com a senha inicial. Use quando o esquema precisa sair do zero (decisão 17 B). Com dados a guardar, peça antes o backup ao DBA. O código já deve estar atualizado (15.1, sem o `start`), porque o `01` usado é o do `docs/sql` da raiz.

```bash
. ~/sss_pacote/sss_vars.sh; sss_tipo DEV && cd "$R"            # depois, sss_tipo PROD
O=$(echo "$SSS_OWNER" | tr A-Z a-z)
bin/sss-ctl.sh stop; echo "codigo $?"                            # esperado: parado ..., codigo 0 (pausado, o cron não sobe)
W=$HOME/sss_registro/works_${P}$(date +%Y%m%d%H%M)               # cópia das pastas de trabalho (D-S4)
for a in var/*/works; do ls -d "$a"/ticket_* >/dev/null 2>&1 || continue
    n=$(basename "$(dirname "$a")"); mkdir -p "$W/$n" && mv "$a"/ticket_* "$W/$n"/; done
ls -d var/*/works/ticket_* 2>/dev/null | wc -l                   # esperado: 0
cat > ~/sss_registro/${P}_02.sql <<EOF
SET TERMOUT OFF
SPOOL $HOME/sss_registro/${P}_02_rollback.log
@$R/docs/sql/02_rollback_sss_${O}_${P}.sql
EOF
```

```bash
sqlplus -L "$SSS_DB_USER@$DSN" @$HOME/sss_registro/${P}_02.sql; echo "codigo $?"   # sozinha; esperado: 0
```

```bash
grep 'Rollback do SSS concluido' ~/sss_registro/${P}_02_rollback.log   # esperado: a linha
```

Depois, o passo 9 inteiro deste tipo: a conferência do prefixo vazio (`0`), o `01` e o `99`, com as mesmas conferências (os logs antigos do passo 9 são sobrescritos). Por fim, `bin/sss-ctl.sh start` e as conferências do passo 12. As pastas de saída e de logs dos tickets antigos ficam em disco: o caminho delas tem ambiente, script e minuto, e não colide com os tickets novos (os números recomeçam em 1). As pastas de trabalho (`var/<agente>/works/ticket_<id>/`) colidiriam, porque o nome é só o número e elas ficam até `work_dir_retention_days` (365 dias): por isso o bloco acima as move para `$W` antes da recriação (decisão D-S4; README §11.1). Sem isso, o agente recusa o ticket novo de mesmo número com `FAILED/SPAWN_ERROR` ("pasta com estado local"). Apague `$W` quando não precisar mais delas.

### 15.3 Migração para o prefixo fixo (a75e3c1)

Uma vez por servidor, nos dois tipos, com autorização e o SSS parado. Até o `a75e3c1`, o prefixo vinha do `[oracle] table_prefix` (no 3067, `s3dev_` e `s3prd_`). A partir dele, o código ignora essa chave e usa `tbsdev_` no DEV e `tbsprd_` no PROD (passo 0). Sem as tabelas do prefixo novo, o agente aborta a subida com código 15 (banco) e o web não aceita login. Os esquemas antigos ficam **intactos**, como aposentados; nenhum passo abaixo os apaga.

**0. Na origem:** acerte o `sss_vars.sh` como no passo 0 (sem `SSS_PREFIXO_DEV/PROD`, a `sss_tipo` nova e `SSS_OUTROS_PREFIXOS` com os esquemas aposentados; Apêndice A.1), gere o pacote (passos 4.1 e 4.2) e transfira os seis arquivos (passo 5). No servidor:

```bash
. ~/sss_pacote/sss_vars.sh
grep -c 'SSS_PREFIXO_' ~/sss_pacote/sss_vars.sh                # esperado: 0
for t in $SSS_TIPOS; do sss_tipo $t; done                      # esperado: prefixo=tbsdev_ no DEV e tbsprd_ no PROD
```

**a. Parar DEV e PROD** (o bloco do `crontab` sai, para o keepalive e o `health.py` não agirem durante a migração):

```bash
crontab -l > ~/sss_registro/crontab_antes_$(date +%Y%m%d_%H%M%S).txt 2>/dev/null
for t in $SSS_TIPOS; do sss_tipo $t >/dev/null
  (cd "$R" && bin/sss-ctl.sh cron remove && bin/sss-ctl.sh stop; echo "$T: codigo $?")   # esperado: parado ..., codigo 0
done
crontab -l 2>/dev/null | grep -c 'sss-keepalive.sh'           # esperado: 0
```

**b. Atualizar o código** de cada tipo, como no passo 15.1, **sem** o `start`:

```bash
for t in $SSS_TIPOS; do sss_tipo $t >/dev/null
  (cd "$R" && bin/sss-update.sh ~/sss_pacote/sss-*.tar.gz; echo "$T: codigo $?"; sha256sum -c --quiet SHA256SUMS && echo "$T: conteudo confere")
done
```

**c. Esquema do prefixo novo**, um tipo de cada vez. Primeiro, quantas tabelas do prefixo já existem no owner:

```bash
. ~/sss_pacote/sss_vars.sh; sss_tipo DEV && cd "$R"            # depois, sss_tipo PROD
O=$(echo "$SSS_OWNER" | tr A-Z a-z)
cat > ~/sss_registro/${P}_00_contagem.sql <<EOF
SELECT COUNT(*) FROM all_tables WHERE owner = UPPER('$SSS_OWNER') AND table_name LIKE UPPER('$P') || '\_%' ESCAPE '\';
EXIT
EOF
```

```bash
sqlplus -L "$SSS_DB_USER@$DSN" @$HOME/sss_registro/${P}_00_contagem.sql   # sozinha: pede a senha
```

* **`0`:** o esquema é novo. Rode o passo 9 deste tipo a partir da conferência da DDL: o `01_deploy_sss_${O}_${P}.sql` e o `99_validate_deploy_${O}_${P}.sql`, com as mesmas conferências.
* **`24`:** a contagem, sozinha, não comprova que o esquema corresponde ao corte vigente. Antes de reaproveitá-lo, confirme os 24 objetos de tabela do registro, inclusive `tbsss_param_records`, `tbsss_agent_envs` (Etapa 2), `tbsss_settings` (CR-040) e as quatro dos grupos de execução (CR-042), as colunas, os objetos e as 21 funcionalidades RBAC, inclusive `SCRIPT_INPUT_ACCESS` (Entradas de Scripts, aditivo `06_add_script_input_access`), `VIEW_PARAM_RECORDS`, `MANAGE_PARAM_RECORDS`, `MANAGE_AGENT_ENVS`, `MANAGE_SETTINGS`, `MANAGE_EXEC_GROUPS` e `VIEW_TECH_DOCS`, e, em `tbsss_environments`, as colunas `environment_user` e `environment_password_enc` e a CK `ck_tbsss_env_cred` (exceção de 17/12/2026): sem elas, o esquema v1 anterior é incompatível e só é recriado com autorização operacional. A versão gravada também não distingue esquemas antigos com a mesma versão:

```bash
cat > ~/sss_registro/${P}_00_versao.sql <<EOF
SELECT schema_version FROM $SSS_OWNER.${PREFIX}control;
EXIT
EOF
grep -n '^SCHEMA_VERSION' src/sss/core/sql_ident.py            # a versão do código (hoje, 1)
```

```bash
sqlplus -L "$SSS_DB_USER@$DSN" @$HOME/sss_registro/${P}_00_versao.sql    # sozinha; esperado: o mesmo número
```

* **Outro número de tabelas ou versão diferente:** **pare** e consulte o responsável. A recriação limpa do passo 15.2 apaga dados e exige autorização operacional explícita; não há migração automática dos esquemas anteriores.
* **Recriar do zero (DEV e PROD — corte limpo):** somente com autorização e o código atualizado, siga o passo 15.2: `02_rollback_sss_<owner>_<prefixo>.sql` → `01_deploy_sss_<owner>_<prefixo>.sql` → `99_validate_deploy_<owner>_<prefixo>.sql`. Confirme **24 tabelas**, zero LOBs e zero falhas na validação. Configure os diretórios compartilhados e as instâncias antes de iniciar os processos. O agente aceita `params_sync_interval_seconds` e `params_max_backups` opcionais; consulte README §5.13.
* **Esquema de 20 tabelas (sem os grupos de execução, CR-042):** é o v1 anterior à fase G1 do CR-042. Não precisa ser recriado: com autorização operacional, rode o `04_add_exec_groups_${O}_${P}.sql` (só cria as tabelas 21 a 24 e a funcionalidade `MANAGE_EXEC_GROUPS`, nada apaga, e pode rodar de novo) e depois o `99_validate_deploy_${O}_${P}.sql`, esperando zero falhas (README §11.1, exceção D-G1).
* **Esquema de 19 tabelas (sem `tbsss_settings`):** é o v1 anterior ao CR-040 e é incompatível; a recriação do passo 15.2 só com autorização operacional.
* **Esquema de 18 tabelas (sem `tbsss_agent_envs`):** é o v1 anterior à Etapa 2 e é incompatível: o agente não lê o vínculo e a tela Agentes por Ambiente falha. Não há migração; a recriação do passo 15.2 só com autorização operacional.
* **Esquema legado de 17 tabelas:** o `MERGE` histórico que adicionava apenas `MANAGE_SCRIPT_FILES` não atualiza o esquema para o corte vigente. O código atual também exige `tbsss_param_records` e as funcionalidades `VIEW_PARAM_RECORDS` e `MANAGE_PARAM_RECORDS`; não há migração automática para esse salto. **Não aplique esse `MERGE` isoladamente nem inicie a versão atual sobre o esquema legado.** Pare e obtenha decisão operacional para a atualização. Se aprovada a recriação limpa, siga o passo 15.2, que remove os dados existentes.

**d. Seed:** o `01` já traz o seed (passo 9). Num esquema reaproveitado, confira os perfis:

```bash
cat > ~/sss_registro/${P}_00_perfis.sql <<EOF
SELECT name FROM $SSS_OWNER.${PREFIX}profiles ORDER BY name;
EXIT
EOF
```

```bash
sqlplus -L "$SSS_DB_USER@$DSN" @$HOME/sss_registro/${P}_00_perfis.sql    # sozinha; esperado: ADMINISTRADOR, CONSULTA, OPERADOR
```

Faltando algum, o esquema é anterior aos perfis atuais: **pare** e registre (o `init_db.py` não roda em banco em uso, nem SQL avulso: num esquema em uso, os perfis são renomeados pela tela, DEPLOYMENT §18.2, nota `11966d7`).

**e. Configuração, subida e conferências**, em cada tipo:

```bash
. ~/sss_pacote/sss_vars.sh; sss_tipo DEV && cd "$R"            # depois, sss_tipo PROD
grep -n 'table_prefix' instance/common.ini instance/*/config.ini   # o que sair, tire
```

Para o `common.ini`, rode de novo o bloco do passo 8.1 (o `sss_grava` guarda o anterior e mostra a diferença: sai só a linha `table_prefix`). Num `config.ini`, tire a linha com o `vi`. Deixada, a chave só gera aviso. Depois, as conferências do passo 11 (`check_env` com código 0 em todos), a subida e as conferências do passo 12 (`bin/sss-ctl.sh start`, `bin/sss-ctl.sh status`, `health.py` com `SSS OK`) e o `crontab` do passo 14 (`bin/sss-ctl.sh cron install`). Num esquema novo, a senha inicial do seed volta a valer (passo 13).

#### 15.3.1 Remoção dos esquemas aposentados (manual, posterior)

Os esquemas de `SSS_OUTROS_PREFIXOS` (no GFPR: `s3dev_` e `s3prd_` do 3067, `tbsss_` e `ssdev_` das instalações locais) ficam no owner até uma decisão à parte. Para remover um deles, com autorização, um prefixo de cada vez e **depois do backup** das tabelas dele (Data Pump, DEPLOYMENT §17): o `02_rollback` desses prefixos não está mais em `docs/sql/`; ele sai do histórico do git, na origem, do pai do commit que o apagou:

```bash
cd "$ORIGEM"
git log --diff-filter=D --name-only --oneline -- docs/sql       # o commit que apagou os arquivos: a75e3c1
p=s3dev                                                          # o prefixo aposentado, sem _ (s3dev, s3prd, tbsss, ssdev)
git show a75e3c1^:docs/sql/02_rollback_sss_openrisow_$p.sql > ~/sss_pacote/02_rollback_sss_openrisow_$p.sql
grep -m1 '^-- Prefixo' ~/sss_pacote/02_rollback_sss_openrisow_$p.sql; sha256sum ~/sss_pacote/02_rollback_sss_openrisow_$p.sql   # o prefixo certo; anote o sha256
```

Leve o arquivo ao servidor (`~/sss_registro`, conferindo o `sha256`) e rode-o como no passo 15.2 (arquivo `.sql` com `SPOOL`, `sqlplus` sozinho, `Rollback do SSS concluido` no log). Ele só apaga os objetos daquele prefixo; o `tbsdev_` e o `tbsprd_` não são tocados. Depois, tire o prefixo de `SSS_OUTROS_PREFIXOS`.

---

## 16. Retorno (desfazer a implantação)

Em cada tipo a desfazer, com autorização:

```bash
. ~/sss_pacote/sss_vars.sh; sss_tipo <TIPO> && cd "$R"
bin/sss-ctl.sh cron remove                   # tira só o bloco deste tipo do crontab
bin/sss-ctl.sh stop
( umask 077; tar -czf ~/sss_registro/retorno_${T}_$(date +%Y%m%d_%H%M%S).tar.gz instance var )   # config e logs; tem senhas
```

O esquema sai com o `02_rollback_sss_<owner>_${P}.sql` deste tipo, **depois** de um backup e só desse prefixo. Ele apaga os dados. Por fim, `cd .. && rm -rf script_scheduling_service`. Uma instalação antiga parada no passo 6 volta descomentando o `crontab` dela.

---

## 17. Registro da execução (auditoria)

Copie esta tabela para o registro da janela e preencha cada linha (uma coluna de resultado por tipo, quando o passo for por tipo):

| Passo | Conferência | Esperado | Resultado (data, hora, quem) |
|---|---|---|---|
| 0 | `sss_vars.sh` preenchido; `sss_tipo` de cada tipo | sem `<...>`; raiz, prefixo e porta certos | |
| 2 | Sessão no servidor | `SSS_SERVIDOR` / `SSS_CONTA` | |
| 3.1 | Sistema, glibc, disco, pasta base, locale | anotados; base gravável | |
| 3.2 | Python e versão; `stdlib OK`; tempo da PBKDF2 | ≥ 3.6.0; OK; ≤ 3 s | |
| 3.3 | Driver e cliente Oracle; `sqlplus` | um driver carrega o cliente | |
| 3.4 | Banco alcançável (cada DSN); portas; SSS antigo | alcançável; livres; anotado | |
| 4.1 | Por prefixo: `WHENEVER` 1; outros prefixos 0; maior identificador; `sha256sum` | 1; 0; ≤ 30; anotados | |
| 4.2 | `ORIGEM`; `sha256sum -c`; 3 SQL por tipo; 14 utilitários | anotado; OK; 3; 14 | |
| 5 | Seis arquivos; `sha256sum -c`; servidor e conta | OK; conferem | |
| 6 | Decisão sobre o SSS antigo; `crontab` salvo | anotada; salvo | |
| 7 | `conteudo confere` em cada tipo | todos | |
| 8 | `secrets.cfg` `600`, `CHANGE_ME` 0, um bloco por ambiente | todos os tipos | |
| 9 | Prefixo vazio antes; `ORA-`/`SP2-` = 0; `99` com `OK: nenhuma falha` | todos os tipos | |
| 10 | 14 utilitários; nada gravável por grupo/outros | 14; 0 | |
| 11 | `check_env` código 0 em todos os processos, com o driver selecionado; `CONFIG_OK` | todos | |
| 12 | 1 web e um processo por agente; porta em `127.0.0.1`; `healthy_agents` | todos os tipos | |
| 13 | HTTP 303/200/4/403; senhas trocadas; ticket de teste `SUCCESS` | todos os tipos | |
| 14 | `var/crontab_sss/crontab_sss.txt` de cada tipo; 2 keepalives por tipo no `crontab`; `health.txt` com `SSS OK` depois de 5 min | conferido | |

---

## Apêndice A. Servidor `brtlvlty3067sl` (29/10/2026)

### A.1 `sss_vars.sh`

```bash
SSS_SERVIDOR=brtlvlty3067sl
SSS_CONTA=mastersafgf
SSS_BASE=/portaloptrib/TESHUVA/SSS
SSS_TIPOS="DEV PROD"
SSS_DB_USER=openrisow
SSS_OWNER=openrisow
SSS_DSN_DEV='(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST=10.129.177.188)(PORT=1521))(CONNECT_DATA=(SID=GFPR)))'
SSS_DSN_PROD='(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST=10.129.177.188)(PORT=1521))(CONNECT_DATA=(SID=GFPR)))'
SSS_OUTROS_PREFIXOS="s3dev_ s3prd_ tbsss_ ssdev_"     # aposentados (passo 15.3.1)
SSS_PORTA_DEV=18000                                  # sem uso (a porta vem do allowed_origins)
SSS_PORTA_PROD=18001
SSS_WEB=web0001
SSS_AGENTES="agente0001:GFPREPROD,CLONE2,CLONE1,CLONE6,CLONE7"
SSS_MAX_PARALLEL=8                                   # sem uso desde o CR-040 C6 (paralelismo na tela Configuracoes)
SSS_TZ=America/Sao_Paulo
PYTHON=/portaloptrib/TESHUVA/sparta/python3.8/bin/python3
ORACLE_HOME=/opt/oracle/product/12c/client
SSS_IC_DIR=/opt/oracle/product/12c/client/lib
SSS_DRIVER_MODE=cx_oracle
SSS_LOCALE=en_US.utf8
```

O `SSS_AGENTES` acima é o valor registrado em 29/10/2026, no formato antigo `nome:AMBIENTE`, que o `bin/sss-install.sh` agora recusa (Etapa 2). Antes de reinstalar ou atualizar, troque-o pelos códigos (`SSS_AGENTES="agente0001 agente0002"`), preencha `SSS_AMBIENTES` (passo 0) e apague a linha `environments` dos `config.ini` dos agentes; os ambientes de cada agente passam a vir do banco (DEPLOYMENT §7.1 e §18.2). A topologia em uso hoje no `brtlvlty3067sl` só se confirma no próprio servidor.

O resto do arquivo (a parte "derivados" e a função `sss_tipo`) é o do passo 0, sem mudança. Com ela, o DEV usa `tbsdev_` e o PROD `tbsprd_` (desde o `a75e3c1`; migração no passo 15.3).

**Histórico (antes do `a75e3c1`):** o arquivo tinha `SSS_PREFIXO_DEV=s3dev_`, `SSS_PREFIXO_PROD=s3prd_` e `SSS_OUTROS_PREFIXOS="tbsss_ ssdev_"`, e a `sss_tipo` lia o prefixo dessas variáveis. Os esquemas `s3dev_` e `s3prd_` ficam no owner como aposentados.

### A.2 Achados da pré-checagem (passos 2 e 3)

| Item | Encontrado |
|---|---|
| Acesso | Só pelo bastion Clone 7 `mastersafgf@brtlvlts1216pl` (`10.238.10.109`); o 3067 destino é `10.129.164.55`. Acesso web no navegador local via túnel SSH em duas pernas (Perna 1: loop `nohup` na Clone 7 redirecionando `18000`/`18001` para `10.129.164.55`; Perna 2: estação local apontando para `10.238.10.109` nas portas `18000` DEV e `18001` PROD; passo 13) |
| Sistema | CentOS/RHEL 6, kernel 2.6.32, glibc 2.12 (o `python-oracledb` precisa de 2.17 e não serve) |
| Disco | `/portaloptrib` com 15 GB, 7,5 GB livres |
| Pasta base | `/portaloptrib/TESHUVA/SSS` não existia; `/portaloptrib/TESHUVA` é da conta (`755`) |
| Python | Só o 3.8.5 do Sparta: `stdlib OK`, sem `ssl` e sem `_hashlib` (PBKDF2 em 0,3 s). Variáveis de runtime (Python 3.8, Oracle 12c e `en_US.utf8`) isoladas em `instance/env.sh` (`chmod 600`, passo 8.5) para não serem sobrescritas em atualizações de `bin/` |
| Driver | `cx_Oracle` 8.3.0 com o cliente completo 12.2 (fora do `ldconfig`); sem `python-oracledb` nem `cryptography` no Python 3.8. Fixado `driver_mode = cx_oracle` em `instance/common.ini` (em vez de `auto` ou `thick`), evitando o erro fatal `LIBRARY: IMPORT_ERROR` |
| `sqlplus` | 12.2, em `/opt/oracle/product/12c/client/bin` |
| Banco | `10.129.177.188:1521` (GFPR) alcançável. No mesmo owner `openrisow` já existiam `tbsss_` e `ssdev_` (21 tabelas cada, instalações da máquina de desenvolvimento); `s3dev_` e `s3prd_` vazios (29/10; situação antes do prefixo fixo, decisão 18) |
| Portas | 18000 e 18001 livres |
| `locale -a` | Lista nomes em Latin-1 (`bokmål`, byte `0xe5`). Até a correção de 29/10 (`posix._run_short` lê em bytes e decodifica com substituição), os agentes caíam na subida com `UnicodeDecodeError` no passo 12; o web subia. Corrigido no código, com teste, e levado ao servidor pelo `sss-update.sh` |
| Transferência | O meio usado troca a pasta `~/sss_pacote` inteira: os logs do passo 9 guardados nela se perderam na segunda transferência. Os registros passaram para `~/sss_registro` |
| `C.UTF-8` | Não existe no CentOS 6. Até a decisão 9 B (30/10), os agentes recusavam a subida (`child_locale C.UTF-8 nao consta em locale -a`, código 11); agora sobem com um WARNING e os scripts usam o `en_US.utf8` |
| Cliente 12.2 | O agente exigia o Instant Client 19 e recusava a subida (`Exigido major 19`), embora o `check_env` conectasse. Decisão 10 A (30/10): outra versão só avisa (WARNING no log e AVISO no `check_env`) |
| Cliente 12.2 e `call_timeout` | Com o aviso da decisão 10, os agentes chegaram à conexão e caíram com `DPI-1050` (o prazo por chamada exige cliente 18.1+). Decisão 11 B (30/10): abaixo do 18.1 a sessão segue sem `call_timeout`, com WARNING. Testado no 3067 com o cliente 12.2 (conexão, `SELECT` e pool com `ping_interval`); o `/opt/oracle/client_11` não tem `lib/` e não foi testado. O `/opt/oracle/19c` é só o instalador do cliente 32 bits; o Instant Client 19 de 64 bits exige glibc 2.14 |
| `PATH` do cron | O `python3` dos scripts é o do Sparta (`/portaloptrib/TESHUVA/sparta/python3.8/bin`), fora do `PATH` curto do cron, e `python` é o 2.6 de `/usr/bin`. O passo 14 grava o `PATH` com a pasta do `PYTHON` na frente. Sem `/usr/bin/python3`, o `#!/usr/bin/env python3` dos utilitários do seed falhava (`env: python3: No such file`), porque o filho rodava com `PATH=/usr/bin:/bin`: a homologação de 30/10 achou isso em 11 verificações. Decisão 13 A: o `PATH` do filho ganha, no fim, a pasta do Python do agente |
| `python` e `python3` | Pelo passo 3.2: `python -> /usr/bin/python (Python 2.6.6)`, `python3 -> /portaloptrib/TESHUVA/sparta/python3.8/bin/python3 (Python 3.8.5)`. Cadastre os scripts Python como `python3`; o agente avisa na subida (`WARNING ... o interpretador "python" do cadastro e o Python 2.6.6`) |
| Acentos do seed | Os textos do seed apareciam como `GestÃ£o` na tela e no banco: o `01` era UTF-8 e o `sqlplus` da conta lê com `NLS_LANG=AMERICAN_AMERICA.WE8MSWIN1252`, gravando cada byte do UTF-8 como um caractere no banco `WE8ISO8859P15`. O que é digitado na tela fica certo. Decisão 16 A: o SQL gerado é só ASCII (`UNISTR`); ensaiado com o mesmo `NLS_LANG` num prefixo temporário (12 textos com acento certos) |
| `health.txt` | Com `2>&1` no cron, os avisos da sondagem do driver e do cliente 12.2 viravam a primeira linha do `health.txt`, no lugar do `SSS OK`. O passo 14 grava os avisos em `health.err` |
| Umask da conta | `002` (os arquivos transferidos chegaram `664`): o passo 7 usa `umask 027` |
| Locale | Sem `C.UTF-8` no `locale -a` (padrão do CentOS 6); obrigatório o uso explícito de `en_US.utf8` (`LC_ALL="en_US.utf8"`, `LANG="en_US.utf8"`, `SSS_LOCALE="en_US.utf8"` em `instance/env.sh`), mantendo ponto decimal e mensagens do sistema em inglês nos scripts. A sessão SSH mostra `Cannot set LC_CTYPE to default locale`: o locale da estação não existe no servidor, sem efeito no SSS, que exporta o seu |
| SSS antigo | `web2py.py` na porta 8000 desde 17/10, pasta `/home/mastersafgf/sss/web2py` (anterior ao CR-021); `crontab` sem SSS |

### A.3 Decisões desta implantação

| # | Decisão |
|---|---|
| 1 A | Segue o sistema atual, não o pedido original (tabela A.4) |
| 2 B | Hosts reais no documento, sem senha |
| 3 A | O DEV usa o DSN direto do GFPR (o `localhost:2424` do pedido é um túnel da máquina de desenvolvimento) |
| 4 B, 5 A | Prefixos novos, `s3dev_` e `s3prd_`, independentes do `tbsss_` e do `ssdev_` (histórico: substituída pela decisão 18) |
| — | Transferência manual pela equipe; pacote dos arquivos locais (sem git); acesso web por túnel SSH em duas pernas via bastion Clone 7 (`10.238.10.109` → `10.129.164.55`); `driver_mode = cx_oracle` fixado em `instance/common.ini`; variáveis de runtime isoladas em `instance/env.sh` (`chmod 600`) |
| 15 (risco aceito) | Os três usuários do seed (`admin`, `op.prod`, `consulta`) ficam na senha inicial do DEPLOYMENT §5.3 no DEV e no PROD, por decisão do responsável (30/10). A senha está num documento público; o que reduz o risco é o web atender só em `127.0.0.1` do servidor (acesso só pela conta do servidor ou por túnel pelo bastion). Uma homologação no DEV troca a senha do `admin` no CT-01 (passo 13); depois dela, o `admin` volta à senha inicial pela tela |
| 16 A | SQL gerado só em ASCII, com os literais acentuados em `UNISTR` (30/10), para valer com qualquer `NLS_LANG` e conjunto de caracteres, em qualquer servidor |
| 17 B | Os textos com mojibake do seed (6 linhas de `features` em cada esquema) saem refazendo os esquemas `s3dev_` e `s3prd_` com o SSS parado (passo 15.2), não por `MERGE` no lugar. Os dados de homologação e de teste se perdem, e os usuários do seed voltam à senha inicial (decisão 15). Executada em 30/10 com o pacote `2610301342` (base `c0c2bfd`): DEV às 13:56 e PROD às 13:59, `02`/`01`/`99` sem erro, os dois no ar com `SSS OK` e `healthy_agents=5`, `features` sem mojibake |
| 18 (06/11/2026) | Prefixo fixo (`a75e3c1`): **uma instalação por tipo no owner `openrisow` do GFPR**. O 3067 é o DEV (`tbsdev_`) e o PROD (`tbsprd_`); as instalações locais, que usavam o mesmo owner, deixam de subir contra o GFPR. `s3dev_`, `s3prd_`, `tbsss_` e `ssdev_` ficam intactos como aposentados (`SSS_OUTROS_PREFIXOS`); a migração é a do passo 15.3, e a remoção deles, o passo 15.3.1, à parte |
| 7 A | SSS antigo (web2py, porta 8000, `/home/mastersafgf/sss/web2py`): parado no passo 6, sem apagar nada; a pasta `~/sss` fica como histórico |

### A.4 Diferenças em relação ao pedido original

| Pedido | Como é hoje |
|---|---|
| web2py | Não existe mais: o web é o servidor próprio do SSS (`scripts/run_web.py`, CR-021) |
| `scripts/empacotar.py` | `make package-local` (ou `tools/package.py`), na máquina de origem (passo 4.2) |
| `/etc/sss/secrets.cfg` | O SSS lê `<RAIZ>/instance/secrets.cfg` (CR-032), `0600`, dono a conta do SSS (um `instance/<nome>/secrets.cfg` antigo ainda vale, com aviso); o 3067 também não tem `sudo` |
| `sss_env = DEV/PROD` | Retirada no CR-032 (só gera aviso). O ambiente vem do nome da pasta `DEV` ou `PROD` acima da raiz |
| DSN do DEV `localhost:2424` | Túnel SSH da máquina de desenvolvimento para `10.129.177.188:1521`; no servidor, o endereço direto |
| `base_script_dir` | `[storage] script_base_dir` (CR-040, D-C6a; antes `[agent] script_base_dir`); o padrão é `<RAIZ>/scripts_ambiente/` (passo 10) |
| `agent_id` e `ambientes_atendidos` | O `agent_id` é o `[app] name`; os ambientes ficam no banco (`tbsss_agent_envs`, tela Agentes por Ambiente; Etapa 2) |
| `sondar_driver` | `scripts/probe_driver.py` e `scripts/check_env.py --name` (passos 3 e 11) |
| `scp`/`rsync` com `ProxyJump` | Transferência manual pela equipe: o passo 5 lista os arquivos e confere os `sha256` |
