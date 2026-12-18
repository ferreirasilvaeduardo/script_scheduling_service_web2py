# -*- coding: utf-8 -*-
"""Operação dos grupos de execução (CR-042 G5): disparo, lista, detalhe, cancelar e retomar.

docs/architecture/CR-042-exec-groups.md §5, §7, §8.2 e §9; README §5.14.

* Acesso à tela com EXEC_SCRIPT ou VIEW_LOGS, como Tickets. Uma execução é visível a quem a
  disparou (com EXEC_SCRIPT) ou a quem vê, pelo escopo de ambientes (VIEW_LOGS), os ambientes de
  todos os passos; fora disso, RepoNotFound (404).
* Disparar e retomar exigem EXEC_SCRIPT e rbac.can_execute em todos os passos que vão rodar; um
  passo negado recusa o pedido inteiro, com a mensagem que nomeia o passo (D-G4).
* O disparo compila o snapshot de cada passo a partir do params_json do cadastro (README §6) e
  grava tudo numa transação pelo repositório; a retomada usa o snapshot guardado (D-G6, D-G8).
* Cancelar exige que o usuário possa cancelar o ticket do passo atual (rbac.can_cancel, §5.6).
* As auditorias GROUP_RUN_* e as dos tickets são gravadas pelo repositório, na transação.
"""
import collections
import json
import re
import threading
from typing import Any, Dict, List, Optional, Tuple, cast

from sss.core import params_compiler
from sss.core import rbac
from sss.persistence.contracts import repo_group_runs as contract
from sss.persistence.repo_errors import RepoConflict, RepoNotFound, RepoViolation
from sss.platform import path_guard
from sss.services import admin_crud
from sss.services.admin_crud import AccessDenied, OperationDenied

_compiler = cast(Any, params_compiler)
_rbac = cast(Any, rbac)
_guard = cast(Any, path_guard)
_crud = cast(Any, admin_crud)
_not_found = cast(Any, RepoNotFound)
_denied = cast(Any, OperationDenied)
_access_denied = cast(Any, AccessDenied)

PRIORITY_FIELD = "priority"
DEFAULT_PRIORITY = 2
PRIORITY_LABELS = collections.OrderedDict((
    (1, u"1 — Urgente (exclusiva de administradores)"),
    (2, u"2 — Normal (padrão)"),
    (3, u"3 — Baixa"),
    (4, u"4 — Mínima"),
))
FILTER_STATUS = contract.RUN_STATUS
STEP_LABELS = {"WAITING": u"Não rodou", "QUEUED": u"Na fila", "SUCCESS": u"Deu certo",
               "FAILED": u"Deu erro", "CANCELLED": u"Cancelado"}

MSG_INACTIVE = u"O grupo %s está desativado: não pode ser disparado nem retomado."
MSG_NO_STEPS = u"O grupo %s não tem passos. Cadastre os passos antes de disparar."
MSG_RUNNING = (u"Este grupo já está em andamento (execução #%s). Acompanhe ou cancele a "
               u"execução antes de disparar de novo.")
MSG_STEP_DENIED = u"Não é possível rodar o passo %d (script %s, ambiente %s): %s."
MSG_STEP_PARAM = u"O passo %d (script %s, ambiente %s) tem uma resposta fixa inválida: %s"
MSG_STEP_UNAVAILABLE = (u"O passo %d (script %s, ambiente %s) não está disponível para "
                        u"execução neste servidor.")
MSG_PRIORITY = u"Selecione uma prioridade entre 1 e 4."
MSG_PRIORITY_ADMIN = u"A prioridade 1 é exclusiva de administradores."
MSG_RUN_PRIORITY_ADMIN = (u"Esta execução tem prioridade 1, que é exclusiva de "
                          u"administradores. Peça a um administrador para retomar.")
