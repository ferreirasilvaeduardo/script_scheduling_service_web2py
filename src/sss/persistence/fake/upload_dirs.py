# -*- coding: utf-8 -*-
"""Repositorio FAKE em memoria para tbsss_upload_dirs (Fase 2, paridade com Oracle)."""
import copy
import re
from typing import Any, Dict, List, Optional, cast

from sss.persistence.contracts.repo_upload_dirs import AUDIT_ENTITY, RepoUploadDirs
from sss.persistence.fake import store as fake_store
from sss.persistence.repo_errors import RepoConflict, RepoNotFound, RepoViolation

_RE_CODE = re.compile(r"^[A-Z][A-Z0-9_]{1,499}$")
_YES_NO = ("Y", "N")
_violation = cast(Any, RepoViolation)
_paginate = cast(Any, fake_store.paginate)


def _validate_fields(reg: Dict[str, Any]) -> None:
    code = str(reg.get("code") or "").strip().upper()
    name = str(reg.get("name") or "").strip()
    path = str(reg.get("path") or "").strip()
    if not _RE_CODE.fullmatch(code):
        raise _violation("CODE invalido", constraint="ck_tbsss_upl_code")
    if not name or len(name) > 80:
        raise _violation("NAME invalido")
    if not path or len(path) > 500:
        raise _violation("PATH invalido")
    for field, ck in (
        ("allow_upload", "ck_tbsss_upl_upl"),
        ("allow_download", "ck_tbsss_upl_dnl"),
        ("allow_delete", "ck_tbsss_upl_del"),
        ("active", "ck_tbsss_upl_active"),
    ):
        if reg.get(field) not in _YES_NO:
            raise _violation("%s invalido" % field, constraint=ck)


class RepoUploadDirsFake(RepoUploadDirs):
    """Implementacao em memoria de RepoUploadDirs com paridade estrita ao Oracle."""

    def __init__(self, store: Any) -> None:
        self._store = store

    def list(
        self,
        filters: Optional[Dict[str, Any]] = None,
        page: int = 1,
        size: int = 20,
    ) -> Dict[str, Any]:
        f = filters or {}
        with self._store.lock_upload_dirs:
            rows = list(self._store.upload_dirs.values())
            if f.get("code"):
                q_code = str(f["code"]).strip().upper()
                rows = [r for r in rows if q_code in r["code"].upper()]
            if f.get("name"):
                q_name = str(f["name"]).strip().upper()
                rows = [r for r in rows if q_name in r["name"].upper()]
            if f.get("active") in _YES_NO:
                rows = [r for r in rows if r["active"] == f["active"]]
            rows.sort(key=lambda r: r["code"])
            return cast(Dict[str, Any], _paginate(rows, page=page, size=size))

    def list_active(self) -> List[Dict[str, Any]]:
        with self._store.lock_upload_dirs:
            rows = [copy.deepcopy(r) for r in self._store.upload_dirs.values()
                    if r["active"] == "Y"]
            rows.sort(key=lambda r: r["code"])
            return rows

    def get(self, dir_id: int) -> Optional[Dict[str, Any]]:
        with self._store.lock_upload_dirs:
            row = self._store.upload_dirs.get(int(dir_id))
            return copy.deepcopy(row) if row is not None else None

    def get_by_code(self, code: str) -> Optional[Dict[str, Any]]:
        norm = str(code or "").strip().upper()
        with self._store.lock_upload_dirs:
            for row in self._store.upload_dirs.values():
                if row["code"] == norm:
                    return cast(Dict[str, Any], copy.deepcopy(row))
            return None

    def insert(
        self,
        data: Dict[str, Any],
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        rec_actor = self._store.record_actor(audit=audit, actor=actor)
        with self._store.lock_upload_dirs:
            code = str(data.get("code") or "").strip().upper()
            reg = {
                "code": code,
                "name": str(data.get("name") or "").strip(),
                "path": str(data.get("path") or "").strip(),
                "allow_upload": data.get("allow_upload", "Y"),
                "allow_download": data.get("allow_download", "Y"),
                "allow_delete": data.get("allow_delete", "N"),
                "active": data.get("active", "Y"),
            }
            _validate_fields(reg)
            for existing in self._store.upload_dirs.values():
                if existing["code"] == code:
                    raise _violation("CODE duplicado", constraint="uk_tbsss_upl_code")
            new_id = self._store.next_id("tbsss_upload_dirs")
            reg["id"] = new_id
            self._store.stamp_insert(reg, rec_actor)
            self._store.upload_dirs[new_id] = copy.deepcopy(reg)
            if audit:
                self._store.register_internal_audit(
                    audit["actor"], audit.get("ip"), audit["action"],
                    AUDIT_ENTITY, new_id, audit.get("detail"),
                )
            return copy.deepcopy(reg)

    def update(
        self,
        dir_id: int,
        data: Dict[str, Any],
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
        expected: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        rec_actor = self._store.record_actor(audit=audit, actor=actor)
        uid = int(dir_id)
        with self._store.lock_upload_dirs:
            current = self._store.upload_dirs.get(uid)
            if current is None:
                raise RepoNotFound("Diretorio de Upload nao encontrado: %s" % uid)
            for field, value in (expected or {}).items():
                if current.get(field) != (None if value == "" else value):
                    raise RepoConflict(
                        "Diretorio de Upload ID %s alterado por outra operacao (%s)" % (uid, field)
                    )
            updated = copy.deepcopy(current)
            updated["code"] = str(data.get("code", current["code"])).strip().upper()
            updated["name"] = str(data.get("name", current["name"])).strip()
            updated["path"] = str(data.get("path", current["path"])).strip()
            updated["allow_upload"] = data.get("allow_upload", current["allow_upload"])
            updated["allow_download"] = data.get("allow_download", current["allow_download"])
            updated["allow_delete"] = data.get("allow_delete", current["allow_delete"])
            updated["active"] = data.get("active", current["active"])
            _validate_fields(updated)
            for other_id, existing in self._store.upload_dirs.items():
                if other_id != uid and existing["code"] == updated["code"]:
                    raise _violation("CODE duplicado", constraint="uk_tbsss_upl_code")
            self._store.stamp_update(updated, rec_actor)
            self._store.upload_dirs[uid] = copy.deepcopy(updated)
            if audit:
                self._store.register_internal_audit(
                    audit["actor"], audit.get("ip"), audit["action"],
                    AUDIT_ENTITY, uid, audit.get("detail"),
                )
            return copy.deepcopy(updated)

    def register_operation_audit(
        self,
        dir_id: Optional[int],
        actor: str,
        ip: Optional[str],
        action: str,
        detail: str,
    ) -> None:
        with self._store.lock_upload_dirs:
            self._store.register_internal_audit(
                actor, ip, action, AUDIT_ENTITY,
                int(dir_id) if dir_id is not None else None, detail,
            )
