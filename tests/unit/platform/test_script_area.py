# -*- coding: utf-8 -*-
"""Testes unitarios de sss.platform.script_area (MANAGE_SCRIPT_FILES)."""
from tests.support import _testenv  # noqa: F401

import io
import os
import shutil
import stat
import tempfile
import unittest

from sss.platform import script_area


class TestScriptArea(unittest.TestCase):
    """Cobre seguranca de caminhos, upload atomico, .bkp/, visualizacao, ZIP e exclusao."""

    def setUp(self) -> None:
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="sss_scr_area_"))
        self.area = os.path.join(self.root, "scripts_ambiente")
        os.mkdir(self.area, 0o750)

    def tearDown(self) -> None:
        for base, dirs, _files in os.walk(self.root):
            for name in dirs:
                try:
                    os.chmod(os.path.join(base, name), 0o750)
                except OSError:
                    pass
        shutil.rmtree(self.root, ignore_errors=True)

    def test_normalize_subpath_e_validacao_nomes(self) -> None:
        self.assertEqual(script_area.normalize_subpath(None), ())
        self.assertEqual(
            script_area.normalize_subpath("/operacional/lote/"), ("operacional", "lote")
        )
        bad_subpaths = (
            "..", "a/../b", "a//b", "a\\b", ".bkp", "operacional/.bkp", ".sss_upload_tmp.x"
        )
        for bad in bad_subpaths:
            with self.subTest(subpath=bad):
                with self.assertRaises(script_area.ScriptAreaError):
                    script_area.normalize_subpath(bad)
        too_deep = "/".join("n%d" % i for i in range(script_area.MAX_SUBPATH_DEPTH + 1))
        with self.assertRaises(script_area.ScriptAreaError):
            script_area.normalize_subpath(too_deep)

        for bad_name in ("", " ", ".", "..", ".bkp", ".sss_upload_tmp.1", "a/b", "a\\b", "x\ny"):
            with self.subTest(name=bad_name):
                with self.assertRaises(script_area.InvalidName):
                    script_area.validate_entry_name(bad_name)

        self.assertEqual(script_area.validate_entry_name(".env.example"), ".env.example")

    def test_resolve_target_e_symlinks_seguros_vs_restritos(self) -> None:
        outside = os.path.join(self.root, "fora")
        os.mkdir(outside, 0o750)
        os.symlink(outside, os.path.join(self.area, "atalho"))
        os.symlink("/etc", os.path.join(self.area, "link_etc"))
        os.symlink("/proc", os.path.join(self.area, "link_proc"))
        os.symlink(
            os.path.join(script_area.APP_DIR, "src"),
            os.path.join(self.area, "link_src"),
        )
        os.symlink(
            os.path.join(script_area.APP_DIR, "var"),
            os.path.join(self.area, "link_var"),
        )

        target, parts = script_area.resolve_target(self.area, "atalho")
        self.assertEqual(target, os.path.realpath(outside))
        self.assertEqual(parts, ("atalho",))

        for restricted in ("link_etc", "link_proc", "link_src", "link_var", "../fora"):
            with self.subTest(restricted=restricted):
                with self.assertRaises(script_area.ScriptAreaError):
                    script_area.resolve_target(self.area, restricted)

        self.assertFalse(script_area.is_safe_target("/etc/passwd"))
        self.assertFalse(script_area.is_safe_target(script_area.APP_DIR))
        self.assertTrue(script_area.is_safe_target(self.area))

    def test_list_dir_mostra_ocultos_esconde_temporarios_e_conta_backups(self) -> None:
        script_area.create_folder(self.area, None, "subpasta")
        script_area.save_file_atomic(
            self.area, None, ".env.example", io.BytesIO(b"A=1\n"), 1024
        )
        script_area.save_file_atomic(
            self.area, None, "job.py", io.BytesIO(b"print(1)\n"), 1024
        )
        script_area.save_file_atomic(
            self.area, None, "job.py", io.BytesIO(b"print(2)\n"), 1024,
            replace=True, timestamp="20261215_090000",
        )
        with open(os.path.join(self.area, ".sss_upload_tmp.abcd"), "wb") as f:
            f.write(b"tmp")

        folders, files, bkp_counts = script_area.list_dir(self.area, None)
        self.assertEqual([f.name for f in folders], ["subpasta"])
        self.assertEqual([f.name for f in files], [".env.example", "job.py"])
        self.assertEqual(bkp_counts, {"job.py": 1})

    def test_save_file_atomic_bytes_exatos_permissoes_e_bkp_sem_recursao(self) -> None:
        crlf = b"#!/usr/bin/env python3\r\nprint('ok')\r\n"
        saved = script_area.save_file_atomic(
            self.area, None, "exec.py", io.BytesIO(crlf), 4096
        )
        dst = os.path.join(self.area, "exec.py")
        with open(dst, "rb") as f:
            self.assertEqual(f.read(), crlf)
        self.assertEqual(stat.S_IMODE(os.lstat(dst).st_mode), 0o750)
        self.assertFalse(saved["replaced"])

        # Arquivo com modo menor (0640) sobe para 0750; modo maior (0777) vira 0775 (sem o+w).
        os.chmod(dst, 0o640)
        rep1 = script_area.save_file_atomic(
            self.area, None, "exec.py", io.BytesIO(b"v2\n"), 4096,
            replace=True, timestamp="20261215_100000",
        )
        self.assertTrue(rep1["replaced"])
        self.assertEqual(rep1["backup_rel_path"], ".bkp/exec.py.20261215_100000")
        self.assertEqual(stat.S_IMODE(os.lstat(dst).st_mode), 0o750)

        os.chmod(dst, 0o777)
        rep2 = script_area.save_file_atomic(
            self.area, None, "exec.py", io.BytesIO(b"v3\n"), 4096,
            replace=True, timestamp="20261215_100000",
        )
        self.assertEqual(rep2["backup_name"], "exec.py.20261215_100000_1")
        self.assertEqual(stat.S_IMODE(os.lstat(dst).st_mode), 0o775)
        self.assertFalse(os.path.exists(os.path.join(self.area, ".bkp", ".bkp")))

        # Sem replace=True recusa sobrescrita.
        with self.assertRaises(script_area.FileExists):
            script_area.save_file_atomic(
                self.area, None, "exec.py", io.BytesIO(b"v4"), 4096, replace=False
            )

        # Acima de max_bytes falha com TooLarge e nao deixa temporario.
        with self.assertRaises(script_area.TooLarge):
            script_area.save_file_atomic(
                self.area, None, "grande.bin", io.BytesIO(b"0123456789"), 5
            )
        leftovers = [n for n in os.listdir(self.area) if n.startswith(script_area.TMP_PREFIX)]
        self.assertEqual(leftovers, [])

    def test_decisao_2a_check_conflicts_e_decisao_3a_symlink_recusado(self) -> None:
        script_area.save_file_atomic(self.area, None, "a.py", io.BytesIO(b"1"), 100)
        script_area.save_file_atomic(self.area, None, "b.py", io.BytesIO(b"2"), 100)
        conflicts = script_area.check_conflicts(
            self.area, None, ["novo.py", "a.py", "b.py"], allow_replace=False
        )
        self.assertEqual(conflicts, ["a.py", "b.py"])
        self.assertEqual(
            script_area.check_conflicts(self.area, None, ["a.py"], allow_replace=True),
            [],
        )

        # Decisao 3A: symlink existente recusa substituicao mesmo com allow_replace=True.
        ext = os.path.join(self.root, "alvo.py")
        with open(ext, "wb") as f:
            f.write(b"real\n")
        os.symlink(ext, os.path.join(self.area, "atalho.py"))
        with self.assertRaises(script_area.FileExists) as raised:
            script_area.check_conflicts(self.area, None, ["atalho.py"], allow_replace=True)
        self.assertTrue(raised.exception.is_link)
        with self.assertRaises(script_area.FileExists) as raised2:
            script_area.save_file_atomic(
                self.area, None, "atalho.py", io.BytesIO(b"x"), 100, replace=True
            )
        self.assertTrue(raised2.exception.is_link)

    def test_list_backups_e_restore_backup_preserva_versao_atual(self) -> None:
        script_area.save_file_atomic(self.area, None, "app.sh", io.BytesIO(b"v1\n"), 1024)
        script_area.save_file_atomic(
            self.area, None, "app.sh", io.BytesIO(b"v2\n"), 1024,
            replace=True, timestamp="20261215_101010",
        )
        bkps = script_area.list_backups(self.area, None, filename="app.sh")
        self.assertEqual([b.name for b in bkps], ["app.sh.20261215_101010"])

        clean, handle, size = script_area.open_backup_for_read(
            self.area, None, "app.sh.20261215_101010"
        )
        with handle:
            self.assertEqual(clean, "app.sh.20261215_101010")
            self.assertEqual(size, 3)
            self.assertEqual(handle.read(), b"v1\n")

        restored = script_area.restore_backup(
            self.area, None, "app.sh.20261215_101010", timestamp="20261215_101011"
        )
        self.assertEqual(restored["backup_rel_path"], ".bkp/app.sh.20261215_101011")
        with open(os.path.join(self.area, "app.sh"), "rb") as f:
            self.assertEqual(f.read(), b"v1\n")
        bkps_after = script_area.list_backups(self.area, None, filename="app.sh")
        self.assertEqual(len(bkps_after), 2)

    def test_read_text_preview_e_zip_e_exclusao_segura_symlink(self) -> None:
        script_area.save_file_atomic(
            self.area, None, "ok.sql", io.BytesIO("SELECT 'ã' FROM DUAL;\n".encode("utf-8")), 4096
        )
        preview = script_area.read_text_preview(self.area, None, "ok.sql")
        self.assertIn("SELECT 'ã' FROM DUAL;", preview["content"])

        script_area.save_file_atomic(
            self.area, None, "bin.dat", io.BytesIO(b"\x00\x01\x02"), 4096
        )
        with self.assertRaises(script_area.NotTextFile):
            script_area.read_text_preview(self.area, None, "bin.dat")

        big = b"x" * 2048
        script_area.save_file_atomic(self.area, None, "big.txt", io.BytesIO(big), 4096)
        with self.assertRaises(script_area.NotTextFile):
            script_area.read_text_preview(self.area, None, "big.txt", max_bytes=1024)

        # Backup nao entra no ZIP.
        script_area.save_file_atomic(
            self.area, None, "ok.sql", io.BytesIO(b"SELECT 2 FROM DUAL;\n"), 4096,
            replace=True, timestamp="20261215_110000",
        )
        zip_rels = [rel for _real, rel in script_area.iter_zip_entries(self.area, None)]
        self.assertEqual(sorted(zip_rels), ["big.txt", "bin.dat", "ok.sql"])

        # Exclusao de symlink remove apenas o atalho (destino real intacto).
        ext_dir = os.path.join(self.root, "ext_dir")
        os.mkdir(ext_dir, 0o750)
        ext_file = os.path.join(ext_dir, "preservado.py")
        with open(ext_file, "wb") as f:
            f.write(b"manter\n")
        os.symlink(ext_dir, os.path.join(self.area, "atalho_pasta"))
        was_dir, size = script_area.delete_entry(self.area, None, "atalho_pasta")
        self.assertTrue(was_dir)
        self.assertEqual(size, 0)
        self.assertTrue(os.path.exists(ext_file))
        self.assertFalse(os.path.lexists(os.path.join(self.area, "atalho_pasta")))

    def test_sem_permissao_levanta_permission_denied(self) -> None:
        if os.geteuid() == 0:
            self.skipTest("nao aplicavel como root")
        ro = os.path.join(self.area, "travada")
        os.mkdir(ro, 0o550)
        with self.assertRaises(script_area.PermissionDenied):
            script_area.create_folder(self.area, "travada", "nova")


if __name__ == "__main__":
    unittest.main()
