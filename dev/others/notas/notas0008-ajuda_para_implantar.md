Preciso realizar a implantação/atualização do código do SSS no servidor de PRODUÇÃO em ambiente isolado (air-gapped, sem acesso à internet e sem Git no servidor de destino).

Considerando as regras normativas de DEPLOYMENT.md, AGENTS.md §1, §3.2 e PROJECT_CONTEXT.md:
1. Explique como gerar o pacote oficial e reprodutível na máquina local de desenvolvimento utilizando as ferramentas nativas do projeto (`make package` ou `tools/package.py`), detalhando os arquivos resultantes gerados (como `sss-<versao>.tar.gz`, `utilitarios.tar.gz` e `SHA256SUMS`).
2. Indique o procedimento seguro de transporte para o servidor de produção (via SCP/SFTP ou Bastion SSH).
3. Forneça o passo a passo exato dos comandos que devo executar no servidor de destino como a conta do processo (sem root):
   - Conferência de integridade (`sha256sum`).
   - Parada controlada dos processos via `bin/sss-ctl.sh stop` ou `bin/sss-stop.sh`.
   - Aplicação da atualização utilizando `bin/sss-update.sh` garantindo a preservação intocada de `instance/`, `var/` e `scripts_ambiente/`.
   - Inicialização e checagem de saúde com `bin/sss-ctl.sh start`, conferindo logs e `health.py`.
   - Procedimento de rollback imediato pelo pacote de retorno gerado em `var/update/` caso algo falhe.

Apresente o roteiro em formato de checklist executável, com os comandos exatos de terminal Unix/Linux.




Analyzed DEPLOYMENT.md:L60-160
Analyzed sss-update.sh:L1-130
Ran list section headings of DEPLOYMENT.md and DEPLOYMENT-SERVER.md
Analyzed DEPLOYMENT.md:L748-825
Analyzed DEPLOYMENT.md:L501-535
Analyzed DEPLOYMENT-SERVER.md:L235-265
Analyzed DEPLOYMENT-SERVER.md:L572-615

Roteiro executável de implantação/atualização do SSS em **PRODUÇÃO** em ambiente isolado (*air-gapped*, sem acesso à internet e sem Git no servidor de destino), baseado estritamente em [docs/DEPLOYMENT.md](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/docs/DEPLOYMENT.md) (§3, §10, §11, §13, §18), [docs/DEPLOYMENT-SERVER.md](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/docs/DEPLOYMENT-SERVER.md) (§4.2, §5, §15.1), [bin/sss-update.sh](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/bin/sss-update.sh) e [Makefile](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/Makefile).

> **Premissa obrigatória:** execute todos os comandos no servidor de destino com a **conta dona do processo do SSS** (nunca `root`). Os launchers e o `sss-update.sh` recusam `root` (código `1`).

---

## Fase 1 — Geração do Pacote Oficial e Reprodutível (Máquina Local de Desenvolvimento)

O empacotamento exige uma cópia limpa do `HEAD` (`git archive`), porque [tools/package.py](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/tools/package.py) recusa árvores com `__pycache__`, `*.pyc`, `instance/secrets.cfg`, senhas/chaves fora do placeholder `CHANGE_ME`, links simbólicos, código de DEV (`dev/`, `controllers/dev.py`), FAKE (`persistence/fake/`) ou testes (`tests/`).

### Checklist — Origem (WSL / Linux de desenvolvimento)

- [ ] **1.1 Confirmar que todas as alterações estão commitadas e os portões passaram:**
  ```bash
  cd /portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service
  git status --short -- . ':!LEIA-ME.TXT'
  make check-all && make test-architecture && make test-unit
  ```
