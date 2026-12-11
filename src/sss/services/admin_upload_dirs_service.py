# -*- coding: utf-8 -*-
"""Cadastro administrativo de Diretorios de Upload (tbsss_upload_dirs, Fase 2).

Protegido por MANAGE_UPLOAD_DIRS. Valida CODE POSIX (^[A-Z][A-Z0-9_]{1,29}$), resolve PATH
relativo contra [storage] shared_base_dir, verifica existencia fisica (isdir) e permissoes
de SO (os.access) no momento de salvar, e audita inclusoes/alteracoes/desativacoes.
"""
import os
import re
import threading
from typing import Any, Dict, Optional, Tuple, cast

from sss.platform import upload_area
from sss.persistence.repo_errors import RepoConflict, RepoNotFound, RepoViolation
from sss.services import admin_crud
from sss.services.admin_crud import GENERAL_FIELD
from sss.ui import ui_helpers

_crud = cast(Any, admin_crud)
_ui = cast(Any, ui_helpers)

FEATURE = "MANAGE_UPLOAD_DIRS"
EDITABLE_FIELDS = (
    "code", "name", "path", "allow_upload", "allow_download", "allow_delete", "active",
)
CODE_MAX = 500
NAME_MAX = 80
PATH_MAX = 500
_RE_ID = re.compile(r"^[0-9]{1,10}$")
_RE_CODE = re.compile(r"^[A-Z][A-Z0-9_]{1,499}$")
_RE_FILTER = re.compile(r"^[A-Za-z0-9_ .-]{1,500}$")

MSG_CODE_REQUIRED = u"Informe o código do diretório."
MSG_CODE_INVALID = (
    u"Use de 2 a 500 caracteres: comece com letra maiúscula e use A-Z, 0-9 ou _ "
    u"(ex.: CARGA_FISCAL)."
)
MSG_CODE_DUPLICATE = u"Já existe um diretório de Upload cadastrado com este código."
MSG_NAME_REQUIRED = u"Informe o nome de exibição do diretório."
MSG_NAME_LENGTH = u"O nome deve ter no máximo %d caracteres." % NAME_MAX
MSG_PATH_REQUIRED = u"Informe o caminho do diretório no servidor."
MSG_PATH_LENGTH = u"O caminho deve ter no máximo %d caracteres." % PATH_MAX
MSG_PATH_NOT_FOUND = (
    u"O diretório não existe no servidor (%s). Crie a pasta fisicamente antes de salvar."
)
MSG_PATH_FORBIDDEN = (
    u"O caminho aponta para um diretório restrito do sistema operacional ou da aplicação (%s)."
)
MSG_PATH_NO_READ = (
    u"O usuário do sistema operacional não tem permissão de leitura neste diretório (%s)."
)
MSG_PATH_NO_WRITE = (
    u"O usuário do sistema operacional não tem permissão de escrita neste diretório (%s), "
    u"obrigatória quando Upload ou Exclusão estiver habilitado."
)

_FIELD_BY_CONSTRAINT = {
    "uk_tbsss_upl_code": ("code", MSG_CODE_DUPLICATE),
    "ck_tbsss_upl_code": ("code", MSG_CODE_INVALID),
}


def _parse_id(value: Any) -> Optional[int]:
    if isinstance(value, int) and not isinstance(value, bool):
        return value if value >= 1 else None
    txt = _crud.text(value, 11)
    if txt is None or not _RE_ID.fullmatch(txt) or int(txt) < 1:
        return None
    return int(txt)


def _flag(value: Any, default: str = "N") -> str:
    if value in (True, "Y", "y", "1", "on", "true"):
        return "Y"
    if value in (False, "N", "n", "0", "off", "false", "", None):
        return "N"
    return default


