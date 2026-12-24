# -*- coding: utf-8 -*-
"""Testes da ferramenta sync_manual_images.py (CR-044, fase I3; especificação §6 e §7).

Raiz e rodada falsas em pasta temporária: cópia só do que mudou, bloco inserido uma vez depois do
item ou parágrafo que cita a figura primeiro, atualização sem duplicar, remoção do que deixou de
ser citado, recusas sem gravar nada e --check. No fim, o manual real em dia com a rodada oficial.
"""
from tests.support import _testenv  # noqa: F401

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

_TOOLS = os.path.join(_testenv._app_dir, "dev", "others", "homologation", "tools", "manual")
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)

import sync_manual_images as sync  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 32
REAL_ROUND = os.path.join(_testenv._app_dir, "dev", "others", "homologation", "evidence_20261224")
MANUAL = (u"# Manual\n\n## Entrar\n\n"
          u"1. **Entrar (Figuras 1 e 2):**\n"
          u"   * Digite a senha.\n"
          u"2. **Trocar a senha:** veja a tela.\n\n"
          u"Texto solto que cita a Figura 3.\n"
          u"Continua o parágrafo.\n\n"
          u"## Fim\n")


class SyncManualImagesTest(unittest.TestCase):

    def setUp(self):
        self.base = tempfile.mkdtemp(prefix="sss_test_sync_img_")
        self.addCleanup(shutil.rmtree, self.base, True)
        self.root = os.path.join(self.base, "repo")
        self.round = os.path.join(self.base, "rodada")
        os.makedirs(os.path.join(self.root, "docs", "manual"))
        os.makedirs(self.round)
        self.figures = [("CT-01_1.png", u"Tela de login"), ("CT-01_2.png", u"Senha errada"),
                        ("CT-01_3.png", u"Minha senha")]
        self.write_round()
        self.write_manual(MANUAL)

    # -- apoio -------------------------------------------------------------
    def write_round(self, size=None):
        order = sync.load_order()
        figures = []
        for n, (name, caption) in enumerate(self.figures, 1):
            figures.append({"n": n, "file": name, "caption": caption})
            with open(os.path.join(self.round, name), "wb") as fh:
                fh.write(PNG if size is None else b"x" * size)
        with io.open(os.path.join(self.round, "results.json"), "w", encoding="utf-8") as fh:
            fh.write(json.dumps({order[0]: {"figures": figures}}, ensure_ascii=False))

    def write_manual(self, text):
        with io.open(self.manual_path(), "w", encoding="utf-8", newline="") as fh:
            fh.write(text)

    def manual_path(self):
        return os.path.join(self.root, "docs", "manual", "MANUAL_DO_USUARIO.md")

    def manual(self):
        with io.open(self.manual_path(), encoding="utf-8", newline="") as fh:
            return fh.read()

    def img(self, name=""):
        return os.path.join(self.root, "docs", "manual", "img", name)

    def run_tool(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = sync.main([self.round, "--root", self.root] + list(extra))
        return code, out.getvalue() + err.getvalue()

    # -- testes ------------------------------------------------------------
    def test_copia_e_insere_um_bloco_por_figura(self):
        code, out = self.run_tool()
        self.assertEqual(code, 0, out)
        names = ["CT-01_1.png", "CT-01_2.png", "CT-01_3.png"]
        self.assertEqual(sorted(os.listdir(self.img())), names)
        text = self.manual()
        expected = (u"1. **Entrar (Figuras 1 e 2):**\n"
                    u"   * Digite a senha.\n\n"
                    u"   ![Tela de login](img/CT-01_1.png)\n"
                    u"   *Figura 1 — Tela de login*\n\n"
                    u"   ![Senha errada](img/CT-01_2.png)\n"
                    u"   *Figura 2 — Senha errada*\n"
                    u"2. **Trocar a senha:**")
        self.assertIn(expected, text)
        self.assertIn(u"Continua o parágrafo.\n\n![Minha senha](img/CT-01_3.png)\n"
                      u"*Figura 3 — Minha senha*\n\n## Fim", text)
        for n in (1, 2, 3):
            self.assertEqual(text.count(u"*Figura %d — " % n), 1)

    def test_segunda_execucao_nao_duplica_nem_copia(self):
        self.run_tool()
        first = self.manual()
        stamp = os.stat(self.img("CT-01_1.png")).st_mtime_ns
        code, out = self.run_tool()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.manual(), first)
        self.assertIn("0 copiada(s), 0 apagada(s), manual sem mudança", out)
        self.assertEqual(os.stat(self.img("CT-01_1.png")).st_mtime_ns, stamp)

    def test_atualiza_legenda_e_imagem_sem_duplicar(self):
        self.run_tool()
        self.figures[0] = ("CT-01_1.png", u"Login novo")
        self.write_round(size=64)
        code, out = self.run_tool()
        self.assertEqual(code, 0, out)
        text = self.manual()
        self.assertNotIn(u"Tela de login", text)
        self.assertEqual(text.count(u"![Login novo](img/CT-01_1.png)"), 1)
        self.assertIn("3 copiada(s)", out)  # a rodada regravou as três capturas
        self.assertEqual(os.path.getsize(self.img("CT-01_1.png")), 64)

    def test_remove_o_que_deixou_de_ser_citado(self):
        self.run_tool()
        self.write_manual(self.manual().replace(u"cita a Figura 3", u"não cita nada"))
        code, out = self.run_tool()
        self.assertEqual(code, 0, out)
        self.assertNotIn(u"Figura 3", self.manual())
        self.assertNotIn(u"CT-01_3.png", self.manual())
        self.assertFalse(os.path.exists(self.img("CT-01_3.png")))
        self.assertIn("1 apagada(s)", out)
        sem_blocos = sync.strip_blocks(self.manual().split("\n"))
        expected = MANUAL.replace(u"cita a Figura 3", u"não cita nada")
        self.assertEqual("\n".join(sem_blocos), expected)

    def test_figura_so_no_titulo_vai_ao_fim_da_secao(self):
        self.write_manual(u"# M\n\n## Tela (Figura 2)\n\nTexto.\n\nMais texto.\n\n## Outra\n")
        self.assertEqual(self.run_tool()[0], 0)
        self.assertIn(u"Mais texto.\n\n![Senha errada](img/CT-01_2.png)\n"
                      u"*Figura 2 — Senha errada*\n\n## Outra", self.manual())

    def test_intervalo_e_lista(self):
        self.assertEqual(sync.citations(u"Figuras 6 a 9 e Figura 12"), [6, 7, 8, 9, 12])
        self.assertEqual(sync.citations(u"(Figuras 11, 12 e 14)"), [11, 12, 14])
        self.assertEqual(sync.citations(u"sem figura"), [])

    def assert_refused(self, fragment):
        before = self.manual()
        code, out = self.run_tool()
        self.assertEqual(code, 2, out)
        self.assertIn(fragment, out)
        self.assertEqual(self.manual(), before)
        self.assertFalse(os.path.exists(self.img()))

    def test_recusa_figura_que_a_rodada_nao_tem(self):
        self.write_manual(MANUAL.replace(u"Figura 3", u"Figura 9"))
        self.assert_refused(u"rodada não tem: 9")

    def test_recusa_acima_do_limite(self):
        self.write_round(size=sync.IMAGE_MAX_BYTES + 1)
        self.assert_refused(u"acima do limite")

    def test_recusa_nome_fora_do_padrao(self):
        self.figures[1] = ("CT 01.png", u"Senha errada")
        self.write_round()
        self.assert_refused(u"nome fora do padrão")

    def test_recusa_legenda_com_marcacao(self):
        for caption in (u"Tela [x]", u"Tela *forte*", u"_inicio", u"Tela `x`"):
            self.figures[0] = ("CT-01_1.png", caption)
            self.write_round()
            self.assert_refused(u"legenda vazia ou com marcação")

    def test_aceita_sublinhado_no_meio_da_palavra(self):
        self.figures[0] = ("CT-01_1.png", u"Histórico do contar_linhas_arquivo")
        self.write_round()
        self.assertEqual(self.run_tool()[0], 0)

    def test_check(self):
        code, out = self.run_tool("--check")
        self.assertEqual(code, 1, out)
        self.assertIn("[DIF] o manual mudaria", out)
        self.assertEqual(self.manual(), MANUAL)
        self.assertFalse(os.path.exists(self.img()))
        self.run_tool()
        self.assertEqual(self.run_tool("--check")[0], 0)
        with open(self.img("velha.png"), "wb") as fh:
            fh.write(PNG)
        code, out = self.run_tool("--check")
        self.assertEqual(code, 1)
        self.assertIn("[DIF] apagaria velha.png", out)
        self.assertTrue(os.path.exists(self.img("velha.png")))


@unittest.skipUnless(os.path.isfile(os.path.join(REAL_ROUND, "CT-01_1.png")),
                     "rodada oficial 20261219 sem as capturas nesta cópia")
class RealManualSyncTest(unittest.TestCase):

    def test_manual_real_em_dia_com_a_rodada(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = sync.main([REAL_ROUND, "--check"])
        self.assertEqual(code, 0, out.getvalue())


if __name__ == "__main__":
    unittest.main()
