#!/bin/sh
# Diagnostico SSS (homologação H4, CT-43): mostra no log os argumentos recebidos e os parâmetros sigilosos
# entregues no ambiente (SSS_PARAM_<CÓDIGO>). O agente mascara o valor sigiloso no log como ****.
# Não grava nada na pasta de saída: o ticket fica sem saída.
echo "argumentos=$*"
env | grep '^SSS_PARAM_' | sort
exit 0
