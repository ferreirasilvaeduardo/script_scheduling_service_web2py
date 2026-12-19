# -*- coding: utf-8 -*-
"""Conversor de Markdown para HTML seguro, só com a stdlib (CR-043, §4 da especificação).

Função pura e sem estado: recebe o texto do documento e devolve o HTML do corpo e o sumário.
Todo texto do arquivo passa por ``html.escape`` antes de ir ao HTML; HTML cru no Markdown sai
como texto. As únicas tags geradas são as de ``ALLOWED_TAGS`` e os únicos atributos, os de
``ALLOWED_ATTRIBUTES``. Links seguem a D-M4: âncoras da página e documentos da lista fechada são
clicáveis; ``http``/``https`` viram texto com o endereço; qualquer outro destino vira só o texto.
Imagens (CR-044, §3 da especificação): só com ``images`` e só da pasta de imagens do documento,
com nome de lista fechada, viram ``img`` com o endereço da rota; o resto vira o texto alternativo.

O HTML sai como ``str``: o núcleo não importa a camada web; só o controller ``docs`` o marca
como seguro (``Markup``), e só a partir deste conversor.
"""
import html
import posixpath
import re
import unicodedata
from typing import Dict, List, Mapping, Optional, Tuple

ALLOWED_TAGS = frozenset([
    "h1", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "li", "table", "thead", "tbody", "tr",
    "th", "td", "pre", "code", "blockquote", "hr", "strong", "em", "a", "span", "img",
])
ALLOWED_ATTRIBUTES = frozenset(["id", "href", "class", "src", "alt", "loading"])
# Classes geradas pelo conversor (lista fixa; o CSS fica em sss.css, bloco .sss-doc).
CLASS_EXTERNAL = "sss-doc-external"
CLASS_IMAGE = "sss-doc-img"
# Nome de imagem aceito (CR-044, D-I1): só PNG, sem pasta, sem '?', '#' ou espaço.
IMAGE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,60}\.png$")
CLASS_ALIGN = {"left": "sss-doc-left", "center": "sss-doc-center", "right": "sss-doc-right"}
# Títulos que entram no sumário.
TOC_LEVELS = (2, 3)

_TAB = "    "
_RE_FENCE = re.compile(r"^( {0,3})(`{3,}|~{3,})(.*)$")
_RE_HEADING = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*$")
_RE_CLOSING_HASHES = re.compile(r"(?:^|[ \t]+)#+$")
_RE_HR = re.compile(r"^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
_RE_QUOTE = re.compile(r"^ {0,3}> ?(.*)$")
_RE_ITEM = re.compile(r"^( {0,3})([*+-]|[0-9]{1,9}[.)])(?:([ \t]+)(.*))?$")
_RE_TABLE_SEP_CELL = re.compile(r"^:?-+:?$")
_RE_SCHEME = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*):")
_RE_ANCHOR = re.compile(r"^[a-z0-9_-]+$")
_RE_SAFE_PATH = re.compile(r"^[A-Za-z0-9_./-]+$")
_RE_TAG = re.compile(r"<[^>]*>")
_PUNCTUATION = frozenset("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")

TocEntry = Dict[str, object]
# (pasta das imagens relativa à raiz da aplicação, com '/'; endereço base da rota das imagens)
ImageRoute = Tuple[str, str]


class _State(object):
    """Estado de uma conversão: ids já usados, sumário e o mapa de links da lista fechada."""

    def __init__(self, links: Mapping[str, str], base_dir: str,
                 images: Optional[ImageRoute] = None) -> None:
        self.links = links
        self.base_dir = base_dir
        self.images = images
        self.ids: Dict[str, int] = {}
        self.toc: List[TocEntry] = []


def convert(text: str, links: Optional[Mapping[str, str]] = None,
            base_dir: str = "", images: Optional[ImageRoute] = None) -> Tuple[str, List[TocEntry]]:
    """Converte o Markdown em (HTML do corpo, sumário).

    links: caminho relativo à raiz da aplicação (com '/', como 'README.md') -> endereço da rota
    do documento. base_dir: pasta do documento convertido, relativa à mesma raiz, para resolver
    os links relativos. O sumário lista os títulos de nível 2 e 3 ({level, id, text}).
    images: (pasta das imagens, endereço base da rota) do documento que pode ter imagens (CR-044);
    sem ele, toda imagem vira o texto alternativo.
    """
    state = _State(links or {}, base_dir, images)
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", u"\ufffd")
    lines = [line.expandtabs(4) for line in normalized.split("\n")]
    return "\n".join(_blocks(lines, state, tight=False)), state.toc


