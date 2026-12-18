# -*- coding: utf-8 -*-
"""Avanço das execuções de grupo de ponta a ponta (CR-042 G6; §4 e §6).

O disparo, o cancelamento e a retomada passam pelo serviço real da tela (exec_groups_service)
sobre o FAKE; o avanço roda o scheduler/group_advance real sobre um repositório em memória com a
semântica do repo_oracle/scheduler_group_runs: SKIP LOCKED, UPDATE que exige o estado lido e
ROLLBACK que desfaz a transação da execução. O fim de cada ticket é simulado no store, como faria
o executor.
"""
from tests.support import _testenv  # noqa: F401

import copy
import logging
import unittest
from unittest import mock

from sss.persistence.oracle.scheduler_group_runs import StepChanged, system_actor
from sss.scheduler import group_advance
from tests.unit.persistence.test_scheduler_queue import _Error
from tests.unit.services.test_exec_groups_service import CLEANUP, IP, _Base

AGENT = "agente0009"
ACTOR = "SYSTEM:agente0009"
_TABLES = ("group_runs", "group_run_steps", "tickets", "audit", "seqs")


class _Cfg(object):
    heartbeat_interval_s = 10
    schedule_batch_size = 50


class _MemoryConn(object):
    """Transação em memória: a primeira escrita guarda o estado; ROLLBACK o devolve."""

    def __init__(self, store):
        self.store = store
        self.before = None
        self.commits = 0
        self.rollbacks = 0

    def begin(self):
        if self.before is None:
            self.before = dict((t, copy.deepcopy(getattr(self.store, t))) for t in _TABLES)

    def commit(self):
        self.commits += 1
        self.before = None

    def rollback(self):
        self.rollbacks += 1
        if self.before is not None:
            for name, value in self.before.items():
                current = getattr(self.store, name)
                current.clear()
                current.update(value)
            self.before = None


class _MemoryRepo(object):
    """Mesmo contrato do RepoSchedulerGroupRuns, sobre o store do FAKE."""

    def __init__(self, store):
        self.store = store
        self.locked = set()
        self.fail_on = {}

    def _maybe_fail(self, name, run_id):
        exc = self.fail_on.get((name, run_id))
        if exc is not None:
            raise exc

    def _steps(self, run_id):
        return sorted((s for s in self.store.group_run_steps.values() if s["run_id"] == run_id),
                      key=lambda s: s["step_order"])

    def due_runs(self, conn, batch, last_id=0):
        found = []
        for run in sorted(self.store.group_runs.values(), key=lambda r: r["id"]):
            if run["status"] != "RUNNING" or run["id"] <= last_id:
                continue
            step = [s for s in self._steps(run["id"]) if s["step_order"] == run["current_step"]]
            ticket = self.store.tickets.get(step[0]["ticket_id"]) if step else None
            if step[0]["status"] == "QUEUED" and ticket and ticket["status"] in (
                    "SUCCESS", "FAILED", "CANCELLED"):
                found.append(run["id"])
        return found[:batch]

    def lock_run(self, conn, run_id):
        if run_id in self.locked or run_id not in self.store.group_runs:
            return None
        return dict((k, self.store.group_runs[run_id][k]) for k in (
            "id", "group_id", "status", "priority", "requested_by", "current_step", "step_count"))

    def load_steps(self, conn, run_id):
        self._maybe_fail("load_steps", run_id)
        rows = []
        for step in self._steps(run_id):
            item = dict((k, step[k]) for k in ("step_order", "script_id", "environment",
                                               "on_failure", "submitted_params", "ticket_id",
                                               "status"))
            ticket = self.store.tickets.get(step["ticket_id"]) if step["ticket_id"] else None
            item["ticket_status"] = ticket["status"] if ticket else None
            rows.append(item)
        return rows

    def group_name(self, conn, group_id):
        return self.store.exec_groups[group_id]["name"]

    def _step_row(self, run_id, order):
        return [s for s in self._steps(run_id) if s["step_order"] == order][0]

    def finish_step(self, conn, run_id, step_order, status, agent_id):
        conn.begin()
        row = self._step_row(run_id, step_order)
        if row["status"] != "QUEUED":
            raise StepChanged("passo")
        row.update(status=status, updated_at=self.store.now(), updated_by=system_actor(agent_id))

    def queue_next(self, conn, run, step, agent_id):
        conn.begin()
        self._maybe_fail("queue_next", run["id"])
        actor = system_actor(agent_id)
        template = next(iter(self.store.tickets.values()))
        tid = self.store.next_id("tbsss_tickets")
        ticket = dict((k, None) for k in template)
        ticket.update(id=tid, script_id=step["script_id"], environment=step["environment"],
                      requested_by=run["requested_by"], status="PENDING",
                      priority=run["priority"], cancel_requested="N",
                      parent_ticket_id=step["ticket_id"],
                      submitted_params=step["submitted_params"], scheduled_at=self.store.now(),
                      created_at=self.store.now(), created_by=actor)
        self.store.tickets[tid] = ticket
        row = self._step_row(run["id"], step["step_order"])
        if row["status"] != "WAITING":
            raise StepChanged("passo seguinte")
        row.update(ticket_id=tid, status="QUEUED", updated_at=self.store.now(), updated_by=actor)
        run_row = self.store.group_runs[run["id"]]
        if run_row["status"] != "RUNNING" or run_row["current_step"] != run["current_step"]:
            raise StepChanged("execucao")
        run_row.update(current_step=step["step_order"], updated_at=self.store.now(),
                       updated_by=actor)
        return tid

    def finish_run(self, conn, run_id, status, agent_id, detail):
        conn.begin()
        row = self.store.group_runs[run_id]
        if row["status"] != "RUNNING":
            raise StepChanged("execucao")
        actor = system_actor(agent_id)
        row.update(status=status, finished_at=self.store.now(), updated_at=self.store.now(),
                   updated_by=actor)
        self.store.register_internal_audit(actor, None, "GROUP_RUN_FINISH", "tbsss_group_runs",
                                           run_id, detail)


