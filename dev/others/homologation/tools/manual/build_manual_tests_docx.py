# -*- coding: utf-8 -*-
"""Converte docs/manual/MANUAL_CASOS_DE_TESTE_MANUAIS.md em Word (.docx) corporativo formatado."""
import os
import re
import sys

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    "..", "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(REPO, "src"))
from sss.persistence import ddl_builder  # noqa: E402

N_FEATURES = len(ddl_builder.FEATURE_CATALOG)
with open(os.path.join(REPO,
                       "docs",
                       "sql", "01_deploy_sss_openrisow_tbsdev.sql"), encoding="utf-8") as _fh:
    N_TABLES = len(re.findall(r"^CREATE TABLE ", _fh.read(), re.M))
# Evidencia de referencia citada na capa (docs/homologation)
EVIDENCIA = ("docs/homologation/SSS_Homologation_Evidence_2026-12-24.docx (24/12/2026 — DEV "
             "local, homologação minuciosa; "
             "51 casos · 919/919 critérios OK · 188 figuras)")
SRC_MD = os.path.join(REPO, "docs", "manual", "MANUAL_CASOS_DE_TESTE_MANUAIS.md")
OUT_DOCX = os.path.join(REPO, "docs", "manual", "SSS_Manual_Casos_de_Teste_Manuais_DEV.docx")

ROXO = RGBColor(0x5F, 0x06, 0x84)
ROXO_ESCURO = RGBColor(0x4A, 0x0A, 0x64)
TEAL = RGBColor(0x1D, 0x6A, 0x5C)
AMBAR = RGBColor(0x8A, 0x5A, 0x00)
CINZA_TEXTO = RGBColor(0x22, 0x22, 0x22)
CINZA_SUAVE = RGBColor(0x55, 0x55, 0x55)
BRANCO = RGBColor(0xFF, 0xFF, 0xFF)


def shade(cell, hex_color):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tcpr.append(shd)


def cell_margins(cell, top=80, bottom=80, left=140, right=120):
    tcpr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        n = OxmlElement("w:%s" % side)
        n.set(qn("w:w"), str(val))
        n.set(qn("w:type"), "dxa")
        tcMar.append(n)
    tcpr.append(tcMar)


def add_inline_runs(p, text, base_size=9.6, base_color=CINZA_TEXTO):
    """Renderiza **negrito**, `codigo` e *italico* inline."""
    pattern = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)")
    pos = 0
    for m in pattern.finditer(text):
        if m.start() > pos:
            r = p.add_run(text[pos:m.start()])
            r.font.size = Pt(base_size)
            r.font.color.rgb = base_color
        tok = m.group(0)
        if tok.startswith("**") and tok.endswith("**"):
            inner = tok[2:-2]
            if inner.startswith("`") and inner.endswith("`"):
                r = p.add_run(inner[1:-1])
                r.bold = True
                r.font.name = "Consolas"
                r.font.size = Pt(base_size - 0.4)
                r.font.color.rgb = ROXO_ESCURO
            else:
                r = p.add_run(inner)
                r.bold = True
                r.font.size = Pt(base_size)
                r.font.color.rgb = base_color
        elif tok.startswith("`") and tok.endswith("`"):
            r = p.add_run(tok[1:-1])
            r.font.name = "Consolas"
            r.font.size = Pt(base_size - 0.5)
            r.font.color.rgb = RGBColor(0x4A, 0x0A, 0x64)
        elif tok.startswith("*") and tok.endswith("*"):
            r = p.add_run(tok[1:-1])
            r.italic = True
            r.font.size = Pt(base_size)
            r.font.color.rgb = CINZA_SUAVE
        pos = m.end()
    if pos < len(text):
        r = p.add_run(text[pos:])
        r.font.size = Pt(base_size)
        r.font.color.rgb = base_color


