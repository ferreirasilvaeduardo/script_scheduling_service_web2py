# -*- coding: utf-8 -*-
"""Execuções de grupo (CR-042 G2): bateria comum ao FAKE e ao Oracle e SQL Oracle 11gR2.

BaseRepoGroupRunsContract roda no FAKE aqui; a parte com o Oracle real fica em
tests/integration/oracle/test_repo_exec_groups_oracle.py (SSS_TEST_ORACLE=1, owner descartável).
O fim de um passo é do avanço do agente (G6): o teste põe a execução no estado desejado por
set_state, que cada backend implementa (memória no FAKE, UPDATE direto no Oracle real).
"""
from tests.support import _testenv  # noqa: F401

import inspect
import unittest
from unittest import mock

from sss.persistence.contracts import repo_group_runs
from sss.persistence.oracle import group_runs as oracle_group_runs
from sss.persistence.repo_errors import RepoConflict, RepoNotFound, RepoViolation
from tests.unit.persistence.test_repo_exec_groups import (
    GroupFixtures, _FakeBackend, fake_connection, oracle_repo,
)

SNAPSHOT = '{"params": {}, "interpreter_override": "/usr/bin/bash"}'


class BaseRepoGroupRunsContract(GroupFixtures):
    """Bateria das execuções, sobre os grupos e a massa da bateria do cadastro."""

    def set_state(self, run_id, status, steps):
        """Põe a execução em `status` e cada passo em (status, ticket_id) da lista, na ordem."""
        raise NotImplementedError

    def user(self, label):
        if getattr(self, "_profile", None) is None:
            self._profile = self.m.profile("RP")
        return self.m.usuario(self._profile["id"], label)["login"]

    def run_steps(self, *envs):
        b = self.base()
        return [{"script_id": b["scr"], "environment": b[env], "on_failure": fail,
                 "submitted_params": SNAPSHOT} for env, fail in envs]

    def dispatch(self, group, login, steps=None, priority=2):
        repo = self.obter_repo("group_runs")
        run_id = repo.create({"group_id": group["id"], "priority": priority, "requested_by": login,
                              "source_ip": "10.0.0.9"},
                             steps or self.run_steps(("a", "STOP")), actor=login, ip="10.0.0.9")
        self.note_tickets(run_id)
        return run_id

    def note_tickets(self, run_id):
        for step in self.obter_repo("group_runs").get(run_id)["steps"]:
            if step["ticket_id"] and step["ticket_id"] not in self.m.created["tickets"]:
                self.m.note("tickets", step["ticket_id"])

    def audits(self, action, entity, entity_id):
        return self.obter_repo("audit").list(
            filters={"action": action, "entity": entity, "entity_id": entity_id},
            page=1, size=10)["items"]

    def three_step_group(self, label):
        return self.new_group(label, self.steps(("a", "STOP", None), ("b", "CONTINUE", None),
                                                ("a", "STOP", None)))

    def test_disparo_grava_execucao_passos_ticket_e_auditoria(self):
        login = self.user("d1")
        group = self.three_step_group("RD")
        runs, tickets = self.obter_repo("group_runs"), self.obter_repo("tickets")
        run_id = self.dispatch(group, login, self.run_steps(("a", "STOP"), ("b", "CONTINUE"),
                                                            ("a", "STOP")), priority=3)
        run = runs.get(run_id)
        self.assertEqual((run["status"], run["current_step"], run["step_count"], run["priority"],
                          run["requested_by"], run["group_name"], run["finished_at"]),
                         ("RUNNING", 1, 3, 3, login, group["name"], None))
        self.assertEqual([(s["step_order"], s["status"]) for s in run["steps"]],
                         [(1, "QUEUED"), (2, "WAITING"), (3, "WAITING")])
        self.assertEqual([s["ticket_id"] is None for s in run["steps"]], [False, True, True])
        self.assertEqual(run["steps"][0]["ticket_status"], "PENDING")
        self.assertEqual(run["steps"][1]["script_name"], self.obter_repo("catalog").scripts_get(
            self.base()["scr"])["name"])
        self.assertFalse(any("submitted_params" in s for s in run["steps"]))
        ticket = tickets.get(run["steps"][0]["ticket_id"])
        self.assertEqual((ticket["status"], ticket["requested_by"], ticket["priority"],
                          ticket["environment"], ticket["submitted_params"],
                          ticket["interpreter_path"], ticket["parent_ticket_id"]),
                         ("PENDING", login, 3, self.base()["a"], SNAPSHOT, "/usr/bin/bash", None))
        self.assertEqual(len(self.audits("TICKET_CREATE", "tbsss_tickets", ticket["id"])), 1)
        created = self.audits("GROUP_RUN_CREATE", "tbsss_group_runs", run_id)
        self.assertEqual(len(created), 1)
        self.assertEqual((created[0]["actor"], created[0]["source_ip"]), (login, "10.0.0.9"))
        self.assertIn("execucao #%d: disparo com 3 passo(s), prioridade 3" % run_id,
                      created[0]["detail"])
        self.assertEqual(runs.running_for_group(group["id"]), run_id)
        self.assertEqual(runs.by_ticket(ticket["id"]),
                         {"run_id": run_id, "group_id": group["id"], "group_name": group["name"],
                          "step_order": 1, "step_count": 3})
        self.assertIsNone(runs.by_ticket(-1))

    def test_segunda_execucao_do_grupo_recusada_sem_gravar(self):
        login = self.user("d2")
        group = self.new_group("RU")
        runs = self.obter_repo("group_runs")
        first = self.dispatch(group, login)
        tickets_before = self.obter_repo("tickets").list(
            {"script_id": self.base()["scr"]}, size=1)["total"]
        with self.assertRaises(RepoViolation) as error:
            self.dispatch(group, login)
        self.assertEqual(error.exception.constraint, repo_group_runs.IX_RUNNING)
        self.assertEqual(self.obter_repo("tickets").list(
            {"script_id": self.base()["scr"]}, size=1)["total"], tickets_before)
        self.assertEqual(runs.list({"group_id": group["id"]})["total"], 1)
        self.assertEqual(runs.running_for_group(group["id"]), first)

    def test_recusas_do_disparo(self):
        login = self.user("d3")
        runs, groups = self.obter_repo("group_runs"), self.obter_repo("exec_groups")
        group = self.new_group("RR")
        base = {"group_id": group["id"], "priority": 2, "requested_by": login}
        for run, steps in (
            (dict(base, priority=5), self.run_steps(("a", "STOP"))),
            (base, []),
            (base, [dict(self.run_steps(("a", "STOP"))[0], submitted_params="")]),
            (dict(base, requested_by=""), self.run_steps(("a", "STOP"))),
        ):
            with self.assertRaises(RepoViolation):
                runs.create(run, steps, actor=login)
        with self.assertRaises(RepoNotFound):
            runs.create(dict(base, group_id=-1), self.run_steps(("a", "STOP")), actor=login)
        groups.update(group["id"], {"active": "N"}, actor=login)
        with self.assertRaises(RepoConflict):
            runs.create(base, self.run_steps(("a", "STOP")), actor=login)
        self.assertEqual(runs.list({"group_id": group["id"]})["total"], 0)
        self.assertIsNone(runs.running_for_group(group["id"]))

    def test_visibilidade_da_lista(self):
        u1, u2 = self.user("v1"), self.user("v2")
        g1, g2 = self.new_group("VA"), self.new_group("VB")
        r1 = self.dispatch(g1, u1, self.run_steps(("a", "STOP")))
        r2 = self.dispatch(g2, u2, self.run_steps(("a", "STOP"), ("b", "STOP")))
        runs = self.obter_repo("group_runs")
        a, b = self.base()["a"], self.base()["b"]

        def visible(**kw):
            ids = set()
            for gid in (g1["id"], g2["id"]):
                ids.update(i["id"] for i in runs.list({"group_id": gid}, **kw)["items"])
            return ids

        self.assertEqual(visible(), {r1, r2})
        self.assertEqual(visible(environment_scope=[a]), {r1})
        self.assertEqual(visible(environment_scope=[a, b]), {r1, r2})
        self.assertEqual(visible(environment_scope=[], requester=u2), {r2})
        self.assertEqual(visible(environment_scope=[a], requester=u2), {r1, r2})
        self.assertEqual(visible(environment_scope=[b], requester=u1), {r1})
        self.assertEqual(visible(environment_scope=[]), set())
        page = runs.list({"group_id": g2["id"], "status": ["RUNNING"], "requested_by": u2})
        self.assertEqual(page["items"][0]["group_name"], g2["name"])
        self.assertEqual(runs.list({"group_id": g2["id"], "status": "FAILED"})["total"], 0)

    def test_cancelamento_do_passo_atual(self):
        login = self.user("c1")
        group = self.new_group("RC")
        runs, tickets = self.obter_repo("group_runs"), self.obter_repo("tickets")
        run_id = self.dispatch(group, login)
        ticket_id = runs.get(run_id)["steps"][0]["ticket_id"]
        self.assertEqual(runs.request_cancel(run_id, "operador", "10.1.1.1"), "CANCELADO")
        self.assertEqual(tickets.get(ticket_id)["status"], "CANCELLED")
        self.assertEqual(runs.get(run_id)["status"], "RUNNING")  # o avanço (G6) encerra
        self.assertEqual(len(self.audits("TICKET_CANCEL", "tbsss_tickets", ticket_id)), 1)
        audit = self.audits("GROUP_RUN_CANCEL", "tbsss_group_runs", run_id)
        self.assertEqual(len(audit), 1)
        self.assertIn("cancelamento do passo 1 de 1 (ticket #%d): cancelado" % ticket_id,
                      audit[0]["detail"])
        self.assertEqual(runs.request_cancel(run_id, "operador"), "TERMINAL")
        self.set_state(run_id, "CANCELLED", [("CANCELLED", ticket_id)])
        with self.assertRaises(RepoConflict):
            runs.request_cancel(run_id, "operador")
        with self.assertRaises(RepoNotFound):
            runs.request_cancel(-1, "operador")
        with self.assertRaises(RepoViolation):
            runs.request_cancel(run_id, "")

    def test_retomada_refaz_do_primeiro_sem_sucesso(self):
        login = self.user("t1")
        group = self.three_step_group("RT")
        runs, tickets = self.obter_repo("group_runs"), self.obter_repo("tickets")
        run_id = self.dispatch(group, login, self.run_steps(("a", "STOP"), ("b", "CONTINUE"),
                                                            ("a", "STOP")))
        t1 = runs.get(run_id)["steps"][0]["ticket_id"]
        base_ticket = {"script_id": self.base()["scr"], "requested_by": login, "priority": 2}
        t2 = self.m.ticket(actor=login, environment=self.base()["b"], **base_ticket)
        t3 = self.m.ticket(actor=login, environment=self.base()["a"], **base_ticket)
        self.set_state(run_id, "FAILED", [("SUCCESS", t1), ("FAILED", t2), ("SUCCESS", t3)])
        result = runs.resume(run_id, "retomador", "10.2.2.2")
        self.note_tickets(run_id)
        self.assertEqual(result["step_order"], 2)
        run = runs.get(run_id)
        self.assertEqual((run["status"], run["current_step"], run["finished_at"],
                          run["updated_by"]),
                         ("RUNNING", 2, None, "retomador"))
        self.assertEqual([(s["status"], s["ticket_id"]) for s in run["steps"]],
                         [("SUCCESS", t1), ("QUEUED", result["ticket_id"]), ("WAITING", t3)])
        new = tickets.get(result["ticket_id"])
        self.assertEqual((new["parent_ticket_id"], new["requested_by"], new["environment"],
                          new["created_by"], new["submitted_params"]),
                         (t2, login, self.base()["b"], "retomador", SNAPSHOT))
        self.assertEqual(len(self.audits("TICKET_RERUN", "tbsss_tickets", new["id"])), 1)
        resumed = self.audits("GROUP_RUN_RESUME", "tbsss_group_runs", run_id)
        self.assertEqual(len(resumed), 1)
        self.assertEqual(resumed[0]["actor"], "retomador")
        self.assertIn("retomada do passo 2 de 3 (FAILED -> RUNNING; ticket #%d -> #%d)"
                      % (t2, new["id"]), resumed[0]["detail"])
        self.assertEqual(runs.by_ticket(new["id"])["step_order"], 2)
        self.assertIsNone(runs.by_ticket(t2))
        last = runs.last_by_group([group["id"], -1])
        self.assertEqual(list(last), [group["id"]])
        self.assertEqual((last[group["id"]]["id"], last[group["id"]]["status"]),
                         (run_id, "RUNNING"))
        self.assertEqual(runs.last_by_group([]), {})

    def test_recusas_da_retomada_nao_gravam(self):
        login = self.user("t2")
        group = self.new_group("RX")
        runs, groups = self.obter_repo("group_runs"), self.obter_repo("exec_groups")
        old = self.dispatch(group, login)
        with self.assertRaises(RepoConflict):
            runs.resume(old, login)  # ainda RUNNING
        ticket = runs.get(old)["steps"][0]["ticket_id"]
        self.set_state(old, "FAILED", [("FAILED", ticket)])
        newer = self.dispatch(group, login)
        before = runs.get(old)
        with self.assertRaises(RepoViolation) as error:
            runs.resume(old, login)
        self.assertEqual(error.exception.constraint, repo_group_runs.IX_RUNNING)
        self.assertEqual(runs.get(old), before)
        self.set_state(newer, "SUCCESS", [("SUCCESS", runs.get(newer)["steps"][0]["ticket_id"])])
        with self.assertRaises(RepoConflict):
            runs.resume(newer, login)  # tudo SUCCESS: nada a refazer
        groups.update(group["id"], {"active": "N"}, actor=login)
        with self.assertRaises(RepoConflict):
            runs.resume(old, login)
        self.assertEqual(runs.get(old), before)
        with self.assertRaises(RepoNotFound):
            runs.resume(-1, login)


