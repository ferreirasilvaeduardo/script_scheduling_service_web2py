# -*- coding: utf-8 -*-
"""Testes da tela de Saidas em disco compartilhado (Fase 3; zero BLOB no banco)."""
from tests.support import _testenv  # noqa: F401
import datetime
import io
import logging
import os
import shutil
import tempfile
import unittest
import zipfile
from unittest import mock

from sss.config import log_paths
from sss.core import security
from sss.persistence import repo_factory
from sss.persistence.repo_errors import RepoNotFound
from sss.services import admin_crud
from sss.services import auth_service
from sss.services import output_browse_service as browse
from sss.services.output_browse_service import InvalidRequest, OutputBrowseService

IP = "10.1.2.3"
SESSIONS = {
    "admin": {"user_id": 1, "login": "admin", "profile_id": 1, "perm_version": 1, "session_epoch": 0},
    "op.prod": {"user_id": 2, "login": "op.prod", "profile_id": 2, "perm_version": 1, "session_epoch": 0},
    "consulta": {"user_id": 3, "login": "consulta", "profile_id": 3, "perm_version": 1, "session_epoch": 0},
}
TID, SID, ENV, SLUG = 17, 1, "PRODUCAO", "carga_diaria"


class _Base(unittest.TestCase):

    def setUp(self):
        patcher = mock.patch.object(security, "ITERATIONS", 1000)
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ, {repo_factory.ENV_DEV_PASSWORD: "senha-dev-de-teste-123"})
        env.start()
        self.addCleanup(env.stop)
        repo_factory.configure({"app": {"data_backend": "FAKE"}})
        repo_factory.reset_singletons()
        self.addCleanup(repo_factory.reset_singletons)
        self.addCleanup(repo_factory.configure, None)
        self.tickets = repo_factory.get("tickets")
        self.catalog = repo_factory.get("catalog")
        self.audit = repo_factory.get("audit")
        log = logging.getLogger("sss_teste_saidas")
        log.addHandler(logging.NullHandler())
        log.propagate = False
        auth = auth_service.AuthService(
            repo_factory.get("users"), repo_factory.get("rbac"),
            self.catalog, self.audit, 5, 900, log,
        )
        self.ctx = dict((login, auth.revalidate(session)) for login, session in SESSIONS.items())
        self.ctx["op_sem_prod"] = dict(self.ctx["op.prod"], environments=frozenset(["HOMOLOGACAO"]))
        self.out_base = os.path.realpath(tempfile.mkdtemp(prefix="sss_browse_"))
        self.addCleanup(shutil.rmtree, self.out_base, True)
        self.svc = OutputBrowseService(
            self.tickets, self.catalog, self.audit, log, output_base_dir=self.out_base
        )
        t17 = self.tickets.get(TID)
        self.day_start = t17["started_at"].replace(hour=0, minute=0, second=0, microsecond=0)
        self.day = self.day_start.strftime("%Y-%m-%d")
        self._write_ticket_files(TID, ENV, SLUG, t17["started_at"], {
            "resumo.txt": b"Carga concluida: 1200 linhas processadas.\n",
            "rejeitados/linhas_rejeitadas.csv": b"linha;motivo\n17;data invalida\n42;valor negativo\n",
        })

    def _write_ticket_files(self, tid, env_name, slug, dt, mapping):
        y, m, d, hh, mi = log_paths.minute_parts(dt)
        tdir = os.path.join(
            self.out_base, log_paths.environment_dir(env_name), slug, y, m, d, hh, mi, "ticket_%d" % tid
        )
        os.makedirs(tdir, 0o700)
        for rel, payload in mapping.items():
            full = os.path.join(tdir, rel)
            os.makedirs(os.path.dirname(full), 0o700, exist_ok=True)
            with open(full, "wb") as f:
                f.write(payload)
        return tdir

    def _audits(self):
        return [a for a in self.audit.list(page=1, size=100)["items"] if a["action"] == browse.AUDIT_ACTION]