def add_callout(doc, text):
    t = doc.add_table(rows=1, cols=1)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    c = t.rows[0].cells[0]
    c.width = Cm(17.2)
    shade(c, "FFF8E6")
    cell_margins(c, top=90, bottom=90, left=160, right=130)
    tcpr = c._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for edge in ("top", "bottom", "right"):
        el = OxmlElement("w:%s" % edge)
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "F0D899")
        borders.append(el)
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), "24")
    left.set(qn("w:space"), "0")
    left.set(qn("w:color"), "D97706")
    borders.append(left)
    tcpr.append(borders)
    p = c.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    add_inline_runs(p, text, base_size=9.2, base_color=RGBColor(0x5C, 0x3B, 0x00))
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def add_code_block(doc, lines):
    t = doc.add_table(rows=1, cols=1)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    c = t.rows[0].cells[0]
    c.width = Cm(17.2)
    shade(c, "F4F5F7")
    cell_margins(c, top=80, bottom=80, left=130, right=130)
    tblPr = t._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right"):
        el = OxmlElement("w:%s" % edge)
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "D6D9DF")
        borders.append(el)
    tblPr.append(borders)
    p = c.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run("\n".join(lines))
    r.font.name = "Consolas"
    r.font.size = Pt(8.5)
    r.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def main():
    with open(SRC_MD, encoding="utf-8") as f:
        lines = f.read().splitlines()
    n_casos = sum(1 for line in lines if re.match(r"^## Caso \d+", line))

    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.top_margin = Cm(1.8)
    sec.bottom_margin = Cm(1.8)
    sec.left_margin = Cm(1.9)
    sec.right_margin = Cm(1.9)
    sec.different_first_page_header_footer = True

    hp = sec.header.paragraphs[0]
    hr = hp.add_run("Script Scheduling Service (SSS) — Manual de Casos de Teste Manuais (DEV)")
    hr.font.size = Pt(8.5)
    hr.font.color.rgb = CINZA_SUAVE

    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    fr1 = fp.add_run(
        "SSS — Roteiro Passo a Passo de Homologação Manual (%d Casos)   |   Página " % n_casos
    )
    fr1.font.size = Pt(8.5)
    fr1.font.color.rgb = CINZA_SUAVE
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    fr2 = fp.add_run()
    fr2.font.size = Pt(8.5)
    fr2.font.color.rgb = CINZA_SUAVE
    fr2._r.append(fld)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(9.6)
    normal.font.color.rgb = CINZA_TEXTO
    normal.paragraph_format.space_after = Pt(3)
    normal.paragraph_format.line_spacing = 1.13

    for hn, sz, col in (("Heading 1", 15, ROXO), ("Heading 2", 12.5, ROXO_ESCURO),
                        ("Heading 3", 10.5, TEAL)):
        hs = doc.styles[hn]
        hs.font.name = "Calibri"
        hs.font.size = Pt(sz)
        hs.font.color.rgb = col
        hs.paragraph_format.keep_with_next = True

    # Capa
    pb = doc.add_paragraph()
    pb.paragraph_format.space_before = Pt(36)
    pb.paragraph_format.space_after = Pt(6)
    rb = pb.add_run("SCRIPT SCHEDULING SERVICE (SSS)")
    rb.bold = True
    rb.font.size = Pt(13)
    rb.font.color.rgb = TEAL

    pt = doc.add_paragraph()
    pt.paragraph_format.space_after = Pt(12)
    rt = pt.add_run("Manual de Casos de Teste Manuais — Roteiro Passo a Passo de Homologação em "
                    "DEV")
    rt.bold = True
    rt.font.size = Pt(23)
    rt.font.color.rgb = ROXO

    ps = doc.add_paragraph()
    ps.paragraph_format.space_after = Pt(18)
    rs = ps.add_run(
        "Roteiro completo e autocontido de homologação manual (PREPARO, MASSA, CT-01 a CT-47, "
        "CT-49 e ENCERRAMENTO, mais o Caso Extra CT-48 fora da sequência) atualizado para a "
        "Arquitetura Fases 1 a 5 + Arquivos de Scripts (MANAGE_SCRIPT_FILES), Entradas de "
        "Scripts (SCRIPT_INPUT_ACCESS) e Etapa 2 (sss_context.env, retenção de SSS_WORK_DIR por "
        "365 dias, Upload, Entradas, Saídas, Logs e Scripts 100% em disco compartilhado com "
        "retenção 730 dias, zero LOBs, Parâmetros Compartilhados, Agentes por Ambiente, "
        "Configurações, ordem dos scripts, documentos/imagens na tela e grupos de execução), "
        "para execução no Google Chrome via túnel SSH na porta 18000."
    )
    rs.font.size = Pt(11)
    rs.font.color.rgb = CINZA_SUAVE

    # Quadro de metadados da capa
    meta = [
        ("Ambiente Alvo",
         "DEV no servidor brtlvlty3067sl (10.129.164.55) · esquema tbsdev_* (%d tabelas · zero "
         "LOBs · %d funcionalidades)" % (N_TABLES, N_FEATURES)),
        ("URL no Navegador",
         "http://127.0.0.1:18000/script_scheduling_service/ (via túnel Clone 7 10.238.10.109)"),
        ("Escopo Coberto",
         "%d casos completos: PREPARO, MASSA, CT-01 a CT-47, CT-49 e ENCERRAMENTO "
         "(mais Caso Extra CT-48 fora da sequência)" % n_casos),
        ("Evidência de Referência", EVIDENCIA),
        ("Arquitetura / Build",
         "Fases 1 a 5 + Arquivos de Scripts, Entradas de Scripts, Parâmetros Compartilhados, "
         "Agentes por Ambiente, Configurações, Grupos de Execução e Documentação na Tela "
         "(Upload, Entradas, Saídas, Logs e Scripts em disco compartilhado · Zero LOBs · %d "
         "tabelas · %d funcionalidades) · Versão 1.0.0-dev" % (N_TABLES, N_FEATURES)),
    ]
    mt = doc.add_table(rows=len(meta), cols=2)
    mt.alignment = WD_TABLE_ALIGNMENT.CENTER
    for idx, (k, v) in enumerate(meta):
        c0, c1 = mt.rows[idx].cells
        shade(c0, "EFE7F3")
        shade(c1, "FFFFFF")
        cell_margins(c0, top=70, bottom=70, left=100, right=100)
        cell_margins(c1, top=70, bottom=70, left=100, right=100)
        p0 = c0.paragraphs[0]
        p0.paragraph_format.space_after = Pt(0)
        r0 = p0.add_run(k)
        r0.bold = True
        r0.font.size = Pt(9.2)
        r0.font.color.rgb = ROXO_ESCURO
        p1 = c1.paragraphs[0]
        p1.paragraph_format.space_after = Pt(0)
        r1 = p1.add_run(v)
        r1.font.size = Pt(9.2)
        c0.width = Cm(4.8)
        c1.width = Cm(12.4)

    doc.add_page_break()
    doc.add_heading("Sumário", level=1)
    ptoc = doc.add_paragraph()
    rtoc = ptoc.add_run()
    ftoc = OxmlElement("w:fldSimple")
    ftoc.set(qn("w:instr"), 'TOC \\o "1-2" \\h \\z \\u')
    rtoc._r.append(ftoc)
    pnote = doc.add_paragraph()
    rn = pnote.add_run('No Word, clique com o botão direito no sumário e escolha "Atualizar '
                       'campo".')
    rn.italic = True
    rn.font.size = Pt(8.8)
    rn.font.color.rgb = CINZA_SUAVE
    doc.add_page_break()

    in_code = False
    code_buf = []
    first_case_seen = False

    for idx, raw in enumerate(lines):
        if idx < 7:  # pula titulo/cabecalho ja coberto na capa
            continue
        if raw.strip().startswith("```"):
            if in_code:
                add_code_block(doc, code_buf)
                code_buf = []
                in_code = False
            else:
                in_code = True
            continue
        if in_code:
            code_buf.append(raw)
            continue

        s = raw.strip()
        if not s or s == "---":
            continue

        if s.startswith("## "):
            title = s[3:].replace("`", "")
            if title.startswith("Caso "):
                if first_case_seen:
                    doc.add_page_break()
                first_case_seen = True
                doc.add_heading(title, level=1)
            else:
                doc.add_heading(title, level=1)
        elif s.startswith("### "):
            doc.add_heading(s[4:].replace("`", ""), level=2)
        elif s.startswith("> "):
            add_callout(doc, s[2:])
        elif re.match(r"^\s*[-*]\s+", raw):
            indent = len(raw) - len(raw.lstrip(" "))
            text = re.sub(r"^\s*[-*]\s+", "", raw)
            p = doc.add_paragraph(style="List Bullet")
            if indent >= 2:
                p.paragraph_format.left_indent = Cm(1.1)
            p.paragraph_format.space_before = Pt(0.5)
            p.paragraph_format.space_after = Pt(2)
            add_inline_runs(p, text)
        elif re.match(r"^\s*\d+\.\s+", raw):
            indent = len(raw) - len(raw.lstrip(" "))
            m = re.match(r"^\s*(\d+\.)\s+(.*)$", raw)
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(1.1 if indent >= 2 else 0.55)
            p.paragraph_format.first_line_indent = Cm(-0.4)
            p.paragraph_format.space_before = Pt(0.5)
            p.paragraph_format.space_after = Pt(2.5)
            rn = p.add_run(m.group(1) + " ")
            rn.bold = True
            rn.font.size = Pt(9.6)
            rn.font.color.rgb = ROXO_ESCURO
            add_inline_runs(p, m.group(2))
        else:
            p = doc.add_paragraph()
            add_inline_runs(p, s)

    doc.save(OUT_DOCX)
    print("GERADO: %s | paragrafos: %d | tamanho: %.1f KB" % (
        OUT_DOCX, len(doc.paragraphs), os.path.getsize(OUT_DOCX) / 1024.0
    ))


if __name__ == "__main__":
    main()
