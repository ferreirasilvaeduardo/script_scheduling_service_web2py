# -*- coding: utf-8 -*-
"""Testes de exec_groups_service.py (CR-042 G5) sobre o backend FAKE."""
from tests.support import _testenv  # noqa: F401

import datetime
import json
import logging
import os
import unittest
from unittest import mock

from sss.core import rbac
from sss.core import security
from sss.persistence import repo_factory
from sss.persistence.repo_errors import RepoNotFound
from sss.services import auth_service
from sss.services.admin_crud import AccessDenied, OperationDenied
from sss.services.admin_exec_groups_service import AdminExecGroupsService
from sss.services.exec_groups_service import ExecGroupsService, step_label
from sss.services.ticket_service import TicketService

IP = "10.9.8.7"
SESSIONS = {
    "admin": {"user_id": 1, "login": "admin", "profile_id": 1, "perm_version": 1,
              "session_epoch": 0},
    "op.prod": {"user_id": 2, "login": "op.prod", "profile_id": 2, "perm_version": 1,
                "session_epoch": 0},
}
# Seed FAKE: carga_diaria (1) em HOMOLOGACAO e PRODUCAO, com documento_cliente sigiloso;
# cleanup_tmp (3) sem parâmetros. OPERADOR roda os scripts 1, 2, 3 e 6 nos ambientes 1 e 2.
CARGA, CLEANUP = 1, 3
SECRET = "segredo-do-cliente-123"
NOW = datetime.datetime(2026, 12, 18, 10, 0)


class _Base(unittest.TestCase):

    def setUp(self):
        patcher = mock.patch.object(security, "ITERATIONS", 1000)
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ,
                              {repo_factory.ENV_DEV_PASSWORD: "senha-dev-de-teste-123"})
        env.start()
        self.addCleanup(env.stop)
        repo_factory.configure({"app": {"data_backend": "FAKE"}})
        repo_factory.reset_singletons()
        self.addCleanup(repo_factory.reset_singletons)
        self.addCleanup(repo_factory.configure, None)

        self.catalog = repo_factory.get("catalog")
        self.audit = repo_factory.get("audit")
        self.groups = repo_factory.get("exec_groups")
        self.runs = repo_factory.get("group_runs")
        self.tickets = repo_factory.get("tickets")
        self.store = repo_factory._fake_store  # pylint: disable=protected-access
        self.log = logging.getLogger("sss_teste_exec_grupos")
        self.log.addHandler(logging.NullHandler())
        self.log.propagate = False
        auth = auth_service.AuthService(
            repo_factory.get("users"), repo_factory.get("rbac"), self.catalog, self.audit,
            5, 900, self.log)
        self.ctx = dict((login, auth.revalidate(session)) for login, session in SESSIONS.items())
        self.trigger = TicketService(self.catalog, self.tickets, self.log,
                                     group_runs=self.runs)
        self.admin_svc = AdminExecGroupsService(self.groups, self.runs, self.catalog,
                                                self.trigger, lambda: NOW, self.log)
        self.svc = ExecGroupsService(self.groups, self.runs, self.catalog, self.tickets, self.log)

    def ctx_with(self, base, features, environments=None):
        """Contexto de teste a partir de outro, com as funcionalidades e ambientes dados."""
        return rbac.user_context({
            "user_id": 9, "login": base, "profile_id": 9, "active_user": "Y",
            "active_profile": "Y", "is_admin": "N", "perm_version": 1, "features": features,
            "environments": environments or [], "scripts": [1, 2, 3, 4, 5, 6]})

    def new_group(self, name=u"Fechamento", steps=((CLEANUP, "PRODUCAO", None),)):
        admin = self.ctx["admin"]
        gid, errors = self.admin_svc.save(admin, IP, None, {"name": name})
        self.assertEqual({}, errors)
        for script_id, environment, answers in steps:
            version = self.admin_svc.form(admin, gid)["version"]
            _gid, errors = self.admin_svc.save_step(admin, IP, gid, None, {
                "version": version, "script_id": str(script_id), "environment": environment,
                "on_failure": "STOP", "answers": answers or {}})
            self.assertEqual({}, errors)
        return gid

    def carga(self):
        return (CARGA, "PRODUCAO", {"data_ref": "2026-12-01", "modo_exec": "REAL",
                                    "documento_cliente": SECRET})

    def set_state(self, run_id, status, steps):
        run = self.store.group_runs[run_id]
        run["status"] = status
        run["finished_at"] = None if status == "RUNNING" else self.store.now()
        rows = sorted((s for s in self.store.group_run_steps.values() if s["run_id"] == run_id),
                      key=lambda s: s["step_order"])
        for row, (step_status, ticket_id) in zip(rows, steps):
            row["status"], row["ticket_id"] = step_status, ticket_id
        run["current_step"] = max(r["step_order"] for r, s in zip(rows, steps)
                                  if s[1] is not None)


