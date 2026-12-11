# -*- coding: utf-8 -*-
"""Testes unitarios de sss.services.admin_upload_dirs_service (Fase 2)."""
from tests.support import _testenv  # noqa: F401

import logging
import os
import shutil
import tempfile
import unittest
from unittest import mock

from sss.core import rbac
from sss.core import security
from sss.persistence import repo_factory
from sss.services import admin_crud
from sss.services import admin_upload_dirs_service as svc_mod


def _ctx(features=("MANAGE_UPLOAD_DIRS",), is_admin="N", login="admin"):
    return rbac.user_context({
        "user_id": 1, "login": login, "profile_id": 1,
        "active_user": "Y", "active_profile": "Y", "is_admin": is_admin,
        "perm_version": 1, "features": list(features), "environments": [], "scripts": [],
    })


class TestAdminUploadDirsService(unittest.TestCase):
    """Cobre RBAC, validacao de CODE, existencia fisica, permissoes SO e concorrencia."""

    def setUp(self) -> None:
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="sss_adm_upl_"))
        self.shared_base = os.path.join(self.root, "shared")
        os.mkdir(self.shared_base, 0o750)
        self.dir_abs = os.path.join(self.root, "externo")
        os.mkdir(self.dir_abs, 0o750)
        self.dir_rel = os.path.join(self.shared_base, "lote_fiscal")
        os.mkdir(self.dir_rel, 0o750)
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
        self.repo = repo_factory.get("upload_dirs")
        self.svc = svc_mod.AdminUploadDirsService(
            self.repo, self.shared_base, logging.getLogger("test_adm_upl")
        )

    def tearDown(self) -> None:
        for base, dirs, _files in os.walk(self.root):
            for name in dirs:
                try:
                    os.chmod(os.path.join(base, name), 0o750)
                except OSError:
                    pass
        shutil.rmtree(self.root, ignore_errors=True)

    def test_rbac_bloqueia_sem_manage_upload_dirs(self) -> None:
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.list(_ctx(features=("UPLOAD_ACCESS",)), {}, 1, 20)
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.save(_ctx(features=()), "127.0.0.1", {})

    def test_validacao_code_path_inexistente_e_permissoes_so(self) -> None:
        ctx = _ctx()
        saved, errs = self.svc.save(ctx, "127.0.0.1", {
            "code": "1_ruim", "name": "", "path": os.path.join(self.root, "nao_existe"),
            "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
        })
        self.assertIsNone(saved)
        self.assertIn("code", errs)
        self.assertIn("name", errs)
        self.assertIn("path", errs)

        if os.geteuid() != 0:
            ro = os.path.join(self.root, "somente_leitura")
            os.mkdir(ro, 0o550)
            saved_ro, errs_ro = self.svc.save(ctx, "127.0.0.1", {
                "code": "PASTA_RO", "name": "Somente Leitura", "path": ro,
                "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
            })
            self.assertIsNone(saved_ro)
            self.assertIn("permissão de escrita", errs_ro["path"])

            saved_ok, errs_ok = self.svc.save(ctx, "127.0.0.1", {
                "code": "PASTA_RO", "name": "Somente Leitura", "path": ro,
                "allow_upload": "N", "allow_download": "Y", "allow_delete": "N",
            })
            self.assertIsNotNone(saved_ok)
            self.assertEqual(errs_ok, {})

    def test_resolve_path_relativo_e_absoluto_edicao_e_concorrencia(self) -> None:
        ctx = _ctx()
        saved, errs = self.svc.save(ctx, "127.0.0.1", {
            "code": "lote_rel", "name": "Lote Relativo", "path": "lote_fiscal",
            "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
        })
        self.assertEqual(errs, {})
        assert saved is not None
        self.assertEqual(saved["code"], "LOTE_REL")
        self.assertEqual(saved["path"], self.dir_rel)

        # Duplicado
        dup, dup_errs = self.svc.save(ctx, "127.0.0.1", {
            "code": "LOTE_REL", "name": "Outro", "path": self.dir_abs,
            "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
        })
        self.assertIsNone(dup)
        self.assertIn("code", dup_errs)

        # Concorrencia otimista na edicao
        form_data = self.svc.form(ctx, saved["id"])
        stale, stale_errs = self.svc.save(ctx, "127.0.0.1", {
            "code": "LOTE_REL", "name": "Atualizado", "path": self.dir_abs,
            "allow_upload": "Y", "allow_download": "Y", "allow_delete": "Y",
            "active": "Y", "version": "errada",
        }, dir_id=saved["id"])
        self.assertIsNone(stale)
        self.assertIn(admin_crud.GENERAL_FIELD, stale_errs)

        upd, upd_errs = self.svc.save(ctx, "127.0.0.1", {
            "code": "LOTE_REL", "name": "Atualizado", "path": self.dir_abs,
            "allow_upload": "Y", "allow_download": "Y", "allow_delete": "Y",
            "active": "Y", "version": form_data["version"],
        }, dir_id=saved["id"])
        self.assertEqual(upd_errs, {})
        assert upd is not None
        self.assertEqual(upd["path"], self.dir_abs)
        self.assertEqual(upd["allow_delete"], "Y")

    def test_bloqueia_caminho_restrito_e_aceita_symlink_e_code_longo(self) -> None:
        ctx = _ctx()
        bad, errs = self.svc.save(ctx, "127.0.0.1", {
            "code": "SISTEMA_ETC", "name": "Proibido", "path": "/etc",
            "allow_upload": "N", "allow_download": "Y", "allow_delete": "N",
        })
        self.assertIsNone(bad)
        self.assertIn("restrito", errs.get("path", ""))

        link_ok = os.path.join(self.shared_base, "atalho_valido")
        os.symlink(self.dir_abs, link_ok)
        long_code = "SSS_ENTRADA_PROCESSAMENTO_MENSAL_NOTAS_FISCAIS_ESTADUAIS"
        saved, errs_ok = self.svc.save(ctx, "127.0.0.1", {
            "code": long_code, "name": "Via Symlink", "path": "atalho_valido",
            "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
        })
        self.assertEqual(errs_ok, {})
        assert saved is not None
        self.assertEqual(saved["code"], long_code)
        self.assertEqual(saved["path"], link_ok)


if __name__ == "__main__":
    unittest.main()
