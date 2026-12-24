# -*- coding: utf-8 -*-
"""Ambiente do processo filho e contexto POSIX em arquivo (README §8.6; CR-007; CR-010).

Corte limpo (sss_context.env): metadados e diretorios nao sensiveis ficam em sss_context.env
(SSS_CONTEXT_FILE), enquanto o ambiente do filho recebe apenas variaveis de SO/runtime,
env_passthrough, SSS_CONTEXT_FILE, credenciais do ambiente e SSS_PARAM_<CODE> (sensitive='Y').

Modulo puro: nao importa gluon nem plataforma, nunca le o ambiente do processo (o do daemon chega
por parametro) e nao toca no sistema de arquivos. So monta caminhos, dicionarios e texto POSIX.
"""
import collections
import csv
import io
import logging
import os
import re
import shlex
import sys
from typing import Any

from sss.core import masking, params_compiler
from sss.config import sss_config

_log = logging.getLogger("sss_scheduler")

CHILD_PATH = "/usr/bin:/bin"
CONNECTION_VAR = "PADRAO_VALOR_RUN_CONEXAO_BD"
SSS_CONNECTION_VAR = "SSS_ENVIRONMENT_CONNECTION"
CONTEXT_FILE_VAR = "SSS_CONTEXT_FILE"
CONTEXT_FILENAME = "sss_context.env"
PARAM_ENV_PREFIX = "SSS_PARAM_"
UPLOAD_ENV_PREFIX = "SSS_UPLOAD_"
UPLOAD_DIRS_VAR = "SSS_UPLOAD_DIRS"
UPLOAD_DIRS_FILE_VAR = "SSS_UPLOAD_DIRS_FILE"
UPLOAD_DIRS_FILENAME = "upload_dirs.env"
SCRIPT_INPUT_DIR_VAR = "SSS_SCRIPT_INPUT_DIR"
PARAMS_CSV_VAR = "SSS_PARAMS_CSV"
PARAMS_CSV_FILENAME = "params.csv"
PARAMS_CSV_DELIMITER = "|"
PARAMS_CSV_VAL_COLUMNS = (
    "val_01", "val_02", "val_03", "val_04", "val_05",
    "val_06", "val_07", "val_08", "val_09", "val_10",
)
PARAMS_CSV_HEADER = ("group_code", "sort_order") + PARAMS_CSV_VAL_COLUMNS
_DATE_FMT = "%Y-%m-%d %H:%M:%S"
PLATFORMS = ("LINUX", "UNIX")
_RE_ENV_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_RE_UPLOAD_CODE = re.compile(r"[A-Z][A-Z0-9_]{1,499}")
_FORBIDDEN_TEXT_CHARS = ("\x00", "\n", "\r")


def child_path(executable=None, environ_daemon=None, extra_path=None):
    """PATH do filho: /usr/bin:/bin, /usr/local/bin (se existir), $ORACLE_HOME/bin (se existir),
    [agent] extra_path e a pasta do Python que roda o agente (sem duplicatas)."""
    parts = CHILD_PATH.split(":")

    def _add(folder):
        if folder and os.path.isabs(folder):
            norm = os.path.normpath(folder)
            if norm not in parts:
                parts.append(norm)

    if os.path.isdir("/usr/local/bin"):
        _add("/usr/local/bin")
    oracle_home = (environ_daemon or {}).get("ORACLE_HOME")
    if oracle_home:
        oracle_bin = os.path.join(str(oracle_home).strip(), "bin")
        if os.path.isdir(oracle_bin):
            _add(oracle_bin)
    if extra_path:
        for entry in str(extra_path).split(":"):
            entry = entry.strip()
            if entry:
                _add(entry)
    folder = os.path.dirname(executable if executable is not None else (sys.executable or ""))
    _add(folder)
    return ":".join(parts)


def script_work_dir(work_dir_ticket):
    """cwd/HOME do script (README §8.4 passo 2): work_dir/ticket_<id>/exec."""
    return os.path.join(work_dir_ticket, "exec")


def context_file_path(work_dir_ticket):
    """Caminho do arquivo POSIX sss_context.env na pasta descartavel do ticket."""
    return os.path.join(work_dir_ticket, CONTEXT_FILENAME)


def agent_data_dir(work_dir: str) -> str:
    """Diretorio raiz de dados do agente (<RAIZ>/var/<agent_id>), pai de works/."""
    return os.path.dirname(os.path.normpath(work_dir))


def upload_dirs_file_path(work_dir: str) -> str:
    """Caminho do arquivo dedicado de diretorios de Upload do agente (upload_dirs.env)."""
    return os.path.join(agent_data_dir(work_dir), UPLOAD_DIRS_FILENAME)


def format_upload_dirs(upload_dirs: Any) -> str:
    """Formata SSS_UPLOAD_DIRS e SSS_UPLOAD_<CODE>_DIR em texto POSIX CHAVE='valor'."""
    mapping = collections.OrderedDict()
    _add_upload_dirs(mapping, upload_dirs)
    return format_context(mapping)


def params_csv_file_path(work_dir: str) -> str:
    """Caminho do arquivo CSV de parametros do agente (var/<agent_id>/params.csv)."""
    return os.path.join(agent_data_dir(work_dir), PARAMS_CSV_FILENAME)


def _csv_cell(value: Any, field_name: str) -> str:
    if value is None:
        return ""
    text = str(value)
    if (
        PARAMS_CSV_DELIMITER in text
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in text)
    ):
        raise ValueError("Caractere proibido no campo %s de params.csv" % field_name)
    return text


