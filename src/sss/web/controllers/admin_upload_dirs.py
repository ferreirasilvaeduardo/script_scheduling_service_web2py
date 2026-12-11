# -*- coding: utf-8 -*-
"""CRUD administrativo de Diretorios de Upload (MANAGE_UPLOAD_DIRS, Fase 2)."""
from typing import Any, Dict, Optional, cast

from sss.persistence.repo_errors import RepoError, RepoNotFound
from sss.services import admin_crud
from sss.services import admin_upload_dirs_service as service
from sss.services.admin_crud import AccessDenied
from sss.ui import ui_helpers
from sss.web.app import security as _security
from sss.web.app.context import URL, redirect, request, response, session
from sss.web.app.security import client_ip as _client_ip
from sss.web.app.security import denied as _denied
from sss.web.app.security import not_found as _not_found
from sss.web.app.security import require_func as _require_func
from sss.web.app.security import require_method as _require_method
from sss.web.app.security import text as _text

_log = _security.LOG
_ui = cast(Any, ui_helpers)
_FUNC = "MANAGE_UPLOAD_DIRS"
_SIZES = (20, 50, 100)
_MSG_NOT_FOUND = u"Diretório de Upload não encontrado."
_MSG_LIST_FAILED = (
    u"Não foi possível carregar os diretórios de Upload. Tente novamente em instantes."
)


def _form_page(
    data: Dict[str, Any],
    errors: Optional[Dict[str, str]] = None,
    confirm_create_path: Optional[str] = None,
) -> Dict[str, Any]:
    title_name = data.get("code") or ""
    response.title = (
        (u"Diretório %s — SSS" % title_name)
        if data.get("id")
        else u"Novo diretório de Upload — SSS"
    )
    response.view = "admin_upload_dirs/form.html"
    errs = errors or {}
    fields = [{"name": n, "error": errs.get(n)} for n in ("code", "name", "path")]
    return dict(
        upload_dir=data,
        errors=errs,
        general_error=errs.get(admin_crud.GENERAL_FIELD),
        focus_field=_ui.first_invalid_field(fields),
        confirm_create_path=confirm_create_path,
    )


def index() -> Dict[str, Any]:
    """Lista paginada de diretorios de Upload cadastrados."""
    _require_method("GET", "HEAD")
    ctx = _require_func(_FUNC)
    filters = service.normalize_filters(request.get_vars)
    page = _ui.sanitize_page(_text(request.get_vars.get("page"), 9))
    size = _ui.sanitize_size(_text(request.get_vars.get("size"), 3), _SIZES)
    error = None
    try:
        result = service.list_dirs(ctx, filters, page, size)
    except AccessDenied:
        _denied()
        raise RuntimeError("unreachable")
    except RepoError:
        _log.exception("falha ao listar diretorios de upload (login=%s)", ctx["login"],
                       extra={"action": _FUNC})
        result = {"items": [], "total": 0, "page": 1, "size": size}
        error = _MSG_LIST_FAILED
    response.title = u"Diretórios de Upload — SSS"
    return dict(
        result=result,
        error=error,
        active_filters=filters,
        size=size,
        query_params=dict(filters, size=size),
    )


def form() -> Dict[str, Any]:
    """Formulario de inclusao ou edicao de diretorio de Upload."""
    _require_method("GET", "HEAD")
    ctx = _require_func(_FUNC)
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
    """Salva inclusao ou alteracao de diretorio de Upload (POST com CSRF)."""
    _require_method("POST")
    ctx = _require_func(_FUNC)
    dir_id = _text(request.post_vars.get("id"), 11)
    submitted = {
        "code": _text(request.post_vars.get("code"), service.CODE_MAX + 10),
        "name": _text(request.post_vars.get("name"), service.NAME_MAX + 40),
        "path": _text(request.post_vars.get("path"), service.PATH_MAX + 40),
        "allow_upload": _text(request.post_vars.get("allow_upload"), 5),
        "allow_download": _text(request.post_vars.get("allow_download"), 5),
        "allow_delete": _text(request.post_vars.get("allow_delete"), 5),
        "active": _text(request.post_vars.get("active"), 5),
        "version": _text(request.post_vars.get("version"), 64),
        "confirm_create": _text(request.post_vars.get("confirm_create"), 5),
        "confirm_path": _text(request.post_vars.get("confirm_path"), service.PATH_MAX + 40),
    }
    try:
        saved, errors = service.save(ctx, _client_ip(), submitted, dir_id=dir_id)
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
        raise RuntimeError("unreachable")
    except AccessDenied:
        _denied()
        raise RuntimeError("unreachable")
    except RepoError:
        _log.exception("falha ao salvar diretorio de upload (login=%s id=%r)",
                       ctx["login"], dir_id, extra={"action": _FUNC})
        saved, errors = None, {admin_crud.GENERAL_FIELD: admin_crud.MSG_FAILURE}
    if not errors and saved is not None:
        flash_msg = (
            u"Diretório físico criado no servidor e cadastro de Upload salvo com sucesso."
            if saved.get("dir_created")
            else u"Diretório de Upload salvo com sucesso."
        )
        session.flash = {"kind": "success", "message": flash_msg}
        redirect(URL(c="admin_upload_dirs", f="index"))
    confirm_create_path = errors.pop(service.CONFIRM_CREATE_FIELD, None)
    try:
        data = service.form(ctx, dir_id) if dir_id else service.form(ctx)
    except RepoError:
        data = {"id": None, "code": "", "name": "", "path": "",
                "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
                "active": "Y", "version": "", "record": None, "shared_base_dir": ""}
    if admin_crud.GENERAL_FIELD not in errors:
        data = dict(
            data,
            code=(submitted["code"] or "").upper(),
            name=submitted["name"] or "",
            path=submitted["path"] or "",
            allow_upload="Y" if submitted["allow_upload"] == "Y" else "N",
            allow_download="Y" if submitted["allow_download"] == "Y" else "N",
            allow_delete="Y" if submitted["allow_delete"] == "Y" else "N",
            active=("Y" if submitted["active"] == "Y" else "N") if dir_id else "Y",
            version=submitted["version"] or data.get("version") or "",
        )
    if confirm_create_path:
        response.flash = {
            "kind": "warning",
            "message": (
                u"O diretório informado ainda não existe no servidor. Revise o aviso abaixo "
                u"e confirme para criar a pasta e salvar o cadastro."
            ),
        }
    else:
        response.flash = {
            "kind": "error",
            "message": errors.get(admin_crud.GENERAL_FIELD) or _ui.message("form_errors"),
        }
    return _form_page(data, errors, confirm_create_path=confirm_create_path)
