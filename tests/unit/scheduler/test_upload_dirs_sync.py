# -*- coding: utf-8 -*-
"""Testes unitarios da sincronizacao atomica de upload_dirs.env e retencao em .bkp/."""
from tests.support import _testenv  # noqa: F401

import datetime
import logging
import os
import re
import shlex
import shutil
import stat
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from sss.platform import os_platform
from sss.scheduler import upload_dirs_sync


def _parse_env(path):
    data = {}
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if not text or text.startswith("#") or "=" not in text:
                continue
            key, val = text.split("=", 1)
            tokens = shlex.split(val)
            data[key.strip()] = tokens[0] if tokens else ""
    return data


class TestUploadDirsSync(unittest.TestCase):

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="sss_ud_sync_"))
        self.agent_dir = os.path.join(self.root, "agente0001")
        self.shared = os.path.join(self.root, "shared")
        os.makedirs(self.agent_dir, 0o750)
        os.makedirs(self.shared, 0o750)
        self.now_val = datetime.datetime(2026, 12, 16, 10, 0, 0).timestamp()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _clock(self):
        return self.now_val

    def _make_dir(self, name):
        path = os.path.join(self.shared, name)
        os.makedirs(path, exist_ok=True)
        return path

    def test_criacao_inicial_0600_sem_backup_e_noop_sem_alteracao(self):
        d1 = self._make_dir("carga_fiscal")
        resolved, missing = upload_dirs_sync.resolve_active_upload_dirs(
            [{"code": "CARGA_FISCAL", "path": "carga_fiscal"}],
            self.shared,
        )
        self.assertEqual(missing, ())
        res1 = upload_dirs_sync.sync_upload_dirs_file(
            self.agent_dir, resolved, wall_clock=self._clock, pid=4321
        )
        self.assertIsNone(res1.error)
        self.assertTrue(res1.changed)
        self.assertIsNone(res1.backup_path)
        self.assertEqual(res1.pruned, 0)
        self.assertTrue(os.path.isfile(res1.file_path))
        self.assertEqual(stat.S_IMODE(os.stat(res1.file_path).st_mode), 0o600)
        bkp_dir = os.path.join(self.agent_dir, ".bkp")
        self.assertFalse(os.path.exists(bkp_dir))
        self.assertEqual(_parse_env(res1.file_path), {
            "SSS_UPLOAD_DIRS": "CARGA_FISCAL",
            "SSS_UPLOAD_CARGA_FISCAL_DIR": d1,
        })

        # Segunda sincronizacao com mesmo conteudo: sem reescrita e sem backup.
        st_before = os.stat(res1.file_path)
        self.now_val += 30
        with mock.patch.object(
            os_platform, "write_text_restricted", side_effect=AssertionError("nao reescrever")
        ):
            res2 = upload_dirs_sync.sync_upload_dirs_file(
                self.agent_dir, resolved, wall_clock=self._clock, pid=4321
            )
        self.assertFalse(res2.changed)
        self.assertIsNone(res2.backup_path)
        self.assertEqual(os.stat(res1.file_path).st_ino, st_before.st_ino)
        self.assertFalse(os.path.exists(bkp_dir))

    def test_alteracao_real_cria_backup_timestamp_pid_com_conteudo_anterior(self):
        d1 = self._make_dir("carga_fiscal")
        d2 = self._make_dir("tabelas_ngin")
        upload_dirs_sync.sync_upload_dirs_file(
            self.agent_dir,
            [{"code": "CARGA_FISCAL", "path": d1}],
            wall_clock=self._clock,
            pid=777,
        )
        expected_ts = datetime.datetime.fromtimestamp(self.now_val + 15).strftime("%Y%m%d_%H%M%S")
        self.now_val += 15
        res = upload_dirs_sync.sync_upload_dirs_file(
            self.agent_dir,
            [{"code": "CARGA_FISCAL", "path": d1}, {"code": "TABELAS_NGIN", "path": d2}],
            wall_clock=self._clock,
            pid=777,
        )
        self.assertTrue(res.changed)
        self.assertIsNotNone(res.backup_path)
        bkp_name = os.path.basename(res.backup_path)
        self.assertEqual(bkp_name, "upload_dirs_%s_777.env" % expected_ts)
        self.assertEqual(stat.S_IMODE(os.stat(res.backup_path).st_mode), 0o600)
        bkp_dir = os.path.join(self.agent_dir, ".bkp")
        self.assertEqual(stat.S_IMODE(os.stat(bkp_dir).st_mode), 0o700)
        self.assertEqual(_parse_env(res.backup_path), {
            "SSS_UPLOAD_DIRS": "CARGA_FISCAL",
            "SSS_UPLOAD_CARGA_FISCAL_DIR": d1,
        })
        self.assertEqual(_parse_env(res.file_path), {
            "SSS_UPLOAD_DIRS": "CARGA_FISCAL,TABELAS_NGIN",
            "SSS_UPLOAD_CARGA_FISCAL_DIR": d1,
            "SSS_UPLOAD_TABELAS_NGIN_DIR": d2,
        })

    def test_colisao_mesmo_segundo_e_pid_evita_sobrescrever_backup(self):
        d1 = self._make_dir("d1")
        d2 = self._make_dir("d2")
        d3 = self._make_dir("d3")
        upload_dirs_sync.sync_upload_dirs_file(
            self.agent_dir, [{"code": "AA", "path": d1}], wall_clock=self._clock, pid=900
        )
        res1 = upload_dirs_sync.sync_upload_dirs_file(
            self.agent_dir, [{"code": "BB", "path": d2}], wall_clock=self._clock, pid=900
        )
        res2 = upload_dirs_sync.sync_upload_dirs_file(
            self.agent_dir, [{"code": "CC", "path": d3}], wall_clock=self._clock, pid=900
        )
        self.assertNotEqual(res1.backup_path, res2.backup_path)
        self.assertTrue(os.path.isfile(res1.backup_path))
        self.assertTrue(os.path.isfile(res2.backup_path))
        self.assertEqual(_parse_env(res1.backup_path)["SSS_UPLOAD_DIRS"], "AA")
        self.assertEqual(_parse_env(res2.backup_path)["SSS_UPLOAD_DIRS"], "BB")

    def test_falha_no_backup_aborta_atualizacao_e_registra_error(self):
        d1 = self._make_dir("d1")
        d2 = self._make_dir("d2")
        res1 = upload_dirs_sync.sync_upload_dirs_file(
            self.agent_dir, [{"code": "ORIG", "path": d1}], wall_clock=self._clock, pid=111
        )
        with open(res1.file_path, "r", encoding="utf-8") as handle:
            original_content = handle.read()

        # Bloqueia .bkp/ com arquivo regular para falhar criacao do diretorio de backup.
        bkp_blocker = os.path.join(self.agent_dir, ".bkp")
        with open(bkp_blocker, "w", encoding="utf-8") as handle:
            handle.write("bloqueio")

        self.now_val += 5
        with self.assertLogs("sss_scheduler", logging.ERROR) as logs:
            res2 = upload_dirs_sync.sync_upload_dirs_file(
                self.agent_dir, [{"code": "NOVO", "path": d2}], wall_clock=self._clock, pid=111
            )
        self.assertFalse(res2.changed)
        self.assertIsNotNone(res2.error)
        self.assertTrue(any("abortada" in line for line in logs.output))
        with open(res1.file_path, "r", encoding="utf-8") as handle:
            self.assertEqual(handle.read(), original_content)

        # Tambem aborta se write_text_restricted falhar especificamente ao gravar em .bkp/.
        os.unlink(bkp_blocker)
        real_write = os_platform.write_text_restricted

        def _fail_bkp(path, content):
            if os.path.basename(os.path.dirname(path)) == ".bkp":
                raise OSError("sem permissao em .bkp")
            return real_write(path, content)

        with mock.patch.object(os_platform, "write_text_restricted", side_effect=_fail_bkp):
            with self.assertLogs("sss_scheduler", logging.ERROR) as logs2:
                res3 = upload_dirs_sync.sync_upload_dirs_file(
                    self.agent_dir, [{"code": "NOVO", "path": d2}],
                    wall_clock=self._clock, pid=111,
                )
        self.assertFalse(res3.changed)
        self.assertIsNotNone(res3.error)
        self.assertTrue(any("abortada" in line for line in logs2.output))
        with open(res1.file_path, "r", encoding="utf-8") as handle:
            self.assertEqual(handle.read(), original_content)

    def test_retencao_parametrizada_por_timestamp_nome_e_desempate_mtime(self):
        bkp_dir = os.path.join(self.agent_dir, ".bkp")
        os.makedirs(bkp_dir, 0o700)
        specs = [
            ("upload_dirs_20261215_090000_10.env", 100.0),
            ("upload_dirs_20261216_080000_10.env", 200.0),
            # Mesmo timestamp no nome, desempate por mtime:
            ("upload_dirs_20261216_100000_20.env", 300.0),
            ("upload_dirs_20261216_100000_11.env", 400.0),
        ]
        for name, ts in specs:
            p = os.path.join(bkp_dir, name)
            with open(p, "w", encoding="utf-8") as handle:
                handle.write("SSS_UPLOAD_DIRS='X'\n")
            os.utime(p, (ts, ts))
        # Arquivo alheio em .bkp/ nunca e removido pela retencao de upload_dirs.
        extra = os.path.join(bkp_dir, "outro_arquivo.txt")
        with open(extra, "w", encoding="utf-8") as handle:
            handle.write("manter")

        removed = upload_dirs_sync.prune_backups(bkp_dir, max_backups=2)
        self.assertEqual(removed, 2)
        remaining = sorted(os.listdir(bkp_dir))
        self.assertEqual(remaining, [
            "outro_arquivo.txt",
            "upload_dirs_20261216_100000_11.env",
            "upload_dirs_20261216_100000_20.env",
        ])

        with self.assertRaises(ValueError):
            upload_dirs_sync.prune_backups(bkp_dir, max_backups=0)
        with self.assertRaises(ValueError):
            upload_dirs_sync.sync_upload_dirs_file(self.agent_dir, [], max_backups=0)

    def test_leitores_concorrentes_nunca_veem_arquivo_parcial(self):
        d1 = self._make_dir("alpha")
        d2 = self._make_dir("beta")
        upload_dirs_sync.sync_upload_dirs_file(
            self.agent_dir, [{"code": "ALPHA", "path": d1}],
            max_backups=3, wall_clock=self._clock, pid=555,
        )
        target = os.path.join(self.agent_dir, "upload_dirs.env")
        stop = threading.Event()
        errors = []
        reads = [0]

        def _reader():
            while not stop.is_set():
                try:
                    data = _parse_env(target)
                    if "SSS_UPLOAD_DIRS" not in data:
                        errors.append("faltou SSS_UPLOAD_DIRS: %r" % (data,))
                    for code in data["SSS_UPLOAD_DIRS"].split(","):
                        if not code:
                            continue
                        key = "SSS_UPLOAD_%s_DIR" % code
                        if key not in data:
                            errors.append("faltou %s em %r" % (key, data))
                    reads[0] += 1
                except Exception as exc:  # noqa: BLE001
                    errors.append("erro leitura: %s" % exc)

        workers = [threading.Thread(target=_reader) for _ in range(8)]
        for t in workers:
            t.start()
        try:
            for idx in range(25):
                self.now_val += 1
                items = (
                    [{"code": "ALPHA", "path": d1}, {"code": "BETA", "path": d2}]
                    if idx % 2 == 0
                    else [{"code": "BETA", "path": d2}]
                )
                res = upload_dirs_sync.sync_upload_dirs_file(
                    self.agent_dir, items, max_backups=3, wall_clock=self._clock, pid=555
                )
                self.assertIsNone(res.error)
                time.sleep(0.002)
        finally:
            stop.set()
            for t in workers:
                t.join(timeout=5)
        self.assertEqual(errors, [])
        self.assertGreater(reads[0], 0)
        bkp_dir = os.path.join(self.agent_dir, ".bkp")
        bkp_files = [
            n for n in os.listdir(bkp_dir) if re.match(upload_dirs_sync.RE_BACKUP_NAME, n)
        ]
        self.assertEqual(len(bkp_files), 3)

    def test_helper_python_load_sss_context_carrega_upload_dirs_file_com_precedencia_ticket(self):
        util_dir = os.path.join(_testenv.APP_DIR, "scripts_ambiente", "utilitarios")
        sys.path.insert(0, util_dir)
        try:
            import sss_context  # noqa: E402
            ud_path = os.path.join(self.agent_dir, "upload_dirs.env")
            with open(ud_path, "w", encoding="utf-8") as handle:
                handle.write(
                    "SSS_UPLOAD_DIRS='CARGA_FISCAL'\n"
                    "SSS_UPLOAD_CARGA_FISCAL_DIR='/srv/shared/carga'\n"
                    "SSS_TICKET_ID='ERRADO'\n"
                )
            ctx_path = os.path.join(self.root, "sss_context.env")
            with open(ctx_path, "w", encoding="utf-8") as handle:
                handle.write(
                    "SSS_TICKET_ID='42'\n"
                    "SSS_UPLOAD_DIRS_FILE='%s'\n" % ud_path
                )
            loaded = sss_context.load_sss_context(ctx_path)
            self.assertEqual(loaded["SSS_TICKET_ID"], "42")
            self.assertEqual(loaded["SSS_UPLOAD_DIRS_FILE"], ud_path)
            self.assertEqual(loaded["SSS_UPLOAD_DIRS"], "CARGA_FISCAL")
            self.assertEqual(loaded["SSS_UPLOAD_CARGA_FISCAL_DIR"], "/srv/shared/carga")
        finally:
            if util_dir in sys.path:
                sys.path.remove(util_dir)