class _AdvanceBase(_Base):

    def setUp(self):
        super(_AdvanceBase, self).setUp()
        self.repo = _MemoryRepo(self.store)
        self.conn = _MemoryConn(self.store)
        self.monotonic = [0.0]
        self.cfg = _Cfg()
        self.advance = group_advance.GroupAdvance(self.repo, AGENT, self.cfg,
                                                  lambda: self.monotonic[0])

    def group(self, *on_failures, **kw):
        """Grupo com um passo cleanup_tmp em PRODUCAO por regra de falha dada."""
        gid = self.new_group(name=kw.get("name", u"Fechamento"),
                             steps=[(CLEANUP, "PRODUCAO", None)] * len(on_failures))
        rows = sorted((s for s in self.store.exec_group_steps.values() if s["group_id"] == gid),
                      key=lambda s: s["step_order"])
        for row, rule in zip(rows, on_failures):
            row["on_failure"] = rule
        return gid

    def dispatch(self, gid, priority="2"):
        run_id, errors = self.svc.run(self.ctx["admin"], IP, gid, priority)
        self.assertEqual({}, errors)
        return run_id

    def steps(self, run_id):
        return sorted((s for s in self.store.group_run_steps.values() if s["run_id"] == run_id),
                      key=lambda s: s["step_order"])

    def current_ticket(self, run_id):
        run = self.store.group_runs[run_id]
        return self.steps(run_id)[run["current_step"] - 1]["ticket_id"]

    def end_ticket(self, run_id, status):
        """Simula o fim do ticket do passo atual, como faria o executor."""
        ticket = self.store.tickets[self.current_ticket(run_id)]
        ticket.update(status=status, finished_at=self.store.now())
        return ticket["id"]

    def cycle(self, keep_going=None):
        with self.assertLogs("sss_scheduler", "INFO") as logs:
            logging.getLogger("sss_scheduler").info("ciclo")
            stats = self.advance.run(self.conn, keep_going=keep_going)
        self.last_logs = logs.output
        return stats

    def finish_audits(self, run_id):
        return [a for a in self.store.audit.values()
                if a["action"] == "GROUP_RUN_FINISH" and a["entity_id"] == run_id]