class TestAcessoEDisparo(_Base):

    def test_sem_exec_script_nem_view_logs_recusa(self):
        ctx = self.ctx_with("fulano", ["VIEW_AUDIT"])
        for call in (lambda: self.svc.available_groups(ctx),
                     lambda: self.svc.list_runs(ctx, {}, 1, 20),
                     lambda: self.svc.run_form(ctx, 1),
                     lambda: self.svc.run(ctx, IP, 1, "2")):
            with self.assertRaises(AccessDenied):
                call()

    def test_disparo_cria_execucao_com_snapshot_e_sem_sigilosa_na_tela(self):
        gid = self.new_group(steps=(self.carga(), (CLEANUP, "PRODUCAO", None)))
        admin = self.ctx["admin"]
        form = self.svc.run_form(admin, gid)
        self.assertEqual([s["step_order"] for s in form["steps"]], [1, 2])
        self.assertEqual([p for p, _l in form["priorities"]], [1, 2, 3, 4])
        run_id, errors = self.svc.run(admin, IP, gid, "3")
        self.assertEqual({}, errors)
        run = self.runs.get(run_id)
        self.assertEqual((run["status"], run["priority"], run["requested_by"]),
                         ("RUNNING", 3, "admin"))
        ticket = self.tickets.get(run["steps"][0]["ticket_id"])
        snap = json.loads(ticket["submitted_params"])
        self.assertEqual(snap["answers"]["documento_cliente"], SECRET, "o agente precisa dele")
        self.assertEqual((ticket["status"], ticket["priority"], ticket["requested_by"]),
                         ("PENDING", 3, "admin"))
        view = self.svc.view(admin, run_id)
        self.assertNotIn(SECRET, json.dumps(view, default=str))
        self.assertEqual([s["label"] for s in view["steps"]], [u"Esperando", u"Não rodou"])
        self.assertTrue(view["can_cancel"])
        self.assertFalse(view["can_resume"])

    def test_um_em_andamento_por_grupo(self):
        gid = self.new_group()
        run_id, _errors = self.svc.run(self.ctx["admin"], IP, gid, "2")
        self.assertEqual(self.svc.run_form(self.ctx["admin"], gid)["running"], run_id)
        with self.assertRaises(OperationDenied) as raised:
            self.svc.run(self.ctx["admin"], IP, gid, "2")
        self.assertIn(u"já está em andamento (execução #%d)" % run_id, raised.exception.message)

    def test_prioridade(self):
        gid = self.new_group()
        _run, errors = self.svc.run(self.ctx["admin"], IP, gid, "9")
        self.assertIn("priority", errors)
        _run, errors = self.svc.run(self.ctx["op.prod"], IP, gid, "1")
        self.assertEqual(errors["priority"], u"A prioridade 1 é exclusiva de administradores.")
        self.assertEqual(self.runs.running_for_group(gid), None)
        self.assertNotIn(1, [p for p, _l in self.svc.priorities(self.ctx["op.prod"])])

    def test_grupo_inativo_ou_sem_passos(self):
        empty = self.new_group(u"Vazio", steps=())
        with self.assertRaises(OperationDenied) as raised:
            self.svc.run_form(self.ctx["admin"], empty)
        self.assertIn(u"não tem passos", raised.exception.message)
        gid = self.new_group()
        self.admin_svc.toggle_active(self.ctx["admin"], IP, gid,
                                     self.admin_svc.form(self.ctx["admin"], gid)["version"])
        with self.assertRaises(OperationDenied) as raised:
            self.svc.run(self.ctx["admin"], IP, gid, "2")
        self.assertIn(u"desativado", raised.exception.message)
        self.assertEqual(self.svc.available_groups(self.ctx["admin"]), [])
        with self.assertRaises(RepoNotFound):
            self.svc.run_form(self.ctx["admin"], 999)

    def test_passo_negado_recusa_tudo_e_nomeia_o_passo(self):
        gid = self.new_group(steps=((CLEANUP, "PRODUCAO", None), self.carga()))
        ctx = self.ctx_with("fulano", ["EXEC_SCRIPT"], ["PRODUCAO"])
        with mock.patch.object(rbac, "can_execute",
                               side_effect=lambda c, s, e, h: ((False, "NO_SCRIPT")
                                                               if s["id"] == CARGA
                                                               else (True, "OK"))):
            with self.assertRaises(OperationDenied) as raised:
                self.svc.run(ctx, IP, gid, "2")
            self.assertEqual(self.svc.available_groups(ctx), [])
        self.assertIn(u"passo 2", raised.exception.message)
        self.assertIn(u"seu perfil não pode rodar este script", raised.exception.message)
        self.assertIsNone(self.runs.running_for_group(gid))

    def test_resposta_fixa_invalida_recusa_o_disparo(self):
        gid = self.new_group(steps=(self.carga(),))
        step = list(self.store.exec_group_steps.values())[-1]
        step["params_json"] = json.dumps({"modo_exec": "INEXISTENTE"})
        with self.assertRaises(OperationDenied) as raised:
            self.svc.run(self.ctx["admin"], IP, gid, "2")
        self.assertIn(u"passo 1", raised.exception.message)
        self.assertIn(u"Edite o passo no cadastro", raised.exception.message)


