#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os
import shlex
import sys

# Modelo em dois canais (Corte Limpo sss_context.env + Python 3.6+ isolado `-I`):
# 1. os.environ do filho:
#    - Sistema/Runtime: PATH, HOME, TMPDIR, LANG, LC_ALL, TZ, PYTHONDONTWRITEBYTECODE, PYTHONIOENCODING
#    - [agent] env_passthrough: ORACLE_HOME, TNS_ADMIN, NLS_LANG, LD_LIBRARY_PATH, etc.
#    - Contexto em arquivo: SSS_CONTEXT_FILE (caminho do sss_context.env, permissao 0600)
#    - Credenciais do ambiente (em memoria): SSS_ENVIRONMENT_CONNECTION, PADRAO_VALOR_RUN_CONEXAO_BD
#    - Parametros sensitive='Y' (em memoria): SSS_PARAM_<CODIGO_MAIUSCULO>
# 2. sss_context.env (carregado via load_sss_context(), nunca diretamente de os.environ):
#    - SSS_TICKET_ID, SSS_PARENT_TICKET_ID, SSS_EXECUTION_TYPE, SSS_REQUESTED_BY, SSS_PRIORITY,
#      SSS_STARTED_AT, SSS_SCHEDULED_AT, SSS_TIMEOUT_SECONDS, SSS_SCHEDULE_ID, SSS_SCHEDULE_NAME,
#      SSS_RECURRENCE, SSS_ENVIRONMENT, SSS_ENVIRONMENT_DESCRIPTION, SSS_ENVIRONMENT_DSN,
#      SSS_ENVIRONMENT_USER, SSS_SCRIPT_ID, SSS_SCRIPT_NAME, SSS_INTERPRETER, SSS_SCRIPT_FILE,
#      SSS_SCRIPT_DIR, SSS_SCRIPT_LINK, SSS_INPUT_DIR, SSS_OUTPUT_DIR, SSS_WORK_DIR,
#      SSS_FILES_INPUTS_DIR, SSS_FILES_OUTPUTS_DIR, SSS_LOG_DIR, SSS_LOG_FILE, SSS_AGENT_ID,
#      SSS_AGENT_HOST, SSS_PLATFORM, SSS_VERSION (e SSS_SHARED_* quando configurado).


def load_sss_context():
    context_file = os.environ.get("SSS_CONTEXT_FILE")
    if not context_file or not os.path.isfile(context_file):
        return {}
    ctx = {}
    with open(context_file, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            tokens = shlex.split(val)
            ctx[key.strip()] = tokens[0] if tokens else ""
    return ctx


def main():
    print("--- Variaveis do ambiente (os.environ) ---")
    for nome in sorted(os.environ):
        print("%s=%s" % (nome, os.environ[nome]))
    print("--- Contexto SSS (SSS_CONTEXT_FILE) ---")
    ctx = load_sss_context()
    for nome, valor in ctx.items():
        print("%s=%s" % (nome, valor))
    return 0


if __name__ == "__main__":
    sys.exit(main())
