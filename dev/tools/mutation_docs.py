# -*- coding: utf-8 -*-
"""Teste de mutação do CR-043 (D-M3) e do CR-044: conversor, serviço, controller e menu.

Só stdlib. Aplica, um por vez, cada mutante da lista fixa (troca exata de um trecho do código),
roda os testes dos documentos e exige que ao menos um falhe (mutante morto). O arquivo original
volta sempre, inclusive com erro ou Ctrl+C. Fica fora do check-all e da test-matrix:
make test-mutation-docs. Saída 0 só com todos os mutantes mortos.
"""
import io
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONVERTER = "src/sss/core/markdown_html.py"
SERVICE = "src/sss/services/docs_service.py"
CONTROLLER = "src/sss/web/controllers/docs.py"
MENU = "src/sss/ui/ui_menu.py"
SECURITY = "src/sss/web/app/security.py"
TESTS = (
    "tests.unit.core.test_markdown_html",
    "tests.unit.services.test_docs_service",
    "tests.functional.test_webapp.DocsControllerTest",
    "tests.functional.test_webapp.DocsImageControllerTest",
    "tests.unit.ui.test_ui_helpers",
)

# (arquivo, descricao, trecho original, trecho mutante). O original aparece uma vez so no arquivo.
MUTANTS = (
    (CONVERTER, "escape desligado",
     "    return html.escape(text, quote=True)\n", "    return text\n"),
    (CONVERTER, "escape sem aspas",
     "    return html.escape(text, quote=True)\n", "    return html.escape(text, quote=False)\n"),
    (CONVERTER, "caractere comum sem escape",
     "        out.append(_esc(char))\n        i += 1\n",
     "        out.append(char)\n        i += 1\n"),
    (CONVERTER, "codigo em linha sem escape",
     'out.append("<code>%s</code>" % _esc(code))', 'out.append("<code>%s</code>" % code)'),
    (CONVERTER, "bloco de codigo sem escape",
     '_esc(content + "\\n" if body else "")', '(content + "\\n" if body else "")'),
    (CONVERTER, "qualquer esquema vira href",
     "        return None, None\n    path, _, fragment", "        return destination, None\n"
     "    path, _, fragment"),
    (CONVERTER, "externo vira href",
     "            return None, destination\n", "            return destination, None\n"),
    (CONVERTER, "ancora sem filtro",
     '_RE_ANCHOR = re.compile(r"^[a-z0-9_-]+$")', '_RE_ANCHOR = re.compile(r"^.+$")'),
    (CONVERTER, "caminho fora da lista vira href",
     "    route = state.links.get(resolved)\n", "    route = state.links.get(resolved, path)\n"),
    (CONVERTER, "imagem sem pasta vira img",
     "        out.append(_esc(label))  # imagem",
     "        out.append('<img src=\"%s\">' % _esc(destination))  # imagem"),
    (CONVERTER, "imagem sem images aceita (CR-044)",
     "    if state.images is None or not _RE_SAFE_PATH.match(destination):\n        return None\n"
     "    folder, base = state.images\n",
     "    if not _RE_SAFE_PATH.match(destination):\n        return None\n"
     "    folder, base = state.images or (\"docs/manual/img\", \"/x/\")\n"),
    (CONVERTER, "imagem fora da pasta aceita (CR-044)",
     "    if head != folder or not IMAGE_NAME.match(name):",
     "    if not IMAGE_NAME.match(name):"),
    (CONVERTER, "imagem sem conferir o nome (CR-044)",
     "    if head != folder or not IMAGE_NAME.match(name):",
     "    if head != folder:"),
    (CONVERTER, "nome de imagem sem ancora no fim (CR-044)",
     'IMAGE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,60}\\.png$")',
     'IMAGE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,60}\\.png")'),
    (CONVERTER, "alt da imagem sem escape (CR-044)",
     "% (_esc(src), _esc(label), CLASS_IMAGE))", "% (_esc(src), label, CLASS_IMAGE))"),
    (CONVERTER, "atributo fora da lista (style)",
     "        attr = ' class=\"%s\"' % align if align else \"\"",
     "        attr = ' style=\"text-align:%s\"' % aligns[column] if align else \"\""),
    (SERVICE, "sem conferir a raiz (realpath/commonpath)",
     "        if os.path.commonpath([self._root, real]) != self._root:",
     "        if False:"),
    (SERVICE, "aceita arquivo oculto",
     '        if os.path.basename(real).startswith("."):', "        if False:"),
    (SERVICE, "aceita o que nao e arquivo regular",
     "        if not stat.S_ISREG(info.st_mode):\n            raise self._refuse(doc,",
     "        if False:\n            raise self._refuse(doc,"),
    (SERVICE, "imagem aceita o que nao e arquivo regular (CR-044)",
     "        if not stat.S_ISREG(info.st_mode):\n            raise self._refuse_image(",
     "        if False:\n            raise self._refuse_image("),
    (SERVICE, "sem limite antes de abrir",
     "        if info.st_size > self._max_bytes:", "        if False:"),
    (SERVICE, "checagem de funcionalidade invertida",
     "    return bool(_rbac.has_feature(ctx, doc.feature))",
     "    return not _rbac.has_feature(ctx, doc.feature)"),
    (SERVICE, "manual sem exigir usuario ativo",
     "    if doc.feature is None:\n        return _active(ctx)",
     "    if doc.feature is None:\n        return True"),
    (SERVICE, "cache nunca invalida",
     "        if cached is not None and cached[0] == version:", "        if cached is not None:"),
    (SERVICE, "cache sem o inode",
     "(info.st_mtime_ns, info.st_size, info.st_ino)", "(info.st_mtime_ns, info.st_size, 0)"),
    (SERVICE, "imagem sem exigir acesso (CR-044)",
     "        if not can_read(ctx, IMAGE_DOC):", "        if False:"),
    (SERVICE, "imagem sem conferir o nome (CR-044)",
     "        if not markdown_html.IMAGE_NAME.match(name):", "        if False:"),
    (SERVICE, "pasta de imagens fora da raiz aceita (CR-044)",
     "        if os.path.commonpath([self._root, folder]) != self._root:", "        if False:"),
    (SERVICE, "imagem aceita link simbolico (CR-044)",
     "        if stat.S_ISLNK(info.st_mode):", "        if False:"),
    (SERVICE, "imagem sem limite (CR-044)",
     "        if info.st_size > self._image_max_bytes:", "        if False:"),
    (SERVICE, "manual sem as imagens (CR-044)",
     "        images = (folder, image_base) if folder and image_base else None",
     "        images = None"),
    (SERVICE, "cache sem o endereco das imagens (CR-044)",
     "tuple(sorted(links.items())),\n                   images)",
     "tuple(sorted(links.items())),\n                   None)"),
    (CONTROLLER, "imagem sem nosniff (CR-044)",
     '    response.headers["X-Content-Type-Options"] = "nosniff"\n', ""),
    (CONTROLLER, "imagem com outro tipo (CR-044)",
     '    response.headers["Content-Type"] = "image/png"',
     '    response.headers["Content-Type"] = "text/html"'),
    (SECURITY, "pagina logada sem no-store (CR-044)",
     '            response.headers["Cache-Control"] = "no-store"',
     '            response.headers["Cache-Control"] = "private, max-age=3600"'),
    (SECURITY, "cache privado ignorado (CR-044)",
     "        if isinstance(seconds, int) and not isinstance(seconds, bool) and seconds > 0:",
     "        if False:"),
    (CONTROLLER, "corpo sem Markup",
     '    data["body"] = Markup(data["body"])', '    data["body"] = str(data["body"])'),
    (CONTROLLER, "aceita qualquer metodo",
     '    _require_method("GET", "HEAD")\n    ctx = _require_login()\n    try:\n        data',
     '    _require_method("GET", "HEAD", "POST", "PUT", "DELETE")\n    ctx = _require_login()\n'
     '    try:\n        data'),
    (CONTROLLER, "imagem aceita qualquer metodo (CR-044)",
     '    _require_method("GET", "HEAD")\n    ctx = _require_login()\n    name',
     '    _require_method("GET", "HEAD", "POST", "PUT", "DELETE")\n    ctx = _require_login()\n'
     '    name'),
    (MENU, "item sem codigo some do menu",
     "            if code is not None and not (admin or granted.intersection(codes)):",
     "            if not (admin or granted.intersection(codes)):"),
)


