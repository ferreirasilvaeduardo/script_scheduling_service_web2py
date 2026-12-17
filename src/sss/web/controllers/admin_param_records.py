# -*- coding: utf-8 -*-
"""CRUD administrativo de Parametros CSV globais (VIEW_PARAM_RECORDS / MANAGE_PARAM_RECORDS)."""
from typing import Any, Dict, Optional, cast

from sss.persistence.repo_errors import RepoError, RepoNotFound
from sss.services import admin_crud
from sss.services import admin_param_records_service as service
from sss.services.admin_crud import AccessDenied
from sss.ui import ui_helpers
from sss.web.app import security as _security
from sss.web.app.context import URL, redirect, request, response, session
from sss.web.app.security import client_ip as _client_ip
from sss.web.app.security import denied as _denied
from sss.web.app.security import not_found as _not_found
from sss.web.app.security import require_any_func as _require_any_func
from sss.web.app.security import require_func as _require_func
from sss.web.app.security import require_method as _require_method
from sss.web.app.security import text as _text

_log = _security.LOG
_ui = cast(Any, ui_helpers)
_FUNC_VIEW = service.FEATURE_VIEW
_FUNC_MANAGE = service.FEATURE_MANAGE
_SIZES = (20, 50, 100)
_MSG_NOT_FOUND = u"Registro de parâmetro compartilhado não encontrado."
_MSG_LIST_FAILED = (
    u"Não foi possível carregar os parâmetros compartilhados. Tente novamente em instantes."
)