class TestCaminhoFeliz(_AdvanceBase):

    def test_tres_passos_ate_success(self):
        gid = self.group("STOP", "STOP", "STOP")
        run_id = self.dispatch(gid, priority="3")
        first = self.current_ticket(run_id)
        audits = len(self.store.audit)
        self.assertEqual(self.cycle()["execucoes"], 0, "ticket do passo 1 ainda PENDING")

        self.end_ticket(run_id, "SUCCESS")
        stats = self.cycle()
        self.assertEqual((stats["execucoes"], stats["avancos"]), (1, 1))
        run = self.store.group_runs[run_id]
        self.assertEqual((run["status"], run["current_step"]), ("RUNNING", 2))
        s1, s2, s3 = self.steps(run_id)
        self.assertEqual((s1["status"], s1["ticket_id"]), ("SUCCESS", first))
        self.assertEqual((s2["status"], s3["status"]), ("QUEUED", "WAITING"))
        ticket = self.store.tickets[s2["ticket_id"]]
        self.assertEqual((ticket["status"], ticket["requested_by"], ticket["priority"]),
                         ("PENDING", "admin", 3))
        self.assertEqual((ticket["created_by"], ticket["parent_ticket_id"], ticket["source_ip"]),
                         (ACTOR, None, None))
        self.assertEqual(ticket["submitted_params"], s2["submitted_params"], "snapshot do passo")
        self.assertEqual(len(self.store.audit), audits, "ticket do avanco sem auditoria")
        self.assertTrue(any("passo 1 de 3 SUCCESS; passo 2 com o ticket %d" % ticket["id"] in x
                            for x in self.last_logs))
        # O detalhe do ticket mostra o passo (G5) e o acompanhamento, o estado do ticket.
        self.assertEqual(self.runs.by_ticket(ticket["id"])["step_order"], 2)
        self.assertEqual(self.runs.get(run_id)["steps"][1]["ticket_status"], "PENDING")

        self.end_ticket(run_id, "SUCCESS")
        self.cycle()
        self.end_ticket(run_id, "SUCCESS")
        self.assertEqual(self.cycle()["encerradas"], 1)
        run = self.store.group_runs[run_id]
        self.assertEqual(run["status"], "SUCCESS")
        self.assertIsNotNone(run["finished_at"])
        self.assertEqual(run["updated_by"], ACTOR)
        self.assertEqual([s["status"] for s in self.steps(run_id)], ["SUCCESS"] * 3)
        (audit,) = self.finish_audits(run_id)
        self.assertEqual(audit["actor"], ACTOR)
        expected = u"grupo Fechamento execucao #%d: passo 3 de 3 SUCCESS -> SUCCESS" % run_id
        self.assertEqual(audit["detail"], expected)
        self.assertIsNone(self.runs.running_for_group(gid), "grupo livre para novo disparo")
        self.dispatch(gid)

    def test_idempotente(self):
        run_id = self.dispatch(self.group("STOP", "STOP"))
        self.end_ticket(run_id, "SUCCESS")
        self.cycle()
        before = copy.deepcopy((self.store.group_runs, self.store.group_run_steps,
                                self.store.tickets))
        self.assertEqual(self.cycle()["execucoes"], 0)
        # Mesmo chamado de novo por fora da varredura, nada muda (passo já não está QUEUED com
        # ticket terminal; execução encerrada).
        self.assertEqual(self.advance.process(self.conn, run_id), "NOTHING")
        self.assertEqual(before, (self.store.group_runs, self.store.group_run_steps,
                                  self.store.tickets))
        self.end_ticket(run_id, "SUCCESS")
        self.cycle()
        self.assertEqual(self.advance.process(self.conn, run_id), "NOTHING")
        self.assertEqual(len(self.finish_audits(run_id)), 1)


