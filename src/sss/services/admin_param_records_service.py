# -*- coding: utf-8 -*-
"""Cadastro administrativo de Parametros CSV globais (tbsss_param_records).

Leitura protegida por VIEW_PARAM_RECORDS (ou MANAGE_PARAM_RECORDS) e escrita/exclusao protegida
por MANAGE_PARAM_RECORDS. Rejeita explicitamente '|', CR, LF e demais caracteres de controle sem
truncar nem sanitizar silenciosamente.
"""
import re
from typing import Any, Dict, List, Optional, Tuple, cast

from sss.core import rbac
from sss.persistence.contracts.repo_param_records import VAL_COLUMNS
from sss.persistence.repo_errors import RepoConflict, RepoNotFound, RepoViolation
from sss.services import admin_crud
from sss.services.admin_crud import AccessDenied, GENERAL_FIELD
from sss.ui import ui_helpers

_crud = cast(Any, admin_crud)
_ui = cast(Any, ui_helpers)

FEATURE_VIEW = "VIEW_PARAM_RECORDS"
FEATURE_MANAGE = "MANAGE_PARAM_RECORDS"
VAL_FIELDS = VAL_COLUMNS
EDITABLE_FIELDS = ("group_code", "sort_order", "active", "description") + VAL_FIELDS

GROUP_CODE_MAX = 500
DESCRIPTION_MAX = 200
VAL_MAX = 500
SORT_ORDER_MIN = -999999999
SORT_ORDER_MAX = 999999999

_RE_ID = re.compile(r"^[0-9]{1,10}$")
_RE_SORT_ORDER = re.compile(r"^-?[0-9]{1,9}$")
_RE_FORBIDDEN_CHARS = re.compile(u"[|\x00-\x1f\x7f]")

MSG_GROUP_REQUIRED = u"Informe o código do grupo."
MSG_GROUP_LENGTH = u"O código do grupo deve ter no máximo %d caracteres." % GROUP_CODE_MAX
MSG_SORT_ORDER_INVALID = (
    u"Informe um número inteiro válido para a ordem (ex.: 0, 10, 20)."
)
MSG_ACTIVE_INVALID = u"Situação inválida. Selecione Ativo ou Inativo."
MSG_DESCRIPTION_LENGTH = u"A descrição deve ter no máximo %d caracteres." % DESCRIPTION_MAX
MSG_VAL_LENGTH = u"O valor deve ter no máximo %d caracteres." % VAL_MAX
MSG_FORBIDDEN_CHARS = (
    u"Não são permitidos o caractere '|', quebras de linha nem caracteres de controle."
)


def can_view(ctx: Any) -> bool:
    """Verdadeiro se o perfil possui leitura ou gestao de Parametros CSV."""
    return rbac.has_feature(ctx, FEATURE_VIEW) or rbac.has_feature(ctx, FEATURE_MANAGE)


def can_manage(ctx: Any) -> bool:
    """Verdadeiro se o perfil pode criar, editar, ativar/desativar ou excluir registros."""
    return rbac.has_feature(ctx, FEATURE_MANAGE)


def _require_view(ctx: Any) -> None:
    if not can_view(ctx):
        raise AccessDenied(FEATURE_VIEW)


def _require_manage(ctx: Any) -> None:
    if not can_manage(ctx):
        raise AccessDenied(FEATURE_MANAGE)


def _parse_id(value: Any) -> Optional[int]:
    if isinstance(value, int) and not isinstance(value, bool):
        return value if value >= 1 else None
    txt = _crud.text(value, 11)
    if txt is None or not _RE_ID.fullmatch(txt) or int(txt) < 1:
        return None
    return int(txt)


