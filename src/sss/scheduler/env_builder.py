# -*- coding: utf-8 -*-
"""Ambiente do processo filho e contexto POSIX em arquivo (README §8.6; CR-007; CR-010).

Corte limpo (sss_context.env): metadados e diretorios nao sensiveis ficam em sss_context.env
(SSS_CONTEXT_FILE), enquanto o ambiente do filho recebe apenas variaveis de SO/runtime,
env_passthrough, SSS_CONTEXT_FILE, credenciais do ambiente e SSS_PARAM_<CODE> (sensitive='Y').

Modulo puro: nao importa gluon nem plataforma, nunca le o ambiente do processo (o do daemon chega
por parametro) e nao toca no sistema de arquivos. So monta caminhos, dicionarios e texto POSIX.
"""
import collections
import logging
import os
import re
import shlex
import sys

from sss.core import masking, params_compiler
from sss.config import sss_config

_log = logging.getLogger("sss_scheduler")

CHILD_PATH = "/usr/bin:/bin"
CONNECTION_VAR = "PADRAO_VALOR_RUN_CONEXAO_BD"
SSS_CONNECTION_VAR = "SSS_ENVIRONMENT_CONNECTION"
CONTEXT_FILE_VAR = "SSS_CONTEXT_FILE"
CONTEXT_FILENAME = "sss_context.env"
PARAM_ENV_PREFIX = "SSS_PARAM_"
SHARED_ENV_PREFIX = "SSS_SHARED_"
SHARED_DIRS_VAR = "SSS_SHARED_DIRS"
_DATE_FMT = "%Y-%m-%d %H:%M:%S"
PLATFORMS = ("LINUX", "UNIX")
_RE_ENV_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_RE_SHARED_CODE = re.compile(r"[^A-Za-z0-9_]+")
_FORBIDDEN_TEXT_CHARS = ("\x00", "\n", "\r")


def child_path(executable=None):
    """PATH do filho: o fixo /usr/bin:/bin e, no fim, a pasta do Python que roda o agente (decisao 13 A,
    2026-10-30). Onde existe /usr/bin/python3, ele continua vencendo; num servidor sem ele (ex.: CentOS 6 com
    o Python fora de /usr/bin), o #!/usr/bin/env python3 dos scripts acha o Python do agente."""
    parts = CHILD_PATH.split(":")
    folder = os.path.dirname(executable if executable is not None else (sys.executable or ""))
    if folder and os.path.isabs(folder) and folder not in parts:
        parts.append(folder)
    return ":".join(parts)


def script_work_dir(work_dir_ticket):
    """cwd/HOME do script (README §8.4 passo 2): work_dir/ticket_<id>/exec."""
    return os.path.join(work_dir_ticket, "exec")


def context_file_path(work_dir_ticket):
    """Caminho do arquivo POSIX sss_context.env na pasta descartavel do ticket."""
    return os.path.join(work_dir_ticket, CONTEXT_FILENAME)


def param_env_name(code):
    """Nome da variavel de ambiente em memoria para parametro sensivel (SSS_PARAM_<CODE_UPPER>)."""
    name = PARAM_ENV_PREFIX + str(code).strip().upper()
    if not _RE_ENV_KEY.fullmatch(name):
        raise ValueError("Codigo de parametro invalido para variavel de ambiente: %r" % code)
    return name


def _passthrough(names, environ_daemon):
    env = {}
    for name in names or ():
        if sss_config.is_blocked_variable(name):
            # O config ja recusa na subida; aqui e defesa em profundidade (README §8.6).
            raise ValueError("Variavel bloqueada no env_passthrough: %s" % name)
        if name in environ_daemon:
            env[name] = environ_daemon[name]
    return env


def _connection(secrets, environment, ticket_id):
    """(usuario, connect string) do ambiente, ou (usuario ou None, None) sem DSN ou sem credencial."""
    name = environment["name"]
    dsn = (environment.get("connection") or "").strip()
    cred = (getattr(secrets, "environments", None) or {}).get(name)
    user = cred.user if cred is not None else None
    if not dsn or cred is None:
        _log.warning("%s omitida: ambiente %s sem %s", CONNECTION_VAR, name,
                     "DSN" if not dsn else "credencial [environment:%s] no secrets.cfg" % name,
                     extra={"ticket": ticket_id, "action": "SPAWN"})
        return user, None
    value = "%s/%s@%s" % (cred.user, cred.password, dsn)
    masking.register_secret(cred.password)
    masking.register_secret(value)
    return user, value


