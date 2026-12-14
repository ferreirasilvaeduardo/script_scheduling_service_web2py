# -*- coding: utf-8 -*-
"""Operacoes POSIX em disco compartilhado para saidas de tickets (Fase 3; zero BLOB no banco).

So biblioteca padrao, Python 3.6.0+, mypy estrito e <= 99 colunas.
Localiza pastas ticket_<id> sob output_base_dir, lista arquivos regulares sem seguir
links simbolicos, protege contra path traversal e serve arquivos individuais ou .zip em
streaming sob demanda.
"""
import os
import re
import stat
import time
import zipfile
from typing import Any, BinaryIO, Iterator, List, NamedTuple, Optional, Sequence, Tuple

CHUNK_BYTES = 262144
NAME_MAX = 500
_ZIP64_FROM = 1 << 30
_MTIME_MIN = 315705600
_RE_SAFE_DIR = re.compile(r"^[a-z0-9-][a-z0-9._-]{0,199}$")
_RE_YEAR = re.compile(r"^\d{4}$")
_RE_TWO = re.compile(r"^\d{2}$")
_RE_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_RE_TICKET = re.compile(r"^ticket_([1-9]\d{0,9})$")

OutputFile = NamedTuple("OutputFile", [
    ("name", str),
    ("folder", str),
    ("base", str),
    ("size", int),
    ("mtime", float),
])

DiskTicket = NamedTuple("DiskTicket", [
    ("ticket_id", int),
    ("env_dir", str),
    ("script_dir", str),
    ("day", str),
    ("hour", str),
    ("minute", str),
    ("path", str),
    ("file_count", int),
    ("total_bytes", int),
    ("last_mtime", float),
])


class OutputAreaError(Exception):
    """Erro de caminho, traversal ou acesso na area de saidas em disco."""


class OutputNotFound(OutputAreaError):
    """Diretorio ou arquivo de saida inexistente no disco."""


class OutputInvalidPath(OutputAreaError):
    """Parametro de caminho ou nome de arquivo fora das regras de seguranca."""


def _inside(path: str, folder: str) -> bool:
    """True se path e a propria pasta ou esta abaixo dela (por componente)."""
    try:
        return os.path.commonpath([path, folder]) == folder
    except ValueError:
        return False


def _is_real_dir(path: str) -> bool:
    """True se path existe como diretorio real (sem seguir symlink)."""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISDIR(st.st_mode)


def is_base_available(base_dir: Optional[str]) -> bool:
    """True se output_base_dir existe como diretorio acessivel ao processo."""
    if not base_dir:
        return False
    return os.path.isdir(base_dir) and os.access(base_dir, os.R_OK | os.X_OK)


def _base_real(base_dir: Optional[str]) -> Optional[str]:
    if not is_base_available(base_dir):
        return None
    return os.path.realpath(str(base_dir))


def _is_safe_segment(segment: str, pattern: Optional[Any] = _RE_SAFE_DIR) -> bool:
    if not isinstance(segment, str) or not segment or segment in (".", ".."):
        return False
    if "/" in segment or "\\" in segment or "\x00" in segment:
        return False
    if pattern is not None and not pattern.fullmatch(segment):
        return False
    return True


def _walk_real_dirs(root: str, segments: Sequence[str]) -> Optional[str]:
    """Desce segmentos garantindo diretorios reais sem symlinks e dentro de root."""
    cur = root
    for seg in segments:
        if not _is_safe_segment(seg, None):
            return None
        cur = os.path.join(cur, seg)
        if not _is_real_dir(cur):
            return None
    real = os.path.realpath(cur)
    if not _inside(real, root):
        return None
    return real


