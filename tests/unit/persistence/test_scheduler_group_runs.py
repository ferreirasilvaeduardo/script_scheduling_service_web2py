# -*- coding: utf-8 -*-
"""Testes do repo_oracle.scheduler_group_runs (CR-042 G6; §6) e da decisão do avanço (§4).

Sem banco: conexão roteirizada do test_scheduler_queue (SQL literal, binds, nomes qualificados e
nenhuma operação com COMMIT/ROLLBACK, que são de quem chama).
"""
from tests.support import _testenv  # noqa: F401

import json
import unittest

from sss.core import sql_ident
from sss.persistence.contracts.repo_group_runs import advance_decision, finish_detail
from sss.persistence.oracle.scheduler_group_runs import RepoSchedulerGroupRuns, StepChanged
from tests.unit.persistence.test_scheduler_queue import _Conn

AGENT = "agente0001"
RUN = {"id": 12, "group_id": 4, "status": "RUNNING", "priority": 3, "requested_by": "ana",
       "current_step": 1, "step_count": 3}
SNAPSHOT = json.dumps({"version": 4, "interpreter_override": "/opt/py/bin/python3"})


def _step(order, status="WAITING", on_failure="STOP", ticket_id=None, params="{}"):
    return {"step_order": order, "script_id": 30 + order, "environment": "PRD",
            "on_failure": on_failure, "submitted_params": params, "ticket_id": ticket_id,
            "status": status}


class TestDecisao(unittest.TestCase):

    def _steps(self, *rows):
        return [dict(_step(n, status, fail)) for n, (status, fail) in enumerate(rows, 1)]

    def test_tabela_do_paragrafo_4(self):
        cases = [
            # (passos com o atual já copiado, atual, ticket) -> decisão
            ((("SUCCESS", "STOP"), ("WAITING", "STOP")), 1, "SUCCESS", ("NEXT", 2)),
            ((("FAILED", "CONTINUE"), ("WAITING", "STOP")), 1, "FAILED", ("NEXT", 2)),
            ((("FAILED", "STOP"), ("WAITING", "STOP")), 1, "FAILED", ("FINISH", "FAILED")),
            ((("CANCELLED", "CONTINUE"), ("WAITING", "STOP")), 1, "CANCELLED",
             ("FINISH", "CANCELLED")),
            ((("SUCCESS", "STOP"), ("SUCCESS", "STOP")), 2, "SUCCESS", ("FINISH", "SUCCESS")),
            ((("FAILED", "CONTINUE"), ("SUCCESS", "STOP")), 2, "SUCCESS", ("FINISH", "FAILED")),
            ((("SUCCESS", "STOP"), ("FAILED", "CONTINUE")), 2, "FAILED", ("FINISH", "FAILED")),
        ]
        for rows, current, ticket, expected in cases:
            with self.subTest(rows=rows, current=current):
                self.assertEqual(advance_decision(self._steps(*rows), current, ticket), expected)

    def test_ordem_da_lista_nao_importa_e_ticket_em_andamento_recusa(self):
        steps = list(reversed(self._steps(("SUCCESS", "STOP"), ("WAITING", "STOP"))))
        self.assertEqual(advance_decision(steps, 1, "SUCCESS"), ("NEXT", 2))
        for status in ("PENDING", "RUNNING", None):
            with self.assertRaises(ValueError):
                advance_decision(steps, 1, status)

    def test_detalhe_da_auditoria(self):
        self.assertEqual(finish_detail("FECHAMENTO", 12, 2, 3, "FAILED", "FAILED"),
                         "grupo FECHAMENTO execucao #12: passo 2 de 3 FAILED -> FAILED")
        self.assertEqual(len(finish_detail("X" * 2000, 1, 1, 1, "SUCCESS", "SUCCESS")), 1000)


