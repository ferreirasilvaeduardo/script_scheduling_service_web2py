# -*- coding: utf-8 -*-
"""Testes unitarios de sss.platform.log_area (Fase 4: logs 100% em disco compartilhado)."""
from tests.support import _testenv  # noqa: F401

import os
import tempfile
import unittest

from sss.platform import log_area


class TestLogArea(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="sss_log_area_")
        self.base = os.path.join(self.tmp, "logs")
        os.makedirs(self.base)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_log(self, env_dir, scr_dir, name, content):
        folder = os.path.join(self.base, env_dir, scr_dir, "2026", "12", "14", "10", "30")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, "wb") as f:
            f.write(content)
        return path

    def test_is_base_available(self):
        self.assertTrue(log_area.is_base_available(self.base))
        self.assertFalse(log_area.is_base_available(None))
        self.assertFalse(log_area.is_base_available(os.path.join(self.tmp, "missing")))

    def test_resolve_prioritizes_pid_then_highest_pid_then_partial(self):
        p_par = self._make_log("gfpreprod", "carga", "ticket_42.log.parcial", b"parcial\n")
        found = log_area.resolve_ticket_log(
            self.base, "gfpreprod", "carga", "2026", "12", "14", "10", "30", 42
        )
        self.assertEqual(found, os.path.realpath(p_par))

        p_0 = self._make_log("gfpreprod", "carga", "ticket_42_0.log", b"zero\n")
        p_123 = self._make_log("gfpreprod", "carga", "ticket_42_123.log", b"pid123\n")
        found = log_area.resolve_ticket_log(
            self.base, "gfpreprod", "carga", "2026", "12", "14", "10", "30", 42, pid=123
        )
        self.assertEqual(found, os.path.realpath(p_123))
        found_no_pid = log_area.resolve_ticket_log(
            self.base, "gfpreprod", "carga", "2026", "12", "14", "10", "30", 42
        )
        self.assertEqual(found_no_pid, os.path.realpath(p_123))
        self.assertNotEqual(found_no_pid, os.path.realpath(p_0))

    def test_rejects_internal_traversal_and_symlink(self):
        self.assertIsNone(
            log_area.resolve_ticket_log(
                self.base, "internal", "app", "2026", "12", "14", "10", "30", 1
            )
        )
        self.assertIsNone(
            log_area.resolve_ticket_log(
                self.base, "..", "carga", "2026", "12", "14", "10", "30", 1
            )
        )
        outside = os.path.join(self.tmp, "segredo.log")
        with open(outside, "wb") as f:
            f.write(b"TOPSECRET\n")
        folder = os.path.join(self.base, "gfpreprod", "carga", "2026", "12", "14", "10", "30")
        os.makedirs(folder, exist_ok=True)
        link = os.path.join(folder, "ticket_7_99.log")
        os.symlink(outside, link)
        self.assertIsNone(
            log_area.resolve_ticket_log(
                self.base, "gfpreprod", "carga", "2026", "12", "14", "10", "30", 7, pid=99
            )
        )
        with self.assertRaises(log_area.LogNotFound):
            log_area.read_slice(self.base, link, 0, 100)
        with self.assertRaises(log_area.LogInvalidPath):
            log_area.read_slice(self.base, outside, 0, 100)

    def test_read_slice_preserves_utf8_multibyte_boundary(self):
        text = u"abc\u00e7\u00e3\U0001f680fim\n"
        raw_all = text.encode("utf-8")
        # Coloca corte exatamente no meio do caractere de 4 bytes (emoji) e de 2 bytes (c-cedilha).
        path = self._make_log("gfpreprod", "carga", "ticket_9_10.log", raw_all)
        collected = []
        offset = 0
        steps = 0
        while True:
            chunk, next_off, has_more = log_area.read_slice(self.base, path, offset, 5)
            decoded = chunk.decode("utf-8")
            self.assertNotIn(u"\ufffd", decoded)
            collected.append(decoded)
            offset = next_off
            steps += 1
            if not has_more:
                break
        self.assertGreater(steps, 1)
        self.assertEqual(u"".join(collected), text)

    def test_open_and_stream_bytes(self):
        payload = b"linha1\nlinha2\n" * 100
        path = self._make_log("gfpreprod", "carga", "ticket_11_12.log", payload)
        handle, size = log_area.open_log_file(self.base, path)
        self.assertEqual(size, len(payload))
        parts = list(log_area.stream_bytes(handle, chunk_bytes=128))
        self.assertEqual(b"".join(parts), payload)


if __name__ == "__main__":
    unittest.main()
