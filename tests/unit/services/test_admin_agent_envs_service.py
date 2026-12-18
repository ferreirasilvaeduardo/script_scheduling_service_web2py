# -*- coding: utf-8 -*-
"""Tela Agentes por Ambiente (Etapa 2, Fase 2b): sss.services.admin_agent_envs_service.

Usa o FAKE: RBAC, formato agente*, repetidos, lista vazia, conflito otimista, situação dos agentes
lida de tbsss_agents e auditoria AGENT_ENVS_UPDATE sem dado sensível.
"""
from tests.support import _testenv  # noqa: F401

import copy
import logging
import os
import unittest
from unittest import mock

from sss.core import rbac
from sss.core import security
from sss.persistence import repo_factory
from sss.persistence.repo_errors import RepoConflict, RepoNotFound, RepoViolation
from sss.services import admin_crud
from sss.services import admin_agent_envs_service as svc_mod
from sss.services import audit_service

LOG = logging.getLogger("sss_test_admin_agent_envs")
LOG.addHandler(logging.NullHandler())
LOG.propagate = False


def _ctx(features=("MANAGE_AGENT_ENVS",), is_admin="N", login="admin"):
    return rbac.user_context({
        "user_id": 1, "login": login, "profile_id": 1,
        "active_user": "Y", "active_profile": "Y", "is_admin": is_admin,
        "perm_version": 1, "features": list(features), "environments": [], "scripts": [],
    })


