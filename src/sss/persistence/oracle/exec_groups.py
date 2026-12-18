# -*- coding: utf-8 -*-
"""Repositório Oracle 11gR2 dos grupos de execução (CR-042 G2).

Tabelas tbsss_exec_groups e tbsss_exec_group_steps.

SQL estático com binds e nomes qualificados por sql_ident; paginação por ROWNUM (AGENTS §4.4). A
alteração trava a linha do grupo (FOR UPDATE WAIT 5), compara o expected em Python e grava os
passos por diferença na ordem. Auditoria na mesma transação, na entidade tbsss_exec_groups.
Nenhum driver Oracle é importado diretamente (passa por base/db_conn).
"""
from typing import Any, Dict, List, Optional, cast

from sss.persistence import db_conn
from sss.persistence.contracts.repo_exec_groups import (
    AUDIT_ENTITY, GROUP_FIELDS, RepoExecGroups, check_expected, check_group, check_steps,
    plan_steps,
)
from sss.persistence.oracle import base
from sss.persistence.repo_errors import RepoConflict, RepoNotFound

_LIMIT_TOTAL = 10001
_COLS_GRP = ("id", "name", "description", "active", "created_at", "created_by", "updated_at",
             "updated_by")
_COLS_STEP = ("id", "step_order", "script_id", "environment", "on_failure", "params_json",
              "created_at", "created_by", "updated_at", "updated_by")
_base = cast(Any, base)
_db = cast(Any, db_conn)

# {egr} e {egs} recebem só nomes qualificados por sql_ident; todo valor entra por bind.
_SQL_LIST = (
    "SELECT " + ", ".join("g." + c for c in _COLS_GRP) + ", "
    "(SELECT COUNT(*) FROM {egs} s WHERE s.group_id = g.id) step_count "
    "FROM {egr} g{where} ORDER BY NLSSORT(g.name, 'NLS_SORT=BINARY'), g.id"
)
_SQL_COUNT = "SELECT COUNT(*) FROM (SELECT g.id FROM {egr} g WHERE {where_count})"
_SQL_GET = "SELECT " + ", ".join(_COLS_GRP) + " FROM {egr} WHERE id = :id"
_SQL_LOCK = _SQL_GET + " FOR UPDATE WAIT 5"
_SQL_STEPS = ("SELECT " + ", ".join(_COLS_STEP) + " FROM {egs} WHERE group_id = :group_id "
              "ORDER BY step_order")
_SQL_INSERT = (
    "INSERT INTO {egr} (id, name, description, active, created_at, created_by) "
    "VALUES (:id, :name, :description, :active, SYSDATE, :actor)"
)
_SQL_UPDATE = (
    "UPDATE {egr} SET name = :name, description = :description, active = :active, "
    "updated_at = SYSDATE, updated_by = :actor WHERE id = :id"
)
_SQL_STEP_INSERT = (
    "INSERT INTO {egs} (id, group_id, step_order, script_id, environment, on_failure, "
    "params_json, created_at, created_by) VALUES (:id, :group_id, :step_order, :script_id, "
    ":environment, :on_failure, :params_json, SYSDATE, :actor)"
)
_SQL_STEP_UPDATE = (
    "UPDATE {egs} SET script_id = :script_id, environment = :environment, "
    "on_failure = :on_failure, params_json = :params_json, updated_at = SYSDATE, "
    "updated_by = :actor WHERE group_id = :group_id AND step_order = :step_order"
)
_SQL_STEP_DELETE = "DELETE FROM {egs} WHERE group_id = :group_id AND step_order = :step_order"


def _like_contains(value: str) -> str:
    """Trecho para LIKE ... ESCAPE '\\': '%' e '_' digitados são literais (como no FAKE)."""
    text = value.upper().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return "%" + text + "%"