MSG_NOT_RUNNING = u"A execução #%d não está em andamento."
MSG_NOT_RESUMABLE = u"Só uma execução que terminou com erro ou foi cancelada pode ser retomada."
MSG_NOTHING_TO_REDO = u"Todos os passos desta execução deram certo: não há o que retomar."
MSG_NO_TICKET = u"O passo atual ainda não tem ticket. Tente de novo em instantes."
MSG_CHANGED = u"A execução mudou enquanto você a via. Confira a situação atual e tente de novo."
MSG_CANCEL = {
    "TERMINAL": u"O ticket do passo atual já estava encerrado; a execução termina no próximo "
                u"ciclo do agente.",
    "CANCELADO": u"Ticket do passo atual cancelado; a execução termina como cancelada no "
                 u"próximo ciclo do agente.",
    "SINALIZADO": u"Cancelamento pedido ao agente, que vai encerrar o passo atual; a execução "
                  u"termina como cancelada em seguida.",
    "JA_SINALIZADO": u"O cancelamento do passo atual já havia sido pedido.",
}
# Motivos do can_execute em linguagem clara (README §4.3.E); o código técnico fica no log.
DENY_REASONS = {
    "SCRIPT_INACTIVE": u"o script está desativado",
    "ENVIRONMENT_INACTIVE": u"o ambiente está desativado",
    "NOT_HOMOLOGATED": u"o script não está liberado neste ambiente",
    "NO_ENVIRONMENT": u"seu perfil não tem acesso a este ambiente",
    "NO_SCRIPT": u"seu perfil não pode rodar este script",
    "NO_FEATURE": u"seu perfil não pode rodar scripts",
}
DENY_DEFAULT = u"você não tem permissão para rodar este passo"

_GROUPS_PAGE = 200
_ENVIRONMENTS_PAGE = 1000
_RE_ID = re.compile(r"[0-9]{1,10}")


def _id(value: Any) -> Optional[int]:
    if isinstance(value, int) and not isinstance(value, bool):
        return value if value > 0 else None
    text = _crud.text(value, 11)
    if text is None or not _RE_ID.fullmatch(text) or int(text) < 1:
        return None
    return int(text)


