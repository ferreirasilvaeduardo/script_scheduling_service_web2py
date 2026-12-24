# -*- coding: utf-8 -*-
"""Gera o Manual Tecnico Completo + DER (tabelas Oracle 11gR2+ do DDL oficial) em Word (.docx).

Todo o dicionario de dados, PKs, FKs, UKs, CHECKs, indices, sequences, triggers e comentarios
sai diretamente do DDL oficial (docs/sql/01_deploy_sss_openrisow_tbsdev.sql) e de src/sss/.
Os diagramas vem de render_der_diagrams.py (var/manual/diagrams ou SSS_MANUAL_DIAG_DIR):
rode-o antes.
"""
import os
import re
import struct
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
from sss.core import sql_ident  # noqa: E402
from sss.persistence import ddl_builder  # noqa: E402

SQL_FILE = os.path.join(REPO, "docs", "sql", "01_deploy_sss_openrisow_tbsdev.sql")
DIAG_DIR = os.environ.get("SSS_MANUAL_DIAG_DIR") or os.path.join(REPO, "var", "manual", "diagrams")
N_FEATURES = len(ddl_builder.FEATURE_CATALOG)
# Homologacao vigente (docs/homologation/SSS_Homologation_Evidence_2026-12-24.docx)
HOMOLOGACAO = ("DEV local (24/12/2026, homologação minuciosa): 51/51 casos · 919/919 "
               "verificações OK · 188 figuras (roteiro d045151 · evidência 1a92a08)")
EVIDENCIA_DOCX = "docs/homologation/SSS_Homologation_Evidence_2026-12-24.docx"
OUT_DOCX = os.path.join(REPO, "docs", "manual", "SSS_Manual_Tecnico_e_DER.docx")

ROXO = RGBColor(0x5F, 0x06, 0x84)
ROXO_ESCURO = RGBColor(0x4A, 0x0A, 0x64)
TEAL = RGBColor(0x1D, 0x6A, 0x5C)
CINZA_TEXTO = RGBColor(0x22, 0x22, 0x22)
CINZA_SUAVE = RGBColor(0x55, 0x55, 0x55)
BRANCO = RGBColor(0xFF, 0xFF, 0xFF)


def png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    return struct.unpack(">II", head[16:24])


def shade(cell, hex_color):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tcpr.append(shd)


def cell_margins(cell, top=65, bottom=65, left=95, right=95):
    tcpr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        n = OxmlElement("w:%s" % side)
        n.set(qn("w:w"), str(val))
        n.set(qn("w:type"), "dxa")
        tcMar.append(n)
    tcpr.append(tcMar)


def table_borders(table, color="D0C4D8", sz="4"):
    tblPr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement("w:%s" % edge)
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), sz)
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), color)
        borders.append(el)
    tblPr.append(borders)


def col_widths(table, widths_cm):
    table.autofit = False
    for row in table.rows:
        for i, w in enumerate(widths_cm):
            row.cells[i].width = Cm(w)


def add_header_footer(sec):
    sec.different_first_page_header_footer = True
    hp = sec.header.paragraphs[0]
    hr = hp.add_run("Script Scheduling Service (SSS) — Manual Técnico de Arquitetura e DER "
                    "(Oracle 11gR2+)")
    hr.font.size = Pt(8.5)
    hr.font.color.rgb = CINZA_SUAVE

    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r1 = fp.add_run("SSS — Manual Técnico e DER (SCHEMA_VERSION=%d)   |   Página "
                    % sql_ident.SCHEMA_VERSION)
    r1.font.size = Pt(8.5)
    r1.font.color.rgb = CINZA_SUAVE
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    r2 = fp.add_run()
    r2.font.size = Pt(8.5)
    r2.font.color.rgb = CINZA_SUAVE
    r2._r.append(fld)


def add_toc(doc):
    p = doc.add_paragraph()
    run = p.add_run()
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), 'TOC \\o "1-3" \\h \\z \\u')
    run._r.append(fld)
    n = doc.add_paragraph()
    rn = n.add_run('No Word, clique com o botão direito no sumário e escolha "Atualizar campo" '
                   'para atualizar números de página.')
    rn.italic = True
    rn.font.size = Pt(8.8)
    rn.font.color.rgb = CINZA_SUAVE


def add_table(doc, headers, rows, widths_cm, mono_cols=(), font_size=8.6):
    t = doc.add_table(rows=1, cols=len(headers))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    table_borders(t)
    for i, h in enumerate(headers):
        c = t.rows[0].cells[i]
        shade(c, "4A0A64")
        cell_margins(c, top=75, bottom=75, left=85, right=85)
        p = c.paragraphs[0]
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(h)
        r.bold = True
        r.font.size = Pt(font_size)
        r.font.color.rgb = BRANCO
    for idx, row_vals in enumerate(rows):
        cells = t.add_row().cells
        bg = "FAF7FC" if idx % 2 == 1 else "FFFFFF"
        for i, val in enumerate(row_vals):
            shade(cells[i], bg)
            cell_margins(cells[i], top=60, bottom=60, left=85, right=85)
            p = cells[i].paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(str(val))
            r.bold = (i == 0)
            r.font.size = Pt(font_size)
            if i in mono_cols:
                r.font.name = "Consolas"
            r.font.color.rgb = CINZA_TEXTO
    col_widths(t, widths_cm)
    doc.add_paragraph().paragraph_format.space_after = Pt(3)
    return t


def add_callout(doc, title, body, fill="F5EFF8", accent="5F0684"):
    t = doc.add_table(rows=1, cols=1)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    c = t.rows[0].cells[0]
    c.width = Cm(17.4)
    shade(c, fill)
    cell_margins(c, top=95, bottom=95, left=160, right=130)
    tcpr = c._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for edge in ("top", "bottom", "right"):
        el = OxmlElement("w:%s" % edge)
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "DFD5E6")
        borders.append(el)
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), "24")
    left.set(qn("w:space"), "0")
    left.set(qn("w:color"), accent)
    borders.append(left)
    tcpr.append(borders)
    p = c.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    r1 = p.add_run(title + "\n")
    r1.bold = True
    r1.font.size = Pt(9.3)
    r1.font.color.rgb = ROXO_ESCURO
    r2 = p.add_run(body)
    r2.font.size = Pt(9.2)
    r2.font.color.rgb = CINZA_TEXTO
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def add_code(doc, text):
    t = doc.add_table(rows=1, cols=1)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    c = t.rows[0].cells[0]
    c.width = Cm(17.4)
    shade(c, "F4F5F7")
    cell_margins(c, top=85, bottom=85, left=130, right=130)
    table_borders(t, color="D6D9DF", sz="4")
    p = c.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.08
    r = p.add_run(text)
    r.font.name = "Consolas"
    r.font.size = Pt(8.3)
    r.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def add_bullets(doc, items):
    for item in items:
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(2.5)
        if isinstance(item, tuple):
            r1 = p.add_run(item[0])
            r1.bold = True
            r1.font.size = Pt(9.5)
            r2 = p.add_run(item[1])
            r2.font.size = Pt(9.5)
        else:
            r = p.add_run(item)
            r.font.size = Pt(9.5)


DIAG_NUM = 0


def add_diagram(doc, filename, caption, max_w_cm=17.0, max_h_cm=13.5):
    global DIAG_NUM
    DIAG_NUM += 1
    path = os.path.join(DIAG_DIR, filename)
    w_px, h_px = png_size(path)
    aspect = float(h_px) / float(w_px)
    w_cm = max_w_cm
    if w_cm * aspect > max_h_cm:
        w_cm = max_h_cm / aspect

    t = doc.add_table(rows=1, cols=1)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    table_borders(t, color="C4BDD0", sz="6")
    c = t.rows[0].cells[0]
    c.width = Cm(min(17.4, w_cm + 0.3))
    cell_margins(c, top=50, bottom=50, left=50, right=50)
    shade(c, "FFFFFF")
    p = c.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(path, width=Cm(w_cm))

    pc = doc.add_paragraph()
    pc.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pc.paragraph_format.space_before = Pt(3)
    pc.paragraph_format.space_after = Pt(8)
    r1 = pc.add_run("Diagrama %d — " % DIAG_NUM)
    r1.bold = True
    r1.font.size = Pt(8.8)
    r1.font.color.rgb = ROXO_ESCURO
    r2 = pc.add_run(caption)
    r2.italic = True
    r2.font.size = Pt(8.8)
    r2.font.color.rgb = CINZA_SUAVE


