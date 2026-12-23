# -*- coding: utf-8 -*-
"""Operacoes POSIX em disco para diretorios exclusivos de entrada de scripts (script_<id>).

So biblioteca padrao, Python 3.6.0+, mypy estrito e <= 99 colunas.
Garante a criacao idempotente de <input_base_dir>/script_<id>/ com permissao 0750,
validando caminho real (os.path.realpath), contencao por componente (os.path.commonpath),
bloqueio de symlinks no alvo e proibicao de destinos sensiveis do SO ou internos do SSS.
"""
import errno
import os
import re
import stat
from typing import List, Optional, Tuple

from sss.platform.os_platform.posix import SYSTEM_DIRS

DIR_MODE = 0o750
DIR_PREFIX = "script_"
_RE_SCRIPT_ID = re.compile(r"^[1-9][0-9]{0,9}$")

APP_DIR = os.path.realpath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..")
)
_APP_FORBIDDEN_SUBDIRS = (
    "instance", "src", "bin", "scripts", ".git",
    "scripts_ambiente", "docs", "tests", "tools",
)
_VAR_FORBIDDEN_EXACT = ("update", "crontab_sss")


class InputAreaError(Exception):
    """Erro de caminho, symlink, destino restrito ou permissao na area de entradas."""


def _inside(path: str, folder: str) -> bool:
    """True se path e a propria pasta ou esta abaixo dela (por componente)."""
    try:
        return os.path.commonpath([path, folder]) == folder
    except ValueError:
        return False


def is_safe_target(path: str) -> bool:
    """True se o caminho real fica fora de / e de pastas sensiveis do SO e do SSS."""
    if not path:
        return False
    target = os.path.realpath(path)
    if not target or target == "/" or target == APP_DIR:
        return False
    for sys_dir in SYSTEM_DIRS:
        if _inside(target, sys_dir):
            return False
        real_sys = os.path.realpath(sys_dir)
        if real_sys != sys_dir and _inside(target, real_sys):
            return False
    for sub in _APP_FORBIDDEN_SUBDIRS:
        if _inside(target, os.path.join(APP_DIR, sub)):
            return False
    var_dir = os.path.join(APP_DIR, "var")
    if target == var_dir:
        return False
    if _inside(target, var_dir):
        rel_var = os.path.relpath(target, var_dir)
        top = rel_var.split(os.sep, 1)[0]
        if top in _VAR_FORBIDDEN_EXACT or top.startswith("agente") or top.startswith("web"):
            return False
    return True


def _parse_script_id(script_id: object) -> int:
    if isinstance(script_id, bool):
        raise InputAreaError("identificador de script invalido")
    if isinstance(script_id, int):
        if 1 <= script_id <= 9999999999:
            return script_id
        raise InputAreaError("identificador de script fora da faixa permitida")
    if isinstance(script_id, str):
        raw = script_id.strip()
        if _RE_SCRIPT_ID.fullmatch(raw):
            return int(raw)
    raise InputAreaError("identificador de script invalido")


def script_dir_name(script_id: object) -> str:
    """Devolve o nome canonico do diretorio de entrada do script: script_<id>."""
    return "%s%d" % (DIR_PREFIX, _parse_script_id(script_id))


def script_input_path(input_base_dir: Optional[str], script_id: object) -> Optional[str]:
    """Calcula o caminho normalizado <input_base_dir>/script_<id> sem tocar no disco."""
    name = script_dir_name(script_id)
    if not input_base_dir:
        return None
    raw = str(input_base_dir).strip()
    if not raw or not os.path.isabs(raw):
        raise InputAreaError("diretorio base de entradas deve ser absoluto")
    return os.path.normpath(os.path.join(os.path.normpath(raw), name))


def _missing_dir_chain(path: str) -> List[str]:
    cur = os.path.normpath(path)
    missing = []  # type: List[str]
    while cur and cur != "/" and not os.path.lexists(cur):
        missing.append(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    missing.reverse()
    return missing


def _ensure_safe_base(input_base_dir: str) -> str:
    if not isinstance(input_base_dir, str) or not input_base_dir.strip():
        raise InputAreaError("diretorio base de entradas nao informado")
    raw = input_base_dir.strip()
    if not os.path.isabs(raw):
        raise InputAreaError("diretorio base de entradas deve ser absoluto")
    norm = os.path.normpath(raw)
    if not is_safe_target(norm):
        raise InputAreaError("diretorio base de entradas em destino restrito")
    if os.path.lexists(norm):
        if not os.path.isdir(norm):
            raise InputAreaError("caminho base de entradas nao e um diretorio")
        base_real = os.path.realpath(norm)
        if not is_safe_target(base_real):
            raise InputAreaError("destino real do diretorio base de entradas e restrito")
        return base_real
    created = _missing_dir_chain(norm)
    os.makedirs(norm, DIR_MODE, exist_ok=True)
    for folder in created:
        os.chmod(folder, DIR_MODE)
    base_real = os.path.realpath(norm)
    if not is_safe_target(base_real):
        raise InputAreaError("destino real do diretorio base de entradas e restrito")
    return base_real


def ensure_script_input_dir(input_base_dir: str, script_id: object) -> Tuple[str, bool]:
    """Garante de forma idempotente <input_base_dir>/script_<id>/ com modo 0750.

    Retorna (caminho_real, criado_agora). Recusa caminhos relativos, destinos restritos,
    links simbolicos em script_<id> e itens que nao sejam diretorios.
    """
    name = script_dir_name(script_id)
    base_real = _ensure_safe_base(input_base_dir)
    target = os.path.join(base_real, name)
    if os.path.lexists(target):
        st = os.lstat(target)
        if stat.S_ISLNK(st.st_mode):
            raise InputAreaError("diretorio de entrada do script nao pode ser link simbolico")
        if not stat.S_ISDIR(st.st_mode):
            raise InputAreaError("caminho de entrada ocupado por item que nao e diretorio")
        target_real = os.path.realpath(target)
        if (
            target_real == base_real
            or not _inside(target_real, base_real)
            or not is_safe_target(target_real)
        ):
            raise InputAreaError("caminho de entrada fora do diretorio base permitido")
        return target_real, False
    target_real = os.path.realpath(target)
    if (
        target_real == base_real
        or not _inside(target_real, base_real)
        or not is_safe_target(target_real)
    ):
        raise InputAreaError("caminho de entrada fora do diretorio base permitido")
    try:
        os.mkdir(target, DIR_MODE)
    except OSError as exc:
        if exc.errno != errno.EEXIST:
            raise
        st = os.lstat(target)
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            raise InputAreaError("caminho de entrada invalido")
        return os.path.realpath(target), False
    os.chmod(target, DIR_MODE)
    return os.path.realpath(target), True
