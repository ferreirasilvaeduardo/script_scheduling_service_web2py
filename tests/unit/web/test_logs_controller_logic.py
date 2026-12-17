# -*- coding: utf-8 -*-
"""Testes da logica por tras de logs/chunk e logs/download (Fase 4: 100% em disco)."""
from tests.support import _testenv  # noqa: F401

import json
import logging
import os
import shutil
import tempfile
import unittest
from unittest import mock

from sss.config import log_paths
from sss.core import masking
from sss.core import security
from sss.persistence import repo_factory
from sss.persistence.repo_errors import RepoNotFound
from sss.platform import log_area
from sss.services import auth_service
from sss.services.ticket_service import (
    DOWNLOAD_INTERRUPTED_MARKER,
    LOG_MAX_CHARS,
    InvalidOffset,
    TicketService,
)

SESSIONS = {
    "admin": {"user_id": 1, "login": "admin", "profile_id": 1, "perm_version": 1, "session_epoch": 0},
    "op.prod": {"user_id": 2, "login": "op.prod", "profile_id": 2, "perm_version": 1, "session_epoch": 0},
    "consulta": {"user_id": 3, "login": "consulta", "profile_id": 3, "perm_version": 1, "session_epoch": 0},
}
# Seed FAKE: 13 RUNNING (PRODUCAO, op.prod, documento_cliente sensivel), 17 SUCCESS, 35 FAILED.
TCK_RUNNING, TCK_GRANDE, TCK_TERMINAL = 13, 17, 35
SEED_SECRET = "00011122233"


class _BaseLog(unittest.TestCase):

    def setUp(self):
        patcher = mock.patch.object(security, "ITERATIONS", 1000)
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ, {repo_factory.ENV_DEV_PASSWORD: "senha-dev-de-teste-123"})
        env.start()
        self.addCleanup(env.stop)
        self.logs_dir = tempfile.mkdtemp(prefix="sss_test_logs_")
        self.addCleanup(shutil.rmtree, self.logs_dir, True)
        repo_factory.configure({"app": {"data_backend": "FAKE"}})
        repo_factory.reset_singletons()
        self.addCleanup(repo_factory.reset_singletons)
        self.addCleanup(repo_factory.configure, None)

        self.catalog = repo_factory.get("catalog")
        self.tickets = repo_factory.get("tickets")
        self.log = logging.getLogger("sss_teste_logs")
        self.log.addHandler(logging.NullHandler())
        self.log.propagate = False
        auth = auth_service.AuthService(
            repo_factory.get("users"), repo_factory.get("rbac"), self.catalog,
            repo_factory.get("audit"), 5, 900, self.log)
        self.ctx = dict((login, auth.revalidate(session)) for login, session in SESSIONS.items())
        self.ctx["op_sem_prod"] = dict(self.ctx["op.prod"], login="outro_op", user_id=99,
                                       environments=frozenset(["HOMOLOGACAO"]))

        self.large_text = "".join("linha %05d ação execução\n" % i for i in range(85000))
        self.running_text = (
            "inicio do script\n"
            "conectando com documento_cliente=%s\n"
            "<script>alert(1)</script>\n"
            "etapa 1/50 processada\n"
        ) % SEED_SECRET
        self.terminal_text = "linha terminal concluida\n"

        self.running_path = self._write_ticket_log(TCK_RUNNING, self.running_text, pid=10013)
        self.large_path = self._write_ticket_log(TCK_GRANDE, self.large_text, pid=10017)
        self.terminal_path = self._write_ticket_log(TCK_TERMINAL, self.terminal_text, pid=10035)
        self.svc = TicketService(self.catalog, self.tickets, self.log, log_base_dir=self.logs_dir)

    def _write_ticket_log(self, ticket_id, content, pid=None):
        ticket = self.tickets.get(ticket_id)
        snap = json.loads(ticket["submitted_params"]) if ticket.get("submitted_params") else {}
        script_name = snap.get("script_name") or self.catalog.scripts_get(ticket["script_id"])["name"]
        folder = log_paths.run_log_dir(
            self.logs_dir, ticket["environment"], script_name, ticket["started_at"],
            script_id=ticket["script_id"],
        )
        os.makedirs(folder, exist_ok=True)
        fname = "ticket_%d_%d.log" % (ticket_id, pid or (ticket.get("process_id") or 999))
        path = os.path.join(folder, fname)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        return path

    def _read_all(self, login, ticket_id):
        parts = []
        offset = 0
        while True:
            r = self.svc.read_log(self.ctx[login], str(ticket_id), str(offset))
            self.assertLessEqual(len(r["text"].encode("utf-8")), LOG_MAX_CHARS)
            if not r["has_more"] and not r["text"]:
                return "".join(parts), r
            parts.append(r["text"])
            offset = r["next_offset"]
            if not r["has_more"] and offset >= r["next_offset"]:
                # Verifica leitura seguinte vazia apos o fim
                tail = self.svc.read_log(self.ctx[login], str(ticket_id), str(offset))
                self.assertEqual(tail["text"], "")
                return "".join(parts), r


