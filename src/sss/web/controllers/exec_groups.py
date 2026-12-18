# -*- coding: utf-8 -*-
"""Execuções de grupos (CR-042 G5; README §2.4.3 e §5.14): OPERAÇÃO > Execuções de Grupos.

As regras ficam em services/exec_groups_service.py. A lista e o detalhe abrem com EXEC_SCRIPT ou
VIEW_LOGS (como Tickets); disparar e retomar exigem EXEC_SCRIPT e can_execute em todos os passos
(D-G4); cancelar exige poder cancelar o ticket do passo atual. Execução fora do escopo: 404.

CSRF e Origin de todo POST são validados em app/security.py.
"""
from typing import Any, Dict, cast

from sss.persistence.repo_errors import RepoError, RepoNotFound
from sss.services import exec_groups_service as service
from sss.services.admin_crud import AccessDenied, OperationDenied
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
_SIZES = (20, 50, 100)
_MSG_GROUP_NOT_FOUND = u"Grupo de execução não encontrado."
_MSG_RUN_NOT_FOUND = u"Execução de grupo não encontrada."
_MSG_LIST_FAILED = u"Não foi possível carregar as execuções. Tente novamente em instantes."
_MSG_ACTION_FAILED = u"Não foi possível concluir a operação. Tente novamente em instantes."


def _unreachable() -> Dict[str, Any]:
    # denied, not_found e redirect sempre lançam HTTP; o tipo só fecha o caminho para o mypy.
    raise AssertionError("a resposta HTTP ja foi enviada")  # pragma: no cover


def _go(kind: str, message: str, run_id: Any = None) -> Dict[str, Any]:
    """Volta ao detalhe da execução (ou à lista, sem id) com a mensagem; sempre lança HTTP 303."""
    session.flash = {"kind": kind, "message": message}
    if run_id:
        redirect(str(URL(c="exec_groups", f="view", args=[run_id])))
    else:
        redirect(str(URL(c="exec_groups", f="index")))
    return _unreachable()


def _require_access() -> Dict[str, Any]:
    return _require_any_func("EXEC_SCRIPT", "VIEW_LOGS")


def index() -> Dict[str, Any]:
    """Grupos que o usuário pode disparar e as execuções no escopo dele, em páginas."""
    _require_method("GET", "HEAD")
    ctx = _require_access()
    filters = service.normalize_filters(request.get_vars)
    page = _ui.sanitize_page(_text(request.get_vars.get("page"), 9))
    size = _ui.sanitize_size(_text(request.get_vars.get("size"), 3), _SIZES)
    error = None
    groups: Any = []
    try:
        groups = service.available_groups(ctx)
        result = service.list_runs(ctx, filters, page, size)
    except AccessDenied:
        _denied()
        return _unreachable()
    except RepoError:
        _log.exception("falha ao listar execucoes de grupos (login=%s)", ctx["login"],
                       extra={"action": "GROUP_RUN_LIST"})
        result = {"items": [], "total": 0, "page": 1, "size": size}
        error = _MSG_LIST_FAILED
    response.title = u"Execuções de Grupos — SSS"
    return dict(groups=groups, result=result, error=error, active_filters=filters, size=size,
                query_params=dict(filters, size=size), status_options=service.FILTER_STATUS,
                ctx=ctx)


def run() -> Dict[str, Any]:
    """GET: o grupo, os passos e a prioridade; POST: dispara (CR-042 §5)."""
    _require_method("GET", "HEAD", "POST")
    ctx = _require_func("EXEC_SCRIPT")
    posting = request.method == "POST"
    source = request.post_vars if posting else request.get_vars
    group_id = _text(request.args(0) or source.get("id"), 11)
    errors: Dict[str, str] = {}
    priority = _text(source.get("priority"), 10)
    try:
        if posting:
            run_id, errors = service.run(ctx, _client_ip(), group_id, priority)
            if not errors:
                return _go("success", u"Grupo disparado: execução #%s criada com o ticket do "
                           u"passo 1." % run_id, run_id)
        data = service.run_form(ctx, group_id)
    except RepoNotFound:
        _not_found(_MSG_GROUP_NOT_FOUND)
        return _unreachable()
    except AccessDenied:
        _denied()
        return _unreachable()
    except OperationDenied as exc:
        return _go("warning", exc.message)
    except RepoError:
        _log.exception("falha ao disparar grupo (login=%s grupo=%r)", ctx["login"], group_id,
                       extra={"action": "GROUP_RUN_CREATE"})
        return _go("error", _MSG_ACTION_FAILED)
    if errors:
        response.flash = {"kind": "error", "message": _ui.message("form_errors")}
    response.title = u"Disparar o grupo %s — SSS" % data["group"]["name"]
    return dict(data=data, errors=errors, priority=priority or str(service.DEFAULT_PRIORITY),
                focus_field="priority" if errors.get("priority") else None)


def view() -> Dict[str, Any]:
    """Detalhe da execução: cada passo, o estado, o ticket e o log, e as ações que cabem."""
    _require_method("GET", "HEAD")
    ctx = _require_access()
    try:
        data = service.view(ctx, _text(request.args(0), 11))
    except RepoNotFound:
        _not_found(_MSG_RUN_NOT_FOUND)
        return _unreachable()
    except AccessDenied:
        _denied()
        return _unreachable()
    response.title = u"Execução #%s do grupo %s — SSS" % (data["id"], data["group_name"])
    return dict(run=data, ctx=ctx)


def cancel() -> Dict[str, Any]:
    """Cancela o ticket do passo atual (POST, §7.1)."""
    _require_method("POST")
    ctx = _require_access()
    run_id = _text(request.post_vars.get("id"), 11)
    try:
        code = service.cancel(ctx, _client_ip(), run_id)
    except RepoNotFound:
        _not_found(_MSG_RUN_NOT_FOUND)
        return _unreachable()
    except AccessDenied:
        _denied()
        return _unreachable()
    except OperationDenied as exc:
        return _go("warning", exc.message, run_id)
    except RepoError:
        _log.exception("falha ao cancelar execucao de grupo (login=%s execucao=%r)",
                       ctx["login"], run_id, extra={"action": "GROUP_RUN_CANCEL"})
        return _go("error", _MSG_ACTION_FAILED, run_id)
    return _go("success", service.MSG_CANCEL[code], run_id)


def resume() -> Dict[str, Any]:
    """Retoma a execução do primeiro passo sem sucesso em diante (POST, §7.2, D-G6)."""
    _require_method("POST")
    ctx = _require_func("EXEC_SCRIPT")
    run_id = _text(request.post_vars.get("id"), 11)
    try:
        result = service.resume(ctx, _client_ip(), run_id)
    except RepoNotFound:
        _not_found(_MSG_RUN_NOT_FOUND)
        return _unreachable()
    except AccessDenied:
        _denied()
        return _unreachable()
    except OperationDenied as exc:
        return _go("warning", exc.message, run_id)
    except RepoError:
        _log.exception("falha ao retomar execucao de grupo (login=%s execucao=%r)",
                       ctx["login"], run_id, extra={"action": "GROUP_RUN_RESUME"})
        return _go("error", _MSG_ACTION_FAILED, run_id)
    return _go("success", u"Execução retomada no passo %s (ticket #%s)."
               % (result["step_order"], result["ticket_id"]), run_id)