- [ ] **1.2 Gerar o pacote oficial a partir do commit `HEAD` (recomendado — via `Makefile`):**
  ```bash
  # Opcional: defina SSS_VARS se o sss_vars.sh estiver fora de ~/sss_pacote/sss_vars.sh
  # export SSS_VARS=/caminho/para/sss_vars.sh
  make package
  ```
  *Alternativa manual equivalente (sem `make`, apenas biblioteca padrão + `git`):*
  ```bash
  BUILD_ID="$(git rev-parse --short=7 HEAD)"
  DEST="./.bkp/pacote_$(date +%Y%m%d_%H%M%S)"
  TMP="$(mktemp -d)"
  trap 'rm -rf "$TMP"' EXIT
  git archive HEAD | tar -x -C "$TMP"
  rm -rf "$TMP/docs/homologation"
  mkdir -p "$DEST"
  python3 "$TMP/tools/package.py" --source "$TMP" --out-dir "$DEST" --build "$BUILD_ID"
  tar -czf "$DEST/utilitarios.tar.gz" --exclude=__pycache__ --exclude='*.pyc' -C "$TMP" scripts_ambiente/utilitarios
  (cd "$DEST" && sha256sum utilitarios.tar.gz >> SHA256SUMS && sha256sum -c --quiet SHA256SUMS)
  ```
- [ ] **1.3 Inspecionar a pasta gerada e o conteúdo do tar:**
  ```bash
  PKG="$(ls -dt ./.bkp/pacote_* | head -n 1)"
  ls -la "$PKG"
  (cd "$PKG" && sha256sum -c SHA256SUMS)
  make list-deploy | head -n 40
  ```

#### Arquivos gerados em `.bkp/pacote_<AAAAMMDD_HHMMSS>/`

| Arquivo | Levar ao servidor? | Finalidade |
|---|---|---|
| `sss-<versao>.tar.gz` | **Sim** | Código reprodutível da aplicação (`bin/`, `docs/`, `scripts/`, `src/`, `AGENTS.md`, `README.md`, `instance/exemplos/`, `src/sss/BUILD` com o commit curto e `SHA256SUMS` interno). Não contém `instance/<nome>/`, `var/`, `scripts_ambiente/`, `dev/`, `fake/` nem `docs/homologation/`. |
| `utilitarios.tar.gz` | **Sim** (se novos/alterados) | Scripts utilitários versionados sob `scripts_ambiente/utilitarios/` (sem caches). |
| `sss_vars.sh` | **Sim** (se presente) | Variáveis operacionais da implantação (sem senhas, modo `0600`). |
| `SHA256SUMS` | **Sim** | Hashes SHA-256 dos artefatos acima para validação de integridade no destino. |
| `COMMIT` | Não (controle local) | Hash completo do commit empacotado (fica na máquina de origem). |

---

## Fase 2 — Transporte Seguro para o Servidor de Produção (Air-Gapped)

Nunca deposite o pacote em diretórios públicos/compartilhados de servidores intermediários. Use `scp`/`sftp` diretamente para `~/sss_pacote` da conta do processo (com `ProxyJump` se passar por Bastion SSH).

- [ ] **2.1 Criar a pasta de recebimento no servidor de destino (modo `0700`):**
  ```bash
  # Direto:
  ssh <CONTA_SSS>@<SERVIDOR_PROD> 'mkdir -m 0700 -p ~/sss_pacote'
  # Ou via Bastion SSH:
  ssh -J <USER_BASTION>@<BASTION> <CONTA_SSS>@<SERVIDOR_PROD> 'mkdir -m 0700 -p ~/sss_pacote'
  ```
- [ ] **2.2 Transferir os artefatos (preservando permissões):**
  ```bash
  PKG="$(ls -dt ./.bkp/pacote_* | head -n 1)"

  # Opção A — SCP direto:
  scp -p "$PKG"/sss-*.tar.gz "$PKG"/utilitarios.tar.gz "$PKG"/SHA256SUMS \
      "$PKG"/sss_vars.sh <CONTA_SSS>@<SERVIDOR_PROD>:~/sss_pacote/

  # Opção B — SCP via Bastion SSH (sem gravar cópia em disco no bastion):
  scp -p -J <USER_BASTION>@<BASTION> \
      "$PKG"/sss-*.tar.gz "$PKG"/utilitarios.tar.gz "$PKG"/SHA256SUMS \
      "$PKG"/sss_vars.sh <CONTA_SSS>@<SERVIDOR_PROD>:~/sss_pacote/
  ```
  *(Se o transporte ocorrer por SFTP ou mídia/repositório intermediário da infraestrutura, remova a cópia intermediária logo após confirmar o `sha256sum` no destino.)*

