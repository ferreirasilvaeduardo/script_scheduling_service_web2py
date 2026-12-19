# -*- coding: utf-8 -*-
"""Operacoes POSIX em disco para o modulo Arquivos de Scripts (MANAGE_SCRIPT_FILES).

So biblioteca padrao, Python 3.6.0+, mypy estrito e <= 99 colunas.
Opera sobre script_base_dir (por padrao <RAIZ>/scripts_ambiente/) suportando subpastas,
symlinks e pontos de montagem seguros, upload multiplo atomico (.sss_upload_tmp.<uuid>),
versionamento automatico em .bkp/<arquivo>.AAAAMMDD_HHMMSS, visualizacao segura de texto
ate 512 KiB, download em streaming e exclusao segura sem apagar alvos de symlinks.
"""
import datetime
import errno
import hashlib
import os
import re
import shutil
import stat
import uuid
from typing import Any, BinaryIO, Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

from sss.platform.os_platform.posix import SYSTEM_DIRS

CHUNK_BYTES = 1048576
TMP_PREFIX = ".sss_upload_tmp."
BACKUP_DIR_NAME = ".bkp"
MAX_SUBPATH_DEPTH = 20
VIEW_MAX_BYTES = 512 * 1024
MIN_FILE_MODE = 0o750

_RE_ENTRY_NAME = re.compile(r"^[^/\\\x00-\x1f\x7f]{1,255}$")
_RE_BACKUP_NAME = re.compile(r"^(.+)\.(\d{8}_\d{6}(?:_\d+)?)$")

APP_DIR = os.path.realpath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..")
)
_APP_FORBIDDEN_SUBDIRS = (
    "instance", "src", "bin", "scripts", ".git", "docs", "tests", "tools",
)

Entry = NamedTuple("Entry", [
    ("name", str),
    ("is_dir", bool),
    ("size", int),
    ("mtime", float),
    ("is_link", bool),
    ("mode", int),
])

BackupEntry = NamedTuple("BackupEntry", [
    ("name", str),
    ("original_name", str),
    ("timestamp", str),
    ("size", int),
    ("mtime", float),
])


class ScriptAreaError(Exception):
    """Erro de caminho, traversal, destino restrito ou operacao em scripts_ambiente."""


class PathNotFound(ScriptAreaError):
    """Diretorio, arquivo ou backup nao encontrado no disco."""


class PermissionDenied(ScriptAreaError):
    """Usuario de SO sem permissao para ler ou gravar no destino."""


class InvalidName(ScriptAreaError):
    """Nome de arquivo, pasta ou backup fora das regras de seguranca."""


class FileExists(ScriptAreaError):
    """Arquivo, pasta ou symlink ja existe no destino."""

    def __init__(
        self,
        message: str = "",
        is_link: bool = False,
        broken_link: bool = False,
    ) -> None:
        super(FileExists, self).__init__(message)
        self.is_link = is_link
        self.broken_link = broken_link


class TooLarge(ScriptAreaError):
    """Arquivo excedeu o limite configurado ([storage] script_upload_max_size_mb)."""


class NotTextFile(ScriptAreaError):
    """Arquivo binario ou fora dos limites da visualizacao somente leitura."""


class DepthExceeded(ScriptAreaError):
    """Caminho ou pasta nova alem de MAX_SUBPATH_DEPTH niveis de subpastas."""


def _inside(path: str, folder: str) -> bool:
    """True se path e a propria pasta ou esta abaixo dela (por componente)."""
    try:
        return os.path.commonpath([path, folder]) == folder
    except ValueError:
        return False


def _map_os_error(exc: OSError, fallback: str) -> ScriptAreaError:
    if exc.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
        return PermissionDenied(fallback)
    if exc.errno == errno.ENOENT:
        return PathNotFound(fallback)
    return ScriptAreaError("%s (%s)" % (fallback, exc))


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
    if _inside(target, var_dir):
        return False
    return True


def _check_safe_target(path: str) -> str:
    """Resolve os.path.realpath(path) e recusa destinos sensiveis do SO ou da aplicacao."""
    target = os.path.realpath(path)
    if not is_safe_target(target):
        raise ScriptAreaError("destino em diretorio restrito do sistema ou da aplicacao")
    return target


