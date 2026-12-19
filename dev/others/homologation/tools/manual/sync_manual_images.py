# -*- coding: utf-8 -*-
"""Imagens da homologação no manual do usuário (CR-044, fase I3; especificação §6).

Uso: python sync_manual_images.py <pasta da rodada> [--check] [--root <raiz do repositório>]

Lê o results.json da rodada na ordem do ORDEM do build_evidence_docx.py (a mesma numeração
global de figuras do documento de evidências e do manual) e as citações "Figura N",
"Figuras N a M" e "Figuras N e M" do docs/manual/MANUAL_DO_USUARIO.md. Para cada figura
citada, copia o PNG para docs/manual/img/ (só se mudou) e põe, logo depois do parágrafo ou
item que a cita primeiro (título não conta, salvo quando só o título a cita), o bloco

    ![<legenda>](img/<arquivo>)
    *Figura N — <legenda>*

Os blocos são refeitos a cada execução: um bloco já presente é atualizado, nunca duplicado,
e o de figura que o texto não cita mais sai. Apaga de docs/manual/img/ o PNG que o manual
não cita. Recusa (código 2, sem gravar nada) figura citada que a rodada não tem, PNG acima do
limite, nome fora do padrão e legenda com caractere de marcação. Com --check só confere:
código 1 se algo mudaria. Só biblioteca padrão; Python 3.6.0+.
"""
from __future__ import print_function

import argparse
import ast
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
ORDER_FILE = os.path.join(HERE, "..", "build_evidence_docx.py")
MANUAL = os.path.join("docs", "manual", "MANUAL_DO_USUARIO.md")
IMG_DIR = os.path.join("docs", "manual", "img")
# Os mesmos limites do serviço (sss.services.docs_service e sss.core.markdown_html)
IMAGE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,60}\.png$")
IMAGE_MAX_BYTES = 2 * 1024 * 1024

RE_CITE = re.compile(r"\bFiguras? (\d+)((?:(?:, | e | a )\d+)*)")
RE_CITE_TAIL = re.compile(r"(, | e | a )(\d+)")
RE_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
RE_HEADING = re.compile(r"^ {0,3}#{1,6}(?:[ \t]|$)")
RE_ITEM = re.compile(r"^( *)([*+-]|[0-9]{1,9}[.)])( +)\S")
RE_BLOCK_IMG = re.compile(r"^( *)!\[[^\]]*\]\(img/[A-Za-z0-9_-]{1,60}\.png\)$")
RE_BLOCK_CAP = re.compile(r"^( *)\*Figura [0-9]+ — .*\*$")
# Legenda só com texto: nada que o conversor leria como marcação
RE_BAD_CAPTION = re.compile(r"[\[\]*`\\<>|]|(?:^|\W)_|_(?:\W|$)")


class Refused(Exception):
    """Situação que impede a sincronização; nada é gravado."""


def load_order(path=ORDER_FILE):
    """ORDEM do build_evidence_docx.py, lida sem importar o módulo (que exige python-docx)."""
    with io.open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and getattr(node.targets[0], "id", "") == "ORDEM"):
            return list(ast.literal_eval(node.value))
    raise Refused("ORDEM não encontrada em %s" % path)


def figure_table(round_dir, order):
    """Número global da figura -> (arquivo, legenda), na ordem do documento de evidências."""
    with io.open(os.path.join(round_dir, "results.json"), encoding="utf-8") as fh:
        results = json.load(fh)
    table = {}
    number = 0
    for case in order:
        for fig in results.get(case, {}).get("figures", []):
            number += 1
            table[number] = (fig["file"], fig["caption"])
    return table


def strip_blocks(lines):
    """Tira os blocos de figura (e a linha em branco antes de cada um)."""
    out = []
    i = 0
    while i < len(lines):
        img = RE_BLOCK_IMG.match(lines[i])
        if img and i + 1 < len(lines):
            cap = RE_BLOCK_CAP.match(lines[i + 1])
            if cap and cap.group(1) == img.group(1):
                if out and not out[-1].strip():
                    out.pop()
                i += 2
                continue
        out.append(lines[i])
        i += 1
    return out


def citations(line):
    """Números citados numa linha ("Figura 5", "Figuras 6 a 9", "Figuras 11, 12 e 13")."""
    found = []
    for match in RE_CITE.finditer(line):
        previous = int(match.group(1))
        found.append(previous)
        for sep, value in RE_CITE_TAIL.findall(match.group(2)):
            value = int(value)
            if sep == " a ":
                found.extend(range(previous + 1, value + 1))
            else:
                found.append(value)
            previous = value
    return found


def _layout(lines):
    """Por linha: (item dono, indentação do conteúdo) e a última linha de cada item.

    Um item vai da linha do marcador até a última linha não vazia com indentação de conteúdo
    (ou continuação preguiçosa sem linha em branco no meio), como no conversor.
    """
    owner = [None] * len(lines)
    last = {}
    stack = []  # (linha do item, indentação do conteúdo)
    in_fence = False
    pending_blank = False
    for k, line in enumerate(lines):
        fence = RE_FENCE.match(line) is not None
        if in_fence:
            in_fence = not fence  # dentro do bloco de código: o dono não muda
        elif not line.strip():
            pending_blank = True
            continue
        else:
            indent = len(line) - len(line.lstrip(" "))
            item = RE_ITEM.match(line)
            if RE_HEADING.match(line):
                stack = []
            elif item:
                while stack and stack[-1][1] > indent:
                    stack.pop()
                stack.append((k, len(item.group(1)) + len(item.group(2)) + len(item.group(3))))
            elif pending_blank:
                while stack and stack[-1][1] > indent:
                    stack.pop()
            in_fence = fence
        pending_blank = False
        for start, _ in stack:
            last[start] = k
        owner[k] = stack[-1] if stack else None
    return owner, last


