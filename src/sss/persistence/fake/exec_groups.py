# -*- coding: utf-8 -*-
"""Repositório FAKE em memória dos grupos de execução (CR-042 G2; paridade com o Oracle).

Usa o lock_exec_groups do armazém, como o FOR UPDATE WAIT 5 do Oracle. Tudo é validado antes da
primeira gravação, porque a memória não tem ROLLBACK: a operação recusada não deixa nada pela
metade.
A UK do nome diferencia maiúsculas de minúsculas, como no Oracle.
"""
import copy
from typing import Any, Dict, List, Optional, cast

from sss.persistence.contracts.repo_exec_groups import (
    AUDIT_ENTITY, FK_ENVIRONMENT, FK_SCRIPT, GROUP_FIELDS, UK_NAME, RepoExecGroups,
    check_expected, check_group, check_steps, plan_steps,
)
from sss.persistence.fake import store as fake_store
from sss.persistence.repo_errors import RepoNotFound, RepoViolation

_ACTOR_MAX = 40
_DETAIL_MAX = 1000
_violation = cast(Any, RepoViolation)
_paginate = cast(Any, fake_store).paginate


def _check_audit(audit: Optional[Dict[str, Any]]) -> None:
    if not audit:
        return
    actor, detail = audit.get("actor"), audit.get("detail")
    if not actor:
        raise _violation("ator da auditoria e obrigatorio")
    if len(actor) > _ACTOR_MAX or (detail is not None and len(detail) > _DETAIL_MAX):
        raise _violation("auditoria excede o tamanho da coluna (ORA-12899)")


class RepoExecGroupsFake(RepoExecGroups):
    """Implementação em memória de RepoExecGroups com paridade estrita ao Oracle."""

    def __init__(self, store: Any) -> None:
        self._store = store

    # ------------------------------------------------------------------ utilitários

    def _steps_of(self, group_id: int) -> List[Dict[str, Any]]:
        rows = [s for s in self._store.exec_group_steps.values() if s["group_id"] == group_id]
        return sorted(rows, key=lambda s: s["step_order"])

    def _read(self, group_id: int) -> Dict[str, Any]:
        row = self._store.exec_groups.get(group_id)
        if row is None:
            raise cast(Any, RepoNotFound)("Grupo ID %s nao encontrado" % group_id)
        result = copy.deepcopy(row)
        result["steps"] = copy.deepcopy(self._steps_of(group_id))
        return cast(Dict[str, Any], result)

    def _name_free(self, name: str, group_id: Optional[int]) -> None:
        for row in self._store.exec_groups.values():
            if row["name"] == name and row["id"] != group_id:
                raise _violation("Grupo com nome '%s' ja existe" % name, constraint=UK_NAME)

    def _check_fks(self, steps: List[Dict[str, Any]]) -> None:
        for step in steps:
            self._store.check_fk(step["script_id"] in self._store.scripts, FK_SCRIPT)
            self._store.check_fk(self._store.environment_exists(step["environment"]),
                                 FK_ENVIRONMENT)

    def _audit(self, audit: Optional[Dict[str, Any]], group_id: int) -> None:
        if audit:
            self._store.register_internal_audit(audit["actor"], audit.get("ip"), audit["action"],
                                                AUDIT_ENTITY, group_id, audit.get("detail"))

    # ------------------------------------------------------------------ leituras

    def list(self, filters: Optional[Dict[str, Any]] = None, page: int = 1,
             size: int = 20) -> Dict[str, Any]:
        filters = filters or {}
        name_f = (filters.get("name") or "").upper()
        active_f = filters.get("active")
        with self._store.lock_exec_groups:
            items = []
            for row in self._store.exec_groups.values():
                if name_f and name_f not in row["name"].upper():
                    continue
                if active_f and row["active"] != active_f:
                    continue
                item = dict(row)
                item["step_count"] = len(self._steps_of(row["id"]))
                items.append(item)
            # Ordem binária do nome, como NLSSORT(name, 'NLS_SORT=BINARY') no Oracle.
            items.sort(key=lambda r: (r["name"].encode("utf-8"), r["id"]))
            return cast(Dict[str, Any], _paginate(items, page=page, size=size))

    def get(self, id: int) -> Dict[str, Any]:
        with self._store.lock_exec_groups:
            return self._read(int(id))

    # ------------------------------------------------------------------ gravações

    def insert(self, data: Dict[str, Any], audit: Optional[Dict[str, Any]] = None,
               actor: Optional[str] = None) -> Dict[str, Any]:
        rec_actor = self._store.record_actor(audit=audit, actor=actor)
        group = check_group(data)
        steps = check_steps(data.get("steps"))
        with self._store.lock_exec_groups:
            self._name_free(group["name"], None)
            self._check_fks(steps)
            _check_audit(audit)
            gid = self._store.next_id("tbsss_exec_groups")
            row = dict(group, id=gid)
            self._store.exec_groups[gid] = self._store.stamp_insert(row, rec_actor)
            for step in steps:
                self._insert_step(gid, step, rec_actor)
            self._audit(audit, gid)
            return self._read(gid)

    def _insert_step(self, group_id: int, step: Dict[str, Any], actor: str) -> None:
        sid = self._store.next_id("tbsss_exec_group_steps")
        row = dict(step, id=sid, group_id=group_id)
        self._store.exec_group_steps[sid] = self._store.stamp_insert(row, actor)

    def update(self, id: int, data: Dict[str, Any], expected: Optional[Dict[str, Any]] = None,
               audit: Optional[Dict[str, Any]] = None,
               actor: Optional[str] = None) -> Dict[str, Any]:
        rec_actor = self._store.record_actor(audit=audit, actor=actor)
        gid = int(id)
        with self._store.lock_exec_groups:
            current = self._read(gid)
            check_expected(current, expected, gid)
            merged = dict((f, current[f]) for f in GROUP_FIELDS)
            merged.update((f, data[f]) for f in GROUP_FIELDS if f in data)
            group = check_group(merged)
            steps = check_steps(data["steps"]) if "steps" in data else None
            if group["name"] != current["name"]:
                self._name_free(group["name"], gid)
            if steps is not None:
                self._check_fks(steps)
            _check_audit(audit)
            row = self._store.exec_groups[gid]
            row.update(group)
            self._store.stamp_update(row, rec_actor)
            if steps is not None:
                plan = plan_steps(current["steps"], steps)
                by_order = dict((s["step_order"], s) for s in self._steps_of(gid))
                for step in plan["update"]:
                    stored = by_order[step["step_order"]]
                    stored.update(step)
                    self._store.stamp_update(stored, rec_actor)
                for step in plan["insert"]:
                    self._insert_step(gid, step, rec_actor)
                for order in plan["delete"]:
                    del self._store.exec_group_steps[by_order[order]["id"]]
            self._audit(audit, gid)
            return self._read(gid)
