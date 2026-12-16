# -*- coding: utf-8 -*-
"""Repositorio FAKE em memoria para tbsss_param_records (paridade estrita com Oracle)."""
import copy
from typing import Any, Dict, List, Optional, Tuple, cast

from sss.persistence.contracts.repo_param_records import (
    AUDIT_ENTITY,
    RepoParamRecords,
    VAL_COLUMNS,
)
from sss.persistence.fake import store as fake_store
from sss.persistence.repo_errors import RepoConflict, RepoNotFound, RepoViolation

_YES_NO = ("Y", "N")
_violation = cast(Any, RepoViolation)
_paginate = cast(Any, fake_store.paginate)


def _opt_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    txt = str(value).strip()
    return txt if txt else None


def _validate_fields(reg: Dict[str, Any]) -> None:
    group_code = str(reg.get("group_code") or "").strip()
    if not group_code:
        raise _violation("group_code obrigatorio", constraint="ck_tbsss_prc_grp")
    if len(group_code) > 500:
        raise _violation("group_code excede 500 caracteres")
    if reg.get("active") not in _YES_NO:
        raise _violation("active invalido", constraint="ck_tbsss_prc_active")
    if not isinstance(reg.get("sort_order"), int) or isinstance(reg.get("sort_order"), bool):
        raise _violation("sort_order invalido")
    desc = reg.get("description")
    if desc is not None and len(str(desc)) > 200:
        raise _violation("description excede 200 caracteres")
    for col in VAL_COLUMNS:
        val = reg.get(col)
        if val is not None and len(str(val)) > 500:
            raise _violation("%s excede 500 caracteres" % col)


def _sort_key(row: Dict[str, Any]) -> Tuple[str, int, int]:
    return (str(row["group_code"]), int(row["sort_order"]), int(row["id"]))


def _matches_search(row: Dict[str, Any], term: str) -> bool:
    fields = ["group_code", "description"] + list(VAL_COLUMNS)
    for col in fields:
        val = row.get(col)
        if val is not None and term in str(val).upper():
            return True
    return False


class RepoParamRecordsFake(RepoParamRecords):
    """Implementacao em memoria de RepoParamRecords com paridade estrita ao Oracle."""

    def __init__(self, store: Any) -> None:
        self._store = store

    def list(
        self,
        filters: Optional[Dict[str, Any]] = None,
        page: int = 1,
        size: int = 20,
    ) -> Dict[str, Any]:
        f = filters or {}
        with self._store.lock_param_records:
            rows = list(self._store.param_records.values())
            if f.get("group_code"):
                q_grp = str(f["group_code"]).strip().upper()
                rows = [r for r in rows if q_grp in r["group_code"].upper()]
            if f.get("search"):
                q_term = str(f["search"]).strip().upper()
                rows = [r for r in rows if _matches_search(r, q_term)]
            if f.get("active") in _YES_NO:
                rows = [r for r in rows if r["active"] == f["active"]]
            rows.sort(key=_sort_key)
            return cast(Dict[str, Any], _paginate(rows, page=page, size=size))

    def list_active_ordered(self) -> List[Dict[str, Any]]:
        with self._store.lock_param_records:
            rows = [
                copy.deepcopy(r)
                for r in self._store.param_records.values()
                if r["active"] == "Y"
            ]
            rows.sort(key=_sort_key)
            return rows

    def get(self, record_id: int) -> Optional[Dict[str, Any]]:
        with self._store.lock_param_records:
            row = self._store.param_records.get(int(record_id))
            return copy.deepcopy(row) if row is not None else None

    def insert(
        self,
        data: Dict[str, Any],
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        rec_actor = self._store.record_actor(audit=audit, actor=actor)
        with self._store.lock_param_records:
            try:
                sort_order = int(data.get("sort_order", 0))
            except (TypeError, ValueError):
                raise _violation("sort_order invalido")
            reg = {
                "group_code": str(data.get("group_code") or "").strip(),
                "active": data.get("active", "Y"),
                "sort_order": sort_order,
                "description": _opt_str(data.get("description")),
            }  # type: Dict[str, Any]
            for col in VAL_COLUMNS:
                reg[col] = _opt_str(data.get(col))
            _validate_fields(reg)
            new_id = self._store.next_id("tbsss_param_records")
            reg["id"] = new_id
            self._store.stamp_insert(reg, rec_actor)
            if audit:
                self._store.register_internal_audit(
                    audit["actor"], audit.get("ip"), audit["action"],
                    AUDIT_ENTITY, new_id, audit.get("detail"),
                )
            self._store.param_records[new_id] = copy.deepcopy(reg)
            return copy.deepcopy(reg)

    def update(
        self,
        record_id: int,
        data: Dict[str, Any],
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
        expected: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        rec_actor = self._store.record_actor(audit=audit, actor=actor)
        uid = int(record_id)
        with self._store.lock_param_records:
            current = self._store.param_records.get(uid)
            if current is None:
                raise RepoNotFound("Registro de parametro CSV nao encontrado: %s" % uid)
            for field, value in (expected or {}).items():
                if current.get(field) != value:
                    raise RepoConflict("Registro de parametro CSV alterado: %s" % uid)
            updated = copy.deepcopy(current)
            updated["group_code"] = str(
                data.get("group_code", current["group_code"])
            ).strip()
            updated["active"] = data.get("active", current["active"])
            try:
                updated["sort_order"] = int(data.get("sort_order", current["sort_order"]))
            except (TypeError, ValueError):
                raise _violation("sort_order invalido")
            if "description" in data:
                updated["description"] = _opt_str(data.get("description"))
            for col in VAL_COLUMNS:
                if col in data:
                    updated[col] = _opt_str(data.get(col))
            _validate_fields(updated)
            self._store.stamp_update(updated, rec_actor)
            if audit:
                self._store.register_internal_audit(
                    audit["actor"], audit.get("ip"), audit["action"],
                    AUDIT_ENTITY, uid, audit.get("detail"),
                )
            self._store.param_records[uid] = copy.deepcopy(updated)
            return copy.deepcopy(updated)

    def set_active(
        self,
        record_id: int,
        active: str,
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        return self.update(record_id, {"active": active}, audit=audit, actor=actor)

    def delete(
        self,
        record_id: int,
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        self._store.record_actor(audit=audit, actor=actor)
        uid = int(record_id)
        with self._store.lock_param_records:
            current = self._store.param_records.get(uid)
            if current is None:
                raise RepoNotFound("Registro de parametro CSV nao encontrado: %s" % uid)
            if audit:
                self._store.register_internal_audit(
                    audit["actor"], audit.get("ip"), audit["action"],
                    AUDIT_ENTITY, uid, audit.get("detail"),
                )
            del self._store.param_records[uid]
            return cast(Dict[str, Any], copy.deepcopy(current))