class TestRepoSemBanco(unittest.TestCase):

    def setUp(self):
        self.repo = RepoSchedulerGroupRuns("OWN_X", "pfx_")

    def _without_transaction(self, conn):
        self.assertEqual((conn.commits, conn.rollbacks), (0, 0), "o COMMIT unico e de quem chama")

    def test_varredura_pela_expressao_do_indice(self):
        conn = _Conn([("ROWNUM <= :batch_size", (2, [(12,), (15,)]))])
        self.assertEqual(self.repo.due_runs(conn, 50, 7), [12, 15])
        sql, binds = conn.executed[0]
        self.assertEqual(binds, {"last_id": 7, "batch_size": 50})
        for snippet in ("FROM OWN_X.pfx_group_runs WHERE (%s) IS NOT NULL"
                        % sql_ident.FBI_GRN_RUN_GROUP_CASE,
                        "JOIN OWN_X.pfx_group_run_steps s ON s.run_id = r.id "
                        "AND s.step_order = r.current_step",
                        "JOIN OWN_X.pfx_tickets t ON t.id = s.ticket_id",
                        "s.status = 'QUEUED' AND t.status IN ('SUCCESS', 'FAILED', 'CANCELLED')",
                        "r.id > :last_id ORDER BY r.id) WHERE ROWNUM <= :batch_size"):
            self.assertIn(snippet, sql)
        self.assertNotIn("SELECT *", sql)
        self._without_transaction(conn)

    def test_trava_sem_esperar(self):
        row = (12, 4, "RUNNING ", 3, "ana", 1, 3)
        conn = _Conn([("FOR UPDATE SKIP LOCKED", (1, [row]))])
        self.assertEqual(self.repo.lock_run(conn, 12), dict(RUN, status="RUNNING"))
        sql, binds = conn.executed[0]
        self.assertIn("FROM OWN_X.pfx_group_runs WHERE id = :id FOR UPDATE SKIP LOCKED", sql)
        self.assertEqual(binds, {"id": 12})
        self.assertIsNone(self.repo.lock_run(_Conn([("SKIP LOCKED", (0, []))]), 12),
                          "outro agente com a execucao")
        self._without_transaction(conn)

    def test_passos_com_estado_do_ticket_e_nome_do_grupo(self):
        conn = _Conn([("LEFT JOIN OWN_X.pfx_tickets t", (2, [
            (1, 31, "PRD", "STOP", "{}", 90, "QUEUED", "SUCCESS"),
            (2, 32, "PRD", "CONTINUE", "{}", None, "WAITING", None)])),
            ("SELECT name FROM OWN_X.pfx_exec_groups", (1, [(u"FECHAMENTO",)]))])
        steps = self.repo.load_steps(conn, 12)
        self.assertEqual([s["ticket_status"] for s in steps], ["SUCCESS", None])
        self.assertEqual(steps[1]["on_failure"], "CONTINUE")
        self.assertIn("WHERE s.run_id = :run_id ORDER BY s.step_order", conn.executed[0][0])
        self.assertEqual(self.repo.group_name(conn, 4), u"FECHAMENTO")
        self.assertEqual(self.repo.group_name(_Conn([]), 4), "#4", "grupo sumido nao derruba")
        self._without_transaction(conn)

    def test_copia_o_estado_so_do_passo_queued(self):
        conn = _Conn([("SET status = :status", (1, []))])
        self.repo.finish_step(conn, 12, 1, "FAILED", AGENT)
        sql, binds = conn.executed[0]
        self.assertIn("WHERE run_id = :run_id AND step_order = :step_order AND status = 'QUEUED'",
                      sql)
        self.assertEqual(binds, {"status": "FAILED", "actor": "SYSTEM:agente0001", "run_id": 12,
                                 "step_order": 1})
        with self.assertRaises(StepChanged):
            self.repo.finish_step(_Conn([("SET status", (0, []))]), 12, 1, "FAILED", AGENT)
        self._without_transaction(conn)

    def test_ticket_do_passo_seguinte_sem_auditoria(self):
        conn = _Conn([("UPDATE OWN_X.pfx_group_run_steps", (1, [])),
                      ("UPDATE OWN_X.pfx_group_runs", (1, []))])
        step = _step(2, ticket_id=77, params=SNAPSHOT)
        ticket_id = self.repo.queue_next(conn, RUN, step, AGENT)
        self.assertEqual(ticket_id, 501)
        insert = [(s, b) for s, b in conn.executed
                  if s.startswith("INSERT INTO OWN_X.pfx_tickets")]
        self.assertEqual(len(insert), 1)
        sql, binds = insert[0]
        self.assertIn("VALUES (:id, :script_id, :environment, :requested_by, NULL, "
                      ":interpreter_path, 'PENDING', :priority, 'N', :parent_ticket_id, "
                      ":submitted_params, SYSDATE, SYSDATE, :actor)", sql)
        self.assertEqual(binds, {"id": 501, "script_id": 32, "environment": "PRD",
                                 "requested_by": "ana", "interpreter_path": "/opt/py/bin/python3",
                                 "priority": 3, "parent_ticket_id": 77,
                                 "submitted_params": SNAPSHOT, "actor": "SYSTEM:agente0001"})
        self.assertFalse(conn.sql("pfx_audit"), "ticket do avanco sem auditoria propria (CR-006)")
        queue = conn.sql("status = 'QUEUED'")[0]
        self.assertIn("AND status = 'WAITING'", queue)
        nxt = [b for s, b in conn.executed if "SET current_step" in s][0]
        self.assertEqual(nxt, {"step_order": 2, "actor": "SYSTEM:agente0001", "id": 12,
                               "current_step": 1})
        self.assertIn("WHERE id = :id AND status = 'RUNNING' AND current_step = :current_step",
                      conn.sql("SET current_step")[0])
        self._without_transaction(conn)

    def test_primeira_vez_sem_ticket_anterior_e_corrida_recusa(self):
        conn = _Conn([("UPDATE OWN_X.pfx_group_run_steps", (1, [])),
                      ("UPDATE OWN_X.pfx_group_runs", (1, []))])
        self.repo.queue_next(conn, RUN, _step(2), AGENT)
        binds = [b for s, b in conn.executed if s.startswith("INSERT INTO OWN_X.pfx_tickets")][0]
        self.assertIsNone(binds["parent_ticket_id"])
        self.assertIsNone(binds["interpreter_path"])
        for gone in ("UPDATE OWN_X.pfx_group_run_steps", "UPDATE OWN_X.pfx_group_runs"):
            steps = [(s, (1, [])) for s in ("UPDATE OWN_X.pfx_group_run_steps",
                                            "UPDATE OWN_X.pfx_group_runs") if s != gone]
            with self.subTest(gone=gone), self.assertRaises(StepChanged):
                self.repo.queue_next(_Conn([(gone, (0, []))] + steps), RUN, _step(2), AGENT)

    def test_encerramento_com_auditoria(self):
        conn = _Conn([("UPDATE OWN_X.pfx_group_runs", (1, []))])
        detail = finish_detail("FECHAMENTO", 12, 3, 3, "SUCCESS", "SUCCESS")
        self.repo.finish_run(conn, 12, "SUCCESS", AGENT, detail)
        (sql_run, b_run), (_seq, _b), (sql_aud, b_aud) = conn.executed
        self.assertIn("SET status = :status, finished_at = SYSDATE, updated_at = SYSDATE, "
                      "updated_by = :actor WHERE id = :id AND status = 'RUNNING'", sql_run)
        self.assertEqual(b_run, {"status": "SUCCESS", "actor": "SYSTEM:agente0001", "id": 12})
        self.assertIn("INSERT INTO OWN_X.pfx_audit", sql_aud)
        self.assertIn("NULL, 'GROUP_RUN_FINISH', 'tbsss_group_runs', :run_id, :detail, SYSDATE",
                      sql_aud)
        self.assertEqual(b_aud, {"id": 501, "actor": "SYSTEM:agente0001", "run_id": 12,
                                 "detail": detail})
        with self.assertRaises(StepChanged):
            self.repo.finish_run(_Conn([("UPDATE", (0, []))]), 12, "SUCCESS", AGENT, detail)
        with self.assertRaises(ValueError):
            self.repo.finish_run(_Conn([]), 12, "SUCCESS", "a" * 40, detail)
        self._without_transaction(conn)

    def test_nomes_so_por_sql_ident(self):
        conn = _Conn([("UPDATE", (1, []))])
        self.repo.queue_next(conn, RUN, _step(2), AGENT)
        self.repo.finish_run(conn, 12, "FAILED", AGENT, "x")
        for sql, _b in conn.executed:
            if "NEXTVAL" in sql:
                self.assertIn("OWN_X.", sql)
                continue
            self.assertNotRegex(sql, r"\btbsss_(tickets|group_runs|audit)\b(?!')",
                                "tabela sem owner e prefixo")


if __name__ == "__main__":
    unittest.main()
