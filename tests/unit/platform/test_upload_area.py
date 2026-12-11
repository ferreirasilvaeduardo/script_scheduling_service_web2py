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

    def test_validate_dir_existencia_seguranca_e_permissoes(self) -> None:
        self.assertIsNone(upload_area.validate_dir(self.area, need_write=True))
        self.assertEqual(
            upload_area.validate_dir(os.path.join(self.root, "inexistente"), need_write=False),
            "NOT_FOUND",
        )
        self.assertEqual(upload_area.validate_dir("/etc", need_write=False), "FORBIDDEN")
        link_etc = os.path.join(self.root, "link_etc")
        os.symlink("/etc", link_etc)
        self.assertEqual(upload_area.validate_dir(link_etc, need_write=False), "FORBIDDEN")

        link_valid = os.path.join(self.root, "link_valido")
        os.symlink(self.area, link_valid)
        self.assertIsNone(upload_area.validate_dir(link_valid, need_write=True))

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

    def test_resolve_target_permite_symlink_seguro_e_bloqueia_traversal_e_restritos(self) -> None:
        outside = os.path.join(self.root, "fora")
        os.mkdir(outside, 0o750)
        os.symlink(outside, os.path.join(self.area, "atalho"))
        os.symlink("/etc", os.path.join(self.area, "link_sistema"))
        os.symlink(os.path.join(upload_area.APP_DIR, "src"), os.path.join(self.area, "link_app"))

        target_link, parts_link = upload_area.resolve_target(self.area, "atalho")
        self.assertEqual(target_link, os.path.realpath(outside))
        self.assertEqual(parts_link, ("atalho",))

        with self.assertRaises(upload_area.AreaError):
            upload_area.resolve_target(self.area, "../fora")
        with self.assertRaises(upload_area.AreaError):
            upload_area.resolve_target(self.area, "link_sistema")
        with self.assertRaises(upload_area.AreaError):
            upload_area.resolve_target(self.area, "link_app")
        target, parts = upload_area.resolve_target(self.area, "")
        self.assertEqual(target, os.path.realpath(self.area))
        self.assertEqual(parts, ())

    def test_create_folder_list_dir_com_symlinks_seguros_e_filtros(self) -> None:
        upload_area.create_folder(self.area, "", "sub1")
        with self.assertRaises(upload_area.FileExists):
            upload_area.create_folder(self.area, "", "sub1")
        with open(os.path.join(self.area, "a.txt"), "wb") as handle:
            handle.write(b"abc")
        with open(os.path.join(self.area, ".sss_upload_tmp.1234"), "wb") as handle:
            handle.write(b"tmp")
        outside_dir = os.path.join(self.root, "negocio_ext")
        os.mkdir(outside_dir, 0o750)
        outside_file = os.path.join(outside_dir, "remessa.csv")
        with open(outside_file, "wb") as handle:
            handle.write(b"12345")
        os.symlink(outside_dir, os.path.join(self.area, "link_dir"))
        os.symlink(outside_file, os.path.join(self.area, "link.txt"))
        os.symlink(os.path.join(self.root, "nao_existe"), os.path.join(self.area, "quebrado"))
        os.symlink("/etc", os.path.join(self.area, "etc_link"))
        os.symlink("/etc/hosts", os.path.join(self.area, "hosts_link"))

        folders, files = upload_area.list_dir(self.area, "")
        self.assertEqual([e.name for e in folders], ["link_dir", "sub1"])
        self.assertEqual([(e.name, e.size) for e in files], [("a.txt", 3), ("link.txt", 5)])

    def test_symlinks_diretorio_e_arquivo_operacoes_e_exclusao_segura(self) -> None:
        outside_dir = os.path.join(self.root, "externo_negocio")
        os.mkdir(outside_dir, 0o750)
        outside_file = os.path.join(self.root, "original.txt")
        with open(outside_file, "wb") as handle:
            handle.write(b"conteudo-externo")
        os.symlink(outside_dir, os.path.join(self.area, "remessas"))
        os.symlink(outside_file, os.path.join(self.area, "atalho.txt"))
        # Link circular dentro do diretorio symlink nao pode gerar loop em tree_files.
        os.symlink(outside_dir, os.path.join(outside_dir, "loop"))

        upload_area.create_folder(self.area, "remessas", "lote1")
        self.assertTrue(os.path.isdir(os.path.join(outside_dir, "lote1")))

        upload_area.write_file(
            self.area, "remessas/lote1", "arq.csv", io.BytesIO(b"ok"), 1024, replace=False
        )
        handle, size = upload_area.open_file(self.area, "remessas/lote1", "arq.csv")
        with handle:
            self.assertEqual((size, handle.read()), (2, b"ok"))

        # Leitura de symlink de arquivo externo
        f_handle, f_size = upload_area.open_file(self.area, "", "atalho.txt")
        with f_handle:
            self.assertEqual((f_size, f_handle.read()), (16, b"conteudo-externo"))

        # Symlink para /etc/hosts bloqueado no open_file
        os.symlink("/etc/hosts", os.path.join(self.area, "proibido.txt"))
        with self.assertRaises(upload_area.AreaError):
            upload_area.open_file(self.area, "", "proibido.txt")

        # tree_files segue links de diretorio e arquivo e ignora ciclo + proibido
        rels = sorted(rel for _full, rel in upload_area.tree_files(self.area, ""))
        self.assertEqual(rels, ["atalho.txt", "remessas/lote1/arq.csv"])

        # Sobrescrever symlink de arquivo substitui o link sem alterar o original externo
        with self.assertRaises(upload_area.FileExists):
            upload_area.write_file(
                self.area, "", "atalho.txt", io.BytesIO(b"novo"), 1024, replace=False
            )
        upload_area.write_file(
            self.area, "", "atalho.txt", io.BytesIO(b"novo"), 1024, replace=True
        )
        self.assertFalse(os.path.islink(os.path.join(self.area, "atalho.txt")))
        with open(outside_file, "rb") as orig:
            self.assertEqual(orig.read(), b"conteudo-externo")

        # Excluir symlink de diretorio remove APENAS o link e preserva a pasta real
        was_dir, removed_bytes = upload_area.delete_entry(self.area, "", "remessas")
        self.assertTrue(was_dir)
        self.assertEqual(removed_bytes, 0)
        self.assertFalse(os.path.lexists(os.path.join(self.area, "remessas")))
        self.assertTrue(os.path.isfile(os.path.join(outside_dir, "lote1", "arq.csv")))

        # Excluir symlink de arquivo remove APENAS o link e preserva o arquivo real
        os.symlink(outside_file, os.path.join(self.area, "atalho2.txt"))
        was_dir_f, removed_f = upload_area.delete_entry(self.area, "", "atalho2.txt")
        self.assertFalse(was_dir_f)
        self.assertEqual(removed_f, 0)
        self.assertTrue(os.path.isfile(outside_file))

    def test_check_creatable_dir_e_create_root_dir(self) -> None:
        nova = os.path.join(self.root, "nova_arvore", "subpasta")
        self.assertIsNone(upload_area.check_creatable_dir(nova))
        created = upload_area.create_root_dir(nova)
        self.assertEqual(created, os.path.normpath(nova))
        self.assertTrue(os.path.isdir(nova))

        self.assertEqual(upload_area.check_creatable_dir("/etc/sss_proibido"), "FORBIDDEN")
        with self.assertRaises(upload_area.AreaError):
            upload_area.create_root_dir("/etc/sss_proibido")

        arquivo = os.path.join(self.root, "eh_arquivo.txt")
        with open(arquivo, "wb") as handle:
            handle.write(b"x")
        self.assertEqual(upload_area.check_creatable_dir(arquivo), "NOT_A_DIR")

        if os.geteuid() != 0:
            pai_ro = os.path.join(self.root, "pai_ro")
            os.mkdir(pai_ro, 0o550)
            self.assertEqual(
                upload_area.check_creatable_dir(os.path.join(pai_ro, "filho")),
                "NO_PARENT_WRITE",
            )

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
