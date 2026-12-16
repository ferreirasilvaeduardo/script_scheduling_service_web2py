Achamos exatamente o que aconteceu:

Quando você apagou `DEV` e `PROD` antes, a pasta `scripts_ambiente/utilitarios/` estava com permissão `0555` (somente leitura — proteção contra alteração acidental), então o `rm -rf` não conseguiu removê-la e deixou `script_scheduling_service/` ainda existindo. Com isso:
- o `mv sss-*/ script_scheduling_service` acabou jogando `sss-1.0.0-dev/` **para dentro** de `script_scheduling_service/sss-1.0.0-dev/` (por isso faltou `SHA256SUMS` na raiz);
- e o `utilitarios.tar.gz` deu `File exists` / `Permission denied` em cima da `utilitarios/` antiga em `0555`.

### Como corrigir em 1 passo (limpar de verdade e extrair limpo)

Execute este bloco no `3067` (ele libera escrita com `chmod -R u+w`, limpa `DEV` e `PROD` de verdade e extrai tudo certinho):

```bash
PKG=/portaloptrib/TESHUVA/SSS/sss_pacotes/pacote_local_20261210_135937
. "$PKG/sss_vars.sh"
umask 027

# 1) Liberar modo 0555 e remover DEV e PROD completamente
for t in $SSS_TIPOS; do
  sss_tipo $t
  if [ -e "$R" ]; then
    chmod -R u+w "$R"
    rm -rf "$R"
  fi
done

# 2) Extrair limpo em DEV e PROD
for t in $SSS_TIPOS; do
  sss_tipo $t
  mkdir -p "$(dirname "$R")" && cd "$(dirname "$R")"
  rm -rf sss-*/
  tar -xzf "$PKG"/sss-*.tar.gz
  mv sss-*/ script_scheduling_service
  chmod 0750 script_scheduling_service
  cd "$R"
  sha256sum -c --quiet SHA256SUMS && echo "=== $T: SHA256SUMS OK ==="
  tar -xzf "$PKG/utilitarios.tar.gz" -C .
  find scripts_ambiente/utilitarios -type d -exec chmod 0555 {} +
  find scripts_ambiente/utilitarios -type f -exec chmod 0444 {} +
  find scripts_ambiente/utilitarios -type f \( -name '*.py' -o -name '*.sh' \) -exec chmod 0555 {} +
  mkdir -p -m 0750 var/shared/carga_fiscal
  ls -la "$R"
done
```

Esperado para `DEV` e `PROD`: `=== DEV: SHA256SUMS OK ===` e `=== PROD: SHA256SUMS OK ===`, com `bin`, `docs`, `instance`, `scripts`, `scripts_ambiente`, `src`, `var`, `AGENTS.md`, `README.md` e `SHA256SUMS` direto na raiz (sem nenhuma pasta `sss-1.0.0-dev/` dentro). Depois disso, siga para o passo 2 (`instance/`) que passei antes.

========================================




Combinado! Vamos um passo por vez.

### Passo 1 — Criar a configuração (`instance/`) em `DEV` e `PROD`

Execute no terminal do `3067`:

