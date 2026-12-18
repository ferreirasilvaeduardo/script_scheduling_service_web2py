# -*- coding: utf-8 -*-
"""Tela Configurações (CR-040, fase C3): sss.services.admin_settings_service.

Usa o FAKE: todos os parâmetros com o padrão do sistema sem cadastro, escopos conhecidos, gravar,
mesmo valor, lista em branco e "Voltar ao padrão", versão otimista, RBAC e auditoria
SETTINGS_UPDATE no formato "<escopo> <chave>: <antes> -> <depois>".
"""
from tests.support import _testenv  # noqa: F401

import logging
import os
import unittest
from unittest import mock

from sss.config import settings_catalog as catalog
from sss.core import rbac
from sss.core import security
from sss.persistence import repo_factory
from sss.persistence.repo_errors import RepoConflict, RepoNotFound, RepoViolation
from sss.services import admin_crud
from sss.services import admin_settings_service as svc_mod
from sss.services import audit_service

LOG = logging.getLogger("sss_test_admin_settings")
LOG.addHandler(logging.NullHandler())
LOG.propagate = False
IP = "10.0.0.9"


def _ctx(features=("MANAGE_SETTINGS",), login="admin"):
    return rbac.user_context({
        "user_id": 1, "login": login, "profile_id": 1,
        "active_user": "Y", "active_profile": "Y", "is_admin": "N",
        "perm_version": 1, "features": list(features), "environments": [], "scripts": [],
    })


