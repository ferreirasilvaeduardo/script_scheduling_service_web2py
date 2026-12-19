# -*- coding: utf-8 -*-
"""Testes unitarios de sss.services.script_files_service (MANAGE_SCRIPT_FILES)."""
from tests.support import _testenv  # noqa: F401

import io
import logging
import os
import shutil
import tempfile
import unittest
from unittest import mock
import zipfile

from sss.core import rbac
from sss.core import security
from sss.persistence import repo_factory
from sss.services import admin_crud
from sss.services import script_files_service as svc_mod


def _ctx(features=("MANAGE_SCRIPT_FILES", "MANAGE_SCRIPTS"), is_admin="N", login="op.scripts"):
    return rbac.user_context({
        "user_id": 2, "login": login, "profile_id": 2,
        "active_user": "Y", "active_profile": "Y", "is_admin": is_admin,
        "perm_version": 1, "features": list(features), "environments": [], "scripts": [],
    })


class TestScriptFilesService(unittest.TestCase):
    """Cobre RBAC, vinculos com RepoCatalog, upload tudo-ou-nada, .bkp/, bloqueio e auditoria."""

    def setUp(self) -> None:
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="sss_scr_svc_"))
        self.area = os.path.join(self.root, "scripts_ambiente")
        os.mkdir(self.area, 0o750)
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

        self.catalog = repo_factory.get("catalog")
        self.audit = repo_factory.get("audit")
        self.svc = svc_mod.ScriptFilesService(
            catalog=self.catalog,
            audit=self.audit,
            script_base_dir=self.area,
            max_bytes=10 * 1024 * 1024,
            log=logging.getLogger("test_scr_files"),
        )
        self.ctx = _ctx()

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def _add_script(self, name, path_file, active="Y"):
        return self.catalog.scripts_insert({
            "name": name,
            "description": "teste",
            "script_group": "OPERACIONAL",
            "category": "SCRIPTS",
            "stage": "EXECUCAO",
            "interpreter": "python3",
            "path_file": path_file,
            "param_type": "NONE",
            "max_parallel_env": 1,
            "timeout_s": 60,
            "active": active,
        }, actor="admin")

    def test_rbac_bloqueia_sem_manage_script_files(self) -> None:
        denied = _ctx(features=("EXEC_SCRIPT", "MANAGE_SCRIPTS"))
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.browse(denied)
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.create_folder(denied, "127.0.0.1", None, "pasta")
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.upload_files(denied, "127.0.0.1", None, [("a.py", io.BytesIO(b"1"))])
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.view_file(denied, None, "a.py")
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.download_file(denied, "127.0.0.1", None, "a.py")
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.download_backup(denied, "127.0.0.1", None, "a.py.20261215_100000")
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.download_zip(denied, "127.0.0.1", None)
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.list_backups(denied, None, "a.py")
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.restore_backup(denied, "127.0.0.1", None, "a.py.20261215_100000")
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.delete_entry(denied, "127.0.0.1", None, "a.py")

    def test_limite_de_20_niveis_e_visualizacao_acima_de_512_kib(self) -> None:
        limit = svc_mod.script_area.MAX_SUBPATH_DEPTH
        deep = "/".join("n%d" % i for i in range(limit))
        os.makedirs(os.path.join(self.area, *deep.split("/")))
        self.assertEqual(self.svc.browse(self.ctx, deep)["subpath"], deep)
        with self.assertRaises(svc_mod.ScriptFileError) as mk_ctx:
            self.svc.create_folder(self.ctx, "127.0.0.1", deep, "nivel21")
        self.assertEqual((mk_ctx.exception.code, mk_ctx.exception.http_status), ("TOO_DEEP", 400))
        self.assertIn(u"20 níveis", mk_ctx.exception.message)
        with self.assertRaises(svc_mod.ScriptFileError) as nav_ctx:
            self.svc.browse(self.ctx, deep + "/nivel21")
        self.assertEqual(nav_ctx.exception.code, "TOO_DEEP")

        view_max = svc_mod.script_area.VIEW_MAX_BYTES
        with open(os.path.join(self.area, "no_limite.txt"), "wb") as handle:
            handle.write(b"a" * view_max)
        with open(os.path.join(self.area, "acima.txt"), "wb") as handle:
            handle.write(b"a" * (view_max + 1))
        with open(os.path.join(self.area, "binario.dat"), "wb") as handle:
            handle.write(b"a\x00b")
        files = {f["name"]: f for f in self.svc.browse(self.ctx)["files"]}
        self.assertTrue(files["no_limite.txt"]["can_view"])
        self.assertFalse(files["acima.txt"]["can_view"])
        self.assertEqual(self.svc.view_file(self.ctx, None, "no_limite.txt")["size"], view_max)
        with self.assertRaises(svc_mod.ScriptFileError) as big_ctx:
            self.svc.view_file(self.ctx, None, "acima.txt")
        self.assertEqual(big_ctx.exception.http_status, 415)
        self.assertEqual(
            big_ctx.exception.message,
            u"Arquivo acima do limite de visualização (512 KiB); use Baixar.",
        )
        with self.assertRaises(svc_mod.ScriptFileError) as bin_ctx:
            self.svc.view_file(self.ctx, None, "binario.dat")
        self.assertEqual(
            bin_ctx.exception.message, u"Arquivo binário não pode ser visualizado; use Baixar."
        )

    def test_browse_cruza_vinculos_ativos_inativos_e_nao_cadastrados(self) -> None:
        self.svc.create_folder(self.ctx, "127.0.0.1", None, "fiscal")
        self.svc.upload_files(
            self.ctx, "127.0.0.1", "fiscal", [("carga.py", io.BytesIO(b"print(1)\n"))]
        )
        self.svc.upload_files(
            self.ctx, "127.0.0.1", None,
            [("inativo.sh", io.BytesIO(b"#!/bin/sh\n")), ("livre.py", io.BytesIO(b"pass\n"))],
        )
        # Relativo e absoluto equivalente apontando para script_base_dir.
        self._add_script("Script Ativo Rel", "fiscal/carga.py", active="Y")
        self._add_script("Script Ativo Abs", os.path.join(self.area, "fiscal", "carga.py"), "Y")
        self._add_script("Script Inativo", "inativo.sh", active="N")

        root_view = self.svc.browse(self.ctx, None)
        self.assertEqual(len(root_view["folders"]), 1)
        fld = root_view["folders"][0]
        self.assertTrue(fld["has_active_scripts"])
        self.assertEqual(fld["active_script_names"], ["Script Ativo Abs", "Script Ativo Rel"])

        by_name = {f["name"]: f for f in root_view["files"]}
        self.assertEqual(by_name["inativo.sh"]["inactive_script_names"], ["Script Inativo"])
        self.assertEqual(by_name["inativo.sh"]["suggested_interpreter"], "bash")
        self.assertFalse(by_name["livre.py"]["is_registered"])
        self.assertEqual(by_name["livre.py"]["suggested_interpreter"], "python3")

        sub_view = self.svc.browse(self.ctx, "fiscal")
        self.assertEqual(sub_view["files"][0]["active_script_names"],
                         ["Script Ativo Abs", "Script Ativo Rel"])

    def test_upload_tudo_ou_nada_bkp_restore_zip_e_auditoria(self) -> None:
        self.svc.upload_files(
            self.ctx, "127.0.0.1", None, [("um.py", io.BytesIO(b"v1\n"))]
        )
        # Decisao 2A: lote com conflito sem replace nao grava nada nem 'dois.py'.
        with self.assertRaises(svc_mod.ScriptFileError) as raised:
            self.svc.upload_files(
                self.ctx, "127.0.0.1", None,
                [("dois.py", io.BytesIO(b"v1\n")), ("um.py", io.BytesIO(b"v2\n"))],
                replace=False,
            )
        self.assertEqual(raised.exception.code, "CONFLICT")
        self.assertEqual(raised.exception.conflicts, ["um.py"])
        self.assertFalse(os.path.exists(os.path.join(self.area, "dois.py")))

        # Com replace=True gera backup .bkp/ e registra SHA-256 na auditoria.
        res = self.svc.upload_files(
            self.ctx, "127.0.0.1", None,
            [("dois.py", io.BytesIO(b"v1\n")), ("um.py", io.BytesIO(b"v2\n"))],
            replace=True,
        )
        self.assertTrue(any(r["replaced"] and r["backup_rel_path"] for r in res))
        bkps = self.svc.list_backups(self.ctx, None, "um.py")
        self.assertEqual(len(bkps), 1)
        bkp_name = bkps[0]["name"]

        self.assertEqual(self.svc.view_file(self.ctx, None, "um.py")["content"], "v2\n")

        dl_name, dl_size, dl_chunks = self.svc.download_file(self.ctx, "127.0.0.1", None, "um.py")
        self.assertEqual((dl_name, dl_size, b"".join(dl_chunks)), ("um.py", 3, b"v2\n"))

        b_name, _b_size, b_chunks = self.svc.download_backup(
            self.ctx, "127.0.0.1", None, bkp_name
        )
        self.assertEqual((b_name, b"".join(b_chunks)), (bkp_name, b"v1\n"))

        zip_name, zip_chunks = self.svc.download_zip(self.ctx, "127.0.0.1", None)
        self.assertEqual(zip_name, "scripts_ambiente.zip")
        with zipfile.ZipFile(io.BytesIO(b"".join(zip_chunks)), "r") as zf:
            self.assertEqual(sorted(zf.namelist()), ["dois.py", "um.py"])

        self.svc.restore_backup(self.ctx, "127.0.0.1", None, bkp_name)
        self.assertEqual(self.svc.view_file(self.ctx, None, "um.py")["content"], "v1\n")

        audits = [
            a for a in self.audit.list(
                filters={"entity": svc_mod.AUDIT_ENTITY}, page=1, size=50
            )["items"]
        ]
        actions = set(a["action"] for a in audits)
        self.assertTrue({
            svc_mod.ACTION_UPLOAD,
            svc_mod.ACTION_DOWNLOAD,
            svc_mod.ACTION_RESTORE,
        }.issubset(actions))
        self.assertTrue(all(a["entity_id"] is None for a in audits))

    def test_delete_bloqueia_script_ativo_e_respeita_fronteira_de_pasta(self) -> None:
        self.svc.create_folder(self.ctx, "127.0.0.1", None, "sub")
        self.svc.create_folder(self.ctx, "127.0.0.1", None, "sub2")
        self.svc.upload_files(self.ctx, "127.0.0.1", "sub", [("keep.py", io.BytesIO(b"1\n"))])
        self.svc.upload_files(self.ctx, "127.0.0.1", "sub2", [("free.py", io.BytesIO(b"2\n"))])
        self.svc.upload_files(self.ctx, "127.0.0.1", None, [("old.py", io.BytesIO(b"3\n"))])

        self._add_script("Ativo Sub", "sub/keep.py", active="Y")
        self._add_script("Inativo Old", "old.py", active="N")

        with self.assertRaises(svc_mod.ScriptFileError) as raised_file:
            self.svc.delete_entry(self.ctx, "127.0.0.1", "sub", "keep.py")
        self.assertEqual(raised_file.exception.code, "SCRIPT_ACTIVE")
        self.assertIn("Ativo Sub", raised_file.exception.message)

        with self.assertRaises(svc_mod.ScriptFileError) as raised_dir:
            self.svc.delete_entry(self.ctx, "127.0.0.1", None, "sub")
        self.assertEqual(raised_dir.exception.code, "SCRIPT_ACTIVE")

        # Pasta 'sub2' nao e confundida com 'sub'.
        res_sub2 = self.svc.delete_entry(self.ctx, "127.0.0.1", None, "sub2")
        self.assertTrue(res_sub2["was_dir"])

        # Arquivo referenciado so por script inativo pode ser excluido retornando aviso.
        res_old = self.svc.delete_entry(self.ctx, "127.0.0.1", None, "old.py")
        self.assertEqual(res_old["inactive_scripts"], ["Inativo Old"])


if __name__ == "__main__":
    unittest.main()
