# -*- coding: utf-8 -*-
"""Testes de admin_environments_service.py e admin_crud.py (F4.1) sobre o backend FAKE."""
from tests.support import _testenv  # noqa: F401

import logging
import datetime
import os
import unittest
from unittest import mock

from sss.services import admin_environments_service as svc_mod
from sss.services import admin_crud
from sss.services import auth_service
from sss.core import masking
from sss.persistence import repo_factory
from sss.core import security
from sss.services.admin_environments_service import AdminEnvironmentsService
from sss.services.admin_crud import GENERAL_FIELD, AccessDenied
from sss.persistence.repo_errors import RepoConflict, RepoNotFound

IP = "10.9.8.7"
SESSIONS = {
    "admin": {"user_id": 1, "login": "admin", "profile_id": 1, "perm_version": 1, "session_epoch": 0},
    "op.prod": {"user_id": 2, "login": "op.prod", "profile_id": 2, "perm_version": 1, "session_epoch": 0},
}
# Seed FAKE: PRODUCAO (id 1) com os agendamentos 1 e 3 ativos e o 5 inativo; HOMOLOGACAO (id 2).
AMB_PRODUCAO, AMB_HOMOLOGACAO = 1, 2
ARROW = u" -> "


class _Base(unittest.TestCase):

    def setUp(self):
        patcher = mock.patch.object(security, "ITERATIONS", 1000)
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ, {repo_factory.ENV_DEV_PASSWORD: "senha-dev-de-teste-123"})
        env.start()
        self.addCleanup(env.stop)
        repo_factory.configure({"app": {"data_backend": "FAKE"}})
        repo_factory.reset_singletons()
        self.addCleanup(repo_factory.reset_singletons)
        self.addCleanup(repo_factory.configure, None)

        self.catalog = repo_factory.get("catalog")
        self.audit = repo_factory.get("audit")
        self.log = logging.getLogger("sss_teste_admin_amb")
        self.log.addHandler(logging.NullHandler())
        self.log.propagate = False
        auth = auth_service.AuthService(
            repo_factory.get("users"), repo_factory.get("rbac"), self.catalog, self.audit,
            5, 900, self.log)
        self.ctx = dict((login, auth.revalidate(session)) for login, session in SESSIONS.items())
        self.svc = AdminEnvironmentsService(self.catalog, repo_factory.get("schedules"), self.log)
        # O seed ja tem auditorias de environments: so contam as gravadas pelo teste.
        self.aud_base = max([a["id"] for a in self.audit.list(page=1, size=1000)["items"]] or [0])

    def _audits(self, action):
        return [a for a in self.audit.list(filters={"action": action}, page=1, size=100)["items"]
                if a["entity"] == "tbsss_environments" and a["id"] > self.aud_base]

    def _insert(self, name="QA_01", description="Ambiente de QA", connection="db-qa.local:1521/svc"):
        return self.svc.save(self.ctx["admin"], IP, None,
                               {"name": name, "description": description, "connection": connection})


