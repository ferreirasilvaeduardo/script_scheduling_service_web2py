# Valores de uma implantação do SSS (DEPLOYMENT-SERVER, Apêndice A). SEM SENHAS.
SSS_SERVIDOR=brtlvlty3067sl
SSS_CONTA=mastersafgf
SSS_BASE=/portaloptrib/TESHUVA/SSS
SSS_TIPOS="DEV PROD"
SSS_DB_USER=openrisow
SSS_OWNER=openrisow
SSS_DSN_DEV='(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST=10.129.177.188)(PORT=1521))(CONNECT_DATA=(SID=GFPR)))'
SSS_DSN_PROD='(DESCRIPTION=(ADDRESS=(PROTOCOL=TCP)(HOST=10.129.177.188)(PORT=1521))(CONNECT_DATA=(SID=GFPR)))'
SSS_OUTROS_PREFIXOS="s3dev_ s3prd_ tbsss_ ssdev_"     # aposentados (passo 15.3.1)
SSS_PORTA_DEV=18000
SSS_PORTA_PROD=18001
SSS_WEB=web0001
SSS_AGENTES="agente0001 agente0002"                  # só os códigos (Etapa 2); vínculo na tela Agentes por Ambiente:
                                                     # agente0001 -> GFPREPROD; agente0002 -> CLONE1 CLONE2 CLONE6 CLONE7
SSS_AMBIENTES="CLONE1 CLONE2 CLONE6 CLONE7 GFPREPROD"  # só para os blocos [environment:] do secrets.cfg
SSS_TZ=America/Sao_Paulo
PYTHON=/portaloptrib/TESHUVA/sparta/python3.8/bin/python3
ORACLE_HOME=/opt/oracle/product/12c/client
SSS_IC_DIR=/opt/oracle/product/12c/client/lib
SSS_DRIVER_MODE=cx_oracle
SSS_LOCALE=en_US.utf8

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
