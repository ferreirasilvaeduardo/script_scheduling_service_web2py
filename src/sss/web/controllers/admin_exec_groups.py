# -*- coding: utf-8 -*-
"""Cadastro de grupos de execução (CR-042 G4; README §2.4.3): ADMINISTRAÇÃO > Grupos de Execução.

As regras ficam em services/admin_exec_groups_service.py (G3); o padrão das telas, em
docs/ADMIN_CRUD_PATTERN.md. Todas as rotas exigem MANAGE_EXEC_GROUPS (403 sem ela, D-G4).

* O formulário do grupo edita só o cabeçalho (nome e descrição); cada passo tem o seu
  formulário em etapas (D-G11): script, ambiente e questionário com as respostas fixas.
* Mover, remover e desativar usam a versão do grupo inteiro, que cobre os passos.
* Com execução em andamento, a edição e a desativação são permitidas, com o aviso (D-G8).

CSRF e Origin de todo POST são validados em app/security.py.
"""
from typing import Any, Callable, Dict, Optional, cast

from sss.persistence.repo_errors import RepoConflict, RepoError, RepoNotFound
from sss.services import admin_crud
from sss.services import admin_exec_groups_service as service
from sss.services.admin_crud import AccessDenied, OperationDenied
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
_PARAM_PREFIX = "p_"
_CHOICES = ("script", "environment")
_MSG_NOT_FOUND = u"Grupo de execução não encontrado."
_MSG_STEP_NOT_FOUND = u"Grupo ou passo não encontrado."
_MSG_LIST_FAILED = u"Não foi possível carregar os grupos. Tente novamente em instantes."
_MSG_ACTION_FAILED = u"Não foi possível concluir a operação. Tente novamente em instantes."


def _unreachable() -> Dict[str, Any]:
    # denied, not_found e redirect sempre lançam HTTP; o tipo só fecha o caminho para o mypy
    # (o tipo de "nunca retorna" do typing não existe no 3.6.0; ver test_py36_compat).
    raise AssertionError("a resposta HTTP ja foi enviada")  # pragma: no cover


def _form_url(group_id: Any) -> str:
    return str(URL(c="admin_exec_groups", f="form", args=[group_id]))


def _back(group_id: Any, kind: str, message: str) -> Dict[str, Any]:
    """Volta ao formulário do grupo (ou à lista, sem id) com a mensagem; sempre lança HTTP 303."""
    session.flash = {"kind": kind, "message": message}
    redirect(_form_url(group_id) if group_id else str(URL(c="admin_exec_groups", f="index")))
    return _unreachable()