def parse_full_schema():
    with open(SQL_FILE, encoding="utf-8") as f:
        sql = f.read()

    tables = {}
    order = []
    for m in re.finditer(
            r"CREATE TABLE openrisow\.tbsdev_(\w+)\s*\((.*?)\)\s*(?:LOB"
            r"\s*\([^;]+)?;", sql, re.S | re.I):
        t = m.group(1)
        order.append(t)
        cols = []
        for raw in m.group(2).splitlines():
            line = raw.strip().rstrip(",")
            if not line or line.startswith("--") or line.upper().startswith("LOB"):
                continue
            parts = line.split(None, 1)
            if len(parts) == 2:
                cname, cdef = parts
                if cname.upper() in ("CONSTRAINT", "PRIMARY", "FOREIGN", "UNIQUE", "CHECK", "LOB"):
                    continue
                nn = "NOT NULL" in cdef.upper()
                def_m = re.search(r"DEFAULT\s+('[^']*'|\S+)", cdef, re.I)
                default_val = def_m.group(1) if def_m else ""
                ctype = re.sub(r"\s+(DEFAULT\s+.*|NOT NULL|NULL).*$", "", cdef, flags=re.I).strip()
                ctype = re.sub(r"\s+", " ", ctype)
                cols.append({"name": cname, "type": ctype, "not_null": nn, "default": default_val})
        tables[t] = {
            "name": t, "cols": cols, "pks": [], "fks": [], "uks": [], "checks": [],
            "indexes": [], "seq": None, "triggers": [],
        }

    for m in re.finditer(
            r"ALTER TABLE openrisow\.tbsdev_(\w+)\s+ADD CONSTRAINT\s+(\S+)"
            r"\s+([^;]+);", sql, re.S | re.I):
        t, cname, expr = m.group(1), m.group(2).replace("tbsdev_",
                                                        "tbsss_"), " ".join(m.group(3).split())
        if t not in tables:
            continue
        up = expr.upper()
        if up.startswith("PRIMARY KEY"):
            cm = re.search(r"PRIMARY KEY\s*\(([^)]+)\)", expr, re.I)
            tables[t]["pks"] = [c.strip() for c in cm.group(1).split(",")]
        elif up.startswith("FOREIGN KEY"):
            fm = re.search(
                r"FOREIGN KEY\s*\(([^)]+)\)\s+REFERENCES\s+openrisow\.tbsdev_(\w+)"
                r"\s*\(([^)]+)\)", expr, re.I)
            if fm:
                tables[t]["fks"].append({
                    "name": cname, "col": fm.group(1).strip(),
                    "ref_table": fm.group(2).strip(), "ref_col": fm.group(3).strip(),
                })
        elif up.startswith("UNIQUE"):
            um = re.search(r"UNIQUE\s*\(([^)]+)\)", expr, re.I)
            tables[t]["uks"].append({"name": cname,
                                     "cols": [c.strip() for c in um.group(1).split(",")]})
        elif up.startswith("CHECK"):
            tables[t]["checks"].append({"name": cname, "expr": expr[5:].strip()})

    for m in re.finditer(
            r"CREATE\s+(UNIQUE\s+)?INDEX\s+openrisow\.(\S+)\s+ON\s+openrisow\.tbsdev_(\w+)"
            r"\s*\(([^;]+)\);", sql, re.S | re.I):
        t = m.group(3)
        if t in tables:
            tables[t]["indexes"].append({
                "name": m.group(2).replace("tbsdev_", "tbsss_"),
                "unique": bool(m.group(1)),
                "expr": " ".join(m.group(4).split()),
            })

    for m in re.finditer(r"CREATE SEQUENCE openrisow\.sq_tbsdev_(\w+)", sql, re.I):
        t = m.group(1)
        if t in tables:
            tables[t]["seq"] = "sq_tbsss_" + t

    for m in re.finditer(
            r"CREATE OR REPLACE TRIGGER openrisow\.(\S+)\s+BEFORE\s+(INSERT|UPDATE)\s+ON\s+"
            r"openrisow\.tbsdev_(\w+)", sql, re.I):
        trg, ev, t = m.group(1).replace("tbsdev_", "tbsss_"), m.group(2), m.group(3)
        if t in tables:
            tables[t]["triggers"].append("%s (BEFORE %s)" % (trg, ev))

    return order, tables


TABLE_DOMAIN_LABEL = {
    "environments": "Domínio 1 — Identidade e RBAC",
    "profiles": "Domínio 1 — Identidade e RBAC",
    "features": "Domínio 1 — Identidade e RBAC",
    "profile_feature": "Domínio 1 — Identidade e RBAC",
    "profile_env": "Domínio 1 — Identidade e RBAC",
    "users": "Domínio 1 — Identidade e RBAC",
    "profile_script": "Domínio 1 — Identidade e RBAC",
    "scripts": "Domínio 2 — Catálogo e Parâmetros",
    "script_env": "Domínio 2 — Catálogo e Parâmetros",
    "parameters": "Domínio 2 — Catálogo e Parâmetros",
    "script_param": "Domínio 2 — Catálogo e Parâmetros",
    "param_records": "Domínio 2 — Catálogo e Parâmetros (Parâmetros Compartilhados)",
    "schedules": "Domínio 3 — Agendamento, Fila, Grupos e Execução",
    "tickets": "Domínio 3 — Agendamento, Fila, Grupos e Execução",
    "agents": "Domínio 3 — Agendamento, Fila, Grupos e Execução",
    "agent_envs": "Domínio 3 — Agendamento, Fila, Grupos e Execução (Agentes por Ambiente)",
    "exec_groups": "Domínio 3 — Agendamento, Fila, Grupos e Execução (CR-042)",
    "exec_group_steps": "Domínio 3 — Agendamento, Fila, Grupos e Execução (CR-042)",
    "group_runs": "Domínio 3 — Agendamento, Fila, Grupos e Execução (CR-042)",
    "group_run_steps": "Domínio 3 — Agendamento, Fila, Grupos e Execução (CR-042)",
    "upload_dirs": "Domínio 4 — Upload, Configurações, Auditoria e Controle",
    "settings": "Domínio 4 — Upload, Configurações, Auditoria e Controle (CR-040)",
    "audit": "Domínio 4 — Upload, Configurações, Auditoria e Controle",
    "control": "Domínio 4 — Upload, Configurações, Auditoria e Controle",
}