def normalize_filters(input_value: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Normaliza filtros da lista (code, name, active)."""
    raw = input_value or {}
    filters = {}  # type: Dict[str, str]
    code = _crud.text(raw.get("code"), CODE_MAX)
    if code and _RE_FILTER.fullmatch(code):
        filters["code"] = code.upper()
    name = _crud.text(raw.get("name"), NAME_MAX)
    if name and _RE_FILTER.fullmatch(name):
        filters["name"] = name
    active = _crud.text(raw.get("active"), 1)
    if active in ("Y", "N"):
        filters["active"] = active
    return filters


class AdminUploadDirsService(object):
    """Regras de negocio do CRUD de tbsss_upload_dirs."""

    def __init__(self, repo: Any, shared_base_dir: str, log: Any) -> None:
        self._repo = repo
        self._shared_base_dir = shared_base_dir
        self._log = log

    def resolve_path(self, raw_path: str) -> str:
        """Resolve caminho absoluto ou relativo contra shared_base_dir."""
        text = str(raw_path or "").strip()
        if not text:
            return ""
        if os.path.isabs(text):
            return os.path.normpath(text)
        upload_area.ensure_base_dir(self._shared_base_dir)
        return os.path.normpath(os.path.join(self._shared_base_dir, text))

    def _get(self, dir_id: Any) -> Dict[str, Any]:
        uid = _parse_id(dir_id)
        if uid is None:
            raise RepoNotFound("diretorio invalido")
        row = self._repo.get(uid)
        if row is None:
            raise RepoNotFound("diretorio nao encontrado")
        return cast(Dict[str, Any], row)

    def list(
        self,
        ctx: Dict[str, Any],
        filters: Dict[str, str],
        page: int,
        size: int,
    ) -> Dict[str, Any]:
        """Lista paginada de diretorios de Upload."""
        admin_crud.require_feature(ctx, FEATURE)
        return cast(Dict[str, Any], self._repo.list(filters=filters, page=page, size=size))

    def form(self, ctx: Dict[str, Any], dir_id: Any = None) -> Dict[str, Any]:
        """Dados para criacao ou edicao de um diretorio de Upload."""
        admin_crud.require_feature(ctx, FEATURE)
        if dir_id in (None, ""):
            return {
                "id": None, "code": "", "name": "", "path": "",
                "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
                "active": "Y", "version": "", "record": None,
                "shared_base_dir": self._shared_base_dir,
            }
        row = self._get(dir_id)
        return {
            "id": row["id"],
            "code": row["code"],
            "name": row["name"],
            "path": row["path"],
            "allow_upload": row["allow_upload"],
            "allow_download": row["allow_download"],
            "allow_delete": row["allow_delete"],
            "active": row["active"],
            "version": _crud.version(row, EDITABLE_FIELDS),
            "record": _ui.record_info(row, ctx),
            "shared_base_dir": self._shared_base_dir,
        }

    def save(
        self,
        ctx: Dict[str, Any],
        ip: str,
        raw: Dict[str, Any],
        dir_id: Any = None,
    ) -> Tuple[Optional[Dict[str, Any]], Dict[str, str]]:
        """Valida e persiste inclusao ou alteracao de um diretorio de Upload."""
        admin_crud.require_feature(ctx, FEATURE)
        is_edit = dir_id not in (None, "")
        current = self._get(dir_id) if is_edit else None

        code_raw = _crud.normalize(raw.get("code"))
        code = code_raw.upper() if code_raw else ""
        name = _crud.normalize(raw.get("name")) or ""
        path_raw = _crud.normalize(raw.get("path")) or ""
        allow_upload = _flag(raw.get("allow_upload"), "N")
        allow_download = _flag(raw.get("allow_download"), "N")
        allow_delete = _flag(raw.get("allow_delete"), "N")
        active = _flag(raw.get("active"), "Y") if is_edit else "Y"

        errors = {}  # type: Dict[str, str]
        if not code:
            errors["code"] = MSG_CODE_REQUIRED
        elif not _RE_CODE.fullmatch(code):
            errors["code"] = MSG_CODE_INVALID

        if not name:
            errors["name"] = MSG_NAME_REQUIRED
        elif len(name) > NAME_MAX:
            errors["name"] = MSG_NAME_LENGTH

        resolved_path = ""
        if not path_raw:
            errors["path"] = MSG_PATH_REQUIRED
        else:
            resolved_path = self.resolve_path(path_raw)
            if len(resolved_path) > PATH_MAX:
                errors["path"] = MSG_PATH_LENGTH
            else:
                need_write = allow_upload == "Y" or allow_delete == "Y"
                code_err = upload_area.validate_dir(resolved_path, need_write=need_write)
                if code_err == "NOT_FOUND":
                    errors["path"] = MSG_PATH_NOT_FOUND % resolved_path
                elif code_err == "FORBIDDEN":
                    errors["path"] = MSG_PATH_FORBIDDEN % resolved_path
                elif code_err == "NO_READ":
                    errors["path"] = MSG_PATH_NO_READ % resolved_path
                elif code_err == "NO_WRITE":
                    errors["path"] = MSG_PATH_NO_WRITE % resolved_path

        if is_edit and current is not None:
            expected_ver = _crud.version(current, EDITABLE_FIELDS)
            if (raw.get("version") or "") != expected_ver:
                errors[GENERAL_FIELD] = _ui.message("conflict")

        if errors:
            return None, errors

        payload = {
            "code": code,
            "name": name,
            "path": resolved_path,
            "allow_upload": allow_upload,
            "allow_download": allow_download,
            "allow_delete": allow_delete,
            "active": active,
        }
        if is_edit and current is not None:
            action = "DEACTIVATE" if current["active"] == "Y" and active == "N" else "UPDATE"
            detail = (
                u"Diretorio de Upload %s atualizado "
                u"(path=%s, upload=%s, download=%s, delete=%s, active=%s)"
            ) % (code, resolved_path, allow_upload, allow_download, allow_delete, active)
            audit = {"actor": ctx["login"], "ip": ip, "action": action, "detail": detail[:1000]}
            try:
                saved = self._repo.update(current["id"], payload, audit=audit)
                return saved, {}
            except RepoViolation as exc:
                return None, self._map_violation(exc)
            except RepoConflict:
                return None, {GENERAL_FIELD: _ui.message("conflict")}
        else:
            detail = (
                u"Diretorio de Upload %s cadastrado "
                u"(path=%s, upload=%s, download=%s, delete=%s)"
            ) % (code, resolved_path, allow_upload, allow_download, allow_delete)
            audit = {"actor": ctx["login"], "ip": ip, "action": "CREATE", "detail": detail[:1000]}
            try:
                saved = self._repo.insert(payload, audit=audit)
                return saved, {}
            except RepoViolation as exc:
                return None, self._map_violation(exc)
            except RepoConflict:
                return None, {GENERAL_FIELD: _ui.message("conflict")}

    def _map_violation(self, exc: RepoViolation) -> Dict[str, str]:
        constraint = (getattr(exc, "constraint", None) or "").lower()
        if constraint in _FIELD_BY_CONSTRAINT:
            field, msg = _FIELD_BY_CONSTRAINT[constraint]
            return {field: msg}
        self._log.warning("violacao ao salvar diretorio de upload: %s", exc,
                          extra={"action": "UPLOAD_DIRS"})
        return {GENERAL_FIELD: _ui.message("internal_error")}


_default = None  # type: Optional[AdminUploadDirsService]
_default_lock = threading.Lock()


def _service() -> AdminUploadDirsService:
    global _default
    with _default_lock:
        if _default is None:
            from sss.config import app_context, sss_logging
            from sss.persistence import repo_factory
            cfg = app_context.require_config()
            _default = AdminUploadDirsService(
                repo=repo_factory.get("upload_dirs"),
                shared_base_dir=cfg.storage.shared_base_dir,
                log=sss_logging.get_logger("sss_web", cfg),
            )
        return _default


def reset_default() -> None:
    """Descarta o singleton padrao (uso em testes)."""
    global _default
    with _default_lock:
        _default = None


def list_dirs(
    ctx: Dict[str, Any],
    filters: Dict[str, str],
    page: int,
    size: int,
) -> Dict[str, Any]:
    """Lista diretorios de Upload (servico padrao)."""
    return _service().list(ctx, filters, page, size)


def form(ctx: Dict[str, Any], dir_id: Any = None) -> Dict[str, Any]:
    """Carrega dados do formulario de diretorio de Upload."""
    return _service().form(ctx, dir_id)


def save(ctx: Dict[str, Any], ip: str, raw: Dict[str, Any],
         dir_id: Any = None) -> Tuple[Optional[Dict[str, Any]], Dict[str, str]]:
    """Salva inclusao ou edicao de diretorio de Upload."""
    return _service().save(ctx, ip, raw, dir_id)