---

## Fase 3 — Atualização no Servidor de Produção (Sem `root`)

Todos os comandos abaixo rodam na sessão SSH do servidor de **PRODUÇÃO**, logado como a conta dona do SSS (`<CONTA_SSS>`).

### 3.1 Conferência de conta, integridade e ambiente

- [ ] **Verificar que não é `root`, validar `SHA256SUMS` e carregar variáveis:**
  ```bash
  [ "$(id -u)" -ne 0 ] && echo "OK: conta $(whoami)" || echo "ERRO: nao rode como root!"
  cd ~/sss_pacote
  sha256sum -c SHA256SUMS
  # Esperado: "OK" para cada arquivo listado. Se qualquer linha der FAILED, PARE e retransfira.

  # Carregar variáveis da implantação (se utilizar sss_vars.sh):
  chmod 0600 ~/sss_pacote/sss_vars.sh 2>/dev/null || true
  . ~/sss_pacote/sss_vars.sh
  ```
- [ ] **Posicionar-se na raiz de PRODUÇÃO:**
  ```bash
  # Se usar sss_vars.sh:
  sss_tipo PROD && cd "$R"
  # Ou diretamente pelo caminho padrão (CR-028):
  export R="/portaloptrib/TESHUVA/SSS/PROD/script_scheduling_service"
  cd "$R"
  pwd -P
  ```
- [ ] **Verificar status atual dos processos antes da janela:**
  ```bash
  bin/sss-ctl.sh status
  ```

### 3.2 Parada controlada dos processos

- [ ] **Parar web e todos os agentes desta raiz (pausa no keepalive para o `cron` não subir durante a atualização):**
  ```bash
  # Método padrão (pausa keepalive, cria .stop nos agentes, envia SIGTERM ao web e aguarda até SSS_STOP_WAIT_S=45s):
  bin/sss-ctl.sh stop
  echo "codigo=$?"
  # Esperado: todos "parado" e codigo=0
  ```
  *Alternativa manual (caso a raiz seja anterior a 30/10/2026 e ainda não possua `bin/sss-ctl.sh`):*
  ```bash
  # 1. Pausar cada processo no keepalive (impede o cron de subir):
  for p in web0001 agente0001 agente0002 agente0003 agente0004 agente0005; do
      [ -d "instance/$p" ] && bin/sss-keepalive.sh --pause "$p"
  done
  # 2. Parada controlada dos agentes via arquivo .stop (0600):
  for a in agente0001 agente0002 agente0003 agente0004 agente0005; do
      [ -d "instance/$a" ] && bin/sss-stop.sh "$a"
  done
  # 3. Parada do web via SIGTERM (somente o processo cujo cwd é esta raiz):
  for pid in $(pgrep -f "scripts/run_web.py" || true); do
      [ "$(readlink "/proc/$pid/cwd" 2>/dev/null)" = "$(pwd -P)" ] && kill -TERM "$pid"
  done
  # 4. Aguardar encerramento de todos os processos da raiz.
  ```
- [ ] **Confirmar que nenhum processo do SSS está rodando nesta raiz:**
  ```bash
  bin/sss-ctl.sh status
  ```
  *(Se a raiz for compartilhada por vários servidores, pare o SSS em **todos** os servidores antes do passo 3.3.)*

### 3.3 Aplicação da atualização no lugar (`bin/sss-update.sh`)

O [bin/sss-update.sh](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/bin/sss-update.sh) valida o `SHA256SUMS` externo e interno, confirma ausência de processos rodando na raiz, cria automaticamente um **pacote de retorno** em `var/update/<data>/sss-retorno-<data>.tar.gz` e substitui **exclusivamente** `bin/`, `docs/`, `scripts/`, `src/`, `AGENTS.md`, `README.md`, `SHA256SUMS` e `instance/exemplos/` — preservando intocados `instance/<nome>/`, `instance/common.ini`, `instance/secrets.cfg`, `var/` e `scripts_ambiente/`.

