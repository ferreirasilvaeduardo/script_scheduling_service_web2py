# -*- coding: utf-8 -*-
"""Repositório interno do agente para o avanço das execuções de grupo (CR-042 G6, D-G2; §6).

Fora do contrato da UI e sem FAKE, como o do desdobro (README §2.5). **Nenhuma operação faz COMMIT
nem ROLLBACK:** todas recebem a conexão da transação da execução, e o COMMIT único é de quem chama
(scheduler/group_advance.py). A varredura filtra pela mesma expressão do índice único funcional
ix_<prefixo>grn_run (D-G3), e a execução é travada com FOR UPDATE SKIP LOCKED: se outro agente está
com ela, fica para ele.

O ticket do passo seguinte nasce PENDING com created_by = 'SYSTEM:<agente>' e sem auditoria
própria, como os tickets do desdobro (CR-006), com o solicitante, a prioridade e o snapshot da
execução e, depois de uma retomada, o ticket anterior do passo em parent_ticket_id (D-G10). O
encerramento grava GROUP_RUN_FINISH com o mesmo ator. Nenhuma leitura sai do agente com o
submitted_params. SQL estático com binds e nomes por sql_ident.
"""
from typing import Any, Dict, List, Optional, cast

from sss.core import sql_ident
from sss.persistence import db_conn
from sss.persistence.contracts.repo_group_runs import AUDIT_ENTITY, DETAIL_MAX, step_ticket

ACTOR_MAX = 40
_db = cast(Any, db_conn)
_ident = cast(Any, sql_ident)

_COLS_RUN = ("id", "group_id", "status", "priority", "requested_by", "current_step",
             "step_count")
_COLS_STEP = ("step_order", "script_id", "environment", "on_failure", "submitted_params",
              "ticket_id", "status", "ticket_status")

# {grn}, {grs}, {egr}, {tck}, {aud} e {case} recebem só nomes qualificados e a expressão do índice.
_SQL_DUE = (
    "SELECT id FROM (SELECT r.id FROM (SELECT id, current_step FROM {grn} "
    "WHERE ({case}) IS NOT NULL) r "
    "JOIN {grs} s ON s.run_id = r.id AND s.step_order = r.current_step "
    "JOIN {tck} t ON t.id = s.ticket_id "
    "WHERE s.status = 'QUEUED' AND t.status IN ('SUCCESS', 'FAILED', 'CANCELLED') "
    "AND r.id > :last_id ORDER BY r.id) WHERE ROWNUM <= :batch_size"
)
_SQL_LOCK = ("SELECT " + ", ".join(_COLS_RUN) + " FROM {grn} WHERE id = :id "
             "FOR UPDATE SKIP LOCKED")
_SQL_STEPS = (
    "SELECT s.step_order, s.script_id, s.environment, s.on_failure, s.submitted_params, "
    "s.ticket_id, s.status, t.status ticket_status FROM {grs} s "
    "LEFT JOIN {tck} t ON t.id = s.ticket_id WHERE s.run_id = :run_id ORDER BY s.step_order"
)
_SQL_GROUP_NAME = "SELECT name FROM {egr} WHERE id = :id"
_SQL_STEP_DONE = (
    "UPDATE {grs} SET status = :status, updated_at = SYSDATE, updated_by = :actor "
    "WHERE run_id = :run_id AND step_order = :step_order AND status = 'QUEUED'"
)
_SQL_STEP_QUEUE = (
    "UPDATE {grs} SET ticket_id = :ticket_id, status = 'QUEUED', updated_at = SYSDATE, "
    "updated_by = :actor WHERE run_id = :run_id AND step_order = :step_order "
    "AND status = 'WAITING'"
)
_SQL_RUN_NEXT = (
    "UPDATE {grn} SET current_step = :step_order, updated_at = SYSDATE, updated_by = :actor "
    "WHERE id = :id AND status = 'RUNNING' AND current_step = :current_step"
)
_SQL_RUN_FINISH = (
    "UPDATE {grn} SET status = :status, finished_at = SYSDATE, updated_at = SYSDATE, "
    "updated_by = :actor WHERE id = :id AND status = 'RUNNING'"
)
_SQL_TICKET = (
    "INSERT INTO {tck} (id, script_id, environment, requested_by, source_ip, interpreter_path, "
    "status, priority, cancel_requested, parent_ticket_id, submitted_params, scheduled_at, "
    "created_at, created_by) VALUES (:id, :script_id, :environment, :requested_by, NULL, "
    ":interpreter_path, 'PENDING', :priority, 'N', :parent_ticket_id, :submitted_params, "
    "SYSDATE, SYSDATE, :actor)"
)
_SQL_AUDIT = (
    "INSERT INTO {aud} (id, actor, source_ip, action, entity, entity_id, detail, created_at) "
    "VALUES (:id, :actor, NULL, 'GROUP_RUN_FINISH', '" + AUDIT_ENTITY + "', :run_id, :detail, "
    "SYSDATE)"
)


class StepChanged(RuntimeError):
    """Um UPDATE do avanço não achou a linha no estado lido: outra operação mexeu na execução."""


def system_actor(agent_id: str) -> str:
    return "SYSTEM:%s" % agent_id


