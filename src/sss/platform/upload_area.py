# -*- coding: utf-8 -*-
"""Operacoes POSIX em disco para o modulo Upload (Fase 2; sem BLOB no banco).

So biblioteca padrao, Python 3.6.0+, mypy estrito e <= 99 colunas.
Protege contra path traversal via os.path.realpath + os.path.commonpath, ignora symlinks
e arquivos temporarios (.sss_upload_tmp.*) e publica uploads de forma atomica no mesmo
filesystem via os.replace().
"""
import hashlib
import os
import re
import shutil
import stat
import uuid
from typing import BinaryIO, Iterator, List, NamedTuple, Optional, Tuple

CHUNK_BYTES = 1048576
TMP_PREFIX = ".sss_upload_tmp."
MAX_SUBPATH_DEPTH = 20
_RE_ENTRY_NAME = re.compile(r"^[^/\\\x00-\x1f\x7f]{1,255}$")

Entry = NamedTuple("Entry", [
    ("name", str),
    ("is_dir", bool),
    ("size", int),
    ("mtime", float),
])


class AreaError(Exception):
    """Erro de caminho, traversal, symlink ou tipo invalido no diretorio de Upload."""


class PathNotFound(AreaError):
    """Diretorio ou item nao encontrado no disco."""


class PermissionDenied(AreaError):
    """Usuario de SO sem permissao para ler/gravar no diretorio."""


class InvalidName(AreaError):
    """Nome de arquivo ou pasta fora das regras de seguranca."""


class FileExists(AreaError):
    """Arquivo ou pasta ja existe e substituicao nao foi confirmada."""


class TooLarge(AreaError):
    """Arquivo excedeu o limite configurado (upload_max_size_mb)."""


def ensure_base_dir(path: str) -> str:
    """Garante a existencia do diretorio base shared_base_dir (0o750)."""
    if not os.path.exists(path):
        os.makedirs(path, 0o750, exist_ok=True)
    return path


def validate_dir(path: str, need_write: bool = False) -> Optional[str]:
    """Valida existencia fisica (isdir) e permissoes SO (R_OK e W_OK opcional).

    Devolve None quando valido, ou codigo: 'NOT_FOUND', 'NO_READ', 'NO_WRITE'.
    """
    if not path or not os.path.isdir(path):
        return "NOT_FOUND"
    if not os.access(path, os.R_OK | os.X_OK):
        return "NO_READ"
    if need_write and not os.access(path, os.W_OK):
        return "NO_WRITE"
    return None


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
        raise AreaError("profundidade maxima de subpastas excedida")
    return tuple(parts)


def resolve_target(root: str, subpath: Optional[str] = None) -> Tuple[str, Tuple[str, ...]]:
    """Resolve root/subpath via os.path.realpath, garantindo permanencia estrita em root."""
    if not root or not os.path.isdir(root):
        raise PathNotFound("diretorio raiz inexistente")
    root_real = os.path.realpath(root)
    parts = normalize_subpath(subpath)
    candidate = root_real
    for part in parts:
        candidate = os.path.join(candidate, part)
        if os.path.islink(candidate):
            raise AreaError("link simbolico nao permitido no caminho")
    target_real = os.path.realpath(candidate)
    try:
        inside = os.path.commonpath([target_real, root_real]) == root_real
    except ValueError:
        inside = False
    if not inside:
        raise AreaError("tentativa de path traversal bloqueada")
    return target_real, parts


def list_dir(root: str, subpath: Optional[str] = None) -> Tuple[List[Entry], List[Entry]]:
    """Lista (subpastas, arquivos) regulares em root/subpath, sem symlinks nem temporarios."""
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
            st = os.lstat(full)
        except OSError:
            continue
        if stat.S_ISDIR(st.st_mode):
            folders.append(Entry(name, True, 0, st.st_mtime))
        elif stat.S_ISREG(st.st_mode):
            files.append(Entry(name, False, st.st_size, st.st_mtime))
    return folders, files


