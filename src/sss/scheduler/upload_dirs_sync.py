# -*- coding: utf-8 -*-
"""Sincronizacao atomica de var/<agent_id>/upload_dirs.env com backup e retencao em .bkp/."""
import datetime
import hashlib
import logging
import os
import re
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from sss.platform import os_platform, upload_area
from sss.scheduler import env_builder

_log = logging.getLogger("sss_scheduler")

BACKUP_DIR_NAME = ".bkp"
BACKUP_PREFIX = "upload_dirs_"
BACKUP_SUFFIX = ".env"
DEFAULT_MAX_BACKUPS = 100
DEFAULT_SYNC_INTERVAL_S = 30
RE_BACKUP_NAME = re.compile(r"^upload_dirs_(\d{8}_\d{6})_(\d+)(?:_(\d+))?\.env$")
# Pasta de entrada do script (admin_scripts_service.UPLOAD_DIR_PREFIX): a única que o agente
# cria sozinho, quando o cadastro veio direto do banco e a pasta ainda não existe (README §8.15).
AUTO_CREATE_PREFIX = "SSS_ENTRADA_"


class SyncResult(object):
    """Resultado de uma execucao de sincronizacao de upload_dirs.env."""

    __slots__ = (
        "file_path",
        "changed",
        "backup_path",
        "pruned",
        "missing_codes",
        "error",
    )

    def __init__(
        self,
        file_path: str,
        changed: bool,
        backup_path: Optional[str],
        pruned: int,
        missing_codes: Tuple[str, ...],
        error: Optional[str] = None,
    ) -> None:
        self.file_path = file_path
        self.changed = changed
        self.backup_path = backup_path
        self.pruned = pruned
        self.missing_codes = missing_codes
        self.error = error


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _inside(path: str, root: str) -> bool:
    return path.startswith(root.rstrip(os.sep) + os.sep)


def auto_create_target(code: str, raw_path: str, shared_base_dir: str) -> Optional[str]:
    """Pasta real que o agente pode criar para o diretório, ou None (README §8.15).

    Só a pasta de entrada do script (SSS_ENTRADA_*) com caminho relativo, cujo caminho real
    (realpath, que segue links e resolve '..') fica dentro do shared_base_dir real e fora dos
    destinos restritos do SO e do SSS (upload_area.is_safe_target). Caminho absoluto,
    traversal ou link para fora: None.
    """
    if not code.startswith(AUTO_CREATE_PREFIX) or os.path.isabs(raw_path):
        return None
    base_real = os.path.realpath(shared_base_dir)
    target = os.path.realpath(os.path.join(base_real, raw_path))
    if not _inside(target, base_real) or not upload_area.is_safe_target(target):
        return None
    return target


def _auto_create(code: str, raw_path: str, shared_base_dir: str, log: Any) -> None:
    """Cria a pasta de entrada ausente (0750); falha só vira aviso, sem derrubar o laço."""
    target = auto_create_target(code, raw_path, shared_base_dir)
    if target is None:
        return
    try:
        upload_area.create_root_dir(target)
    except (OSError, upload_area.AreaError) as exc:
        log.warning(
            "não foi possível criar o diretório de entrada (code=%s path=%s): %s",
            code,
            target,
            exc.__class__.__name__,
            extra={"action": "UPLOAD_SYNC"},
        )
        return
    log.info(
        "diretório de entrada criado pelo agente (code=%s path=%s, 0750)",
        code,
        target,
        extra={"action": "UPLOAD_SYNC"},
    )