class TestEscopoCancelarRetomar(_Base):

    def test_lista_e_detalhe_no_escopo(self):
        gid = self.new_group()
        run_id, _e = self.svc.run(self.ctx["op.prod"], IP, gid, "2")
        mine = self.svc.list_runs(self.ctx["op.prod"], {}, 1, 20)["items"]
        self.assertEqual([r["id"] for r in mine], [run_id])
        stranger = self.ctx_with("fulano", ["EXEC_SCRIPT"], [])
        self.assertEqual(self.svc.list_runs(stranger, {}, 1, 20)["items"], [])
        with self.assertRaises(RepoNotFound):
            self.svc.view(stranger, run_id)
        viewer = self.ctx_with("fulano", ["VIEW_LOGS"], ["PRODUCAO"])
        self.assertEqual(self.svc.view(viewer, run_id)["id"], run_id)
        self.assertFalse(self.svc.view(viewer, run_id)["can_cancel"])
        other_env = self.ctx_with("fulano", ["VIEW_LOGS"], ["HOMOLOGACAO"])
        with self.assertRaises(RepoNotFound):
            self.svc.view(other_env, run_id)
        self.assertEqual(self.svc.list_runs(self.ctx["admin"], {"status": "SUCCESS"}, 1,
                                            20)["items"], [])

    def test_cancelar_o_passo_atual(self):
        gid = self.new_group()
        run_id, _e = self.svc.run(self.ctx["op.prod"], IP, gid, "2")
        viewer = self.ctx_with("fulano", ["VIEW_LOGS"], ["PRODUCAO"])
        with self.assertRaises(AccessDenied):
            self.svc.cancel(viewer, IP, run_id)
        self.assertEqual(self.svc.cancel(self.ctx["op.prod"], IP, run_id), "CANCELADO")
        ticket_id = self.runs.get(run_id)["steps"][0]["ticket_id"]
        self.assertEqual(self.tickets.get(ticket_id)["status"], "CANCELLED")
        self.assertEqual(self.svc.cancel(self.ctx["op.prod"], IP, run_id), "TERMINAL")
        self.set_state(run_id, "CANCELLED", [("CANCELLED", ticket_id)])
        with self.assertRaises(OperationDenied):
            self.svc.cancel(self.ctx["op.prod"], IP, run_id)

    def test_retomar_do_primeiro_passo_sem_sucesso(self):
        gid = self.new_group(steps=((CLEANUP, "PRODUCAO", None), (CLEANUP, "PRODUCAO", None)))
        run_id, _e = self.svc.run(self.ctx["op.prod"], IP, gid, "2")
        first = self.runs.get(run_id)["steps"][0]["ticket_id"]
        with self.assertRaises(OperationDenied):
            self.svc.resume(self.ctx["op.prod"], IP, run_id)
        self.set_state(run_id, "FAILED", [("FAILED", first), ("WAITING", None)])
        view = self.svc.view(self.ctx["op.prod"], run_id)
        self.assertTrue(view["can_resume"])
        result = self.svc.resume(self.ctx["op.prod"], IP, run_id)
        self.assertEqual(result["step_order"], 1)
        run = self.runs.get(run_id)
        self.assertEqual(run["status"], "RUNNING")
        self.assertEqual(self.tickets.get(result["ticket_id"])["parent_ticket_id"], first)
        detail = self.trigger.detail(self.ctx["op.prod"], result["ticket_id"])
        self.assertEqual((detail["group_step"]["run_id"], detail["group_step"]["step_order"]),
                         (run_id, 1))
        self.assertIsNone(self.trigger.detail(self.ctx["op.prod"], first)["group_step"])

    def test_retomada_recusada(self):
        gid = self.new_group()
        run_id, _e = self.svc.run(self.ctx["admin"], IP, gid, "1")
        first = self.runs.get(run_id)["steps"][0]["ticket_id"]
        self.set_state(run_id, "FAILED", [("FAILED", first)])
        with self.assertRaises(OperationDenied) as raised:
            self.svc.resume(self.ctx["op.prod"], IP, run_id)
        self.assertIn(u"prioridade 1", raised.exception.message)
        self.assertFalse(self.svc.view(self.ctx["admin"], run_id)["can_cancel"])
        self.admin_svc.toggle_active(self.ctx["admin"], IP, gid,
                                     self.admin_svc.form(self.ctx["admin"], gid)["version"])
        self.assertFalse(self.svc.view(self.ctx["admin"], run_id)["can_resume"])
        with self.assertRaises(OperationDenied):
            self.svc.resume(self.ctx["admin"], IP, run_id)
        consulta = self.ctx_with("fulano", ["VIEW_LOGS"], ["PRODUCAO"])
        with self.assertRaises(AccessDenied):
            self.svc.resume(consulta, IP, run_id)

    def test_rotulo_do_passo(self):
        self.assertEqual(step_label({"status": "WAITING", "ticket_id": 7}),
                         u"Não rodou (antes: ticket #7)")
        self.assertEqual(step_label({"status": "QUEUED", "ticket_status": "RUNNING"}), u"Rodando")
        self.assertEqual(step_label({"status": "FAILED"}), u"Deu erro")


if __name__ == "__main__":
    unittest.main()
