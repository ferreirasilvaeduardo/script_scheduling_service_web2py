# -*- coding: utf-8 -*-
"""Testes unitarios do repositorio de Diretorios de Upload (FAKE e SQL Oracle 11gR2)."""
from tests.support import _testenv  # noqa: F401

import inspect
import os
import unittest
from unittest import mock

from sss.core import security
from sss.persistence import repo_factory
from sss.persistence.contracts import repo_upload_dirs
from sss.persistence.oracle import upload_dirs as oracle_upload_dirs
from sss.persistence.repo_errors import RepoConflict, RepoNotFound, RepoViolation


class TestRepoUploadDirsFake(unittest.TestCase):
    """Testa CRUD, constraints, list_active e auditoria em RepoUploadDirsFake."""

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
        self.repo = repo_factory.get("upload_dirs")
        self.audit_repo = repo_factory.get("audit")

    def test_update_tem_expected_como_ultimo_parametro(self) -> None:
        # O FAKE vem do repo_factory (type(self.repo)): mesma ordem do contrato e do Oracle.
        params = list(inspect.signature(type(self.repo).update).parameters)
        self.assertEqual(params[-3:], ["audit", "actor", "expected"])

    def test_seed_e_list_active(self) -> None:
        active = self.repo.list_active()
        self.assertEqual([r["code"] for r in active], ["CARGA_FISCAL"])
        page = self.repo.list(filters={"code": "CARGA"}, page=1, size=10)
        self.assertEqual(page["total"], 1)
        self.assertEqual(self.repo.get_by_code("CARGA_FISCAL")["id"], active[0]["id"])

    def test_insert_update_duplicidade_e_auditoria(self) -> None:
        created = self.repo.insert(
            {
                "code": "TABELAS_NGIN",
                "name": "Tabelas NGIN",
                "path": "/var/shared/ngin",
                "allow_upload": "Y",
                "allow_download": "Y",
                "allow_delete": "N",
                "active": "Y",
            },
            audit={"actor": "admin", "ip": "127.0.0.1", "action": "CREATE", "detail": "novo"},
        )
        self.assertIsNotNone(created["id"])
        self.assertEqual(created["created_by"], "admin")

        with self.assertRaises(RepoViolation) as ctx:
            self.repo.insert(
                {
                    "code": "TABELAS_NGIN",
                    "name": "Duplicado",
                    "path": "/var/shared/ngin2",
                    "allow_upload": "Y",
                    "allow_download": "Y",
                    "allow_delete": "N",
                    "active": "Y",
                },
                actor="admin",
            )
        self.assertEqual(ctx.exception.constraint, "uk_tbsss_upl_code")

        with self.assertRaises(RepoViolation) as ctx_ck:
            self.repo.insert(
                {
                    "code": "1invalido",
                    "name": "Ruim",
                    "path": "/tmp/x",
                    "allow_upload": "Y",
                    "allow_download": "Y",
                    "allow_delete": "N",
                    "active": "Y",
                },
                actor="admin",
            )
        self.assertEqual(ctx_ck.exception.constraint, "ck_tbsss_upl_code")

        updated = self.repo.update(
            created["id"],
            {
                "code": "TABELAS_NGIN",
                "name": "Tabelas NGIN v2",
                "path": "/var/shared/ngin_v2",
                "allow_upload": "N",
                "allow_download": "Y",
                "allow_delete": "Y",
                "active": "N",
            },
            audit={"actor": "admin", "ip": "127.0.0.1", "action": "DEACTIVATE", "detail": "off"},
        )
        self.assertEqual(updated["active"], "N")
        self.assertEqual(updated["updated_by"], "admin")
        self.assertEqual([r["code"] for r in self.repo.list_active()], ["CARGA_FISCAL"])

        self.repo.register_operation_audit(
            created["id"],
            "op.prod",
            "10.0.0.1",
            repo_upload_dirs.ACTION_UPLOAD_FILE,
            "dir=TABELAS_NGIN arquivo=a.csv",
        )
        actions = [a["action"] for a in self.audit_repo.list(page=1, size=50)["items"]]
        self.assertIn("CREATE", actions)
        self.assertIn("DEACTIVATE", actions)
        self.assertIn(repo_upload_dirs.ACTION_UPLOAD_FILE, actions)

    def test_update_com_expected_confere_a_linha_atual(self) -> None:
        created = self.repo.insert(
            {
                "code": "LOTE_EXPECTED", "name": "Lote", "path": "/var/shared/lote_expected",
                "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N", "active": "Y",
            },
            actor="admin",
        )
        fields = ("code", "name", "path", "allow_upload", "allow_download", "allow_delete",
                  "active")
        lido = dict((f, created[f]) for f in fields)

        # expected igual a linha: grava
        v2 = self.repo.update(created["id"], {"name": "Lote v2"}, expected=lido, actor="admin")
        self.assertEqual(v2["name"], "Lote v2")

        # expected antigo (outra operacao gravou antes): RepoConflict, sem gravar nem auditar
        antes_audit = self.audit_repo.list(page=1, size=200)["total"]
        with self.assertRaises(RepoConflict) as ctx:
            self.repo.update(
                created["id"], {"name": "Lote v3"}, expected=lido,
                audit={"actor": "admin", "ip": "127.0.0.1", "action": "UPDATE", "detail": "x"},
            )
        self.assertIn("name", str(ctx.exception))
        self.assertEqual(self.repo.get(created["id"])["name"], "Lote v2")
        self.assertEqual(self.audit_repo.list(page=1, size=200)["total"], antes_audit)

        # sem expected: comportamento anterior (grava direto)
        v4 = self.repo.update(created["id"], {"name": "Lote v4"}, actor="admin")
        self.assertEqual(v4["name"], "Lote v4")

    def test_update_inexistente_levanta_not_found(self) -> None:
        with self.assertRaises(RepoNotFound):
            self.repo.update(
                99999,
                {
                    "code": "X1",
                    "name": "X",
                    "path": "/tmp/x",
                    "allow_upload": "Y",
                    "allow_download": "Y",
                    "allow_delete": "N",
                    "active": "Y",
                },
                actor="admin",
            )

    def test_code_aceita_ate_500_caracteres_e_recusa_acima(self) -> None:
        long_code = "SSS_ENTRADA_" + ("A" * 488)
        self.assertEqual(len(long_code), 500)
        created = self.repo.insert(
            {
                "code": long_code,
                "name": "Codigo Longo",
                "path": "/tmp/longo",
                "allow_upload": "Y",
                "allow_download": "Y",
                "allow_delete": "N",
                "active": "Y",
            },
            actor="admin",
        )
        self.assertEqual(created["code"], long_code)
        with self.assertRaises(RepoViolation) as ctx_over:
            self.repo.insert(
                {
                    "code": long_code + "B",
                    "name": "Estoura",
                    "path": "/tmp/estoura",
                    "allow_upload": "Y",
                    "allow_download": "Y",
                    "allow_delete": "N",
                    "active": "Y",
                },
                actor="admin",
            )
        self.assertEqual(ctx_over.exception.constraint, "ck_tbsss_upl_code")