def resolve_active_upload_dirs(
    rows: Iterable[Dict[str, Any]],
    shared_base_dir: str,
    logger: Any = None,
) -> Tuple[List[Dict[str, str]], Tuple[str, ...]]:
    """Resolve caminhos de tbsss_upload_dirs contra shared_base_dir, omitindo ausentes.

    A pasta de entrada do script (SSS_ENTRADA_*, relativa e dentro do shared_base_dir) ausente é
    criada antes da conferência (auto_create_target); as demais ausentes só geram aviso
    (README §8.15)."""
    resolved = []  # type: List[Dict[str, str]]
    missing = []  # type: List[str]
    log = logger or _log
    for row in rows:
        code = str(row.get("code") or "").strip().upper()
        raw_path = str(row.get("path") or "").strip()
        if not code or not raw_path:
            continue
        full_path = (
            raw_path
            if os.path.isabs(raw_path)
            else os.path.normpath(os.path.join(shared_base_dir, raw_path))
        )
        if not os.path.isdir(full_path):
            _auto_create(code, raw_path, shared_base_dir, log)
        if not os.path.isdir(full_path):
            log.warning(
                "diretorio de upload ativo ausente no disco; omitido de %s "
                "(code=%s path=%s)",
                env_builder.UPLOAD_DIRS_FILENAME,
                code,
                full_path,
                extra={"action": "UPLOAD_SYNC"},
            )
            missing.append(code)
            continue
        resolved.append({"code": code, "path": full_path})
    return resolved, tuple(missing)


def _ensure_backup_dir(bkp_dir: str, plat: Any) -> None:
    if os.path.lexists(bkp_dir):
        if os.path.islink(bkp_dir) or not os.path.isdir(bkp_dir):
            raise OSError("caminho de backup invalido: %s" % bkp_dir)
        os.chmod(bkp_dir, 0o700)
        return
    if hasattr(plat, "ensure_dir"):
        plat.ensure_dir(bkp_dir, 0o700)
    else:
        os.makedirs(bkp_dir, mode=0o700, exist_ok=True)
        os.chmod(bkp_dir, 0o700)


def _next_backup_path(bkp_dir: str, now_wall: float, proc_pid: int) -> str:
    ts = datetime.datetime.fromtimestamp(now_wall).strftime("%Y%m%d_%H%M%S")
    base_name = "%s%s_%d%s" % (BACKUP_PREFIX, ts, int(proc_pid), BACKUP_SUFFIX)
    candidate = os.path.join(bkp_dir, base_name)
    if not os.path.lexists(candidate):
        return candidate
    seq = 1
    while True:
        name = "%s%s_%d_%02d%s" % (BACKUP_PREFIX, ts, int(proc_pid), seq, BACKUP_SUFFIX)
        candidate = os.path.join(bkp_dir, name)
        if not os.path.lexists(candidate):
            return candidate
        seq += 1


def prune_backups(bkp_dir: str, max_backups: int, logger: Any = None) -> int:
    """Mantem apenas os N backups mais recentes por timestamp no nome (desempate por mtime)."""
    limit = int(max_backups)
    if limit < 1:
        raise ValueError("upload_dirs_max_backups deve ser >= 1")
    if not os.path.isdir(bkp_dir):
        return 0
    log = logger or _log
    entries = []  # type: List[Tuple[str, float, int, str, str]]
    for name in os.listdir(bkp_dir):
        match = RE_BACKUP_NAME.fullmatch(name)
        if match is None:
            continue
        full_path = os.path.join(bkp_dir, name)
        if os.path.islink(full_path) or not os.path.isfile(full_path):
            continue
        try:
            st = os.stat(full_path)
        except OSError:
            continue
        ts_str = match.group(1)
        seq_int = int(match.group(3) or 0)
        entries.append((ts_str, float(st.st_mtime), seq_int, name, full_path))
    if len(entries) <= limit:
        return 0
    entries.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
    excess = entries[:len(entries) - limit]
    removed = 0
    for _ts, _mtime, _seq, _name, full_path in excess:
        try:
            os.unlink(full_path)
            removed += 1
        except OSError as exc:
            log.warning(
                "falha ao remover backup antigo %s (%s)",
                full_path,
                exc.__class__.__name__,
                extra={"action": "UPLOAD_SYNC"},
            )
    return removed