class TestInsert(_Base):

    def test_identificador_com_espacos_e_descricao_com_controle_recusados(self):
        # CR-003 C2 (README §10): identificador nao recebe strip; texto livre recusa controle.
        _id, errors = self._insert(name=" QA_02 ")
        self.assertEqual(errors, {"name": admin_crud.MSG_SPACES})
        _id, errors = self._insert(name="QA_02", description="linha 1\nlinha 2")
        self.assertEqual(errors, {"description": admin_crud.MSG_CONTROL_CHARS})

    def test_auditoria_de_inclusao_omite_campos_vazios(self):
        # CR-003 P6 (README §4.4): so os campos preenchidos.
        _id, errors = self._insert(name="QA_03", description="", connection="")
        self.assertEqual(errors, {})
        # is_production e caixa de marcar: sempre tem valor e entra no detalhe (CR-017), como is_admin.
        self.assertEqual(self._audits("CREATE")[0]["detail"], "name: QA_03; is_production: N")

    def test_inclusao_com_auditoria(self):
        aid, errors = self._insert()
        self.assertEqual(errors, {})
        env = self.catalog.environments_get(aid)
        self.assertEqual((env["name"], env["description"], env["connection"], env["active"]),
                         ("QA_01", "Ambiente de QA", "db-qa.local:1521/svc", "Y"))
        aud = self._audits("CREATE")
        self.assertEqual(len(aud), 1)
        self.assertEqual((aud[0]["actor"], aud[0]["source_ip"], aud[0]["entity_id"]), ("admin", IP, aid))
        self.assertIn("name: QA_01", aud[0]["detail"])
        self.assertIn("connection: db-qa.local:1521/svc", aud[0]["detail"])

    def test_inclusao_com_alias_tns_e_campos_opcionais_vazios(self):
        aid, errors = self._insert(name="TNS_X", description="  ", connection="PRODDB_ALIAS")
        self.assertEqual(errors, {})
        self.assertEqual(self.catalog.environments_get(aid)["connection"], "PRODDB_ALIAS")
        aid2, errors2 = self._insert(name="SEM_DSN", description="", connection="")
        self.assertEqual(errors2, {})
        self.assertIsNone(self.catalog.environments_get(aid2)["connection"])

    def test_nome_duplicado(self):
        aid, errors = self._insert(name="PRODUCAO")
        self.assertIsNone(aid)
        self.assertEqual(errors, {"name": svc_mod.MSG_NAME_DUPLICATE})
        self.assertEqual(self._audits("CREATE"), [])

    def test_nome_interno_reservado(self):
        # CR-009: 'internal' e a pasta de log sem ambiente (logs da aplicacao).
        aid, errors = self._insert(name="INTERNAL")
        self.assertIsNone(aid)
        self.assertEqual(errors, {"name": svc_mod.MSG_NAME_RESERVED})
        self.assertEqual(self._audits("CREATE"), [])
        aid, errors = self._insert(name="INTERNAL_2")
        self.assertEqual(errors, {})
        self.assertIsNotNone(aid)

    def test_nome_invalido(self):
        for name in ("producao", "PROD-1", "PROD 1", "A" * 31, u"PRODUÇÃO"):
            aid, errors = self._insert(name=name)
            self.assertIsNone(aid, name)
            self.assertEqual(errors, {"name": svc_mod.MSG_NAME_INVALID}, name)
        aid, errors = self._insert(name="")
        self.assertEqual(errors, {"name": svc_mod.MSG_NAME_REQUIRED})
        self.assertEqual(self.catalog.environments_list(page=1, size=100)["total"], 8)

    def test_dsn_com_credencial_rejeitado(self):
        for dsn in ("usuario/senha@host", "app/s3cr3t@db01:1521/svc", "@db"):
            aid, errors = self._insert(connection=dsn)
            self.assertIsNone(aid)
            self.assertEqual(errors, {"connection": svc_mod.MSG_CONNECTION_CREDENTIAL})
        self.assertEqual(self._audits("CREATE"), [])

    def test_dsn_e_descricao_invalidos(self):
        _aid, errors = self._insert(connection="host:porta/svc")
        self.assertEqual(errors, {"connection": svc_mod.MSG_CONNECTION_INVALID})
        _aid, errors = self._insert(connection="a" * 251)
        self.assertEqual(errors, {"connection": svc_mod.MSG_CONNECTION_LENGTH})
        _aid, errors = self._insert(description="d" * 101)
        self.assertEqual(errors, {"description": svc_mod.MSG_DESCRIPTION_LENGTH})

    def test_validar_conexao(self):
        # CR-018: porta opcional (sem ela, 1521), como os DSNs do seed (ex.: 10.238.55.146/gfprod).
        for ok in (None, "db01.local:1521/svc", "localhost:2424/servico_homolog", "ALIAS_TNS", "a.b-c_d",
                   "10.238.55.146/gfprod", "10.238.45.230/svc_gfprodc6"):
            self.assertIsNone(svc_mod.validate_connection(ok), ok)
        for bad in ("db01:1521", "db01:123456/svc", "db 01:1521/svc", "(DESCRIPTION=(ADDRESS=...))", "db01:/svc",
                    "/svc", "db01/"):
            self.assertEqual(svc_mod.validate_connection(bad), svc_mod.MSG_CONNECTION_INVALID, bad)


    def test_dsn_do_seed_aceito_pela_tela(self):
        # CR-018: um DSN que o seed grava precisa poder ser salvo de volta pela tela (editar o ambiente).
        from sss.persistence import ddl_builder
        for name, _desc, connection, _prod in ddl_builder.DEFAULT_ENVIRONMENTS:
            self.assertIsNone(svc_mod.validate_connection(connection), name)