- [ ] **Executar `bin/sss-update.sh` apontando para o pacote em `~/sss_pacote`:**
  ```bash
  cd "$R"
  bin/sss-update.sh ~/sss_pacote/sss-*.tar.gz
  echo "codigo=$?"
  ```
  *Códigos de saída esperados:*
  * `0`: atualização concluída com sucesso. **Anote a última linha impressa**, que contém o comando exato de rollback:
    `.../bin/sss-update.sh .../var/update/<AAAAMMDD_HHMMSS>/sss-retorno-<AAAAMMDD_HHMMSS>.tar.gz`
  * `1`: executado como `root` (nada mudou).
  * `2`: pacote/hash inválido ou sem permissão em `var/update/` (nada mudou).
  * `3`: ainda há processo do SSS em execução nesta raiz (nada mudou; volte ao passo 3.2).
  * `4`: falha no meio da troca (código anterior preservado em `.update-<data>/anterior/`; execute o rollback do passo 3.5).

- [ ] **Validar integridade de todos os arquivos extraídos na raiz:**
  ```bash
  cd "$R"
  sha256sum -c --quiet SHA256SUMS && echo "PROD: conteudo confere"
  cat src/sss/BUILD && echo ""
  ```
- [ ] **Comparar configurações preservadas com os modelos novos (somente leitura):**
  ```bash
  diff -u instance/exemplos/common.ini.example instance/common.ini || true
  diff -u instance/exemplos/web0001/config.ini.example instance/web0001/config.ini || true
  diff -u instance/exemplos/agente0001/config.ini.example instance/agente0001/config.ini || true
  ```
- [ ] *(Opcional — somente se houver atualização dos scripts utilitários)* **Atualizar `scripts_ambiente/utilitarios/` preservando o restante de `scripts_ambiente/`:**
  ```bash
  chmod -R u+w scripts_ambiente/utilitarios 2>/dev/null || true
  tar -xzf ~/sss_pacote/utilitarios.tar.gz -C "$R"
  find scripts_ambiente/utilitarios -type d -exec chmod 0555 {} +
  find scripts_ambiente/utilitarios -type f -exec chmod 0444 {} +
  find scripts_ambiente/utilitarios -type f \( -name '*.py' -o -name '*.sh' \) -exec chmod 0555 {} +
  ```
- [ ] **Pré-checagem de configuração e banco antes da subida (`check_env.py` e `run_web.py --check`):**
  ```bash
  "${PYTHON:-python3}" scripts/run_web.py --name web0001 --check
  # Esperado: CONFIG_OK ambiente=PROD (codigo 0)

  "${PYTHON:-python3}" scripts/check_env.py --name agente0001
  # Esperado: sem linhas FALHA (codigo 0)
  ```

### 3.4 Inicialização e Validação Pós-Subida

- [ ] **Subir web e todos os agentes (retira a pausa do keepalive e inicia os processos):**
  ```bash
  cd "$R"
  bin/sss-ctl.sh start
  echo "codigo=$?"
  # Esperado: codigo=0
  ```
- [ ] **Conferir status de todos os processos:**
  ```bash
  bin/sss-ctl.sh status
  ```
- [ ] **Conferir saúde pelo plugin `health.py` (substitua `agente0001` pelo agente de referência se necessário):**
  ```bash
  "${PYTHON:-python3}" scripts/health.py --name agente0001
  echo "codigo_nagios=$?"
  # Esperado: "OK - ..." e codigo_nagios=0
  ```