def resolve_ticket_dir(
    base_dir: Optional[str],
    env_dir: str,
    script_dir: str,
    yyyy: str,
    mm: str,
    dd: str,
    hh: str,
    mi: str,
    ticket_id: int,
) -> Optional[str]:
    """Resolve <base_dir>/<env_dir>/<script_dir>/AAAA/MM/DD/HH/MI/ticket_<id> se existir."""
    base = _base_real(base_dir)
    if base is None:
        return None
    if (
        not _is_safe_segment(env_dir)
        or not _is_safe_segment(script_dir)
        or not _RE_YEAR.fullmatch(str(yyyy or ""))
        or not _RE_TWO.fullmatch(str(mm or ""))
        or not _RE_TWO.fullmatch(str(dd or ""))
        or not _RE_TWO.fullmatch(str(hh or ""))
        or not _RE_TWO.fullmatch(str(mi or ""))
    ):
        return None
    try:
        tid = int(ticket_id)
    except (TypeError, ValueError):
        return None
    if tid < 1:
        return None
    return _walk_real_dirs(
        base,
        (env_dir, script_dir, yyyy, mm, dd, hh, mi, "ticket_%d" % tid),
    )


def _iter_real_subdirs(
    parent: str,
    pattern: Optional[Any] = None,
) -> List[Tuple[str, str]]:
    """Lista (nome, caminho) dos subdiretorios reais (nao symlink) casando com pattern."""
    try:
        names = sorted(os.listdir(parent))
    except OSError:
        return []
    out = []  # type: List[Tuple[str, str]]
    for name in names:
        if name in (".", "..") or "/" in name or "\\" in name:
            continue
        if pattern is not None and not pattern.fullmatch(name):
            continue
        full = os.path.join(parent, name)
        if _is_real_dir(full):
            out.append((name, full))
    return out


def list_env_dirs(base_dir: Optional[str]) -> List[str]:
    """Lista pastas de ambiente reais existentes na raiz de saidas."""
    base = _base_real(base_dir)
    if base is None:
        return []
    return [name for name, _path in _iter_real_subdirs(base, _RE_SAFE_DIR)]


def summarize_ticket_dir(
    base_dir: Optional[str],
    ticket_dir: str,
) -> Tuple[int, int, Optional[float]]:
    """Retorna (quantidade_arquivos, total_bytes, ultimo_mtime) dos arquivos regulares."""
    files = list_ticket_files(base_dir, ticket_dir)
    if not files:
        return 0, 0, None
    total = sum(item.size for item in files)
    last_mtime = max(item.mtime for item in files)
    return len(files), total, last_mtime


def _verify_ticket_dir(base_dir: Optional[str], ticket_dir: str) -> str:
    base = _base_real(base_dir)
    if base is None or not ticket_dir:
        raise OutputNotFound("diretorio base de saidas indisponivel")
    if not _is_real_dir(ticket_dir):
        raise OutputNotFound("pasta de saida do ticket inexistente")
    real = os.path.realpath(ticket_dir)
    if real == base or not _inside(real, base):
        raise OutputInvalidPath("pasta de saida fora da raiz configurada")
    return real


def list_ticket_files(base_dir: Optional[str], ticket_dir: str) -> List[OutputFile]:
    """Lista arquivos regulares de ticket_dir sem seguir symlinks, ordenados por nome."""
    ticket_real = _verify_ticket_dir(base_dir, ticket_dir)
    items = []  # type: List[OutputFile]
    for root, dirs, names in os.walk(ticket_real, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(root, d)))
        for name in sorted(names):
            full = os.path.join(root, name)
            try:
                st = os.lstat(full)
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            rel = os.path.relpath(full, ticket_real).replace(os.sep, "/")
            folder, _sep, base_name = rel.rpartition("/")
            items.append(OutputFile(rel, folder, base_name, int(st.st_size), float(st.st_mtime)))
    items.sort(key=lambda item: item.name)
    return items