class TestEdit(_Base):

    def _form(self, aid=AMB_HOMOLOGACAO):
        return self.svc.form(self.ctx["admin"], str(aid))

    def _save(self, form, **changes):
        data = {"name": form["name"], "description": form["description"], "connection": form["connection"],
                 "is_production": form["is_production"], "version": form["version"]}
        data.update(changes)
        return self.svc.save(self.ctx["admin"], IP, str(form["id"]), data)

    def test_alteracao_auditada_campo_antigo_novo(self):
        form = self._form()
        old = form["connection"]
        _id, errors = self._save(form, description="Nova descricao", connection="db-hml2.local:1521/svc")
        self.assertEqual(errors, {})
        env = self.catalog.environments_get(AMB_HOMOLOGACAO)
        self.assertEqual((env["description"], env["connection"]), ("Nova descricao", "db-hml2.local:1521/svc"))
        aud = self._audits("UPDATE")
        self.assertEqual(len(aud), 1)
        self.assertIn(u"connection: %s%sdb-hml2.local:1521/svc" % (old, ARROW), aud[0]["detail"])
        self.assertIn(u"description: ", aud[0]["detail"])
        self.assertEqual(aud[0]["entity_id"], AMB_HOMOLOGACAO)

    def test_marcar_e_desmarcar_producao(self):
        # CR-017: caixa de marcar; ausente (desmarcada) grava 'N'. Auditado como campo antigo -> novo.
        _id, errors = self._save(self._form(), is_production="Y")
        self.assertEqual(errors, {})
        self.assertEqual(self.catalog.environments_get(AMB_HOMOLOGACAO)["is_production"], "Y")
        self.assertIn(u"is_production: N%sY" % ARROW, self._audits("UPDATE")[0]["detail"])
        form = self._form()
        self.assertEqual(form["is_production"], "Y")
        del form["is_production"]
        form["is_production"] = None
        _id, errors = self._save(form)
        self.assertEqual(errors, {})
        self.assertEqual(self.catalog.environments_get(AMB_HOMOLOGACAO)["is_production"], "N")

    def test_tentativa_de_alterar_nome_e_ignorada(self):
        form = self._form()
        _id, errors = self._save(form, name="OUTRO_NOME", description="x")
        self.assertEqual(errors, {})
        self.assertEqual(self.catalog.environments_get(AMB_HOMOLOGACAO)["name"], "HOMOLOGACAO")
        self.assertNotIn("name", self._audits("UPDATE")[0]["detail"])

    def test_sem_mudanca_nao_audita(self):
        _id, errors = self._save(self._form())
        self.assertEqual(errors, {})
        self.assertEqual(self._audits("UPDATE"), [])

    def test_edicao_concorrente_gera_conflito(self):
        aba1 = self._form()
        aba2 = self._form()
        self.assertEqual(self._save(aba2, description="Salva pela aba 2")[1], {})
        _id, errors = self._save(aba1, description="Salva pela aba 1")
        self.assertEqual(errors, {GENERAL_FIELD: admin_crud.MSG_CONFLICT})
        self.assertEqual(self.catalog.environments_get(AMB_HOMOLOGACAO)["description"], "Salva pela aba 2")
        self.assertEqual(len(self._audits("UPDATE")), 1)

    def test_conflito_entre_leitura_e_escrita_e_detectado_pelo_repositorio(self):
        form = self._form()
        original = self.catalog.environments_get

        def obter_e_concorrer(aid):
            read = original(aid)
            # Outra sessao grava depois da leitura do service e antes do UPDATE condicional.
            self.catalog.environments_update(aid, {"description": "Concorrente"}, actor="teste")
            return read

        with mock.patch.object(self.catalog, "environments_get", side_effect=obter_e_concorrer):
            _id, errors = self._save(form, description="Minha")
        self.assertEqual(errors, {GENERAL_FIELD: admin_crud.MSG_CONFLICT})
        self.assertEqual(self.catalog.environments_get(AMB_HOMOLOGACAO)["description"], "Concorrente")
        self.assertEqual(self._audits("UPDATE"), [])

    def test_versao_ausente_ou_adulterada_gera_conflito(self):
        for version in (None, "", "0" * 64):
            _id, errors = self._save(self._form(), version=version, description="x")
            self.assertEqual(errors, {GENERAL_FIELD: admin_crud.MSG_CONFLICT})

    def test_dsn_com_credencial_na_edicao(self):
        _id, errors = self._save(self._form(), connection="app/senha@db:1521/svc")
        self.assertEqual(errors, {"connection": svc_mod.MSG_CONNECTION_CREDENTIAL})
        self.assertNotIn("@", self.catalog.environments_get(AMB_HOMOLOGACAO)["connection"])

    def test_credencial_cifrada_nao_vaza_e_senha_vazia_mantem_atual(self):
        key = "K" * 32
        password = "SenhaAmbienteSegura"
        svc = AdminEnvironmentsService(self.catalog, repo_factory.get("schedules"), self.log, key)
        aid, errors = svc.save(self.ctx["admin"], IP, None, {
            "name": "CRED_TESTE", "description": "", "connection": "db-cred.local/svc",
            "environment_user": "app_cred", "environment_password": password, "is_production": "N",
        })
        self.assertEqual(errors, {})
        saved = self.catalog.environments_get(aid)
        encrypted = saved["environment_password_enc"]
        self.assertTrue(encrypted.startswith("enc1:"))
        self.assertNotIn(password, encrypted)
        self.assertNotIn("environment_password_enc", self.catalog.environments_list(page=1, size=100)["items"][-1])

        form = svc.form(self.ctx["admin"], str(aid))
        self.assertNotIn("environment_password_enc", form)
        self.assertNotIn("environment_password", form)
        self.assertNotIn(password, form["version"])
        self.assertNotIn(encrypted, form["version"])
        self.assertTrue(form["environment_credential_set"])
        self.assertEqual(form["environment_user"], "app_cred")

        _id, errors = svc.save(self.ctx["admin"], IP, str(aid), {
            "name": form["name"], "description": form["description"], "connection": form["connection"],
            "environment_user": form["environment_user"], "environment_password": "",
            "is_production": form["is_production"], "version": form["version"],
        })
        self.assertEqual(errors, {})
        self.assertEqual(self.catalog.environments_get(aid)["environment_password_enc"], encrypted)
        detail = self._audits("CREATE")[-1]["detail"]
        self.assertNotIn(password, detail)
        self.assertNotIn(encrypted, detail)
        self.assertIn("environment_credential: configured", detail)

        form = svc.form(self.ctx["admin"], str(aid))
        _id, errors = svc.save(self.ctx["admin"], IP, str(aid), {
            "name": form["name"], "description": form["description"], "connection": form["connection"],
            "environment_user": form["environment_user"], "environment_password": "",
            "remove_environment_credential": "Y", "is_production": form["is_production"],
            "version": form["version"],
        })
        self.assertEqual(errors, {})
        removed = self.catalog.environments_get(aid)
        self.assertIsNone(removed["environment_user"])
        self.assertIsNone(removed["environment_password_enc"])
        detail = self._audits("UPDATE")[-1]["detail"]
        self.assertIn("environment_user: app_cred", detail)
        self.assertIn("environment_credential: removed", detail)
        self.assertNotIn(password, detail)
        self.assertNotIn(encrypted, detail)

    def test_troca_de_usuario_exige_senha_e_mesmo_usuario_mantem(self):
        key = "K" * 32
        password = "SenhaAmbienteSegura"
        svc = AdminEnvironmentsService(self.catalog, repo_factory.get("schedules"), self.log, key)
        aid, errors = svc.save(self.ctx["admin"], IP, None, {
            "name": "CRED_TROCA", "description": "", "connection": "db-troca.local/svc",
            "environment_user": "app_old", "environment_password": password, "is_production": "N",
        })
        self.assertEqual(errors, {})
        encrypted = self.catalog.environments_get(aid)["environment_password_enc"]

        def _edit(user, new_password):
            form = svc.form(self.ctx["admin"], str(aid))
            return svc.save(self.ctx["admin"], IP, str(aid), {
                "name": form["name"], "description": form["description"],
                "connection": form["connection"], "environment_user": user,
                "environment_password": new_password, "is_production": form["is_production"],
                "version": form["version"],
            })[1]

        errors = _edit("app_new", "")
        self.assertEqual(errors["environment_password"], svc_mod.MSG_ENVIRONMENT_PASSWORD_USER_CHANGED)
        stored = self.catalog.environments_get(aid)
        self.assertEqual(stored["environment_user"], "app_old")
        self.assertEqual(stored["environment_password_enc"], encrypted)

        self.assertEqual(_edit("app_old", ""), {})
        self.assertEqual(self.catalog.environments_get(aid)["environment_password_enc"], encrypted)

        self.assertEqual(_edit("", ""), {})
        stored = self.catalog.environments_get(aid)
        self.assertEqual(stored["environment_user"], "app_old")
        self.assertEqual(stored["environment_password_enc"], encrypted)

        new_password = "OutraSenhaSegura"
        self.assertEqual(_edit("app_new", new_password), {})
        stored = self.catalog.environments_get(aid)
        self.assertEqual(stored["environment_user"], "app_new")
        self.assertTrue(stored["environment_password_enc"].startswith("enc1:"))
        self.assertNotEqual(stored["environment_password_enc"], encrypted)
        detail = self._audits("UPDATE")[-1]["detail"]
        self.assertIn("environment_credential: updated", detail)
        for secret in (password, new_password, encrypted, stored["environment_password_enc"]):
            self.assertNotIn(secret, detail)

    def test_credencial_requer_chave_e_senha_com_tamanho_seguro(self):
        svc = AdminEnvironmentsService(self.catalog, repo_factory.get("schedules"), self.log)
        aid, errors = svc.save(self.ctx["admin"], IP, None, {
            "name": "SEM_CHAVE", "description": "", "connection": "db-cred.local/svc",
            "environment_user": "app_cred", "environment_password": "SenhaAmbienteSegura",
            "is_production": "N",
        })
        self.assertIsNone(aid)
        self.assertEqual(errors, {"environment_password": svc_mod.MSG_ENVIRONMENT_MASTER_KEY})

    def test_edicoes_de_senha_no_mesmo_segundo_conflitam(self):
        key = "K" * 32
        fixed_now = datetime.datetime(2026, 12, 17, 12, 0, 0)
        self.catalog._store.set_clock(lambda: fixed_now)
        svc = AdminEnvironmentsService(self.catalog, repo_factory.get("schedules"), self.log, key)
        aid, errors = svc.save(self.ctx["admin"], IP, None, {
            "name": "CRED_CLOCK", "description": "", "connection": "db-cred.local/svc",
            "environment_user": "app_cred", "environment_password": "SenhaInicial123",
            "is_production": "N",
        })
        self.assertEqual(errors, {})
        first_form = svc.form(self.ctx["admin"], str(aid))
        second_form = svc.form(self.ctx["admin"], str(aid))
        _id, errors = svc.save(self.ctx["admin"], IP, str(aid), {
            "name": first_form["name"], "description": first_form["description"],
            "connection": first_form["connection"], "environment_user": first_form["environment_user"],
            "environment_password": "SenhaRotacionada123", "is_production": first_form["is_production"],
            "version": first_form["version"],
        })
        self.assertEqual(errors, {})
        previous_cipher = self.catalog.environments_get(aid)["environment_password_enc"]
        _id, errors = svc.save(self.ctx["admin"], IP, str(aid), {
            "name": second_form["name"], "description": second_form["description"],
            "connection": second_form["connection"], "environment_user": second_form["environment_user"],
            "environment_password": "SenhaConcorrente123", "is_production": second_form["is_production"],
            "version": second_form["version"],
        })
        self.assertEqual(errors, {GENERAL_FIELD: admin_crud.MSG_CONFLICT})
        self.assertEqual(self.catalog.environments_get(aid)["environment_password_enc"], previous_cipher)

    def test_id_inexistente_ou_invalido(self):
        for aid in ("999", "abc", "0", "-1"):
            with self.assertRaises(RepoNotFound):
                self.svc.form(self.ctx["admin"], aid)
            with self.assertRaises(RepoNotFound):
                self.svc.save(self.ctx["admin"], IP, aid, {"version": "x"})