def ensure_base_dir(path: str) -> str:
    """Garante a existencia de script_base_dir (0o750) quando ele ainda nao existe."""
    norm = os.path.abspath(os.path.normpath(path))
    if not is_safe_target(norm):
        raise ScriptAreaError("script_base_dir em diretorio restrito do sistema ou da aplicacao")
    if not os.path.exists(norm):
        try:
            os.makedirs(norm, 0o750, exist_ok=True)
            os.chmod(norm, 0o750)
        except OSError as exc:
            raise _map_os_error(exc, "sem permissao para criar script_base_dir")
    return norm


def validate_entry_name(name: str) -> str:
    """Valida nome de arquivo ou pasta (aceita ocultos e qualquer extensao; reserva .bkp)."""
    if not isinstance(name, str):
        raise InvalidName("nome invalido")
    clean = name.strip()
    if (
        not clean
        or clean in (".", "..", BACKUP_DIR_NAME)
        or clean.startswith(TMP_PREFIX)
    ):
        raise InvalidName("nome reservado ou vazio")
    if not _RE_ENTRY_NAME.fullmatch(clean):
        raise InvalidName("nome contem caracteres invalidos")
    return clean


def validate_backup_name(name: str) -> Tuple[str, str, str]:
    """Valida nome de backup (<arquivo>.AAAAMMDD_HHMMSS[_n]) e devolve (clean, orig, ts)."""
    if not isinstance(name, str):
        raise InvalidName("nome de backup invalido")
    clean = name.strip()
    if (
        not clean
        or clean in (".", "..", BACKUP_DIR_NAME)
        or clean.startswith(TMP_PREFIX)
        or not _RE_ENTRY_NAME.fullmatch(clean)
    ):
        raise InvalidName("nome de backup invalido")
    match = _RE_BACKUP_NAME.fullmatch(clean)
    if not match:
        raise InvalidName("formato de backup invalido")
    orig = validate_entry_name(match.group(1))
    return clean, orig, match.group(2)


def normalize_subpath(subpath: Optional[str]) -> Tuple[str, ...]:
    """Normaliza subpath relativo em tupla de segmentos seguros (sem traversal nem .bkp)."""
    if not subpath:
        return ()
    raw = str(subpath).strip().strip("/")
    if not raw:
        return ()
    parts = []  # type: List[str]
    for seg in raw.split("/"):
        if not seg or seg in (".", "..") or "\\" in seg:
            raise ScriptAreaError("subpath invalido")
        parts.append(validate_entry_name(seg))
    if len(parts) > MAX_SUBPATH_DEPTH:
        raise DepthExceeded("profundidade maxima de subpastas excedida")
    return tuple(parts)


def join_rel_path(parts: Tuple[str, ...], name: Optional[str] = None) -> str:
    """Monta caminho relativo POSIX normalizado dentro de script_base_dir."""
    items = list(parts)
    if name:
        items.append(name)
    return "/".join(items)


def resolve_target(root: str, subpath: Optional[str] = None) -> Tuple[str, Tuple[str, ...]]:
    """Resolve root/subpath seguindo symlinks seguros, sem traversal nem pastas restritas."""
    if not root or not os.path.isdir(root):
        raise PathNotFound("diretorio raiz de scripts inexistente")
    root_real = _check_safe_target(root)
    parts = normalize_subpath(subpath)
    candidate = root_real
    for part in parts:
        candidate = os.path.join(candidate, part)
        _check_safe_target(candidate)
    target_real = _check_safe_target(candidate)
    if not os.path.isdir(target_real):
        raise PathNotFound("subpasta nao encontrada")
    return target_real, parts


def _backup_counts(folder: str) -> Dict[str, int]:
    """Conta versoes de backup em <folder>/.bkp/ agrupadas por nome de arquivo original."""
    counts = {}  # type: Dict[str, int]
    bkp_dir = os.path.join(folder, BACKUP_DIR_NAME)
    try:
        lst = os.lstat(bkp_dir)
    except OSError:
        return counts
    if stat.S_ISLNK(lst.st_mode) or not stat.S_ISDIR(lst.st_mode):
        return counts
    try:
        names = os.listdir(bkp_dir)
    except OSError:
        return counts
    for entry in names:
        try:
            _clean, orig, _ts = validate_backup_name(entry)
        except InvalidName:
            continue
        full = os.path.join(bkp_dir, entry)
        try:
            st = os.lstat(full)
        except OSError:
            continue
        if stat.S_ISREG(st.st_mode):
            counts[orig] = counts.get(orig, 0) + 1
    return counts


