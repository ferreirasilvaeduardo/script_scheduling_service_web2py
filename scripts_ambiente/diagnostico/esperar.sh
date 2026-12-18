#!/bin/sh
# Diagnostico SSS (CR-042, CT-41): fica rodando para o caso cancelar o passo em andamento de um grupo.
# O cancelamento encerra o processo pelo agente; sem ele, termina sozinho depois de 300 s.
echo "esperando o cancelamento (ate 300 s)"
sleep 300
echo "fim sem cancelamento"
