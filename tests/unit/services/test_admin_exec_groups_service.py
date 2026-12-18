# -*- coding: utf-8 -*-
"""Testes de admin_exec_groups_service.py (CR-042 G3) sobre o backend FAKE."""
from tests.support import _testenv  # noqa: F401

import datetime
import json
import logging
import os
import unittest
from unittest import mock

from sss.core import security
from sss.persistence import repo_factory
from sss.persistence.repo_errors import RepoConflict, RepoNotFound
from sss.services import admin_crud
from sss.services import auth_service
from sss.services.admin_crud import GENERAL_FIELD, AccessDenied, OperationDenied
from sss.services.admin_exec_groups_service import AdminExecGroupsService
from sss.services.ticket_service import TicketService

IP = "10.9.8.7"
SESSIONS = {
    "admin": {"user_id": 1, "login": "admin", "profile_id": 1, "perm_version": 1,
              "session_epoch": 0},
    "op.prod": {"user_id": 2, "login": "op.prod", "profile_id": 2, "perm_version": 1,
                "session_epoch": 0},
}
# Seed FAKE: carga_diaria (1) em HOMOLOGACAO e PRODUCAO, com documento_cliente sigiloso;
# validacao_fiscal (6) só em PRODUCAO; backup_extra (5) inativo; cleanup_tmp (3) sem parâmetros.
CARGA, CLEANUP, BACKUP, FISCAL = 1, 3, 5, 6
SECRET = "segredo-do-cliente-123"
NOW = datetime.datetime(2026, 12, 18, 10, 0)
ENTITY = "tbsss_exec_groups"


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
        self.log = logging.getLogger("sss_teste_admin_grupos")
        self.log.addHandler(logging.NullHandler())
        self.log.propagate = False
        auth = auth_service.AuthService(
            repo_factory.get("users"), repo_factory.get("rbac"), self.catalog, self.audit,
            5, 900, self.log)
        self.ctx = dict((login, auth.revalidate(session)) for login, session in SESSIONS.items())
        trigger = TicketService(self.catalog, repo_factory.get("tickets"), self.log)
        self.svc = AdminExecGroupsService(self.groups, self.runs, self.catalog, trigger,
                                          lambda: NOW, self.log)
        self.aud_base = max([a["id"] for a in self.audit.list(page=1, size=1000)["items"]] or [0])

    def audits(self, action=None):
        filters = {"action": action} if action else {}
        return [a for a in self.audit.list(filters=filters, page=1, size=200)["items"]
                if a["entity"] == ENTITY and a["id"] > self.aud_base]

    def new_group(self, name=u"Fechamento"):
        gid, errors = self.svc.save(self.ctx["admin"], IP, None, {"name": name})
        self.assertEqual({}, errors)
        return gid

    def version(self, gid):
        return self.svc.form(self.ctx["admin"], gid)["version"]

    def add_step(self, gid, script_id=CLEANUP, environment="PRODUCAO", on_failure="STOP",
                 answers=None, step_order=None, version=None):
        data = {"version": version or self.version(gid), "script_id": str(script_id),
                "environment": environment, "on_failure": on_failure, "answers": answers or {}}
        return self.svc.save_step(self.ctx["admin"], IP, gid, step_order, data)

    def carga_answers(self, secret=SECRET):
        return {"data_ref": "2026-12-01", "modo_exec": "REAL", "documento_cliente": secret}


class TestAcesso(_Base):

    def test_sem_manage_exec_groups_recusa_tudo(self):
        ctx = self.ctx["op.prod"]
        with self.assertRaises(AccessDenied):
            self.svc.list(ctx, {}, 1, 20)
        with self.assertRaises(AccessDenied):
            self.svc.form(ctx)
        with self.assertRaises(AccessDenied):
            self.svc.save(ctx, IP, None, {"name": u"X"})
        gid = self.new_group()
        with self.assertRaises(AccessDenied):
            self.svc.step_form(ctx, gid)
        with self.assertRaises(AccessDenied):
            self.svc.toggle_active(ctx, IP, gid, self.version(gid))

    def test_grupo_inexistente_e_404(self):
        with self.assertRaises(RepoNotFound):
            self.svc.form(self.ctx["admin"], "999")
        with self.assertRaises(RepoNotFound):
            self.svc.form(self.ctx["admin"], "abc")


