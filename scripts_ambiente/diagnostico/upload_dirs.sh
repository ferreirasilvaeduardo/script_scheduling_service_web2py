#!/bin/sh
# Diagnostico SSS: valida leitura de SSS_UPLOAD_DIRS_FILE / SSS_UPLOAD_DIRS e SSS_UPLOAD_<CODE>_DIR.
set -e

if [ -n "${SSS_CONTEXT_FILE:-}" ] && [ -f "$SSS_CONTEXT_FILE" ]; then
    set -a
    . "$SSS_CONTEXT_FILE"
    if [ -n "${SSS_UPLOAD_DIRS_FILE:-}" ] && [ -f "$SSS_UPLOAD_DIRS_FILE" ]; then
        . "$SSS_UPLOAD_DIRS_FILE"
        . "$SSS_CONTEXT_FILE"
    fi
    set +a
fi

if [ -z "${SSS_UPLOAD_DIRS:-}" ]; then
    echo "ERRO: SSS_UPLOAD_DIRS nao definida (nenhum diretorio ativo em tbsss_upload_dirs)" >&2
    exit 1
fi

echo "Ticket: ${SSS_TICKET_ID:-?} | Ambiente: ${SSS_ENVIRONMENT:-?}"
echo "Diretorios de Upload ativos: $SSS_UPLOAD_DIRS"

OLD_IFS="$IFS"
IFS=","
for code in $SSS_UPLOAD_DIRS; do
    IFS="$OLD_IFS"
    var_name="SSS_UPLOAD_${code}_DIR"
    eval "dir_path=\${${var_name}:-}"
    if [ -z "$dir_path" ] || [ ! -d "$dir_path" ]; then
        echo "ERRO: $var_name ausente ou inexistente: $dir_path" >&2
        exit 2
    fi
    echo "[$code] $var_name=$dir_path"
    ls -la "$dir_path"
    IFS=","
done
IFS="$OLD_IFS"
