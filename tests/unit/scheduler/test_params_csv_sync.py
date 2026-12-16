# -*- coding: utf-8 -*-
"""Sincronizacao e retencao de parametros CSV."""
from tests.support import _testenv  # noqa: F401

import csv
import io
import os
import stat
import tempfile
import unittest
from unittest import mock

from sss.platform import os_platform
from sss.scheduler import params_csv_sync


class TestParamsCsvSync(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = self.tmp.name
        self.records = [
            {"id": 2, "group_code": "B", "sort_order": 0, "val_01": '"valor"'},
            {"id": 1, "group_code": "A", "sort_order": 1, "val_01": "ação"},
        ]

    def test_create_noop_and_backup(self):
        first = params_csv_sync.sync_params_csv_file(self.directory, self.records, pid=42)
        self.assertTrue(first.changed)
        self.assertEqual(stat.S_IMODE(os.stat(first.file_path).st_mode), 0o600)
        with open(first.file_path, encoding="utf-8") as handle:
            previous = handle.read()
        rows = list(csv.DictReader(io.StringIO(previous), delimiter="|"))
        self.assertEqual([row["group_code"] for row in rows], ["A", "B"])
        self.assertEqual(rows[1]["val_01"], '"valor"')
        with mock.patch.object(os_platform, "write_text_restricted") as write:
            unchanged = params_csv_sync.sync_params_csv_file(self.directory, self.records)
        self.assertFalse(unchanged.changed)
        write.assert_not_called()
        changed = params_csv_sync.sync_params_csv_file(self.directory, self.records[:1], pid=42)
        self.assertTrue(changed.changed)
        self.assertEqual(stat.S_IMODE(os.stat(changed.backup_path).st_mode), 0o600)
        with open(changed.backup_path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), previous)

    def test_backup_failure_preserves_file(self):
        first = params_csv_sync.sync_params_csv_file(self.directory, self.records)
        with open(first.file_path, encoding="utf-8") as handle:
            previous = handle.read()
        with mock.patch.object(os_platform, "write_text_restricted", side_effect=OSError("erro")):
            with self.assertLogs("sss_scheduler", level="ERROR"):
                result = params_csv_sync.sync_params_csv_file(self.directory, [])
        self.assertIsNotNone(result.error)
        with open(first.file_path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), previous)

    def test_backup_directory_failure_preserves_file(self):
        first = params_csv_sync.sync_params_csv_file(self.directory, self.records)
        with open(first.file_path, encoding="utf-8") as handle:
            previous = handle.read()
        with open(os.path.join(self.directory, ".bkp"), "w") as handle:
            handle.write("blocked")
        with self.assertLogs("sss_scheduler", level="ERROR"):
            result = params_csv_sync.sync_params_csv_file(self.directory, [])
        self.assertIsNotNone(result.error)
        with open(first.file_path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), previous)

    def test_retention_ignores_upload_backups(self):
        directory = os.path.join(self.directory, ".bkp")
        os.mkdir(directory)
        names = ["params_20261201_000000_1.csv", "params_20261202_000000_1.csv",
                 "upload_dirs_20261201_000000_1.env"]
        for name in names:
            with open(os.path.join(directory, name), "w") as handle:
                handle.write(name)
        self.assertEqual(params_csv_sync.prune_backups(directory, 1), 1)
        self.assertEqual(sorted(os.listdir(directory)), sorted(names[1:]))
