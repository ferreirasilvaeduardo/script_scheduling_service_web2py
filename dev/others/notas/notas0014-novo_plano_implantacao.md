Analyzed sss-install.sh:L1-294

Perfeito! Como os esquemas DEV (`tbsdev_`) e PROD (`tbsprd_`) já foram recriados no Oracle e as pastas antigas já foram apagadas, você pode fazer toda a instalação limpa usando o [`sss-install.sh`](file:///portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/bin/sss-install.sh) que já foi junto no pacote (ele já gera `instance/common.ini` com `output_base_dir = var/outputs` e `output_retention_days = 730` da Fase 3).

### 1. Conferir se não restou processo antigo no ar e instalar DEV + PROD
```bash
ps -ef | grep -E 'run_web\.py|run_scheduler\.py' | grep -v grep

cd /portaloptrib/TESHUVA/SSS/sss_pacotes/pacote_local_20261214_101526
bash ./sss-install.sh
```
*(Se preferir apontar `output_base_dir` para um ponto de montagem compartilhado específico fora de `var/outputs`, ajuste `output_base_dir` em `instance/common.ini` — ou sobrescreva no `config.ini` da instância `web*`/`agente*` desejada.)*

### 2. Preencher as senhas em `instance/secrets.cfg` (DEV e PROD)
```bash
vi /portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/instance/secrets.cfg
vi /portaloptrib/TESHUVA/SSS/PROD/script_scheduling_service/instance/secrets.cfg

grep -c CHANGE_ME /portaloptrib/TESHUVA/SSS/{DEV,PROD}/script_scheduling_service/instance/secrets.cfg
stat -c '%a %U %n' /portaloptrib/TESHUVA/SSS/{DEV,PROD}/script_scheduling_service/instance/secrets.cfg
```
*(Esperado: `0` nos dois `grep` e `600 mastersafgf` nos dois `stat`.)*

### 3. Validar pré-requisitos (`check_env.py`), subir serviços e atualizar `crontab`
```bash
PKG=/portaloptrib/TESHUVA/SSS/sss_pacotes/pacote_local_20261214_101526
. "$PKG/sss_vars.sh"

for t in $SSS_TIPOS; do
  sss_tipo "$t" && cd "$R" && . instance/env.sh
  echo "========== $T: check_env =========="
  "$PYTHON" scripts/check_env.py --name web0001; echo "web rc=$?"
  "$PYTHON" scripts/check_env.py --name agente0001; echo "agente rc=$?"
done
```

Com `rc=0` nos quatro checks, suba os dois ambientes e renove o `crontab`:
```bash
PKG=/portaloptrib/TESHUVA/SSS/sss_pacotes/pacote_local_20261214_101526
. "$PKG/sss_vars.sh"

for t in $SSS_TIPOS; do
  sss_tipo "$t" && cd "$R" && . instance/env.sh
  echo "========== Subindo $T =========="
  bin/sss-ctl.sh start
  sleep 8
  bin/sss-ctl.sh status
  "$PYTHON" scripts/health.py --name "$SSS_AGENTE_HEALTH"; echo "health rc=$?"
  bin/sss-ctl.sh cron remove
  bin/sss-ctl.sh cron install
done

curl -sS -o /dev/null -w "DEV  18000 -> HTTP %{http_code}\n" http://127.0.0.1:18000/script_scheduling_service/default/login
curl -sS -o /dev/null -w "PROD 18001 -> HTTP %{http_code}\n" http://127.0.0.1:18001/script_scheduling_service/default/login
crontab -l
```

*(Opcional: para validar também o banco recriado com `99_validate`, rode `@docs/sql/99_validate_deploy_openrisow_tbsdev.sql` e `@docs/sql/99_validate_deploy_openrisow_tbsprd.sql` no `sqlplus` confirmando **18 tabelas** e **0 falhas**.)*