def _form_page(data: Dict[str, Any], errors: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    errs = errors or {}
    if data.get("id"):
        response.title = u"Grupo %s — SSS" % data.get("name", "")
    else:
        response.title = u"Novo grupo de execução — SSS"
    response.view = "admin_exec_groups/form.html"
    fields = [{"name": n, "error": errs.get(n)} for n in ("name", "description")]
    return dict(group=data, errors=errs, general_error=errs.get(admin_crud.GENERAL_FIELD),
                focus_field=_ui.first_invalid_field(fields), step_max=service.STEP_MAX)


def _step_page(data: Dict[str, Any]) -> Dict[str, Any]:
    errors = data.get("errors") or {}
    order = data.get("step_order")
    name = data["group"]["name"]
    response.title = (u"Passo %d do grupo %s — SSS" % (order, name) if order
                      else u"Novo passo do grupo %s — SSS" % name)
    response.view = "admin_exec_groups/step_form.html"
    fields = [{"name": "on_failure", "error": errors.get("on_failure")}]
    fields.extend({"name": f["name"], "error": f["error"]} for f in data.get("fields") or ())
    return dict(data=data, form={"fields": data.get("fields") or []}, errors=errors,
                general_error=errors.get(admin_crud.GENERAL_FIELD),
                focus_field=_ui.first_invalid_field(fields))


def _post_answers() -> Dict[str, Any]:
    answers = {}
    for key, value in request.post_vars.items():
        if isinstance(key, str) and key.startswith(_PARAM_PREFIX):
            answers[key[len(_PARAM_PREFIX):]] = value
    return answers


def index() -> Dict[str, Any]:
    """Lista dos grupos com o número de passos, a situação e a última execução."""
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
        return _unreachable()
    except RepoError:
        _log.exception("falha ao listar grupos de execucao (login=%s)", ctx["login"],
                       extra={"action": _FUNC})
        result = {"items": [], "total": 0, "page": 1, "size": size}
        error = _MSG_LIST_FAILED
    response.title = u"Grupos de Execução — SSS"
    return dict(result=result, error=error, active_filters=filters, size=size,
                query_params=dict(filters, size=size))


def form() -> Dict[str, Any]:
    """Inclusão (sem id) ou edição do cabeçalho, com a lista de passos do grupo."""
    _require_method("GET", "HEAD")
    ctx = _require_func(_FUNC)
    try:
        data = service.form(ctx, _text(request.args(0), 11))
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
        return _unreachable()
    except AccessDenied:
        _denied()
        return _unreachable()
    return _form_page(data)


def save() -> Dict[str, Any]:
    """Grava o cabeçalho (nome e descrição); na inclusão, volta ao formulário para os passos."""
    _require_method("POST")
    ctx = _require_func(_FUNC)
    group_id = _text(request.post_vars.get("id"), 11)
    submitted = {
        "name": _text(request.post_vars.get("name"), service.NAME_MAX_LENGTH + 50),
        "description": _text(request.post_vars.get("description"),
                             service.DESCRIPTION_MAX_LENGTH + 50),
        "version": _text(request.post_vars.get("version"), 64),
    }
    try:
        saved_id, errors = service.save(ctx, _client_ip(), group_id, submitted)
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
        return _unreachable()
    except AccessDenied:
        _denied()
        return _unreachable()
    except RepoError:
        _log.exception("falha ao salvar grupo de execucao (login=%s id=%r)", ctx["login"],
                       group_id, extra={"action": _FUNC})
        saved_id, errors = None, {admin_crud.GENERAL_FIELD: admin_crud.MSG_FAILURE}
    if not errors:
        message = (u"Grupo salvo com sucesso." if group_id
                   else u"Grupo incluído. Agora inclua os passos, na ordem em que vão rodar.")
        return _back(saved_id, "success", message)
    conflict = errors.get(admin_crud.GENERAL_FIELD) == admin_crud.MSG_CONFLICT
    try:
        data = service.form(ctx, group_id or None)
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
        return _unreachable()
    except RepoError:
        return _back(None, "error", _MSG_ACTION_FAILED)
    if not conflict:
        # No conflito, o formulário volta com os dados atuais e a versão nova (ADMIN_CRUD_PATTERN).
        data = dict(data, name=submitted["name"] or "",
                    description=submitted["description"] or "")
    # Status 200: um 4xx seria trocado pela página de erro.
    response.flash = {"kind": "error", "message": errors.get(admin_crud.GENERAL_FIELD)
                      or _ui.message("form_errors")}
    return _form_page(data, errors)


def step_form() -> Dict[str, Any]:
    """Formulário de um passo em etapas (D-G11).

    ?step=<ordem>&script_id=&environment=; choose=script ou choose=environment refaz a escolha
    na edição (botões "Trocar").
    """
    _require_method("GET", "HEAD")
    ctx = _require_func(_FUNC)
    group_id = _text(request.args(0), 11)
    choose = _text(request.get_vars.get("choose"), 20)
    try:
        data = service.step_form(ctx, group_id, _text(request.get_vars.get("step"), 4),
                                 _text(request.get_vars.get("script_id"), 11),
                                 _text(request.get_vars.get("environment"), 30),
                                 choose=choose if choose in _CHOICES else None)
    except RepoNotFound:
        _not_found(_MSG_STEP_NOT_FOUND)
        return _unreachable()
    except AccessDenied:
        _denied()
        return _unreachable()
    except OperationDenied as exc:
        return _back(group_id, "warning", exc.message)
    return _step_page(data)


def save_step() -> Dict[str, Any]:
    """Inclui (sem step_order, no fim da lista) ou altera um passo do grupo."""
    _require_method("POST")
    ctx = _require_func(_FUNC)
    group_id = _text(request.post_vars.get("id"), 11)
    step_order = _text(request.post_vars.get("step_order"), 4)
    script_id = _text(request.post_vars.get("script_id"), 11)
    environment = _text(request.post_vars.get("environment"), 30)
    on_failure = _text(request.post_vars.get("on_failure"), 20)
    answers = _post_answers()
    data = {"version": _text(request.post_vars.get("version"), 64), "script_id": script_id,
            "environment": environment, "on_failure": on_failure, "answers": answers}
    try:
        _saved, errors = service.save_step(ctx, _client_ip(), group_id, step_order, data)
    except RepoNotFound:
        _not_found(_MSG_STEP_NOT_FOUND)
        return _unreachable()
    except AccessDenied:
        _denied()
        return _unreachable()
    except RepoError:
        _log.exception("falha ao salvar passo do grupo (login=%s id=%r passo=%r)", ctx["login"],
                       group_id, step_order, extra={"action": _FUNC})
        errors = {admin_crud.GENERAL_FIELD: admin_crud.MSG_FAILURE}
    if not errors:
        message = (u"Passo %s salvo com sucesso." % step_order if step_order
                   else u"Passo incluído no fim da lista.")
        return _back(group_id, "success", message)
    conflict = errors.get(admin_crud.GENERAL_FIELD) == admin_crud.MSG_CONFLICT
    try:
        page = service.step_form(ctx, group_id, step_order, script_id, environment,
                                 values=None if conflict else answers,
                                 errors=None if conflict else errors)
    except RepoNotFound:
        _not_found(_MSG_STEP_NOT_FOUND)
        return _unreachable()
    except OperationDenied as exc:
        return _back(group_id, "warning", exc.message)
    except RepoError:
        return _back(group_id, "error", _MSG_ACTION_FAILED)
    if not conflict:
        page["errors"] = errors
        if on_failure in service.ON_FAILURE_LABELS:
            page["on_failure"] = on_failure
    response.flash = {"kind": "error", "message": errors.get(admin_crud.GENERAL_FIELD)
                      or _ui.message("form_errors")}
    return _step_page(page)


def _step_action(action: Callable[..., Any], success: str, *extra: Any) -> Any:
    """Ação de POST sobre um passo (mover ou remover), sempre de volta ao formulário do grupo."""
    _require_method("POST")
    ctx = _require_func(_FUNC)
    group_id = _text(request.post_vars.get("id"), 11)
    step_order = _text(request.post_vars.get("step_order"), 4)
    version = _text(request.post_vars.get("version"), 64)
    try:
        args = (ctx, _client_ip(), group_id, step_order) + extra + (version,)
        action(*args)
    except RepoNotFound:
        _not_found(_MSG_STEP_NOT_FOUND)
        return _unreachable()
    except AccessDenied:
        _denied()
        return _unreachable()
    except RepoConflict:
        return _back(group_id, "warning", admin_crud.MSG_CONFLICT)
    except OperationDenied as exc:
        return _back(group_id, "warning", exc.message)
    except RepoError:
        _log.exception("falha ao alterar os passos do grupo (login=%s id=%r passo=%r)",
                       ctx["login"], group_id, step_order, extra={"action": _FUNC})
        return _back(group_id, "error", _MSG_ACTION_FAILED)
    return _back(group_id, "success", success % step_order)


def step_up() -> Any:
    """Troca o passo com o de cima (POST)."""
    return _step_action(service.move_step, u"Passo %s movido para cima.", "up")


def step_down() -> Any:
    """Troca o passo com o de baixo (POST)."""
    return _step_action(service.move_step, u"Passo %s movido para baixo.", "down")


def step_remove() -> Any:
    """Remove o passo e renumera os seguintes (POST)."""
    return _step_action(service.remove_step,
                        u"Passo %s removido; os passos seguintes foram renumerados.")


def toggle_active() -> Any:
    """Desativa ou reativa o grupo (POST, decisão D-G12); com execução em andamento, avisa
    (D-G8)."""
    _require_method("POST")
    ctx = _require_func(_FUNC)
    group_id = _text(request.post_vars.get("id"), 11)
    try:
        result = service.toggle_active(ctx, _client_ip(), group_id,
                                       _text(request.post_vars.get("version"), 64))
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
        return _unreachable()
    except AccessDenied:
        _denied()
        return _unreachable()
    except RepoConflict:
        return _back(group_id, "warning", admin_crud.MSG_CONFLICT)
    except RepoError:
        _log.exception("falha ao alterar a situacao do grupo (login=%s id=%r)", ctx["login"],
                       group_id, extra={"action": _FUNC})
        return _back(group_id, "error", _MSG_ACTION_FAILED)
    group = result["group"]
    if group["active"] == "Y":
        message = u"Grupo %s reativado: pode ser disparado de novo." % group["name"]
    else:
        message = u"Grupo %s desativado: não pode ser disparado nem retomado." % group["name"]
    if result.get("warning"):
        return _back(group_id, "warning", u"%s %s" % (message, result["warning"]))
    return _back(group_id, "success", message)