def list_dir(
    root: str,
    subpath: Optional[str] = None,
) -> Tuple[List[Entry], List[Entry], Dict[str, int]]:
    """Lista (subpastas, arquivos, contagem_backups) em root/subpath.

    Oculta .sss_upload_tmp.* e .bkp da listagem principal; ignora links quebrados e
    destinos restritos.
    """
    target, _parts = resolve_target(root, subpath)
    if not os.access(target, os.R_OK | os.X_OK):
        raise PermissionDenied("sem permissao de leitura na pasta")
    folders = []  # type: List[Entry]
    files = []  # type: List[Entry]
    try:
        names = sorted(os.listdir(target), key=lambda x: x.lower())
    except OSError as exc:
        raise _map_os_error(exc, "sem permissao de leitura na pasta")
    for name in names:
        if name.startswith(TMP_PREFIX) or name == BACKUP_DIR_NAME:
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
        mode = stat.S_IMODE(st.st_mode)
        if stat.S_ISDIR(st.st_mode):
            folders.append(Entry(name, True, 0, st.st_mtime, is_link, mode))
        elif stat.S_ISREG(st.st_mode):
            files.append(Entry(name, False, st.st_size, st.st_mtime, is_link, mode))
    return folders, files, _backup_counts(target)


def create_folder(root: str, subpath: Optional[str], name: str) -> str:
    """Cria subpasta segura dentro de root/subpath com permissao 0o750."""
    clean = validate_entry_name(name)
    parent, parts = resolve_target(root, subpath)
    if len(parts) >= MAX_SUBPATH_DEPTH:
        raise DepthExceeded("pasta nova passaria do limite de subpastas")
    if not os.access(parent, os.W_OK | os.X_OK):
        raise PermissionDenied("sem permissao de escrita na pasta")
    dest = os.path.join(parent, clean)
    if os.path.lexists(dest):
        raise FileExists(clean, is_link=os.path.islink(dest))
    try:
        os.mkdir(dest, 0o750)
        os.chmod(dest, 0o750)
    except OSError as exc:
        if exc.errno == errno.EEXIST:
            raise FileExists(clean, is_link=os.path.islink(dest))
        raise _map_os_error(exc, "nao foi possivel criar a pasta")
    return dest


def check_conflicts(
    root: str,
    subpath: Optional[str],
    filenames: List[str],
    allow_replace: bool,
) -> List[str]:
    """Pre-valida um lote de nomes para envio atomico tudo-ou-nada.

    Recusa nomes repetidos no proprio lote, symlinks existentes (mesmo com replace=True)
    e retorna os nomes regulares ja existentes quando allow_replace=False.
    """
    cleaned = []  # type: List[str]
    seen = set()  # type: Set[str]
    for raw in filenames:
        clean = validate_entry_name(raw)
        if clean in seen:
            raise InvalidName("arquivo duplicado no mesmo envio: %s" % clean)
        seen.add(clean)
        cleaned.append(clean)

    folder, _parts = resolve_target(root, subpath)
    if not os.access(folder, os.W_OK | os.X_OK):
        raise PermissionDenied("sem permissao de escrita na pasta de destino")

    conflicts = []  # type: List[str]
    for clean in cleaned:
        dst = os.path.join(folder, clean)
        if not os.path.lexists(dst):
            continue
        lst = os.lstat(dst)
        if stat.S_ISLNK(lst.st_mode):
            raise FileExists(
                clean,
                is_link=True,
                broken_link=not os.path.exists(dst),
            )
        if not stat.S_ISREG(lst.st_mode):
            raise ScriptAreaError("destino existente nao e arquivo regular: %s" % clean)
        if not allow_replace:
            conflicts.append(clean)
    return conflicts


def _target_mode(existing_mode: Optional[int]) -> int:
    """Aplica 0o750 em novo; na sobrescrita eleva >= 0o750 e remove escrita para outros."""
    if existing_mode is None:
        return MIN_FILE_MODE
    return ((existing_mode & 0o777) | MIN_FILE_MODE) & ~0o002


def _ensure_backup_dir(folder: str) -> str:
    bkp_dir = os.path.join(folder, BACKUP_DIR_NAME)
    if os.path.lexists(bkp_dir):
        lst = os.lstat(bkp_dir)
        if stat.S_ISLNK(lst.st_mode) or not stat.S_ISDIR(lst.st_mode):
            raise ScriptAreaError("pasta de backup .bkp invalida")
        if not os.access(bkp_dir, os.W_OK | os.X_OK):
            raise PermissionDenied("sem permissao de escrita na pasta .bkp")
        return bkp_dir
    try:
        os.mkdir(bkp_dir, 0o750)
        os.chmod(bkp_dir, 0o750)
    except OSError as exc:
        if exc.errno != errno.EEXIST:
            raise _map_os_error(exc, "nao foi possivel criar a pasta .bkp")
    return bkp_dir