def sync_upload_dirs_file(
    agent_dir: str,
    resolved_upload_dirs: Sequence[Dict[str, str]],
    max_backups: int = DEFAULT_MAX_BACKUPS,
    plat: Any = None,
    wall_clock: Optional[Callable[[], float]] = None,
    pid: Optional[int] = None,
    logger: Any = None,
    missing_codes: Sequence[str] = (),
) -> SyncResult:
    """Atualiza <agent_dir>/upload_dirs.env atomicamente quando houver alteracao real.

    Se o arquivo ativo ja existir e o conteudo mudar, grava backup do conteudo anterior em
    <agent_dir>/.bkp/upload_dirs_AAAAMMDD_HHMMSS_<pid>.env antes de substituir o ativo.
    Qualquer falha na criacao de .bkp/ ou gravacao do backup aborta a atualizacao com ERROR.
    """
    limit = int(max_backups)
    if limit < 1:
        raise ValueError("upload_dirs_max_backups deve ser >= 1")
    platform_mod = plat or os_platform
    log = logger or _log
    now_fn = wall_clock or time.time
    proc_pid = os.getpid() if pid is None else int(pid)
    missing_tuple = tuple(missing_codes)

    base_dir = os.path.normpath(agent_dir)
    target = os.path.join(base_dir, env_builder.UPLOAD_DIRS_FILENAME)
    bkp_dir = os.path.join(base_dir, BACKUP_DIR_NAME)

    try:
        new_content = env_builder.format_upload_dirs(resolved_upload_dirs)
    except Exception as exc:  # noqa: BLE001
        log.error(
            "falha ao formatar %s: %s",
            target,
            exc,
            extra={"action": "UPLOAD_SYNC"},
        )
        return SyncResult(target, False, None, 0, missing_tuple, str(exc))

    new_hash = _sha256_text(new_content)
    prev_content = None  # type: Optional[str]
    if os.path.lexists(target):
        if os.path.islink(target) or not os.path.isfile(target):
            msg = "caminho ativo %s invalido (esperado arquivo regular)" % target
            log.error("sincronizacao de %s abortada: %s", target, msg,
                      extra={"action": "UPLOAD_SYNC"})
            return SyncResult(target, False, None, 0, missing_tuple, msg)
        try:
            with open(target, "r", encoding="utf-8") as handle:
                prev_content = handle.read()
        except OSError as exc:
            log.error(
                "falha ao ler arquivo atual %s; atualizacao abortada (%s)",
                target,
                exc.__class__.__name__,
                extra={"action": "UPLOAD_SYNC"},
            )
            return SyncResult(target, False, None, 0, missing_tuple, str(exc))
        if _sha256_text(prev_content) == new_hash:
            return SyncResult(target, False, None, 0, missing_tuple, None)

    backup_path = None  # type: Optional[str]
    if prev_content is not None:
        try:
            _ensure_backup_dir(bkp_dir, platform_mod)
            backup_path = _next_backup_path(bkp_dir, float(now_fn()), proc_pid)
            platform_mod.write_text_restricted(backup_path, prev_content)
        except Exception as exc:  # noqa: BLE001 - falha no backup aborta substituicao do ativo
            log.error(
                "falha ao gravar backup em %s (%s: %s); atualizacao de %s abortada",
                bkp_dir,
                exc.__class__.__name__,
                exc,
                target,
                extra={"action": "UPLOAD_SYNC"},
            )
            return SyncResult(target, False, None, 0, missing_tuple, str(exc))

    try:
        if not os.path.isdir(base_dir):
            if hasattr(platform_mod, "ensure_dir"):
                platform_mod.ensure_dir(base_dir, 0o750)
            else:
                os.makedirs(base_dir, mode=0o750, exist_ok=True)
        platform_mod.write_text_restricted(target, new_content)
    except Exception as exc:  # noqa: BLE001
        log.error(
            "falha ao gravar %s (%s: %s)",
            target,
            exc.__class__.__name__,
            exc,
            extra={"action": "UPLOAD_SYNC"},
        )
        return SyncResult(target, False, backup_path, 0, missing_tuple, str(exc))

    pruned = prune_backups(bkp_dir, limit, logger=log) if backup_path else 0
    return SyncResult(target, True, backup_path, pruned, missing_tuple, None)