class TestAdminSettingsService(unittest.TestCase):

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
        self.repo = repo_factory.get("settings")
        self.store = repo_factory._fake_store
        self.svc = svc_mod.AdminSettingsService(
            self.repo, repo_factory.get("agents"), repo_factory.get("agent_envs"), LOG)
        self.ctx = _ctx()

    def _audits(self):
        return [a for a in self.store.audit.values() if a["action"] == svc_mod.AUDIT_ACTION]

    def _save(self, scope, key, value, version=None, ctx=None):
        if version is None:
            version = self.svc.form(self.ctx, scope, key)["version"]
        return self.svc.save(ctx or self.ctx, IP, scope, key, {"value": value, "version": version})

    def _reset(self, scope, key, version=None):
        if version is None:
            version = self.svc.form(self.ctx, scope, key)["version"]
        return self.svc.reset(self.ctx, IP, scope, key, {"version": version})

    # --- RBAC e entradas ---

    def test_sem_funcionalidade_nega_tudo(self) -> None:
        for ctx in (_ctx(features=("MANAGE_AGENT_ENVS",)), _ctx(features=())):
            with self.subTest(features=ctx.get("features")):
                with self.assertRaises(admin_crud.AccessDenied):
                    self.svc.overview(ctx)
                with self.assertRaises(admin_crud.AccessDenied):
                    self.svc.form(ctx, "GLOBAL", "log_level")
                with self.assertRaises(admin_crud.AccessDenied):
                    self.svc.save(ctx, IP, "GLOBAL", "log_level", {"value": "DEBUG"})
                with self.assertRaises(admin_crud.AccessDenied):
                    self.svc.reset(ctx, IP, "GLOBAL", "log_level", {})
        self.assertEqual(self.repo.list(), [], "negado não grava")

    def test_escopo_ou_chave_invalidos(self) -> None:
        for scope, key in (("global", "log_level"), ("worker1", "log_level"),
                           ("GLOBAL", "max_parallel_jobs"), ("agente0001", "log_level"),
                           ("web0001", "max_parallel_jobs"), ("GLOBAL", "nao_existe"),
                           ("GLOBAL", None)):
            with self.subTest(scope=scope, key=key):
                with self.assertRaises(RepoNotFound):
                    self.svc.form(self.ctx, scope, key)
                with self.assertRaises(RepoNotFound):
                    self.svc.save(self.ctx, IP, scope, key, {"value": "1", "version": ""})
                with self.assertRaises(RepoNotFound):
                    self.svc.reset(self.ctx, IP, scope, key, {"version": ""})

    # --- Lista: todos os parâmetros, com o padrão ---

    def test_sem_cadastro_todos_seguem_o_padrao(self) -> None:
        data = self.svc.overview(self.ctx, "web0001")
        self.assertEqual(data["intro"], svc_mod.INTRO)
        self.assertIn(u"segue o valor padrão do sistema", data["intro"])
        scopes = [g["scope"] for g in data["groups"]]
        self.assertEqual(scopes[0], "GLOBAL")
        self.assertEqual(scopes[-1], "web0001")
        # Agentes conhecidos: os de tbsss_agents e os do vínculo, em ordem.
        agents = sorted(set(a["code"] for a in repo_factory.get("agents").list())
                        | set(r["agent_code"] for r in repo_factory.get("agent_envs").list()))
        self.assertEqual(scopes[1:-1], agents)
        total = sum(len(g["items"]) for g in data["groups"])
        self.assertEqual(total, 19 + 6 * len(agents) + 1)
        for group in data["groups"]:
            self.assertEqual([i["key"] for i in group["items"]], catalog.keys_for(group["scope"]))
            for item in group["items"]:
                self.assertFalse(item["configured"])
                self.assertIsNone(item["value"])
                self.assertEqual(item["effective_text"], item["default_text"])
                self.assertEqual(item["status_text"],
                                 u"Não configurado: segue o padrão do sistema (%s)"
                                 % item["default_text"])
                self.assertTrue(item["label"] and item["range_text"] and item["applies_from"])
        global_items = dict((i["key"], i) for i in data["groups"][0]["items"])
        self.assertEqual(global_items["log_level"]["default_text"], "INFO")
        self.assertEqual(data["groups"][0]["title"], u"Global (todos os processos)")
        self.assertEqual(data["groups"][-1]["title"], u"Nó web web0001")

    def test_escopos_com_linha_aparecem_e_web_invalido_nao(self) -> None:
        self._save("agente0099", "max_parallel_jobs", "3")
        self._save("web0002", "trusted_proxies", "10.0.0.1")
        scopes = [g["scope"] for g in self.svc.overview(self.ctx, "nao-web")["groups"]]
        self.assertIn("agente0099", scopes)
        self.assertEqual(scopes[-1], "web0002")
        self.assertNotIn("nao-web", scopes)
        item = [i for g in self.svc.overview(self.ctx)["groups"] if g["scope"] == "agente0099"
                for i in g["items"] if i["key"] == "max_parallel_jobs"][0]
        self.assertEqual((item["configured"], item["value"], item["effective_text"],
                          item["status_text"], item["changed_by"]),
                         (True, "3", "3", u"Configurado", "admin"))
        self.assertIsNotNone(item["changed_at"])

    def test_formulario_de_agente_sem_linha(self) -> None:
        form = self.svc.form(self.ctx, " agente0123 ", "child_umask")
        self.assertEqual((form["scope"], form["key"], form["default_text"], form["value"]),
                         ("agente0123", "child_umask", "0027", None))
        self.assertEqual(form["title"], u"Agente agente0123")
        self.assertEqual(form["version"], svc_mod.version("agente0123", "child_umask", None))
        self.assertTrue(self.svc.form(self.ctx, "agente0123", "extra_path")["is_list"])
        self.assertEqual(self.svc.form(self.ctx, "GLOBAL", "log_level")["allowed"],
                         ["DEBUG", "INFO", "WARN", "ERROR"])
        # bool vira escolha com o texto canônico (C4); as demais chaves, campo livre.
        self.assertEqual(self.svc.form(self.ctx, "agente0123", "python_isolated")["allowed"],
                         ["true", "false"])
        self.assertEqual(self.svc.form(self.ctx, "agente0123", "child_umask")["allowed"], [])

    def test_escopo_pedido_na_tela(self) -> None:
        """C4: o campo "outro agente ou nó web" acrescenta o grupo, mesmo sem linha."""
        for asked, kind in (("agente0777", catalog.KIND_AGENT), ("web0009", catalog.KIND_WEB)):
            groups = self.svc.overview(self.ctx, "web0001", asked)["groups"]
            group = [g for g in groups if g["scope"] == asked][0]
            self.assertEqual(group["kind"], kind)
            self.assertFalse(any(i["configured"] for i in group["items"]))
        for asked in ("GLOBAL", "Agente1", "outro", "", None):
            scopes = [g["scope"] for g in self.svc.overview(self.ctx, "web0001", asked)["groups"]]
            self.assertEqual(scopes.count("GLOBAL"), 1, asked)
            self.assertNotIn(asked, scopes[1:])
        self.assertTrue(svc_mod.valid_scope("agente0777"))
        for bad in ("GLOBAL", "Agente1", "web 1", "", None, 7):
            self.assertFalse(svc_mod.valid_scope(bad), bad)

    def test_quadro_arquivos_sem_senha(self) -> None:
        from types import SimpleNamespace  # pylint: disable=import-outside-toplevel
        cfg = SimpleNamespace(
            storage=SimpleNamespace(shared_base_dir="/srv/shared", output_base_dir="/srv/out",
                                    log_base_dir="/srv/logs", script_base_dir="/srv/scripts"),
            oracle=SimpleNamespace(user="sss_web", dsn="db:1521/svc", owner="openrisow",
                                   table_prefix="tbsdev_", driver_mode="auto",
                                   password="segredo-nao-mostrar"),
            secrets=SimpleNamespace(secrets_file="/srv/instance/secrets.cfg"),
            web=SimpleNamespace(allowed_origins=("https://a:1", "https://b:2")))
        panel = self.svc.files_panel(self.ctx, cfg)
        self.assertEqual([f["value"] for f in panel["storage"]],
                         ["/srv/shared", "/srv/out", "/srv/logs", "/srv/scripts"])
        self.assertEqual(dict((f["key"], f["value"]) for f in panel["oracle"])["owner"],
                         "openrisow")
        self.assertEqual(panel["allowed_origins"], "https://a:1, https://b:2")
        self.assertTrue(all(a["code"] for a in panel["agents"]))
        text = repr(panel)
        self.assertNotIn("segredo-nao-mostrar", text)
        self.assertNotIn("secrets.cfg", text)
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.files_panel(_ctx(features=()), cfg)

    # --- Gravar, mesmo valor e voltar ao padrão ---

    def test_grava_texto_canonico_e_audita(self) -> None:
        result, errors = self._save("agente0001", "max_parallel_jobs", " 04 ")
        self.assertEqual((result, errors), ({"changed": True, "value": "4"}, {}))
        self.assertEqual(self.repo.list(["agente0001"])[0]["setting_value"], "4")
        audit = self._audits()[-1]
        self.assertEqual((audit["entity"], audit["entity_id"], audit["actor"], audit["source_ip"]),
                         ("tbsss_settings", None, "admin", IP))
        self.assertEqual(audit["detail"], "agente0001 max_parallel_jobs: padrao (8) -> 4")
        result, _ = self._save("agente0001", "max_parallel_jobs", "6")
        self.assertTrue(result["changed"])
        self.assertEqual(self._audits()[-1]["detail"], "agente0001 max_parallel_jobs: 4 -> 6")
        self.assertIn(svc_mod.AUDIT_ACTION, audit_service.ACTIONS)
        self.assertIn(svc_mod.AUDIT_ENTITY, audit_service.ENTITIES)

    def test_mesmo_valor_nao_grava(self) -> None:
        self._save("GLOBAL", "log_level", "DEBUG")
        audits = len(self._audits())
        result, errors = self._save("GLOBAL", "log_level", " DEBUG ")
        self.assertEqual((result["changed"], result["message"], errors),
                         (False, svc_mod.MSG_UNCHANGED, {}))
        self.assertEqual(len(self._audits()), audits)

    def test_valor_igual_ao_padrao_fica_configurado(self) -> None:
        """Gravar o próprio padrão cria a linha; só "Voltar ao padrão" a apaga."""
        result, _ = self._save("GLOBAL", "log_level", "INFO")
        self.assertTrue(result["changed"])
        self.assertEqual(self._audits()[-1]["detail"], "GLOBAL log_level: padrao (INFO) -> INFO")

    def test_voltar_ao_padrao(self) -> None:
        self._save("web0001", "trusted_proxies", "10.0.0.1, 10.0.0.2")
        result, errors = self._reset("web0001", "trusted_proxies")
        self.assertEqual((result, errors), ({"changed": True, "value": None}, {}))
        self.assertEqual(self.repo.list(["web0001"]), [])
        self.assertEqual(self._audits()[-1]["detail"],
                         "web0001 trusted_proxies: 10.0.0.1, 10.0.0.2 -> padrao (vazio)")
        audits = len(self._audits())
        result, _ = self._reset("web0001", "trusted_proxies")
        self.assertEqual((result["changed"], result["message"]),
                         (False, svc_mod.MSG_ALREADY_DEFAULT))
        self.assertEqual(len(self._audits()), audits)

    def test_lista_em_branco_volta_ao_padrao(self) -> None:
        self._save("agente0001", "extra_path", "/opt/bin")
        result, errors = self._save("agente0001", "extra_path", "   ")
        self.assertEqual((result, errors), ({"changed": True, "value": None}, {}))
        self.assertEqual(self.repo.list(["agente0001"]), [])
        self.assertEqual(self._audits()[-1]["detail"],
                         "agente0001 extra_path: /opt/bin -> padrao (vazio)")
        result, _ = self._save("agente0001", "extra_path", "")
        self.assertFalse(result["changed"])

    def test_valor_invalido_mostra_motivo_sem_gravar(self) -> None:
        for key, value, word in (("max_parallel_jobs", "1000", u"máximo"),
                                 ("max_parallel_jobs", "", u"Voltar ao padrão"),
                                 ("env_passthrough", "LD_PRELOAD", u"bloqueada"),
                                 ("connection_map", "a:1", u"origem=destino")):
            with self.subTest(key=key, value=value):
                result, errors = self._save("agente0001", key, value)
                self.assertIsNone(result)
                self.assertEqual(list(errors), [svc_mod.VALUE_FIELD])
                self.assertIn(word, errors[svc_mod.VALUE_FIELD])
                self.assertTrue(errors[svc_mod.VALUE_FIELD][0].isupper())
        self.assertEqual(self.repo.list(), [])
        self.assertEqual(self._audits(), [])

    # --- Versão otimista e erros do repositório ---

    def test_versao_desatualizada_nao_grava(self) -> None:
        old = self.svc.form(self.ctx, "GLOBAL", "login_max_attempts")["version"]
        self._save("GLOBAL", "login_max_attempts", "3")
        for call in (lambda: self._save("GLOBAL", "login_max_attempts", "7", version=old),
                     lambda: self._reset("GLOBAL", "login_max_attempts", version=old),
                     lambda: self._save("GLOBAL", "login_max_attempts", "7", version="")):
            result, errors = call()
            self.assertIsNone(result)
            self.assertEqual(errors, {admin_crud.GENERAL_FIELD: admin_crud.MSG_CONFLICT})
        self.assertEqual(self.repo.list(["GLOBAL"])[0]["setting_value"], "3")

    def test_conflito_e_violacao_do_repositorio(self) -> None:
        version = self.svc.form(self.ctx, "GLOBAL", "log_level")["version"]
        with mock.patch.object(self.repo, "save", side_effect=RepoConflict("x")):
            result, errors = self._save("GLOBAL", "log_level", "DEBUG", version=version)
        self.assertEqual(errors, {admin_crud.GENERAL_FIELD: admin_crud.MSG_CONFLICT})
        with mock.patch.object(self.repo, "save", side_effect=RepoViolation("x", constraint="c")):
            result, errors = self._save("GLOBAL", "log_level", "DEBUG", version=version)
        self.assertIsNone(result)
        self.assertEqual(list(errors), [admin_crud.GENERAL_FIELD])
        self.assertNotEqual(errors[admin_crud.GENERAL_FIELD], admin_crud.MSG_CONFLICT)

    def test_versao_depende_do_escopo_da_chave_e_do_valor(self) -> None:
        versions = set([svc_mod.version("GLOBAL", "log_level", None),
                        svc_mod.version("GLOBAL", "log_level", "INFO"),
                        svc_mod.version("GLOBAL", "log_level", "DEBUG"),
                        svc_mod.version("web0001", "trusted_proxies", None)])
        self.assertEqual(len(versions), 4)


if __name__ == "__main__":
    unittest.main()