class RepoExecGroupsOracle(base.BaseRepoOracle, RepoExecGroups):
    """Implementação Oracle 11gR2 de RepoExecGroups."""

    def __init__(self, cfg: Any = None, secrets: Any = None) -> None:
        _base.BaseRepoOracle.__init__(self, cfg=cfg, secrets=secrets)
        me = cast(Any, self)
        self._idents = {"egr": str(me.qualify_table("exec_groups")),
                        "egs": str(me.qualify_table("exec_group_steps"))}
        self._sql = dict((name[5:], str(value).format(**self._idents))
                         for name, value in globals().items()
                         if name.startswith("_SQL_") and name not in ("_SQL_LIST", "_SQL_COUNT"))
        self._seq = str(me.qualify_sequence("exec_groups"))
        self._seq_step = str(me.qualify_sequence("exec_group_steps"))
        self._aud = str(me.qualify_table("audit"))
        self._seq_aud = str(me.qualify_sequence("audit"))

    # ------------------------------------------------------------------ utilitários

    def _rows(self, conn: Any, sql: str, binds: Dict[str, Any], cols: Any) -> List[Dict[str, Any]]:
        cur = conn.cursor()
        try:
            cur.execute(sql, binds)
            return [dict(cast(Any, self).tuple_to_dict(cols, r)) for r in cur.fetchall()]
        finally:
            cur.close()

    def _execute(self, conn: Any, sql: str, binds: Dict[str, Any]) -> int:
        cur = conn.cursor()
        try:
            cur.execute(sql, binds)
            return int(cur.rowcount or 0)
        finally:
            cur.close()

    def _read(self, conn: Any, group_id: int, lock: bool = False) -> Dict[str, Any]:
        rows = self._rows(conn, self._sql["LOCK" if lock else "GET"], {"id": group_id}, _COLS_GRP)
        if not rows:
            raise cast(Any, RepoNotFound)("Grupo ID %s nao encontrado" % group_id)
        group = rows[0]
        group["steps"] = self._rows(conn, self._sql["STEPS"], {"group_id": group_id}, _COLS_STEP)
        return group

    def _step_binds(self, group_id: int, step: Dict[str, Any], actor: str) -> Dict[str, Any]:
        return {"group_id": group_id, "step_order": step["step_order"],
                "script_id": step["script_id"], "environment": step["environment"],
                "on_failure": step["on_failure"], "params_json": step["params_json"],
                "actor": actor}

    def _insert_step(self, conn: Any, group_id: int, step: Dict[str, Any], actor: str) -> None:
        binds = self._step_binds(group_id, step, actor)
        binds["id"] = int(_db.next_id(conn, self._seq_step))
        self._execute(conn, self._sql["STEP_INSERT"], binds)

    # ------------------------------------------------------------------ leituras

    def list(self, filters: Optional[Dict[str, Any]] = None, page: int = 1,
             size: int = 20) -> Dict[str, Any]:
        filters = filters or {}
        clauses, binds = [], {}  # type: List[str], Dict[str, Any]
        if filters.get("name"):
            clauses.append("UPPER(g.name) LIKE :name_f ESCAPE '\\'")
            binds["name_f"] = _like_contains(str(filters["name"]))
        if filters.get("active"):
            clauses.append("g.active = :active_f")
            binds["active_f"] = filters["active"]
        p = 1 if page is None else int(page)
        t = 20 if size is None else int(size)
        p, t = max(p, 1), (t if t >= 1 else 20)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        where_count = " AND ".join(clauses + ["ROWNUM <= " + str(_LIMIT_TOTAL)])
        sql_items = _SQL_LIST.format(where=where, **self._idents)
        sql_page = ("SELECT * FROM (SELECT a.*, ROWNUM rn FROM (" + sql_items + ") a "
                    "WHERE ROWNUM <= :end_ts) WHERE rn > :start_ts")
        sql_count = _SQL_COUNT.format(where_count=where_count, **self._idents)
        cols = _COLS_GRP + ("step_count",)
        with self.read_context() as conn:
            cur = conn.cursor()
            try:
                cur.execute(sql_count, binds)
                raw = int(cur.fetchone()[0])
                cur.execute(sql_page, dict(binds, start_ts=(p - 1) * t, end_ts=p * t))
                items = [dict(cast(Any, self).tuple_to_dict(cols, r[:len(cols)]))
                         for r in cur.fetchall()]
            finally:
                cur.close()
        return {"items": items, "total": min(raw, _LIMIT_TOTAL), "page": p, "size": t,
                "total_capped": raw >= _LIMIT_TOTAL}

    def get(self, id: int) -> Dict[str, Any]:
        with self.read_context() as conn:
            return self._read(conn, int(id))

    # ------------------------------------------------------------------ gravações

    def insert(self, data: Dict[str, Any], audit: Optional[Dict[str, Any]] = None,
               actor: Optional[str] = None) -> Dict[str, Any]:
        rec_actor = _base.validate_record_actor(audit=audit, actor=actor)
        group = check_group(data)
        steps = check_steps(data.get("steps"))
        with self.write_transaction() as conn:
            gid = int(_db.next_id(conn, self._seq))
            # Nome repetido: ORA-00001 em uk_<prefixo>egr_name; FK do passo: ORA-02291
            # (os dois viram RepoViolation com o nome lógico).
            self._execute(conn, self._sql["INSERT"], dict(group, id=gid, actor=rec_actor))
            for step in steps:
                self._insert_step(conn, gid, step, rec_actor)
            _base.write_audit(conn, self._aud, self._seq_aud, audit, AUDIT_ENTITY, gid)
            return self._read(conn, gid)

    def update(self, id: int, data: Dict[str, Any], expected: Optional[Dict[str, Any]] = None,
               audit: Optional[Dict[str, Any]] = None,
               actor: Optional[str] = None) -> Dict[str, Any]:
        rec_actor = _base.validate_record_actor(audit=audit, actor=actor)
        gid = int(id)
        steps = check_steps(data["steps"]) if "steps" in data else None
        with self.write_transaction() as conn:
            current = self._read(conn, gid, lock=True)
            check_expected(current, expected, gid)
            merged = dict((f, current[f]) for f in GROUP_FIELDS)
            merged.update((f, data[f]) for f in GROUP_FIELDS if f in data)
            group = check_group(merged)
            if self._execute(conn, self._sql["UPDATE"], dict(group, id=gid, actor=rec_actor)) != 1:
                raise cast(Any, RepoConflict)("Grupo ID %s alterado por outra operacao" % gid)
            if steps is not None:
                plan = plan_steps(current["steps"], steps)
                for step in plan["update"]:
                    self._execute(conn, self._sql["STEP_UPDATE"],
                                  self._step_binds(gid, step, rec_actor))
                for step in plan["insert"]:
                    self._insert_step(conn, gid, step, rec_actor)
                for order in plan["delete"]:
                    self._execute(conn, self._sql["STEP_DELETE"],
                                  {"group_id": gid, "step_order": order})
            _base.write_audit(conn, self._aud, self._seq_aud, audit, AUDIT_ENTITY, gid)
            return self._read(conn, gid)