- [ ] **Validar HTTP local do nó web (ajuste a porta conforme `allowed_origins` do `web0001`, ex.: `18000`):**
  ```bash
  PORTA_WEB=18000
  curl -s -o /dev/null -w "raiz: HTTP %{http_code} -> %{redirect_url}\n" "http://127.0.0.1:${PORTA_WEB}/"
  # Esperado: HTTP 303 -> http://127.0.0.1:18000/script_scheduling_service/

  curl -s -o /dev/null -w "login: HTTP %{http_code}\n" "http://127.0.0.1:${PORTA_WEB}/script_scheduling_service/default/login"
  # Esperado: HTTP 200

  curl -s -D - -o /dev/null "http://127.0.0.1:${PORTA_WEB}/script_scheduling_service/default/login" \
      | grep -icE "content-security|x-frame|x-content|referrer"
  # Esperado: 4
  ```
- [ ] **Inspecionar os logs mais recentes de subida (web e agentes) buscando `CRITICAL`/`ERROR` e confirmando a versão com `+<commit>`:**
  ```bash
  for p in web0001 agente0001 agente0002 agente0003 agente0004 agente0005; do
      [ -d "var/$p/logs/internal/app" ] || continue
      LOG="$(find "var/$p/logs/internal/app" -type f -name '*.log' | sort | tail -n 1)"
      echo "=== $p: $LOG ==="
      tail -n 15 "$LOG"
  done
  ```
- [ ] **Validação funcional na UI:** abrir a tela **Agentes** e confirmar que todos os agentes de PROD aparecem saudáveis com a nova versão (`<base>+<commit>`), sem `CONFIG_DIVERGENTE`, e executar um ticket simples de diagnóstico para confirmar `SUCCESS`.

---

### 3.5 Procedimento de Rollback Imediato (`var/update/`)

Em caso de qualquer anomalia pós-atualização (ou falha código `4` no `sss-update.sh`), o retorno é feito com o **próprio `bin/sss-update.sh`** aplicando o pacote de retorno gerado automaticamente em `var/update/<data>/`:

- [ ] **1. Parar novamente todos os processos da raiz:**
  ```bash
  cd "$R"
  bin/sss-ctl.sh stop
  ```
- [ ] **2. Localizar o pacote de retorno mais recente (ou usar o comando exato impresso no passo 3.3):**
  ```bash
  RETORNO="$(ls -t "$R"/var/update/*/sss-retorno-*.tar.gz | head -n 1)"
  echo "Aplicando retorno: $RETORNO"
  ```
- [ ] **3. Aplicar o pacote de retorno:**
  ```bash
  "$R/bin/sss-update.sh" "$RETORNO"
  echo "codigo=$?"
  # Esperado: codigo=0
  ```
  *(Se o passo 3.3 falhou com código `4` e o próprio `bin/sss-update.sh` foi afetado durante a troca, restaure antes `bin/` a partir de `.update-<data>/anterior/bin` ou do tar `$RETORNO`, e então execute o retorno.)*
- [ ] **4. Validar integridade, subir novamente e conferir saúde:**
  ```bash
  sha256sum -c --quiet SHA256SUMS && echo "Retorno integro"
  bin/sss-ctl.sh start
  bin/sss-ctl.sh status
  "${PYTHON:-python3}" scripts/health.py --name agente0001
  ```
- [ ] **Observação sobre banco de dados:** para atualizações **sem mudança de esquema** (como o commit `2d4da6e`, `SCHEMA_VERSION = 1`), nenhum SQL de rollback é necessário. Caso uma futura versão inclua migração de esquema (`SCHEMA_VERSION >= 2`), o retorno exige também o SQL de retorno ou restauração do backup do banco pelo DBA ([DEPLOYMENT.md](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/docs/DEPLOYMENT.md) §17 e §18.1).

---