class TestReadLogValidation(_BaseLog):

    def test_offset_invalido(self):
        for invalid in ("-1", "x", "", "1.5", " 1", "12345678901", None, -1, True, 1.0, ["a"]):
            with self.assertRaises(InvalidOffset, msg=repr(invalid)):
                self.svc.read_log(self.ctx["admin"], "17", invalid)

    def test_offset_valido_em_lista_vale_o_ultimo(self):
        r = self.svc.read_log(self.ctx["admin"], "17", ["0", "10"])
        self.assertGreater(r["next_offset"], 10)

    def test_ticket_inexistente_ou_id_invalido_e_404(self):
        for tid in ("999", "0", "abc", None, "-3"):
            with self.assertRaises(RepoNotFound, msg=repr(tid)):
                self.svc.read_log(self.ctx["admin"], tid, "0")

    def test_fora_do_escopo_e_404(self):
        with self.assertRaises(RepoNotFound):
            self.svc.read_log(self.ctx["op_sem_prod"], str(TCK_RUNNING), "0")
        with self.assertRaises(RepoNotFound):
            self.svc.log_chunks(self.ctx["op_sem_prod"], str(TCK_RUNNING))

    def test_dentro_do_escopo(self):
        r = self.svc.read_log(self.ctx["consulta"], str(TCK_RUNNING), "0")
        self.assertEqual(r["status"], "RUNNING")
        self.assertTrue(r["text"])

    def test_offset_alem_do_fim_retorna_vazio(self):
        r = self.svc.read_log(self.ctx["admin"], str(TCK_TERMINAL), "999999")
        self.assertEqual((r["text"], r["next_offset"]), ("", 999999))
        self.assertTrue(r["terminal"])
        self.assertFalse(r["has_more"])


