# -*- coding: utf-8 -*-
"""Testes unitarios de src/sss/platform/output_area.py (Fase 3: saidas em disco compartilhado)."""
from tests.support import _testenv  # noqa: F401

import io
import os
import shutil
import tempfile
import unittest
import zipfile

from sss.platform import output_area


class TestOutputArea(unittest.TestCase):

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="sss_out_area_"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.base = os.path.join(self.root, "outputs")
        os.makedirs(self.base, 0o750)
        self.ticket_dir = os.path.join(
            self.base, "producao", "carga_diaria", "2026", "12", "14", "09", "30", "ticket_42"
        )
        os.makedirs(self.ticket_dir, 0o700)
        os.makedirs(os.path.join(self.ticket_dir, "detalhes"), 0o700)
        with open(os.path.join(self.ticket_dir, "resumo.txt"), "wb") as f:
            f.write(b"ok resumo\n")
        with open(os.path.join(self.ticket_dir, "detalhes", u"relatório.csv"), "wb") as f:
            f.write(b"linha;valor\n1;10\n")

    def test_base_available(self):
        self.assertTrue(output_area.is_base_available(self.base))
        self.assertFalse(output_area.is_base_available(os.path.join(self.root, "inexistente")))
        self.assertFalse(output_area.is_base_available(None))

    def test_resolve_list_e_scan(self):
        resolved = output_area.resolve_ticket_dir(
            self.base, "producao", "carga_diaria", "2026", "12", "14", "09", "30", 42
        )
        self.assertEqual(resolved, os.path.realpath(self.ticket_dir))
        self.assertIsNone(output_area.resolve_ticket_dir(
            self.base, "../producao", "carga_diaria", "2026", "12", "14", "09", "30", 42
        ))
        files = output_area.list_ticket_files(self.base, resolved)
        self.assertEqual([f.name for f in files], [u"detalhes/relatório.csv", "resumo.txt"])
        found = output_area.scan_env_tickets(self.base, "producao")
        self.assertEqual(len(found), 1)
        self.assertEqual((found[0].ticket_id, found[0].script_dir, found[0].file_count),
                         (42, "carga_diaria", 2))
        fallback = output_area.find_ticket_dir_in_env(self.base, "producao", 42)
        self.assertEqual(
            fallback, ("carga_diaria", "2026-12-14", os.path.realpath(self.ticket_dir))
        )

    def test_recusa_symlink_e_traversal(self):
        secret = os.path.join(self.root, "segredo.txt")
        with open(secret, "wb") as f:
            f.write(b"secreto")
        link_file = os.path.join(self.ticket_dir, "link.txt")
        os.symlink(secret, link_file)
        files = output_area.list_ticket_files(self.base, self.ticket_dir)
        self.assertNotIn("link.txt", [f.name for f in files])
        with self.assertRaises(output_area.OutputNotFound):
            output_area.open_output_file(self.base, self.ticket_dir, "link.txt")
        for bad in ("../segredo.txt", "/etc/passwd", "detalhes/", "detalhes", "x\\y", ""):
            with self.assertRaises(output_area.OutputAreaError):
                output_area.open_output_file(self.base, self.ticket_dir, bad)

    def test_stream_file_e_stream_zip(self):
        handle, size = output_area.open_output_file(
            self.base, self.ticket_dir, u"detalhes/relatório.csv"
        )
        content = b"".join(output_area.stream_file(handle, chunk_bytes=4))
        self.assertEqual((size, content), (len(content), b"linha;valor\n1;10\n"))
        files = output_area.list_ticket_files(self.base, self.ticket_dir)
        raw_zip = b"".join(
            output_area.stream_zip(self.base, self.ticket_dir, files, chunk_bytes=8)
        )
        with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zf:
            self.assertIsNone(zf.testzip())
            self.assertEqual(sorted(zf.namelist()), [u"detalhes/relatório.csv", "resumo.txt"])
            self.assertEqual(zf.read("resumo.txt"), b"ok resumo\n")


if __name__ == "__main__":
    unittest.main()