class TestCabecalho(_Base):

    def test_inclui_grupo_sem_passos_e_audita(self):
        gid, errors = self.svc.save(self.ctx["admin"], IP, None,
                                    {"name": u"  Fechamento  ", "description": u"Mensal"})
        self.assertEqual({}, errors)
        form = self.svc.form(self.ctx["admin"], gid)
        self.assertEqual((u"Fechamento", u"Mensal", "Y", []),
                         (form["name"], form["description"], form["active"], form["steps"]))
        self.assertIsNone(form["warning"])
        (audit,) = self.audits("CREATE")
        self.assertEqual(gid, int(audit["entity_id"]))
        self.assertEqual(u"name: Fechamento; description: Mensal", audit["detail"])

    def test_validacao_do_cabecalho(self):
        _gid, errors = self.svc.save(self.ctx["admin"], IP, None, {"name": u"  "})
        self.assertEqual(u"Informe o nome do grupo.", errors["name"])
        _gid, errors = self.svc.save(self.ctx["admin"], IP, None,
                                     {"name": u"x" * 61, "description": u"d" * 401})
        self.assertIn("name", errors)
        self.assertIn("description", errors)
        _gid, errors = self.svc.save(self.ctx["admin"], IP, None, {"name": u"a\tb"})
        self.assertEqual(admin_crud.MSG_CONTROL_CHARS, errors["name"])
        self.assertEqual([], self.audits())

    def test_nome_duplicado_vira_erro_no_campo(self):
        self.new_group(u"Fechamento")
        _gid, errors = self.svc.save(self.ctx["admin"], IP, None, {"name": u"Fechamento"})
        self.assertEqual(u"Já existe um grupo com este nome.", errors["name"])

    def test_altera_cabecalho_com_versao_e_conflito(self):
        gid = self.new_group()
        stale = self.version(gid)
        _gid, errors = self.svc.save(self.ctx["admin"], IP, gid,
                                     {"name": u"Fechamento 2", "version": stale})
        self.assertEqual({}, errors)
        (audit,) = self.audits("UPDATE")
        self.assertEqual(u"name: Fechamento -> Fechamento 2", audit["detail"])
        _gid, errors = self.svc.save(self.ctx["admin"], IP, gid,
                                     {"name": u"Outro", "version": stale})
        self.assertEqual({GENERAL_FIELD: admin_crud.MSG_CONFLICT}, errors)
        self.assertEqual(u"Fechamento 2", self.svc.form(self.ctx["admin"], gid)["name"])

    def test_sem_mudanca_nao_audita(self):
        gid = self.new_group()
        _gid, errors = self.svc.save(self.ctx["admin"], IP, gid,
                                     {"name": u"Fechamento", "version": self.version(gid)})
        self.assertEqual({}, errors)
        self.assertEqual([], self.audits("UPDATE"))