class TestReadLogContent(_BaseLog):

    def test_running_multiline_secret_crossing_end_is_not_exposed(self):
        masker = masking.Masker()
        masker.register("first-secret-part\nsecond-secret-part")
        self.svc._masker = masker
        with open(self.running_path, "w", encoding="utf-8") as handle:
            handle.write("first-secret-part\n")
        first = self.svc.read_log(self.ctx["admin"], str(TCK_RUNNING), "0")
        self.assertNotIn("first-secret-part", first["text"])
        with open(self.running_path, "a", encoding="utf-8") as handle:
            handle.write("second-secret-part\n")
        second = self.svc.read_log(self.ctx["admin"], str(TCK_RUNNING),
                                   str(first["next_offset"]))
        self.assertNotIn("first-secret-part", second["text"])
        self.assertNotIn("second-secret-part", second["text"])

    def test_long_connection_with_spaces_crossing_slice_is_not_exposed(self):
        secret = "S" * 1200 + "@ " + "T" * 1200
        content = "A" * (LOG_MAX_CHARS - 5000) + " user/" + secret + "@server/SVC "
        content += "B" * 6000 + "\n"
        with open(self.terminal_path, "w", encoding="utf-8") as handle:
            handle.write(content)
        first = self.svc.read_log(self.ctx["admin"], str(TCK_TERMINAL), "0")
        self.assertNotIn("S" * 10, first["text"])
        self.assertNotIn("T" * 10, first["text"])
        second = self.svc.read_log(
            self.ctx["admin"], str(TCK_TERMINAL), str(first["next_offset"])
        )
        self.assertNotIn("S" * 10, second["text"])
        self.assertNotIn("T" * 10, second["text"])

    def test_registered_utf8_secret_crossing_slice_is_not_exposed(self):
        secret = u"á" * 2700
        masker = masking.Masker()
        masker.register(secret)
        self.svc._masker = masker
        content = "A" * (LOG_MAX_CHARS - 5000) + secret + " fim\n"
        with open(self.terminal_path, "w", encoding="utf-8") as handle:
            handle.write(content)
        result = self.svc.read_log(self.ctx["admin"], str(TCK_TERMINAL), "0")
        self.assertNotIn(u"á" * 10, result["text"])
        result = self.svc.read_log(self.ctx["admin"], str(TCK_TERMINAL),
                                   str(result["next_offset"]))
        self.assertNotIn(u"á" * 10, result["text"])

    def test_offset_inside_long_connection_does_not_expose_password(self):
        secret = "S" * 700 + "@" + "T" * 700
        content = "inicio\nconn user/" + secret + "@host:1521/SVC\n"
        with open(self.terminal_path, "w", encoding="utf-8") as handle:
            handle.write(content)
        offset = len("inicio\nconn user/".encode("utf-8")) + 600
        result = self.svc.read_log(self.ctx["admin"], str(TCK_TERMINAL), str(offset))
        self.assertNotIn("S" * 10, result["text"])
        self.assertNotIn("T" * 10, result["text"])

    def test_running_partial_connection_is_not_exposed(self):
        secret = "S" * 700 + "@" + "T" * 700
        with open(self.running_path, "w", encoding="utf-8") as handle:
            handle.write("inicio\nconn user/" + secret[:1000])
        result = self.svc.read_log(self.ctx["admin"], str(TCK_RUNNING), "0")
        self.assertNotIn("S" * 10, result["text"])
        self.assertNotIn("T" * 10, result["text"])
        with open(self.running_path, "a", encoding="utf-8") as handle:
            handle.write(secret[1000:] + "@host:1521/SVC\n")
        result = self.svc.read_log(self.ctx["admin"], str(TCK_RUNNING),
                                   str(result["next_offset"]))
        self.assertNotIn("S" * 10, result["text"])
        self.assertNotIn("T" * 10, result["text"])

    def test_formato_da_resposta(self):
        r = self.svc.read_log(self.ctx["admin"], str(TCK_GRANDE), "0")
        self.assertEqual(
            sorted(r),
            ["has_more", "next_offset", "status", "terminal", "text", "unavailable"],
        )
        self.assertFalse(r["unavailable"])

    def test_limite_de_64k_e_reconstrucao_do_log_de_2mb(self):
        self.assertGreaterEqual(len(self.large_text.encode("utf-8")), 2 * 1024 * 1024)
        r = self.svc.read_log(self.ctx["admin"], str(TCK_GRANDE), "0")
        self.assertEqual(LOG_MAX_CHARS, 65536)
        self.assertLessEqual(len(r["text"].encode("utf-8")), LOG_MAX_CHARS)
        self.assertTrue(r["has_more"])
        self.assertTrue(r["terminal"])
        text, last = self._read_all("admin", TCK_GRANDE)
        self.assertEqual(text, self.large_text)
        self.assertEqual(last["next_offset"], len(self.large_text.encode("utf-8")))
        self.assertFalse(last["has_more"])
        self.assertEqual(last["status"], "SUCCESS")

    def test_base_indisponivel_e_arquivo_ausente(self):
        svc_missing = TicketService(
            self.catalog, self.tickets, self.log,
            log_base_dir=os.path.join(self.logs_dir, "nao_existe"),
        )
        res = svc_missing.read_log(self.ctx["admin"], str(TCK_TERMINAL), "0")
        self.assertTrue(res["unavailable"])
        self.assertEqual(res["text"], "")

        os.remove(self.terminal_path)
        res_empty = self.svc.read_log(self.ctx["admin"], str(TCK_TERMINAL), "0")
        self.assertFalse(res_empty["unavailable"])
        self.assertEqual((res_empty["text"], res_empty["has_more"]), ("", False))

    def test_running_cresce_em_disco_e_termina(self):
        text1, r1 = self._read_all("admin", TCK_RUNNING)
        self.assertFalse(r1["terminal"])
        self.assertEqual(r1["status"], "RUNNING")
        self.assertIn("etapa 1/50 processada", text1)

        r = self.svc.read_log(self.ctx["admin"], str(TCK_RUNNING), str(r1["next_offset"]))
        self.assertEqual(r["text"], "")

        with open(self.running_path, "a", encoding="utf-8") as fh:
            fh.write("etapa 2/50 processada\n")
        r2 = self.svc.read_log(self.ctx["admin"], str(TCK_RUNNING), str(r1["next_offset"]))
        self.assertIn("etapa 2/50 processada", r2["text"])
        self.assertFalse(r2["terminal"])

        with open(self.running_path, "a", encoding="utf-8") as fh:
            fh.write("Script concluido com retorno 0.\n")
        self.tickets._store.tickets[TCK_RUNNING]["status"] = "SUCCESS"
        r3 = self.svc.read_log(self.ctx["admin"], str(TCK_RUNNING), str(r2["next_offset"]))
        self.assertTrue(r3["terminal"])
        self.assertEqual(r3["status"], "SUCCESS")
        self.assertIn("Script concluido com retorno 0.", r3["text"])

    def test_segredo_mascarado(self):
        text, _ = self._read_all("admin", TCK_RUNNING)
        self.assertIn("conectando com documento_cliente=****", text)
        self.assertNotIn(SEED_SECRET, text)

    def test_html_preservado_como_texto(self):
        text, _ = self._read_all("admin", TCK_RUNNING)
        self.assertIn("<script>alert(1)</script>", text)