class TestRepoGroupRunsFake(_FakeBackend, BaseRepoGroupRunsContract, unittest.TestCase):
    """Bateria comum no FAKE; o estado final dos passos é posto direto na memória."""

    def set_state(self, run_id, status, steps):
        run = self.store.group_runs[run_id]
        run["status"] = status
        run["finished_at"] = None if status == "RUNNING" else self.store.now()
        rows = sorted((s for s in self.store.group_run_steps.values() if s["run_id"] == run_id),
                      key=lambda s: s["step_order"])
        for row, (step_status, ticket_id) in zip(rows, steps):
            row["status"], row["ticket_id"] = step_status, ticket_id
        run["current_step"] = max(r["step_order"] for r, s in zip(rows, steps) if s[1] is not None)

    def test_assinaturas_iguais_ao_contrato_e_sem_metodo_extra(self):
        contract = repo_group_runs.RepoGroupRuns
        public = set(n for n in dir(contract) if not n.startswith("_"))
        for cls in (type(self.obter_repo("group_runs")), oracle_group_runs.RepoGroupRunsOracle):
            for name in public:
                self.assertEqual(list(inspect.signature(getattr(cls, name)).parameters),
                                 list(inspect.signature(getattr(contract, name)).parameters),
                                 (cls, name))
        fake = self.obter_repo("group_runs")
        extras = set(n for n in dir(fake) if not n.startswith("_") and callable(getattr(fake, n)))
        self.assertEqual(extras - public, set())

    def test_falha_no_ticket_nao_deixa_execucao(self):
        login = self.user("f1")
        group = self.new_group("RF")
        runs = self.obter_repo("group_runs")
        with mock.patch.object(runs._tickets, "create", side_effect=RepoViolation("x")):
            with self.assertRaises(RepoViolation):
                runs.create({"group_id": group["id"], "requested_by": login},
                            self.run_steps(("a", "STOP")), actor=login)
        self.assertEqual(len(self.store.group_runs), 0)
        self.assertEqual(len(self.store.group_run_steps), 0)


