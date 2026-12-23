# -*- coding: utf-8 -*-
"""Testes unitarios de sss.platform.input_area (criacao idempotente de script_<id>/)."""
from tests.support import _testenv  # noqa: F401

import os
import shutil
import stat
import tempfile
import unittest

from sss.platform import input_area


class TestInputArea(unittest.TestCase):

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="sss_input_area_"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.base = os.path.join(self.root, "inputs")

    def test_script_dir_name_valida_id_positivo(self):
        self.assertEqual(input_area.script_dir_name(1), "script_1")
        self.assertEqual(input_area.script_dir_name(42), "script_42")
        self.assertEqual(input_area.script_dir_name("7"), "script_7")
        for bad in (None, "", "0", 0, -1, True, False, "1/2", "../1", "abc", 10 ** 10):
            with self.assertRaises(input_area.InputAreaError):
                input_area.script_dir_name(bad)

    def test_script_input_path_sem_tocar_em_disco(self):
        self.assertIsNone(input_area.script_input_path(None, 5))
        self.assertIsNone(input_area.script_input_path("", 5))
        path = input_area.script_input_path(self.base, 12)
        self.assertEqual(path, os.path.join(self.base, "script_12"))
        self.assertFalse(os.path.exists(self.base))
        with self.assertRaises(input_area.InputAreaError):
            input_area.script_input_path("var/inputs", 12)

    def test_ensure_cria_com_0750_sob_umask_077_e_e_idempotente(self):
        prev_umask = os.umask(0o077)
        try:
            path1, created1 = input_area.ensure_script_input_dir(self.base, 15)
        finally:
            os.umask(prev_umask)
        expected = os.path.join(self.base, "script_15")
        self.assertTrue(created1)
        self.assertEqual(path1, expected)
        self.assertTrue(os.path.isdir(expected))
        self.assertEqual(stat.S_IMODE(os.stat(self.base).st_mode), 0o750)
        self.assertEqual(stat.S_IMODE(os.stat(expected).st_mode), 0o750)

        # Conteudo existente preservado na segunda chamada (idempotente).
        marker = os.path.join(expected, "dados.csv")
        with open(marker, "w", encoding="utf-8") as handle:
            handle.write("ok\n")
        path2, created2 = input_area.ensure_script_input_dir(self.base, 15)
        self.assertFalse(created2)
        self.assertEqual(path2, expected)
        self.assertTrue(os.path.isfile(marker))

    def test_recusa_base_relativa_restrita_ou_nao_diretorio(self):
        with self.assertRaises(input_area.InputAreaError):
            input_area.ensure_script_input_dir("var/inputs", 1)
        for bad_base in (
            "/",
            "/etc/sss_in",
            input_area.APP_DIR,
            os.path.join(input_area.APP_DIR, "src", "inputs"),
            os.path.join(input_area.APP_DIR, "var"),
            os.path.join(input_area.APP_DIR, "var", "agente0001", "inputs"),
            os.path.join(input_area.APP_DIR, "var", "web0001", "inputs"),
            os.path.join(input_area.APP_DIR, "var", "update"),
        ):
            self.assertFalse(input_area.is_safe_target(bad_base), bad_base)
            with self.assertRaises(input_area.InputAreaError):
                input_area.ensure_script_input_dir(bad_base, 1)

        self.assertTrue(
            input_area.is_safe_target(os.path.join(input_area.APP_DIR, "var", "inputs"))
        )

        file_as_base = os.path.join(self.root, "arquivo_base")
        with open(file_as_base, "w", encoding="utf-8") as handle:
            handle.write("x")
        with self.assertRaises(input_area.InputAreaError):
            input_area.ensure_script_input_dir(file_as_base, 1)

    def test_recusa_symlink_e_arquivo_regular_no_alvo_script_id(self):
        os.makedirs(self.base, 0o750)
        outside = os.path.join(self.root, "fora")
        os.makedirs(outside, 0o750)
        os.symlink(outside, os.path.join(self.base, "script_9"))
        with self.assertRaises(input_area.InputAreaError):
            input_area.ensure_script_input_dir(self.base, 9)

        reg_file = os.path.join(self.base, "script_10")
        with open(reg_file, "w", encoding="utf-8") as handle:
            handle.write("nao sou pasta")
        with self.assertRaises(input_area.InputAreaError):
            input_area.ensure_script_input_dir(self.base, 10)

        link_to_etc = os.path.join(self.root, "link_etc")
        os.symlink("/etc", link_to_etc)
        with self.assertRaises(input_area.InputAreaError):
            input_area.ensure_script_input_dir(link_to_etc, 11)


if __name__ == "__main__":
    unittest.main()
