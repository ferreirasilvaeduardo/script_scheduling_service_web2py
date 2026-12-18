# -*- coding: utf-8 -*-
"""Configurações (MANAGE_SETTINGS, CR-040 fase C4; README §2.4.3).

Lista todos os parâmetros do catálogo por escopo (Global, cada agente e cada nó web), com o
padrão do sistema de cada um; grava e "Volta ao padrão" uma chave por vez. Regras no
admin_settings_service; esta camada só lê a requisição, chama o serviço e escolhe a página.
"""
from typing import Any, Dict, Optional, cast

from sss.config import app_context
from sss.persistence.repo_errors import RepoError, RepoNotFound
from sss.services import admin_crud
from sss.services import admin_settings_service as service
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
_SCOPE_MAX = 30
_KEY_MAX = 64
_VALUE_MAX = 1000
_MSG_NOT_FOUND = u"Parâmetro não encontrado."
_MSG_LIST_FAILED = (
    u"Não foi possível carregar as configurações. Tente novamente em instantes."
)
_MSG_SCOPE_INVALID = (
    u"Código inválido: use o nome de um agente (agente…) ou de um nó web (web…), em minúsculas, "
    u"com letras, dígitos, _ ou -."
)
_MSG_SAVED = u"Configuração salva com sucesso."
_MSG_RESET = u"O parâmetro voltou ao padrão do sistema."


def _web_name() -> Optional[str]:
    cfg = app_context.require_config()
    app = getattr(cfg, "app", None)
    return getattr(app, "name", None)


def _form_page(data: Dict[str, Any], errors: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    response.title = u"%s — Configurações — SSS" % data["label"]
    response.view = "admin_settings/form.html"
    errs = errors or {}
    fields = [{"name": service.VALUE_FIELD, "error": errs.get(service.VALUE_FIELD)}]
    return dict(setting=data, errors=errs,
                general_error=errs.get(admin_crud.GENERAL_FIELD),
                focus_field=_ui.first_invalid_field(fields))


def _load_form(ctx: Dict[str, Any], scope: Optional[str], key: Optional[str]) -> Dict[str, Any]:
    try:
        return service.form(ctx, scope, key)
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
    except AccessDenied:
        _denied()
    raise RuntimeError("unreachable")


def index() -> Dict[str, Any]:
    """Todos os parâmetros configuráveis e o quadro "Arquivos"."""
    _require_method("GET", "HEAD")
    ctx = _require_func(_FUNC)
    asked = (_text(request.get_vars.get("scope"), _SCOPE_MAX + 10) or "").strip()
    scope_error = None
    extra = None
    if asked:
        if service.valid_scope(asked):
            extra = asked
        else:
            scope_error = _MSG_SCOPE_INVALID
    error = None
    try:
        result = service.overview(ctx, _web_name(), extra)
        files = service.files_panel(ctx, app_context.require_config())
    except AccessDenied:
        _denied()
        raise RuntimeError("unreachable")
    except RepoError:
        _log.exception("falha ao listar configuracoes (login=%s)", ctx["login"],
                       extra={"action": _FUNC})
        result = {"intro": service.INTRO, "groups": []}
        files = None
        error = _MSG_LIST_FAILED
    response.title = u"Configurações — SSS"
    return dict(result=result, files=files, error=error, scope_asked=asked,
                scope_error=scope_error)


def form() -> Dict[str, Any]:
    """Formulário de uma chave de um escopo (form/<escopo>/<chave>)."""
    _require_method("GET", "HEAD")
    ctx = _require_func(_FUNC)
    data = _load_form(ctx, _text(request.args(0), _SCOPE_MAX), _text(request.args(1), _KEY_MAX))
    return _form_page(data)


def _posted() -> Dict[str, Optional[str]]:
    return {
        "scope": _text(request.post_vars.get("scope"), _SCOPE_MAX),
        "key": _text(request.post_vars.get("key"), _KEY_MAX),
        service.VALUE_FIELD: _text(request.post_vars.get(service.VALUE_FIELD), _VALUE_MAX + 1),
        "version": _text(request.post_vars.get("version"), 64),
    }


def _write(call: Any, success: str) -> Dict[str, Any]:
    """Executa save ou reset do serviço; sucesso volta à lista, erro reapresenta o formulário."""
    _require_method("POST")
    ctx = _require_func(_FUNC)
    submitted = _posted()
    scope, key = submitted["scope"], submitted["key"]
    try:
        result, errors = call(ctx, _client_ip(), scope, key, submitted)
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
        raise RuntimeError("unreachable")
    except AccessDenied:
        _denied()
        raise RuntimeError("unreachable")
    except RepoError:
        _log.exception("falha ao gravar configuracao (login=%s scope=%r key=%r)",
                       ctx["login"], scope, key, extra={"action": _FUNC})
        result, errors = None, {admin_crud.GENERAL_FIELD: admin_crud.MSG_FAILURE}
    if not errors and result is not None:
        changed = result["changed"]
        session.flash = {"kind": "success" if changed else "warning",
                         "message": success if changed else result["message"]}
        redirect(URL(c="admin_settings", f="index"))
    data = _load_form(ctx, scope, key)
    if admin_crud.GENERAL_FIELD not in errors:
        # Reapresenta o que foi digitado; no conflito, mostra o valor atual com a versão nova.
        data = dict(data, submitted_value=submitted[service.VALUE_FIELD] or "",
                    version=submitted["version"] or data["version"])
    message = errors.get(admin_crud.GENERAL_FIELD) or _ui.message("form_errors")
    response.flash = {"kind": "error", "message": message}
    return _form_page(data, errors)


def save() -> Dict[str, Any]:
    """Grava o valor de uma chave (POST com CSRF)."""
    return _write(service.save, _MSG_SAVED)


def reset() -> Dict[str, Any]:
    """"Voltar ao padrão": apaga a linha da chave (POST com CSRF)."""
    return _write(service.reset, _MSG_RESET)