class TestDeactivation(_Base):

    def test_formulario_mostra_agendamentos_ativos(self):
        self.assertEqual(self.svc.form(self.ctx["admin"], str(AMB_PRODUCAO))["active_schedules"], 2)

    def test_desativacao_com_contagem_e_reativacao(self):
        form = self.svc.form(self.ctx["admin"], str(AMB_PRODUCAO))
        changed = self.svc.toggle_active(self.ctx["admin"], IP, str(AMB_PRODUCAO), form["version"])
        self.assertEqual(changed["active"], "N")
        aud = self._audits("DEACTIVATE")
        self.assertEqual(len(aud), 1)
        # CR-003 C6: o impacto tambem conta os scripts homologados no ambiente.
        self.assertEqual(aud[0]["detail"],
                         u"active: Y%sN; agendamentos ativos afetados: 2; scripts homologados afetados: 4" % ARROW)

        form = self.svc.form(self.ctx["admin"], str(AMB_PRODUCAO))
        self.assertEqual(self.svc.toggle_active(self.ctx["admin"], IP, str(AMB_PRODUCAO), form["version"])["active"], "Y")
        aud = self._audits("UPDATE")
        self.assertEqual(aud[0]["detail"], u"active: N%sY" % ARROW)

    def test_alternar_com_versao_antiga_gera_conflito(self):
        form = self.svc.form(self.ctx["admin"], str(AMB_PRODUCAO))
        self.svc.toggle_active(self.ctx["admin"], IP, str(AMB_PRODUCAO), form["version"])
        with self.assertRaises(RepoConflict):
            self.svc.toggle_active(self.ctx["admin"], IP, str(AMB_PRODUCAO), form["version"])
        self.assertEqual(self.catalog.environments_get(AMB_PRODUCAO)["active"], "N")


