# -*- coding: utf-8 -*-
"""Repositório FAKE em memória das execuções de grupo (CR-042 G2; paridade com o Oracle).

Ordem dos locks: lock_group_runs, lock_exec_groups e, dentro do repositório de tickets,
lock_tickets e lock_audit. Como a memória não tem ROLLBACK, tudo o que o Oracle recusaria (grupo
inexistente ou inativo, FK, a D-G3 e as regras do ticket) é conferido antes da primeira gravação; o
ticket é a primeira gravação e valida tudo antes de gravar, e o que vem depois dele não falha.
"""
import copy
from typing import Any, Dict, Iterable, List, Optional, cast

from sss.persistence.contracts.repo_group_runs import (
    AUDIT_ENTITY, IX_RUNNING, RESUMABLE, RepoGroupRuns, cancel_detail, check_run, create_detail,
    first_to_redo, resume_detail, step_ticket,
)
from sss.persistence.fake import store as fake_store
from sss.persistence.fake.tickets import RepoTicketsFake
from sss.persistence.repo_errors import RepoConflict, RepoNotFound, RepoViolation

_RUN_FIELDS = ("id", "group_id", "status", "priority", "requested_by", "source_ip", "current_step",
               "step_count", "started_at", "finished_at", "created_at", "created_by",
               "updated_at", "updated_by")
_STEP_FIELDS = ("id", "step_order", "script_id", "environment", "on_failure", "ticket_id",
                "status")
_LAST_FIELDS = ("id", "status", "current_step", "step_count", "started_at", "finished_at")
_violation = cast(Any, RepoViolation)
_conflict = cast(Any, RepoConflict)
_not_found = cast(Any, RepoNotFound)
_paginate = cast(Any, fake_store).paginate


