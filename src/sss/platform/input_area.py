# -*- coding: utf-8 -*-
"""Operacoes POSIX em disco para diretorios exclusivos de entrada de scripts (script_<id>).

So biblioteca padrao, Python 3.6.0+, mypy estrito e <= 99 colunas.
Garante a criacao idempotente de <input_base_dir>/script_<id>/ com permissao 0750 e fornece
operacoes de explorador (listar, criar pasta, upload atomico, leitura, arvore ZIP e exclusao)
estritamente confinadas em script_<id>/ via os.path.realpath e os.path.commonpath, com bloqueio
de symlinks perigosos e de destinos sensiveis do SO ou internos do SSS.
"""
import errno
import hashlib
import os
import re
import shutil
import stat
import uuid
from typing import BinaryIO, Iterator, List, NamedTuple, Optional, Set, Tuple

from sss.platform.os_platform.posix import SYSTEM_DIRS

DIR_MODE = 0o750
FILE_MODE = 0o640
DIR_PREFIX = "script_"
CHUNK_BYTES = 1048576
TMP_PREFIX = ".sss_upload_tmp."
MAX_SUBPATH_DEPTH = 20

_RE_SCRIPT_ID = re.compile(r"^[1-9][0-9]{0,9}$")
_RE_ENTRY_NAME = re.compile(r"^[^/\\\x00-\x1f\x7f]{1,255}$")

APP_DIR = os.path.realpath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..")
)
_APP_FORBIDDEN_SUBDIRS = (
    "instance", "src", "bin", "scripts", ".git",
    "scripts_ambiente", "docs", "tests", "tools",
)
_VAR_FORBIDDEN_EXACT = ("update", "crontab_sss")

Entry = NamedTuple("Entry", [
    ("name", str),
    ("is_dir", bool),
    ("size", int),
    ("mtime", float),
    ("is_link", bool),
])


class InputAreaError(Exception):
    """Erro de caminho, symlink, destino restrito ou permissao na area de entradas."""


class PathNotFound(InputAreaError):
    """Diretorio ou item nao encontrado no disco."""


class PermissionDenied(InputAreaError):
    """Usuario de SO sem permissao para ler ou gravar no diretorio."""


class InvalidName(InputAreaError):
    """Nome de arquivo ou pasta fora das regras de seguranca."""


class FileExists(InputAreaError):
    """Arquivo ou pasta ja existe e a substituicao nao foi confirmada."""

    def __init__(self, message: str = "", broken_link: bool = False) -> None:
        super(FileExists, self).__init__(message)
        self.broken_link = broken_link


class TooLarge(InputAreaError):
    """Arquivo excedeu o limite configurado (upload_max_size_mb)."""


class DepthExceeded(InputAreaError):
    """Caminho ou pasta nova alem de MAX_SUBPATH_DEPTH niveis de subpastas."""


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


def validate_entry_name(name: str) -> str:
    """Valida um nome de arquivo ou pasta sem separadores, controle, '.' ou '..'."""
    if not isinstance(name, str):
        raise InvalidName("nome invalido")
    clean = name.strip()
    if not clean or clean in (".", "..") or clean.startswith(TMP_PREFIX):
        raise InvalidName("nome reservado ou vazio")
    if not _RE_ENTRY_NAME.fullmatch(clean):
        raise InvalidName("nome contem caracteres invalidos")
    return clean


def normalize_subpath(subpath: Optional[str]) -> Tuple[str, ...]:
    """Normaliza subpath relativo em tupla de segmentos seguros (sem traversal)."""
    if not subpath:
        return ()
    raw = str(subpath).strip().strip("/")
    if not raw:
        return ()
    parts = []  # type: List[str]
    for seg in raw.split("/"):
        if not seg or seg in (".", "..") or "\\" in seg:
            raise InputAreaError("subpath invalido")
        parts.append(validate_entry_name(seg))
    if len(parts) > MAX_SUBPATH_DEPTH:
        raise DepthExceeded("profundidade maxima de subpastas excedida")
    return tuple(parts)