class TestPassos(_Base):

    def test_inclui_passo_com_sigilosa_mascarada(self):
        gid = self.new_group()
        _gid, errors = self.add_step(gid, CARGA, "PRODUCAO", "CONTINUE", self.carga_answers())
        self.assertEqual({}, errors)
        step = self.groups.get(gid)["steps"][0]
        self.assertEqual((1, CARGA, "PRODUCAO", "CONTINUE"),
                         (step["step_order"], step["script_id"], step["environment"],
                          step["on_failure"]))
        self.assertEqual(SECRET, json.loads(step["params_json"])["documento_cliente"])
        form = self.svc.form(self.ctx["admin"], gid)
        self.assertNotIn(SECRET, json.dumps(form, default=str))
        self.assertIn(u"documento_cliente=******", form["steps"][0]["params_text"])
        (audit,) = self.audits("UPDATE")
        self.assertTrue(
            audit["detail"].startswith(u"passo 1: incluido (script: carga_diaria (#1)"))
        self.assertIn(u"documento_cliente=******", audit["detail"])
        self.assertNotIn(SECRET, audit["detail"])

    def test_sigilosa_vazia_mantem_valor_e_troca_audita_alterado(self):
        gid = self.new_group()
        self.add_step(gid, CARGA, "PRODUCAO", answers=self.carga_answers())
        answers = dict(self.carga_answers(""), modo_exec="SIMULACAO")
        _gid, errors = self.add_step(gid, CARGA, "PRODUCAO", answers=answers, step_order="1")
        self.assertEqual({}, errors)
        params = json.loads(self.groups.get(gid)["steps"][0]["params_json"])
        self.assertEqual((SECRET, "SIMULACAO"), (params["documento_cliente"], params["modo_exec"]))
        _gid, errors = self.add_step(gid, CARGA, "PRODUCAO",
                                     answers=self.carga_answers("novo-999"), step_order="1")
        self.assertEqual({}, errors)
        detail = self.audits("UPDATE")[0]["detail"]
        self.assertIn(u"documento_cliente=****** (alterado)", detail)
        self.assertNotIn("novo-999", detail)

    def test_trocar_o_script_nao_herda_sigilosa(self):
        gid = self.new_group()
        self.add_step(gid, CARGA, "PRODUCAO", answers=self.carga_answers())
        _gid, errors = self.add_step(gid, CLEANUP, "PRODUCAO", step_order="1")
        self.assertEqual({}, errors)
        self.assertEqual("{}", self.groups.get(gid)["steps"][0]["params_json"])

    def test_validacao_do_passo(self):
        gid = self.new_group()
        _gid, errors = self.add_step(gid, BACKUP, "HOMOLOGACAO")
        self.assertEqual(u"Selecione um script ativo.", errors["script_id"])
        _gid, errors = self.add_step(gid, FISCAL, "HOMOLOGACAO")
        self.assertEqual(u"Selecione um ambiente ativo e homologado para o script.",
                         errors["environment"])
        _gid, errors = self.add_step(gid, CLEANUP, "DESENV")  # homologado, mas inativo
        self.assertIn("environment", errors)
        _gid, errors = self.add_step(gid, CLEANUP, "PRODUCAO", on_failure="SKIP")
        self.assertIn("on_failure", errors)
        _gid, errors = self.add_step(gid, FISCAL, "PRODUCAO", answers={"codigo_filial": "12"})
        self.assertIn("codigo_filial", errors)
        self.assertEqual([], self.groups.get(gid)["steps"])
        self.assertEqual([], self.audits("UPDATE"))

    def test_conflito_de_versao_no_passo(self):
        gid = self.new_group()
        stale = self.version(gid)
        self.add_step(gid)
        _gid, errors = self.add_step(gid, version=stale)
        self.assertEqual({GENERAL_FIELD: admin_crud.MSG_CONFLICT}, errors)
        self.assertEqual(1, len(self.groups.get(gid)["steps"]))

    def test_passo_inexistente_e_404(self):
        gid = self.new_group()
        with self.assertRaises(RepoNotFound):
            self.add_step(gid, step_order="3")

    def test_mover_e_remover_renumeram(self):
        gid = self.new_group()
        self.add_step(gid, CLEANUP, "PRODUCAO")
        self.add_step(gid, CARGA, "HOMOLOGACAO", answers=self.carga_answers())
        self.add_step(gid, FISCAL, "PRODUCAO", answers={"codigo_filial": "0002"})
        self.svc.move_step(self.ctx["admin"], IP, gid, "3", "up", self.version(gid))
        order = [(s["step_order"], s["script_id"]) for s in self.groups.get(gid)["steps"]]
        self.assertEqual([(1, CLEANUP), (2, FISCAL), (3, CARGA)], order)
        self.assertEqual(u"passo 3 movido para 2 (script validacao_fiscal, ambiente PRODUCAO)",
                         self.audits("UPDATE")[0]["detail"])
        with self.assertRaises(OperationDenied):
            self.svc.move_step(self.ctx["admin"], IP, gid, "1", "up", self.version(gid))
        with self.assertRaises(OperationDenied):
            self.svc.move_step(self.ctx["admin"], IP, gid, "3", "down", self.version(gid))
        self.svc.remove_step(self.ctx["admin"], IP, gid, "1", self.version(gid))
        steps = self.groups.get(gid)["steps"]
        self.assertEqual([(1, FISCAL), (2, CARGA)],
                         [(s["step_order"], s["script_id"]) for s in steps])
        self.assertEqual(SECRET, json.loads(steps[1]["params_json"])["documento_cliente"])
        self.assertEqual(u"passo 1 removido (script cleanup_tmp, ambiente PRODUCAO); "
                         u"passos seguintes renumerados", self.audits("UPDATE")[0]["detail"])

    def test_mover_e_remover_com_versao_antiga_conflitam(self):
        gid = self.new_group()
        self.add_step(gid)
        stale = self.version(gid)
        self.add_step(gid, CARGA, "PRODUCAO", answers=self.carga_answers())
        with self.assertRaises(RepoConflict):
            self.svc.move_step(self.ctx["admin"], IP, gid, "2", "up", stale)
        with self.assertRaises(RepoConflict):
            self.svc.remove_step(self.ctx["admin"], IP, gid, "1", stale)
        self.assertEqual(2, len(self.groups.get(gid)["steps"]))