class TestNavegacao(_Base):

    def test_niveis_ambiente_script_dia_ticket_e_fallback_slug(self):
        self.assertTrue(self.svc.base_available())
        envs = self.svc.environments(self.ctx["op.prod"])
        self.assertEqual([(e["environment"], e["count"]) for e in envs], [(ENV, 1)])
        scripts = self.svc.scripts(self.ctx["op.prod"], ENV)
        self.assertEqual(
            [(s["script_dir"], s["script_name"], s["count"]) for s in scripts],
            [(SLUG, "carga_diaria", 1)],
        )
        # Pasta de script antigo renomeado/removido do catalogo faz fallback para o proprio slug.
        self._write_ticket_files(18, ENV, "script_legado_removido", self.day_start, {"a.txt": b"1"})
        scripts2 = self.svc.scripts(self.ctx["op.prod"], ENV)
        self.assertIn(("script_legado_removido", "script_legado_removido", 1),
                      [(s["script_dir"], s["script_name"], s["count"]) for s in scripts2])
        days = self.svc.days(self.ctx["op.prod"], ENV, SLUG)
        self.assertEqual(days["script_name"], "carga_diaria")
        self.assertEqual([d["day"] for d in days["days"]], [self.day_start])
        result = self.svc.tickets(self.ctx["op.prod"], ENV, SLUG, self.day)
        self.assertEqual(([t["id"] for t in result["items"]], result["total"]), ([TID], 1))
        self.assertEqual(result["items"][0]["file_count"], 2)
        self.assertEqual(result["items"][0]["requested_by"], u"você", "solicitante mascarado sem VIEW_AUDIT")
        self.assertEqual(self.svc.tickets(self.ctx["admin"], ENV, SLUG, self.day)["items"][0]["requested_by"], "op.prod")
        other_day = (self.day_start - datetime.timedelta(days=1)).strftime("%Y-%m-%d")
        self.assertEqual(self.svc.tickets(self.ctx["op.prod"], ENV, SLUG, other_day)["total"], 0, "outro dia")

    def test_diretorio_base_inexistente_sem_erro_500(self):
        svc_missing = OutputBrowseService(
            self.tickets, self.catalog, self.audit, logging.getLogger("x"),
            output_base_dir=os.path.join(self.out_base, "nao_montado"),
        )
        self.assertFalse(svc_missing.base_available())
        self.assertEqual(svc_missing.environments(self.ctx["admin"]), [])
        self.assertEqual(svc_missing.scripts(self.ctx["admin"], ENV), [])

    def test_escopo_e_funcionalidade(self):
        self.assertEqual(self.svc.environments(self.ctx["op_sem_prod"]), [])
        for call in (lambda: self.svc.scripts(self.ctx["op_sem_prod"], ENV),
                     lambda: self.svc.days(self.ctx["op_sem_prod"], ENV, SLUG),
                     lambda: self.svc.tickets(self.ctx["op_sem_prod"], ENV, SLUG, self.day),
                     lambda: self.svc.files(self.ctx["op_sem_prod"], TID),
                     lambda: self.svc.zip_download(self.ctx["op_sem_prod"], IP, TID),
                     lambda: self.svc.file_download(self.ctx["op_sem_prod"], IP, TID, "resumo.txt")):
            with self.assertRaises(RepoNotFound):
                call()
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.environments(self.ctx["consulta"])

    def test_parametros_fora_do_formato(self):
        for day in ("22/10/2026", "2026-13-01", "", None):
            with self.assertRaises(InvalidRequest):
                self.svc.tickets(self.ctx["op.prod"], ENV, SLUG, day)
        for bad_slug in ("../x", "a/b", "", None):
            with self.assertRaises(InvalidRequest):
                self.svc.days(self.ctx["op.prod"], ENV, bad_slug)
        for value in ("x", "0", "-1", None):
            with self.assertRaises(InvalidRequest):
                self.svc.files(self.ctx["op.prod"], value)
        with self.assertRaises(RepoNotFound):
            self.svc.files(self.ctx["op.prod"], 1)  # ticket sem pasta em disco


class TestArquivosEDownloads(_Base):

    def test_indice_do_disco_sem_pastas(self):
        result = self.svc.files(self.ctx["op.prod"], str(TID))
        self.assertEqual(result["total"], 2)
        self.assertEqual([(f["folder"], f["base"]) for f in result["items"]],
                         [("rejeitados", "linhas_rejeitadas.csv"), ("", "resumo.txt")])
        self.assertEqual(result["ticket"]["script_name"], "carga_diaria")
        self.assertEqual(self._audits(), [], "navegar nao audita")

    def test_zip_completo_em_streaming_auditado(self):
        tid, parts = self.svc.zip_download(self.ctx["op.prod"], IP, TID)
        data = b"".join(parts)
        self.assertEqual(tid, TID)
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            self.assertIsNone(zf.testzip())
            self.assertEqual(sorted(zf.namelist()), ["rejeitados/linhas_rejeitadas.csv", "resumo.txt"])
        audits = self._audits()
        self.assertEqual(len(audits), 1)
        self.assertEqual((audits[0]["actor"], audits[0]["entity"], audits[0]["entity_id"], audits[0]["source_ip"]),
                         ("op.prod", "tbsss_tickets", TID, IP))
        self.assertIn("zip completo", audits[0]["detail"])

    def test_um_arquivo_pelo_nome_exato_em_disco(self):
        name, size, parts = self.svc.file_download(self.ctx["op.prod"], IP, TID, "rejeitados/linhas_rejeitadas.csv")
        data = b"".join(parts)
        self.assertEqual((name, size, data), ("linhas_rejeitadas.csv", len(data),
                                              b"linha;motivo\n17;data invalida\n42;valor negativo\n"))
        self.assertIn("rejeitados/linhas_rejeitadas.csv", self._audits()[0]["detail"])

    def test_nome_fora_da_pasta_recusado_sem_auditar(self):
        for name in ("../resumo.txt", "/resumo.txt", "rejeitados", "rejeitados/", "nao_existe.txt", "Resumo.txt"):
            with self.assertRaises((RepoNotFound, InvalidRequest)):
                self.svc.file_download(self.ctx["op.prod"], IP, TID, name)
        for name in ("", None, "x" * (browse.NAME_MAX + 1)):
            with self.assertRaises(InvalidRequest):
                self.svc.file_download(self.ctx["op.prod"], IP, TID, name)
        self.assertEqual(self._audits(), [])

    def test_nome_para_download(self):
        self.assertEqual(browse.download_name("a/b/rel\"at;o\\rio.csv"), "relatorio.csv")
        self.assertEqual(browse.download_name("pasta/"), "arquivo")
        self.assertEqual(browse.download_name(u"saída/relatório.txt"), u"relatório.txt")


if __name__ == "__main__":
    unittest.main()