# ---------------------------------------------------------------------- blocos


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _blank(line: str) -> bool:
    return not line.strip()


def _table_cells(line: str) -> List[str]:
    """Células de uma linha de tabela GFM; '\\|' é barra literal."""
    raw = line.strip()
    if raw.startswith("|"):
        raw = raw[1:]
    if raw.endswith("|") and not raw.endswith("\\|"):
        raw = raw[:-1]
    cells = []
    current: List[str] = []
    i = 0
    while i < len(raw):
        char = raw[i]
        if char == "\\" and i + 1 < len(raw) and raw[i + 1] == "|":
            current.append("|")
            i += 2
            continue
        if char == "`":
            # '|' dentro de código em linha não divide a célula.
            run = len(raw[i:]) - len(raw[i:].lstrip("`"))
            end = _code_end(raw, i + run, raw[i:i + run])
            stop = end + run if end >= 0 else i + run
            current.append(raw[i:stop])
            i = stop
            continue
        if char == "|":
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(char)
        i += 1
    cells.append("".join(current).strip())
    return cells


def _table_aligns(line: str) -> Optional[List[str]]:
    """Alinhamento de cada coluna da linha separadora, ou None se a linha não é separadora."""
    if "-" not in line or _indent(line) > 3:
        return None
    cells = _table_cells(line)
    aligns = []
    for cell in cells:
        if not _RE_TABLE_SEP_CELL.match(cell):
            return None
        if cell.startswith(":") and cell.endswith(":"):
            aligns.append("center")
        elif cell.endswith(":"):
            aligns.append("right")
        elif cell.startswith(":"):
            aligns.append("left")
        else:
            aligns.append("")
    return aligns


def _is_table_start(lines: List[str], i: int) -> bool:
    if "|" not in lines[i] or i + 1 >= len(lines) or "|" not in lines[i + 1]:
        return False
    aligns = _table_aligns(lines[i + 1])
    return aligns is not None and len(aligns) == len(_table_cells(lines[i]))


def _starts_block(lines: List[str], i: int) -> bool:
    """A linha abre um bloco que interrompe um parágrafo."""
    line = lines[i]
    return bool(_RE_FENCE.match(line) or _RE_HEADING.match(line) or _RE_HR.match(line)
                or _RE_QUOTE.match(line) or _RE_ITEM.match(line) or _is_table_start(lines, i))


def _blocks(lines: List[str], state: _State, tight: bool) -> List[str]:
    out: List[str] = []
    i = 0
    total = len(lines)
    while i < total:
        line = lines[i]
        if _blank(line):
            i += 1
            continue
        fence = _RE_FENCE.match(line)
        if fence and not (fence.group(2)[0] == "`" and "`" in fence.group(3)):
            i = _fenced(lines, i, fence, out)
            continue
        heading = _RE_HEADING.match(line)
        if heading:
            out.append(_heading(len(heading.group(1)), heading.group(2) or "", state))
            i += 1
            continue
        if _RE_HR.match(line):
            out.append("<hr>")
            i += 1
            continue
        if _RE_QUOTE.match(line):
            i = _quote(lines, i, state, out)
            continue
        if _RE_ITEM.match(line):
            i = _list(lines, i, state, out)
            continue
        if _indent(line) >= 4:
            i = _indented_code(lines, i, out)
            continue
        if _is_table_start(lines, i):
            i = _table(lines, i, state, out)
            continue
        i = _paragraph(lines, i, state, tight, out)
    return out


def _fenced(lines: List[str], i: int, fence: "re.Match[str]", out: List[str]) -> int:
    indent = len(fence.group(1))
    marker = fence.group(2)
    body: List[str] = []
    i += 1
    while i < len(lines):
        stripped = lines[i].strip()
        if (_indent(lines[i]) <= 3 and stripped.startswith(marker[0] * len(marker))
                and not stripped.strip(marker[0])):
            i += 1
            break
        line = lines[i]
        body.append(line[min(indent, _indent(line)):])
        i += 1
    content = "\n".join(body)
    out.append("<pre><code>%s</code></pre>" % _esc(content + "\n" if body else ""))
    return i