class TestRepoGroupRunsOracleSql(unittest.TestCase):
    """SQL do RepoGroupRunsOracle com conexão simulada: ordem, travas, binds e auditoria."""

    def _run(self, method, fetchall, *args, **kwargs):
        repo = oracle_repo(oracle_group_runs.RepoGroupRunsOracle)
        context, cursor = fake_connection(fetchall)
        events = []
        cursor.execute.side_effect = lambda sql, binds=None: events.append((sql, binds))
        ids = iter(range(900, 999))
        with mock.patch.object(repo, "write_transaction", return_value=context), \
                mock.patch.object(repo, "read_context", return_value=context), \
                mock.patch.object(oracle_group_runs.db_conn, "next_id",
                                  side_effect=lambda c, s: next(ids)), \
                mock.patch.object(repo._tickets, "_insert_ticket",
                                  side_effect=lambda c, t, actor=None: events.append(
                                      ("ticket", dict(t, actor=actor))) or 77), \
                mock.patch.object(repo._tickets, "_cancel_ticket",
                                  side_effect=lambda c, i, a, ip: events.append(
                                      ("cancel", (i, a, ip))) or "SINALIZADO"), \
                mock.patch.object(oracle_group_runs.base, "write_audit") as audit:
            result = getattr(repo, method)(*args, **kwargs)
        return result, events, audit

    def test_estrutura_sql_11g(self):
        repo = oracle_repo(oracle_group_runs.RepoGroupRunsOracle)
        self.assertIsInstance(repo, repo_group_runs.RepoGroupRuns)
        self.assertTrue(repo._sql["GROUP_LOCK"].endswith("FOR UPDATE WAIT 5"))
        self.assertTrue(repo._sql["RUN_LOCK"].endswith("FOR UPDATE WAIT 5"))
        self.assertIn("(CASE WHEN status = 'RUNNING' THEN group_id END) = :group_id",
                      repo._sql["RUNNING"])
        self.assertNotIn("submitted_params", repo._sql["STEPS"] + repo._sql["GET"])
        with open(oracle_group_runs.__file__, encoding="utf-8") as handle:
            src = handle.read()
        for forbidden in ("FETCH FIRST", "OFFSET", "MERGE", "%s'", "oracledb", "cx_Oracle",
                          ".commit(", ".rollback("):
            self.assertNotIn(forbidden, src)

    def test_disparo_na_ordem_do_contrato(self):
        steps = [{"script_id": 3, "environment": "AMB_A", "submitted_params": SNAPSHOT},
                 {"script_id": 3, "environment": "AMB_B", "on_failure": "CONTINUE",
                  "submitted_params": SNAPSHOT}]
        run_id, events, audit = self._run(
            "create", [[("FECHAMENTO", "Y")]],
            {"group_id": 5, "priority": 1, "requested_by": "op", "source_ip": "10.0.0.1"},
            steps, actor="op", ip="10.0.0.1")
        self.assertEqual(run_id, 900)
        self.assertTrue(events[0][0].endswith("FOR UPDATE WAIT 5"))
        self.assertEqual(events[1][0], "ticket")
        self.assertTrue(events[2][0].startswith("INSERT INTO own.tbsdev_group_runs "))
        self.assertEqual(events[2][1]["step_count"], 2)
        step_binds = [b for sql, b in events[3:]]
        self.assertEqual([(b["step_order"], b["ticket_id"], b["status"], b["on_failure"])
                          for b in step_binds],
                         [(1, 77, "QUEUED", "STOP"), (2, None, "WAITING", "CONTINUE")])
        ticket = events[1][1]
        self.assertEqual((ticket["requested_by"], ticket["priority"], ticket["environment"],
                          ticket["interpreter_path"], ticket["actor"]),
                         ("op", 1, "AMB_A", "/usr/bin/bash", "op"))
        entry = audit.call_args[0]
        self.assertEqual((entry[3]["action"], entry[4], entry[5]),
                         ("GROUP_RUN_CREATE", "tbsss_group_runs", 900))

    def test_retomada_e_cancelamento(self):
        lock = [(5, "FAILED", 2, "op", 3, 3)]
        redo = [(1, 3, "AMB_A", "STOP", SNAPSHOT, 11, "SUCCESS"),
                (2, 3, "AMB_B", "CONTINUE", SNAPSHOT, 12, "FAILED"),
                (3, 3, "AMB_A", "STOP", SNAPSHOT, 13, "SUCCESS")]
        result, events, audit = self._run("resume", [lock, [("FECHAMENTO", "Y")], redo], 8,
                                          actor="ret", ip="10.0.0.2")
        self.assertEqual(result, {"step_order": 2, "ticket_id": 77})
        ticket = [e[1] for e in events if e[0] == "ticket"][0]
        self.assertEqual((ticket["parent_ticket_id"], ticket["environment"], ticket["actor"]),
                         (12, "AMB_B", "ret"))
        updates = [(sql.split(" SET")[0], b) for sql, b in events if sql.startswith("UPDATE")]
        self.assertEqual([u[0] for u in updates],
                         ["UPDATE own.tbsdev_group_run_steps", "UPDATE own.tbsdev_group_run_steps",
                          "UPDATE own.tbsdev_group_runs"])
        self.assertEqual(updates[0][1], {"run_id": 8, "step_order": 2, "actor": "ret"})
        self.assertEqual(updates[1][1]["ticket_id"], 77)
        self.assertIn("status IN ('FAILED', 'CANCELLED')", self._sql_of(events, "group_runs SET"))
        self.assertIn("ticket #12 -> #77", audit.call_args[0][3]["detail"])
        code, events, audit = self._run(
            "request_cancel", [[(5, "RUNNING", 2, "op", 2, 3)], [(12,)],
                               [(8, 5, "RUNNING", 2, "op", None, 2, 3, None, None, None, "op",
                                 None, None, "FECHAMENTO")]], 8, "op", "10.0.0.3")
        self.assertEqual(code, "SINALIZADO")
        self.assertIn(("cancel", (12, "op", "10.0.0.3")), events)
        self.assertEqual(audit.call_args[0][3]["action"], "GROUP_RUN_CANCEL")

    def _sql_of(self, events, marker):
        return [sql for sql, b in events if marker in sql][0]

    def test_lista_visibilidade_em_ou(self):
        repo = oracle_repo(oracle_group_runs.RepoGroupRunsOracle)
        context, cursor = fake_connection([[]])
        with mock.patch.object(repo, "read_context", return_value=context):
            repo.list({"status": ["FAILED", "RUNNING"]}, environment_scope=["B", "A"],
                      requester="op")
            repo.list(environment_scope=[])
        sql, binds = cursor.execute.call_args_list[0][0]
        self.assertIn("(r.requested_by = :requester OR NOT EXISTS (SELECT 1 FROM "
                      "own.tbsdev_group_run_steps s WHERE s.run_id = r.id AND s.environment "
                      "NOT IN (:e0, :e1)))", sql)
        self.assertEqual(binds, {"e0": "A", "e1": "B", "requester": "op", "s0": "FAILED",
                                 "s1": "RUNNING"})
        self.assertIn("1 = 0", cursor.execute.call_args_list[2][0][0])

    def test_indice_da_dg3_tem_o_nome_logico(self):
        from sss.core import sql_ident
        self.assertEqual(sql_ident.logical_object_name("ix_tbsdev_grn_run", "tbsdev_"),
                         repo_group_runs.IX_RUNNING)
        self.assertEqual(sql_ident.logical_object_name("ix_tbsprd_grn_run", "tbsprd_"),
                         repo_group_runs.IX_RUNNING)


