# -*- coding: utf-8 -*-
"""Repositório Oracle 11gR2 das execuções de grupo (CR-042 G2).

Tabelas tbsss_group_runs e tbsss_group_run_steps.

Disparo, cancelamento e retomada numa transação cada, com o ticket do passo gravado pelo
repositório de tickets na mesma conexão (RepoTicketsOracle._insert_ticket e _cancel_ticket, sem
COMMIT próprio). Ordem do disparo: ticket do passo 1, execução (o índice único funcional
ix_<prefixo>grn_run recusa a segunda execução RUNNING do grupo, D-G3, e a transação toda é
desfeita),
passos (o 1 já QUEUED) e auditoria. O grupo e a execução são travados com FOR UPDATE WAIT 5.
Nenhuma leitura traz o submitted_params dos passos. SQL estático com binds e nomes por sql_ident.
"""
from typing import Any, Dict, Iterable, List, Optional, cast

from sss.persistence import db_conn
from sss.persistence.contracts.repo_group_runs import (
    AUDIT_ENTITY, RESUMABLE, RepoGroupRuns, cancel_detail, check_run, create_detail,
    first_to_redo, resume_detail, step_ticket,
)
from sss.persistence.oracle import base
from sss.persistence.oracle.tickets import RepoTicketsOracle
from sss.persistence.repo_errors import RepoConflict, RepoNotFound

_LIMIT_TOTAL = 10001
_BATCH_IN = 500
_COLS_RUN = ("id", "group_id", "status", "priority", "requested_by", "source_ip", "current_step",
             "step_count", "started_at", "finished_at", "created_at", "created_by", "updated_at",
             "updated_by")
_COLS_STEP = ("id", "step_order", "script_id", "environment", "on_failure", "ticket_id", "status",
              "script_name", "ticket_status")
_COLS_LAST = ("group_id", "id", "status", "current_step", "step_count", "started_at",
              "finished_at")
_COLS_LOCK = ("group_id", "status", "priority", "requested_by", "current_step", "step_count")
_COLS_REDO = ("step_order", "script_id", "environment", "on_failure", "submitted_params",
              "ticket_id", "status")
_base = cast(Any, base)
_db = cast(Any, db_conn)
_conflict = cast(Any, RepoConflict)
_not_found = cast(Any, RepoNotFound)

_RUN_SELECT = ("SELECT " + ", ".join("r." + c for c in _COLS_RUN) + ", g.name group_name "
               "FROM {grn} r JOIN {egr} g ON g.id = r.group_id")
# Modelos com cláusulas montadas pelo código (allowlist); {where}/{where_count}/{ids} à parte.
_SQL_LIST = _RUN_SELECT + "{where} ORDER BY r.created_at DESC, r.id DESC"
_SQL_COUNT = "SELECT COUNT(*) FROM (SELECT r.id FROM {grn} r WHERE {where_count})"
_SQL_LAST = (
    "SELECT " + ", ".join(_COLS_LAST) + " FROM (SELECT " + ", ".join("r." + c for c in _COLS_LAST)
    + ", ROW_NUMBER() OVER (PARTITION BY r.group_id ORDER BY r.created_at DESC, r.id DESC) rn "
    "FROM {grn} r WHERE r.group_id IN ({ids})) WHERE rn = 1"
)
_DYNAMIC = ("LIST", "COUNT", "LAST")
# SQL fixo: {grn}, {grs}, {egr}, {scr} e {tck} recebem só nomes qualificados por sql_ident.
_SQL_GET = _RUN_SELECT + " WHERE r.id = :id"
_SQL_STEPS = (
    "SELECT s.id, s.step_order, s.script_id, s.environment, s.on_failure, s.ticket_id, s.status, "
    "c.name script_name, t.status ticket_status FROM {grs} s JOIN {scr} c ON c.id = s.script_id "
    "LEFT JOIN {tck} t ON t.id = s.ticket_id WHERE s.run_id = :run_id ORDER BY s.step_order"
)
_SQL_RUNNING = ("SELECT id FROM {grn} "
                "WHERE (CASE WHEN status = 'RUNNING' THEN group_id END) = :group_id")
_SQL_BY_TICKET = (
    "SELECT r.id, r.group_id, g.name, s.step_order, r.step_count FROM {grs} s "
    "JOIN {grn} r ON r.id = s.run_id JOIN {egr} g ON g.id = r.group_id "
    "WHERE s.ticket_id = :ticket_id"
)
_SQL_GROUP_LOCK = "SELECT name, active FROM {egr} WHERE id = :id FOR UPDATE WAIT 5"
_SQL_RUN_LOCK = "SELECT " + ", ".join(_COLS_LOCK) + " FROM {grn} WHERE id = :id FOR UPDATE WAIT 5"
_SQL_REDO_STEPS = ("SELECT " + ", ".join(_COLS_REDO) + " FROM {grs} WHERE run_id = :run_id "
                   "ORDER BY step_order")