def _paragraph_end(lines, k):
    while k + 1 < len(lines) and lines[k + 1].strip() and not RE_HEADING.match(lines[k + 1]):
        k += 1
    return k


def _section_end(lines, k):
    end = k
    for j in range(k + 1, len(lines)):
        if RE_HEADING.match(lines[j]):
            break
        if lines[j].strip():
            end = j
    return end


def placements(lines):
    """Número -> (linha depois da qual entra o bloco, indentação), pela primeira citação."""
    owner, last = _layout(lines)
    first_text = {}
    first_heading = {}
    in_fence = False
    for k, line in enumerate(lines):
        if RE_FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        target = first_heading if RE_HEADING.match(line) else first_text
        for number in citations(line):
            target.setdefault(number, k)
    places = {}
    for number, k in first_text.items():
        if owner[k] is not None:
            start, indent = owner[k]
            places[number] = (last[start], indent)
        else:
            places[number] = (_paragraph_end(lines, k), 0)
    for number, k in first_heading.items():
        if number not in places:
            places[number] = (_section_end(lines, k), 0)
    return places


def render(lines, places, table):
    """Texto do manual com os blocos de figura nos lugares calculados."""
    by_line = {}
    for number in sorted(places):
        at, indent = places[number]
        by_line.setdefault(at, []).append((number, indent))
    out = []
    for k, line in enumerate(lines):
        out.append(line)
        for number, indent in by_line.get(k, []):
            name, caption = table[number]
            pad = " " * indent
            out.append("")
            out.append("%s![%s](img/%s)" % (pad, caption, name))
            out.append("%s*Figura %d — %s*" % (pad, number, caption))
    return out


def plan(root, round_dir, order):
    """(texto novo do manual, {nome: bytes a copiar}, [nomes a apagar]); recusa sem gravar."""
    manual_path = os.path.join(root, MANUAL)
    img_dir = os.path.join(root, IMG_DIR)
    with io.open(manual_path, encoding="utf-8", newline="") as fh:
        text = fh.read()
    lines = strip_blocks(text.split("\n"))
    table = figure_table(round_dir, order)
    places = placements(lines)
    missing = sorted(n for n in places if n not in table)
    if missing:
        raise Refused("figura citada que a rodada não tem: %s" % ", ".join(map(str, missing)))
    copies = {}
    for number in sorted(places):
        name, caption = table[number]
        if not IMAGE_NAME.match(name):
            raise Refused("Figura %d: nome fora do padrão (%s)" % (number, name))
        if not caption.strip() or RE_BAD_CAPTION.search(caption):
            raise Refused("Figura %d: legenda vazia ou com marcação (%s)" % (number, caption))
        source = os.path.join(round_dir, name)
        if not os.path.isfile(source) or os.path.islink(source):
            raise Refused("Figura %d: %s não é arquivo regular na rodada" % (number, name))
        if os.path.getsize(source) > IMAGE_MAX_BYTES:
            raise Refused("Figura %d: %s acima do limite de %d bytes"
                          % (number, name, IMAGE_MAX_BYTES))
        with open(source, "rb") as fh:
            data = fh.read()
        target = os.path.join(img_dir, name)
        current = None
        if os.path.isfile(target) and not os.path.islink(target):
            with open(target, "rb") as fh:
                current = fh.read()
        if current != data:
            copies[name] = data
    wanted = set(table[n][0] for n in places)
    stale = []
    if os.path.isdir(img_dir):
        stale = sorted(n for n in os.listdir(img_dir)
                       if n.lower().endswith(".png") and n not in wanted)
    new_text = "\n".join(render(lines, places, table))
    return text, new_text, copies, stale


def main(argv=None):
    parser = argparse.ArgumentParser(description="Imagens da rodada no manual do usuário (CR-044)")
    parser.add_argument("round_dir", help="pasta da rodada (com results.json e os PNG)")
    parser.add_argument("--check", action="store_true", help="só confere; código 1 se mudaria")
    parser.add_argument("--root", default=REPO, help="raiz do repositório")
    args = parser.parse_args(argv)
    try:
        old_text, new_text, copies, stale = plan(args.root, args.round_dir, load_order())
    except (Refused, OSError, ValueError, KeyError) as exc:
        print("[ERRO] %s" % exc, file=sys.stderr)
        return 2
    changed = new_text != old_text
    if args.check:
        for name in sorted(copies):
            print("[DIF] copiaria %s" % name)
        for name in stale:
            print("[DIF] apagaria %s" % name)
        if changed:
            print("[DIF] o manual mudaria")
        if changed or copies or stale:
            return 1
        print("[OK] imagens e blocos do manual em dia com a rodada")
        return 0
    img_dir = os.path.join(args.root, IMG_DIR)
    if copies and not os.path.isdir(img_dir):
        os.makedirs(img_dir)
    for name in sorted(copies):
        with open(os.path.join(img_dir, name), "wb") as fh:
            fh.write(copies[name])
    for name in stale:
        os.remove(os.path.join(img_dir, name))
    if changed:
        with io.open(os.path.join(args.root, MANUAL), "w", encoding="utf-8", newline="") as fh:
            fh.write(new_text)
    print("[OK] %d copiada(s), %d apagada(s), manual %s"
          % (len(copies), len(stale), "atualizado" if changed else "sem mudança"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