class TestAccessAndAudit(_Base):

    def test_perfil_sem_cad_ambientes(self):
        ctx = self.ctx["op.prod"]
        with self.assertRaises(AccessDenied):
            self.svc.list(ctx, {}, 1, 20)
        with self.assertRaises(AccessDenied):
            self.svc.form(ctx)
        with self.assertRaises(AccessDenied):
            self.svc.save(ctx, IP, None, {"name": "X"})
        with self.assertRaises(AccessDenied):
            self.svc.toggle_active(ctx, IP, "1", "v")

    def test_detalhe_mascara_credencial_e_limita_tamanho(self):
        secret = "segredo-registrado-xyz"
        with mock.patch.object(masking, "MASKER", masking.Masker()):
            masking.MASKER.register(secret)
            detail = admin_crud.changes_detail({"description": "a"}, {"description": "usa " + secret},
                                                    ("description",))
            self.assertNotIn(secret, detail)
            self.assertIn(masking.MASK, detail)
            detail = admin_crud.changes_detail({"connection": None}, {"connection": "app/senha@db"}, ("connection",))
            self.assertNotIn("senha", detail)
        long = admin_crud.changes_detail({"description": "a"}, {"description": "b" * 2000}, ("description",))
        self.assertEqual(len(long), admin_crud.DETAIL_LIMIT)
        self.assertIsNone(admin_crud.changes_detail({"description": ""}, {"description": None}, ("description",)))

    def test_versao_estavel_e_sensivel_aos_campos(self):
        reg = {"description": "x", "connection": None, "active": "Y"}
        fields = svc_mod.EDITABLE_FIELDS
        self.assertEqual(admin_crud.version(reg, fields), admin_crud.version(dict(reg, connection=""), fields))
        self.assertNotEqual(admin_crud.version(reg, fields), admin_crud.version(dict(reg, active="N"), fields))

    def test_listar_e_filtros(self):
        self.assertEqual(svc_mod.normalize_filters({"name": "prod", "active": "Y"}), {"name": "prod", "active": "Y"})
        self.assertEqual(svc_mod.normalize_filters({"name": "<x>", "active": "Z"}), {})
        page = self.svc.list(self.ctx["admin"], {"active": "N"}, 1, 20)
        self.assertEqual([a["name"] for a in page["items"]], ["DESENV"])


if __name__ == "__main__":
    unittest.main()
