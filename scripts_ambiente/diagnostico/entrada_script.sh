#!/bin/sh
# Diagnostico SSS (Entradas de Scripts): valida SSS_SCRIPT_INPUT_DIR via sss_context.env.
set -e

if [ -n "${SSS_CONTEXT_FILE:-}" ] && [ -f "$SSS_CONTEXT_FILE" ]; then
    set -a
    . "$SSS_CONTEXT_FILE"
    set +a
fi

if [ -z "${SSS_SCRIPT_INPUT_DIR:-}" ]; then
    echo "ERRO: SSS_SCRIPT_INPUT_DIR nao definida em sss_context.env" >&2
    exit 1
fi
if [ -n "${SSS_INPUT_DIR:-}" ]; then
    echo "ERRO: nome legado SSS_INPUT_DIR nao deve existir" >&2
    exit 2
fi
if [ ! -d "$SSS_SCRIPT_INPUT_DIR" ]; then
    echo "ERRO: SSS_SCRIPT_INPUT_DIR nao existe: $SSS_SCRIPT_INPUT_DIR" >&2
    exit 3
fi

echo "Ticket: ${SSS_TICKET_ID:-?} | Script: #${SSS_SCRIPT_ID:-?} (${SSS_SCRIPT_NAME:-?})"
echo "SSS_SCRIPT_INPUT_DIR=$SSS_SCRIPT_INPUT_DIR"
echo "LEGADO_SSS_INPUT_DIR=ausente"
ls -la "$SSS_SCRIPT_INPUT_DIR"
if [ -f "$SSS_SCRIPT_INPUT_DIR/entrada_agente.txt" ]; then
    echo "CONTEUDO_ENTRADA=$(cat "$SSS_SCRIPT_INPUT_DIR/entrada_agente.txt")"
fi
