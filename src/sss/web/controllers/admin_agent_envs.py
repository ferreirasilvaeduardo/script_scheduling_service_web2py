# -*- coding: utf-8 -*-
"""Agentes por Ambiente (MANAGE_AGENT_ENVS, Etapa 2; README §2.4.3)."""
from typing import Any, Dict, List, Optional, cast

from sss.persistence.repo_errors import RepoError, RepoNotFound
from sss.services import admin_agent_envs_service as service
from sss.services import admin_crud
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
_FUNC = service.FEATURE
_SIZES = (20, 50, 100)
_NEW_MAX = (service.AGENT_CODE_MAX + 2) * 10
_MSG_NOT_FOUND = u"Ambiente não encontrado."
_MSG_LIST_FAILED = (
    u"Não foi possível carregar os agentes por ambiente. Tente novamente em instantes."
)


def _agents_posted() -> List[str]:
    value = request.post_vars.get("agents")
    if value is None:
        return []
    values = value if isinstance(value, list) else [value]
    # Corte só de memória: o service recusa código acima de 30 caracteres.
    return [v[:service.AGENT_CODE_MAX + 10] for v in values[:service.MAX_AGENTS + 1]
            if isinstance(v, str)]


def _form_page(data: Dict[str, Any], errors: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    response.title = u"Agentes do ambiente %s — SSS" % data["name"]
    response.view = "admin_agent_envs/form.html"
    errs = errors or {}
    fields = [{"name": service.NEW_FIELD, "error": errs.get(service.NEW_FIELD)}]
    return dict(environment=data, errors=errs,
                general_error=errs.get(admin_crud.GENERAL_FIELD),
                focus_field=_ui.first_invalid_field(fields))


def index() -> Dict[str, Any]:
    """Ambientes com os agentes vinculados e a situação de cada agente."""
    _require_method("GET", "HEAD")
    ctx = _require_func(_FUNC)
    filters = service.normalize_filters(request.get_vars)
    page = _ui.sanitize_page(_text(request.get_vars.get("page"), 9))
    size = _ui.sanitize_size(_text(request.get_vars.get("size"), 3), _SIZES)
    error = None
    try:
        result = service.list_page(ctx, filters, page, size)
    except AccessDenied:
        _denied()
        raise RuntimeError("unreachable")
    except RepoError:
        _log.exception("falha ao listar agentes por ambiente (login=%s)", ctx["login"],
                       extra={"action": _FUNC})
        result = {"items": [], "total": 0, "page": 1, "size": size, "unlinked": []}
        error = _MSG_LIST_FAILED
    response.title = u"Agentes por Ambiente — SSS"
    return dict(result=result, error=error, active_filters=filters, size=size,
                query_params=dict(filters, size=size))


def form() -> Dict[str, Any]:
    """Formulário dos agentes de um ambiente."""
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
    """Grava a lista de agentes do ambiente (POST com CSRF)."""
    _require_method("POST")
    ctx = _require_func(_FUNC)
    environment_id = _text(request.post_vars.get("id"), 11)
    marked = _agents_posted()
    submitted = {
        "agents": marked,
        service.NEW_FIELD: _text(request.post_vars.get(service.NEW_FIELD), _NEW_MAX),
        "version": _text(request.post_vars.get("version"), 64),
    }
    try:
        saved, errors = service.save(ctx, _client_ip(), environment_id, submitted)
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
        raise RuntimeError("unreachable")
    except AccessDenied:
        _denied()
        raise RuntimeError("unreachable")
    except RepoError:
        _log.exception("falha ao salvar agentes do ambiente (login=%s id=%r)",
                       ctx["login"], environment_id, extra={"action": _FUNC})
        saved, errors = None, {admin_crud.GENERAL_FIELD: admin_crud.MSG_FAILURE}
    if not errors and saved is not None:
        message = (u"Agentes do ambiente salvos com sucesso." if saved["changed"]
                   else service.MSG_UNCHANGED)
        session.flash = {"kind": "success" if saved["changed"] else "warning", "message": message}
        redirect(URL(c="admin_agent_envs", f="index"))
    try:
        data = service.form(ctx, environment_id)
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
        raise RuntimeError("unreachable")
    if admin_crud.GENERAL_FIELD not in errors:
        # Reapresenta o que foi enviado; no conflito, mostra a lista atual com a versão nova.
        data = dict(data, new_agents=submitted[service.NEW_FIELD] or "",
                    marked=marked,
                    version=submitted["version"] or data["version"])
    message = errors.get(admin_crud.GENERAL_FIELD) or _ui.message("form_errors")
    response.flash = {"kind": "error", "message": message}
    return _form_page(data, errors)