def find_ticket_dir_in_env(
    base_dir: Optional[str],
    env_dir: str,
    ticket_id: int,
) -> Optional[Tuple[str, str, str]]:
    """Procura ticket_<id> no ambiente sem seguir symlinks: (script_dir, dia_iso, path)."""
    base = _base_real(base_dir)
    if base is None or not _is_safe_segment(env_dir):
        return None
    try:
        tid = int(ticket_id)
    except (TypeError, ValueError):
        return None
    if tid < 1:
        return None
    env_path = _walk_real_dirs(base, (env_dir,))
    if env_path is None:
        return None
    target_name = "ticket_%d" % tid
    for scr_name, scr_path in _iter_real_subdirs(env_path, _RE_SAFE_DIR):
        for y_name, y_path in _iter_real_subdirs(scr_path, _RE_YEAR):
            for m_name, m_path in _iter_real_subdirs(y_path, _RE_TWO):
                for d_name, d_path in _iter_real_subdirs(m_path, _RE_TWO):
                    for h_name, h_path in _iter_real_subdirs(d_path, _RE_TWO):
                        for mi_name, mi_path in _iter_real_subdirs(h_path, _RE_TWO):
                            cand = os.path.join(mi_path, target_name)
                            if _is_real_dir(cand):
                                cand_real = os.path.realpath(cand)
                                if _inside(cand_real, base):
                                    day_iso = "%s-%s-%s" % (y_name, m_name, d_name)
                                    return scr_name, day_iso, cand_real
    return None


def scan_env_tickets(
    base_dir: Optional[str],
    env_dir: str,
    script_dir: Optional[str] = None,
    day: Optional[str] = None,
) -> List[DiskTicket]:
    """Varre <base_dir>/<env_dir> e devolve tickets com ao menos 1 arquivo regular."""
    base = _base_real(base_dir)
    if base is None or not _is_safe_segment(env_dir):
        return []
    if script_dir is not None and not _is_safe_segment(script_dir):
        return []
    day_y = day_m = day_d = None  # type: Optional[str]
    if day is not None:
        if not _RE_DAY.fullmatch(day):
            return []
        day_y, day_m, day_d = day[:4], day[5:7], day[8:10]
    env_path = _walk_real_dirs(base, (env_dir,))
    if env_path is None:
        return []
    found = []  # type: List[DiskTicket]
    scripts = ([(script_dir, os.path.join(env_path, script_dir))]
               if script_dir and _is_real_dir(os.path.join(env_path, script_dir))
               else ([] if script_dir else _iter_real_subdirs(env_path, _RE_SAFE_DIR)))
    for scr_name, scr_path in scripts:
        for y_name, y_path in _iter_real_subdirs(scr_path, _RE_YEAR):
            if day_y is not None and y_name != day_y:
                continue
            for m_name, m_path in _iter_real_subdirs(y_path, _RE_TWO):
                if day_m is not None and m_name != day_m:
                    continue
                for d_name, d_path in _iter_real_subdirs(m_path, _RE_TWO):
                    if day_d is not None and d_name != day_d:
                        continue
                    day_iso = "%s-%s-%s" % (y_name, m_name, d_name)
                    for h_name, h_path in _iter_real_subdirs(d_path, _RE_TWO):
                        for mi_name, mi_path in _iter_real_subdirs(h_path, _RE_TWO):
                            for t_name, t_path in _iter_real_subdirs(mi_path, _RE_TICKET):
                                match = _RE_TICKET.fullmatch(t_name)
                                if not match:
                                    continue
                                count, total_bytes, last_mtime = summarize_ticket_dir(base, t_path)
                                if count < 1 or last_mtime is None:
                                    continue
                                found.append(DiskTicket(
                                    int(match.group(1)), env_dir, scr_name, day_iso,
                                    h_name, mi_name, os.path.realpath(t_path),
                                    count, total_bytes, last_mtime,
                                ))
    return found


def validate_rel_name(rel_name: str) -> Tuple[str, ...]:
    """Valida e divide caminho relativo POSIX dentro da pasta do ticket (sem traversal)."""
    if (
        not isinstance(rel_name, str)
        or not rel_name
        or len(rel_name) > NAME_MAX
        or rel_name.startswith("/")
        or rel_name.endswith("/")
        or "\\" in rel_name
        or "\x00" in rel_name
    ):
        raise OutputInvalidPath("nome de arquivo de saida invalido")
    parts = rel_name.split("/")
    for seg in parts:
        if not seg or seg in (".", "..") or any(ord(c) < 32 or ord(c) == 127 for c in seg):
            raise OutputInvalidPath("segmento invalido no caminho da saida")
    return tuple(parts)