```bash
PKG=/portaloptrib/TESHUVA/SSS/sss_pacotes/pacote_local_20261210_135937
. "$PKG/sss_vars.sh"
umask 027

for t in $SSS_TIPOS; do
  sss_tipo $t && cd "$R"

  cat > instance/common.ini <<EOF
[oracle]
user = $SSS_DB_USER
dsn = $DSN
owner = $SSS_OWNER
driver_mode = $SSS_DRIVER_MODE

[storage]
work_dir_retention_days = 365
shared_base_dir = var/shared
upload_max_size_mb = 15360
EOF
  chmod 0640 instance/common.ini

  cat > instance/env.sh <<'EOF'
export PYTHON="/portaloptrib/TESHUVA/sparta/python3.8/bin/python3"
export ORACLE_HOME="/opt/oracle/product/12c/client"
export SSS_IC_DIR="/opt/oracle/product/12c/client/lib"
export LD_LIBRARY_PATH="/opt/oracle/product/12c/client/lib:$LD_LIBRARY_PATH"
export SSS_LOCALE="en_US.utf8"
export LC_ALL="en_US.utf8"
export LANG="en_US.utf8"
EOF
  chmod 0600 instance/env.sh

  ( umask 077
    { printf '[oracle]\npassword = CHANGE_ME\n\n[web]\ncookie_key = %s\n' \
        "$("$PYTHON" -c 'import secrets; print(secrets.token_urlsafe(48))')"
      for e in $SSS_AMBIENTES; do
        printf '\n[environment:%s]\nuser = CHANGE_ME\npassword = CHANGE_ME\n' "$e"
      done
    } > instance/secrets.cfg )

  mkdir -p -m 0750 "instance/$SSS_WEB"
  cat > "instance/$SSS_WEB/config.ini" <<EOF
[app]
name = $SSS_WEB

[web]
allowed_origins = http://127.0.0.1:$PORT
EOF
  chmod 0640 "instance/$SSS_WEB/config.ini"

  for a in $SSS_AGENTES; do
    name=${a%%:*}; env=${a#*:}
    mkdir -p -m 0750 "instance/$name"
    cat > "instance/$name/config.ini" <<EOF
[app]
name = $name

[agent]
environments = $env
max_parallel_jobs = $SSS_MAX_PARALLEL
env_passthrough = ORACLE_HOME,TNS_ADMIN,NLS_LANG,LD_LIBRARY_PATH
EOF
    chmod 0640 "instance/$name/config.ini"
  done

  echo "=== $T configurado ==="
  ls -la instance/
done
```

Me avise com a saída quando terminar para irmos ao Passo 2 (`secrets.cfg`).


===============================================



Error: API error (attempt 1): request failed: Post "https://daily-cloudcode-pa.googleapis.com/v1internal:streamGenerateContent?alt=sse": read tcp 172.27.58.8:55550->172.217.119.4:443: read: connection reset by peer (Error ID: f59b5f13-b9f8-4c50-8546-175983022960-6158)

Perfeito — `DEV` e `PROD` configurados com todas as permissões corretas (`0600` em `env.sh` e `secrets.cfg`, `0640` em `common.ini`).

### Passo 2 — Preencher as senhas nos dois `secrets.cfg`

Edite os dois arquivos trocando cada `CHANGE_ME` pelas credenciais reais do cofre (não mexa na linha `cookie_key`, que já foi gerada aleatoriamente para cada ambiente):

```bash
vi /portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/instance/secrets.cfg
vi /portaloptrib/TESHUVA/SSS/PROD/script_scheduling_service/instance/secrets.cfg
```

Depois de salvar os dois, rode a conferência (não imprime senhas; deve mostrar `0` nos dois e permissão `600`):

```bash
grep -c CHANGE_ME /portaloptrib/TESHUVA/SSS/{DEV,PROD}/script_scheduling_service/instance/secrets.cfg
stat -c '%a %U %n' /portaloptrib/TESHUVA/SSS/{DEV,PROD}/script_scheduling_service/instance/secrets.cfg
```

Me avise quando der `0` nos dois para irmos ao Passo 3 (`check_env.py`).




========================================================================



Perfeito (`0` `CHANGE_ME` e `600 mastersafgf` nos dois)!

### Passo 3 — Validar pré-requisitos (`check_env.py`) em `DEV` e `PROD`

Execute no terminal do `3067`:

```bash
PKG=/portaloptrib/TESHUVA/SSS/sss_pacotes/pacote_local_20261210_135937
. "$PKG/sss_vars.sh"

for t in $SSS_TIPOS; do
  sss_tipo $t && cd "$R" && . instance/env.sh
  echo "========== $T: web0001 =========="
  "$PYTHON" scripts/check_env.py --name web0001; echo "rc=$?"
  echo "========== $T: agente0001 =========="
  "$PYTHON" scripts/check_env.py --name agente0001; echo "rc=$?"
done
```

