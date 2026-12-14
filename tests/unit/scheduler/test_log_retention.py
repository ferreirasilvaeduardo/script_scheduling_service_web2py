# -*- coding: utf-8 -*-
"""Testes unitarios da retencao de logs em disco (Fase 4: log_retention_days = 730)."""
from tests.support import _testenv  # noqa: F401

import os
import shutil
import tempfile
import unittest

from sss.scheduler import executor


class TestLogRetention(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="sss_log_ret_")
        self.base = os.path.join(self.tmp, "logs")
        os.makedirs(self.base)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _touch_log(self, env_dir, script_dir, name, mtime):
        folder = os.path.join(self.base, env_dir, script_dir, "2024", "01", "10", "08", "00")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, "wb") as f:
            f.write(b"ok\n")
        os.utime(path, (mtime, mtime))
        return path

    def test_purges_expired_logs_for_served_envs_and_protects_active_and_internal(self):
        now_wall = 2000000000.0
        old_mtime = now_wall - (731 * 86400.0)
        fresh_mtime = now_wall - (100 * 86400.0)

        p_old = self._touch_log("gfpreprod", "carga", "ticket_101_55.log", old_mtime)
        p_active = self._touch_log("gfpreprod", "carga", "ticket_102_56.log", old_mtime)
        p_fresh = self._touch_log("gfpreprod", "carga2", "ticket_103_57.log", fresh_mtime)
        p_other_env = self._touch_log("clone2", "carga", "ticket_104_58.log", old_mtime)
        p_internal = os.path.join(
            self.base, "internal", "app", "agente0001", "2024", "01", "10", "08", "00",
            "sss_scheduler_99.log",
        )
        os.makedirs(os.path.dirname(p_internal), exist_ok=True)
        with open(p_internal, "wb") as f:
            f.write(b"internal\n")
        os.utime(p_internal, (old_mtime, old_mtime))

        removed = executor.purge_expired_log_dirs(
            self.base,
            ["gfpreprod", "internal"],
            retention_days=730,
            now_wall=now_wall,
            active_ticket_ids=[102],
        )
        self.assertEqual(removed, [101])
        self.assertFalse(os.path.exists(p_old))
        self.assertTrue(os.path.exists(p_active))
        self.assertTrue(os.path.exists(p_fresh))
        self.assertTrue(os.path.exists(p_other_env))
        self.assertTrue(os.path.exists(p_internal))

    def test_prunes_empty_parent_dirs_and_ignores_symlinks(self):
        now_wall = 2000000000.0
        old_mtime = now_wall - (800 * 86400.0)
        p_old = self._touch_log("gfpreprod", "only_old", "ticket_201_10.log", old_mtime)

        outside = os.path.join(self.tmp, "fora.log")
        with open(outside, "wb") as f:
            f.write(b"keep\n")
        sym_dir = os.path.join(self.base, "gfpreprod", "sym_scr", "2024", "01", "10", "08", "00")
        os.makedirs(sym_dir, exist_ok=True)
        sym_file = os.path.join(sym_dir, "ticket_202_11.log")
        os.symlink(outside, sym_file)

        removed = executor.purge_expired_log_dirs(
            self.base, ["gfpreprod"], retention_days=730, now_wall=now_wall
        )
        self.assertEqual(removed, [201])
        self.assertFalse(os.path.exists(p_old))
        self.assertFalse(os.path.exists(os.path.join(self.base, "gfpreprod", "only_old")))
        self.assertTrue(os.path.exists(outside))
        self.assertTrue(os.path.islink(sym_file))


if __name__ == "__main__":
    unittest.main()
