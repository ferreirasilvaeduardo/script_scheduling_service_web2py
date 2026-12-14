# -*- coding: utf-8 -*-
"""Operacoes POSIX em disco compartilhado para logs de tickets (Fase 4; zero CLOB no banco).

So biblioteca padrao, Python 3.6.0+, mypy estrito e <= 99 colunas.
Localiza ticket_<id>_*.log sob log_base_dir, protege contra path traversal e symlinks
(O_NOFOLLOW), le fatias por offset em bytes preservando UTF-8 e faz streaming para download.
"""
import os
import re
import stat
from typing import Any, BinaryIO, Iterator, List, Optional, Sequence, Tuple

CHUNK_BYTES = 65536
_RE_SAFE_DIR = re.compile(r"^[a-z0-9-][a-z0-9._-]{0,199}$")
_RE_YEAR = re.compile(r"^\d{4}$")
_RE_TWO = re.compile(r"^\d{2}$")
_INTERNAL_DIR = "internal"


class LogAreaError(Exception):
    """Erro de caminho, traversal ou acesso na area de logs em disco."""


class LogNotFound(LogAreaError):
    """Arquivo de log inexistente no disco."""


class LogInvalidPath(LogAreaError):
    """Parametro de caminho fora das regras de seguranca."""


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


def _is_real_file(path: str) -> bool:
    """True se path existe como arquivo regular (sem seguir symlink)."""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISREG(st.st_mode)


def is_base_available(base_dir: Optional[str]) -> bool:
    """True se log_base_dir existe como diretorio acessivel ao processo."""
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


def _valid_real_file(candidate: str, base: str) -> Optional[str]:
    if not _is_real_file(candidate):
        return None
    real = os.path.realpath(candidate)
    if real == base or not _inside(real, base):
        return None
    return real


def resolve_ticket_log(
    base_dir: Optional[str],
    env_dir: str,
    script_dir: str,
    yyyy: str,
    mm: str,
    dd: str,
    hh: str,
    mi: str,
    ticket_id: int,
    pid: Optional[int] = None,
) -> Optional[str]:
    """Resolve <base_dir>/<env_dir>/<script_dir>/AAAA/MM/DD/HH/MI/ticket_<id>_*.log."""
    base = _base_real(base_dir)
    if base is None:
        return None
    if (
        env_dir == _INTERNAL_DIR
        or not _is_safe_segment(env_dir)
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
    folder = _walk_real_dirs(base, (env_dir, script_dir, yyyy, mm, dd, hh, mi))
    if folder is None:
        return None
    if pid is not None and int(pid) > 0:
        found = _valid_real_file(os.path.join(folder, "ticket_%d_%d.log" % (tid, int(pid))), base)
        if found is not None:
            return found
    prefix = "ticket_%d_" % tid
    matches: List[Tuple[int, str]] = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        names = []
    for name in names:
        if name.startswith(prefix) and name.endswith(".log"):
            suf = name[len(prefix):-4]
            if suf.isdigit():
                valid = _valid_real_file(os.path.join(folder, name), base)
                if valid is not None:
                    matches.append((int(suf), valid))
    if matches:
        matches.sort()
        return matches[-1][1]
    return _valid_real_file(os.path.join(folder, "ticket_%d.log.parcial" % tid), base)


def _verify_log_file(base_dir: Optional[str], log_path: str) -> str:
    base = _base_real(base_dir)
    if base is None or not log_path:
        raise LogNotFound("diretorio base de logs indisponivel")
    if not _is_real_file(log_path):
        raise LogNotFound("arquivo de log do ticket inexistente")
    real = os.path.realpath(log_path)
    if real == base or not _inside(real, base):
        raise LogInvalidPath("caminho de log fora da raiz permitida")
    return real


def _trim_incomplete_utf8(raw: bytes) -> bytes:
    """Recua ate 3 bytes no fim da fatia quando houver caractere UTF-8 multibyte cortado."""
    total = len(raw)
    if total == 0 or raw[-1] < 0x80:
        return raw
    cont = 0
    idx = total - 1
    while idx >= 0 and cont < 3 and 0x80 <= raw[idx] <= 0xBF:
        cont += 1
        idx -= 1
    if idx < 0:
        return raw
    lead = raw[idx]
    if (lead & 0xE0) == 0xC0:
        expected = 2
    elif (lead & 0xF0) == 0xE0:
        expected = 3
    elif (lead & 0xF8) == 0xF0:
        expected = 4
    else:
        return raw
    if (total - idx) < expected and idx > 0:
        return raw[:idx]
    return raw


def read_slice(
    base_dir: Optional[str],
    log_path: str,
    offset_bytes: int,
    max_bytes: int,
) -> Tuple[bytes, int, bool]:
    """Le ate max_bytes a partir de offset_bytes sem cortar UTF-8; retorna (bytes, next, more)."""
    real = _verify_log_file(base_dir, log_path)
    off = max(0, int(offset_bytes))
    limit = max(1, int(max_bytes))
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(real, flags)
    except OSError as exc:
        raise LogNotFound("arquivo de log inacessivel: %s" % exc)
    chunks: List[bytes] = []
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise LogInvalidPath("log precisa ser arquivo regular")
        size = int(st.st_size)
        if off >= size:
            return b"", off, False
        os.lseek(fd, off, os.SEEK_SET)
        remaining = min(limit, size - off)
        while remaining > 0:
            part = os.read(fd, remaining)
            if not part:
                break
            chunks.append(part)
            remaining -= len(part)
    finally:
        os.close(fd)
    raw = b"".join(chunks)
    if off + len(raw) < size:
        raw = _trim_incomplete_utf8(raw)
    next_offset = off + len(raw)
    return raw, next_offset, next_offset < size


def open_log_file(base_dir: Optional[str], log_path: str) -> Tuple[BinaryIO, int]:
    """Abre o log regular para leitura binaria em streaming com protecao O_NOFOLLOW."""
    real = _verify_log_file(base_dir, log_path)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(real, flags)
    except OSError as exc:
        raise LogNotFound("arquivo de log inacessivel: %s" % exc)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise LogInvalidPath("log precisa ser arquivo regular")
        size = int(st.st_size)
        handle = os.fdopen(fd, "rb")
        return handle, size
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        raise


def stream_bytes(handle: BinaryIO, chunk_bytes: int = CHUNK_BYTES) -> Iterator[bytes]:
    """Gera o conteudo de um arquivo aberto em blocos binarios, fechando no fim."""
    size = max(1, int(chunk_bytes))
    try:
        while True:
            part = handle.read(size)
            if not part:
                break
            yield part
    finally:
        handle.close()