class TestFormularioDoPasso(_Base):

    def test_etapas_do_formulario(self):
        gid = self.new_group()
        data = self.svc.step_form(self.ctx["admin"], gid)
        self.assertEqual("script", data["stage"])
        ids = [s["id"] for s in data["scripts"]]
        self.assertIn(CARGA, ids)
        self.assertNotIn(BACKUP, ids)
        data = self.svc.step_form(self.ctx["admin"], gid, script_id=str(CARGA))
        self.assertEqual("environment", data["stage"])
        self.assertEqual(["HOMOLOGACAO", "PRODUCAO"], [e["name"] for e in data["environments"]])
        data = self.svc.step_form(self.ctx["admin"], gid, script_id=str(FISCAL))
        self.assertEqual(("questionnaire", "PRODUCAO"), (data["stage"], data["environment"]))
        with self.assertRaises(OperationDenied):
            self.svc.step_form(self.ctx["admin"], gid, script_id=str(BACKUP))
        with self.assertRaises(OperationDenied):
            self.svc.step_form(self.ctx["admin"], gid, script_id=str(FISCAL),
                               environment="HOMOLOGACAO")

    def test_edicao_nunca_devolve_sigilosa(self):
        gid = self.new_group()
        self.add_step(gid, CARGA, "PRODUCAO", answers=self.carga_answers())
        data = self.svc.step_form(self.ctx["admin"], gid, step_order="1")
        self.assertEqual(("questionnaire", "PRODUCAO"), (data["stage"], data["environment"]))
        field = [f for f in data["fields"] if f["code"] == "documento_cliente"][0]
        self.assertTrue(field["kept"])
        self.assertIsNone(field["value"])
        self.assertNotIn(SECRET, json.dumps(data, default=str))

    def test_trocar_refaz_a_escolha_na_edicao(self):
        # Botões "Trocar script" e "Trocar ambiente" da tela (G4): sem choose, valem os do passo.
        gid = self.new_group()
        self.add_step(gid, CARGA, "PRODUCAO", answers=self.carga_answers())
        admin = self.ctx["admin"]
        data = self.svc.step_form(admin, gid, step_order="1", choose="script")
        self.assertEqual(("script", 1), (data["stage"], data["step_order"]))
        self.assertIn(CARGA, [s["id"] for s in data["scripts"]])
        data = self.svc.step_form(admin, gid, step_order="1", script_id=str(CARGA),
                                  choose="environment")
        self.assertEqual("environment", data["stage"])
        data = self.svc.step_form(admin, gid, step_order="1", script_id=str(FISCAL),
                                  choose="environment")
        self.assertEqual(("questionnaire", "PRODUCAO"), (data["stage"], data["environment"]),
                         "um ambiente só segue direto ao questionário")


class TestSituacaoELista(_Base):

    def run_group(self, gid):
        step = {"script_id": CLEANUP, "environment": "PRODUCAO", "on_failure": "STOP",
                "submitted_params": '{"params": {}}'}
        return self.runs.create({"group_id": gid, "priority": 2, "requested_by": "admin",
                                 "source_ip": IP}, [step], actor="admin", ip=IP)

    def test_desativa_e_reativa_com_auditoria(self):
        gid = self.new_group()
        result = self.svc.toggle_active(self.ctx["admin"], IP, gid, self.version(gid))
        self.assertEqual(("N", None), (result["group"]["active"], result["warning"]))
        self.svc.toggle_active(self.ctx["admin"], IP, gid, self.version(gid))
        self.assertEqual(u"active: Y -> N", self.audits("DEACTIVATE")[0]["detail"])
        self.assertEqual(u"active: N -> Y", self.audits("ACTIVATE")[0]["detail"])
        with self.assertRaises(RepoConflict):
            self.svc.toggle_active(self.ctx["admin"], IP, gid, "versao-velha")

    def test_aviso_de_execucao_em_andamento(self):
        gid = self.new_group()
        self.add_step(gid)
        run_id = self.run_group(gid)
        expected = (u"Este grupo tem uma execução em andamento (#%d). "
                    u"A mudança vale para a próxima execução." % run_id)
        self.assertEqual(expected, self.svc.form(self.ctx["admin"], gid)["warning"])
        self.assertEqual(expected, self.svc.step_form(self.ctx["admin"], gid)["warning"])
        _gid, errors = self.add_step(gid, CARGA, "PRODUCAO", answers=self.carga_answers())
        self.assertEqual({}, errors)
        result = self.svc.toggle_active(self.ctx["admin"], IP, gid, self.version(gid))
        self.assertEqual(("N", expected), (result["group"]["active"], result["warning"]))

    def test_lista_com_ultima_execucao(self):
        a = self.new_group(u"A")
        b = self.new_group(u"B")
        self.add_step(a)
        run_id = self.run_group(a)
        page = self.svc.list(self.ctx["admin"], {}, 1, 20)
        items = dict((g["id"], g) for g in page["items"])
        self.assertEqual((1, run_id), (items[a]["step_count"], items[a]["last_run"]["id"]))
        self.assertIsNone(items[b]["last_run"])


if __name__ == "__main__":
    unittest.main()