Cole a saída aqui para conferirmos antes de subir os serviços no Passo 4.


=============================================================


**4/4 `rc=0`!** Driver `cx_oracle` conectado no Oracle 19c, `en_US.utf8` ativo e apenas os avisos esperados do CentOS 6 / cliente 12.2.

### Passo 4 — Subir todos os serviços (`DEV` e `PROD`) e conferir status

Execute no terminal do `3067`:

```bash
PKG=/portaloptrib/TESHUVA/SSS/sss_pacotes/pacote_local_20261210_135937
. "$PKG/sss_vars.sh"

for t in $SSS_TIPOS; do
  sss_tipo $t && cd "$R" && . instance/env.sh
  echo "========== Subindo $T =========="
  bin/sss-ctl.sh start
  sleep 3
  bin/sss-ctl.sh status
  "$PYTHON" scripts/health.py --name "$SSS_AGENTE_HEALTH"; echo "health rc=$?"
done
```

Cole a saída aqui para conferirmos os 12 processos (`web0001` + `agente0001..0005` em DEV e PROD) antes de irmos para o Passo 5 (`crontab` + validação no navegador).



===============================================================


**Todos os 12 processos estão no ar e saudáveis!**
- **DEV:** `web0001` + `agente0001..0005` no ar · `SSS OK - 0 problemas | healthy_agents=5` (`rc=0`)
- **PROD:** `web0001` + `agente0001..0005` no ar · `SSS OK - 0 problemas | healthy_agents=5` (`rc=0`) *(o `CRITICAL` das 14:55:02 foi só a corrida do cron no segundo em que os últimos 2 agentes ainda estavam subindo; logo em seguida o `health.py` já confirmou `healthy_agents=5`)*

---

### Passo 5 — Conferir `crontab` e resposta HTTP local (portas 18000 e 18001)

Execute no terminal do `3067`:

```bash
echo "=== CRONTAB ATUAL ==="
crontab -l

echo "=== HTTP LOCAL (DEV :18000 e PROD :18001) ==="
curl -sS -o /dev/null -w "DEV  18000 -> HTTP %{http_code}\n" http://127.0.0.1:18000/script_scheduling_service/default/login
curl -sS -o /dev/null -w "PROD 18001 -> HTTP %{http_code}\n" http://127.0.0.1:18001/script_scheduling_service/default/login
```

Cole a saída aqui para conferirmos se o `crontab` está alinhado (com `en_US.utf8` e caminhos corretos) e se os dois web respondem `HTTP 200`.





==========================================================================



Os dois portais web estão respondendo **`HTTP 200`** (`DEV :18000` e `PROD :18001`)!

E que bom que conferimos o `crontab`: os blocos antigos (de `07/12`) estão **sem `SSS_IC_DIR`, `LD_LIBRARY_PATH`, `SSS_TZ` e `SSS_LOCALE=en_US.utf8`** — se o servidor reiniciar, o cron pode subir sem o cliente Oracle 12c ou sem o locale `en_US.utf8`.

### Passo 6 — Atualizar os dois blocos do `crontab` (sem derrubar nada)

Execute no terminal do `3067`:

```bash
PKG=/portaloptrib/TESHUVA/SSS/sss_pacotes/pacote_local_20261210_135937
. "$PKG/sss_vars.sh"

for t in $SSS_TIPOS; do
  sss_tipo $t && cd "$R" && . instance/env.sh
  bin/sss-ctl.sh cron remove
  bin/sss-ctl.sh cron install
done

crontab -l
```

Cole o resultado do `crontab -l` aqui para conferirmos antes de irmos para o passo final (validação no navegador: login, troca de senha inicial, cadastro de Diretório de Upload e tela Upload).


