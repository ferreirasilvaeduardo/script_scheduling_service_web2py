# -*- coding: utf-8 -*-
"""Operacoes POSIX em disco para o modulo Upload (Fase 2; sem BLOB no banco).

So biblioteca padrao, Python 3.6.0+, mypy estrito e <= 99 colunas.
Permite symlinks de diretorios e arquivos (inclusive destinos externos ao diretorio raiz)
bloqueando caminhos sensiveis do SO e da aplicacao SSS, protege contra path traversal no
subpath, ignora links quebrados e arquivos temporarios (.sss_upload_tmp.*) e publica uploads
de forma atomica no mesmo filesystem via os.replace().
"""
import hashlib
import os
import re
import shutil
import stat
import uuid
from typing import BinaryIO, Iterator, List, NamedTuple, Optional, Set, Tuple

from sss.platform.os_platform.posix import SYSTEM_DIRS

CHUNK_BYTES = 1048576
TMP_PREFIX = ".sss_upload_tmp."
MAX_SUBPATH_DEPTH = 20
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


class AreaError(Exception):
    """Erro de caminho, traversal, destino restrito ou tipo invalido no diretorio de Upload."""


class PathNotFound(AreaError):
    """Diretorio ou item nao encontrado no disco."""


class PermissionDenied(AreaError):
    """Usuario de SO sem permissao para ler/gravar no diretorio."""


class InvalidName(AreaError):
    """Nome de arquivo ou pasta fora das regras de seguranca."""


class FileExists(AreaError):
    """Arquivo ou pasta ja existe e substituicao nao foi confirmada."""

    def __init__(self, message: str = "", broken_link: bool = False) -> None:
        super(FileExists, self).__init__(message)
        self.broken_link = broken_link


class TooLarge(AreaError):
    """Arquivo excedeu o limite configurado (upload_max_size_mb)."""


class DepthExceeded(AreaError):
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


def _check_safe_target(path: str) -> str:
    """Resolve os.path.realpath(path) e recusa destinos sensiveis do SO ou da aplicacao."""
    target = os.path.realpath(path)
    if not is_safe_target(target):
        raise AreaError("destino em diretorio restrito do sistema ou da aplicacao")
    return target


def ensure_base_dir(path: str) -> str:
    """Garante a existencia do diretorio base shared_base_dir (0o750)."""
    if not os.path.exists(path):
        created = missing_dir_chain(os.path.abspath(path))
        os.makedirs(path, 0o750, exist_ok=True)
        for folder in created:
            try:
                os.chmod(folder, 0o750)
            except OSError:
                pass
    return path


def validate_dir(path: str, need_write: bool = False) -> Optional[str]:
    """Valida existencia fisica (isdir, aceita symlink), seguranca e permissoes SO.

    Devolve None quando valido, ou codigo: 'NOT_FOUND', 'FORBIDDEN', 'NO_READ', 'NO_WRITE'.
    """
    if not path or not os.path.isdir(path):
        return "NOT_FOUND"
    if not is_safe_target(path):
        return "FORBIDDEN"
    if not os.access(path, os.R_OK | os.X_OK):
        return "NO_READ"
    if need_write and not os.access(path, os.W_OK):
        return "NO_WRITE"
    return None


def check_creatable_dir(path: str) -> Optional[str]:
    """Valida se um diretorio inexistente pode ser criado com seguranca no disco.

    Devolve None quando pode ser criado (ou ja existe como diretorio seguro), ou codigo:
    'INVALID', 'NOT_A_DIR', 'FORBIDDEN', 'NO_PARENT_WRITE'.
    """
    if not path or not os.path.isabs(path):
        return "INVALID"
    norm = os.path.normpath(path)
    if not is_safe_target(norm):
        return "FORBIDDEN"
    if os.path.lexists(norm):
        if os.path.isdir(norm):
            return None
        return "NOT_A_DIR"
    parent = os.path.dirname(norm)
    while parent and not os.path.exists(parent):
        upper = os.path.dirname(parent)
        if upper == parent:
            break
        parent = upper
    if not parent or not os.path.isdir(parent) or not os.access(parent, os.W_OK | os.X_OK):
        return "NO_PARENT_WRITE"
    return None