_SQL_CURRENT_TICKET = ("SELECT ticket_id FROM {grs} "
                       "WHERE run_id = :run_id AND step_order = :step_order")
_SQL_RUN_INSERT = (
    "INSERT INTO {grn} (id, group_id, status, priority, requested_by, source_ip, current_step, "
    "step_count, started_at, created_at, created_by) "
    "VALUES (:id, :group_id, 'RUNNING', :priority, :requested_by, :source_ip, 1, :step_count, "
    "SYSDATE, SYSDATE, :actor)"
)
_SQL_STEP_INSERT = (
    "INSERT INTO {grs} (id, run_id, step_order, script_id, environment, on_failure, "
    "submitted_params, ticket_id, status, created_at, created_by) "
    "VALUES (:id, :run_id, :step_order, :script_id, :environment, :on_failure, "
    ":submitted_params, :ticket_id, :status, SYSDATE, :actor)"
)
_SQL_STEPS_RESET = (
    "UPDATE {grs} SET status = 'WAITING', updated_at = SYSDATE, updated_by = :actor "
    "WHERE run_id = :run_id AND step_order >= :step_order"
)
_SQL_STEP_QUEUE = (
    "UPDATE {grs} SET ticket_id = :ticket_id, status = 'QUEUED', updated_at = SYSDATE, "
    "updated_by = :actor WHERE run_id = :run_id AND step_order = :step_order"
)
_SQL_RUN_RESUME = (
    "UPDATE {grn} SET status = 'RUNNING', current_step = :step_order, started_at = SYSDATE, "
    "finished_at = NULL, updated_at = SYSDATE, updated_by = :actor "
    "WHERE id = :id AND status IN ('FAILED', 'CANCELLED')"
)


def _marks(prefix: str, values: List[Any], binds: Dict[str, Any]) -> str:
    names = []
    for n, value in enumerate(values):
        binds["%s%d" % (prefix, n)] = value
        names.append(":%s%d" % (prefix, n))
    return ", ".join(names)


