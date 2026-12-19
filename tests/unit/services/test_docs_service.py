# -*- coding: utf-8 -*-
"""Serviço dos documentos em HTML (CR-043, §2, §5 e §8; imagens do CR-044, §4 e §7)."""
import logging
import os
import re
import shutil
import tempfile
import unittest
from unittest import mock

from tests.support import _testenv

from sss.core import rbac
from sss.services import docs_service
from sss.services.docs_service import (DocDenied, DocNotFound, Document, DocsService,
                                       ImageNotFound)

LOG = logging.getLogger("sss_test_docs")
LOG.addHandler(logging.NullHandler())
LOG.propagate = False


def _ctx(features=(), is_admin="N", active="Y"):
    return rbac.user_context({
        "user_id": 7, "login": "maria", "profile_id": 2, "active_user": active,
        "active_profile": "Y", "is_admin": is_admin, "perm_version": 1,
        "features": list(features), "environments": [], "scripts": []})


def _href(key):
    return "/sss/docs/%s" % key


class _Root(unittest.TestCase):
    """Raiz temporária com os três documentos da lista fechada."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.root = os.path.join(self.tmp, "app")
        os.makedirs(os.path.join(self.root, "docs", "manual"))
        self.write("docs/manual/MANUAL_DO_USUARIO.md",
                   u"# Manual\n\n## Início\n\nVeja o [README](../../README.md).\n")
        self.write("README.md", u"# README\n\n## Arquitetura\n\n[AGENTS](AGENTS.md#regras)\n")
        self.write("AGENTS.md", u"# AGENTS\n\n## Regras\n")
        self.svc = DocsService(self.root, LOG)

    def path(self, rel):
        return os.path.join(self.root, *rel.split("/"))

    def write(self, rel, text, mtime=None):
        with open(self.path(rel), "w", encoding="utf-8") as handle:
            handle.write(text)
        if mtime is not None:
            os.utime(self.path(rel), (mtime, mtime))


class AccessTest(_Root):

    def test_manual_para_qualquer_autenticado(self):
        data = self.svc.document(_ctx(), "manual", _href)
        self.assertEqual(data["title"], u"Manual do usuário")
        self.assertIn('<a href="/sss/docs/readme">README</a>', data["body"])
        self.assertEqual(data["documents"], [{"key": "manual", "title": u"Manual do usuário"}])
        self.assertEqual([e["id"] for e in data["toc"]], ["inicio"])

    def test_tecnicos_exigem_view_tech_docs(self):
        for key in ("readme", "agents"):
            with self.subTest(key=key):
                with self.assertRaises(DocDenied):
                    self.svc.document(_ctx(["VIEW_LOGS", "MANAGE_SETTINGS"]), key, _href)
                data = self.svc.document(_ctx(["VIEW_TECH_DOCS"]), key, _href)
                self.assertEqual([d["key"] for d in data["documents"]],
                                 ["manual", "readme", "agents"])

    def test_administrador_ve_tudo_e_inativo_nada(self):
        for key in ("manual", "readme", "agents"):
            self.assertTrue(docs_service.can_read(_ctx(is_admin="Y"), key))
            self.assertFalse(docs_service.can_read(_ctx(["VIEW_TECH_DOCS"], active="N"), key))
        with self.assertRaises(DocDenied):
            self.svc.document(_ctx(active="N"), "manual", _href)

    def test_chave_fora_da_lista(self):
        for key in ("", "../README", "README.md", "project_context", "MANUAL"):
            with self.subTest(key=key):
                self.assertFalse(docs_service.can_read(_ctx(is_admin="Y"), key))
                with self.assertRaises(DocNotFound):
                    self.svc.document(_ctx(is_admin="Y"), key, _href)

    def test_link_entre_documentos_com_ancora(self):
        body = self.svc.document(_ctx(["VIEW_TECH_DOCS"]), "readme", _href)["body"]
        self.assertIn('<a href="/sss/docs/agents#regras">AGENTS</a>', body)

    def test_lista_fechada_fixa(self):
        self.assertEqual([(d.key, d.path, d.feature) for d in docs_service.DOCUMENTS], [
            ("manual", "docs/manual/MANUAL_DO_USUARIO.md", None),
            ("readme", "README.md", "VIEW_TECH_DOCS"),
            ("agents", "AGENTS.md", "VIEW_TECH_DOCS")])


class RefusalTest(_Root):

    def _refused(self, key="readme", reason=None):
        with mock.patch.object(self.svc, "_log") as log, self.assertRaises(DocNotFound):
            self.svc.document(_ctx(is_admin="Y"), key, _href)
        log.warning.assert_called_once()
        if reason:
            self.assertIn(reason, log.warning.call_args[0])
        self.assertNotIn(self.tmp, repr(log.warning.call_args), "sem o caminho real no log")

    def test_ausente(self):
        os.remove(self.path("README.md"))
        self._refused(reason="ausente")

    def test_link_simbolico_para_fora_da_raiz(self):
        outside = os.path.join(self.tmp, "segredo.md")
        with open(outside, "w", encoding="utf-8") as handle:
            handle.write("# segredo\n")
        os.remove(self.path("README.md"))
        os.symlink(outside, self.path("README.md"))
        self._refused(reason="fora da raiz")

    def test_link_simbolico_dentro_da_raiz_e_aceito(self):
        os.remove(self.path("AGENTS.md"))
        os.symlink(self.path("README.md"), self.path("AGENTS.md"))
        body = self.svc.document(_ctx(is_admin="Y"), "agents", _href)["body"]
        self.assertIn("Arquitetura", body)

    def test_caminho_com_ponto_ponto(self):
        outside = os.path.join(self.tmp, "fora.md")
        with open(outside, "w", encoding="utf-8") as handle:
            handle.write("# fora\n")
        doc = Document("readme", "x", "../fora.md", None)
        with mock.patch.dict(docs_service._BY_KEY, {"readme": doc}):
            self._refused(reason="fora da raiz")

    def test_oculto(self):
        self.write(".oculto.md", "# x\n")
        doc = Document("readme", "x", ".oculto.md", None)
        with mock.patch.dict(docs_service._BY_KEY, {"readme": doc}):
            self._refused(reason="oculto")

    def test_pasta(self):
        os.remove(self.path("README.md"))
        os.mkdir(self.path("README.md"))
        self._refused(reason="nao e arquivo regular")

    def test_acima_do_limite(self):
        svc = DocsService(self.root, LOG, max_bytes=64)
        self.write("README.md", "x" * 65)
        with mock.patch.object(svc, "_log") as log, self.assertRaises(DocNotFound):
            svc.document(_ctx(is_admin="Y"), "readme", _href)
        self.assertEqual(log.warning.call_args[0][2], "acima do limite de 64 bytes")
        self.write("README.md", "x" * 64)
        self.assertIn("x" * 64, svc.document(_ctx(is_admin="Y"), "readme", _href)["body"])

    def test_acima_do_limite_nem_abre_o_arquivo(self):
        svc = DocsService(self.root, LOG, max_bytes=64)
        self.write("README.md", "x" * 65)
        with mock.patch.object(docs_service, "open", create=True) as opened:
            with self.assertRaises(DocNotFound):
                svc.document(_ctx(is_admin="Y"), "readme", _href)
        opened.assert_not_called()

    def test_utf8_invalido_trocado(self):
        with open(self.path("README.md"), "wb") as handle:
            handle.write(b"# T\xedtulo \xff\n")
        body = self.svc.document(_ctx(is_admin="Y"), "readme", _href)["body"]
        self.assertIn(u"T\ufffdtulo \ufffd", body)

    def test_recusado_nao_entra_no_cache(self):
        self.svc.document(_ctx(is_admin="Y"), "readme", _href)
        os.remove(self.path("README.md"))
        with self.assertRaises(DocNotFound):
            self.svc.document(_ctx(is_admin="Y"), "readme", _href)


class CacheTest(_Root):

    def _convert_calls(self):
        return mock.patch.object(docs_service.markdown_html, "convert",
                                 wraps=docs_service.markdown_html.convert)

    def test_reaproveita_a_mesma_versao(self):
        with self._convert_calls() as convert:
            first = self.svc.document(_ctx(is_admin="Y"), "readme", _href)
            second = self.svc.document(_ctx(is_admin="Y"), "readme", _href)
        self.assertEqual(convert.call_count, 1)
        self.assertEqual(first["body"], second["body"])

    def test_invalida_por_data(self):
        self.write("README.md", "# A\n", mtime=1000000000)
        self.svc.document(_ctx(is_admin="Y"), "readme", _href)
        self.write("README.md", "# B\n", mtime=1000000100)
        self.assertIn(">B<", self.svc.document(_ctx(is_admin="Y"), "readme", _href)["body"])

    def test_invalida_por_tamanho(self):
        self.write("README.md", "# A\n", mtime=1000000000)
        self.svc.document(_ctx(is_admin="Y"), "readme", _href)
        self.write("README.md", "# BB\n", mtime=1000000000)
        self.assertIn(">BB<", self.svc.document(_ctx(is_admin="Y"), "readme", _href)["body"])

    def test_invalida_por_troca_do_arquivo_com_mesma_data_e_tamanho(self):
        self.write("README.md", "# A\n", mtime=1000000000)
        self.svc.document(_ctx(is_admin="Y"), "readme", _href)
        novo = self.path("README.md.novo")
        with open(novo, "w", encoding="utf-8") as handle:
            handle.write("# B\n")
        os.utime(novo, (1000000000, 1000000000))
        # Como o rsync -a: outro inode, mesma data e mesmo tamanho.
        os.replace(novo, self.path("README.md"))
        self.assertIn(">B<", self.svc.document(_ctx(is_admin="Y"), "readme", _href)["body"])

    def test_documentos_de_cada_usuario_nao_vazam_pelo_cache(self):
        self.svc.document(_ctx(is_admin="Y"), "manual", _href)
        data = self.svc.document(_ctx(), "manual", _href)
        self.assertEqual([d["key"] for d in data["documents"]], ["manual"])


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
IMAGE_BASE = "/sss/docs/image/"
MANUAL_COM_IMAGEM = u"# M\n\n## A\n\n![Tela](img/CT-01_1.png)\n"


class ImagesServiceTest(_Root):
    """CR-044 §4: imagens só do manual, da pasta, por nome de lista fechada."""

    def setUp(self):
        super().setUp()
        os.makedirs(self.path("docs/manual/img"))
        self.put("CT-01_1.png")

    def put(self, name, data=PNG):
        with open(self.path("docs/manual/img/" + name), "wb") as handle:
            handle.write(data)

    def _refused(self, name, reason, ctx=None):
        with mock.patch.object(self.svc, "_log") as log, self.assertRaises(ImageNotFound):
            self.svc.image(ctx or _ctx(), name)
        log.warning.assert_called_once()
        self.assertIn(reason, log.warning.call_args[0])
        self.assertNotIn(self.tmp, repr(log.warning.call_args), "sem o caminho real no log")

    def test_imagem_aceita_para_qualquer_autenticado(self):
        path, size = self.svc.image(_ctx(), "CT-01_1.png")
        self.assertEqual(path, os.path.join(os.path.realpath(self.root), "docs", "manual", "img",
                                            "CT-01_1.png"))
        self.assertEqual(size, len(PNG))
        self.assertEqual(b"".join(docs_service.read_chunks(path, chunk=7)), PNG)

    def test_inativo_negado(self):
        with self.assertRaises(DocDenied):
            self.svc.image(_ctx(active="N"), "CT-01_1.png")

    def test_nomes_fora_do_padrao(self):
        for name in ("", "../README.md", "../../AGENTS.md", "img/CT-01_1.png", ".oculto.png",
                     "CT-01_1.PNG", "a.jpg", "a.png.svg", "a b.png", "a%2e.png", "a\\b.png",
                     "%s.png" % ("a" * 61), "CT-01_1.png/", "CT-01_1.png\x00"):
            with self.subTest(name=name):
                self._refused(name, "nome fora do padrao")

    def test_ausente(self):
        self._refused("CT-99_9.png", "ausente")

    def test_link_simbolico_recusado_mesmo_dentro_da_pasta(self):
        os.symlink(self.path("docs/manual/img/CT-01_1.png"), self.path("docs/manual/img/link.png"))
        self._refused("link.png", "link simbolico")
        outside = os.path.join(self.tmp, "fora.png")
        with open(outside, "wb") as handle:
            handle.write(PNG)
        os.symlink(outside, self.path("docs/manual/img/fora.png"))
        self._refused("fora.png", "link simbolico")

    def test_pasta_de_imagens_fora_da_raiz(self):
        outside = os.path.join(self.tmp, "img_fora")
        os.makedirs(outside)
        with open(os.path.join(outside, "CT-01_1.png"), "wb") as handle:
            handle.write(PNG)
        shutil.rmtree(self.path("docs/manual/img"))
        os.symlink(outside, self.path("docs/manual/img"))
        self._refused("CT-01_1.png", "pasta fora da raiz")

    def test_nao_regular(self):
        os.makedirs(self.path("docs/manual/img/pasta.png"))
        self._refused("pasta.png", "nao e arquivo regular")

    def test_limite(self):
        svc = DocsService(self.root, LOG, image_max_bytes=len(PNG))
        self.assertEqual(svc.image(_ctx(), "CT-01_1.png")[1], len(PNG))
        self.put("grande.png", PNG + b"x")
        with mock.patch.object(svc, "_log") as log, self.assertRaises(ImageNotFound):
            svc.image(_ctx(), "grande.png")
        message = log.warning.call_args[0][0] % log.warning.call_args[0][1:]
        self.assertIn("acima do limite", message)

    def test_manual_com_img_e_tecnicos_sem(self):
        self.write("docs/manual/MANUAL_DO_USUARIO.md", MANUAL_COM_IMAGEM)
        self.write("README.md", u"# R\n\n## A\n\n![Tela](docs/manual/img/CT-01_1.png)\n")
        body = self.svc.document(_ctx(is_admin="Y"), "manual", _href, IMAGE_BASE)["body"]
        self.assertIn('<img src="/sss/docs/image/CT-01_1.png" alt="Tela"', body)
        body = self.svc.document(_ctx(is_admin="Y"), "readme", _href, IMAGE_BASE)["body"]
        self.assertNotIn("<img", body)
        self.assertIn("<p>Tela</p>", body)

    def test_cache_considera_o_endereco_das_imagens(self):
        self.write("docs/manual/MANUAL_DO_USUARIO.md", MANUAL_COM_IMAGEM)
        sem = self.svc.document(_ctx(), "manual", _href)["body"]
        com = self.svc.document(_ctx(), "manual", _href, IMAGE_BASE)["body"]
        self.assertNotIn("<img", sem)
        self.assertIn("<img", com)


class RealManualImagesTest(unittest.TestCase):
    """CR-044 §7: o manual real só cita imagens que existem na pasta e cabem no limite."""

    def test_imagens_citadas_existem_e_cabem(self):
        rel = "docs/manual/MANUAL_DO_USUARIO.md"
        with open(os.path.join(_testenv.APP_DIR, *rel.split("/")), encoding="utf-8") as handle:
            text = handle.read()
        svc = DocsService(_testenv.APP_DIR, LOG)
        for name in re.findall(r"!\[[^\]]*\]\(img/([^)]+)\)", text):
            with self.subTest(name=name):
                self.assertLessEqual(svc.image(_ctx(), name)[1], docs_service.IMAGE_MAX_BYTES)


class RealDocsLimitTest(unittest.TestCase):
    """§5: o limite é proteção; a funcionalidade precisa ficar no ar. Quando um documento passar da
    metade do limite, aumente DOC_MAX_BYTES no mesmo commit, antes de chegar ao servidor."""

    def test_documentos_reais_abaixo_da_metade_do_limite(self):
        for doc in docs_service.DOCUMENTS:
            with self.subTest(doc=doc.path):
                size = os.path.getsize(os.path.join(_testenv.APP_DIR, *doc.path.split("/")))
                self.assertLess(size, docs_service.DOC_MAX_BYTES // 2,
                                "aumente docs_service.DOC_MAX_BYTES (CR-043, §5)")

    def test_documentos_reais_abrem_pelo_servico(self):
        svc = DocsService(_testenv.APP_DIR, LOG)
        for doc in docs_service.DOCUMENTS:
            with self.subTest(doc=doc.key):
                data = svc.document(_ctx(is_admin="Y"), doc.key, _href)
                self.assertTrue(data["body"].startswith("<h1 "))
                self.assertTrue(data["toc"])


if __name__ == "__main__":
    unittest.main()
