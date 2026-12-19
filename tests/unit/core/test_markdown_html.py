# -*- coding: utf-8 -*-
"""Conversor Markdown -> HTML seguro (CR-043, §4 e §8; imagens do CR-044, §3 e §7)."""
import os
import unittest
from html.parser import HTMLParser

from tests.support import _testenv

from sss.core import markdown_html

LINKS = {
    "docs/manual/MANUAL_DO_USUARIO.md": "/sss/docs/manual",
    "README.md": "/sss/docs/readme",
    "AGENTS.md": "/sss/docs/agents",
}
REAL_DOCS = (("docs/manual/MANUAL_DO_USUARIO.md", "docs/manual"), ("README.md", ""),
             ("AGENTS.md", ""))
IMAGES = ("docs/manual/img", "/sss/docs/image/")
# Só o manual recebe a pasta de imagens (CR-044, D-I4).
DOC_IMAGES = {"docs/manual/MANUAL_DO_USUARIO.md": IMAGES}
_VOID = frozenset(["hr", "img"])


def _html(text, base_dir=""):
    return markdown_html.convert(text, LINKS, base_dir)[0]


class _Collector(HTMLParser):
    """Tags, atributos e equilíbrio de abertura e fechamento do HTML gerado."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags = set()
        self.attributes = set()
        self.values = []
        self.stack = []
        self.unbalanced = 0
        self.text = []

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        for name, value in attrs:
            self.attributes.add(name)
            self.values.append((tag, name, value))
        if tag not in _VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            self.unbalanced += 1

    def handle_data(self, data):
        self.text.append(data)

    def handle_comment(self, data):
        self.unbalanced += 1  # comentario nunca deve sair como marcacao


def _collect(html_text):
    collector = _Collector()
    collector.feed(html_text)
    collector.close()
    return collector


class BlocksTest(unittest.TestCase):

    def test_titulos_com_id_e_sumario(self):
        html_text, toc = markdown_html.convert(
            "# Título\n## 1. O que é o SSS\n### Seção — A & B ###\n#### Fundo\n"
            "## 1. O que é o SSS")
        self.assertIn('<h1 id="titulo">Título</h1>', html_text)
        self.assertIn('<h2 id="1-o-que-e-o-sss">1. O que é o SSS</h2>', html_text)
        self.assertIn('<h3 id="secao--a--b">Seção — A &amp; B</h3>', html_text)
        self.assertIn('<h2 id="1-o-que-e-o-sss-1">', html_text, "id repetido ganha sufixo")
        self.assertEqual([(e["level"], e["id"]) for e in toc],
                         [(2, "1-o-que-e-o-sss"), (3, "secao--a--b"), (2, "1-o-que-e-o-sss-1")])
        self.assertEqual(toc[1]["text"], u"Seção — A & B")

    def test_titulo_sem_texto_usa_id_padrao(self):
        html_text, _ = markdown_html.convert("## !!!\n## ###")
        self.assertIn('<h2 id="secao">!!!</h2>', html_text)
        self.assertIn('<h2 id="secao-1"></h2>', html_text)

    def test_paragrafos_e_linha_horizontal(self):
        self.assertEqual(_html("a\nb\n\n---\n\nc"), "<p>a\nb</p>\n<hr>\n<p>c</p>")
        self.assertEqual(_html("* * *"), "<hr>")

    def test_listas_aninhadas_e_numeradas(self):
        html_text = _html("- a\n- b\n  - b1\n  - b2\n- c\n\n1. um\n2. dois\n   * x")
        self.assertEqual(html_text,
                         "<ul>\n<li>a</li>\n<li>b\n<ul>\n<li>b1</li>\n<li>b2</li>\n</ul></li>\n"
                         "<li>c</li>\n</ul>\n<ol>\n<li>um</li>\n<li>dois\n<ul>\n<li>x</li>\n"
                         "</ul></li>\n</ol>")

    def test_lista_com_paragrafos_separados(self):
        self.assertEqual(_html("* a\n\n* b\n  continua"),
                         "<ul>\n<li><p>a</p></li>\n<li><p>b\ncontinua</p></li>\n</ul>")

    def test_lista_com_continuacao_preguicosa_e_bloco_de_codigo(self):
        html_text = _html("1. passo\nsegue\n\n   ```\n   x < y\n   ```\n2. fim")
        self.assertIn("<li><p>passo\nsegue</p>\n<pre><code>x &lt; y\n</code></pre></li>",
                      html_text)

    def test_tabela_com_alinhamento_e_barra_escapada(self):
        html_text = _html("| A | B | C |\n|:--|:-:|--:|\n| 1 | a \\| b | `x | y` |\n| só um |")
        self.assertIn('<th class="sss-doc-left">A</th><th class="sss-doc-center">B</th>'
                      '<th class="sss-doc-right">C</th>', html_text)
        self.assertIn('<td class="sss-doc-center">a | b</td>', html_text)
        self.assertIn('<td class="sss-doc-right"><code>x | y</code></td>', html_text)
        self.assertIn('<tr><td class="sss-doc-left">só um</td><td class="sss-doc-center"></td>'
                      '<td class="sss-doc-right"></td></tr>', html_text, "linha curta completa")

    def test_tabela_malformada_vira_paragrafo(self):
        self.assertEqual(_html("| a | b |\n|---|\n| 1 | 2 |"),
                         "<p>| a | b |\n|---|\n| 1 | 2 |</p>")
        self.assertEqual(_html("a | b\nsem separador"), "<p>a | b\nsem separador</p>")

    def test_codigo_cercado_e_indentado(self):
        self.assertEqual(_html("```python\n<b>&\n```"), "<pre><code>&lt;b&gt;&amp;\n</code></pre>")
        self.assertEqual(_html("~~~\n**x**\n~~~"), "<pre><code>**x**\n</code></pre>")
        self.assertEqual(_html("    a <i>\n\n    b"), "<pre><code>a &lt;i&gt;\n\nb\n</code></pre>")

    def test_codigo_sem_fechamento_vai_ate_o_fim(self):
        self.assertEqual(_html("texto\n\n```\nlinha 1\n# não é título"),
                         "<p>texto</p>\n<pre><code>linha 1\n# não é título\n</code></pre>")

    def test_citacao(self):
        self.assertEqual(_html("> **Nota:** a\n> b\n>\n> - c"),
                         "<blockquote>\n<p><strong>Nota:</strong> a\nb</p>\n<ul>\n<li>c</li>\n"
                         "</ul>\n</blockquote>")


class InlineTest(unittest.TestCase):

    def test_enfase_e_codigo(self):
        self.assertEqual(_html("**n** *i* _i2_ __n2__ ***ni*** `a < b`"),
                         "<p><strong>n</strong> <em>i</em> <em>i2</em> <strong>n2</strong> "
                         "<strong><em>ni</em></strong> <code>a &lt; b</code></p>")

    def test_sublinhado_no_meio_da_palavra_nao_e_enfase(self):
        self.assertEqual(_html("nome_tecnico_x e tbsss_exec_groups"),
                         "<p>nome_tecnico_x e tbsss_exec_groups</p>")

    def test_codigo_nao_interpreta_marcacao(self):
        self.assertEqual(_html("`**x** [a](#b) <i>`"),
                         "<p><code>**x** [a](#b) &lt;i&gt;</code></p>")
        self.assertEqual(_html("``a ` b``"), "<p><code>a ` b</code></p>")

    def test_escape_com_barra_invertida(self):
        self.assertEqual(_html("\\*nao\\* \\_x\\_ \\[y\\]"), "<p>*nao* _x_ [y]</p>")

    def test_delimitador_sem_par_fica_literal(self):
        self.assertEqual(_html("2 * 3 e a ** b e `x"), "<p>2 * 3 e a ** b e `x</p>")

    def test_imagem_vira_texto_alternativo(self):
        self.assertEqual(_html("![Logo <b>](img/logo.png)"), "<p>Logo &lt;b&gt;</p>")


class LinksTest(unittest.TestCase):

    def test_ancora_da_pagina_no_formato_dos_ids(self):
        self.assertEqual(_html("[Ir](#2-como-acessar-túnel-ssh-e-portas)"),
                         '<p><a href="#2-como-acessar-tunel-ssh-e-portas">Ir</a></p>')
        self.assertEqual(_html('[x](#a"b)'), "<p>x</p>")

    def test_documento_da_lista_fechada_vira_rota(self):
        self.assertEqual(_html("[R](../../README.md#Seção-1)", "docs/manual"),
                         '<p><a href="/sss/docs/readme#secao-1">R</a></p>')
        self.assertEqual(_html("[M](docs/manual/MANUAL_DO_USUARIO.md)"),
                         '<p><a href="/sss/docs/manual">M</a></p>')

    def test_outros_caminhos_viram_so_texto(self):
        for destination in ("PROJECT_CONTEXT.md", "../README.md", "/README.md", "README.md?x=1",
                            "docs/../../etc/passwd", "README.md%00"):
            with self.subTest(destination=destination):
                self.assertEqual(_html("[t](%s)" % destination), "<p>t</p>")

    def test_externo_vira_texto_com_endereco(self):
        self.assertEqual(_html("[site](https://exemplo.com/a?b=1&c=2)"),
                         '<p>site <span class="sss-doc-external">'
                         '(https://exemplo.com/a?b=1&amp;c=2)</span></p>')
        self.assertEqual(_html("[http://e.com](http://e.com)"),
                         '<p><span class="sss-doc-external">http://e.com</span></p>')
        self.assertNotIn("href", _html("[a](HTTPS://e.com) <https://e.com>"))


def _manual(text, base_dir="docs/manual"):
    return markdown_html.convert(text, LINKS, base_dir, IMAGES)[0]


class ImagesTest(unittest.TestCase):
    """CR-044 §3: imagem só da pasta do manual, com nome de lista fechada; o resto vira texto."""

    def test_imagem_da_pasta_vira_img_com_a_rota(self):
        self.assertEqual(
            _manual("![Tela de login](img/CT-01_1.png)"),
            '<p><img src="/sss/docs/image/CT-01_1.png" alt="Tela de login" class="sss-doc-img" '
            'loading="lazy"></p>')

    def test_caminho_equivalente_dentro_da_pasta(self):
        self.assertIn('src="/sss/docs/image/a.png"', _manual("![x](./img/../img/a.png)"))
        self.assertIn('src="/sss/docs/image/a.png"', _manual("![x](img/a.png)", "docs/manual"))

    def test_sem_images_continua_texto_alternativo(self):
        self.assertEqual(_html("![Tela](img/CT-01_1.png)", "docs/manual"), "<p>Tela</p>")
        self.assertEqual(markdown_html.convert("![Tela](img/a.png)", LINKS, "docs/manual")[0],
                         "<p>Tela</p>")

    def test_destinos_recusados_viram_texto(self):
        for destination in ("https://e.com/a.png", "http://e.com/a.png", "//e.com/a.png",
                            "data:image/png;base64,AAAA", "javascript:alert(1)",
                            "JaVaScRiPt:alert(1)", "../img/a.png", "img/../a.png",
                            "../../README.md", "/docs/manual/img/a.png", "outra/a.png",
                            "img/sub/a.png", "img/a.jpg", "img/a.PNG", "img/a.png.svg",
                            "img/a b.png", "img/a.png?x=1", "img/a.png#x", "img/.png",
                            "img/%s.png" % ("a" * 61), "img/", "", "img/a%2e.png",
                            "img/a\\b.png", "img/<a>.png", "img/a\".png"):
            with self.subTest(destination=destination):
                html_text = _manual("![alt](%s)" % destination)
                self.assertNotIn("<img", html_text)
                self.assertNotIn("src=", html_text)

    def test_nome_no_limite_de_60(self):
        self.assertIn("<img", _manual("![x](img/%s.png)" % ("a" * 60)))

    def test_alt_escapado_e_sem_marcacao(self):
        html_text = _manual('![a" onerror="x <b>**n**](img/a.png)')
        collector = _collect(html_text)
        self.assertEqual(collector.tags, {"p", "img"})
        self.assertEqual(collector.attributes, {"src", "alt", "class", "loading"})
        self.assertIn(("img", "alt", 'a" onerror="x <b>**n**'), collector.values)
        self.assertIn("&quot; onerror=&quot;", html_text)

    def test_destino_com_aspas_nao_quebra_atributo(self):
        collector = _collect(_manual('![x](<img/a.png" onerror="y>)'))
        self.assertNotIn("img", collector.tags)

    def test_imagem_dentro_de_link_e_de_tabela(self):
        collector = _collect(_manual(
            "[![x](img/a.png)](#topo)\n\n| a |\n|---|\n| ![y](img/b.png) |"))
        self.assertEqual(collector.unbalanced, 0)
        self.assertLessEqual(collector.tags, markdown_html.ALLOWED_TAGS)
        self.assertEqual(sum(1 for t, n, _v in collector.values if t == "img" and n == "src"), 2)


class XssTest(unittest.TestCase):

    def test_html_cru_sai_escapado(self):
        payloads = ("<script>alert(1)</script>", "<img src=x onerror=alert(1)>",
                    "<!-- comentario -->", "<a href=\"javascript:x\">a</a>", "&lt;b&gt; &#x3C;",
                    "<svg/onload=alert(1)>", "<iframe src=//e.com>")
        for payload in payloads:
            with self.subTest(payload=payload):
                for text in (payload, "# " + payload, "- " + payload, "| %s |\n|---|" % payload,
                             "> " + payload):
                    collector = _collect(_html(text))
                    self.assertLessEqual(collector.tags, markdown_html.ALLOWED_TAGS)
                    self.assertLessEqual(collector.attributes, {"id", "class"})
                    self.assertEqual(collector.unbalanced, 0)

    def test_esquemas_perigosos_nunca_viram_href(self):
        for destination in ("javascript:alert(1)", "JaVaScRiPt:alert(1)", " javascript:alert(1)",
                            "java&#x73;cript:alert(1)", "java\tscript:alert(1)",
                            "data:text/html;base64,PHNjcmlwdD4=", "vbscript:msgbox", "file:///etc",
                            "//e.com/x", "<javascript:alert(1)>"):
            with self.subTest(destination=destination):
                self.assertNotIn("href", _html("[clique](%s)" % destination))

    def test_aspas_no_texto_do_link_e_do_titulo(self):
        html_text = _html('# a" onmouseover="x\n\n[b" onclick="y](#ok)')
        collector = _collect(html_text)
        self.assertEqual(collector.attributes, {"id", "href"})
        self.assertIn(("a", "href", "#ok"), collector.values)
        self.assertIn('onclick=&quot;y', html_text)

    def test_nul_e_texto_invalido_nao_derrubam(self):
        html_text, _ = markdown_html.convert(u"a\x00b\r\n\r\n\ufffd `\x00`\t*x*")
        self.assertIn(u"a\ufffdb", html_text)
        self.assertNotIn("\x00", html_text)

    def test_entradas_degeneradas_sem_excecao(self):
        cases = ("", "\n\n", "#", "* ", "1.", "|", "||\n||", "[", "[a](", "](x)", "`" * 50,
                 "*" * 100, "_" * 100, "> " * 50, "- " * 30 + "x", "[" * 200 + "a" + "]" * 200,
                 "    ", "```", "| a |\n|:-:|:-:|", "\\", "![", "**a *b** c*")
        for text in cases:
            with self.subTest(text=text[:20]):
                collector = _collect(markdown_html.convert(text)[0])
                self.assertEqual(collector.unbalanced, 0)
                self.assertLessEqual(collector.tags, markdown_html.ALLOWED_TAGS)


class RealDocsTest(unittest.TestCase):
    """Os três documentos reais convertidos sem exceção e só com tags e atributos permitidos."""

    def test_documentos_reais(self):
        for rel, base_dir in REAL_DOCS:
            with self.subTest(doc=rel):
                path = os.path.join(_testenv.APP_DIR, *rel.split("/"))
                with open(path, encoding="utf-8") as handle:
                    html_text, toc = markdown_html.convert(handle.read(), LINKS, base_dir,
                                                           DOC_IMAGES.get(rel))
                collector = _collect(html_text)
                self.assertLessEqual(collector.tags, markdown_html.ALLOWED_TAGS)
                self.assertLessEqual(collector.attributes, markdown_html.ALLOWED_ATTRIBUTES)
                self.assertEqual(collector.unbalanced, 0)
                self.assertEqual(collector.stack, [])
                self.assertTrue(toc)
                ids = {value for tag, name, value in collector.values if name == "id"}
                self.assertEqual(len(ids), len([1 for _t, n, _v in collector.values if n == "id"]))
                for tag, name, value in collector.values:
                    if tag == "img":
                        self.assertEqual(rel, "docs/manual/MANUAL_DO_USUARIO.md")
                    if name == "src":
                        self.assertEqual(tag, "img")
                        self.assertTrue(value.startswith(IMAGES[1]), value)
                        self.assertRegex(value[len(IMAGES[1]):], markdown_html.IMAGE_NAME)
                    if name == "href":
                        self.assertEqual(tag, "a")
                        if value.startswith("#"):
                            self.assertIn(value[1:], ids, "âncora quebrada: %s" % value)
                        else:
                            self.assertIn(value.split("#")[0], LINKS.values())
                    if name == "class":
                        self.assertIn(value, set(markdown_html.CLASS_ALIGN.values())
                                      | {markdown_html.CLASS_EXTERNAL, markdown_html.CLASS_IMAGE})

    def test_links_internos_do_manual_continuam_clicaveis(self):
        path = os.path.join(_testenv.APP_DIR, "docs", "manual", "MANUAL_DO_USUARIO.md")
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        html_text = markdown_html.convert(text, LINKS, "docs/manual")[0]
        self.assertEqual(html_text.count('<a href="#'), text.count("](#"))


if __name__ == "__main__":
    unittest.main()