class RepoGroupRunsFake(RepoGroupRuns):
    """Implementação em memória de RepoGroupRuns com paridade estrita ao Oracle."""

    def __init__(self, store: Any) -> None:
        self._store = store
        self._tickets = cast(Any, RepoTicketsFake)(store)  # type: Any

    # ------------------------------------------------------------------ utilitários

    def _run_row(self, run_id: int) -> Dict[str, Any]:
        row = self._store.group_runs.get(run_id)
        if row is None:
            raise _not_found("Execucao ID %s nao encontrada" % run_id)
        return cast(Dict[str, Any], row)

    def _steps_of(self, run_id: int) -> List[Dict[str, Any]]:
        rows = [s for s in self._store.group_run_steps.values() if s["run_id"] == run_id]
        return sorted(rows, key=lambda s: s["step_order"])

    def _group(self, group_id: int) -> Dict[str, Any]:
        group = self._store.exec_groups.get(group_id)
        if group is None:
            raise _not_found("Grupo ID %s nao encontrado" % group_id)
        return cast(Dict[str, Any], group)

    def _running_id(self, group_id: int) -> Optional[int]:
        for row in self._store.group_runs.values():
            if row["group_id"] == group_id and row["status"] == "RUNNING":
                return int(row["id"])
        return None

    def _check_running(self, group_id: int, run_id: Optional[int] = None) -> None:
        """Índice único da D-G3: outra execução RUNNING do grupo recusa a gravação."""
        other = self._running_id(group_id)
        if other is not None and other != run_id:
            raise _violation("Grupo ID %s ja tem execucao em andamento (#%d)" % (group_id, other),
                             constraint=IX_RUNNING)

    def _audit(self, actor: str, ip: Optional[str], action: str, run_id: int, detail: str) -> None:
        self._store.register_internal_audit(actor, ip, action, AUDIT_ENTITY, run_id, detail)

    def _view(self, row: Dict[str, Any]) -> Dict[str, Any]:
        item = dict((f, copy.deepcopy(row.get(f))) for f in _RUN_FIELDS)
        group = self._store.exec_groups.get(row["group_id"])
        item["group_name"] = group["name"] if group else None
        return item

    # ------------------------------------------------------------------ leituras

    def get(self, id: int) -> Dict[str, Any]:
        with self._store.lock_group_runs:
            run = self._view(self._run_row(int(id)))
            steps = []
            for step in self._steps_of(run["id"]):
                item = dict((f, step.get(f)) for f in _STEP_FIELDS)
                script = self._store.scripts.get(step["script_id"])
                item["script_name"] = script["name"] if script else None
                ticket = self._store.tickets.get(step["ticket_id"]) if step["ticket_id"] else None
                item["ticket_status"] = ticket["status"] if ticket else None
                steps.append(item)
            run["steps"] = steps
            return run

    def list(self, filters: Optional[Dict[str, Any]] = None, page: int = 1, size: int = 20,
             environment_scope: Optional[Iterable[str]] = None,
             requester: Optional[str] = None) -> Dict[str, Any]:
        filters = filters or {}
        scope = None if environment_scope is None else set(environment_scope)
        status_f = filters.get("status")
        if status_f and not isinstance(status_f, (list, tuple, set, frozenset)):
            status_f = [status_f]
        with self._store.lock_group_runs:
            items = []
            for row in self._store.group_runs.values():
                if scope is not None:
                    envs = set(s["environment"] for s in self._steps_of(row["id"]))
                    mine = requester is not None and row["requested_by"] == requester
                    if not mine and not envs <= scope:
                        continue
                group_f = filters.get("group_id")
                if group_f is not None and row["group_id"] != int(group_f):
                    continue
                if status_f and row["status"] not in status_f:
                    continue
                if filters.get("requested_by") and row["requested_by"] != filters["requested_by"]:
                    continue
                items.append(self._view(row))
            items.sort(key=lambda r: (r["created_at"], r["id"]), reverse=True)
            return cast(Dict[str, Any], _paginate(items, page=page, size=size))

    def running_for_group(self, group_id: int) -> Optional[int]:
        with self._store.lock_group_runs:
            return self._running_id(int(group_id))

    def last_by_group(self, group_ids: Iterable[int]) -> Dict[int, Dict[str, Any]]:
        wanted = set(int(g) for g in group_ids)
        result = {}  # type: Dict[int, Dict[str, Any]]
        with self._store.lock_group_runs:
            for row in self._store.group_runs.values():
                gid = row["group_id"]
                if gid not in wanted:
                    continue
                best = result.get(gid)
                if best is None or (row["created_at"], row["id"]) > (best["_crt"], best["id"]):
                    result[gid] = dict((f, row[f]) for f in _LAST_FIELDS)
                    result[gid]["_crt"] = row["created_at"]
        for item in result.values():
            del item["_crt"]
        return result

    def by_ticket(self, ticket_id: int) -> Optional[Dict[str, Any]]:
        with self._store.lock_group_runs:
            for step in self._store.group_run_steps.values():
                if step["ticket_id"] == int(ticket_id):
                    run = self._store.group_runs[step["run_id"]]
                    return {"run_id": run["id"], "group_id": run["group_id"],
                            "group_name": self._store.exec_groups[run["group_id"]]["name"],
                            "step_order": step["step_order"], "step_count": run["step_count"]}
            return None

    # ------------------------------------------------------------------ gravações

    def create(self, run: Dict[str, Any], steps: List[Dict[str, Any]], actor: str,
               ip: Optional[str] = None) -> int:
        rec_actor = self._store.record_actor(actor=actor)
        checked = check_run(run, steps)
        gid = checked["group_id"]
        with self._store.lock_group_runs, self._store.lock_exec_groups:
            group = self._group(gid)
            if group["active"] != "Y":
                raise _conflict("Grupo ID %s inativo" % gid)
            self._store.check_fk(self._store.login_exists(checked["requested_by"]),
                                 "fk_tbsss_grn_usr")
            for step in checked["steps"]:
                self._store.check_fk(step["script_id"] in self._store.scripts, "fk_tbsss_grs_scr")
                self._store.check_fk(self._store.environment_exists(step["environment"]),
                                     "fk_tbsss_grs_env")
            self._check_running(gid)
            # Primeira gravação: o ticket do passo 1 (valida tudo antes de gravar, TICKET_CREATE).
            first = checked["steps"][0]
            ticket_id = self._tickets.create(step_ticket(checked, first, checked["source_ip"]),
                                             actor=rec_actor)
            run_id = self._store.next_id("tbsss_group_runs")
            now = self._store.now()
            row = {"id": run_id, "group_id": gid, "status": "RUNNING",
                   "priority": checked["priority"], "requested_by": checked["requested_by"],
                   "source_ip": checked["source_ip"], "current_step": 1,
                   "step_count": len(checked["steps"]), "started_at": now, "finished_at": None}
            self._store.group_runs[run_id] = self._store.stamp_insert(row, rec_actor)
            for step in checked["steps"]:
                sid = self._store.next_id("tbsss_group_run_steps")
                queued = step["step_order"] == 1
                srow = dict(step, id=sid, run_id=run_id, ticket_id=ticket_id if queued else None,
                            status="QUEUED" if queued else "WAITING")
                self._store.group_run_steps[sid] = self._store.stamp_insert(srow, rec_actor)
            self._audit(rec_actor, ip, "GROUP_RUN_CREATE", run_id,
                        create_detail(group["name"], run_id, len(checked["steps"]),
                                      checked["priority"]))
            return int(run_id)

    def request_cancel(self, id: int, actor: str, ip: Optional[str] = None) -> str:
        rec_actor = self._store.record_actor(actor=actor)
        with self._store.lock_group_runs:
            run = self._run_row(int(id))
            if run["status"] != "RUNNING":
                raise _conflict("Execucao ID %s nao esta em andamento" % id)
            step = [s for s in self._steps_of(run["id"])
                    if s["step_order"] == run["current_step"]][0]
            if step["ticket_id"] is None:
                raise _conflict("Execucao ID %s sem ticket no passo atual" % id)
            code = self._tickets.request_cancel(step["ticket_id"], rec_actor, ip)
            group = self._store.exec_groups[run["group_id"]]
            self._audit(rec_actor, ip, "GROUP_RUN_CANCEL", run["id"],
                        cancel_detail(group["name"], run["id"], run["current_step"],
                                      run["step_count"], step["ticket_id"], code))
            return cast(str, code)

    def resume(self, id: int, actor: str, ip: Optional[str] = None) -> Dict[str, Any]:
        rec_actor = self._store.record_actor(actor=actor)
        with self._store.lock_group_runs, self._store.lock_exec_groups:
            run = self._run_row(int(id))
            if run["status"] not in RESUMABLE:
                raise _conflict("Execucao ID %s nao pode ser retomada (%s)" % (id, run["status"]))
            group = self._group(run["group_id"])
            if group["active"] != "Y":
                raise _conflict("Grupo ID %s inativo" % run["group_id"])
            steps = self._steps_of(run["id"])
            order = first_to_redo(steps)
            if order is None:
                raise _conflict("Execucao ID %s sem passo a refazer" % id)
            self._check_running(run["group_id"], run["id"])
            first = [s for s in steps if s["step_order"] == order][0]
            old_ticket = first["ticket_id"]
            if old_ticket is not None and old_ticket not in self._store.tickets:
                old_ticket = None  # o ON DELETE SET NULL do Oracle (limpeza manual do §11.3)
            # Primeira gravação: o ticket novo do passo (TICKET_RERUN quando há o anterior).
            ticket_id = self._tickets.create(step_ticket(run, first, ip, old_ticket),
                                             actor=rec_actor)
            for step in steps:
                if step["step_order"] >= order:
                    step["status"] = "WAITING"
                    self._store.stamp_update(step, rec_actor)
            first["ticket_id"], first["status"] = ticket_id, "QUEUED"
            previous = run["status"]
            run.update(status="RUNNING", current_step=order, started_at=self._store.now(),
                       finished_at=None)
            self._store.stamp_update(run, rec_actor)
            self._audit(rec_actor, ip, "GROUP_RUN_RESUME", run["id"],
                        resume_detail(group["name"], run["id"], order, run["step_count"], previous,
                                      old_ticket, ticket_id))
            return {"step_order": order, "ticket_id": ticket_id}