def main():
    order, tables = parse_full_schema()
    tbl_comments = getattr(ddl_builder, "TABLE_COMMENTS", {})
    col_comments = getattr(ddl_builder, "COLUMN_COMMENTS", {})

    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.top_margin = Cm(1.8)
    sec.bottom_margin = Cm(1.8)
    sec.left_margin = Cm(1.8)
    sec.right_margin = Cm(1.8)
    add_header_footer(sec)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(9.8)
    normal.font.color.rgb = CINZA_TEXTO
    normal.paragraph_format.space_after = Pt(4)
    normal.paragraph_format.line_spacing = 1.14

    for hname, sz in (("Heading 1", 15.5), ("Heading 2", 12.5), ("Heading 3", 10.8)):
        hs = doc.styles[hname]
        hs.font.name = "Calibri"
        hs.font.size = Pt(sz)
        hs.font.color.rgb = ROXO_ESCURO
        hs.paragraph_format.keep_with_next = True

    # ========================== CAPA ==========================
    p0 = doc.add_paragraph()
    p0.paragraph_format.space_before = Pt(36)
    p0.paragraph_format.space_after = Pt(6)
    r0 = p0.add_run("SCRIPT SCHEDULING SERVICE (SSS)")
    r0.bold = True
    r0.font.size = Pt(13)
    r0.font.color.rgb = TEAL

    p1 = doc.add_paragraph()
    p1.paragraph_format.space_after = Pt(10)
    r1 = p1.add_run("Manual Técnico de Arquitetura, Operação e Modelo de Dados (DER)")
    r1.bold = True
    r1.font.size = Pt(24)
    r1.font.color.rgb = ROXO

    p2 = doc.add_paragraph()
    p2.paragraph_format.space_after = Pt(18)
    r2 = p2.add_run(
        "Documentação técnica de referência gerada diretamente a partir do código-fonte "
        "(src/sss/) e do DDL homologado Oracle 11gR2+ (Fases 1 a 5 + Arquivos de Scripts, "
        "Entradas de Scripts, Parâmetros Compartilhados, Agentes por Ambiente, Configurações, "
        "Grupos de Execução e Documentação/Imagens na Tela — Zero LOBs, Upload, Entradas, "
        "Saídas, Logs e Scripts 100%% em disco compartilhado, contexto sss_context.env, retenção "
        "de works/outputs/logs e governança agente*/web*) — incluindo Arquitetura em Camadas, "
        "Topologia Corporativa (3067), DER Macro, 4 DERs Detalhados por Domínio e Dicionário "
        "Completo das %d Tabelas."
        % len(tables)
    )
    r2.font.size = Pt(11)
    r2.font.color.rgb = CINZA_SUAVE

    total_fks = sum(len(t["fks"]) for t in tables.values())
    total_uks = sum(len(t["uks"]) for t in tables.values())
    total_cks = sum(len(t["checks"]) for t in tables.values())
    total_ixs = sum(len(t["indexes"]) for t in tables.values())
    total_trgs = sum(len(t["triggers"]) for t in tables.values())
    total_cols = sum(len(t["cols"]) for t in tables.values())

    total_seqs = sum(1 for t in tables.values() if t["seq"])
    global N_REG, N_CASOS
    N_REG = sum(1 for t in tables.values()
                if {"created_at",
                    "created_by", "updated_at", "updated_by"} <= {c["name"] for c in t["cols"]})
    with open(os.path.join(REPO,
                           "docs",
                           "manual", "MANUAL_CASOS_DE_TESTE_MANUAIS.md"), encoding="utf-8") as fh:
        N_CASOS = sum(1 for line in fh if re.match(r"^## Caso \d+", line))

    add_table(
        doc,
        ["Atributo Técnico", "Especificação Oficial (extraída do repositório)"],
        [
            ("Aplicação / Fase",
             "Script Scheduling Service (SSS) · Versão 1.0.0-dev (Fases 1 a 5 + Arquivos de "
             "Scripts, Entradas de Scripts, Parâmetros Compartilhados, Etapa 2 e CR-040 a CR-044 "
             "— Zero LOBs, %d tabelas, %d funcionalidades RBAC e ambientes de cada agente "
             "definidos no banco pela tela Agentes por Ambiente)" % (len(tables), N_FEATURES)),
            ("Runtime Python",
             "CPython 3.6.0 a 3.13 (sintaxe 3.6 estrita, biblioteca padrão, zero framework web — "
             "CR-021)"),
            ("Banco de Dados",
             "Oracle Database 11gR2+ (validado em 19c GFPR) · SCHEMA_VERSION = %d "
             "(congelada)" % sql_ident.SCHEMA_VERSION),
            ("Prefixo Físico (fixo)",
             "tbsdev_* em DEV e tbsprd_* em PROD (lógico tbsss_* na documentação e constraints)"),
            ("Inventário do Esquema",
             "%d tabelas · %d colunas · %d PKs · %d FKs · %d UKs · %d CHECKs · %d índices · %d "
             "sequences · %d triggers" % (
                len(tables), total_cols, len(tables), total_fks, total_uks, total_cks,
                total_ixs, total_seqs, total_trgs)),
            ("Driver Oracle",
             "python-oracledb (1.x/2.x) ou cx_Oracle 8.3 (fixado driver_mode=cx_oracle no 3067 / "
             "CentOS 6)"),
            ("Governança de Instâncias",
             "Validação obrigatória no boot: agentes iniciam com agente* e nós web iniciam com "
             "web*; o papel vem só do prefixo do nome, e [agent], [connection_map] e as chaves "
             "que foram para a tela Configurações (tbsss_settings) recusam a subida (código 11; "
             "CR-040)"),
            ("Credenciais e Chave Mestra",
             "Senha de ambiente só como token enc1: em "
             "tbsss_environments.environment_password_enc, cifrada com [crypto] master_key do "
             "secrets.cfg (mínimo 32 bytes UTF-8; ausente ou vazia: chave padrão do código com "
             "WARN na subida); só o agente decifra, em memória"),
            ("Servidor Corporativo",
             "brtlvlty3067sl (10.129.164.55) via bastion Clone 7 (10.238.10.109) · DEV :18000 / "
             "PROD :18001"),
            ("Homologação Vigente", HOMOLOGACAO),
        ],
        (4.6, 12.8),
        font_size=9.0,
    )

    doc.add_page_break()
    doc.add_heading("Sumário", level=1)
    add_toc(doc)
    doc.add_page_break()

    # ========================== SECAO 1 ==========================
    doc.add_heading("1. Arquitetura do Sistema e Stack Tecnológica", level=1)
    doc.add_paragraph(
        "O SSS foi projetado para operar em servidores corporativos POSIX (Linux/Unix) sem acesso "
        "à internet, "
        "sem privilégios de root/sudo e sem dependências externas além do driver Oracle "
        "pré-instalado. "
        "Desde o CR-021 o projeto não utiliza web2py nem Alpine.js: o servidor web e o motor de "
        "templates "
        "fazem parte do próprio pacote src/sss/web/framework/."
    )

    add_diagram(
        doc,
        "01_arquitetura_camadas.png",
        "Topologia corporativa de execução no servidor 3067 e arquitetura em 9 camadas estritas "
        "de src/sss/",
        max_w_cm=17.2,
        max_h_cm=11.5,
    )

    doc.add_heading("1.1 Camadas de Código e Regra de Dependência (CR-022)", level=2)
    doc.add_paragraph(
        "Todo código da aplicação reside em src/sss/ e obedece a uma hierarquia unidirecional "
        "validada "
        "automaticamente por tests/architecture/test_layers.py: uma camada só pode importar "
        "camadas abaixo "
        "dela, sempre por import qualificado (from sss.<camada> import <modulo>). O scheduler "
        "fica acima de "
        "persistence e não importa ui, services nem web."
    )
    add_table(
        doc,
        ["Camada", "Módulos principais", "Responsabilidade técnica"],
        [
            ("platform (base)",
             "os_platform/ (posix), input_area, upload_area, output_area, log_area, "
             "script_area, path_guard",
             "Primitivas POSIX (setsid, killpg, rlimit, flock), operações em disco de Entradas "
             "de Scripts (<input_base_dir>/script_<id>/, 0750/0640, symlinks bloqueados), Upload "
             "(.sss_upload_tmp + os.replace), Arquivos de Scripts (.sss_upload_tmp + .bkp/), "
             "Saídas (streaming ZIP/arquivo), Logs (leitura em bytes UTF-8) e proteção contra "
             "path traversal. Somente stdlib."),
            ("core",
             "sql_ident, security, masking, rbac, params_compiler, cron_parser, recurrence, "
             "markdown_html",
             "Regras puras sem I/O: registro das %d tabelas, %d funcionalidades RBAC, "
             "PBKDF2-HMAC-SHA256 (200k), mascaramento, compilação de argv, CRON e conversão de "
             "Markdown em HTML seguro (CR-043/CR-044)."
             % (len(tables), N_FEATURES)),
            ("config",
             "sss_config, settings_catalog, settings_runtime, app_context, log_paths, "
             "sss_logging",
             "Leitura e validação de common.ini ([oracle] e caminhos base de [storage]: "
             "shared_base_dir, input_base_dir, output_base_dir, log_base_dir, script_base_dir), "
             "config.ini, secrets.cfg ([crypto] master_key e DEFAULT_CRYPTO_MASTER_KEY) e "
             "configurações dinâmicas em tbsss_settings (CR-040); prefixos agente*/web* e "
             "tbsdev_/tbsprd_; rotação de logs."),
            ("persistence", "db_conn, ddl_builder, repo_factory, contracts/, oracle/, fake/",
             "Porta única de acesso ao Oracle (driver adaptativo por sondagem em subprocesso, "
             "pool, binds) e repositórios SQL 11gR2 (inclui upload_dirs, param_records, "
             "agent_envs, settings e exec_groups/group_runs; sem BLOB de saída)."),
            ("ui", "ui_helpers, ui_menu",
             "Catálogo central de mensagens (MESSAGES), tradução de status, formatação e montagem "
             "do menu por RBAC."),
            ("services",
             "auth, permissions, ticket, schedules, agents, audit, output_browse, "
             "upload_explorer, script_inputs, script_files, docs, exec_groups, "
             "settings_reload, admin_*",
             "Regras de negócio das telas, autorização fina (403 sem funcionalidade, 404 fora "
             "de escopo ou inativo), transações e escrita de auditoria."),
            ("web", "framework/, app/, controllers/ (22), templates/, static/",
             "Servidor WSGI próprio (wsgiref com teto de threads), streaming multipart até 15 GiB "
             "/ 15.360 MiB para Upload e Entradas de Scripts e até 1 GB para Arquivos de Scripts, "
             "download em streaming direto do disco para Entradas/Saídas/Scripts, rota de "
             "imagens do manual (/docs/image/<nome>), cookie assinado, CSRF, CSP estrita e "
             "ativos locais."),
            ("scheduler",
             "scheduler_loop, executor, env_builder, upload_dirs_sync, params_csv_sync, "
             "schedule_expansion, group_advance",
             "Daemon single-thread do agente: releitura de tbsss_agent_envs e tbsss_settings a "
             "cada ciclo, exportação de var/<agente>/params.csv (SSS_PARAMS_CSV, 0600, .bkp/), "
             "sincronização atômica de var/<agente>/upload_dirs.env (.bkp/), desdobro, avanço "
             "dos grupos de execução (CR-042), claim atômico, garantia da pasta exclusiva "
             "SSS_SCRIPT_INPUT_DIR (<input_base_dir>/script_<id>/, 0750), sss_context.env "
             "(0600), logs e saídas em disco e expurgo de works/ (365d), outputs/ e logs/ "
             "(730d)."),
            ("cli (topo)",
             "run_web, run_scheduler, init_db, generate_sql, check_env, health, probe_driver, "
             "migrations/",
             "Pontos de entrada operacionais invocados pelos invólucros fixos em "
             "scripts/<nome>.py."),
        ],
        (2.8, 6.2, 8.4),
        mono_cols=(0, 1),
        font_size=8.4,
    )

    doc.add_page_break()

    # ========================== SECAO 2 ==========================
    doc.add_heading("2. Infraestrutura, Runtime Corporativo e Operação", level=1)

    doc.add_heading("2.1 Estrutura de Instalação (<RAIZ>)", level=2)
    doc.add_paragraph(
        "DEV e PROD compartilham exatamente a mesma estrutura de diretórios sob "
        "/portaloptrib/TESHUVA/SSS/<TIPO>/script_scheduling_service (CR-028/CR-032). "
        "O nome da pasta <TIPO> acima da raiz determina automaticamente o ambiente visual e o "
        "prefixo físico "
        "das tabelas no Oracle (PROD → tbsprd_; qualquer outro → tbsdev_)."
    )
    add_table(
        doc,
        ["Caminho na <RAIZ>", "Conteúdo", "Permissão", "Atualização (sss-update.sh)"],
        [
            ("bin/  scripts/  src/  docs/",
             "Código executável, launchers, invólucros e manuais",
             "0755 / 0644", "Substituído integralmente"),
            ("instance/common.ini",
             "Seções [oracle] e [storage] (só as pastas: shared_base_dir=var/shared, "
             "input_base_dir=var/inputs, output_base_dir=var/outputs, log_base_dir=var/logs, "
             "script_base_dir=scripts_ambiente); retenções e limites ficam na tela "
             "Configurações (CR-040)",
             "0640", "Preservado"),
            ("instance/secrets.cfg",
             "Segredos únicos do servidor ([oracle] password, [web] cookie_key, [crypto] "
             "master_key e [environment:*] como fallback legado)", "0600", "Preservado"),
            ("instance/env.sh",
             "Variáveis de runtime (Python 3.8, Oracle 12c, locale en_US.utf8)",
             "0600", "Preservado"),
            ("instance/<nome>/config.ini",
             "Configuração de cada processo (web*, agente*), podendo sobrescrever [storage] (ex.: "
             "output_base_dir, log_base_dir) ou [logging] log_dir", "0640", "Preservado"),
            ("var/<nome>/",
             "Dados locais: works/ticket_<id>/ (retido 365d), .out/keepalive.log e tmp/",
             "0750 / 0700", "Preservado"),
            ("var/logs/",
             "Base padrão compartilhada para logs ([storage] log_base_dir, execução 730d + "
             "internal/app/<instância>/)", "0750", "Preservado"),
            ("var/outputs/",
             "Base padrão compartilhada para saídas dos scripts ([storage] output_base_dir, "
             "retenção 730d)", "0755 / 0700", "Preservado"),
            ("var/shared/",
             "Diretório base padrão para diretórios relativos do módulo Upload (shared_base_dir)",
             "0750", "Preservado"),
            ("var/inputs/",
             "Base padrão das pastas exclusivas de entrada por script ([storage] input_base_dir; "
             "subpastas script_<id>/ em modo 0750, exportadas como SSS_SCRIPT_INPUT_DIR)",
             "0750", "Preservado"),
            ("scripts_ambiente/",
             "Scripts dos ambientes (utilitarios.tar.gz já entrega os 14 do seed SQL + "
             "sss_context.py); gerenciado pela Web em ADMINISTRAÇÃO → Arquivos de Scripts "
             "(backups .bkp/)", "0755 / 0555", "Preservado"),
        ],
        (4.5, 6.5, 2.2, 4.2),
        mono_cols=(0, 2),
        font_size=8.5,
    )

    doc.add_heading("2.2 Especificidades Validadas no Servidor Corporativo (CentOS 6 / 3067)",
                    level=2)
    add_bullets(doc, [
        ("Fixação do Driver Oracle (instance/common.ini): ",
         "em servidores corporativos onde python-oracledb ou cryptography não estão disponíveis "
         "no Python 3.8 "
         "(ex.: CentOS 6 / glibc 2.12), deve-se fixar driver_mode = cx_oracle (em vez de auto ou "
         "thick) para evitar "
         "o erro fatal de sondagem LIBRARY: IMPORT_ERROR e avisos repetidos a cada subida. Com o "
         "cliente Oracle 12.2 "
         "(< 18.1), a sessão segue sem call_timeout mediante WARNING (decisão 11 B)."),
        ("Isolamento de Variáveis em instance/env.sh (chmod 600): ",
         "as variáveis específicas de runtime (PYTHON, ORACLE_HOME, SSS_IC_DIR, LD_LIBRARY_PATH, "
         "SSS_LOCALE, "
         "LC_ALL e LANG) ficam isoladas em instance/env.sh (modelo em "
         "instance/exemplos/env.sh.example), "
         "carregadas automaticamente por bin/sss-ctl.sh, bin/sss-keepalive.sh, bin/sss-web.sh e "
         "bin/sss-scheduler.sh, "
         "evitando perda durante substituições de bin/ pelo bin/sss-update.sh."),
        ("Nota Técnica de Locale (CentOS 6): ",
         "sistemas legados não possuem C.UTF-8 em locale -a; é obrigatório exportar "
         "explicitamente en_US.utf8 "
         "(SSS_LOCALE, LC_ALL e LANG) para garantir sys.getfilesystemencoding() == UTF-8 nos "
         "processos e scripts."),
        ("Túneis SSH em Duas Pernas: ",
         "Perna 1 (loop nohup fixo no bastion Clone 7 — 10.238.10.109) redireciona 18000/18001 "
         "para 10.129.164.55; "
         "Perna 2 (estação local) aponta para 10.238.10.109 nas portas 18000 (DEV) e 18001 "
         "(PROD)."),
    ])

    add_code(
        doc,
        "# Exemplo oficial de instance/env.sh (chmod 600)\n"
        'export PYTHON="/portaloptrib/TESHUVA/sparta/python3.8/bin/python3"\n'
        'export ORACLE_HOME="/opt/oracle/product/12c/client"\n'
        'export SSS_IC_DIR="/opt/oracle/product/12c/client/lib"\n'
        'export LD_LIBRARY_PATH="/opt/oracle/product/12c/client/lib:$LD_LIBRARY_PATH"\n'
        'export SSS_LOCALE="en_US.utf8"\n'
        'export LC_ALL="en_US.utf8"\n'
        'export LANG="en_US.utf8"'
    )

    doc.add_heading("2.3 Comandos Operacionais Principais", level=2)
    add_table(
        doc,
        ["Comando (a partir da <RAIZ>)", "Função"],
        [
            ("./sss-install.sh [--tipo DEV|PROD] [--force]",
             "Instalação limpa assistida em 1 comando a partir da pasta do pacote: valida "
             "SHA256SUMS, extrai aplicação/utilitários e gera toda a árvore instance/ (sem "
             "sobrescrever sem --force). SSS_AGENTES traz só os códigos dos agentes (padrão "
             "agente0001 agente0002; o formato nome:AMBIENTE é recusado com código 2); os "
             "ambientes de cada agente são definidos depois na tela Agentes por Ambiente."),
            ("bin/sss-ctl.sh status | start | stop | restart",
             "Controla todos os processos da raiz (web* e agente*; os ambientes de cada agente "
             "vêm do banco), carregando instance/env.sh automaticamente, e exibe a linha do "
             "health.txt."),
            ("bin/sss-ctl.sh cron show | install | remove",
             "Gera/instala/remove o bloco isolado do crontab da conta (keepalive @reboot e */5 + "
             "health.py)."),
            ("bin/sss-update.sh <pacote.tar.gz>",
             "Atualiza apenas o código (com pacote de retorno automático em var/update/) "
             "preservando instance/, var/ e scripts_ambiente/."),
            ("$PYTHON scripts/check_env.py --name <proc>",
             "Valida pré-requisitos, driver Oracle, conexão, locale e interpretadores antes da "
             "subida."),
            ("$PYTHON scripts/health.py --name agente0001",
             "Monitoração compatível com Nagios (0=OK, 1=WARNING, 2=CRITICAL): agentes saudáveis, "
             "fila vencida e espera máxima."),
            ("$PYTHON scripts/generate_sql.py --owner <o> --prefix tbsdev_|tbsprd_",
             "Gera os 6 scripts SQL 100% ASCII por prefixo (01_deploy, 02_rollback, aditivos "
             "04_add_exec_groups, 05_add_view_tech_docs, 06_add_script_input_access e "
             "99_validate — 12 oficiais em docs/sql/) para o DBA."),
        ],
        (7.2, 10.2),
        mono_cols=(0,),
        font_size=8.4,
    )

    doc.add_page_break()

    # ========================== SECAO 3 — MODELO DE DADOS E DER ==========================
    doc.add_heading("3. Modelo de Dados e Diagramas Entidade-Relacionamento (DER)", level=1)

    doc.add_heading("3.1 Convenções Oracle 11gR2+ e Invariantes do Esquema", level=2)
    add_bullets(doc, [
        ("Compatibilidade estrita 11gR2: ",
         "sem IDENTITY, sem FETCH FIRST/OFFSET (paginação via subquery ROWNUM), sem "
         "JSON_*/LATERAL e teto rigoroso "
         "de 30 caracteres em todos os identificadores físicos após expansão do prefixo (validado "
         "por sql_ident.py)."),
        ("Prefixo lógico vs. físico: ",
         "na documentação e nas mensagens de erro de constraint usa-se o prefixo lógico tbsss_*. "
         "No banco físico, "
         "o código aplica exclusivamente tbsdev_* (DEV) ou tbsprd_* (PROD)."),
        ("Versionamento congelado (SCHEMA_VERSION = 1): ",
         "o agente e o web verificam control.schema_version na subida e abortam com código 15 se "
         "divergir do código. "
         "Evoluções futuras incrementam SCHEMA_VERSION com migração em src/sss/cli/migrations/."),
        ("Colunas de registro (CR-006): ",
         "%d das %d tabelas possuem created_at, created_by, updated_at e updated_by (exceto "
         "audit, que tem apenas created_at, "
         "e control, que usa version_applied_at/version_applied_by). Operações técnicas "
         "(heartbeat, PID) "
         "não alteram updated_*." % (N_REG, len(tables))),
        ("Imutabilidade de chaves naturais referenciadas: ",
         "as triggers tr_*_env_bu (environments.name) e tr_*_usr_bu (users.login) bloqueiam "
         "alteração dessas colunas "
         "em UPDATE, protegendo a integridade das FKs que apontam para elas."),
        ("Banco Relacional Leve (Zero LOBs na Fase 5) e Disco Compartilhado: ",
         "após a migração de Upload (tbsss_upload_dirs), Saídas (SSS_OUTPUT_DIR em [storage] "
         "output_base_dir) e Logs de Execução "
         "(ticket_<id>_<PID>.log em [storage] log_base_dir) para 100% em disco compartilhado, a "
         "Fase 5 converteu schedules.params_json "
         "e tickets.submitted_params para VARCHAR2(4000 CHAR) (validado em caracteres e bytes "
         "UTF-8) e removeu a tabela filha de respostas, "
         "zerando colunas LOB no Oracle."),
        ("Catálogo em árvore e classificação obrigatória (tbsss_scripts): ",
         "script_group, category e stage são VARCHAR2(50 CHAR) NOT NULL com CHECK "
         "LENGTH(TRIM(...)) > 0 (recusando "
         "vazios ou > 50 chars em admin_scripts_service sem truncamento). Na web, "
         "ticket_service.routine_catalog_tree "
         "organiza a árvore de até 3 níveis (pulando vazios) para o componente catalogTree "
         "(catalog.js, com estado "
         "em sessionStorage, filtro rápido por situação e resumo no escopo RBAC). A ordem de "
         "exibição vem de tbsss_scripts.sort_order (NUMBER(5) DEFAULT 100, ck_tbsss_scr_sort 0 a "
         "99999; CR-041) pela chave única ticket_service.script_sort_key (sort_order, nome, id): "
         "cartões pela chave e ramos pelo menor sort_order que contêm; tickets/index "
         "usa tickets.js para "
         "ordenação client-side de 9 colunas (preservada em recargas do #auto-refresh)."),
        ("Agentes por Ambiente (tbsss_agent_envs, Etapa 2): ",
         "vínculo N:N entre código de agente e ambiente (uk_tbsss_aenv_code_env, FK para "
         "tbsss_environments), "
         "editado pela tela Agentes por Ambiente (MANAGE_AGENT_ENVS, auditoria AGENT_ENVS_UPDATE) "
         "e relido pelo agente "
         "a cada ciclo do orquestrador, sem reinício; tbsss_agents.environments só republica a "
         "lista atendida para o painel."),
        ("Credenciais de ambiente (tbsss_environments): ",
         "environment_user e environment_password_enc são opcionais e andam juntas "
         "(ck_tbsss_env_cred: as duas nulas, "
         "ou as duas preenchidas com o token iniciado por enc1:); a senha em claro nunca é "
         "gravada."),
        ("Parâmetros Compartilhados (tbsss_param_records): ",
         "registros group_code + val_01..val_10 (até 500 caracteres, sem pipe, CR, LF ou "
         "controle) exportados pelo agente "
         "para params.csv delimitado por |; reativação audita ACTIVATE e a exclusão física audita "
         "DELETE (README §4.4)."),
        ("Configurações no banco (tbsss_settings, CR-040): ",
         "parâmetros operacionais em escopo GLOBAL, agente* ou web*, editados na tela "
         "Configurações (MANAGE_SETTINGS, auditoria SETTINGS_UPDATE) e relidos sem reiniciar; "
         "sem cadastro, vigora o padrão de settings_catalog.py."),
        ("Grupos de execução (CR-042): ",
         "tbsss_exec_groups, tbsss_exec_group_steps, tbsss_group_runs e tbsss_group_run_steps "
         "encadeiam tickets comuns passo a passo (avançados pelo agente em "
         "scheduler/group_advance.py com FOR UPDATE SKIP LOCKED e auditoria GROUP_RUN_*)."),
        ("Entradas de Scripts (pasta exclusiva em disco): ",
         "sem tabela extra no Oracle: cada script possui pasta física "
         "<input_base_dir>/script_<id>/ (0750, sem criar SSS_ENTRADA_* em tbsss_upload_dirs), "
         "operada em platform/input_area.py + services/script_inputs_service.py + "
         "controllers/inputs.py (permissão SCRIPT_INPUT_ACCESS, aditivo "
         "06_add_script_input_access) e entregue em SSS_SCRIPT_INPUT_DIR no sss_context.env."),
        ("Índice da Fila (CR-013): ",
         "a seleção de candidatos de tickets lê a janela do índice baseado em função "
         "ix_tbsss_tck_queue "
         "em (status, environment, priority, GREATEST(scheduled_at, created_at), id, script_id). "
         "Toda FK possui índice líder."),
    ])

    doc.add_heading("3.2 DER Macro — Visão Geral das %d Tabelas" % len(tables), level=2)
    add_diagram(
        doc,
        "02_der_macro.png",
        "DER Macro — Panorama consolidado das %d tabelas, 4 domínios funcionais, chaves e %d "
        "relacionamentos FK" % (len(tables), total_fks),
        max_w_cm=17.2,
        max_h_cm=13.5,
    )

    doc.add_heading("3.3 Matriz Completa das %d Foreign Keys" % total_fks, level=2)
    fk_rows = []
    for tname in order:
        for fk in tables[tname]["fks"]:
            card = "N : 1 (autorrelacionamento)" if tname == fk["ref_table"] else "N : 1"
            fk_rows.append((
                "tbsss_" + tname,
                fk["col"],
                "tbsss_" + fk["ref_table"] + "(" + fk["ref_col"] + ")",
                card,
                fk["name"],
            ))
    add_table(
        doc,
        ["Tabela Origem (N)",
         "Coluna FK", "Tabela Referenciada (1)", "Cardinalidade", "Constraint (lógica)"],
        fk_rows,
        (3.5, 2.8, 4.1, 2.8, 4.2),
        mono_cols=(0, 1, 2, 4),
        font_size=7.9,
    )

    doc.add_page_break()
    doc.add_heading("3.4 DERs Detalhados por Domínio Funcional", level=2)
    doc.add_paragraph(
        "Os quatro diagramas a seguir detalham todas as colunas, tipos Oracle abreviados "
        "(V2=VARCHAR2, NUM=NUMBER, "
        "'c'=CHAR, '?'=aceita NULL), badges de chave (PK, FK, UK) e relacionamentos de cada "
        "domínio."
    )

    add_diagram(doc,
                "03_der_dominio_rbac.png",
                "DER Detalhado — Domínio 1: Identidade, Perfis e Controle de Acesso (RBAC — 7 "
                "tabelas)", max_w_cm=17.2, max_h_cm=11.0)
    add_diagram(doc,
                "04_der_dominio_catalogo.png",
                "DER Detalhado — Domínio 2: Catálogo de Scripts, Homologação e Parâmetros (5 "
                "tabelas)", max_w_cm=17.2, max_h_cm=10.0)
    doc.add_page_break()
    add_diagram(doc,
                "05_der_dominio_execucao.png",
                "DER Detalhado — Domínio 3: Agendamentos, Fila de Tickets, Agentes e Grupos de "
                "Execução (8 tabelas)", max_w_cm=17.2, max_h_cm=13.2)
    add_diagram(doc,
                "06_der_dominio_upload_auditoria.png",
                "DER Detalhado — Domínio 4: Diretórios de Upload, Configurações (CR-040), "
                "Auditoria e Controle de Esquema (4 tabelas)", max_w_cm=17.2, max_h_cm=10.5)

    doc.add_page_break()

    # ====================== SECAO 4 — DICIONARIO COMPLETO DAS TABELAS ======================
    doc.add_heading("4. Dicionário de Dados Completo (%d Tabelas)" % len(tables), level=1)
    doc.add_paragraph(
        "Especificação exaustiva de cada uma das %d tabelas extraída diretamente do DDL de "
        "implantação "
        "(01_deploy_sss_<owner>_<prefixo>.sql) e dos metadados de ddl_builder.py." % len(tables)
    )

    for idx_t, tname in enumerate(order, 1):
        tm = tables[tname]
        dom_label = TABLE_DOMAIN_LABEL.get(tname, "")
        t_desc = tbl_comments.get(tname, "")
        doc.add_heading("4.%d tbsss_%s  (%s)" % (idx_t, tname, dom_label), level=2)
        if t_desc:
            p_desc = doc.add_paragraph(t_desc)
            p_desc.paragraph_format.space_after = Pt(3)

        # Quadro resumo de metadados da tabela
        uk_txt = "; ".join(["%s (%s)" % (u["name"],
                                         ", ".join(u["cols"])) for u in tm["uks"]]) or "—"
        fk_txt = "; ".join(["%s → tbsss_%s(%s)" % (f["col"], f["ref_table"], f["ref_col"])
                            for f in tm["fks"]]) or "—"
        ix_txt = "; ".join(["%s (%s)" % (ix["name"], ix["expr"]) for ix in tm["indexes"]]) or "—"
        trg_txt = ", ".join(tm["triggers"]) or "—"
        add_table(
            doc,
            ["Propriedade", "Detalhe"],
            [
                ("Nome Físico (DEV / PROD)", "tbsdev_%s  /  tbsprd_%s" % (tname, tname)),
                ("PK / Sequence",
                 "PK (%s)  |  Sequence: %s" % (", ".join(tm["pks"]), tm["seq"] or "—")),
                ("Triggers", trg_txt),
                ("Unique Keys (UK)", uk_txt),
                ("Foreign Keys (FK)", fk_txt),
                ("Índices Explícitos", ix_txt),
            ],
            (4.2, 13.2),
            mono_cols=(1,),
            font_size=8.0,
        )

        # Tabela de colunas
        pk_set = set(tm["pks"])
        fk_map = {f["col"]: "FK→tbsss_%s(%s)" % (f["ref_table"], f["ref_col"]) for f in tm["fks"]}
        uk_set = set()
        for u in tm["uks"]:
            uk_set.update(u["cols"])
        c_comm = col_comments.get(tname, {})

        col_rows = []
        for c in tm["cols"]:
            tags = []
            if c["name"] in pk_set:
                tags.append("PK")
            if c["name"] in fk_map:
                tags.append(fk_map[c["name"]])
            if c["name"] in uk_set and c["name"] not in pk_set:
                tags.append("UK")
            if c["default"]:
                tags.append("DEF " + c["default"])
            desc = c_comm.get(c["name"], "")
            if not desc:
                if c["name"] == "created_at":
                    desc = "Data/hora de criação do registro (SYSDATE)."
                elif c["name"] == "created_by":
                    desc = "Login ou ator SYSTEM:<id> criador do registro."
                elif c["name"] == "updated_at":
                    desc = "Data/hora da última alteração de negócio."
                elif c["name"] == "updated_by":
                    desc = "Login ou ator da última alteração de negócio."
            col_rows.append((
                c["name"],
                c["type"],
                "NÃO" if c["not_null"] else "SIM",
                "; ".join(tags) or "—",
                desc or "—",
            ))

        add_table(
            doc,
            ["Coluna", "Tipo Oracle", "Nulo?", "Chaves / Padrão", "Descrição"],
            col_rows,
            (3.1, 2.7, 1.1, 3.6, 6.9),
            mono_cols=(0, 1, 3),
            font_size=7.8,
        )

    doc.add_page_break()

    # ==================== SECAO 5 — MOTOR, SEGURANCA E OBSERVABILIDADE ====================
    doc.add_heading("5. Motor de Execução, Concorrência, Segurança e Observabilidade", level=1)

    doc.add_heading("5.1 Ciclo do Agente (scheduler_loop.py) e Controle de Concorrência", level=2)
    add_bullets(doc, [
        ("Thread única e orçamento do laço: ",
         "o agente é single-thread (obrigatório porque preexec_fn não é thread-safe). Nenhuma "
         "operação bloqueia "
         "com sleep longo; prazos internos usam time.monotonic(), enquanto regras de negócio e "
         "agendamentos usam SYSDATE do Oracle."),
        ("Heartbeat, Fencing e NODE_OFFLINE: ",
         "tempos fixos desde o CR-032: heartbeat_interval_s = 10 s, fence_timeout_s = 90 s (sem "
         "confirmar heartbeat "
         "o agente encerra execuções locais e entra em FENCED), node_offline_timeout_s = 180 s "
         "(outro agente marca "
         "tickets órfãos como NODE_OFFLINE via FOR UPDATE SKIP LOCKED)."),
        ("Ambientes atendidos (Etapa 2): ",
         "a cada ciclo (orchestrator_interval_s = 10 s) o agente relê em tbsss_agent_envs os "
         "ambientes vinculados ao seu código; "
         "falha na releitura mantém a última lista válida. [agent] environments no config.ini é "
         "recusada na subida (código 11)."),
        ("Claim atômico e limites: ",
         "a reserva do ticket lê candidatos pelo índice ix_tbsss_tck_queue, verifica limite "
         "global do agente "
         "(max_parallel_jobs) e por script/ambiente (scripts.max_parallel_env), e executa UPDATE "
         "condicional "
         "conferindo rowcount == 1."),
        ("Spawn isolado (os_platform.start_process): ",
         "subprocess.Popen(argv, shell=False, start_new_session=True, close_fds=True, "
         "stdin=DEVNULL, stdout=log_fd, "
         "stderr=STDOUT, preexec_fn=_child_limits) com child_umask configurável (padrão 0027) e "
         "python_isolated=false "
         "por padrão (extra_path, /usr/local/bin e $ORACLE_HOME/bin no PATH). Proibido PIPE, "
         "execução por shell ou sudo."),
        ("Contexto de execução (sss_context.env) e upload_dirs.env do agente: ",
         "os diretórios ativos de tbsss_upload_dirs são resolvidos contra [storage] "
         "shared_base_dir e validados "
         "exclusivamente na inicialização e no laço periódico do agente (upload_dirs_sync.py, "
         "intervalo "
         "upload_dirs_sync_interval_seconds (tela Configurações), padrão 30 s — sem consulta ao "
         "banco por "
         "ticket). Quando há alteração "
         "real de conteúdo (SHA-256), o agente grava backup do conteúdo anterior em "
         "var/<agent_id>/.bkp/"
         "upload_dirs_AAAAMMDD_HHMMSS_<pid>.env (0600, abortando a troca com ERROR se .bkp/ "
         "falhar e mantendo até "
         "upload_dirs_max_backups (tela Configurações) = 100 por timestamp do nome + mtime) e "
         "substitui "
         "var/<agent_id>/upload_dirs.env "
         "atomicamente via temporário + os.replace (0600). Antes do spawn, grava "
         "<SSS_WORK_DIR>/sss_context.env (0600, "
         "shlex.quote) com metadados, SSS_WORK_DIR, SSS_OUTPUT_DIR e SSS_UPLOAD_DIRS_FILE. No "
         "os.environ do filho vão apenas "
         "variáveis base de SO/Oracle, SSS_CONTEXT_FILE e parâmetros SENSITIVE='Y' (nunca "
         "gravados em disco)."),
        ("Retenção de SSS_WORK_DIR e Saídas/Logs 100% em disco compartilhado (Fases 2 a 5): ",
         "SSS_WORK_DIR (var/<agent_id>/works/ticket_<id>/, incluindo exec/ e sss_context.env) é "
         "preservado após a "
         "conclusão do ticket e expurgado periodicamente conforme "
         "work_dir_retention_days (tela Configurações, padrão 365 dias), "
         "nunca removendo pastas de tickets ativos ou com marcador .sss_spawn. Da mesma forma, "
         "SSS_OUTPUT_DIR "
         "(<output_base_dir>/<ambiente>/<script>/AAAA/MM/DD/HH/MI/ticket_<id>/, na pasta de "
         "[storage] output_base_dir ou, vazia, var/outputs; CR-040, D-C6a) permanece diretamente "
         "em disco compartilhado "
         "sem compactação nem BLOB "
         "(pastas vazias são removidas ao encerrar via executor.cleanup_empty_output_dir), com "
         "expurgo periódico "
         "conforme output_retention_days (tela Configurações) (padrão 730 dias / 2 anos) via "
         "executor.purge_expired_output_dirs. "
         "Os logs de execução "
         "(<log_dir>/<ambiente>/<script>/AAAA/MM/DD/HH/MI/ticket_<id>_<PID>.log, 0600, "
         "precedência [logging] log_dir -> [storage] log_base_dir -> var/logs) também permanecem "
         "exclusivamente em disco "
         "compartilhado sem gravação no Oracle, com leitura fatiada e mascaramento em tempo real "
         "via log_area.py/ticket_masker "
         "e expurgo periódico conforme log_retention_days (tela Configurações) (padrão 730 dias) "
         "via "
         "executor.purge_expired_log_dirs. "
         "Na web, output_area.py e output_browse_service/ticket_service servem arquivo individual "
         "e .zip em streaming "
         "direto do disco (com fallback <slug> para scripts renomeados/removidos e aviso sem erro "
         "500 se a pasta base "
         "estiver ausente). O módulo Upload opera 100% em disco com upload_area.py (streaming "
         "multipart até upload_max_size_mb=15360, "
         ".sss_upload_tmp.<uuid> + os.replace com modo explícito 0640 para arquivos e 0750 para "
         "pastas mesmo sob umask 077, "
         "suporte a symlinks seguros sinalizados via Entry.is_link com proteção contra "
         "ciclos/diretórios restritos e exclusão "
         "apenas do atalho via os.unlink). No cadastro administrativo "
         "(admin_upload_dirs_service), pastas inexistentes em "
         "caminho gravável passam por confirmação em 2 etapas (confirm_create) com criação "
         "automática (0750), de forma independente do cadastro de scripts (CODE até 500 chars)."),
        ("Módulo Entradas de Scripts (SCRIPT_INPUT_ACCESS — 100% em disco): ",
         "input_area.py e script_inputs_service.py operam exclusivamente sobre "
         "<input_base_dir>/script_<id>/ (padrão var/inputs/script_<id>/, 0750), criada "
         "idempotentemente no cadastro/edição do script e garantida pelo agente antes do spawn "
         "(exportada como SSS_SCRIPT_INPUT_DIR no sss_context.env, sem definir SSS_INPUT_DIR e "
         "sem criar registros automáticos em tbsss_upload_dirs). Impõe escopo de scripts ativos "
         "por perfil (HTTP 404 para script fora do perfil ou inativo), gravação atômica "
         "(.sss_upload_tmp.<uuid> + os.replace, 0640, teto upload_max_size_mb), limite de 20 "
         "níveis, bloqueio estrito de path traversal e symlinks na listagem/download/zip e "
         "auditoria SCRIPT_INPUT_MKDIR, SCRIPT_INPUT_UPLOAD, SCRIPT_INPUT_DOWNLOAD e "
         "SCRIPT_INPUT_DELETE na entidade tbsss_scripts."),
        ("Módulo Arquivos de Scripts (MANAGE_SCRIPT_FILES — 100% em disco): ",
         "script_area.py e script_files_service.py operam diretamente sobre [storage] "
         "script_base_dir (padrão "
         "scripts_ambiente/, zero tabelas novas no Oracle) com upload múltiplo atômico "
         "tudo-ou-nada (Decisão 2A: "
         "conflito sem confirmação recusa todo o lote sem gravação parcial; "
         ".sss_upload_tmp.<uuid> com "
         "O_EXCL | O_NOFOLLOW + os.replace; teto script_upload_max_size_mb (tela Configurações) "
         "= 1024 MiB), "
         "permissão "
         "mínima 0750 (preservando modos maiores na sobrescrita), backup automático em "
         "<dir>/.bkp/<arquivo>.AAAAMMDD_HHMMSS "
         "com modal de restauração (preservando backup da versão vigente), visualizador somente "
         "texto (até 512 KiB), "
         "bloqueio de exclusão para arquivos/pastas com script ativo, validação física na "
         "reativação dentro de "
         "script_base_dir (Decisão 1A), bloqueio de sobrescrita de symlink mesmo com confirmação "
         "(Decisão 3A) + "
         "exclusão via os.unlink() preservando o alvo e auditoria SCRIPT_FILE_* "
         "(entity=scripts_ambiente) com SHA-256."),
    ])

    doc.add_heading("5.2 Arquitetura de Segurança", level=2)
    add_table(
        doc,
        ["Camada", "Mecanismo implementado"],
        [
            ("Senhas e Sessão",
             "PBKDF2-HMAC-SHA256 (sal 16 bytes, 200.000 iterações, hmac.compare_digest); cookie "
             "assinado sem sessão em disco; session_epoch revoga sessões antigas na "
             "troca/bloqueio/alteração de perfil."),
            ("Proteção Web",
             "Token CSRF em todo POST e cabeçalho X-CSRF-Token em fetch; limite de corpo 413 "
             "antes da leitura; validação de Origin/Referer; CSP estrita sem script/style inline "
             "e zero CDN."),
            ("Autorização (RBAC)",
             "%d funcionalidades revalidadas no servidor em toda requisição (require_login, "
             "require_func); sem UPLOAD_ACCESS o módulo Upload responde HTTP 403 e respeita flags "
             "ALLOW_UPLOAD/ALLOW_DOWNLOAD/ALLOW_DELETE; sem SCRIPT_INPUT_ACCESS a tela Entradas "
             "de Scripts responde HTTP 403 (e 404 para script inativo ou fora do perfil); sem "
             "MANAGE_SCRIPT_FILES, MANAGE_AGENT_ENVS, MANAGE_SETTINGS, MANAGE_EXEC_GROUPS ou "
             "VIEW_TECH_DOCS as rotas correspondentes respondem HTTP 403; recursos fora de escopo "
             "de ambiente/script respondem HTTP 404." % N_FEATURES),
            ("Credenciais de Ambiente",
             "Senha do ambiente cifrada pelo web com [crypto] master_key no envelope enc1: "
             "(VARCHAR2(4000 CHAR)); somente o agente decifra em memória e registra a senha no "
             "masking antes de qualquer log; senha e token nunca vão para UI, auditoria, log ou "
             "sss_context.env. Sem master_key, web e agente usam DEFAULT_CRYPTO_MASTER_KEY com "
             "WARN; em servidor compartilhado (3067, PROD) configure chave própria."),
            ("Proteção SQL",
             "100% binds nomeados (:param); identificadores dinâmicos restritos a sql_ident; "
             "mensagens ORA-/DPI-/DPY- e stack traces nunca são exibidos na tela."),
            ("Segredos e Mascaramento",
             "instance/secrets.cfg (recomendado 0600; exige permissão mínima de leitura os.R_OK "
             "na inicialização; scripts também exigem apenas leitura mínima os.R_OK); masking.py "
             "mascara todo segredo carregado e todo parâmetro sensitive='Y' em logs, comando "
             "exibido e alertas."),
        ],
        (3.8, 13.6),
        font_size=8.6,
    )

    doc.add_heading("5.3 Observabilidade, Logs e Portões de Qualidade", level=2)
    add_bullets(doc, [
        ("Caminho padrão de logs (log_paths.py): ",
         "aplicação em "
         "<log_dir>/internal/app/<instância>/AAAA/MM/DD/HH/MI/<log_name>_<PID>[_<n>].log (rotação "
         "por tamanho); "
         "execução em <log_dir>/<ambiente>/<pasta_script>/AAAA/MM/DD/HH/MI/ticket_<id>_<PID>.log "
         "(padrão log_base_dir=var/logs, retenção 730d)."),
        ("Portões automatizados (CI local / Makefile): ",
         "make lint (flake8 99 colunas, zero achados), make type-check (mypy estrito), make "
         "test-all (2.000+ testes unittest), make test-mutation-docs (40/40 mortos, 0 "
         "sobreviventes para CR-043/CR-044), make test-architecture (camadas, compatibilidade "
         "Python 3.6, SQL 11gR2, frontend hermético, dívida de qualidade decrescente) e make "
         "test-matrix (Python 3.6.0, 3.6.8, 3.6.15 e 3.13.2)."),
    ])

    add_callout(
        doc,
        "Referências Complementares no Repositório",
        "• README.md — Especificação normativa de negócio, dados e algoritmos.\n"
        "• AGENTS.md — Regras obrigatórias de engenharia, compatibilidade Python 3.6 e SQL "
        "11gR2.\n"
        "• docs/DEPLOYMENT.md e docs/DEPLOYMENT-SERVER.md — Guias normativos de implantação e "
        "operação.\n"
        "• docs/manual/SSS_Manual_do_Usuario.docx — Manual ilustrado do usuário final (figuras "
        "reais da homologação de 24/12/2026 + Guia Técnico).\n"
        "• docs/manual/SSS_Manual_Casos_de_Teste_Manuais_DEV.docx — Roteiro passo a passo de "
        "homologação manual em DEV (%d casos na sequência + Caso Extra CT-48).\n"
        "• %s — Evidências oficiais (%s).\n"
        "• docs/sql/ — 12 scripts SQL oficiais 11gR2 (01_deploy, 02_rollback, aditivos 04/05/06 "
        "e 99_validate para tbsdev_ e tbsprd_) gerados via make sql-all."
        % (N_CASOS, EVIDENCIA_DOCX, HOMOLOGACAO),
        fill="EEF8F5",
        accent="1D6A5C",
    )

    os.makedirs(os.path.dirname(OUT_DOCX), exist_ok=True)
    doc.save(OUT_DOCX)
    print("GERADO: %s | diagramas: %d | tabelas_ddl: %d | tamanho: %.2f MB" % (
        OUT_DOCX, DIAG_NUM, len(order), os.path.getsize(OUT_DOCX) / (1024.0 * 1024.0)
    ))


if __name__ == "__main__":
    main()
