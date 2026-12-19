# -*- coding: utf-8 -*-
"""Testes unitarios de sss.services.upload_explorer_service (Fase 2)."""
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
from sss.persistence.contracts import repo_upload_dirs
from sss.services import admin_crud
from sss.services import upload_explorer_service as exp_mod


def _ctx(features=("UPLOAD_ACCESS",), is_admin="N", login="op.prod"):
    return rbac.user_context({
        "user_id": 2, "login": login, "profile_id": 2,
        "active_user": "Y", "active_profile": "Y", "is_admin": is_admin,
        "perm_version": 1, "features": list(features), "environments": [], "scripts": [],
    })


class TestUploadExplorerService(unittest.TestCase):
    """Cobre controle em duas camadas (RBAC + ALLOW_*), Explorer, ZIP, traversal e auditoria."""

    def setUp(self) -> None:
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="sss_exp_"))
        self.area = os.path.join(self.root, "carga_fiscal")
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
        self.repo = repo_factory.get("upload_dirs")
        self.audit_repo = repo_factory.get("audit")
        self.dir_full = self.repo.insert({
            "code": "FULL_DIR", "name": "Diretorio Completo", "path": self.area,
            "allow_upload": "Y", "allow_download": "Y", "allow_delete": "Y", "active": "Y",
        }, actor="admin")
        self.dir_ro = self.repo.insert({
            "code": "RO_DIR", "name": "Somente Download", "path": self.area,
            "allow_upload": "N", "allow_download": "Y", "allow_delete": "N", "active": "Y",
        }, actor="admin")
        self.dir_nodl = self.repo.insert({
            "code": "NODL_DIR", "name": "Sem Download", "path": self.area,
            "allow_upload": "Y", "allow_download": "N", "allow_delete": "N", "active": "Y",
        }, actor="admin")
        self.svc = exp_mod.UploadExplorerService(
            self.repo, self.root, max_bytes=1024, log=logging.getLogger("test_exp")
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def test_camada1_rbac_bloqueia_sem_upload_access(self) -> None:
        no_perm = _ctx(features=("EXEC_SCRIPT",))
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.browse(no_perm)
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.create_folder(no_perm, "127.0.0.1", self.dir_full["id"], "", "nova")
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.upload_file(
                no_perm, "127.0.0.1", self.dir_full["id"], "", "a.txt", io.BytesIO(b"1")
            )
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.download_file(no_perm, "127.0.0.1", self.dir_full["id"], "", "a.txt")
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.delete_entry(no_perm, "127.0.0.1", self.dir_full["id"], "", "a.txt")

    def test_camada2_flags_allow_upload_download_delete(self) -> None:
        ctx = _ctx()
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.create_folder(ctx, "127.0.0.1", self.dir_ro["id"], "", "sub")
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.upload_file(
                ctx, "127.0.0.1", self.dir_ro["id"], "", "a.txt", io.BytesIO(b"x")
            )
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.delete_entry(ctx, "127.0.0.1", self.dir_ro["id"], "", "a.txt")
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.download_file(ctx, "127.0.0.1", self.dir_nodl["id"], "", "a.txt")
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.download_zip(ctx, "127.0.0.1", self.dir_nodl["id"], "")

    def test_limite_de_20_niveis_na_navegacao_e_na_nova_pasta(self) -> None:
        ctx = _ctx()
        did = self.dir_full["id"]
        limit = exp_mod.upload_area.MAX_SUBPATH_DEPTH
        deep = "/".join("n%d" % i for i in range(limit))
        os.makedirs(os.path.join(self.area, *deep.split("/")))
        view = self.svc.browse(ctx, dir_id=did, subpath=deep)
        self.assertEqual(view["subpath"], deep)
        self.assertEqual(
            self.svc.create_folder(ctx, "127.0.0.1", did, deep.rsplit("/", 1)[0], "irma"),
            deep.rsplit("/", 1)[0] + "/irma",
        )
        with self.assertRaises(exp_mod.UploadError) as mk_ctx:
            self.svc.create_folder(ctx, "127.0.0.1", did, deep, "nivel21")
        self.assertEqual((mk_ctx.exception.code, mk_ctx.exception.http_status), ("TOO_DEEP", 400))
        self.assertIn(u"20 níveis", mk_ctx.exception.message)
        self.assertFalse(os.path.exists(os.path.join(self.area, *deep.split("/"), "nivel21")))
        with self.assertRaises(exp_mod.UploadError) as nav_ctx:
            self.svc.browse(ctx, dir_id=did, subpath=deep + "/nivel21")
        self.assertEqual(nav_ctx.exception.code, "TOO_DEEP")

    def test_fluxo_completo_explorer_mkdir_upload_zip_delete_e_auditoria(self) -> None:
        ctx = _ctx()
        did = self.dir_full["id"]
        rel = self.svc.create_folder(ctx, "10.0.0.2", did, "", "2026")
        self.assertEqual(rel, "2026")
        self.svc.create_folder(ctx, "10.0.0.2", did, "2026", "lote1")

        # Upload novo + bloqueio duplicado + sobrescrita + limite
        res = self.svc.upload_file(
            ctx, "10.0.0.2", did, "2026/lote1", "nota.csv", io.BytesIO(b"id;valor\n1;10\n"),
            replace=False,
        )
        self.assertEqual((res["name"], res["size"], res["replaced"]), ("nota.csv", 14, False))
        with self.assertRaises(exp_mod.UploadError) as dup_ctx:
            self.svc.upload_file(
                ctx, "10.0.0.2", did, "2026/lote1", "nota.csv", io.BytesIO(b"x"), replace=False
            )
        self.assertEqual(dup_ctx.exception.http_status, 409)
        res2 = self.svc.upload_file(
            ctx, "10.0.0.2", did, "2026/lote1", "nota.csv", io.BytesIO(b"novo"), replace=True
        )
        self.assertTrue(res2["replaced"])
        with self.assertRaises(exp_mod.UploadError) as big_ctx:
            self.svc.upload_file(
                ctx, "10.0.0.2", did, "2026/lote1", "big.bin", io.BytesIO(b"a" * 2048),
                replace=False,
            )
        self.assertEqual(big_ctx.exception.http_status, 413)

        # Browse com breadcrumb e parent_subpath
        view = self.svc.browse(ctx, dir_id=did, subpath="2026/lote1")
        self.assertEqual(view["parent_subpath"], "2026")
        self.assertEqual(
            [b["subpath"] for b in view["breadcrumbs"]], ["", "2026", "2026/lote1"]
        )
        self.assertEqual([f["name"] for f in view["files"]], ["nota.csv"])

        # Traversal bloqueado
        with self.assertRaises(exp_mod.UploadError):
            self.svc.browse(ctx, dir_id=did, subpath="../etc")

        # Download individual e ZIP em streaming
        fname, fsize, chunks = self.svc.download_file(
            ctx, "10.0.0.2", did, "2026/lote1", "nota.csv"
        )
        self.assertEqual((fname, fsize, b"".join(chunks)), ("nota.csv", 4, b"novo"))

        zname, zchunks = self.svc.download_zip(ctx, "10.0.0.2", did, "2026")
        self.assertEqual(zname, "full_dir_2026.zip")
        zf = zipfile.ZipFile(io.BytesIO(b"".join(zchunks)))
        self.assertEqual(zf.namelist(), ["lote1/nota.csv"])
        self.assertEqual(zf.read("lote1/nota.csv"), b"novo")

        # Exclusao
        removed = self.svc.delete_entry(ctx, "10.0.0.2", did, "2026/lote1", "nota.csv")
        self.assertEqual((removed["was_dir"], removed["size"]), (False, 4))
        removed_dir = self.svc.delete_entry(ctx, "10.0.0.2", did, "", "2026")
        self.assertTrue(removed_dir["was_dir"])

        # Auditoria
        actions = [a["action"] for a in self.audit_repo.list(page=1, size=50)["items"]]
        for expected in (
            repo_upload_dirs.ACTION_UPLOAD_MKDIR,
            repo_upload_dirs.ACTION_UPLOAD_FILE,
            repo_upload_dirs.ACTION_UPLOAD_DOWNLOAD,
            repo_upload_dirs.ACTION_UPLOAD_DELETE,
        ):
            self.assertIn(expected, actions)

    def test_symlinks_diretorio_e_arquivo_no_explorer(self) -> None:
        ctx = _ctx()
        did = self.dir_full["id"]
        ext_dir = os.path.join(self.root, "ext_negocio")
        os.mkdir(ext_dir, 0o750)
        ext_file = os.path.join(self.root, "ext_arq.txt")
        with open(ext_file, "wb") as handle:
            handle.write(b"dados-externos")
        os.symlink(ext_dir, os.path.join(self.area, "link_pasta"))
        os.symlink(ext_file, os.path.join(self.area, "link_arq.txt"))
        os.symlink("/etc", os.path.join(self.area, "link_etc"))
        os.symlink(os.path.join(self.root, "quebrado"), os.path.join(self.area, "link_broken"))

        view = self.svc.browse(ctx, dir_id=did, subpath="")
        self.assertEqual([f["name"] for f in view["folders"]], ["link_pasta"])
        self.assertEqual([f["is_link"] for f in view["folders"]], [True])
        self.assertEqual([f["name"] for f in view["files"]], ["link_arq.txt"])
        self.assertEqual([f["is_link"] for f in view["files"]], [True])

        with self.assertRaises(exp_mod.UploadError) as brk_ctx:
            self.svc.upload_file(
                ctx, "10.0.0.2", did, "", "link_broken", io.BytesIO(b"dados"), replace=False
            )
        self.assertEqual(brk_ctx.exception.http_status, 409)
        self.assertIn("link simbólico quebrado", brk_ctx.exception.message)

        self.svc.create_folder(ctx, "10.0.0.2", did, "link_pasta", "sub_ext")
        self.svc.upload_file(
            ctx, "10.0.0.2", did, "link_pasta/sub_ext", "novo.csv", io.BytesIO(b"a;b\n")
        )
        fname, fsize, chunks = self.svc.download_file(ctx, "10.0.0.2", did, "", "link_arq.txt")
        self.assertEqual((fname, fsize, b"".join(chunks)), ("link_arq.txt", 14, b"dados-externos"))

        _zname, zchunks = self.svc.download_zip(ctx, "10.0.0.2", did, "")
        zf = zipfile.ZipFile(io.BytesIO(b"".join(zchunks)))
        self.assertEqual(sorted(zf.namelist()), ["link_arq.txt", "link_pasta/sub_ext/novo.csv"])

        with self.assertRaises(exp_mod.UploadError):
            self.svc.browse(ctx, dir_id=did, subpath="link_etc")

        # Excluir symlink de diretorio remove apenas o link e preserva ext_dir
        removed = self.svc.delete_entry(ctx, "10.0.0.2", did, "", "link_pasta")
        self.assertEqual((removed["was_dir"], removed["size"]), (True, 0))
        self.assertTrue(os.path.isfile(os.path.join(ext_dir, "sub_ext", "novo.csv")))


if __name__ == "__main__":
    unittest.main()