class TestTicketsOracleSemCommitAninhado(unittest.TestCase):
    """Os auxiliares do RepoTicketsOracle usados pelos grupos não abrem transação própria."""

    def test_create_e_cancelamento_delegam_aos_auxiliares(self):
        from sss.persistence.oracle import tickets as oracle_tickets
        repo = oracle_repo(oracle_tickets.RepoTicketsOracle)
        context, cursor = fake_connection()
        ticket = {"script_id": 3, "environment": "AMB_A", "requested_by": "op"}
        with mock.patch.object(repo, "write_transaction", return_value=context) as tx, \
                mock.patch.object(repo, "_write_ticket", return_value=5) as write, \
                mock.patch.object(repo, "_cancel_ticket", return_value="CANCELADO") as cancel:
            self.assertEqual(repo.create(ticket), 5)
            self.assertEqual(repo.request_cancel(5, "op", "1.1.1.1"), "CANCELADO")
            self.assertEqual(tx.call_count, 2)
            self.assertEqual(repo._insert_ticket(object(), ticket, actor="op"), 5)
            self.assertEqual(tx.call_count, 2)  # o auxiliar usa a conexão de quem chama
        self.assertEqual(write.call_count, 2)
        cancel.assert_called_once()
        with mock.patch.object(repo, "write_transaction") as tx:
            with self.assertRaises(RepoViolation):
                repo.create({"script_id": 3, "environment": "AMB_A"})  # sem solicitante
            tx.assert_not_called()  # validação antes de abrir a conexão, como antes


if __name__ == "__main__":
    unittest.main()