class TestLogChunks(_BaseLog):

    def test_running_download_does_not_expose_partial_connection(self):
        secret = "S" * 700 + "@" + "T" * 700
        with open(self.running_path, "w", encoding="utf-8") as handle:
            handle.write("inicio\nconn user/" + secret)
        _ticket_id, chunks = self.svc.log_chunks(self.ctx["admin"], str(TCK_RUNNING))
        content = "".join(chunks)
        self.assertNotIn("S" * 10, content)
        self.assertNotIn("T" * 10, content)

    def test_download_integro_do_log_de_2mb(self):
        tid, chunks = self.svc.log_chunks(self.ctx["admin"], str(TCK_GRANDE))
        self.assertEqual(tid, TCK_GRANDE)
        items = list(chunks)
        self.assertGreater(len(items), 1)
        self.assertEqual("".join(items), self.large_text)

    def test_download_mascara_segredo_em_streaming(self):
        _tid, chunks = self.svc.log_chunks(self.ctx["admin"], str(TCK_RUNNING))
        downloaded = "".join(chunks)
        self.assertIn("conectando com documento_cliente=****", downloaded)
        self.assertNotIn(SEED_SECRET, downloaded)

    def test_escopo_validado_antes_do_streaming(self):
        with mock.patch.object(log_area, "open_log_file") as open_mock:
            with self.assertRaises(RepoNotFound):
                self.svc.log_chunks(self.ctx["op_sem_prod"], str(TCK_RUNNING))
            open_mock.assert_not_called()

    def test_falha_no_meio_encerra_com_marcador(self):
        first_chunk = ("primeira linha " + ("x" * 200) + "\n").encode("utf-8")

        def falhar_na_segunda(_handle, _chunk):
            yield first_chunk
            raise OSError("EIO")

        with mock.patch.object(log_area, "stream_bytes", side_effect=falhar_na_segunda):
            _tid, chunks = self.svc.log_chunks(self.ctx["admin"], str(TCK_GRANDE))
            items = list(chunks)
        self.assertGreaterEqual(len(items), 2)
        self.assertEqual(items[-1], DOWNLOAD_INTERRUPTED_MARKER)


if __name__ == "__main__":
    unittest.main()