def _form_page(
    data: Dict[str, Any],
    errors: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    title_group = data.get("group_code") or ""
    response.title = (
        (u"Parâmetro compartilhado %s — SSS" % title_group)
        if data.get("id")
        else u"Novo parâmetro compartilhado — SSS"
    )
    response.view = "admin_param_records/form.html"
    errs = errors or {}
    check_order = ("group_code", "sort_order", "active", "description") + service.VAL_FIELDS
    fields = [{"name": n, "error": errs.get(n)} for n in check_order]
    return dict(
        param_record=data,
        val_fields=service.VAL_FIELDS,
        errors=errs,
        general_error=errs.get(admin_crud.GENERAL_FIELD),
        focus_field=_ui.first_invalid_field(fields),
    )


def index() -> Dict[str, Any]:
    """Lista paginada de registros de Parametros CSV."""
    _require_method("GET", "HEAD")
    ctx = _require_any_func(_FUNC_VIEW, _FUNC_MANAGE)
    filters = service.normalize_filters(request.get_vars)
    page = _ui.sanitize_page(_text(request.get_vars.get("page"), 9))
    size = _ui.sanitize_size(_text(request.get_vars.get("size"), 3), _SIZES)
    error = None
    try:
        result = service.list_records(ctx, filters, page, size)
    except AccessDenied:
        _denied()
        raise RuntimeError("unreachable")
    except RepoError:
        _log.exception(
            "falha ao listar parametros CSV (login=%s)",
            ctx["login"],
            extra={"action": "PARAM_RECORDS"},
        )
        result = {"items": [], "total": 0, "page": 1, "size": size}
        error = _MSG_LIST_FAILED
    response.title = u"Parâmetros Compartilhados — SSS"
    return dict(
        result=result,
        error=error,
        can_manage=service.can_manage(ctx),
        active_filters=filters,
        size=size,
        query_params=dict(filters, size=size),
    )


def form() -> Dict[str, Any]:
    """Formulario de inclusao ou edicao de registro de parametro CSV."""
    _require_method("GET", "HEAD")
    ctx = _require_func(_FUNC_MANAGE)
    try:
        data = service.form(ctx, _text(request.args(0), 11))
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
        raise RuntimeError("unreachable")
    except AccessDenied:
        _denied()
        raise RuntimeError("unreachable")
    return _form_page(data)


def save() -> Dict[str, Any]:
    """Salva inclusao ou alteracao de registro de parametro CSV (POST com CSRF)."""
    _require_method("POST")
    ctx = _require_func(_FUNC_MANAGE)
    record_id = _text(request.post_vars.get("id"), 11)
    submitted = {
        "group_code": _text(request.post_vars.get("group_code"), service.GROUP_CODE_MAX + 50),
        "sort_order": _text(request.post_vars.get("sort_order"), 32),
        "active": _text(request.post_vars.get("active"), 10),
        "description": _text(
            request.post_vars.get("description"), service.DESCRIPTION_MAX + 50
        ),
        "version": _text(request.post_vars.get("version"), 64),
    }  # type: Dict[str, Any]
    for col in service.VAL_FIELDS:
        submitted[col] = _text(request.post_vars.get(col), service.VAL_MAX + 50)
    try:
        saved, errors = service.save(ctx, _client_ip(), submitted, record_id=record_id)
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
        raise RuntimeError("unreachable")
    except AccessDenied:
        _denied()
        raise RuntimeError("unreachable")
    except RepoError:
        _log.exception(
            "falha ao salvar parametro CSV (login=%s id=%r)",
            ctx["login"],
            record_id,
            extra={"action": "PARAM_RECORDS"},
        )
        saved, errors = None, {admin_crud.GENERAL_FIELD: admin_crud.MSG_FAILURE}
    if not errors and saved is not None:
        session.flash = {
            "kind": "success",
            "message": u"Registro de parâmetro compartilhado salvo com sucesso.",
        }
        redirect(URL(c="admin_param_records", f="index"))
    try:
        data = service.form(ctx, record_id) if record_id else service.form(ctx)
    except RepoError:
        data = {
            "id": None,
            "group_code": "",
            "sort_order": 0,
            "active": "Y",
            "description": "",
            "version": "",
            "record": None,
        }
        for col in service.VAL_FIELDS:
            data[col] = ""
    if admin_crud.GENERAL_FIELD not in errors:
        data = dict(
            data,
            group_code=submitted["group_code"] or "",
            sort_order=submitted["sort_order"] if submitted["sort_order"] is not None else "0",
            active=(
                submitted["active"]
                if submitted["active"] in ("Y", "N")
                else ("Y" if not record_id else data.get("active", "Y"))
            ),
            description=submitted["description"] or "",
            version=submitted["version"] or data.get("version") or "",
        )
        for col in service.VAL_FIELDS:
            data[col] = submitted[col] or ""
    response.flash = {
        "kind": "danger",
        "message": (
            errors.get(admin_crud.GENERAL_FIELD)
            or u"Verifique os campos destacados antes de salvar."
        ),
    }
    return _form_page(data, errors=errors)


def toggle() -> None:
    """Alterna active ('Y' <-> 'N') de um registro de parametro CSV (POST com CSRF)."""
    _require_method("POST")
    ctx = _require_func(_FUNC_MANAGE)
    record_id = _text(request.post_vars.get("id") or request.args(0), 11)
    try:
        updated = service.toggle_active(ctx, _client_ip(), record_id)
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
        raise RuntimeError("unreachable")
    except AccessDenied:
        _denied()
        raise RuntimeError("unreachable")
    except RepoError:
        _log.exception(
            "falha ao alterar situacao de parametro CSV (login=%s id=%r)",
            ctx["login"],
            record_id,
            extra={"action": "PARAM_RECORDS"},
        )
        session.flash = {
            "kind": "danger",
            "message": u"Não foi possível alterar a situação do parâmetro compartilhado.",
        }
        redirect(URL(c="admin_param_records", f="index"))
        return
    session.flash = {
        "kind": "success",
        "message": (
            u"Registro reativado e incluído na próxima sincronização de params.csv."
            if updated["active"] == "Y"
            else u"Registro desativado e removido na próxima sincronização de params.csv."
        ),
    }
    redirect(URL(c="admin_param_records", f="index"))


def delete() -> None:
    """Exclui fisicamente um registro de parametro CSV (POST com CSRF)."""
    _require_method("POST")
    ctx = _require_func(_FUNC_MANAGE)
    record_id = _text(request.post_vars.get("id") or request.args(0), 11)
    try:
        service.delete_record(ctx, _client_ip(), record_id)
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
        raise RuntimeError("unreachable")
    except AccessDenied:
        _denied()
        raise RuntimeError("unreachable")
    except RepoError:
        _log.exception(
            "falha ao excluir parametro CSV (login=%s id=%r)",
            ctx["login"],
            record_id,
            extra={"action": "PARAM_RECORDS"},
        )
        session.flash = {
            "kind": "danger",
            "message": u"Não foi possível excluir o parâmetro compartilhado.",
        }
        redirect(URL(c="admin_param_records", f="index"))
        return
    session.flash = {
        "kind": "success",
        "message": u"Registro de parâmetro compartilhado excluído com sucesso.",
    }
    redirect(URL(c="admin_param_records", f="index"))