def missing_dir_chain(path: str) -> List[str]:
    """Devolve os diretorios inexistentes do pai mais externo ate path (para eventual rollback)."""
    if not path or not os.path.isabs(path):
        return []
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


def remove_empty_dirs(paths: List[str]) -> None:
    """Remove em ordem inversa apenas pastas vazias recem-criadas no disco."""
    for folder in reversed(paths):
        try:
            os.rmdir(folder)
        except OSError:
            pass


def create_root_dir(path: str) -> str:
    """Cria o diretorio raiz de Upload (e pais faltantes) com modo 0o750 apos validar seguranca."""
    err = check_creatable_dir(path)
    if err == "FORBIDDEN":
        raise AreaError("destino em diretorio restrito do sistema ou da aplicacao")
    if err == "NO_PARENT_WRITE":
        raise PermissionDenied("sem permissao de escrita no diretorio pai")
    if err is not None:
        raise AreaError("caminho invalido para criacao de diretorio")
    norm = os.path.normpath(path)
    created = missing_dir_chain(norm)
    os.makedirs(norm, 0o750, exist_ok=True)
    for folder in created:
        try:
            os.chmod(folder, 0o750)
        except OSError:
            pass
    return norm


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
            raise AreaError("subpath invalido")
        parts.append(validate_entry_name(seg))
    if len(parts) > MAX_SUBPATH_DEPTH:
        raise DepthExceeded("profundidade maxima de subpastas excedida")
    return tuple(parts)


def resolve_target(root: str, subpath: Optional[str] = None) -> Tuple[str, Tuple[str, ...]]:
    """Resolve root/subpath seguindo symlinks seguros, sem traversal nem pastas restritas."""
    if not root or not os.path.isdir(root):
        raise PathNotFound("diretorio raiz inexistente")
    root_real = _check_safe_target(root)
    parts = normalize_subpath(subpath)
    candidate = root_real
    for part in parts:
        candidate = os.path.join(candidate, part)
        _check_safe_target(candidate)
    target_real = _check_safe_target(candidate)
    return target_real, parts


def list_dir(root: str, subpath: Optional[str] = None) -> Tuple[List[Entry], List[Entry]]:
    """Lista (subpastas, arquivos) em root/subpath, incluindo symlinks seguros.

    Ignora arquivos temporarios (.sss_upload_tmp.*), links quebrados, ciclos e destinos
    em pastas sensiveis do SO ou da aplicacao.
    """
    target, _parts = resolve_target(root, subpath)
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
            lst = os.lstat(full)
            st = os.stat(full)
        except OSError:
            continue
        if not is_safe_target(full):
            continue
        is_link = stat.S_ISLNK(lst.st_mode)
        if stat.S_ISDIR(st.st_mode):
            folders.append(Entry(name, True, 0, st.st_mtime, is_link))
        elif stat.S_ISREG(st.st_mode):
            files.append(Entry(name, False, st.st_size, st.st_mtime, is_link))
    return folders, files