def format_params_csv(records: Any) -> str:
    """Formata registros ativos de tbsss_param_records em CSV delimitado por '|'."""
    rows = list(records or ())
    rows.sort(
        key=lambda r: (
            str(r.get("group_code") or ""),
            int(r.get("sort_order", 0)),
            int(r.get("id", 0)),
        )
    )
    output = io.StringIO(newline="")
    writer = csv.writer(output, delimiter=PARAMS_CSV_DELIMITER, lineterminator="\n")
    writer.writerow(PARAMS_CSV_HEADER)
    for row in rows:
        group_code = _csv_cell(row.get("group_code"), "group_code").strip()
        if not group_code:
            raise ValueError("group_code obrigatorio em params.csv")
        sort_order = str(int(row.get("sort_order", 0)))
        cells = [group_code, sort_order]
        for col in PARAMS_CSV_VAL_COLUMNS:
            cells.append(_csv_cell(row.get(col), col))
        writer.writerow(cells)
    return output.getvalue()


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


def _connection(secrets, environment, ticket_id, connection_map=()):
    """(usuario, connect string) do ambiente, ou (usuario ou None, None) sem DSN ou sem credencial."""
    name = environment["name"]
    dsn = (environment.get("connection") or "").strip()
    database_user = environment.get("environment_user")
    encrypted = environment.get("environment_password_enc")
    if bool(database_user) != bool(encrypted):
        raise ValueError("Credencial incompleta no cadastro do ambiente %s" % name)
    legacy = (getattr(secrets, "environments", None) or {}).get(name)
    user = database_user or (legacy.user if legacy is not None else None)
    if not dsn:
        _log.warning("%s omitida: ambiente %s sem %s", CONNECTION_VAR, name,
                     "DSN",
                     extra={"ticket": ticket_id, "action": "SPAWN"})
        return user, None
    if encrypted:
        password = sss_config.decrypt_secret(encrypted, getattr(secrets, "crypto_master_key", None))
    elif legacy is not None:
        password = legacy.password
        masking.register_secret(password)
    else:
        _log.warning("%s omitida: ambiente %s sem credencial efetiva", CONNECTION_VAR, name,
                     extra={"ticket": ticket_id, "action": "SPAWN"})
        return None, None
    endpoint, separator, service = dsn.partition("/")
    if separator:
        destination = dict(connection_map).get(endpoint)
        if destination is not None:
            dsn = destination + separator + service
    value = "%s/%s@%s" % (user, password, dsn)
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


def _add_upload_dirs(context_vars, upload_dirs):
    """Adiciona SSS_UPLOAD_DIRS e SSS_UPLOAD_<CODE>_DIR ordenados por CODE (Fase 2)."""
    if not upload_dirs:
        return
    if isinstance(upload_dirs, dict):
        items = [(k, v) for k, v in upload_dirs.items()]
    else:
        items = [(d["code"], d["path"]) for d in upload_dirs]
    normalized = []
    seen = set()
    for raw_code, raw_path in items:
        if raw_path is None:
            continue
        path_text = str(raw_path).strip()
        if not path_text:
            continue
        if _has_forbidden_chars(path_text):
            raise ValueError("Caractere de controle nao permitido em upload_dirs")
        clean_code = str(raw_code or "").strip().upper()
        if not _RE_UPLOAD_CODE.fullmatch(clean_code):
            raise ValueError("Codigo de diretorio de Upload invalido: %r" % raw_code)
        if clean_code in seen:
            raise ValueError("Codigo de diretorio de Upload duplicado: %s" % clean_code)
        seen.add(clean_code)
        normalized.append((clean_code, path_text))
    if not normalized:
        return
    normalized.sort(key=lambda pair: pair[0])
    context_vars[UPLOAD_DIRS_VAR] = ",".join(code for code, _p in normalized)
    for code, path_text in normalized:
        context_vars["%s%s_DIR" % (UPLOAD_ENV_PREFIX, code)] = path_text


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
          hostname=None, version=None, output_dir=None, upload_dirs=None,
          upload_dirs_file=None, params_csv_file=None, script_input_dir=None):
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
        "PATH": child_path(
            environ_daemon=environ_daemon,
            extra_path=getattr(agent, "extra_path", ""),
        ),
        "HOME": home,
        "TMPDIR": os.path.join(home, "tmp"),
        "LANG": agent.child_locale,
        "LC_ALL": agent.child_locale,
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONIOENCODING": "utf-8",
        CONTEXT_FILE_VAR: context_file_path(work_dir_ticket),
    })
    if environ_daemon.get("TZ"):
        child_env["TZ"] = environ_daemon["TZ"]

    user_db, connection = _connection(secrets, environment, ticket_id,
                                      getattr(cfg, "connection_map", ()))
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
    _set(context_vars, SCRIPT_INPUT_DIR_VAR, script_input_dir)
    _set(context_vars, "SSS_WORK_DIR", work_dir_ticket)
    if upload_dirs_file:
        _set(context_vars, UPLOAD_DIRS_FILE_VAR, upload_dirs_file)
    else:
        _add_upload_dirs(context_vars, upload_dirs)
    if params_csv_file:
        _set(context_vars, PARAMS_CSV_VAR, params_csv_file)
    if log_path:
        _set(context_vars, "SSS_LOG_DIR", os.path.dirname(log_path))
        _set(context_vars, "SSS_LOG_FILE", os.path.basename(log_path))
    context_vars["SSS_AGENT_ID"] = agent.agent_id
    _set(context_vars, "SSS_AGENT_HOST", hostname)
    context_vars["SSS_PLATFORM"] = platform_name
    _set(context_vars, "SSS_VERSION", version)

    return child_env, context_vars