def _indented_code(lines: List[str], i: int, out: List[str]) -> int:
    body: List[str] = []
    while i < len(lines) and (_blank(lines[i]) or _indent(lines[i]) >= 4):
        body.append(lines[i][4:])
        i += 1
    while body and not body[-1].strip():
        body.pop()
    out.append("<pre><code>%s</code></pre>" % _esc("\n".join(body) + "\n"))
    return i


def _heading(level: int, raw: str, state: _State) -> str:
    raw = _RE_CLOSING_HASHES.sub("", raw).strip()
    inner = _inline(raw, state)
    plain = html.unescape(_RE_TAG.sub("", inner))
    ident = _unique_id(_slug(plain), state)
    if level in TOC_LEVELS:
        state.toc.append({"level": level, "id": ident, "text": plain})
    return '<h%d id="%s">%s</h%d>' % (level, _esc(ident), inner, level)


def _quote(lines: List[str], i: int, state: _State, out: List[str]) -> int:
    inner: List[str] = []
    while i < len(lines):
        match = _RE_QUOTE.match(lines[i])
        if not match:
            break
        inner.append(match.group(1))
        i += 1
    out.append("<blockquote>\n%s\n</blockquote>" % "\n".join(_blocks(inner, state, False)))
    return i


def _item_kind(marker: str) -> str:
    return "ul" if marker in "*+-" else "ol"


def _list(lines: List[str], i: int, state: _State, out: List[str]) -> int:
    first = _RE_ITEM.match(lines[i])
    assert first is not None
    kind = _item_kind(first.group(2))
    base = len(first.group(1))
    items: List[List[str]] = []
    loose = False
    while i < len(lines):
        match = _RE_ITEM.match(lines[i])
        if not match or _item_kind(match.group(2)) != kind or len(match.group(1)) != base:
            break
        if _RE_HR.match(lines[i]):
            break
        spacing = match.group(3) or " "
        if len(spacing) > 4:
            spacing = " "
        content_indent = len(match.group(1)) + len(match.group(2)) + len(spacing)
        body = [match.group(4) or ""]
        i += 1
        pending_blank = False
        while i < len(lines):
            line = lines[i]
            if _blank(line):
                pending_blank = True
                body.append("")
                i += 1
                continue
            indent = _indent(line)
            nested_item = _RE_ITEM.match(line) is not None and indent > base
            if indent >= content_indent or nested_item:
                body.append(line[min(indent, content_indent):])
                if pending_blank:
                    loose = True
                pending_blank = False
                i += 1
                continue
            if not pending_blank and not _starts_block(lines, i):
                body.append(line.strip())  # continuação preguiçosa do parágrafo
                i += 1
                continue
            break
        while body and not body[-1].strip():
            body.pop()
        items.append(body)
        if pending_blank and i < len(lines):
            following = _RE_ITEM.match(lines[i])
            if following and _item_kind(following.group(2)) == kind:
                loose = True
    parts = []
    for body in items:
        rendered = _blocks(body, state, tight=not loose)
        parts.append("<li>%s</li>" % "\n".join(rendered))
    out.append("<%s>\n%s\n</%s>" % (kind, "\n".join(parts), kind))
    return i


def _table(lines: List[str], i: int, state: _State, out: List[str]) -> int:
    header = _table_cells(lines[i])
    aligns = _table_aligns(lines[i + 1]) or []
    width = len(header)
    i += 2
    rows: List[List[str]] = []
    while i < len(lines) and not _blank(lines[i]) and "|" in lines[i]:
        cells = _table_cells(lines[i])
        rows.append((cells + [""] * width)[:width])
        i += 1

    def cell(tag: str, text: str, column: int) -> str:
        align = CLASS_ALIGN.get(aligns[column]) if column < len(aligns) else None
        attr = ' class="%s"' % align if align else ""
        return "<%s%s>%s</%s>" % (tag, attr, _inline(text, state), tag)

    head = "".join(cell("th", text, n) for n, text in enumerate(header))
    body = "\n".join("<tr>%s</tr>" % "".join(cell("td", text, n) for n, text in enumerate(row))
                     for row in rows)
    table = "<table>\n<thead>\n<tr>%s</tr>\n</thead>\n" % head
    if rows:
        table += "<tbody>\n%s\n</tbody>\n" % body
    out.append(table + "</table>")
    return i