def _move_to_backup(
    folder: str,
    parts: Tuple[str, ...],
    filename: str,
    timestamp: Optional[str] = None,
) -> Tuple[str, str]:
    """Move <folder>/<filename> para <folder>/.bkp/<filename>.AAAAMMDD_HHMMSS[_n]."""
    bkp_dir = _ensure_backup_dir(folder)
    ts = timestamp or datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    candidate = "%s.%s" % (filename, ts)
    suffix = 1
    while os.path.lexists(os.path.join(bkp_dir, candidate)):
        candidate = "%s.%s_%d" % (filename, ts, suffix)
        suffix += 1
    src = os.path.join(folder, filename)
    dst = os.path.join(bkp_dir, candidate)
    try:
        os.replace(src, dst)
    except OSError as exc:
        raise _map_os_error(exc, "nao foi possivel mover versao anterior para .bkp")
    prefix = join_rel_path(parts)
    if prefix:
        rel_bkp = "%s/%s/%s" % (prefix, BACKUP_DIR_NAME, candidate)
    else:
        rel_bkp = "%s/%s" % (BACKUP_DIR_NAME, candidate)
    return candidate, rel_bkp


def _stream_to_temp(
    folder: str,
    filename: str,
    source: BinaryIO,
    max_bytes: int,
) -> Tuple[str, int, str]:
    """Grava stream em arquivo temporario com O_EXCL | O_NOFOLLOW e calcula SHA-256."""
    tmp_path = os.path.join(folder, "%s%s" % (TMP_PREFIX, uuid.uuid4().hex))
    try:
        fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except OSError as exc:
        raise _map_os_error(exc, "sem permissao para gravar arquivo temporario")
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
                    raise TooLarge(filename)
                digest.update(chunk)
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
    return tmp_path, size, digest.hexdigest()


def save_file_atomic(
    root: str,
    subpath: Optional[str],
    filename: str,
    source: BinaryIO,
    max_bytes: int,
    replace: bool = False,
    timestamp: Optional[str] = None,
) -> Dict[str, Any]:
    """Grava arquivo atomicamente; em sobrescrita confirmada salva versao anterior em .bkp/."""
    clean = validate_entry_name(filename)
    folder, parts = resolve_target(root, subpath)
    if not os.access(folder, os.W_OK | os.X_OK):
        raise PermissionDenied("sem permissao de escrita na pasta")

    final = os.path.join(folder, clean)
    existing_mode = None  # type: Optional[int]
    existed = os.path.lexists(final)
    if existed:
        lst = os.lstat(final)
        if stat.S_ISLNK(lst.st_mode):
            raise FileExists(clean, is_link=True, broken_link=not os.path.exists(final))
        if not stat.S_ISREG(lst.st_mode):
            raise ScriptAreaError("destino existente nao e arquivo regular")
        if not replace:
            raise FileExists(clean)
        existing_mode = stat.S_IMODE(lst.st_mode)

    tmp_path, size, sha256_hex = _stream_to_temp(folder, clean, source, max_bytes)
    target_mode = _target_mode(existing_mode)
    backup_name = None  # type: Optional[str]
    backup_rel_path = None  # type: Optional[str]
    try:
        os.chmod(tmp_path, target_mode)
        if os.path.lexists(final):
            lst_now = os.lstat(final)
            if stat.S_ISLNK(lst_now.st_mode):
                raise FileExists(clean, is_link=True, broken_link=not os.path.exists(final))
            if not replace:
                raise FileExists(clean)
            if not stat.S_ISREG(lst_now.st_mode):
                raise ScriptAreaError("destino existente nao e arquivo regular")
            target_mode = _target_mode(stat.S_IMODE(lst_now.st_mode))
            os.chmod(tmp_path, target_mode)
            backup_name, backup_rel_path = _move_to_backup(
                folder, parts, clean, timestamp=timestamp
            )
        os.replace(tmp_path, final)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise

    return {
        "name": clean,
        "rel_path": join_rel_path(parts, clean),
        "size": size,
        "sha256": sha256_hex,
        "replaced": backup_name is not None,
        "backup_name": backup_name,
        "backup_rel_path": backup_rel_path,
        "mode": target_mode,
    }