def _validate_root_dir(root: str) -> str:
    if not root or not os.path.lexists(root):
        raise PathNotFound("diretorio raiz de entrada inexistente")
    st = os.lstat(root)
    if stat.S_ISLNK(st.st_mode):
        raise InputAreaError("diretorio raiz de entrada nao pode ser link simbolico")
    if not stat.S_ISDIR(st.st_mode):
        raise PathNotFound("diretorio raiz de entrada invalido")
    root_real = os.path.realpath(root)
    if not is_safe_target(root_real):
        raise InputAreaError("diretorio raiz de entrada em destino restrito")
    return root_real


def resolve_target(root: str, subpath: Optional[str] = None) -> Tuple[str, Tuple[str, ...]]:
    """Resolve root/subpath estritamente confinado a root, recusando symlinks e traversal."""
    root_real = _validate_root_dir(root)
    parts = normalize_subpath(subpath)
    candidate = root_real
    for part in parts:
        candidate = os.path.join(candidate, part)
        if not os.path.lexists(candidate):
            raise PathNotFound("subpasta nao encontrada")
        st = os.lstat(candidate)
        if stat.S_ISLNK(st.st_mode):
            raise InputAreaError("link simbolico nao permitido na area de entrada")
        cand_real = os.path.realpath(candidate)
        if not _inside(cand_real, root_real) or not is_safe_target(cand_real):
            raise InputAreaError("caminho fora do diretorio autorizado")
    target_real = os.path.realpath(candidate)
    if not _inside(target_real, root_real) or not is_safe_target(target_real):
        raise InputAreaError("caminho fora do diretorio autorizado")
    return target_real, parts


def list_dir(root: str, subpath: Optional[str] = None) -> Tuple[List[Entry], List[Entry]]:
    """Lista (subpastas, arquivos) regulares dentro de root/subpath.

    Ignora arquivos temporarios (.sss_upload_tmp.*), links simbolicos e destinos fora de root.
    """
    root_real = _validate_root_dir(root)
    target, _parts = resolve_target(root_real, subpath)
    if not os.path.isdir(target):
        raise PathNotFound("subpasta nao encontrada")
    if not os.access(target, os.R_OK | os.X_OK):
        raise PermissionDenied("sem permissao de leitura na pasta")
    folders = []  # type: List[Entry]
    files = []  # type: List[Entry]
    for name in sorted(os.listdir(target), key=lambda x: x.lower()):
        if name.startswith(TMP_PREFIX):
            continue
        full = os.path.join(target, name)
        try:
            st = os.lstat(full)
        except OSError:
            continue
        if stat.S_ISLNK(st.st_mode):
            continue
        full_real = os.path.realpath(full)
        if not _inside(full_real, root_real) or not is_safe_target(full_real):
            continue
        if stat.S_ISDIR(st.st_mode):
            folders.append(Entry(name, True, 0, st.st_mtime, False))
        elif stat.S_ISREG(st.st_mode):
            files.append(Entry(name, False, st.st_size, st.st_mtime, False))
    return folders, files


def create_folder(root: str, subpath: Optional[str], name: str) -> str:
    """Cria subpasta segura (0750) dentro de root/subpath."""
    clean = validate_entry_name(name)
    root_real = _validate_root_dir(root)
    parent, parts = resolve_target(root_real, subpath)
    if len(parts) >= MAX_SUBPATH_DEPTH:
        raise DepthExceeded("pasta nova passaria do limite de subpastas")
    if not os.path.isdir(parent):
        raise PathNotFound("pasta pai nao encontrada")
    if not os.access(parent, os.W_OK | os.X_OK):
        raise PermissionDenied("sem permissao de escrita na pasta")
    dest = os.path.join(parent, clean)
    dest_real = os.path.realpath(dest)
    if not _inside(dest_real, root_real) or not is_safe_target(dest_real):
        raise InputAreaError("destino fora do diretorio autorizado")
    if os.path.lexists(dest):
        raise FileExists(clean)
    try:
        os.mkdir(dest, DIR_MODE)
    except OSError as exc:
        if exc.errno == errno.EEXIST:
            raise FileExists(clean)
        if exc.errno in (errno.EACCES, errno.EPERM):
            raise PermissionDenied("sem permissao de escrita na pasta")
        raise
    try:
        os.chmod(dest, DIR_MODE)
    except OSError:
        pass
    return dest