class RepoSchedulerGroupRuns(object):
    """Owner e prefixo vêm da configuração (nunca fixos); os nomes passam por sql_ident."""

    def __init__(self, owner: str, prefix: str) -> None:
        names = {"grn": "group_runs", "grs": "group_run_steps", "egr": "exec_groups",
                 "tck": "tickets", "aud": "audit"}
        idents = dict((k, str(_ident.table(owner, prefix, v))) for k, v in names.items())
        idents["case"] = str(_ident.FBI_GRN_RUN_GROUP_CASE)
        self._sql = dict((name[5:], str(value).format(**idents))
                         for name, value in globals().items() if name.startswith("_SQL_"))
        self._seq_tck = str(_ident.sequence(owner, prefix, "tickets"))
        self._seq_aud = str(_ident.sequence(owner, prefix, "audit"))

    @classmethod
    def from_config(cls, cfg: Any) -> "RepoSchedulerGroupRuns":
        return cls(cfg.oracle.owner.strip(), cfg.oracle.table_prefix.strip())

    # ------------------------------------------------------------------ util

    def _rows(self, conn: Any, sql: str, binds: Dict[str, Any], cols: Any) -> List[Dict[str, Any]]:
        cur = conn.cursor()
        try:
            cur.execute(sql, binds)
            rows = []
            for line in cur.fetchall():
                item = dict(zip(cols, line))
                for key in ("status", "ticket_status", "on_failure"):
                    if isinstance(item.get(key), str):
                        item[key] = item[key].strip()
                rows.append(item)
            return rows
        finally:
            cur.close()

    def _execute(self, conn: Any, sql: str, binds: Dict[str, Any]) -> int:
        cur = conn.cursor()
        try:
            cur.execute(sql, binds)
            return int(cur.rowcount or 0)
        finally:
            cur.close()

    def _expect_one(self, conn: Any, name: str, binds: Dict[str, Any]) -> None:
        if self._execute(conn, self._sql[name], binds) != 1:
            raise StepChanged("execucao %s alterada por outra operacao (%s)"
                              % (binds.get("run_id", binds.get("id")), name))

    # ------------------------------------------------------------------ leitura

    def due_runs(self, conn: Any, batch: int, last_id: int = 0) -> List[int]:
        """Execuções RUNNING cujo passo atual QUEUED tem ticket terminal, por id, em lotes."""
        rows = self._rows(conn, self._sql["DUE"], {"last_id": int(last_id),
                                                   "batch_size": int(batch)}, ("id",))
        return [int(r["id"]) for r in rows]

    def lock_run(self, conn: Any, run_id: int) -> Optional[Dict[str, Any]]:
        """Trava a execução sem esperar; None se outro agente está com ela ou se ela sumiu."""
        rows = self._rows(conn, self._sql["LOCK"], {"id": int(run_id)}, _COLS_RUN)
        return rows[0] if rows else None

    def load_steps(self, conn: Any, run_id: int) -> List[Dict[str, Any]]:
        """Passos da execução em ordem, com o snapshot (só para o ticket) e o estado do ticket."""
        return self._rows(conn, self._sql["STEPS"], {"run_id": int(run_id)}, _COLS_STEP)

    def group_name(self, conn: Any, group_id: int) -> str:
        rows = self._rows(conn, self._sql["GROUP_NAME"], {"id": int(group_id)}, ("name",))
        return str(rows[0]["name"]) if rows else "#%d" % int(group_id)

    # ------------------------------------------------------------------ escrita

    def finish_step(self, conn: Any, run_id: int, step_order: int, status: str,
                    agent_id: str) -> None:
        """Copia o estado do ticket para o passo QUEUED."""
        self._expect_one(conn, "STEP_DONE", {"status": status, "actor": system_actor(agent_id),
                                             "run_id": int(run_id),
                                             "step_order": int(step_order)})

    def queue_next(self, conn: Any, run: Dict[str, Any], step: Dict[str, Any],
                   agent_id: str) -> int:
        """Ticket PENDING do passo seguinte, passo QUEUED e current_step avançado; devolve o id."""
        actor = system_actor(agent_id)
        ticket = step_ticket(run, step, None, step.get("ticket_id"))
        ticket_id = int(_db.next_id(conn, self._seq_tck))
        parent = ticket["parent_ticket_id"]
        self._execute(conn, self._sql["TICKET"], {
            "id": ticket_id, "script_id": ticket["script_id"],
            "environment": ticket["environment"], "requested_by": ticket["requested_by"],
            "interpreter_path": ticket["interpreter_path"], "priority": ticket["priority"],
            "parent_ticket_id": int(parent) if parent is not None else None,
            "submitted_params": ticket["submitted_params"], "actor": actor})
        order = int(step["step_order"])
        self._expect_one(conn, "STEP_QUEUE", {"ticket_id": ticket_id, "actor": actor,
                                              "run_id": int(run["id"]), "step_order": order})
        self._expect_one(conn, "RUN_NEXT", {"step_order": order, "actor": actor,
                                            "id": int(run["id"]),
                                            "current_step": int(run["current_step"])})
        return ticket_id

    def finish_run(self, conn: Any, run_id: int, status: str, agent_id: str,
                   detail: str) -> None:
        """Encerra a execução com finished_at e grava GROUP_RUN_FINISH na mesma transação."""
        actor = system_actor(agent_id)
        if len(actor) > ACTOR_MAX or len(detail) > DETAIL_MAX:
            raise ValueError("ator ou detalhe de auditoria fora do limite")
        self._expect_one(conn, "RUN_FINISH", {"status": status, "actor": actor,
                                              "id": int(run_id)})
        self._execute(conn, self._sql["AUDIT"], {"id": int(_db.next_id(conn, self._seq_aud)),
                                                 "actor": actor, "run_id": int(run_id),
                                                 "detail": detail})
