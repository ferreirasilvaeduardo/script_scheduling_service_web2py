# -*- coding: utf-8 -*-
"""Helper padrao para leitura de metadados e diretorios em sss_context.env (SSS_CONTEXT_FILE).

Zero dependencias externas; compativel com Python 3.6.0+. Em scripts executados sob `python3 -I`
(modo isolado sem sys.path do repositorio), incorpore a funcao `load_sss_context` diretamente no
script, pois `-I` ignora PYTHONPATH e a pasta do proprio script.
"""
import os
import shlex


def load_sss_context(context_file=None):
    """Le o arquivo POSIX apontado por SSS_CONTEXT_FILE (ou argumento) e devolve dict {chave: valor}."""
    path = context_file if context_file is not None else os.environ.get("SSS_CONTEXT_FILE")
    if not path or not os.path.isfile(path):
        return {}
    ctx = {}
    with open(path, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            tokens = shlex.split(val)
            ctx[key.strip()] = tokens[0] if tokens else ""
    return ctx