def _paragraph(lines: List[str], i: int, state: _State, tight: bool, out: List[str]) -> int:
    text = [lines[i].strip()]
    i += 1
    while i < len(lines) and not _blank(lines[i]) and not _starts_block(lines, i):
        text.append(lines[i].strip())
        i += 1
    inner = _inline("\n".join(text), state)
    out.append(inner if tight else "<p>%s</p>" % inner)
    return i


# ---------------------------------------------------------------------- em linha


def _esc(text: str) -> str:
    return html.escape(text, quote=True)


def _closing(text: str, start: int, delim: str) -> int:
    """Posição do delimitador que fecha a ênfase aberta antes de ``start``, ou -1."""
    pos = start
    while True:
        pos = text.find(delim, pos)
        if pos < 0:
            return -1
        if pos > start and not text[pos - 1].isspace():
            after = pos + len(delim)
            if delim[0] != "_" or after >= len(text) or not text[after].isalnum():
                if text[after:after + 1] != delim[0]:
                    return pos
        pos += 1


def _bracket_end(text: str, start: int) -> int:
    """Posição do ']' que fecha o '[' em ``start`` (com aninhamento), ou -1."""
    depth = 0
    i = start
    while i < len(text):
        char = text[i]
        if char == "\\":
            i += 2
            continue
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _paren_end(text: str, start: int) -> int:
    """Posição do ')' que fecha o '(' em ``start`` (com aninhamento), ou -1."""
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                return i
        elif text[i] == "\n":
            return -1
    return -1


def _inline(text: str, state: _State, in_link: bool = False) -> str:
    out: List[str] = []
    i = 0
    total = len(text)
    while i < total:
        char = text[i]
        if char == "\\" and i + 1 < total and text[i + 1] in _PUNCTUATION:
            out.append(_esc(text[i + 1]))
            i += 2
            continue
        if char == "`":
            run = len(text[i:]) - len(text[i:].lstrip("`"))
            marker = text[i:i + run]
            end = _code_end(text, i + run, marker)
            if end >= 0:
                code = text[i + run:end].replace("\n", " ")
                if code.startswith(" ") and code.endswith(" ") and code.strip():
                    code = code[1:-1]
                out.append("<code>%s</code>" % _esc(code))
                i = end + run
            else:
                out.append(_esc(marker))
                i += run
            continue
        if char == "!" and text.startswith("![", i):
            consumed = _link(text, i + 1, state, out, image=True, in_link=in_link)
            if consumed:
                i = consumed
                continue
        if char == "[":
            consumed = _link(text, i, state, out, image=False, in_link=in_link)
            if consumed:
                i = consumed
                continue
        if char in "*_":
            consumed = _emphasis(text, i, state, out, in_link)
            if consumed:
                i = consumed
                continue
        out.append(_esc(char))
        i += 1
    return "".join(out)


def _code_end(text: str, start: int, marker: str) -> int:
    pos = start
    while True:
        pos = text.find(marker, pos)
        if pos < 0:
            return -1
        after = pos + len(marker)
        if text[after:after + 1] != "`" and text[pos - 1:pos] != "`":
            return pos
        pos = after + len(text[after:]) - len(text[after:].lstrip("`"))


def _emphasis(text: str, i: int, state: _State, out: List[str], in_link: bool) -> int:
    char = text[i]
    if text.startswith(char * 3, i):
        start = i + 3
        end = text.find(char * 3, start + 1)
        if (end > start and not text[start].isspace() and not text[end - 1].isspace()
                and not (char == "_" and i > 0 and text[i - 1].isalnum())):
            inner = _inline(text[start:end], state, in_link)
            out.append("<strong><em>%s</em></strong>" % inner)
            return end + 3
        return 0
    strong = text.startswith(char * 2, i)
    delim = char * 2 if strong else char
    start = i + len(delim)
    if start >= len(text) or text[start].isspace() or text[start] == char:
        return 0
    if char == "_" and i > 0 and text[i - 1].isalnum():
        return 0
    end = _closing(text, start, delim)
    if end < 0:
        return 0
    tag = "strong" if strong else "em"
    out.append("<%s>%s</%s>" % (tag, _inline(text[start:end], state, in_link), tag))
    return end + len(delim)