def _resolve_regular_path(base_dir: Optional[str], ticket_dir: str, rel_name: str) -> str:
    ticket_real = _verify_ticket_dir(base_dir, ticket_dir)
    parts = validate_rel_name(rel_name)
    cur = ticket_real
    for seg in parts[:-1]:
        cur = os.path.join(cur, seg)
        if not _is_real_dir(cur):
            raise OutputNotFound("subpasta de saida inexistente")
    cand = os.path.join(cur, parts[-1])
    try:
        st = os.lstat(cand)
    except OSError:
        raise OutputNotFound("arquivo de saida inexistente")
    if not stat.S_ISREG(st.st_mode):
        raise OutputNotFound("item nao e arquivo regular")
    cand_real = os.path.realpath(cand)
    if not _inside(cand_real, ticket_real):
        raise OutputInvalidPath("arquivo fora da pasta do ticket")
    return cand_real


def open_output_file(
    base_dir: Optional[str],
    ticket_dir: str,
    rel_name: str,
) -> Tuple[BinaryIO, int]:
    """Abre arquivo regular de saida sem seguir links e devolve (handle, size_bytes)."""
    cand_real = _resolve_regular_path(base_dir, ticket_dir, rel_name)
    try:
        fd = os.open(cand_real, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        raise OutputNotFound("arquivo de saida indisponivel")
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise OutputNotFound("item nao e arquivo regular")
        handle = os.fdopen(fd, "rb")
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        raise
    return handle, int(st.st_size)


def stream_file(handle: BinaryIO, chunk_bytes: int = CHUNK_BYTES) -> Iterator[bytes]:
    """Itera blocos do arquivo e fecha o descritor ao fim ou em cancelamento."""
    try:
        while True:
            part = handle.read(chunk_bytes)
            if not part:
                return
            yield part
    finally:
        try:
            handle.close()
        except OSError:
            pass


class _StreamBuffer(object):
    """Buffer de escrita em chunks para gerar ZipFile em streaming sem acumular em RAM."""

    def __init__(self) -> None:
        self._chunks = []  # type: List[bytes]

    def writable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return False

    def write(self, data: bytes) -> int:
        if data:
            self._chunks.append(bytes(data))
        return len(data)

    def flush(self) -> None:
        pass

    def drain(self) -> bytes:
        if not self._chunks:
            return b""
        out = b"".join(self._chunks)
        del self._chunks[:]
        return out


def stream_zip(
    base_dir: Optional[str],
    ticket_dir: str,
    files: Sequence[OutputFile],
    chunk_bytes: int = CHUNK_BYTES,
) -> Iterator[bytes]:
    """Gera .zip em streaming (ZIP_DEFLATED) diretamente dos arquivos em disco."""
    ticket_real = _verify_ticket_dir(base_dir, ticket_dir)
    buf = _StreamBuffer()  # type: Any
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for entry in files:
            try:
                handle, size = open_output_file(base_dir, ticket_real, entry.name)
            except OutputAreaError:
                continue
            with handle:
                st = os.fstat(handle.fileno())
                if not stat.S_ISREG(st.st_mode):
                    continue
                stamp = time.localtime(max(float(st.st_mtime), float(_MTIME_MIN)))[:6]
                info = zipfile.ZipInfo(entry.name, stamp)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o600 << 16
                with zf.open(info, "w", force_zip64=size >= _ZIP64_FROM) as dst:
                    while True:
                        part = handle.read(chunk_bytes)
                        if not part:
                            break
                        dst.write(part)
                        drained = buf.drain()
                        if drained:
                            yield drained
                drained = buf.drain()
                if drained:
                    yield drained
    tail = buf.drain()
    if tail:
        yield tail