def _date(value):
    if value is None:
        return None
    return value.strftime(_DATE_FMT) if hasattr(value, "strftime") else str(value)


def _has_forbidden_chars(text):
    return any(ch in text for ch in _FORBIDDEN_TEXT_CHARS)


def _set(mapping, name, value):
    """Define chave so com valor (CR-010): None ou vazio deixam ausente."""
    if value is None:
        return
    text = str(value)
    if _has_forbidden_chars(text):
        raise ValueError("Caractere de controle nao permitido em %s" % name)
    if text.strip():
        mapping[name] = text


def _sensitive_param_value(raw_value):
    if raw_value is None:
        return None
    if isinstance(raw_value, bool):
        return "1" if raw_value else "0"
    text = str(raw_value)
    if not text.strip():
        return None
    if _has_forbidden_chars(text):
        raise ValueError("Caractere de controle nao permitido em parametro sensivel")
    return text


def _inject_sensitive_params(env, snap):
    answers = snap.get("answers") or {}
    for code in sorted(snap.get("sensitive") or ()):
        value = _sensitive_param_value(answers.get(code))
        if value is not None:
            env[param_env_name(code)] = value


def _add_shared_dirs(context_vars, shared_dirs):
    if not shared_dirs:
        return
    added_codes = []
    for raw_code in sorted(shared_dirs):
        raw_path = shared_dirs[raw_code]
        if raw_path is None:
            continue
        path_text = str(raw_path)
        if not path_text.strip():
            continue
        if _has_forbidden_chars(path_text):
            raise ValueError("Caractere de controle nao permitido em shared_dirs")
        clean_code = _RE_SHARED_CODE.sub("_", str(raw_code).strip()).strip("_").upper()
        key = "%s%s_DIR" % (SHARED_ENV_PREFIX, clean_code)
        if not clean_code or not _RE_ENV_KEY.fullmatch(key):
            raise ValueError("Codigo de diretorio compartilhado invalido: %r" % raw_code)
        if key in context_vars:
            raise ValueError("Codigo de diretorio compartilhado duplicado: %s" % clean_code)
        context_vars[key] = path_text
        added_codes.append(clean_code)
    if added_codes:
        context_vars[SHARED_DIRS_VAR] = ",".join(added_codes)


def format_context(context_vars):
    """Formata o dicionario de contexto em linhas POSIX KEY='val' seguras para `.` e shlex."""
    lines = []
    for key, val in context_vars.items():
        key_text = str(key)
        if not _RE_ENV_KEY.fullmatch(key_text):
            raise ValueError("Nome de variavel de contexto invalido: %r" % key)
        text = "" if val is None else str(val)
        if _has_forbidden_chars(text):
            raise ValueError("Caractere de controle nao permitido em %s" % key_text)
        lines.append("%s=%s" % (key_text, shlex.quote(text)))
    return ("\n".join(lines) + "\n") if lines else ""