def _link(text: str, i: int, state: _State, out: List[str], image: bool,
          in_link: bool) -> int:
    """Link ou imagem que começa no '[' em ``i``; devolve a posição seguinte ou 0."""
    close = _bracket_end(text, i)
    if close < 0 or text[close + 1:close + 2] != "(":
        return 0
    end = _paren_end(text, close + 1)
    if end < 0:
        return 0
    label = text[i + 1:close]
    destination = _destination(text[close + 2:end])
    if image:
        src = _image_src(destination, state)
        if src is None:
            out.append(_esc(label))  # imagem fora da pasta do documento: texto alternativo
        else:
            out.append('<img src="%s" alt="%s" class="%s" loading="lazy">'
                       % (_esc(src), _esc(label), CLASS_IMAGE))
        return end + 1
    inner = _inline(label, state, in_link=True)
    if in_link:
        out.append(inner)
        return end + 1
    href, external = _href(destination, state)
    if href is not None:
        out.append('<a href="%s">%s</a>' % (_esc(href), inner))
    elif external is not None:
        if html.unescape(_RE_TAG.sub("", inner)).strip() == external:
            out.append('<span class="%s">%s</span>' % (CLASS_EXTERNAL, _esc(external)))
        else:
            out.append('%s <span class="%s">(%s)</span>' % (inner, CLASS_EXTERNAL, _esc(external)))
    else:
        out.append(inner)
    return end + 1


def _destination(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith("<") and ">" in raw:
        return raw[1:raw.index(">")]
    return raw.split()[0] if raw.split() else ""


def _ascii_fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).encode(
        "ascii", "ignore").decode("ascii")


def anchor(fragment: str) -> Optional[str]:
    """Âncora de um link '#...' no formato dos ids gerados, ou None se não for segura."""
    folded = _ascii_fold(fragment).lower()
    return folded if _RE_ANCHOR.match(folded) else None


def _href(destination: str, state: _State) -> Tuple[Optional[str], Optional[str]]:
    """(href clicável, endereço externo): no máximo um dos dois; os dois None = só texto."""
    if destination.startswith("#"):
        target = anchor(destination[1:])
        return ("#" + target if target else None), None
    scheme = _RE_SCHEME.match(destination)
    if scheme:
        if scheme.group(1).lower() in ("http", "https"):
            return None, destination
        return None, None
    path, _, fragment = destination.partition("#")
    if not path or not _RE_SAFE_PATH.match(path):
        return None, None
    resolved = posixpath.normpath(posixpath.join(state.base_dir, path))
    route = state.links.get(resolved)
    if route is None:
        return None, None
    if not fragment:
        return route, None
    target = anchor(fragment)
    return (route + "#" + target if target else route), None


def _image_src(destination: str, state: _State) -> Optional[str]:
    """Endereço da imagem na rota (CR-044, §3), ou None quando ela deve virar texto."""
    if state.images is None or not _RE_SAFE_PATH.match(destination):
        return None
    folder, base = state.images
    resolved = posixpath.normpath(posixpath.join(state.base_dir, destination))
    head, name = posixpath.split(resolved)
    if head != folder or not IMAGE_NAME.match(name):
        return None
    return base + name


def _slug(text: str) -> str:
    """Id no padrão do GitHub (minúsculas, sem pontuação, espaço vira '-'), só em ASCII."""
    folded = _ascii_fold(text).lower()
    slug = re.sub(r"[^a-z0-9 _-]", "", folded).replace(" ", "-")
    return slug or "secao"


def _unique_id(slug: str, state: _State) -> str:
    """Ids repetidos ganham '-1', '-2', ... como no GitHub."""
    count = state.ids.get(slug)
    if count is None:
        state.ids[slug] = 0
        return slug
    while True:
        count += 1
        candidate = "%s-%d" % (slug, count)
        if candidate not in state.ids:
            state.ids[slug] = count
            state.ids[candidate] = 0
            return candidate