def _raw_str(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        value = value[-1] if value else None
    if value is None:
        return ""
    return str(value)


def _flag(value: Any, default: str = "N") -> str:
    if value in (True, "Y", "y", "1", "on", "true"):
        return "Y"
    if value in (False, "N", "n", "0", "off", "false", "", None):
        return "N"
    return default


def _validate_clean_text(
    raw_value: Any,
    field: str,
    max_len: int,
    length_msg: str,
    required_msg: Optional[str],
    errors: Dict[str, str],
) -> Optional[str]:
    text = _raw_str(raw_value)
    if _RE_FORBIDDEN_CHARS.search(text):
        errors[field] = MSG_FORBIDDEN_CHARS
        return text
    stripped = text.strip()
    if not stripped:
        if required_msg:
            errors[field] = required_msg
        return None
    if len(stripped) > max_len:
        errors[field] = length_msg
        return stripped
    return stripped


def normalize_filters(input_value: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Normaliza filtros da listagem (group_code, search, active)."""
    raw = input_value or {}
    filters = {}  # type: Dict[str, str]
    group_code = _raw_str(raw.get("group_code")).strip()
    if group_code and not _RE_FORBIDDEN_CHARS.search(group_code):
        if len(group_code) <= GROUP_CODE_MAX:
            filters["group_code"] = group_code
    search = _raw_str(raw.get("search")).strip()
    if search and not _RE_FORBIDDEN_CHARS.search(search):
        if len(search) <= 200:
            filters["search"] = search
    active = _raw_str(raw.get("active")).strip()
    if active in ("Y", "N"):
        filters["active"] = active
    return filters


def _summarize_values(row: Dict[str, Any], limit: int = 3) -> str:
    parts: List[str] = []
    for idx, col in enumerate(VAL_FIELDS, 1):
        val = row.get(col)
        if val not in (None, ""):
            parts.append("v%02d=%s" % (idx, str(val)))
    if not parts:
        return "-"
    if len(parts) <= limit:
        return " | ".join(parts)
    return " | ".join(parts[:limit]) + " (+%d)" % (len(parts) - limit)


class AdminParamRecordsService(object):
    """Regras de negocio do CRUD de tbsss_param_records."""

    def __init__(self, repo: Any, log: Any) -> None:
        self._repo = repo
        self._log = log

    def _get(self, record_id: Any) -> Dict[str, Any]:
        uid = _parse_id(record_id)
        if uid is None:
            raise RepoNotFound("registro de parametro CSV invalido")
        row = self._repo.get(uid)
        if row is None:
            raise RepoNotFound("registro de parametro CSV nao encontrado")
        return cast(Dict[str, Any], row)

    def list(
        self,
        ctx: Dict[str, Any],
        filters: Dict[str, str],
        page: int,
        size: int,
    ) -> Dict[str, Any]:
        """Lista paginada de registros de Parametros CSV."""
        _require_view(ctx)
        res = cast(Dict[str, Any], self._repo.list(filters=filters, page=page, size=size))
        for item in res.get("items") or ():
            item["values_summary"] = _summarize_values(item)
        return res

    def form(self, ctx: Dict[str, Any], record_id: Any = None) -> Dict[str, Any]:
        """Dados para criacao ou edicao de um registro de parametro CSV."""
        _require_manage(ctx)
        if record_id in (None, ""):
            data = {
                "id": None,
                "group_code": "",
                "sort_order": 0,
                "active": "Y",
                "description": "",
                "version": "",
                "record": None,
            }  # type: Dict[str, Any]
            for col in VAL_FIELDS:
                data[col] = ""
            return data
        row = self._get(record_id)
        data = {
            "id": row["id"],
            "group_code": row["group_code"],
            "sort_order": row["sort_order"],
            "active": row["active"],
            "description": row.get("description") or "",
            "version": _crud.version(row, EDITABLE_FIELDS),
            "record": _ui.record_info(row, ctx),
        }
        for col in VAL_FIELDS:
            data[col] = row.get(col) or ""
        return data

    def save(
        self,
        ctx: Dict[str, Any],
        ip: str,
        raw: Dict[str, Any],
        record_id: Any = None,
    ) -> Tuple[Optional[Dict[str, Any]], Dict[str, str]]:
        """Valida e persiste inclusao ou alteracao de registro de parametro CSV."""
        _require_manage(ctx)
        is_edit = record_id not in (None, "")
        current = self._get(record_id) if is_edit else None

        errors = {}  # type: Dict[str, str]
        group_code = _validate_clean_text(
            raw.get("group_code"),
            "group_code",
            GROUP_CODE_MAX,
            MSG_GROUP_LENGTH,
            MSG_GROUP_REQUIRED,
            errors,
        )

        sort_raw = _raw_str(raw.get("sort_order"))
        if _RE_FORBIDDEN_CHARS.search(sort_raw):
            errors["sort_order"] = MSG_FORBIDDEN_CHARS
            sort_order = 0
        else:
            sort_trimmed = sort_raw.strip()
            if sort_trimmed == "":
                sort_order = 0
            elif not _RE_SORT_ORDER.fullmatch(sort_trimmed):
                errors["sort_order"] = MSG_SORT_ORDER_INVALID
                sort_order = 0
            else:
                sort_order = int(sort_trimmed)
                if sort_order < SORT_ORDER_MIN or sort_order > SORT_ORDER_MAX:
                    errors["sort_order"] = MSG_SORT_ORDER_INVALID

        if is_edit:
            active_raw = _raw_str(raw.get("active")).strip()
            if active_raw in ("Y", "N"):
                active = active_raw
            else:
                active = _flag(raw.get("active"), "")
                if active not in ("Y", "N"):
                    errors["active"] = MSG_ACTIVE_INVALID
        else:
            active_raw = _raw_str(raw.get("active")).strip()
            if active_raw in ("", "Y", "N"):
                active = active_raw or "Y"
            else:
                active = _flag(raw.get("active"), "")
                if active not in ("Y", "N"):
                    errors["active"] = MSG_ACTIVE_INVALID

        description = _validate_clean_text(
            raw.get("description"),
            "description",
            DESCRIPTION_MAX,
            MSG_DESCRIPTION_LENGTH,
            None,
            errors,
        )
        vals = {}  # type: Dict[str, Optional[str]]
        for col in VAL_FIELDS:
            vals[col] = _validate_clean_text(
                raw.get(col),
                col,
                VAL_MAX,
                MSG_VAL_LENGTH,
                None,
                errors,
            )

        if is_edit and current is not None:
            expected_ver = _crud.version(current, EDITABLE_FIELDS)
            if (raw.get("version") or "") != expected_ver:
                errors[GENERAL_FIELD] = _ui.message("conflict")

        if errors:
            return None, errors

        payload = {
            "group_code": group_code,
            "sort_order": sort_order,
            "active": active,
            "description": description,
        }  # type: Dict[str, Any]
        payload.update(vals)

        if is_edit and current is not None:
            if current["active"] == "Y" and active == "N":
                action = "DEACTIVATE"
            elif current["active"] == "N" and active == "Y":
                action = "ACTIVATE"
            else:
                action = "UPDATE"
            detail = (
                u"Registro de parametro compartilhado atualizado "
                u"(group=%s, order=%d, active=%s)"
            ) % (
                group_code,
                sort_order,
                active,
            )
            audit = {
                "actor": ctx["login"],
                "ip": ip,
                "action": action,
                "detail": _crud.truncate_detail(detail),
            }
            try:
                saved = self._repo.update(
                    current["id"], payload, audit=audit,
                    expected=_crud.expected(current, EDITABLE_FIELDS),
                )
                return cast(Dict[str, Any], saved), {}
            except RepoViolation as exc:
                return None, self._map_violation(exc)
            except RepoConflict:
                return None, {GENERAL_FIELD: _ui.message("conflict")}
        else:
            detail = (
                u"Registro de parametro compartilhado cadastrado "
                u"(group=%s, order=%d, active=%s)"
            ) % (
                group_code,
                sort_order,
                active,
            )
            audit = {
                "actor": ctx["login"],
                "ip": ip,
                "action": "CREATE",
                "detail": _crud.truncate_detail(detail),
            }
            try:
                saved = self._repo.insert(payload, audit=audit)
                return cast(Dict[str, Any], saved), {}
            except RepoViolation as exc:
                return None, self._map_violation(exc)
            except RepoConflict:
                return None, {GENERAL_FIELD: _ui.message("conflict")}

    def toggle_active(self, ctx: Dict[str, Any], ip: str, record_id: Any) -> Dict[str, Any]:
        """Alterna active ('Y' <-> 'N') de um registro com auditoria."""
        _require_manage(ctx)
        current = self._get(record_id)
        new_active = "N" if current["active"] == "Y" else "Y"
        action = "DEACTIVATE" if new_active == "N" else "ACTIVATE"
        detail = u"Registro de parametro compartilhado %s (id=%s, group=%s)" % (
            u"desativado" if new_active == "N" else u"reativado",
            current["id"],
            current["group_code"],
        )
        audit = {
            "actor": ctx["login"],
            "ip": ip,
            "action": action,
            "detail": _crud.truncate_detail(detail),
        }
        return cast(Dict[str, Any], self._repo.set_active(current["id"], new_active, audit=audit))

    def delete(self, ctx: Dict[str, Any], ip: str, record_id: Any) -> Dict[str, Any]:
        """Exclui fisicamente um registro de parametro CSV com auditoria."""
        _require_manage(ctx)
        current = self._get(record_id)
        detail = u"Registro de parametro compartilhado excluido (id=%s, group=%s, order=%s)" % (
            current["id"],
            current["group_code"],
            current["sort_order"],
        )
        audit = {
            "actor": ctx["login"],
            "ip": ip,
            "action": "DELETE",
            "detail": _crud.truncate_detail(detail),
        }
        return cast(Dict[str, Any], self._repo.delete(current["id"], audit=audit))

    def _map_violation(self, exc: RepoViolation) -> Dict[str, str]:
        constraint = (getattr(exc, "constraint", None) or "").lower()
        if constraint == "ck_tbsss_prc_grp":
            return {"group_code": MSG_GROUP_REQUIRED}
        if constraint == "ck_tbsss_prc_active":
            return {"active": MSG_ACTIVE_INVALID}
        self._log.warning(
            "violacao ao salvar registro de parametro CSV: %s",
            exc,
            extra={"action": "PARAM_RECORDS"},
        )
        return {GENERAL_FIELD: _ui.message("internal_error")}


def _service() -> AdminParamRecordsService:
    from sss.config import app_context, sss_logging
    from sss.persistence import repo_factory
    cfg = app_context.require_config()
    return AdminParamRecordsService(
        repo=repo_factory.get("param_records"),
        log=sss_logging.get_logger("sss_web", cfg),
    )


def list_records(
    ctx: Dict[str, Any],
    filters: Dict[str, str],
    page: int,
    size: int,
) -> Dict[str, Any]:
    """Lista registros de Parametros CSV (servico padrao)."""
    return _service().list(ctx, filters, page, size)


def form(ctx: Dict[str, Any], record_id: Any = None) -> Dict[str, Any]:
    """Carrega dados do formulario de parametro CSV."""
    return _service().form(ctx, record_id)


def save(
    ctx: Dict[str, Any],
    ip: str,
    raw: Dict[str, Any],
    record_id: Any = None,
) -> Tuple[Optional[Dict[str, Any]], Dict[str, str]]:
    """Salva inclusao ou edicao de registro de parametro CSV."""
    return _service().save(ctx, ip, raw, record_id)


def toggle_active(ctx: Dict[str, Any], ip: str, record_id: Any) -> Dict[str, Any]:
    """Alterna active ('Y'/'N') de um registro de parametro CSV."""
    return _service().toggle_active(ctx, ip, record_id)


def delete_record(ctx: Dict[str, Any], ip: str, record_id: Any) -> Dict[str, Any]:
    """Exclui fisicamente um registro de parametro CSV."""
    return _service().delete(ctx, ip, record_id)