def write_file(
    root: str,
    subpath: Optional[str],
    name: str,
    source: BinaryIO,
    max_bytes: int,
    replace: bool,
) -> Tuple[int, str, bool]:
    """Grava stream em .sss_upload_tmp.<uuid> (0640) e promove atomicamente com os.replace()."""
    clean = validate_entry_name(name)
    root_real = _validate_root_dir(root)
    folder, _parts = resolve_target(root_real, subpath)
    if not os.path.isdir(folder):
        raise PathNotFound("pasta de destino nao encontrada")
    if not os.access(folder, os.W_OK | os.X_OK):
        raise PermissionDenied("sem permissao de escrita na pasta")
    final = os.path.join(folder, clean)
    existed = os.path.lexists(final)
    if existed:
        lst = os.lstat(final)
        if stat.S_ISLNK(lst.st_mode):
            raise InputAreaError("destino existente e link simbolico")
        if not stat.S_ISREG(lst.st_mode):
            raise InputAreaError("destino existente nao e arquivo regular")
        if not replace:
            raise FileExists(clean)
    final_real = os.path.realpath(final)
    if not _inside(final_real, root_real) or not is_safe_target(final_real):
        raise InputAreaError("destino fora do diretorio autorizado")

    tmp_name = "%s%s" % (TMP_PREFIX, uuid.uuid4().hex)
    tmp_path = os.path.join(folder, tmp_name)
    try:
        fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, FILE_MODE)
    except OSError as exc:
        if exc.errno in (errno.EACCES, errno.EPERM):
            raise PermissionDenied("sem permissao de escrita na pasta")
        raise
    digest = hashlib.sha256()
    size = 0
    try:
        with os.fdopen(fd, "wb") as out:
            while True:
                chunk = source.read(CHUNK_BYTES)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    raise TooLarge(clean)
                digest.update(chunk)
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
        try:
            os.chmod(tmp_path, FILE_MODE)
        except OSError:
            pass
        if not replace and os.path.lexists(final):
            raise FileExists(clean)
        os.replace(tmp_path, final)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
    return size, digest.hexdigest(), existed and replace


def open_file(root: str, subpath: Optional[str], name: str) -> Tuple[BinaryIO, int]:
    """Abre arquivo regular dentro de root/subpath com O_NOFOLLOW; devolve (stream, size)."""
    clean = validate_entry_name(name)
    root_real = _validate_root_dir(root)
    folder, _parts = resolve_target(root_real, subpath)
    target = os.path.join(folder, clean)
    try:
        st_pre = os.lstat(target)
    except FileNotFoundError:
        raise PathNotFound("arquivo inexistente ou inacessivel")
    except OSError as exc:
        if exc.errno in (errno.EACCES, errno.EPERM):
            raise PermissionDenied("sem permissao de leitura no arquivo")
        raise PathNotFound("arquivo inexistente ou inacessivel")
    if stat.S_ISLNK(st_pre.st_mode):
        raise InputAreaError("link simbolico nao permitido na area de entrada")
    if not stat.S_ISREG(st_pre.st_mode):
        raise InputAreaError("item nao e um arquivo regular")
    target_real = os.path.realpath(target)
    if not _inside(target_real, root_real) or not is_safe_target(target_real):
        raise InputAreaError("arquivo fora do diretorio autorizado")
    flags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(target, flags)
    except OSError as exc:
        if exc.errno in (errno.EACCES, errno.EPERM):
            raise PermissionDenied("sem permissao de leitura no arquivo")
        if exc.errno == errno.ENOENT:
            raise PathNotFound("arquivo inexistente ou inacessivel")
        raise InputAreaError("nao foi possivel abrir o arquivo com seguranca")
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode):
        os.close(fd)
        raise InputAreaError("item nao e um arquivo regular")
    return os.fdopen(fd, "rb"), st.st_size