def _read(rel):
    with io.open(os.path.join(ROOT, rel), encoding="utf-8") as handle:
        return handle.read()


def _write(rel, text):
    with io.open(os.path.join(ROOT, rel), "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def _tests_pass():
    command = [sys.executable, "-W", "ignore", "-m", "unittest"] + list(TESTS)
    done = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return done.returncode == 0


def main():
    for rel, _desc, original, _mutant in MUTANTS:
        count = _read(rel).count(original)
        if count != 1:
            print("mutante desatualizado (%d ocorrencias) em %s: %r" % (count, rel, original[:60]))
            return 2
    if not _tests_pass():
        print("os testes ja falham sem mutante; corrija antes de medir")
        return 2
    survivors = []
    start = time.time()
    for n, (rel, desc, original, mutant) in enumerate(MUTANTS, 1):
        source = _read(rel)
        try:
            _write(rel, source.replace(original, mutant, 1))
            killed = not _tests_pass()
        finally:
            _write(rel, source)
        print("%2d/%d %-8s %s (%s)" % (n, len(MUTANTS), "morto" if killed else "VIVO", desc, rel))
        if not killed:
            survivors.append(desc)
    print("mutantes: %d, mortos: %d, sobreviventes: %d (%.0f s)" % (
        len(MUTANTS), len(MUTANTS) - len(survivors), len(survivors), time.time() - start))
    return 1 if survivors else 0


if __name__ == "__main__":
    sys.exit(main())
