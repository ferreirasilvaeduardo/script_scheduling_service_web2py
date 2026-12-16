# -*- coding: utf-8 -*-
"""Contrato do repositorio de parametros CSV."""
from tests.support import _testenv  # noqa: F401

import unittest
from unittest import mock

from sss.core import security
from sss.persistence import repo_factory
from sss.persistence.oracle import param_records as oracle_param_records
from sss.persistence.repo_errors import RepoConflict, RepoNotFound, RepoViolation


class TestParamRecordsRepo(unittest.TestCase):

    def setUp(self):
        patcher = mock.patch.object(security, "ITERATIONS", 1000)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.dict("os.environ", {repo_factory.ENV_DEV_PASSWORD: "senha-teste-123"})
        patcher.start()
        self.addCleanup(patcher.stop)
        repo_factory.configure({"app": {"data_backend": "FAKE"}})
        repo_factory.reset_singletons()
        self.addCleanup(repo_factory.configure, None)
        self.addCleanup(repo_factory.reset_singletons)
        self.repo = repo_factory.get("param_records")
        self.store = repo_factory._fake_store
        self.store.param_records.clear()
        self.store.audit.clear()

    def test_crud_order_and_audit(self):
        audit = {"actor": "admin", "action": "CREATE"}
        first = self.repo.insert({"group_code": "B", "sort_order": 2}, audit=audit)
        second = self.repo.insert({"group_code": "A", "sort_order": 1}, actor="admin")
        self.assertEqual([row["id"] for row in self.repo.list_active_ordered()],
                         [second["id"], first["id"]])
        changed = self.repo.set_active(first["id"], "N", actor="admin")
        self.assertEqual(changed["updated_by"], "admin")
        self.assertEqual(len(self.repo.list_active_ordered()), 1)
        self.repo.delete(first["id"], actor="admin")
        self.assertIsNone(self.repo.get(first["id"]))
        self.assertEqual(next(iter(self.store.audit.values()))["entity"], "tbsss_param_records")
        with self.assertRaises(RepoNotFound):
            self.repo.delete(first["id"], actor="admin")

    def test_actor_and_constraints(self):
        with self.assertRaises(RepoViolation):
            self.repo.insert({"group_code": "A"})
        with self.assertRaises(RepoViolation):
            self.repo.insert({"group_code": "A", "active": "X"}, actor="admin")
        self.assertEqual(self.repo.list()["total"], 0)

    def test_invalid_audit_does_not_persist_record(self):
        audit = {"actor": "admin", "action": "CREATE", "detail": "x" * 1001}
        with self.assertRaises(RepoViolation):
            self.repo.insert({"group_code": "A"}, audit=audit)
        self.assertEqual(self.repo.list()["total"], 0)

    def test_update_rejects_stale_values(self):
        record = self.repo.insert({"group_code": "A", "val_01": "original"}, actor="admin")
        self.repo.update(record["id"], {"val_01": "novo"}, actor="admin")
        with self.assertRaises(RepoConflict):
            self.repo.update(record["id"], {"val_01": "antigo"},
                             expected={"val_01": "original"}, actor="admin")
        self.assertEqual(self.repo.get(record["id"])["val_01"], "novo")

    def test_oracle_uses_lock_and_pagination(self):
        with open(oracle_param_records.__file__, encoding="utf-8") as handle:
            source = handle.read()
        self.assertIn("FOR UPDATE WAIT 5", source)
        self.assertIn("ROWNUM", source)
        self.assertNotIn("FETCH FIRST", source)

    def test_oracle_rejects_stale_values_under_lock(self):
        repo = object.__new__(oracle_param_records.RepoParamRecordsOracle)
        repo._tbl = "owner.tbsdev_param_records"
        cursor = mock.Mock()
        values = {"id": 1, "group_code": "A", "active": "Y", "sort_order": 0,
                  "val_01": "novo"}
        cursor.fetchone.return_value = tuple(values.get(col) for col in oracle_param_records._COLS)
        connection = mock.Mock()
        connection.cursor.return_value = cursor
        transaction = mock.MagicMock()
        transaction.__enter__.return_value = connection
        with mock.patch.object(repo, "write_transaction", return_value=transaction):
            with self.assertRaises(RepoConflict):
                repo.update(1, {"val_01": "antigo"}, actor="admin",
                            expected={"val_01": "original"})
        self.assertIn("FOR UPDATE WAIT 5", cursor.execute.call_args[0][0])
        self.assertEqual(cursor.execute.call_count, 1)