class TestAutoCreateEntryDir(unittest.TestCase):
    """README §8.15: o agente cria só a pasta de entrada SSS_ENTRADA_* relativa, dentro da base."""

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="sss_ud_auto_"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.shared = os.path.join(self.root, "shared")
        self.outside = os.path.join(self.root, "fora")
        os.makedirs(self.shared, 0o750)
        os.makedirs(self.outside, 0o750)

    def _resolve(self, code, path):
        with self.assertLogs("sss_scheduler", "INFO") as logs:
            resolved, missing = upload_dirs_sync.resolve_active_upload_dirs(
                [{"code": code, "path": path}], self.shared)
        return resolved, missing, "\n".join(logs.output)

    def test_cria_pasta_relativa_ausente_e_entra_no_mesmo_ciclo(self):
        resolved, missing, log = self._resolve("SSS_ENTRADA_CARGA", "sss_entrada_carga/sub")
        target = os.path.join(self.shared, "sss_entrada_carga", "sub")
        expected = [{"code": "SSS_ENTRADA_CARGA", "path": target}]
        self.assertEqual((resolved, missing), (expected, ()))
        self.assertTrue(os.path.isdir(target))
        for folder in (target, os.path.dirname(target)):
            self.assertEqual(stat.S_IMODE(os.stat(folder).st_mode), 0o750, folder)
        self.assertIn("diretório de entrada criado pelo agente", log)
        # Segundo ciclo com a pasta ja existente: nada a criar nem avisar.
        again = upload_dirs_sync.resolve_active_upload_dirs(
            [{"code": "SSS_ENTRADA_CARGA", "path": "sss_entrada_carga/sub"}], self.shared)
        self.assertEqual(again, (resolved, ()))

    def _assert_not_created(self, code, path, target):
        resolved, missing, log = self._resolve(code, path)
        self.assertEqual((resolved, missing), ([], (code,)))
        self.assertFalse(os.path.lexists(target), target)
        self.assertNotIn("criado pelo agente", log)
        self.assertIn("ausente no disco", log)

    def test_nao_cria_absoluto_traversal_link_para_fora_nem_outro_codigo(self):
        self._assert_not_created("SSS_ENTRADA_ABS", os.path.join(self.outside, "abs"),
                                 os.path.join(self.outside, "abs"))
        # Absoluto não é criado nem dentro da base (só caminho relativo, README §8.15).
        self._assert_not_created("SSS_ENTRADA_ABS_BASE", os.path.join(self.shared, "abs_base"),
                                 os.path.join(self.shared, "abs_base"))
        self._assert_not_created("SSS_ENTRADA_TRAV", "../fora/trav",
                                 os.path.join(self.outside, "trav"))
        os.symlink(self.outside, os.path.join(self.shared, "atalho"))
        self._assert_not_created("SSS_ENTRADA_LINK", "atalho/link",
                                 os.path.join(self.outside, "link"))
        self._assert_not_created("CARGA_FISCAL", "carga_fiscal",
                                 os.path.join(self.shared, "carga_fiscal"))

    def test_alvo_so_dentro_da_base_real(self):
        target = upload_dirs_sync.auto_create_target
        self.assertIsNone(target("SSS_ENTRADA_X", ".", self.shared))
        self.assertIsNone(target("SSS_ENTRADA_X", "", self.shared))
        self.assertIsNone(target("SSS_ENTRADA_X", "../shared_irmao", self.shared))
        self.assertEqual(target("SSS_ENTRADA_X", "a/../b", self.shared),
                         os.path.join(self.shared, "b"))
        with mock.patch.object(upload_dirs_sync.upload_area, "is_safe_target", return_value=False):
            self.assertIsNone(target("SSS_ENTRADA_X", "x", self.shared))

    def test_falha_ao_criar_vira_aviso_sem_excecao(self):
        denied = upload_dirs_sync.upload_area.PermissionDenied("sem escrita")
        for exc in (OSError(13, "negado"), denied):
            area = upload_dirs_sync.upload_area
            with mock.patch.object(area, "create_root_dir", side_effect=exc):
                resolved, missing, log = self._resolve("SSS_ENTRADA_FALHA", "sss_entrada_falha")
            self.assertEqual((resolved, missing), ([], ("SSS_ENTRADA_FALHA",)))
            self.assertIn("não foi possível criar o diretório de entrada", log)
            self.assertIn(exc.__class__.__name__, log)
            self.assertIn("ausente no disco", log)


if __name__ == "__main__":
    unittest.main()
