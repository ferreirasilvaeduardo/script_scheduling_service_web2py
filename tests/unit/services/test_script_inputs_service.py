# -*- coding: utf-8 -*-
"""Testes unitarios de sss.services.script_inputs_service (Entradas de Scripts)."""
from tests.support import _testenv  # noqa: F401

import io
import logging
import os
import shutil
import tempfile
import unittest
import zipfile
from unittest import mock

from sss.core import rbac, security
from sss.persistence import repo_factory
from sss.persistence.repo_errors import RepoNotFound
from sss.services import script_inputs_service as svc_mod
from sss.services.admin_crud import AccessDenied


class TestScriptInputsService(unittest.TestCase):

    def setUp(self):
        p_iter = mock.patch.object(security, "ITERATIONS", 1000)
        p_iter.start()
        self.addCleanup(p_iter.stop)
        p_pwd = mock.patch.dict(os.environ, {repo_factory.ENV_DEV_PASSWORD: "senha-dev-teste-123"})
        p_pwd.start()
        self.addCleanup(p_pwd.stop)
        repo_factory.configure({"app": {"data_backend": "FAKE"}})
        repo_factory.reset_singletons()
        self.addCleanup(repo_factory.reset_singletons)
        self.addCleanup(repo_factory.configure, None)

        self.root = os.path.realpath(tempfile.mkdtemp(prefix="sss_script_inputs_svc_"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.input_base = os.path.join(self.root, "inputs")

        self.catalog = repo_factory.get("catalog")
        self.audit = repo_factory.get("audit")
        self.log = logging.getLogger("sss_test_script_inputs")
        self.log.addHandler(logging.NullHandler())
        self.log.propagate = False
        self.svc = svc_mod.ScriptInputsService(
            self.catalog, self.audit, self.input_base, 1024 * 1024, self.log
        )

        self.ctx_admin = rbac.user_context({
            "user_id": 1, "login": "admin", "profile_id": 1,
            "active_user": "Y", "active_profile": "Y", "is_admin": "Y",
            "perm_version": 1,
            "features": ["SCRIPT_INPUT_ACCESS"],
            "environments": [], "scripts": [],
        })
        self.ctx_scoped = rbac.user_context({
            "user_id": 2, "login": "op.prod", "profile_id": 2,
            "active_user": "Y", "active_profile": "Y", "is_admin": "N",
            "perm_version": 1,
            "features": ["SCRIPT_INPUT_ACCESS"],
            "environments": ["PRODUCAO"], "scripts": [1, 2],
        })
        self.ctx_denied = rbac.user_context({
            "user_id": 3, "login": "consulta", "profile_id": 3,
            "active_user": "Y", "active_profile": "Y", "is_admin": "N",
            "perm_version": 1,
            "features": ["VIEW_LOGS"],
            "environments": ["PRODUCAO"], "scripts": [1],
        })

    def _audit_actions(self):
        rows = self.audit.list(filters={"entity": "tbsss_scripts"}, page=1, size=50)["items"]
        return [r["action"] for r in rows]

    def test_sem_funcionalidade_recebe_access_denied(self):
        with self.assertRaises(AccessDenied):
            self.svc.browse(self.ctx_denied)
        with self.assertRaises(AccessDenied):
            self.svc.create_folder(self.ctx_denied, "127.0.0.1", 1, "", "nova")
        with self.assertRaises(AccessDenied):
            self.svc.upload_file(
                self.ctx_denied, "127.0.0.1", 1, "", "a.csv", io.BytesIO(b"x")
            )
        with self.assertRaises(AccessDenied):
            self.svc.download_file(self.ctx_denied, "127.0.0.1", 1, "", "a.csv")
        with self.assertRaises(AccessDenied):
            self.svc.download_zip(self.ctx_denied, "127.0.0.1", 1, "")
        with self.assertRaises(AccessDenied):
            self.svc.delete_entry(self.ctx_denied, "127.0.0.1", 1, "", "a.csv")

    def test_escopo_do_perfil_e_404_fora_do_escopo_ou_inativo(self):
        # No seed FAKE: ativos = 1, 2, 3, 4, 6; inativo = 5.
        admin_view = self.svc.browse(self.ctx_admin)
        admin_ids = sorted(s["id"] for s in admin_view["scripts"])
        self.assertEqual(admin_ids, [1, 2, 3, 4, 6])

        scoped_view = self.svc.browse(self.ctx_scoped)
        scoped_ids = sorted(s["id"] for s in scoped_view["scripts"])
        self.assertEqual(scoped_ids, [1, 2])
        self.assertTrue(os.path.isdir(os.path.join(self.input_base, "script_1")))

        # Script fora do perfil (id=3) -> RepoNotFound (404).
        with self.assertRaises(RepoNotFound):
            self.svc.browse(self.ctx_scoped, script_id=3)
        # Script inativo (id=5) -> RepoNotFound mesmo para admin.
        with self.assertRaises(RepoNotFound):
            self.svc.browse(self.ctx_admin, script_id=5)
        # ID invalido -> RepoNotFound.
        for bad_id in ("0", "-1", "abc", 99999):
            with self.assertRaises(RepoNotFound):
                self.svc.browse(self.ctx_admin, script_id=bad_id)

    def test_perfil_sem_scripts_liberados_retorna_vazio(self):
        ctx_empty = rbac.user_context({
            "user_id": 2, "login": "op.prod", "profile_id": 2,
            "active_user": "Y", "active_profile": "Y", "is_admin": "N",
            "perm_version": 1,
            "features": ["SCRIPT_INPUT_ACCESS"],
            "environments": [], "scripts": [],
        })
        view = self.svc.browse(ctx_empty)
        self.assertEqual(view["scripts"], [])
        self.assertIsNone(view["selected"])
        self.assertFalse(view["can_upload"])

    def test_fluxo_completo_mkdir_upload_download_zip_delete_e_auditoria(self):
        rel = self.svc.create_folder(self.ctx_scoped, "10.0.0.1", 1, "", "lote_a")
        self.assertEqual(rel, "lote_a")

        res = self.svc.upload_file(
            self.ctx_scoped, "10.0.0.1", 1, "lote_a", "c:/fakepath/remessa.csv",
            io.BytesIO(b"col1;col2\n1;2\n"), replace=False,
        )
        self.assertEqual(res["name"], "remessa.csv")
        self.assertFalse(res["replaced"])

        # Sem replace, colisao retorna 409.
        with self.assertRaises(svc_mod.ScriptInputsError) as raised:
            self.svc.upload_file(
                self.ctx_scoped, "10.0.0.1", 1, "lote_a", "remessa.csv",
                io.BytesIO(b"outro"), replace=False,
            )
        self.assertEqual(raised.exception.http_status, 409)

        # Com replace, sobrescreve.
        res2 = self.svc.upload_file(
            self.ctx_scoped, "10.0.0.1", 1, "lote_a", "remessa.csv",
            io.BytesIO(b"atualizado"), replace=True,
        )
        self.assertTrue(res2["replaced"])

        # Browse enxerga breadcrumbs, parent_subpath e arquivo.
        view = self.svc.browse(self.ctx_scoped, script_id=1, subpath="lote_a")
        self.assertEqual(view["input_dir_name"], "script_1")
        self.assertEqual(view["parent_subpath"], "")
        self.assertEqual([b["label"] for b in view["breadcrumbs"]], ["script_1", "lote_a"])
        self.assertEqual([f["name"] for f in view["files"]], ["remessa.csv"])

        # Download individual.
        fname, fsize, chunks = self.svc.download_file(
            self.ctx_scoped, "10.0.0.1", 1, "lote_a", "remessa.csv"
        )
        self.assertEqual(fname, "remessa.csv")
        self.assertEqual(fsize, 10)
        self.assertEqual(b"".join(chunks), b"atualizado")

        # Download ZIP da raiz do script.
        zname, zchunks = self.svc.download_zip(self.ctx_scoped, "10.0.0.1", 1, "")
        self.assertEqual(zname, "script_1.zip")
        zbuf = io.BytesIO(b"".join(zchunks))
        with zipfile.ZipFile(zbuf, "r") as zf:
            self.assertEqual(zf.namelist(), ["lote_a/remessa.csv"])
            self.assertEqual(zf.read("lote_a/remessa.csv"), b"atualizado")

        # Excluir arquivo e pasta.
        deleted = self.svc.delete_entry(self.ctx_scoped, "10.0.0.1", 1, "lote_a", "remessa.csv")
        self.assertFalse(deleted["was_dir"])
        deleted_dir = self.svc.delete_entry(self.ctx_scoped, "10.0.0.1", 1, "", "lote_a")
        self.assertTrue(deleted_dir["was_dir"])

        # Todas as acoes auditadas na entidade tbsss_scripts.
        actions = self._audit_actions()
        for expected in (
            svc_mod.ACTION_MKDIR,
            svc_mod.ACTION_UPLOAD,
            svc_mod.ACTION_DOWNLOAD,
            svc_mod.ACTION_DELETE,
        ):
            self.assertIn(expected, actions)

    def test_limite_de_tamanho_e_traversal_recusados(self):
        self.svc.set_max_bytes(4)
        with self.assertRaises(svc_mod.ScriptInputsError) as raised:
            self.svc.upload_file(
                self.ctx_admin, "127.0.0.1", 1, "", "big.bin", io.BytesIO(b"12345")
            )
        self.assertEqual(raised.exception.http_status, 413)
        with self.assertRaises(svc_mod.ScriptInputsError) as raised_path:
            self.svc.browse(self.ctx_admin, script_id=1, subpath="../etc")
        self.assertEqual(raised_path.exception.http_status, 400)

    def test_erro_de_disco_na_pasta_raiz_vira_aviso_sem_500(self):
        bad_svc = svc_mod.ScriptInputsService(
            self.catalog, self.audit, "/etc/sss_proibido", 1024, self.log
        )
        view = bad_svc.browse(self.ctx_admin, script_id=1)
        self.assertIsNotNone(view["dir_error"])
        self.assertFalse(view["can_upload"])
        self.assertFalse(view["can_download"])
        self.assertFalse(view["can_delete"])


if __name__ == "__main__":
    unittest.main()