def list_backups(
    root: str,
    subpath: Optional[str] = None,
    filename: Optional[str] = None,
) -> List[BackupEntry]:
    """Lista backups em <root>/<subpath>/.bkp/ (ordenados do mais recente ao mais antigo)."""
    folder, _parts = resolve_target(root, subpath)
    target_orig = validate_entry_name(filename) if filename else None
    bkp_dir = os.path.join(folder, BACKUP_DIR_NAME)
    if not os.path.lexists(bkp_dir):
        return []
    lst = os.lstat(bkp_dir)
    if stat.S_ISLNK(lst.st_mode) or not stat.S_ISDIR(lst.st_mode):
        raise ScriptAreaError("pasta .bkp invalida")
    if not os.access(bkp_dir, os.R_OK | os.X_OK):
        raise PermissionDenied("sem permissao de leitura na pasta .bkp")

    entries = []  # type: List[BackupEntry]
    for name in os.listdir(bkp_dir):
        try:
            clean, orig, ts = validate_backup_name(name)
        except InvalidName:
            continue
        if target_orig is not None and orig != target_orig:
            continue
        full = os.path.join(bkp_dir, clean)
        try:
            st = os.lstat(full)
        except OSError:
            continue
        if stat.S_ISREG(st.st_mode):
            entries.append(BackupEntry(clean, orig, ts, st.st_size, st.st_mtime))
    entries.sort(key=lambda e: (e.mtime, e.name), reverse=True)
    return entries


def open_backup_for_read(
    root: str,
    subpath: Optional[str],
    backup_name: str,
) -> Tuple[str, BinaryIO, int]:
    """Abre um arquivo regular dentro de <folder>/.bkp/ sem seguir links simbolicos."""
    clean, _orig, _ts = validate_backup_name(backup_name)
    folder, _parts = resolve_target(root, subpath)
    bkp_dir = os.path.join(folder, BACKUP_DIR_NAME)
    try:
        lst_dir = os.lstat(bkp_dir)
    except OSError:
        raise PathNotFound("backup nao encontrado")
    if stat.S_ISLNK(lst_dir.st_mode) or not stat.S_ISDIR(lst_dir.st_mode):
        raise ScriptAreaError("pasta .bkp invalida")
    target = os.path.join(bkp_dir, clean)
    flags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(target, flags)
    except OSError as exc:
        raise _map_os_error(exc, "backup nao encontrado ou inacessivel")
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode):
        os.close(fd)
        raise ScriptAreaError("backup nao e arquivo regular")
    return clean, os.fdopen(fd, "rb"), st.st_size


def restore_backup(
    root: str,
    subpath: Optional[str],
    backup_name: str,
    timestamp: Optional[str] = None,
) -> Dict[str, Any]:
    """Restaura backup de .bkp/ movendo a versao atual (se existir) para .bkp/."""
    clean, orig, _ts = validate_backup_name(backup_name)
    folder, parts = resolve_target(root, subpath)
    if not os.access(folder, os.W_OK | os.X_OK):
        raise PermissionDenied("sem permissao de escrita na pasta")

    dst = os.path.join(folder, orig)
    existing_mode = None  # type: Optional[int]
    if os.path.lexists(dst):
        lst = os.lstat(dst)
        if stat.S_ISLNK(lst.st_mode):
            raise FileExists(orig, is_link=True, broken_link=not os.path.exists(dst))
        if not stat.S_ISREG(lst.st_mode):
            raise ScriptAreaError("destino existente nao e arquivo regular")
        existing_mode = stat.S_IMODE(lst.st_mode)

    _bkp_name, bkp_handle, bkp_size = open_backup_for_read(root, subpath, clean)
    try:
        tmp_path, size, sha256_hex = _stream_to_temp(
            folder, orig, bkp_handle, max(bkp_size + 1, 1)
        )
    finally:
        bkp_handle.close()

    target_mode = _target_mode(existing_mode)
    current_backup_rel = None  # type: Optional[str]
    try:
        if os.path.lexists(dst):
            lst_now = os.lstat(dst)
            if stat.S_ISLNK(lst_now.st_mode):
                raise FileExists(orig, is_link=True, broken_link=not os.path.exists(dst))
            if not stat.S_ISREG(lst_now.st_mode):
                raise ScriptAreaError("destino existente nao e arquivo regular")
            target_mode = _target_mode(stat.S_IMODE(lst_now.st_mode))
            _bkp, current_backup_rel = _move_to_backup(folder, parts, orig, timestamp=timestamp)
        os.chmod(tmp_path, target_mode)
        os.replace(tmp_path, dst)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise

    return {
        "name": orig,
        "rel_path": join_rel_path(parts, orig),
        "restored_from": clean,
        "backup_rel_path": current_backup_rel,
        "size": size,
        "sha256": sha256_hex,
    }


