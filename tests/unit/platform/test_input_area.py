# -*- coding: utf-8 -*-
"""Testes unitarios de sss.platform.input_area (criacao e explorador de script_<id>/)."""
from tests.support import _testenv  # noqa: F401

import hashlib
import io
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

    def test_validate_entry_name_e_normalize_subpath(self):
        self.assertEqual(input_area.validate_entry_name("lote_01.csv"), "lote_01.csv")
        for bad in ("", " ", ".", "..", "a/b", "a\\b", "a\x00b", "a\nb",
                    ".sss_upload_tmp.abc", "x" * 256):
            with self.assertRaises(input_area.InvalidName):
                input_area.validate_entry_name(bad)
        self.assertEqual(input_area.normalize_subpath(None), ())
        self.assertEqual(input_area.normalize_subpath(" /a/b/ "), ("a", "b"))
        for bad_sub in ("../fora", "a/../b", "a\\b", "a//b"):
            with self.assertRaises(input_area.InputAreaError):
                input_area.normalize_subpath(bad_sub)
        deep = "/".join("n%d" % i for i in range(input_area.MAX_SUBPATH_DEPTH + 1))
        with self.assertRaises(input_area.DepthExceeded):
            input_area.normalize_subpath(deep)

    def test_explorador_mkdir_upload_list_open_zip_e_delete(self):
        script_dir, _created = input_area.ensure_script_input_dir(self.base, 3)
        sub_path = input_area.create_folder(script_dir, None, "lote_2026")
        self.assertTrue(os.path.isdir(sub_path))
        self.assertEqual(stat.S_IMODE(os.stat(sub_path).st_mode), 0o750)
        with self.assertRaises(input_area.FileExists):
            input_area.create_folder(script_dir, None, "lote_2026")

        payload = b"id;valor\n1;100\n"
        size, digest, replaced = input_area.write_file(
            script_dir, "lote_2026", "dados.csv", io.BytesIO(payload), 1024, replace=False
        )
        self.assertEqual(size, len(payload))
        self.assertEqual(digest, hashlib.sha256(payload).hexdigest())
        self.assertFalse(replaced)
        written = os.path.join(script_dir, "lote_2026", "dados.csv")
        self.assertEqual(stat.S_IMODE(os.stat(written).st_mode), 0o640)

        with self.assertRaises(input_area.FileExists):
            input_area.write_file(
                script_dir, "lote_2026", "dados.csv", io.BytesIO(b"novo"), 1024, replace=False
            )

        size2, _d2, replaced2 = input_area.write_file(
            script_dir, "lote_2026", "dados.csv", io.BytesIO(b"novo"), 1024, replace=True
        )
        self.assertEqual(size2, 4)
        self.assertTrue(replaced2)

        with self.assertRaises(input_area.TooLarge):
            input_area.write_file(
                script_dir, "lote_2026", "grande.bin", io.BytesIO(b"0123456789"), 5, replace=False
            )
        # Nenhum arquivo temporario deixado para tras.
        self.assertFalse(
            any(n.startswith(input_area.TMP_PREFIX) for n in os.listdir(sub_path))
        )

        # Arquivo temporario e ignorado na listagem e na arvore ZIP.
        with open(os.path.join(script_dir, ".sss_upload_tmp.temp"), "wb") as fh:
            fh.write(b"tmp")
        folders, files = input_area.list_dir(script_dir)
        self.assertEqual([f.name for f in folders], ["lote_2026"])
        self.assertEqual(files, [])

        handle, fsize = input_area.open_file(script_dir, "lote_2026", "dados.csv")
        with handle:
            self.assertEqual(fsize, 4)
            self.assertEqual(handle.read(), b"novo")

        tree = list(input_area.tree_files(script_dir))
        self.assertEqual([rel for _p, rel in tree], ["lote_2026/dados.csv"])

        was_dir, removed_bytes = input_area.delete_entry(script_dir, "lote_2026", "dados.csv")
        self.assertFalse(was_dir)
        self.assertEqual(removed_bytes, 4)
        was_dir2, _b2 = input_area.delete_entry(script_dir, None, "lote_2026")
        self.assertTrue(was_dir2)
        self.assertFalse(os.path.exists(sub_path))

    def test_profundidade_maxima_no_mkdir(self):
        script_dir, _created = input_area.ensure_script_input_dir(self.base, 4)
        cur = ""
        for idx in range(input_area.MAX_SUBPATH_DEPTH):
            name = "p%d" % idx
            input_area.create_folder(script_dir, cur or None, name)
            cur = ("%s/%s" % (cur, name)) if cur else name
        with self.assertRaises(input_area.DepthExceeded):
            input_area.create_folder(script_dir, cur, "extra")

    def test_symlinks_bloqueados_na_area_e_delete_remove_so_o_link(self):
        script_dir, _created = input_area.ensure_script_input_dir(self.base, 8)
        outside_dir = os.path.join(self.root, "externo")
        os.makedirs(outside_dir, 0o750)
        outside_file = os.path.join(outside_dir, "segredo.txt")
        with open(outside_file, "w", encoding="utf-8") as fh:
            fh.write("intacto")

        link_dir = os.path.join(script_dir, "atalho_dir")
        link_file = os.path.join(script_dir, "atalho.txt")
        os.symlink(outside_dir, link_dir)
        os.symlink(outside_file, link_file)

        # Listagem e arvore ZIP ignoram symlinks.
        folders, files = input_area.list_dir(script_dir)
        self.assertEqual(folders, [])
        self.assertEqual(files, [])
        self.assertEqual(list(input_area.tree_files(script_dir)), [])

        # Navegar, ler ou sobrescrever symlink e recusado.
        with self.assertRaises(input_area.InputAreaError):
            input_area.resolve_target(script_dir, "atalho_dir")
        with self.assertRaises(input_area.InputAreaError):
            input_area.open_file(script_dir, None, "atalho.txt")
        with self.assertRaises(input_area.InputAreaError):
            input_area.write_file(
                script_dir, None, "atalho.txt", io.BytesIO(b"x"), 1024, replace=True
            )

        # Excluir um symlink remove apenas o link e preserva o arquivo externo.
        was_dir, removed = input_area.delete_entry(script_dir, None, "atalho.txt")
        self.assertFalse(was_dir)
        self.assertEqual(removed, 0)
        self.assertFalse(os.path.lexists(link_file))
        self.assertTrue(os.path.isfile(outside_file))
        with open(outside_file, "r", encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "intacto")


if __name__ == "__main__":
    unittest.main()