class RepoGroupRunsOracle(base.BaseRepoOracle, RepoGroupRuns):
    """Implementação Oracle 11gR2 de RepoGroupRuns."""

    def __init__(self, cfg: Any = None, secrets: Any = None) -> None:
        _base.BaseRepoOracle.__init__(self, cfg=cfg, secrets=secrets)
        me = cast(Any, self)
        self._idents = {"grn": str(me.qualify_table("group_runs")),
                        "grs": str(me.qualify_table("group_run_steps")),
                        "egr": str(me.qualify_table("exec_groups")),
                        "scr": str(me.qualify_table("scripts")),
                        "tck": str(me.qualify_table("tickets"))}
        self._sql = dict((name[5:], str(value).format(**self._idents))
                         for name, value in globals().items()
                         if name.startswith("_SQL_") and name[5:] not in _DYNAMIC)
        self._seq = str(me.qualify_sequence("group_runs"))
        self._seq_step = str(me.qualify_sequence("group_run_steps"))
        self._aud = str(me.qualify_table("audit"))
        self._seq_aud = str(me.qualify_sequence("audit"))
        # So os auxiliares sem COMMIT do repositorio de tickets, na conexao desta transacao.
        self._tickets = cast(Any, RepoTicketsOracle)(cfg=me._cfg, secrets=me._secrets)  # type: Any

    # ------------------------------------------------------------------ utilitários

    def _rows(self, conn: Any, sql: str, binds: Dict[str, Any], cols: Any) -> List[Dict[str, Any]]:
        cur = conn.cursor()
        try:
            cur.execute(sql, binds)
            me = cast(Any, self)
            return [dict(me.tuple_to_dict(cols, r[:len(cols)])) for r in cur.fetchall()]
        finally:
            cur.close()

    def _execute(self, conn: Any, sql: str, binds: Dict[str, Any]) -> int:
        cur = conn.cursor()
        try:
            cur.execute(sql, binds)
            return int(cur.rowcount or 0)
        finally:
            cur.close()

    def _lock_group(self, conn: Any, group_id: int) -> Dict[str, Any]:
        rows = self._rows(conn, self._sql["GROUP_LOCK"], {"id": group_id}, ("name", "active"))
        if not rows:
            raise _not_found("Grupo ID %s nao encontrado" % group_id)
        if rows[0]["active"] != "Y":
            raise _conflict("Grupo ID %s inativo" % group_id)
        return rows[0]

    def _lock_run(self, conn: Any, run_id: int) -> Dict[str, Any]:
        rows = self._rows(conn, self._sql["RUN_LOCK"], {"id": run_id}, _COLS_LOCK)
        if not rows:
            raise _not_found("Execucao ID %s nao encontrada" % run_id)
        return rows[0]

    def _audit(self, conn: Any, actor: str, ip: Optional[str], action: str, run_id: int,
               detail: str) -> None:
        _base.write_audit(conn, self._aud, self._seq_aud,
                          {"actor": actor, "ip": ip, "action": action, "detail": detail},
                          AUDIT_ENTITY, run_id)

    # ------------------------------------------------------------------ leituras

    def get(self, id: int) -> Dict[str, Any]:
        cols = _COLS_RUN + ("group_name",)
        with self.read_context() as conn:
            rows = self._rows(conn, self._sql["GET"], {"id": int(id)}, cols)
            if not rows:
                raise _not_found("Execucao ID %s nao encontrada" % id)
            run = rows[0]
            run["steps"] = self._rows(conn, self._sql["STEPS"], {"run_id": int(id)}, _COLS_STEP)
            return run

    def list(self, filters: Optional[Dict[str, Any]] = None, page: int = 1, size: int = 20,
             environment_scope: Optional[Iterable[str]] = None,
             requester: Optional[str] = None) -> Dict[str, Any]:
        filters = filters or {}
        clauses, binds = [], {}  # type: List[str], Dict[str, Any]
        if environment_scope is not None:
            envs = sorted(set(environment_scope))
            # Todos os passos no escopo: nenhum passo com ambiente fora dele (CR-042 §9).
            in_scope = "1 = 0"
            if envs:
                in_scope = ("NOT EXISTS (SELECT 1 FROM " + self._idents["grs"] + " s "
                            "WHERE s.run_id = r.id AND s.environment NOT IN ("
                            + _marks("e", envs, binds) + "))")
            if requester is not None:
                binds["requester"] = requester
                in_scope = "(r.requested_by = :requester OR " + in_scope + ")"
            clauses.append(in_scope)
        if filters.get("group_id") is not None:
            clauses.append("r.group_id = :group_f")
            binds["group_f"] = int(filters["group_id"])
        status_f = filters.get("status")
        if status_f:
            values = sorted(set(status_f)) if isinstance(status_f, (list, tuple, set, frozenset)) \
                else [status_f]
            clauses.append("r.status IN (" + _marks("s", values, binds) + ")")
        if filters.get("requested_by"):
            clauses.append("r.requested_by = :requester_f")
            binds["requester_f"] = filters["requested_by"]
        p = 1 if page is None else int(page)
        t = 20 if size is None else int(size)
        p, t = max(p, 1), (t if t >= 1 else 20)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        where_count = " AND ".join(clauses + ["ROWNUM <= " + str(_LIMIT_TOTAL)])
        sql_page = ("SELECT * FROM (SELECT a.*, ROWNUM rn FROM ("
                    + _SQL_LIST.format(where=where, **self._idents)
                    + ") a WHERE ROWNUM <= :end_ts) WHERE rn > :start_ts")
        sql_count = _SQL_COUNT.format(where_count=where_count, **self._idents)
        cols = _COLS_RUN + ("group_name",)
        with self.read_context() as conn:
            cur = conn.cursor()
            try:
                cur.execute(sql_count, binds)
                raw = int(cur.fetchone()[0])
            finally:
                cur.close()
            page_binds = dict(binds, start_ts=(p - 1) * t, end_ts=p * t)
            items = self._rows(conn, sql_page, page_binds, cols)
        return {"items": items, "total": min(raw, _LIMIT_TOTAL), "page": p, "size": t,
                "total_capped": raw >= _LIMIT_TOTAL}

    def running_for_group(self, group_id: int) -> Optional[int]:
        with self.read_context() as conn:
            rows = self._rows(conn, self._sql["RUNNING"], {"group_id": int(group_id)}, ("id",))
            return int(rows[0]["id"]) if rows else None

    def last_by_group(self, group_ids: Iterable[int]) -> Dict[int, Dict[str, Any]]:
        ids = sorted(set(int(g) for g in group_ids))
        result = {}  # type: Dict[int, Dict[str, Any]]
        if not ids:
            return result
        with self.read_context() as conn:
            for start in range(0, len(ids), _BATCH_IN):
                binds = {}  # type: Dict[str, Any]
                sql = _SQL_LAST.format(ids=_marks("g", ids[start:start + _BATCH_IN], binds),
                                       **self._idents)
                for row in self._rows(conn, sql, binds, _COLS_LAST):
                    result[int(row.pop("group_id"))] = row
        return result

    def by_ticket(self, ticket_id: int) -> Optional[Dict[str, Any]]:
        cols = ("run_id", "group_id", "group_name", "step_order", "step_count")
        with self.read_context() as conn:
            rows = self._rows(conn, self._sql["BY_TICKET"], {"ticket_id": int(ticket_id)}, cols)
            return rows[0] if rows else None

    # ------------------------------------------------------------------ gravações

    def create(self, run: Dict[str, Any], steps: List[Dict[str, Any]], actor: str,
               ip: Optional[str] = None) -> int:
        rec_actor = _base.validate_record_actor(actor=actor)
        checked = check_run(run, steps)
        gid = checked["group_id"]
        with self.write_transaction() as conn:
            group = self._lock_group(conn, gid)
            first = checked["steps"][0]
            ticket_id = self._tickets._insert_ticket(
                conn, step_ticket(checked, first, checked["source_ip"]), actor=rec_actor)
            run_id = int(_db.next_id(conn, self._seq))
            # Segunda execução RUNNING do grupo: ORA-00001 em ix_<prefixo>grn_run (D-G3).
            self._execute(conn, self._sql["RUN_INSERT"], {
                "id": run_id, "group_id": gid, "priority": checked["priority"],
                "requested_by": checked["requested_by"], "source_ip": checked["source_ip"],
                "step_count": len(checked["steps"]), "actor": rec_actor})
            for step in checked["steps"]:
                queued = step["step_order"] == 1
                binds = dict(step, id=int(_db.next_id(conn, self._seq_step)), run_id=run_id,
                             ticket_id=ticket_id if queued else None,
                             status="QUEUED" if queued else "WAITING", actor=rec_actor)
                self._execute(conn, self._sql["STEP_INSERT"], binds)
            self._audit(conn, rec_actor, ip, "GROUP_RUN_CREATE", run_id,
                        create_detail(group["name"], run_id, len(checked["steps"]),
                                      checked["priority"]))
            return run_id

    def request_cancel(self, id: int, actor: str, ip: Optional[str] = None) -> str:
        rec_actor = _base.validate_record_actor(actor=actor)
        run_id = int(id)
        with self.write_transaction() as conn:
            run = self._lock_run(conn, run_id)
            if run["status"] != "RUNNING":
                raise _conflict("Execucao ID %s nao esta em andamento" % id)
            rows = self._rows(conn, self._sql["CURRENT_TICKET"],
                              {"run_id": run_id, "step_order": run["current_step"]},
                              ("ticket_id",))
            ticket_id = rows[0]["ticket_id"] if rows else None
            if ticket_id is None:
                raise _conflict("Execucao ID %s sem ticket no passo atual" % id)
            code = self._tickets._cancel_ticket(conn, ticket_id, rec_actor, ip)
            group_name = self._rows(conn, self._sql["GET"], {"id": run_id},
                                    _COLS_RUN + ("group_name",))[0]["group_name"]
            self._audit(conn, rec_actor, ip, "GROUP_RUN_CANCEL", run_id,
                        cancel_detail(group_name, run_id, int(run["current_step"]),
                                      int(run["step_count"]), int(ticket_id), code))
            return cast(str, code)

    def resume(self, id: int, actor: str, ip: Optional[str] = None) -> Dict[str, Any]:
        rec_actor = _base.validate_record_actor(actor=actor)
        run_id = int(id)
        with self.write_transaction() as conn:
            run = self._lock_run(conn, run_id)
            if run["status"] not in RESUMABLE:
                raise _conflict("Execucao ID %s nao pode ser retomada (%s)" % (id, run["status"]))
            group = self._lock_group(conn, int(run["group_id"]))
            steps = self._rows(conn, self._sql["REDO_STEPS"], {"run_id": run_id}, _COLS_REDO)
            order = first_to_redo(steps)
            if order is None:
                raise _conflict("Execucao ID %s sem passo a refazer" % id)
            first = [s for s in steps if s["step_order"] == order][0]
            old_ticket = first["ticket_id"]
            ticket_id = self._tickets._insert_ticket(conn, step_ticket(run, first, ip, old_ticket),
                                                     actor=rec_actor)
            self._execute(conn, self._sql["STEPS_RESET"],
                          {"run_id": run_id, "step_order": order, "actor": rec_actor})
            self._execute(conn, self._sql["STEP_QUEUE"], {"ticket_id": ticket_id, "run_id": run_id,
                                                          "step_order": order, "actor": rec_actor})
            # Outra execução RUNNING do grupo: ORA-00001 em ix_<prefixo>grn_run (D-G3).
            if self._execute(conn, self._sql["RUN_RESUME"],
                             {"id": run_id, "step_order": order, "actor": rec_actor}) != 1:
                raise _conflict("Execucao ID %s alterada por outra operacao" % id)
            self._audit(conn, rec_actor, ip, "GROUP_RUN_RESUME", run_id,
                        resume_detail(group["name"], run_id, order, int(run["step_count"]),
                                      run["status"], old_ticket, ticket_id))
            return {"step_order": order, "ticket_id": ticket_id}