def _last(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return value[-1] if value else None
    return value


def can_access(ctx: Any) -> bool:
    """Tela Execuções de Grupos: EXEC_SCRIPT ou VIEW_LOGS (CR-042 §9), como Tickets."""
    return bool(_rbac.has_feature(ctx, "EXEC_SCRIPT") or _rbac.has_feature(ctx, "VIEW_LOGS"))


def normalize_filters(input_value: Any) -> Dict[str, Any]:
    """Filtros da lista vindos do pedido: status (um dos estados) e group_id."""
    input_value = input_value or {}
    filters: Dict[str, Any] = {}
    status = _crud.text(input_value.get("status"), 20)
    if status in FILTER_STATUS:
        filters["status"] = status
    group_id = _id(input_value.get("group_id"))
    if group_id is not None:
        filters["group_id"] = group_id
    return filters


def step_label(step: Dict[str, Any]) -> str:
    """Situação do passo para a tela: o estado do ticket enquanto na fila; D-G10 na espera."""
    status = step.get("status")
    if status == "QUEUED":
        ticket_status = step.get("ticket_status")
        return {"PENDING": u"Esperando", "RUNNING": u"Rodando"}.get(
            ticket_status or "", STEP_LABELS["QUEUED"])
    label = STEP_LABELS.get(status or "", status or u"-")
    if status == "WAITING" and step.get("ticket_id") is not None:
        return u"%s (antes: ticket #%s)" % (label, step["ticket_id"])
    return label


class ExecGroupsService(object):
    """Operação dos grupos com repositórios e log injetados."""

    def __init__(self, exec_groups: Any, group_runs: Any, catalog: Any, tickets: Any,
                 log: Any) -> None:
        self._groups = exec_groups
        self._runs = group_runs
        self._catalog = catalog
        self._tickets = tickets
        self._log = log

    # ------------------------------------------------------------- acesso

    def _require_access(self, ctx: Any) -> None:
        if not can_access(ctx):
            raise _access_denied("SEM_ACESSO")

    def _require_exec(self, ctx: Any) -> None:
        if not _rbac.has_feature(ctx, "EXEC_SCRIPT"):
            raise _access_denied("SEM_EXEC_SCRIPT")

    def _scope(self, ctx: Any) -> Tuple[Any, Any]:
        """(environment_scope, requester) da lista (repo_group_runs.list: um OU)."""
        requester = ctx.get("login") if _rbac.has_feature(ctx, "EXEC_SCRIPT") else None
        if _rbac.has_feature(ctx, "VIEW_LOGS"):
            if ctx.get("is_admin") is True:
                return None, requester
            return sorted(ctx.get("environments") or ()), requester
        return [], requester

    def _can_see(self, ctx: Any, run: Dict[str, Any]) -> bool:
        if _rbac.has_feature(ctx, "EXEC_SCRIPT") and run.get("requested_by") == ctx.get("login"):
            return True
        if not _rbac.has_feature(ctx, "VIEW_LOGS"):
            return False
        if ctx.get("is_admin") is True:
            return True
        allowed = set(ctx.get("environments") or ())
        return all(s["environment"] in allowed for s in run.get("steps") or [])

    def _visible_run(self, ctx: Any, run_id: Any, action: str) -> Dict[str, Any]:
        rid = _id(run_id)
        if rid is None:
            raise _not_found("execucao invalida")
        run = cast(Dict[str, Any], self._runs.get(rid))
        if not self._can_see(ctx, run):
            self._log.warning("execucao de grupo fora do escopo (login=%s execucao=%s)",
                              ctx.get("login"), rid, extra={"action": action})
            raise _not_found("execucao fora do escopo")
        return run

    # --------------------------------------------------------- permissões

    def _environment(self, name: Any, cache: Dict[Any, Any]) -> Any:
        if "envs" not in cache:
            items = self._catalog.environments_list(page=1, size=_ENVIRONMENTS_PAGE)["items"]
            cache["envs"] = dict((e["name"], e) for e in items)
        return cache["envs"].get(name)

    def _script(self, script_id: Any, cache: Dict[Any, Any]) -> Any:
        key = ("script", script_id)
        if key not in cache:
            try:
                cache[key] = self._catalog.scripts_get(int(script_id))
            except RepoNotFound:
                cache[key] = None
        return cache[key]

    def _step_denial(self, ctx: Any, step: Dict[str, Any], cache: Dict[Any, Any]) -> Any:
        """None se o usuário pode rodar o passo; senão a mensagem que nomeia o passo e o motivo."""
        script = self._script(step["script_id"], cache)
        env = self._environment(step["environment"], cache)
        name = script["name"] if script else u"#%s" % step["script_id"]
        if script is None or env is None:
            reason = "INVALID_DATA"
            ok = False
        else:
            ok, reason = _rbac.can_execute(ctx, script, env,
                                           self._catalog.homologation_get(script["id"]))
        if ok:
            return None
        self._log.info("passo de grupo negado (login=%s script_id=%s environment=%s reason=%s)",
                       ctx.get("login"), step["script_id"], step["environment"], reason,
                       extra={"action": "RBAC"})
        return MSG_STEP_DENIED % (int(step["step_order"]), name, step["environment"],
                                  DENY_REASONS.get(reason, DENY_DEFAULT))

    def _check_steps(self, ctx: Any, steps: List[Dict[str, Any]], cache: Dict[Any, Any]) -> None:
        for step in steps:
            message = self._step_denial(ctx, step, cache)
            if message is not None:
                raise _denied(message)

    def _compile_step(self, ctx: Any, step: Dict[str, Any], cache: Dict[Any, Any]) -> str:
        """Snapshot do passo a partir das respostas fixas (README §6, como no desdobro)."""
        script = self._script(step["script_id"], cache)
        label = (int(step["step_order"]), script["name"], step["environment"])
        try:
            _guard.validate_registration(script["path_file"])
            _guard.check_forbidden_dirs(script["path_file"])
        except path_guard.PathGuardError as exc:
            self._log.warning("caminho do script recusado no disparo do grupo (login=%s "
                              "script_id=%s code=%s)", ctx.get("login"), script["id"],
                              getattr(exc, "code", None), extra={"action": "GROUP_RUN_CREATE"})
            raise _denied(MSG_STEP_UNAVAILABLE % label)
        try:
            answers = json.loads(step.get("params_json") or "{}")
        except ValueError:
            answers = None
        if not isinstance(answers, dict):
            reason = u"as respostas guardadas não podem ser lidas; edite o passo no cadastro."
            raise _denied(MSG_STEP_PARAM % (label + (reason,)))
        links = [v for v in self._catalog.script_params_get(script["id"])
                 if v.get("active") == "Y"]
        snapshot, _resolved, errors = _compiler.compile_snapshot(script, links, answers,
                                                                 self._tickets.now())
        if errors:
            code = sorted(errors)[0]
            labels = dict((v["code"], v.get("label") or v["code"]) for v in links)
            field = labels.get(code, code)
            reason = u"%s: %s Edite o passo no cadastro." % (field, errors[code])
            raise _denied(MSG_STEP_PARAM % (label + (reason,)))
        return cast(str, snapshot)

    def _priority(self, ctx: Any, value: Any, errors: Dict[str, str]) -> Optional[int]:
        value = _last(value)
        priority = DEFAULT_PRIORITY if value in (None, "") else _id(value)
        if priority is not None and _rbac.allowed_priority(ctx, priority):
            return priority
        errors[PRIORITY_FIELD] = MSG_PRIORITY_ADMIN if priority == 1 else MSG_PRIORITY
        return None

    def priorities(self, ctx: Any) -> List[Tuple[int, str]]:
        return [(p, label) for p, label in PRIORITY_LABELS.items()
                if _rbac.allowed_priority(ctx, p)]

    def _group_for_run(self, ctx: Any, group_id: Any) -> Dict[str, Any]:
        gid = _id(group_id)
        if gid is None:
            raise _not_found("grupo invalido")
        group = cast(Dict[str, Any], self._groups.get(gid))
        if group.get("active") != "Y":
            raise _denied(MSG_INACTIVE % group["name"])
        if not group.get("steps"):
            raise _denied(MSG_NO_STEPS % group["name"])
        return group

    # ------------------------------------------------------------- consulta

    def available_groups(self, ctx: Any) -> List[Dict[str, Any]]:
        """Grupos ativos com passos que o usuário pode disparar (can_execute em todos)."""
        self._require_access(ctx)
        if not _rbac.has_feature(ctx, "EXEC_SCRIPT"):
            return []
        cache: Dict[Any, Any] = {}
        result, page = [], 1
        while True:
            items = self._groups.list(filters={"active": "Y"}, page=page,
                                      size=_GROUPS_PAGE)["items"]
            for item in items:
                if not item.get("step_count"):
                    continue
                group = self._groups.get(item["id"])
                steps = group.get("steps") or []
                if all(self._step_denial(ctx, s, cache) is None for s in steps):
                    result.append({"id": group["id"], "name": group["name"],
                                   "description": group.get("description") or "",
                                   "step_count": len(steps)})
            if len(items) < _GROUPS_PAGE:
                return result
            page += 1

    def list_runs(self, ctx: Any, filters: Any, page: Any, size: Any) -> Dict[str, Any]:
        """Execuções no escopo do usuário (CR-042 §9), da mais recente para a mais antiga."""
        self._require_access(ctx)
        scope, requester = self._scope(ctx)
        return cast(Dict[str, Any], self._runs.list(filters=filters, page=page, size=size,
                                                    environment_scope=scope,
                                                    requester=requester))

    def view(self, ctx: Any, run_id: Any) -> Dict[str, Any]:
        """Detalhe da execução visível, com os passos, a situação de cada um e as ações."""
        self._require_access(ctx)
        run = self._visible_run(ctx, run_id, "GROUP_RUN_VIEW")
        steps = []
        for step in run.get("steps") or []:
            steps.append(dict(step, label=step_label(step),
                              current=int(step["step_order"]) == int(run["current_step"])))
        group = self._groups.get(run["group_id"])
        return dict(run, steps=steps, group_active=group.get("active") == "Y",
                    can_cancel=self._can_cancel(ctx, run),
                    can_resume=self._can_resume(ctx, run, group))

    def _current_ticket(self, run: Dict[str, Any]) -> Any:
        for step in run.get("steps") or []:
            if int(step["step_order"]) == int(run["current_step"]):
                if step.get("status") == "QUEUED" and step.get("ticket_id") is not None:
                    return self._tickets.get(int(step["ticket_id"]))
                return None
        return None

    def _can_cancel(self, ctx: Any, run: Dict[str, Any]) -> bool:
        if run.get("status") != "RUNNING":
            return False
        try:
            ticket = self._current_ticket(run)
        except RepoNotFound:
            return False
        return bool(ticket is not None and ticket.get("status") in ("PENDING", "RUNNING")
                    and _rbac.can_cancel(ctx, ticket))

    def _redo_steps(self, run: Dict[str, Any]) -> List[Dict[str, Any]]:
        first = contract.first_to_redo(run.get("steps") or [])
        if first is None:
            return []
        return [s for s in run.get("steps") or [] if int(s["step_order"]) >= first]

    def _can_resume(self, ctx: Any, run: Dict[str, Any], group: Dict[str, Any]) -> bool:
        if run.get("status") not in contract.RESUMABLE or group.get("active") != "Y":
            return False
        if not _rbac.has_feature(ctx, "EXEC_SCRIPT"):
            return False
        if not _rbac.allowed_priority(ctx, int(run["priority"])):
            return False
        steps = self._redo_steps(run)
        cache: Dict[Any, Any] = {}
        return bool(steps) and all(self._step_denial(ctx, s, cache) is None for s in steps)

    # ----------------------------------------------------------- disparo

    def run_form(self, ctx: Any, group_id: Any) -> Dict[str, Any]:
        """Dados do disparo (GET): grupo, passos e prioridades. Recusa como o POST (§5, 1 e 2).

        Lança RepoNotFound, AccessDenied (sem EXEC_SCRIPT) e OperationDenied (grupo inativo,
        sem passos ou passo negado).
        """
        self._require_exec(ctx)
        group = self._group_for_run(ctx, group_id)
        cache: Dict[Any, Any] = {}
        self._check_steps(ctx, group["steps"], cache)
        running = self._runs.running_for_group(group["id"])
        steps = [{"step_order": int(s["step_order"]),
                  "script_name": self._script(s["script_id"], cache)["name"],
                  "environment": s["environment"],
                  "production": (self._environment(s["environment"], cache) or {}).get(
                      "is_production") == "Y",
                  "on_failure": s["on_failure"]} for s in group["steps"]]
        return {"group": {"id": group["id"], "name": group["name"],
                          "description": group.get("description") or ""},
                "steps": steps, "priorities": self.priorities(ctx), "running": running}

    def run(self, ctx: Any, ip: Any, group_id: Any, priority: Any) -> Tuple[Any, Dict[str, str]]:
        """Dispara o grupo (§5): (id da execução, {}) ou (None, erros por campo).

        Lança RepoNotFound, AccessDenied e OperationDenied (grupo inativo ou sem passos, passo
        negado, resposta fixa inválida, grupo já em andamento pela D-G3).
        """
        self._require_exec(ctx)
        group = self._group_for_run(ctx, group_id)
        cache: Dict[Any, Any] = {}
        self._check_steps(ctx, group["steps"], cache)
        errors: Dict[str, str] = {}
        prio = self._priority(ctx, priority, errors)
        if errors:
            return None, errors
        steps = [{"script_id": int(s["script_id"]), "environment": s["environment"],
                  "on_failure": s["on_failure"],
                  "submitted_params": self._compile_step(ctx, s, cache)}
                 for s in group["steps"]]
        data = {"group_id": group["id"], "priority": prio, "requested_by": ctx["login"],
                "source_ip": ip}
        try:
            run_id = self._runs.create(data, steps, actor=ctx["login"], ip=ip)
        except RepoViolation as exc:
            if getattr(exc, "constraint", None) == contract.IX_RUNNING:
                raise _denied(MSG_RUNNING % self._runs.running_for_group(group["id"]))
            raise
        except RepoConflict:
            raise _denied(MSG_INACTIVE % group["name"])
        self._log.info("grupo disparado (login=%s grupo=%s execucao=%s passos=%d prioridade=%s "
                       "ip=%s)", ctx["login"], group["id"], run_id, len(steps), prio, ip,
                       extra={"action": "GROUP_RUN_CREATE"})
        return run_id, {}

    # ------------------------------------------------ cancelar e retomar

    def cancel(self, ctx: Any, ip: Any, run_id: Any) -> str:
        """Cancela o ticket do passo atual (§7.1); devolve o código (chaves de MSG_CANCEL).

        Lança RepoNotFound (fora do escopo), AccessDenied (sem poder cancelar o ticket) e
        OperationDenied (execução fora de RUNNING ou passo sem ticket).
        """
        self._require_access(ctx)
        run = self._visible_run(ctx, run_id, "GROUP_RUN_CANCEL")
        if run.get("status") != "RUNNING":
            raise _denied(MSG_NOT_RUNNING % run["id"])
        ticket = self._current_ticket(run)
        if ticket is None:
            raise _denied(MSG_NO_TICKET)
        if not _rbac.can_cancel(ctx, ticket):
            self._log.warning("cancelamento de grupo negado (login=%s execucao=%s ticket=%s)",
                              ctx.get("login"), run["id"], ticket["id"],
                              extra={"action": "RBAC"})
            raise _access_denied("SEM_CANCELAMENTO")
        try:
            code = cast(str, self._runs.request_cancel(run["id"], ctx["login"], ip))
        except RepoConflict:
            raise _denied(MSG_CHANGED)
        self._log.info("cancelamento de execucao de grupo (login=%s execucao=%s ticket=%s "
                       "resultado=%s ip=%s)", ctx["login"], run["id"], ticket["id"], code, ip,
                       extra={"action": "GROUP_RUN_CANCEL"})
        return code

    def resume(self, ctx: Any, ip: Any, run_id: Any) -> Dict[str, Any]:
        """Retoma a execução (§7.2, D-G6): devolve {'step_order', 'ticket_id'}.

        Lança RepoNotFound, AccessDenied (sem EXEC_SCRIPT) e OperationDenied (não retomável,
        grupo inativo, prioridade 1 sem ser admin, passo negado ou grupo em andamento).
        """
        self._require_exec(ctx)
        run = self._visible_run(ctx, run_id, "GROUP_RUN_RESUME")
        if run.get("status") not in contract.RESUMABLE:
            raise _denied(MSG_NOT_RESUMABLE)
        group = self._groups.get(run["group_id"])
        if group.get("active") != "Y":
            raise _denied(MSG_INACTIVE % group["name"])
        if not _rbac.allowed_priority(ctx, int(run["priority"])):
            raise _denied(MSG_RUN_PRIORITY_ADMIN)
        steps = self._redo_steps(run)
        if not steps:
            raise _denied(MSG_NOTHING_TO_REDO)
        self._check_steps(ctx, steps, {})
        try:
            result = cast(Dict[str, Any], self._runs.resume(run["id"], ctx["login"], ip))
        except RepoViolation as exc:
            if getattr(exc, "constraint", None) == contract.IX_RUNNING:
                raise _denied(MSG_RUNNING % self._runs.running_for_group(run["group_id"]))
            raise
        except RepoConflict:
            raise _denied(MSG_CHANGED)
        self._log.info("execucao de grupo retomada (login=%s execucao=%s passo=%s ticket=%s "
                       "ip=%s)", ctx["login"], run["id"], result.get("step_order"),
                       result.get("ticket_id"), ip, extra={"action": "GROUP_RUN_RESUME"})
        return result


_default: Any = None
_default_lock = threading.Lock()


def _service() -> Any:
    global _default
    with _default_lock:
        if _default is None:
            from sss.config import app_context
            from sss.config import sss_logging
            from sss.persistence import repo_factory
            factory = repo_factory
            _default = ExecGroupsService(
                exec_groups=factory.get("exec_groups"),
                group_runs=factory.get("group_runs"),
                catalog=factory.get("catalog"),
                tickets=factory.get("tickets"),
                log=sss_logging.get_logger("sss_web", app_context.require_config()),
            )
        return _default


def available_groups(ctx: Any) -> Any:
    """Grupos que o usuário pode disparar (serviço padrão)."""
    return _service().available_groups(ctx)


def list_runs(ctx: Any, filters: Any, page: Any, size: Any) -> Any:
    """Página de execuções no escopo (serviço padrão)."""
    return _service().list_runs(ctx, filters, page, size)


def view(ctx: Any, run_id: Any) -> Any:
    """Detalhe da execução (serviço padrão)."""
    return _service().view(ctx, run_id)


def run_form(ctx: Any, group_id: Any) -> Any:
    """Dados do disparo (serviço padrão)."""
    return _service().run_form(ctx, group_id)


def run(ctx: Any, ip: Any, group_id: Any, priority: Any) -> Any:
    """Disparo do grupo (serviço padrão)."""
    return _service().run(ctx, ip, group_id, priority)


def cancel(ctx: Any, ip: Any, run_id: Any) -> Any:
    """Cancelamento da execução (serviço padrão)."""
    return _service().cancel(ctx, ip, run_id)


def resume(ctx: Any, ip: Any, run_id: Any) -> Any:
    """Retomada da execução (serviço padrão)."""
    return _service().resume(ctx, ip, run_id)
