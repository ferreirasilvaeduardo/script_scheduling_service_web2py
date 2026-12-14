# -*- coding: utf-8 -*-
"""Testes unitarios da limpeza vazia e retencao de saidas em disco (Fase 3; padrao 730 dias)."""
from tests.support import _testenv  # noqa: F401

import os
import shutil
import tempfile
import time
import unittest

from sss.scheduler import executor


class TestOutputRetention(unittest.TestCase):

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="sss_out_ret_"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.out_base = os.path.join(self.root, "outputs")
        os.makedirs(self.out_base, 0o750)

    def _make_ticket_dir(self, env_dir, script_dir, tid, age_days=None, with_file=True):
        path = os.path.join(
            self.out_base, env_dir, script_dir, "2024", "01", "10", "08", "00", "ticket_%d" % tid
        )
        os.makedirs(path, 0o700)
        if with_file:
            fpath = os.path.join(path, "saida.txt")
            with open(fpath, "wb") as f:
                f.write(b"dados\n")
            if age_days is not None:
                ts = time.time() - (age_days * 86400.0)
                os.utime(fpath, (ts, ts))
        if age_days is not None:
            ts = time.time() - (age_days * 86400.0)
            os.utime(path, (ts, ts))
        return path

    def test_cleanup_empty_output_dir_preserva_com_arquivo_e_limpa_vazia(self):
        empty_dir = self._make_ticket_dir("producao", "carga", 10, with_file=False)
        non_empty = self._make_ticket_dir("producao", "carga", 11, with_file=True)
        self.assertTrue(executor.cleanup_empty_output_dir(self.out_base, empty_dir))
        self.assertFalse(os.path.exists(empty_dir))
        self.assertFalse(executor.cleanup_empty_output_dir(self.out_base, non_empty))
        self.assertTrue(os.path.isdir(non_empty))

    def test_purge_expired_output_dirs_padrao_730_e_preservacoes(self):
        now = time.time()
        expired = self._make_ticket_dir("producao", "carga", 1, age_days=731)
        recent = self._make_ticket_dir("producao", "carga", 2, age_days=729)
        active = self._make_ticket_dir("producao", "carga", 3, age_days=900)
        other_env = self._make_ticket_dir("clone2", "carga", 4, age_days=900)
        outside = os.path.join(self.root, "externa")
        os.makedirs(outside, 0o700)
        link = os.path.join(
            self.out_base, "producao", "carga", "2024", "01", "10", "08", "00", "ticket_99"
        )
        os.symlink(outside, link)

        removed = executor.purge_expired_output_dirs(
            self.out_base,
            ["producao"],
            730,
            now_wall=now,
            active_ticket_ids=(3,),
        )
        self.assertEqual(removed, [1])
        self.assertFalse(os.path.exists(expired))
        self.assertTrue(os.path.isdir(recent), "abaixo de 730 dias fica")
        self.assertTrue(os.path.isdir(active), "ticket ativo nunca e removido")
        self.assertTrue(os.path.isdir(other_env), "outro ambiente nao atendido fica intacto")
        self.assertTrue(os.path.isdir(outside), "symlink nao e seguido")


if __name__ == "__main__":
    unittest.main()