def create_folder(root: str, subpath: Optional[str], name: str) -> str:
    """Cria subpasta segura dentro de root/subpath."""
    clean = validate_entry_name(name)
    parent, parts = resolve_target(root, subpath)
    if len(parts) >= MAX_SUBPATH_DEPTH:
        raise DepthExceeded("pasta nova passaria do limite de subpastas")
    if not os.path.isdir(parent):
        raise PathNotFound("pasta pai nao encontrada")
    if not os.access(parent, os.W_OK | os.X_OK):
        raise PermissionDenied("sem permissao de escrita na pasta")
    dest = os.path.join(parent, clean)
    if os.path.lexists(dest):
        raise FileExists(clean)
    os.mkdir(dest, 0o750)
    try:
        os.chmod(dest, 0o750)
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
    """Grava stream em .sss_upload_tmp.<uuid> e promove atomicamente com os.replace().

    Aceita gravar dentro de diretorios symlink; se o destino ja for um symlink de arquivo
    e replace=True, substitui a entrada atomicamente pelo novo arquivo regular sem alterar
    o destino externo original. Retorna (bytes_escritos, sha256_hex, substituiu_existente).
    """
    clean = validate_entry_name(name)
    folder, _parts = resolve_target(root, subpath)
    if not os.path.isdir(folder):
        raise PathNotFound("pasta de destino nao encontrada")
    if not os.access(folder, os.W_OK | os.X_OK):
        raise PermissionDenied("sem permissao de escrita na pasta")
    final = os.path.join(folder, clean)
    existed = os.path.lexists(final)
    broken_link = False
    if existed:
        lst = os.lstat(final)
        if stat.S_ISLNK(lst.st_mode):
            if not is_safe_target(final):
                raise AreaError("destino existente aponta para diretorio restrito")
            try:
                st_target = os.stat(final)
            except OSError:
                st_target = None
                broken_link = True
            if st_target is not None and not stat.S_ISREG(st_target.st_mode):
                raise AreaError("destino existente nao e arquivo regular")
        elif not stat.S_ISREG(lst.st_mode):
            raise AreaError("destino existente nao e arquivo regular")
        if not replace:
            raise FileExists(clean, broken_link=broken_link)
    tmp_name = "%s%s" % (TMP_PREFIX, uuid.uuid4().hex)
    tmp_path = os.path.join(folder, tmp_name)
    fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o640)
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
            os.chmod(tmp_path, 0o640)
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
    """Abre arquivo regular em root/subpath (seguindo symlinks seguros); devolve (stream, size)."""
    clean = validate_entry_name(name)
    folder, _parts = resolve_target(root, subpath)
    target = os.path.join(folder, clean)
    target_real = _check_safe_target(target)
    try:
        st_pre = os.lstat(target_real)
    except OSError:
        raise PathNotFound("arquivo inexistente ou inacessivel")
    if not stat.S_ISREG(st_pre.st_mode):
        raise AreaError("item nao e um arquivo regular")
    flags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(target_real, flags)
    except OSError:
        raise PathNotFound("arquivo inexistente ou inacessivel")
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode):
        os.close(fd)
        raise AreaError("item nao e um arquivo regular")
    return os.fdopen(fd, "rb"), st.st_size


def tree_files(root: str, subpath: Optional[str] = None) -> Iterator[Tuple[str, str]]:
    """Itera (caminho_real, nome_relativo) de arquivos regulares sob root/subpath.

    Segue symlinks seguros de diretorios e arquivos, ignorando links quebrados, destinos
    restritos e ciclos na pilha de ancestrais (ate MAX_SUBPATH_DEPTH niveis).
    """
    folder, _parts = resolve_target(root, subpath)
    if not os.path.isdir(folder):
        raise PathNotFound("pasta nao encontrada")
    try:
        root_st = os.stat(folder)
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
                st = os.stat(full)
            except OSError:
                continue
            real = os.path.realpath(full)
            if not is_safe_target(real):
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
    """Remove arquivo, subpasta ou symlink dentro de root/subpath; devolve (eh_pasta, bytes).

    Quando o alvo e um symlink (de arquivo ou de diretorio), remove apenas o proprio link
    via os.unlink(), preservando integralmente o destino real.
    """
    clean = validate_entry_name(name)
    folder, _parts = resolve_target(root, subpath)
    target = os.path.join(folder, clean)
    root_real = os.path.realpath(root)
    try:
        st = os.lstat(target)
    except FileNotFoundError:
        raise PathNotFound("item nao encontrado")
    if stat.S_ISLNK(st.st_mode):
        was_dir = os.path.isdir(target)
        os.unlink(target)
        return was_dir, 0
    if os.path.realpath(target) == root_real:
        raise AreaError("nao e permitido excluir o diretorio raiz")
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
    raise AreaError("tipo de arquivo nao suportado")