def open_for_read(
    root: str,
    subpath: Optional[str],
    name: str,
) -> Tuple[str, BinaryIO, int]:
    """Abre arquivo regular em root/subpath; devolve (nome, stream, bytes)."""
    clean = validate_entry_name(name)
    folder, _parts = resolve_target(root, subpath)
    target = os.path.join(folder, clean)
    target_real = _check_safe_target(target)
    try:
        st_pre = os.lstat(target_real)
    except OSError as exc:
        raise _map_os_error(exc, "arquivo inexistente ou inacessivel")
    if not stat.S_ISREG(st_pre.st_mode):
        raise ScriptAreaError("item nao e um arquivo regular")
    flags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(target_real, flags)
    except OSError as exc:
        raise _map_os_error(exc, "arquivo inexistente ou inacessivel")
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode):
        os.close(fd)
        raise ScriptAreaError("item nao e um arquivo regular")
    return clean, os.fdopen(fd, "rb"), st.st_size


def read_text_preview(
    root: str,
    subpath: Optional[str],
    name: str,
    max_bytes: int = VIEW_MAX_BYTES,
) -> Dict[str, Any]:
    """Le ate max_bytes (padrao 512 KiB) de arquivo de texto UTF-8 sem executar nem alterar."""
    clean, handle, size = open_for_read(root, subpath, name)
    parts = normalize_subpath(subpath)
    try:
        if size > max_bytes:
            raise NotTextFile(
                u"Arquivo acima do limite de visualização (%d KiB); use Baixar."
                % (max_bytes // 1024)
            )
        raw = handle.read(max_bytes + 1)
    finally:
        handle.close()
    if len(raw) > max_bytes:
        raise NotTextFile(
            u"Arquivo acima do limite de visualização (%d KiB); use Baixar."
            % (max_bytes // 1024)
        )
    if b"\x00" in raw:
        raise NotTextFile(u"Arquivo binário não pode ser visualizado; use Baixar.")
    return {
        "name": clean,
        "rel_path": join_rel_path(parts, clean),
        "size": len(raw),
        "content": raw.decode("utf-8", "replace"),
    }


def iter_zip_entries(root: str, subpath: Optional[str] = None) -> Iterator[Tuple[str, str]]:
    """Itera (caminho_real, arcname_relativo) sem .bkp e .sss_upload_tmp."""
    folder, _parts = resolve_target(root, subpath)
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
            if name.startswith(TMP_PREFIX) or name == BACKUP_DIR_NAME:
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
    """Remove arquivo, pasta ou symlink (apenas os.unlink em links); devolve (eh_pasta, bytes)."""
    clean = validate_entry_name(name)
    folder, _parts = resolve_target(root, subpath)
    if not os.access(folder, os.W_OK | os.X_OK):
        raise PermissionDenied("sem permissao de escrita na pasta")
    target = os.path.join(folder, clean)
    root_real = os.path.realpath(root)
    try:
        st = os.lstat(target)
    except OSError as exc:
        raise _map_os_error(exc, "item nao encontrado")
    if stat.S_ISLNK(st.st_mode):
        was_dir = os.path.isdir(target)
        try:
            os.unlink(target)
        except OSError as exc:
            raise _map_os_error(exc, "nao foi possivel remover o link simbolico")
        return was_dir, 0
    if os.path.realpath(target) == root_real:
        raise ScriptAreaError("nao e permitido excluir a pasta raiz de scripts")
    if stat.S_ISREG(st.st_mode):
        try:
            os.unlink(target)
        except OSError as exc:
            raise _map_os_error(exc, "nao foi possivel excluir o arquivo")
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
        try:
            shutil.rmtree(target)
        except OSError as exc:
            raise _map_os_error(exc, "nao foi possivel excluir a pasta")
        return True, total
    raise ScriptAreaError("tipo de arquivo nao suportado")
