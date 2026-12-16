# -*- coding: utf-8 -*-
"""Repositorio Oracle 11gR2 para tbsss_param_records.

SQL 11gR2 estrito (ROWNUM, binds :nome, FOR UPDATE WAIT 5, checagem de rowcount e auditoria na
mesma transacao). Nenhum driver Oracle e importado diretamente (passa por base/db_conn).
"""
from typing import Any, Dict, List, Optional, Tuple, cast

from sss.persistence import db_conn
from sss.persistence.contracts.repo_param_records import (
    AUDIT_ENTITY,
    RepoParamRecords,
    VAL_COLUMNS,
)
from sss.persistence.oracle import base
from sss.persistence.repo_errors import RepoConflict, RepoNotFound

_COLS = (
    ("id", "group_code", "active", "sort_order", "description")
    + VAL_COLUMNS
    + ("created_at", "created_by", "updated_at", "updated_by")
)
_COLS_SQL = ", ".join(_COLS)
_LIMIT_TOTAL = 10001
_base = cast(Any, base)
_db = cast(Any, db_conn)


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _opt_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    txt = str(value).strip()
    return txt if txt else None


class RepoParamRecordsOracle(base.BaseRepoOracle, RepoParamRecords):
    """Implementacao Oracle 11gR2 de RepoParamRecords."""

    def __init__(self, cfg: Any = None, secrets: Any = None) -> None:
        _base.BaseRepoOracle.__init__(self, cfg=cfg, secrets=secrets)
        me = cast(Any, self)
        self._tbl = str(me.qualify_table("param_records"))
        self._seq = str(me.qualify_sequence("param_records"))
        self._aud = str(me.qualify_table("audit"))
        self._seq_aud = str(me.qualify_sequence("audit"))

    def _row_to_dict(self, row: Tuple[Any, ...]) -> Dict[str, Any]:
        return dict(cast(Any, self).tuple_to_dict(_COLS, row))

    def list(
        self,
        filters: Optional[Dict[str, Any]] = None,
        page: int = 1,
        size: int = 20,
    ) -> Dict[str, Any]:
        f = filters or {}
        clauses = []  # type: List[str]
        binds = {}  # type: Dict[str, Any]
        if f.get("group_code"):
            clauses.append("UPPER(group_code) LIKE :group_code ESCAPE '\\'")
            binds["group_code"] = (
                "%" + _escape_like(str(f["group_code"]).strip().upper()) + "%"
            )
        if f.get("search"):
            search_cols = ["group_code", "description"] + list(VAL_COLUMNS)
            or_parts = [
                "UPPER(NVL(%s, '')) LIKE :search ESCAPE '\\'" % col
                for col in search_cols
            ]
            clauses.append("(" + " OR ".join(or_parts) + ")")
            binds["search"] = "%" + _escape_like(str(f["search"]).strip().upper()) + "%"
        if f.get("active") in ("Y", "N"):
            clauses.append("active = :active")
            binds["active"] = f["active"]
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        p = max(1, int(page or 1))
        t = max(1, int(size or 20))
        start = (p - 1) * t
        end = p * t
        sql_count = (
            "SELECT COUNT(*) FROM (SELECT 1 FROM " + self._tbl + where
            + " ) WHERE ROWNUM <= :cap"
        )
        sql_page = (
            "SELECT * FROM (SELECT q.*, ROWNUM AS rn FROM ("
            "SELECT " + _COLS_SQL + " FROM " + self._tbl + where
            + " ORDER BY group_code ASC, sort_order ASC, id ASC"
            ") q WHERE ROWNUM <= :row_end) WHERE rn > :row_start"
        )
        with self.read_context() as conn:
            cur = conn.cursor()
            try:
                cur.execute(sql_count, dict(binds, cap=_LIMIT_TOTAL))
                total = int(cur.fetchone()[0])
                total_capped = total >= _LIMIT_TOTAL
                cur.execute(sql_page, dict(binds, row_end=end, row_start=start))
                items = [self._row_to_dict(r[:len(_COLS)]) for r in cur.fetchall()]
                return {
                    "items": items,
                    "total": total,
                    "page": p,
                    "size": t,
                    "total_capped": total_capped,
                }
            finally:
                cur.close()

    def list_active_ordered(self) -> List[Dict[str, Any]]:
        sql = (
            "SELECT " + _COLS_SQL + " FROM " + self._tbl
            + " WHERE active = 'Y' ORDER BY group_code ASC, sort_order ASC, id ASC"
        )
        with self.read_context() as conn:
            cur = conn.cursor()
            try:
                cur.execute(sql)
                return [self._row_to_dict(r) for r in cur.fetchall()]
            finally:
                cur.close()

    def get(self, record_id: int) -> Optional[Dict[str, Any]]:
        sql = "SELECT " + _COLS_SQL + " FROM " + self._tbl + " WHERE id = :id"
        with self.read_context() as conn:
            cur = conn.cursor()
            try:
                cur.execute(sql, {"id": int(record_id)})
                row = cur.fetchone()
                return self._row_to_dict(row) if row is not None else None
            finally:
                cur.close()

    def insert(
        self,
        data: Dict[str, Any],
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        rec_actor = _base.validate_record_actor(audit=audit, actor=actor)
        with self.write_transaction() as conn:
            cur = conn.cursor()
            try:
                new_id = int(_db.next_id(conn, self._seq))
                binds = {
                    "id": new_id,
                    "group_code": str(data["group_code"]).strip(),
                    "active": data.get("active", "Y"),
                    "sort_order": int(data.get("sort_order", 0)),
                    "description": _opt_str(data.get("description")),
                    "actor": rec_actor,
                }  # type: Dict[str, Any]
                for col in VAL_COLUMNS:
                    binds[col] = _opt_str(data.get(col))
                insert_cols = (
                    "id, group_code, active, sort_order, description, "
                    + ", ".join(VAL_COLUMNS)
                    + ", created_at, created_by"
                )
                insert_vals = (
                    ":id, :group_code, :active, :sort_order, :description, "
                    + ", ".join(":" + col for col in VAL_COLUMNS)
                    + ", SYSDATE, :actor"
                )
                cur.execute(
                    "INSERT INTO " + self._tbl + " (" + insert_cols + ") VALUES ("
                    + insert_vals + ")",
                    binds,
                )
                if cur.rowcount != 1:
                    raise RuntimeError("INSERT em param_records sem efeito")
                _base.write_audit(conn, self._aud, self._seq_aud, audit, AUDIT_ENTITY, new_id)
                cur.execute(
                    "SELECT " + _COLS_SQL + " FROM " + self._tbl + " WHERE id = :id",
                    {"id": new_id},
                )
                return self._row_to_dict(cur.fetchone())
            finally:
                cur.close()

    def update(
        self,
        record_id: int,
        data: Dict[str, Any],
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
        expected: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        rec_actor = _base.validate_record_actor(audit=audit, actor=actor)
        uid = int(record_id)
        with self.write_transaction() as conn:
            cur = conn.cursor()
            try:
                cur.execute(
                    "SELECT " + _COLS_SQL + " FROM " + self._tbl
                    + " WHERE id = :id FOR UPDATE WAIT 5",
                    {"id": uid},
                )
                row = cur.fetchone()
                if row is None:
                    raise RepoNotFound("Registro de parametro CSV nao encontrado: %s" % uid)
                current = self._row_to_dict(row)
                for field, value in (expected or {}).items():
                    if current.get(field) != value:
                        raise RepoConflict("Registro de parametro CSV alterado: %s" % uid)
                binds = {
                    "id": uid,
                    "group_code": str(data.get("group_code", current["group_code"])).strip(),
                    "active": data.get("active", current["active"]),
                    "sort_order": int(data.get("sort_order", current["sort_order"])),
                    "description": _opt_str(
                        data["description"] if "description" in data else current["description"]
                    ),
                    "actor": rec_actor,
                }  # type: Dict[str, Any]
                for col in VAL_COLUMNS:
                    raw_val = data[col] if col in data else current[col]
                    binds[col] = _opt_str(raw_val)
                val_assigns = ", ".join("%s = :%s" % (col, col) for col in VAL_COLUMNS)
                cur.execute(
                    "UPDATE " + self._tbl + " SET "
                    "group_code = :group_code, active = :active, sort_order = :sort_order, "
                    "description = :description, " + val_assigns + ", "
                    "updated_at = SYSDATE, updated_by = :actor "
                    "WHERE id = :id",
                    binds,
                )
                if cur.rowcount != 1:
                    raise RepoNotFound("Registro de parametro CSV nao encontrado: %s" % uid)
                _base.write_audit(conn, self._aud, self._seq_aud, audit, AUDIT_ENTITY, uid)
                cur.execute(
                    "SELECT " + _COLS_SQL + " FROM " + self._tbl + " WHERE id = :id",
                    {"id": uid},
                )
                return self._row_to_dict(cur.fetchone())
            finally:
                cur.close()

    def set_active(
        self,
        record_id: int,
        active: str,
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        rec_actor = _base.validate_record_actor(audit=audit, actor=actor)
        uid = int(record_id)
        with self.write_transaction() as conn:
            cur = conn.cursor()
            try:
                cur.execute(
                    "SELECT " + _COLS_SQL + " FROM " + self._tbl
                    + " WHERE id = :id FOR UPDATE WAIT 5",
                    {"id": uid},
                )
                if cur.fetchone() is None:
                    raise RepoNotFound("Registro de parametro CSV nao encontrado: %s" % uid)
                cur.execute(
                    "UPDATE " + self._tbl + " SET active = :active, "
                    "updated_at = SYSDATE, updated_by = :actor WHERE id = :id",
                    {"id": uid, "active": str(active), "actor": rec_actor},
                )
                if cur.rowcount != 1:
                    raise RepoNotFound("Registro de parametro CSV nao encontrado: %s" % uid)
                _base.write_audit(conn, self._aud, self._seq_aud, audit, AUDIT_ENTITY, uid)
                cur.execute(
                    "SELECT " + _COLS_SQL + " FROM " + self._tbl + " WHERE id = :id",
                    {"id": uid},
                )
                return self._row_to_dict(cur.fetchone())
            finally:
                cur.close()

    def delete(
        self,
        record_id: int,
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        _base.validate_record_actor(audit=audit, actor=actor)
        uid = int(record_id)
        with self.write_transaction() as conn:
            cur = conn.cursor()
            try:
                cur.execute(
                    "SELECT " + _COLS_SQL + " FROM " + self._tbl
                    + " WHERE id = :id FOR UPDATE WAIT 5",
                    {"id": uid},
                )
                row = cur.fetchone()
                if row is None:
                    raise RepoNotFound("Registro de parametro CSV nao encontrado: %s" % uid)
                removed = self._row_to_dict(row)
                cur.execute("DELETE FROM " + self._tbl + " WHERE id = :id", {"id": uid})
                if cur.rowcount != 1:
                    raise RepoNotFound("Registro de parametro CSV nao encontrado: %s" % uid)
                _base.write_audit(conn, self._aud, self._seq_aud, audit, AUDIT_ENTITY, uid)
                return removed
            finally:
                cur.close()