def tree_files(root: str, subpath: Optional[str] = None) -> Iterator[Tuple[str, str]]:
    """Itera (caminho_real, nome_relativo) de arquivos regulares sob root/subpath.

    Ignora links simbolicos, temporarios (.sss_upload_tmp.*) e destinos fora de root,
    limitando a profundidade a MAX_SUBPATH_DEPTH niveis.
    """
    root_real = _validate_root_dir(root)
    folder, _parts = resolve_target(root_real, subpath)
    if not os.path.isdir(folder):
        raise PathNotFound("pasta nao encontrada")
    try:
        root_st = os.lstat(folder)
        root_ancestors = set([(root_st.st_dev, root_st.st_ino)])
    except OSError:
        return

    def _walk(
        cur_dir: str,
        rel_prefix: str,
        ancestors: Set[Tuple[int, int]],
        depth: int,
    ) -> Iterator[Tuple[str, str]]:
        try:
            names = sorted(os.listdir(cur_dir))
        except OSError:
            return
        subdirs = []  # type: List[Tuple[str, str, Tuple[int, int]]]
        for name in names:
            if name.startswith(TMP_PREFIX):
                continue
            full = os.path.join(cur_dir, name)
            try:
                st = os.lstat(full)
            except OSError:
                continue
            if stat.S_ISLNK(st.st_mode):
                continue
            real = os.path.realpath(full)
            if not _inside(real, root_real) or not is_safe_target(real):
                continue
            rel = ("%s/%s" % (rel_prefix, name)) if rel_prefix else name
            if stat.S_ISDIR(st.st_mode):
                key = (st.st_dev, st.st_ino)
                if key not in ancestors and depth < MAX_SUBPATH_DEPTH:
                    subdirs.append((real, rel, key))
            elif stat.S_ISREG(st.st_mode):
                yield real, rel
        for sub_real, sub_rel, key in subdirs:
            next_ancestors = ancestors | set([key])
            for item in _walk(sub_real, sub_rel, next_ancestors, depth + 1):
                yield item

    for entry in _walk(folder, "", root_ancestors, 0):
        yield entry


def delete_entry(root: str, subpath: Optional[str], name: str) -> Tuple[bool, int]:
    """Remove arquivo, subpasta ou link dentro de root/subpath; devolve (eh_pasta, bytes).

    Recusa excluir o diretorio raiz script_<id>. Se o alvo for link simbolico, remove
    somente o proprio link via os.unlink(), sem seguir o destino.
    """
    clean = validate_entry_name(name)
    root_real = _validate_root_dir(root)
    folder, _parts = resolve_target(root_real, subpath)
    target = os.path.join(folder, clean)
    try:
        st = os.lstat(target)
    except FileNotFoundError:
        raise PathNotFound("item nao encontrado")
    except OSError as exc:
        if exc.errno in (errno.EACCES, errno.EPERM):
            raise PermissionDenied("sem permissao para excluir o item")
        raise
    if stat.S_ISLNK(st.st_mode):
        os.unlink(target)
        return False, 0
    target_real = os.path.realpath(target)
    if (
        target_real == root_real
        or not _inside(target_real, root_real)
        or not is_safe_target(target_real)
    ):
        raise InputAreaError("nao e permitido excluir o diretorio raiz ou item externo")
    if stat.S_ISREG(st.st_mode):
        os.unlink(target)
        return False, st.st_size
    if stat.S_ISDIR(st.st_mode):
        total = 0
        for base, _dirs, names in os.walk(target, followlinks=False):
            for entry_name in names:
                full = os.path.join(base, entry_name)
                try:
                    fst = os.lstat(full)
                    if stat.S_ISREG(fst.st_mode):
                        total += fst.st_size
                except OSError:
                    pass
        shutil.rmtree(target)
        return True, total
    raise InputAreaError("tipo de arquivo nao suportado")