def build(cfg, secrets, ticket, environment, script_real, work_dir_ticket, environ_daemon,
          platform_name, snapshot=None, schedule=None, log_path=None, timeout_sec=None,
          hostname=None, version=None, output_dir=None, input_dir=None, work_folder=None,
          files_inputs=None, files_outputs=None, shared_dirs=None):
    """Monta (child_env, context_vars) do ticket (README §8.6; CR-010; Corte Limpo).

    child_env: dicionario minimo para o ambiente do filho (SO/runtime, env_passthrough,
    SSS_CONTEXT_FILE, credenciais do ambiente e SSS_PARAM_<CODE_UPPER> em memoria).
    context_vars: OrderedDict com metadados e diretorios nao sensiveis para sss_context.env.
    """
    if platform_name not in PLATFORMS:
        raise ValueError("Plataforma nao suportada: %s" % platform_name)
    if not isinstance(script_real, str) or not script_real.startswith("/"):
        raise ValueError("script_real deve ser absoluto")
    ticket_id = int(ticket["id"])
    agent = cfg.agent
    home = script_work_dir(work_dir_ticket)
    snap = snapshot or {}

    child_env = _passthrough(agent.env_passthrough, environ_daemon)
    child_env.update({
        "PATH": child_path(),
        "HOME": home,
        "TMPDIR": os.path.join(home, "tmp"),
        "LANG": agent.child_locale,
        "LC_ALL": agent.child_locale,
        # Efeito so em BASH/SH chamando python sem -I; o PYTHON3 roda com -I (CR-007, R-17).
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONIOENCODING": "utf-8",
        CONTEXT_FILE_VAR: context_file_path(work_dir_ticket),
    })
    if environ_daemon.get("TZ"):
        child_env["TZ"] = environ_daemon["TZ"]

    user_db, connection = _connection(secrets, environment, ticket_id)
    if connection is not None:
        child_env[CONNECTION_VAR] = connection
        child_env[SSS_CONNECTION_VAR] = connection
    _inject_sensitive_params(child_env, snap)

    context_vars = collections.OrderedDict()
    scheduled = ticket.get("schedule_id") is not None
    context_vars["SSS_TICKET_ID"] = str(ticket_id)
    _set(context_vars, "SSS_PARENT_TICKET_ID", ticket.get("parent_ticket_id"))
    context_vars["SSS_EXECUTION_TYPE"] = "AGENDADA" if scheduled else "MANUAL"
    _set(context_vars, "SSS_REQUESTED_BY", ticket.get("requested_by"))
    _set(context_vars, "SSS_PRIORITY", ticket.get("priority"))
    _set(context_vars, "SSS_STARTED_AT", _date(ticket.get("started_at")))
    _set(context_vars, "SSS_SCHEDULED_AT", _date(ticket.get("scheduled_at")))
    _set(context_vars, "SSS_TIMEOUT_SECONDS", timeout_sec)
    if scheduled:
        _set(context_vars, "SSS_SCHEDULE_ID", ticket.get("schedule_id"))
        _set(context_vars, "SSS_SCHEDULE_NAME", (schedule or {}).get("name"))
        _set(context_vars, "SSS_RECURRENCE", (schedule or {}).get("recurrence_type"))

    context_vars["SSS_ENVIRONMENT"] = environment["name"]
    _set(context_vars, "SSS_ENVIRONMENT_DESCRIPTION", environment.get("description"))
    _set(context_vars, "SSS_ENVIRONMENT_DSN",
         (environment.get("connection") or "").strip() or None)
    _set(context_vars, "SSS_ENVIRONMENT_USER", user_db)

    _set(context_vars, "SSS_SCRIPT_ID", snap.get("script_id"))
    _set(context_vars, "SSS_SCRIPT_NAME", snap.get("script_name"))
    # CR-026f: o nome do cadastro, inclusive nos tickets v5/v6 ainda na fila (PYTHON3 -> python3).
    _set(context_vars, "SSS_INTERPRETER",
         params_compiler.interpreter_name(snap.get("interpreter")))
    context_vars["SSS_SCRIPT_FILE"] = script_real
    context_vars["SSS_SCRIPT_DIR"] = os.path.dirname(script_real)
    # CR-011 / CR-023: link simbolico/relativo resolvido na base vai em SSS_SCRIPT_LINK.
    if snap.get("path_file"):
        typed = snap["path_file"]
        base = getattr(cfg.agent, "script_base_dir", None)
        if typed[:1] != "/" and base:
            typed = os.path.join(base, typed)
        if typed != script_real:
            _set(context_vars, "SSS_SCRIPT_LINK", typed)

    _set(context_vars, "SSS_OUTPUT_DIR", output_dir)
    _set(context_vars, "SSS_INPUT_DIR", input_dir)
    _set(context_vars, "SSS_WORK_DIR", work_folder)
    # CR-037 (D5): pasta de arquivos so em disco, permanente por ambiente e script
    _set(context_vars, "SSS_FILES_INPUTS_DIR", files_inputs)
    _set(context_vars, "SSS_FILES_OUTPUTS_DIR", files_outputs)
    _add_shared_dirs(context_vars, shared_dirs)
    if log_path:
        _set(context_vars, "SSS_LOG_DIR", os.path.dirname(log_path))
        _set(context_vars, "SSS_LOG_FILE", os.path.basename(log_path))
    context_vars["SSS_AGENT_ID"] = agent.agent_id
    _set(context_vars, "SSS_AGENT_HOST", hostname)
    context_vars["SSS_PLATFORM"] = platform_name
    _set(context_vars, "SSS_VERSION", version)

    return child_env, context_vars