class TestAdminAgentEnvsService(unittest.TestCase):

    def setUp(self) -> None:
        p_iter = mock.patch.object(security, "ITERATIONS", 1000)
        p_iter.start()
        self.addCleanup(p_iter.stop)
        p_env = mock.patch.dict(os.environ, {repo_factory.ENV_DEV_PASSWORD: "senha-dev-teste-123"})
        p_env.start()
        self.addCleanup(p_env.stop)
        repo_factory.configure({"app": {"data_backend": "FAKE"}})
        repo_factory.reset_singletons()
        self.addCleanup(repo_factory.reset_singletons)
        self.addCleanup(repo_factory.configure, None)
        self.repo = repo_factory.get("agent_envs")
        self.store = repo_factory._fake_store
        self.svc = svc_mod.AdminAgentEnvsService(
            self.repo, repo_factory.get("catalog"), repo_factory.get("agents"), LOG)
        self.ctx = _ctx()

    def _audits(self):
        return [a for a in self.store.audit.values() if a["action"] == svc_mod.AUDIT_ACTION]

    def _save(self, env_id, agents=(), new="", version=None, ctx=None):
        if version is None:
            version = self.svc.form(self.ctx, env_id)["version"]
        raw = {"agents": list(agents), "new_agents": new, "version": version}
        return self.svc.save(ctx or self.ctx, "10.0.0.9", env_id, raw)

    # --- RBAC -----------------------------------------------------------------------------------

    def test_sem_funcionalidade_nega_tudo(self) -> None:
        for ctx in (_ctx(features=("MANAGE_ENVIRONMENTS",)), _ctx(features=())):
            with self.subTest(features=ctx.get("features")):
                with self.assertRaises(admin_crud.AccessDenied):
                    self.svc.list(ctx, {}, 1, 20)
                with self.assertRaises(admin_crud.AccessDenied):
                    self.svc.form(ctx, 1)
                with self.assertRaises(admin_crud.AccessDenied):
                    self.svc.save(ctx, "10.0.0.9", 1, {"agents": [], "version": ""})
        self.assertEqual(self.repo.get(1), ["agente-host01"], "negado não grava")

    def test_admin_passa_sem_a_funcionalidade(self) -> None:
        self.assertEqual(self.svc.form(_ctx(features=(), is_admin="Y"), 1)["name"], "PRODUCAO")

    # --- lista e formulário ---------------------------------------------------------------------

    def test_lista_com_situacao_e_agentes_sem_ambiente(self) -> None:
        self.store.agents[9] = {"id": 9, "code": "agente-parado", "status": "STOPPED",
                                "hostname": "h9", "heartbeat_at": None}
        self.repo.save(4, ["agente-nunca"], actor="admin")
        result = self.svc.list(self.ctx, {}, 1, 50)
        by_name = dict((e["name"], e) for e in result["items"])
        prod = by_name["PRODUCAO"]["agents"]
        self.assertEqual([(a["code"], a["status"]["code"]) for a in prod],
                         [("agente-host01", svc_mod.ACTIVE)])
        env4 = [e for e in result["items"] if e["id"] == 4][0]
        self.assertEqual([(a["code"], a["status"]["label"]) for a in env4["agents"]],
                         [("agente-nunca", u"Nunca subiu")])
        self.assertEqual([(a["code"], a["status"]["label"]) for a in result["unlinked"]],
                         [("agente-parado", u"Parado")])
        for env in result["items"]:
            self.assertNotIn("environment_password_enc", env)

    def test_lista_nunca_repassa_o_token_do_ambiente(self) -> None:
        # Defesa em profundidade: mesmo que o repositório devolva o token, a tela não o recebe.
        catalog = repo_factory.get("catalog")
        page = catalog.environments_list(filters={}, page=1, size=20)
        leaked = dict(page, items=[dict(e, environment_password_enc="enc1:X")
                                   for e in page["items"]])
        with mock.patch.object(catalog, "environments_list", return_value=leaked):
            result = self.svc.list(self.ctx, {}, 1, 20)
        self.assertTrue(result["items"])
        self.assertFalse(any("environment_password_enc" in e for e in result["items"]))

    def test_lista_respeita_filtros(self) -> None:
        filters = svc_mod.normalize_filters({"name": "HOMOLOG", "active": "Y", "x": "1"})
        self.assertEqual(filters, {"name": "HOMOLOG", "active": "Y"})
        self.assertEqual(svc_mod.normalize_filters({"name": "a b;", "active": "S"}), {})
        names = [e["name"] for e in self.svc.list(self.ctx, filters, 1, 20)["items"]]
        self.assertEqual(names, ["HOMOLOGACAO"])

    def test_form_com_sugestoes_e_versao(self) -> None:
        data = self.svc.form(self.ctx, 2)
        self.assertEqual(data["name"], "HOMOLOGACAO")
        self.assertEqual([a["code"] for a in data["agents"]], ["agente-host02"])
        self.assertEqual(data["marked"], ["agente-host02"])
        self.assertEqual(data["suggestions"], ["agente-host01"])
        self.assertEqual(data["version"], svc_mod.version(["agente-host02"]))
        self.assertEqual(svc_mod.version(["b", "a"]), svc_mod.version(["a", "b"]))
        self.assertNotEqual(svc_mod.version([]), svc_mod.version(["a"]))

    def test_ambiente_inexistente_ou_id_invalido(self) -> None:
        for env_id in (999, "0", "-1", "abc", "", None, "1 OR 1=1", True):
            with self.subTest(env_id=env_id):
                with self.assertRaises(RepoNotFound):
                    self.svc.form(self.ctx, env_id)
                with self.assertRaises(RepoNotFound):
                    self.svc.save(self.ctx, "10.0.0.9", env_id, {"agents": [], "version": ""})

    # --- gravação -------------------------------------------------------------------------------

    def test_inclui_retira_e_audita_no_ambiente(self) -> None:
        env_before = copy.deepcopy(self.store.environments[1])
        saved, errors = self._save(1, agents=[], new=" agente0002, agente0001;agente0002 ")
        self.assertEqual(errors, {})
        self.assertEqual(saved, {"agents": ["agente0001", "agente0002"], "changed": True})
        self.assertEqual(self.repo.get(1), ["agente0001", "agente0002"])
        audits = self._audits()
        self.assertEqual(len(audits), 1)
        reg = audits[0]
        self.assertEqual((reg["actor"], reg["source_ip"], reg["entity"], reg["entity_id"]),
                         ("admin", "10.0.0.9", "tbsss_environments", 1))
        self.assertEqual(reg["detail"], u"agents: agente-host01 -> agente0001, agente0002")
        self.assertEqual(self.store.environments[1], env_before,
                         "o vínculo não mexe no ambiente nem na versão do formulário de ambientes")

    def test_vazio_permitido_e_auditado_como_nenhum(self) -> None:
        saved, errors = self._save(2, agents=[])
        self.assertEqual(errors, {})
        self.assertEqual(saved["agents"], [])
        self.assertEqual(self.repo.get(2), [])
        self.assertEqual(self._audits()[-1]["detail"], u"agents: agente-host02 -> (nenhum)")

    def test_sem_mudanca_nao_grava_nem_audita(self) -> None:
        saved, errors = self._save(1, agents=["agente-host01"], new="agente-host01")
        self.assertEqual((saved, errors), ({"agents": ["agente-host01"], "changed": False}, {}))
        self.assertEqual(self._audits(), [])

    def test_codigo_invalido_recusado_sem_gravar(self) -> None:
        for code in ("Agente1", "agentex y", "worker01", "agente" + "a" * 25, "agente.1",
                     "AGENTE0001", "agente0001\x00"):
            with self.subTest(code=code):
                saved, errors = self._save(1, agents=["agente-host01"], new=code)
                self.assertIsNone(saved)
                self.assertIn(svc_mod.NEW_FIELD, errors)
                self.assertEqual(self.repo.get(1), ["agente-host01"])
        # Valor de caixa marcada adulterado também é recusado.
        saved, errors = self._save(1, agents=["<script>"])
        self.assertIsNone(saved)
        self.assertIn(svc_mod.NEW_FIELD, errors)
        self.assertEqual(self._audits(), [])

    def test_limite_de_agentes(self) -> None:
        many = " ".join("agente%04d" % i for i in range(svc_mod.MAX_AGENTS + 1))
        saved, errors = self._save(3, new=many)
        self.assertIsNone(saved)
        self.assertEqual(errors, {svc_mod.NEW_FIELD: svc_mod.MSG_TOO_MANY})
        ok = " ".join("agente%04d" % i for i in range(svc_mod.MAX_AGENTS))
        saved, errors = self._save(3, new=ok)
        self.assertEqual(errors, {})
        self.assertEqual(len(saved["agents"]), svc_mod.MAX_AGENTS)

    def test_versao_desatualizada_vira_conflito(self) -> None:
        stale = self.svc.form(self.ctx, 1)["version"]
        self._save(1, agents=["agente-host01"], new="agente0003")
        saved, errors = self._save(1, agents=["agente-host01"], new="agente0004", version=stale)
        self.assertIsNone(saved)
        self.assertEqual(errors, {admin_crud.GENERAL_FIELD: admin_crud.MSG_CONFLICT})
        self.assertEqual(self.repo.get(1), ["agente-host01", "agente0003"])

    def test_conflito_do_repositorio(self) -> None:
        with mock.patch.object(self.repo, "save", side_effect=RepoConflict("x")):
            saved, errors = self._save(1, new="agente0003")
        self.assertIsNone(saved)
        self.assertEqual(errors, {admin_crud.GENERAL_FIELD: admin_crud.MSG_CONFLICT})

    def test_violacao_do_repositorio_vira_erro_geral(self) -> None:
        with mock.patch.object(self.repo, "save",
                               side_effect=RepoViolation("x", constraint="ck_tbsss_aenv_code")):
            saved, errors = self._save(1, new="agente0003")
        self.assertIsNone(saved)
        self.assertEqual(list(errors), [admin_crud.GENERAL_FIELD])

    def test_repositorio_recebe_expected_ator_e_auditoria(self) -> None:
        with mock.patch.object(self.repo, "save", wraps=self.repo.save) as spy:
            self._save(2, agents=["agente-host02"], new="agente0009")
        args, kwargs = spy.call_args
        self.assertEqual(args, (2, ["agente-host02", "agente0009"]))
        self.assertEqual(kwargs["expected"], ["agente-host02"])
        self.assertEqual(kwargs["actor"], "admin")
        self.assertEqual(kwargs["audit"]["action"], "AGENT_ENVS_UPDATE")

    def test_auditoria_sem_dado_sensivel(self) -> None:
        env = self.store.environments[1]
        env["environment_user"] = "usr_app"
        env["environment_password_enc"] = "enc1:TOKEN-NAO-PODE-VAZAR"
        self._save(1, new="agente0005")
        detail = self._audits()[-1]["detail"]
        for secret in ("enc1:", "TOKEN", "usr_app", "password"):
            self.assertNotIn(secret, detail)
        self.assertTrue(detail.startswith(u"agents: "))

    def test_rotulo_de_auditoria(self) -> None:
        self.assertIn(svc_mod.AUDIT_ACTION, audit_service.ACTIONS)
        self.assertEqual(audit_service.action_label(svc_mod.AUDIT_ACTION), u"Agentes do ambiente")

    def test_split_codes(self) -> None:
        self.assertEqual(svc_mod.split_codes(" a, b;c\td  "), ["a", "b", "c", "d"])
        self.assertEqual(svc_mod.split_codes(None), [])


if __name__ == "__main__":
    unittest.main()