```text
==================================================
RELATÓRIO DE EXECUÇÃO
==================================================
1. Arquivos Criados:
   - (nenhum — elaboração de roteiro operacional baseado em docs/DEPLOYMENT.md, docs/DEPLOYMENT-SERVER.md, bin/sss-update.sh e Makefile)

2. Arquivos Alterados:
   - (nenhum)

3. Testes Executados:
   - (nenhum — etapa documental/orientação operacional sem alteração de código)

4. Checklist §8:
   - Todos os itens OK | Itens não aplicáveis: alteração de código, SQL, migrações e execução de testes | Itens violados: nenhum

5. Veredito:
   - PASS

6. Observações / Anomalias:
   - Nenhum conflito encontrado entre DEPLOYMENT.md, DEPLOYMENT-SERVER.md, bin/sss-update.sh, Makefile e AGENTS.md.
   - Ponto de atenção: o diretório `var/update/<data>/` não é limpo automaticamente (CR-030); após validar a versão em PROD, remova manualmente pacotes de retorno antigos conforme DEPLOYMENT.md §12 e §18.1 para preservar espaço em disco.
==================================================
```


Sem problema — o alvo [`package-local`](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/Makefile#L125-L150) do [Makefile](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/Makefile) foi criado exatamente para isso: empacota diretamente a partir da pasta local (via `rsync` + [`tools/package.py`](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/tools/package.py)), **sem depender do Git**, aplicando exatamente as mesmas travas de segurança (recusa `secrets.cfg` real, senhas fora de `CHANGE_ME`, FAKE, código de DEV, testes, bytecode e links simbólicos).

Abaixo estão a **Fase 1** e a **Fase 2** ajustadas para fluxo **100% local e manual com `make package-local`** (a **Fase 3** no servidor de PROD permanece idêntica, adicionando apenas `cat ORIGEM` na conferência inicial):

---

## Fase 1 — Geração do Pacote Local (`make package-local`, sem Git)

- [ ] **1.1 Gerar o pacote a partir dos arquivos locais da raiz:**
  ```bash
  cd /portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service

  # Opcional: se o sss_vars.sh estiver em outro caminho (padrao: ~/sss_pacote/sss_vars.sh)
  # export SSS_VARS=/caminho/para/sss_vars.sh

  make package-local
  ```
  *O que o `make package-local` faz:*
  1. Copia para um diretório temporário apenas os diretórios/arquivos da lista de permissão (`bin`, `docs`, `instance/exemplos`, `scripts`, `src`, `tools`, `AGENTS.md`, `README.md`), excluindo `__pycache__/`, `*.pyc`, `*.pyo`, `.mypy_cache/` e `docs/homologation/`.
  2. Executa `python3 -B tools/package.py --build <AAMMDDHHMM>` (a versão gravada em `src/sss/BUILD` fica `1.0.0-dev+<AAMMDDHHMM>`, sem usar hash de commit).
  3. Empacota `scripts_ambiente/utilitarios` local em `utilitarios.tar.gz`.
  4. Copia `sss_vars.sh` (modo `0600`) se existir em `$SSS_VARS` ou `~/sss_pacote/sss_vars.sh`.
  5. Gera `ORIGEM` (pasta local e data/hora da geração) e valida todos os hashes com `sha256sum -c --quiet SHA256SUMS`.

- [ ] **1.2 Conferir a pasta gerada em `./.bkp/pacote_local_<AAAAMMDD_HHMMSS>/`:**
  ```bash
  PKG="$(ls -dt ./.bkp/pacote_local_* | head -n 1)"
  echo "Pasta do pacote: $PKG"
  ls -la "$PKG"
  (cd "$PKG" && sha256sum -c SHA256SUMS && cat ORIGEM)
  ```

- [ ] **1.3 (Opcional) Inspecionar a lista de arquivos dentro do tar gerado:**
  ```bash
  make list-deploy
  ```

#### Os 5 arquivos gerados em `./.bkp/pacote_local_<data>/`

| Arquivo | Entra no `SHA256SUMS`? | Levar ao servidor? | Finalidade |
|---|---|---|---|
| `sss-<versao>.tar.gz` | Sim | **Sim** | Código da aplicação (`bin/`, `docs/`, `scripts/`, `src/`, `AGENTS.md`, `README.md`, `instance/exemplos/`, `src/sss/BUILD` = `AAMMDDHHMM`, `SHA256SUMS` interno). |
| `utilitarios.tar.gz` | Sim | **Sim** | Scripts locais de `scripts_ambiente/utilitarios/` (sem caches). |
| `sss_vars.sh` | Sim (se gerado) | **Sim** (se existir) | Variáveis da implantação (`0600`, sem senhas). |
| `SHA256SUMS` | — | **Sim** | Hashes SHA-256 dos arquivos acima. |
| `ORIGEM` | Não | **Sim** | Registro da pasta local e data/hora em que o pacote foi montado ([DEPLOYMENT-SERVER.md](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/docs/DEPLOYMENT-SERVER.md) §5). |

---

## Fase 2 — Transporte Manual para o Servidor de Produção

- [ ] **2.1 Levar os 5 arquivos de `$PKG` para `~/sss_pacote` no servidor de destino** (via `scp`/`sftp`, Bastion SSH ou transferência manual pela equipe):
  ```bash
  # Exemplo via SCP (direto ou com -J <user>@<bastion>):
  ssh <CONTA_SSS>@<SERVIDOR_PROD> 'mkdir -m 0700 -p ~/sss_pacote'
  scp -p "$PKG"/sss-*.tar.gz "$PKG"/utilitarios.tar.gz "$PKG"/SHA256SUMS \
      "$PKG"/ORIGEM <CONTA_SSS>@<SERVIDOR_PROD>:~/sss_pacote/
  # Se houver sss_vars.sh em $PKG, leve-o tambem:
  [ -f "$PKG/sss_vars.sh" ] && scp -p "$PKG/sss_vars.sh" <CONTA_SSS>@<SERVIDOR_PROD>:~/sss_pacote/
  ```

---

## Fase 3 — Conferência e Aplicação no Servidor de Produção (Resumo)

Na sessão SSH do servidor de PROD (como `<CONTA_SSS>`, nunca `root`), execute:

```bash
# 1. Conferir integridade e origem do pacote local transferido
cd ~/sss_pacote && ls -l && sha256sum -c SHA256SUMS && cat ORIGEM

# 2. Ir para a raiz de PROD e parar os processos
export R="/portaloptrib/TESHUVA/SSS/PROD/script_scheduling_service"
cd "$R"
bin/sss-ctl.sh stop; echo "stop=$?"

# 3. Aplicar a atualizacao preservando instance/, var/ e scripts_ambiente/
bin/sss-update.sh ~/sss_pacote/sss-*.tar.gz; echo "update=$?"
sha256sum -c --quiet SHA256SUMS && echo "PROD: conteudo confere"

# 4. Pre-checagem, subida e saude
"${PYTHON:-python3}" scripts/run_web.py --name web0001 --check
"${PYTHON:-python3}" scripts/check_env.py --name agente0001
bin/sss-ctl.sh start; echo "start=$?"
bin/sss-ctl.sh status
"${PYTHON:-python3}" scripts/health.py --name agente0001; echo "health=$?"
```

*(Para rollback imediato, execute `bin/sss-ctl.sh stop`, depois `bin/sss-update.sh` apontando para o pacote de retorno impresso em `var/update/<data>/sss-retorno-<data>.tar.gz`, e `bin/sss-ctl.sh start`.)*

Se desejar, posso executar `make package-local` agora mesmo para já deixar o pacote pronto em `./.bkp/pacote_local_<data>/`.

```text
==================================================
RELATÓRIO DE EXECUÇÃO
==================================================
1. Arquivos Criados:
   - (nenhum — ajuste do roteiro operacional para uso de make package-local)

2. Arquivos Alterados:
   - (nenhum)

3. Testes Executados:
   - (nenhum — etapa documental/orientação operacional sem alteração de código)

4. Checklist §8:
   - Todos os itens OK | Itens não aplicáveis: alteração de código, SQL, migrações e execução de testes | Itens violados: nenhum

5. Veredito:
   - PASS

6. Observações / Anomalias:
   - O alvo `make package-local` (Makefile L125-150) não depende do Git para empacotar: usa `rsync` local + `tools/package.py --build AAMMDDHHMM`, mantendo todas as validações de segurança do pacote oficial.
==================================================
```