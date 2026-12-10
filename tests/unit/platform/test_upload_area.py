# -*- coding: utf-8 -*-
"""Testes unitarios de sss.platform.upload_area (Fase 2)."""
from tests.support import _testenv  # noqa: F401

import io
import os
import shutil
import tempfile
import unittest

from sss.platform import upload_area


class TestUploadArea(unittest.TestCase):
    """Cobre validacao de pasta, traversal, symlinks, criacao, upload atomico e exclusao."""

    def setUp(self) -> None:
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="sss_upl_area_"))
        self.area = os.path.join(self.root, "carga")
        os.mkdir(self.area, 0o750)

    def tearDown(self) -> None:
        for base, dirs, _files in os.walk(self.root):
            for name in dirs:
                try:
                    os.chmod(os.path.join(base, name), 0o750)
                except OSError:
                    pass
        shutil.rmtree(self.root, ignore_errors=True)

    def test_validate_dir_existencia_e_permissoes(self) -> None:
        self.assertIsNone(upload_area.validate_dir(self.area, need_write=True))
        self.assertEqual(
            upload_area.validate_dir(os.path.join(self.root, "inexistente"), need_write=False),
            "NOT_FOUND",
        )
        if os.geteuid() != 0:
            ro = os.path.join(self.root, "somente_leitura")
            os.mkdir(ro, 0o550)
            self.assertIsNone(upload_area.validate_dir(ro, need_write=False))
            self.assertEqual(upload_area.validate_dir(ro, need_write=True), "NO_WRITE")

    def test_validate_entry_name_e_normalize_subpath(self) -> None:
        self.assertEqual(
            upload_area.validate_entry_name("  relatorio_01.csv  "), "relatorio_01.csv"
        )
        for bad in ("", " ", ".", "..", "a/b", "a\\b", "a\nb", ".sss_upload_tmp.abc"):
            with self.assertRaises(upload_area.InvalidName):
                upload_area.validate_entry_name(bad)
        self.assertEqual(upload_area.normalize_subpath(""), ())
        self.assertEqual(upload_area.normalize_subpath("/2026/12/lote/"), ("2026", "12", "lote"))
        for bad_sub in ("..", "a/../b", "a//b", "a\\b"):
            with self.assertRaises(upload_area.AreaError):
                upload_area.normalize_subpath(bad_sub)

    def test_resolve_target_bloqueia_symlink_e_traversal(self) -> None:
        outside = os.path.join(self.root, "fora")
        os.mkdir(outside, 0o750)
        os.symlink(outside, os.path.join(self.area, "atalho"))
        with self.assertRaises(upload_area.AreaError):
            upload_area.resolve_target(self.area, "atalho")
        with self.assertRaises(upload_area.AreaError):
            upload_area.resolve_target(self.area, "../fora")
        target, parts = upload_area.resolve_target(self.area, "")
        self.assertEqual(target, os.path.realpath(self.area))
        self.assertEqual(parts, ())

    def test_create_folder_list_dir_e_ignora_tmp_e_symlinks(self) -> None:
        upload_area.create_folder(self.area, "", "sub1")
        with self.assertRaises(upload_area.FileExists):
            upload_area.create_folder(self.area, "", "sub1")
        with open(os.path.join(self.area, "a.txt"), "wb") as handle:
            handle.write(b"abc")
        with open(os.path.join(self.area, ".sss_upload_tmp.1234"), "wb") as handle:
            handle.write(b"tmp")
        os.symlink(os.path.join(self.area, "a.txt"), os.path.join(self.area, "link.txt"))
        folders, files = upload_area.list_dir(self.area, "")
        self.assertEqual([e.name for e in folders], ["sub1"])
        self.assertEqual([(e.name, e.size) for e in files], [("a.txt", 3)])

    def test_write_file_atomico_sobrescrita_limite_e_limpeza_em_falha(self) -> None:
        size, digest, replaced = upload_area.write_file(
            self.area, "", "dados.csv", io.BytesIO(b"linha1\n"), 1024, replace=False
        )
        self.assertEqual(size, 7)
        self.assertEqual(len(digest), 64)
        self.assertFalse(replaced)
        self.assertEqual(os.listdir(self.area), ["dados.csv"])

        with self.assertRaises(upload_area.FileExists):
            upload_area.write_file(
                self.area, "", "dados.csv", io.BytesIO(b"novo"), 1024, replace=False
            )

        size2, _d2, replaced2 = upload_area.write_file(
            self.area, "", "dados.csv", io.BytesIO(b"novo-conteudo"), 1024, replace=True
        )
        self.assertEqual(size2, 13)
        self.assertTrue(replaced2)

        with self.assertRaises(upload_area.TooLarge):
            upload_area.write_file(
                self.area, "", "grande.bin", io.BytesIO(b"x" * 20), 10, replace=False
            )
        # Nenhum .sss_upload_tmp.* residual apos falha
        self.assertEqual(os.listdir(self.area), ["dados.csv"])

    def test_open_file_tree_files_e_delete_entry(self) -> None:
        upload_area.create_folder(self.area, "", "lote")
        upload_area.write_file(
            self.area, "lote", "f1.txt", io.BytesIO(b"12345"), 1024, replace=False
        )
        handle, size = upload_area.open_file(self.area, "lote", "f1.txt")
        with handle:
            self.assertEqual(size, 5)
            self.assertEqual(handle.read(), b"12345")

        tree = list(upload_area.tree_files(self.area, ""))
        self.assertEqual([rel for _full, rel in tree], ["lote/f1.txt"])

        was_dir, removed_bytes = upload_area.delete_entry(self.area, "lote", "f1.txt")
        self.assertFalse(was_dir)
        self.assertEqual(removed_bytes, 5)

        upload_area.write_file(
            self.area, "lote", "f2.txt", io.BytesIO(b"ab"), 1024, replace=False
        )
        was_dir2, removed_bytes2 = upload_area.delete_entry(self.area, "", "lote")
        self.assertTrue(was_dir2)
        self.assertEqual(removed_bytes2, 2)
        self.assertEqual(os.listdir(self.area), [])


if __name__ == "__main__":
    unittest.main()