class TestRepoUploadDirsOracleStructure(unittest.TestCase):
    """Confere existencia da classe Oracle 11gR2 e conformidade do SQL no modulo."""

    def test_oracle_repo_herda_contrato_e_usa_11g(self) -> None:
        self.assertTrue(
            issubclass(oracle_upload_dirs.RepoUploadDirsOracle, repo_upload_dirs.RepoUploadDirs)
        )
        with open(oracle_upload_dirs.__file__, "r", encoding="utf-8") as handle:
            src = handle.read()
        self.assertIn("FOR UPDATE WAIT 5", src)
        # A versao otimista e conferida com a linha travada, antes do UPDATE (ADMIN_CRUD).
        update_src = src[src.index("    def update("):]
        update_src = update_src[:update_src.index("\n    def ", 1)]
        self.assertIn("expected", update_src)
        # expected e o ultimo parametro (como no param_records): audit posicional segue valido.
        for repo_cls in (repo_upload_dirs.RepoUploadDirs, oracle_upload_dirs.RepoUploadDirsOracle):
            params = list(inspect.signature(repo_cls.update).parameters)
            self.assertEqual(params[-3:], ["audit", "actor", "expected"], repo_cls)
        self.assertLess(update_src.index("FOR UPDATE WAIT 5"),
                        update_src.index("_check_expected("))
        self.assertLess(update_src.index("_check_expected("), update_src.index('"UPDATE "'))
        self.assertIn("ROWNUM", src)
        self.assertNotIn("FETCH FIRST", src)


if __name__ == "__main__":
    unittest.main()
