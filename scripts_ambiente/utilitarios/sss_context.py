# -*- coding: utf-8 -*-
"""Helper padrao para leitura de metadados e diretorios em sss_context.env (SSS_CONTEXT_FILE).

Zero dependencias externas; compativel com Python 3.6.0+. Em scripts executados sob `python3 -I`
(modo isolado sem sys.path do repositorio), incorpore a funcao `load_sss_context` diretamente no
script, pois `-I` ignora PYTHONPATH e a pasta do proprio script.
"""
import os
import shlex


def _parse_env_file(path):
    """Le um arquivo POSIX KEY='val' e devolve um dict simples."""
    if not path or not os.path.isfile(path):
        return {}
    data = {}
    with open(path, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            tokens = shlex.split(val)
            data[key.strip()] = tokens[0] if tokens else ""
    return data


def load_sss_context(context_file=None):
    """Le o arquivo POSIX apontado por SSS_CONTEXT_FILE (e SSS_UPLOAD_DIRS_FILE se houver).

    Variaveis especificas do ticket (sss_context.env) prevalecem sobre upload_dirs.env.
    """
    path = context_file if context_file is not None else os.environ.get("SSS_CONTEXT_FILE")
    ticket_ctx = _parse_env_file(path)
    if not ticket_ctx:
        return {}
    upload_file = ticket_ctx.get("SSS_UPLOAD_DIRS_FILE")
    if upload_file and os.path.isfile(upload_file):
        merged = _parse_env_file(upload_file)
        merged.update(ticket_ctx)
        return merged
    return ticket_ctx