def create_folder(root: str, subpath: Optional[str], name: str) -> str:
    """Cria subpasta segura dentro de root/subpath."""
    clean = validate_entry_name(name)
    parent, _parts = resolve_target(root, subpath)
    if not os.path.isdir(parent):
        raise PathNotFound("pasta pai nao encontrada")
    if not os.access(parent, os.W_OK | os.X_OK):
        raise PermissionDenied("sem permissao de escrita na pasta")
    dest = os.path.join(parent, clean)
    if os.path.lexists(dest):
        raise FileExists(clean)
    os.mkdir(dest, 0o750)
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

    Retorna (bytes_escritos, sha256_hex, substituiu_existente).
    """
    clean = validate_entry_name(name)
    folder, _parts = resolve_target(root, subpath)
    if not os.path.isdir(folder):
        raise PathNotFound("pasta de destino nao encontrada")
    if not os.access(folder, os.W_OK | os.X_OK):
        raise PermissionDenied("sem permissao de escrita na pasta")
    final = os.path.join(folder, clean)
    existed = os.path.lexists(final)
    if existed:
        if not stat.S_ISREG(os.lstat(final).st_mode):
            raise AreaError("destino existente nao e arquivo regular")
        if not replace:
            raise FileExists(clean)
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
    """Abre arquivo regular em root/subpath sem seguir symlinks; devolve (stream, size)."""
    clean = validate_entry_name(name)
    folder, _parts = resolve_target(root, subpath)
    target = os.path.join(folder, clean)
    try:
        fd = os.open(target, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        raise PathNotFound("arquivo inexistente ou link")
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode):
        os.close(fd)
        raise AreaError("item nao e um arquivo regular")
    return os.fdopen(fd, "rb"), st.st_size


def tree_files(root: str, subpath: Optional[str] = None) -> Iterator[Tuple[str, str]]:
    """Itera (caminho_absoluto, nome_relativo) de arquivos regulares sob root/subpath."""
    folder, _parts = resolve_target(root, subpath)
    if not os.path.isdir(folder):
        raise PathNotFound("pasta nao encontrada")
    for base, dirs, names in os.walk(folder, followlinks=False):
        dirs[:] = sorted(
            d for d in dirs
            if not d.startswith(TMP_PREFIX) and not os.path.islink(os.path.join(base, d))
        )
        for name in sorted(names):
            if name.startswith(TMP_PREFIX):
                continue
            full = os.path.join(base, name)
            try:
                if not stat.S_ISREG(os.lstat(full).st_mode):
                    continue
            except OSError:
                continue
            rel = os.path.relpath(full, folder).replace(os.sep, "/")
            yield full, rel


def delete_entry(root: str, subpath: Optional[str], name: str) -> Tuple[bool, int]:
    """Remove arquivo regular ou subpasta dentro de root/subpath; devolve (eh_pasta, bytes)."""
    clean = validate_entry_name(name)
    folder, _parts = resolve_target(root, subpath)
    target = os.path.join(folder, clean)
    root_real = os.path.realpath(root)
    if os.path.realpath(target) == root_real:
        raise AreaError("nao e permitido excluir o diretorio raiz")
    try:
        st = os.lstat(target)
    except FileNotFoundError:
        raise PathNotFound("item nao encontrado")
    if stat.S_ISLNK(st.st_mode):
        raise AreaError("link simbolico nao pode ser removido pela interface")
    if stat.S_ISREG(st.st_mode):
        os.unlink(target)
        return False, st.st_size
    if stat.S_ISDIR(st.st_mode):
        total = 0
        for full, _rel in tree_files(root, "/".join(list(_parts) + [clean])):
            try:
                total += os.lstat(full).st_size
            except OSError:
                pass
        shutil.rmtree(target)
        return True, total
    raise AreaError("tipo de arquivo nao suportado")