class TestFalhaECancelamento(_AdvanceBase):

    def test_stop_encerra_failed_e_passos_seguintes_nao_rodam(self):
        run_id = self.dispatch(self.group("STOP", "STOP", "STOP"))
        self.end_ticket(run_id, "FAILED")
        tickets = len(self.store.tickets)
        self.cycle()
        run = self.store.group_runs[run_id]
        self.assertEqual((run["status"], run["current_step"]), ("FAILED", 1))
        self.assertEqual([s["status"] for s in self.steps(run_id)],
                         ["FAILED", "WAITING", "WAITING"])
        self.assertEqual(len(self.store.tickets), tickets, "sem ticket do passo 2")
        self.assertIn("passo 1 de 3 FAILED -> FAILED", self.finish_audits(run_id)[0]["detail"])

    def test_continue_segue_e_termina_failed(self):
        run_id = self.dispatch(self.group("CONTINUE", "STOP"))
        self.end_ticket(run_id, "FAILED")
        self.assertEqual(self.cycle()["avancos"], 1)
        self.assertEqual(self.store.group_runs[run_id]["current_step"], 2)
        self.end_ticket(run_id, "SUCCESS")
        self.cycle()
        self.assertEqual(self.store.group_runs[run_id]["status"], "FAILED")
        self.assertEqual([s["status"] for s in self.steps(run_id)], ["FAILED", "SUCCESS"])
        self.assertIn("passo 2 de 2 SUCCESS -> FAILED", self.finish_audits(run_id)[0]["detail"])

    def test_cancelar_pela_tela_encerra_cancelled_mesmo_com_continue(self):
        run_id = self.dispatch(self.group("CONTINUE", "STOP"))
        self.assertEqual(self.svc.cancel(self.ctx["admin"], IP, run_id), "CANCELADO")
        self.assertEqual(self.store.group_runs[run_id]["status"], "RUNNING",
                         "a execucao so vira CANCELLED no avanco")
        self.cycle()
        run = self.store.group_runs[run_id]
        self.assertEqual(run["status"], "CANCELLED")
        self.assertEqual([s["status"] for s in self.steps(run_id)], ["CANCELLED", "WAITING"])
        self.assertIn("CANCELLED -> CANCELLED", self.finish_audits(run_id)[0]["detail"])

    def test_retomada_aponta_o_ticket_anterior_d_g10(self):
        run_id = self.dispatch(self.group("STOP", "STOP", "STOP"))
        self.end_ticket(run_id, "SUCCESS")
        self.cycle()
        old_second = self.end_ticket(run_id, "FAILED")
        self.cycle()
        self.assertEqual(self.store.group_runs[run_id]["status"], "FAILED")
        # Uma execução antiga do passo 3 (de antes de uma retomada anterior) não existe aqui; o
        # passo 3 nunca rodou e entra sem parent.
        result = self.svc.resume(self.ctx["admin"], IP, run_id)
        self.assertEqual(result["step_order"], 2)
        redo = self.current_ticket(run_id)
        self.assertEqual(self.store.tickets[redo]["parent_ticket_id"], old_second)
        self.end_ticket(run_id, "SUCCESS")
        self.cycle()
        third = self.store.tickets[self.current_ticket(run_id)]
        self.assertIsNone(third["parent_ticket_id"])
        self.end_ticket(run_id, "SUCCESS")
        self.cycle()
        self.assertEqual(self.store.group_runs[run_id]["status"], "SUCCESS")
        self.assertEqual(len(self.finish_audits(run_id)), 2, "um encerramento por rodada")

    def test_retomada_de_execucao_que_ja_passou_dos_passos_guarda_parent(self):
        run_id = self.dispatch(self.group("CONTINUE", "STOP"))
        old_first = self.end_ticket(run_id, "FAILED")
        self.cycle()
        old_second = self.end_ticket(run_id, "SUCCESS")
        self.cycle()
        self.assertEqual(self.store.group_runs[run_id]["status"], "FAILED")
        self.svc.resume(self.ctx["admin"], IP, run_id)
        self.assertEqual(self.store.tickets[self.current_ticket(run_id)]["parent_ticket_id"],
                         old_first)
        self.end_ticket(run_id, "SUCCESS")
        self.cycle()
        self.assertEqual(self.store.tickets[self.current_ticket(run_id)]["parent_ticket_id"],
                         old_second, "passo seguinte aponta o ticket anterior dele (D-G10)")


class TestIsolamento(_AdvanceBase):

    def _two(self):
        first = self.dispatch(self.group("STOP", "STOP", name=u"Grupo A"))
        second = self.dispatch(self.group("STOP", "STOP", name=u"Grupo B"))
        self.end_ticket(first, "SUCCESS")
        self.end_ticket(second, "SUCCESS")
        return first, second

    def test_erro_numa_execucao_desfaz_so_ela(self):
        first, second = self._two()
        before_first = copy.deepcopy([self.store.group_runs[first]] + self.steps(first))
        tickets = len(self.store.tickets)
        self.repo.fail_on[("queue_next", first)] = RuntimeError("defeito")
        with self.assertLogs("sss_scheduler", "ERROR") as logs:
            stats = self.advance.run(self.conn)
        self.assertEqual((stats["erros"], stats["avancos"]), (1, 1))
        self.assertTrue(any("execucao de grupo %d: erro no avanco (RuntimeError)" % first in x
                            for x in logs.output))
        self.assertEqual(before_first, [self.store.group_runs[first]] + self.steps(first),
                         "passo 1 copiado e desfeito pelo ROLLBACK")
        self.assertEqual(len(self.store.tickets), tickets + 1, "so o ticket da outra execucao")
        self.assertEqual(self.store.group_runs[second]["current_step"], 2)
        del self.repo.fail_on[("queue_next", first)]
        self.assertEqual(self.cycle()["avancos"], 1, "volta no ciclo seguinte")
        self.assertEqual(self.store.group_runs[first]["current_step"], 2)

    def test_erro_de_banco_sem_traceback_e_rede_interrompe(self):
        first, second = self._two()
        self.repo.fail_on[("load_steps", first)] = _Error("ORA-00060: deadlock detected")
        with self.assertLogs("sss_scheduler", "ERROR") as logs:
            self.assertEqual(self.advance.run(self.conn)["erros"], 1)
        self.assertNotIn("Traceback", "\n".join(logs.output))
        self.repo.fail_on[("load_steps", first)] = _Error("DPY-4011: the database or network "
                                                          "closed the connection")
        with mock.patch.object(group_advance._db, "is_network_error", return_value=True), \
                self.assertLogs("sss_scheduler", "ERROR"), self.assertRaises(_Error):
            self.advance.run(self.conn)
        self.assertEqual(self.store.group_runs[first]["current_step"], 1)

    def test_outro_agente_com_a_execucao(self):
        first, second = self._two()
        self.repo.locked.add(first)
        stats = self.cycle()
        self.assertEqual((stats["puladas"], stats["avancos"]), (1, 1))
        self.assertEqual(self.store.group_runs[first]["current_step"], 1)
        self.assertEqual(self.steps(first)[0]["status"], "QUEUED")

    def test_lotes_parada_e_orcamento(self):
        runs = [self.dispatch(self.group("STOP", "STOP", name=u"G%d" % n)) for n in range(3)]
        for run_id in runs:
            self.end_ticket(run_id, "SUCCESS")
        self.cycle(keep_going=lambda: False)
        self.assertEqual([self.store.group_runs[r]["current_step"] for r in runs], [1, 1, 1],
                         "parada ou fence antes da primeira execucao")
        calls = []

        def tick():
            calls.append(1)
            self.monotonic[0] += 2.0  # orçamento de 5 s (heartbeat_interval_s / 2)
            return True
        self.cycle(keep_going=tick)
        self.assertEqual([self.store.group_runs[r]["current_step"] for r in runs], [2, 2, 1])
        self.cfg.schedule_batch_size = 1
        self.assertEqual(self.cycle()["avancos"], 1, "paginas de 1 ate o fim")
        self.assertEqual([self.store.group_runs[r]["current_step"] for r in runs], [2, 2, 2])


if __name__ == "__main__":
    unittest.main()
