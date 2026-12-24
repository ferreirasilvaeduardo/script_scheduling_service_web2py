# -*- coding: utf-8 -*-
"""Gera o Manual do Usuario ilustrado em Word (.docx) com capturas reais da homologacao automatica.

As capturas vem da pasta de evidencias da rodada (EVID_DIR, ou SSS_MANUAL_EVIDENCE_DIR) e a
referencia
"Fig. N" de cada legenda segue a numeracao do documento de evidencias (ORDEM do
build_evidence_docx.py e
ordem das figuras no results.json).
"""
import json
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
from sss.persistence import ddl_builder  # noqa: E402

EVID_DIR = os.environ.get("SSS_MANUAL_EVIDENCE_DIR") or os.path.join(
    REPO, "dev", "others", "homologation", "evidence_20261224")
# Documento de evidencias da rodada usada nas figuras (docs/homologation)
EVIDENCIA_DOCX = "docs/homologation/SSS_Homologation_Evidence_2026-12-24.docx"
EVIDENCIA_RESUMO = "51 casos · 919/919 OK · 188 telas · DEV local, homologação minuciosa"
N_FEATURES = len(ddl_builder.FEATURE_CATALOG)


def _evidence_fig_refs():
    """Arquivo da captura -> numero da figura no documento de evidencias da rodada."""
    with open(os.path.join(REPO,
                           "dev", "others", "homologation", "tools", "build_evidence_docx.py"),
              encoding="utf-8") as fh:
        m = re.search(r"^ORDEM = (\[.*?\])", fh.read(), re.S | re.M)
    ordem = re.findall(r'"([A-Z0-9-]+)"', m.group(1))  # codigos de caso, na ordem da lista
    with open(os.path.join(EVID_DIR, "results.json"), encoding="utf-8") as fh:
        res = json.load(fh)
    refs, n = {}, 0
    for case in ordem:
        for fig in res.get(case, {}).get("figures", []):
            n += 1
            refs[fig["file"]] = "Fig. %d" % n
    return refs


FIG_REFS = _evidence_fig_refs()
OUT_DOCX = os.path.join(REPO, "docs", "manual", "SSS_Manual_do_Usuario.docx")

# Paleta oficial SSS (README §2.4)
ROXO = RGBColor(0x5F, 0x06, 0x84)
ROXO_ESCURO = RGBColor(0x4A, 0x0A, 0x64)
TEAL = RGBColor(0x2F, 0x7D, 0x6D)
CINZA_TEXTO = RGBColor(0x22, 0x22, 0x22)
CINZA_SUAVE = RGBColor(0x55, 0x55, 0x55)
BRANCO = RGBColor(0xFF, 0xFF, 0xFF)


def png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    return struct.unpack(">II", head[16:24])


def set_cell_shading(cell, hex_color):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tcpr.append(shd)


def set_cell_margins(cell, top=80, bottom=80, left=120, right=120):
    tcpr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement("w:%s" % side)
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcpr.append(tcMar)


def set_table_borders(table, color="D0C4D8", sz="4"):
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


def set_col_widths(table, widths_cm):
    table.autofit = False
    for row in table.rows:
        for i, w in enumerate(widths_cm):
            row.cells[i].width = Cm(w)


def add_page_number_footer(section):
    footer = section.footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r1 = p.add_run("Script Scheduling Service (SSS) — Manual do Usuário   |   Página ")
    r1.font.size = Pt(8.5)
    r1.font.color.rgb = CINZA_SUAVE
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    r2 = p.add_run()
    r2.font.size = Pt(8.5)
    r2.font.color.rgb = CINZA_SUAVE
    r2._r.append(fld)


def add_running_header(section):
    header = section.header
    p = header.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    r = p.add_run("Script Scheduling Service (SSS) — Guia Prático e Manual de Operação")
    r.font.size = Pt(8.5)
    r.font.color.rgb = CINZA_SUAVE


def add_toc(doc):
    p = doc.add_paragraph()
    run = p.add_run()
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), 'TOC \\o "1-3" \\h \\z \\u')
    run._r.append(fld)
    note = doc.add_paragraph()
    rn = note.add_run(
        "Dica no Word: se o sumário aparecer vazio ao abrir o arquivo pela primeira vez, "
        "clique com o botão direito sobre ele e selecione \"Atualizar campo\"."
    )
    rn.italic = True
    rn.font.size = Pt(9)
    rn.font.color.rgb = CINZA_SUAVE


def add_callout(doc, title, body, fill_hex="F5EFF8", border_hex="5F0684"):
    t = doc.add_table(rows=1, cols=1)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = t.rows[0].cells[0]
    cell.width = Cm(17.0)
    set_cell_shading(cell, fill_hex)
    set_cell_margins(cell, top=110, bottom=110, left=180, right=150)
    tcpr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for edge in ("top", "bottom", "right"):
        el = OxmlElement("w:%s" % edge)
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "E3D9EA")
        borders.append(el)
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), "24")
    left.set(qn("w:space"), "0")
    left.set(qn("w:color"), border_hex)
    borders.append(left)
    tcpr.append(borders)

    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(2)
    r_title = p.add_run(title + "\n")
    r_title.bold = True
    r_title.font.size = Pt(9.5)
    r_title.font.color.rgb = ROXO_ESCURO
    r_body = p.add_run(body)
    r_body.font.size = Pt(9.5)
    r_body.font.color.rgb = CINZA_TEXTO
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def add_code_block(doc, text):
    t = doc.add_table(rows=1, cols=1)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = t.rows[0].cells[0]
    cell.width = Cm(17.0)
    set_cell_shading(cell, "F4F5F7")
    set_cell_margins(cell, top=100, bottom=100, left=150, right=150)
    set_table_borders(t, color="D6D9DF", sz="4")
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.1
    r = p.add_run(text)
    r.font.name = "Consolas"
    r.font.size = Pt(8.5)
    r.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def add_styled_table(doc, headers, rows, widths_cm):
    t = doc.add_table(rows=1, cols=len(headers))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_borders(t)
    hdr_cells = t.rows[0].cells
    for i, h in enumerate(headers):
        set_cell_shading(hdr_cells[i], "4A0A64")
        set_cell_margins(hdr_cells[i], top=90, bottom=90, left=100, right=100)
        p = hdr_cells[i].paragraphs[0]
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(h)
        r.bold = True
        r.font.size = Pt(9)
        r.font.color.rgb = BRANCO
    for idx, row_vals in enumerate(rows):
        cells = t.add_row().cells
        bg = "FAF7FC" if idx % 2 == 1 else "FFFFFF"
        for i, val in enumerate(row_vals):
            set_cell_shading(cells[i], bg)
            set_cell_margins(cells[i], top=75, bottom=75, left=100, right=100)
            p = cells[i].paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(val)
            r.bold = (i == 0)
            r.font.size = Pt(9)
            r.font.color.rgb = CINZA_TEXTO
    set_col_widths(t, widths_cm)
    doc.add_paragraph().paragraph_format.space_after = Pt(3)
    return t


def add_routine_header(doc, objetivo, menu_path):
    t = doc.add_table(rows=2, cols=2)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_borders(t, color="D6C8E0", sz="4")
    pairs = [("Objetivo", objetivo), ("Caminho no Menu", menu_path)]
    for idx, (k, v) in enumerate(pairs):
        cells = t.rows[idx].cells
        set_cell_shading(cells[0], "EFE7F3")
        set_cell_shading(cells[1], "FFFFFF")
        set_cell_margins(cells[0], top=75, bottom=75, left=110, right=110)
        set_cell_margins(cells[1], top=75, bottom=75, left=110, right=110)
        p0 = cells[0].paragraphs[0]
        p0.paragraph_format.space_after = Pt(0)
        r0 = p0.add_run(k)
        r0.bold = True
        r0.font.size = Pt(9.5)
        r0.font.color.rgb = ROXO_ESCURO
        p1 = cells[1].paragraphs[0]
        p1.paragraph_format.space_after = Pt(0)
        r1 = p1.add_run(v)
        r1.font.size = Pt(9.5)
        r1.font.color.rgb = CINZA_TEXTO
    set_col_widths(t, (3.6, 13.4))
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def add_bullets(doc, items):
    for item in items:
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(3)
        if isinstance(item, tuple):
            lead, rest = item
            r1 = p.add_run(lead)
            r1.bold = True
            r1.font.size = Pt(9.8)
            r2 = p.add_run(rest)
            r2.font.size = Pt(9.8)
        else:
            r = p.add_run(item)
            r.font.size = Pt(9.8)


def add_steps(doc, items):
    for idx, item in enumerate(items, 1):
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Cm(0.6)
        p.paragraph_format.first_line_indent = Cm(-0.45)
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(3.5)
        rn = p.add_run("%d. " % idx)
        rn.bold = True
        rn.font.size = Pt(9.8)
        rn.font.color.rgb = ROXO_ESCURO
        if isinstance(item, tuple):
            lead, rest = item
            r1 = p.add_run(lead)
            r1.bold = True
            r1.font.size = Pt(9.8)
            r2 = p.add_run(rest)
            r2.font.size = Pt(9.8)
        else:
            r = p.add_run(item)
            r.font.size = Pt(9.8)


FIG_COUNTER = 0


def add_screenshot(doc, filename, caption, evid_fig_ref=None, max_w_cm=16.0, max_h_cm=12.5):
    global FIG_COUNTER
    FIG_COUNTER += 1
    full_path = os.path.join(EVID_DIR, filename)
    if not os.path.isfile(full_path):
        raise FileNotFoundError("Imagem nao encontrada: %s" % full_path)

    w_px, h_px = png_size(full_path)
    aspect = float(h_px) / float(w_px)
    width_cm = max_w_cm
    if width_cm * aspect > max_h_cm:
        width_cm = max_h_cm / aspect

    # Moldura limpa em tabela 1x1 para destacar a captura de tela
    t = doc.add_table(rows=1, cols=1)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_borders(t, color="C7C7D1", sz="6")
    cell = t.rows[0].cells[0]
    cell.width = Cm(min(16.8, width_cm + 0.4))
    set_cell_margins(cell, top=60, bottom=60, left=60, right=60)
    set_cell_shading(cell, "FFFFFF")
    p_img = cell.paragraphs[0]
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_before = Pt(0)
    p_img.paragraph_format.space_after = Pt(0)
    p_img.paragraph_format.keep_with_next = True
    p_img.add_run().add_picture(full_path, width=Cm(width_cm))

    p_cap = doc.add_paragraph()
    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap.paragraph_format.space_before = Pt(3)
    p_cap.paragraph_format.space_after = Pt(9)
    evid_fig_ref = FIG_REFS.get(filename)
    ref_suffix = (" (Homologação: %s)" % evid_fig_ref) if evid_fig_ref else ""
    r_num = p_cap.add_run("Figura %d — " % FIG_COUNTER)
    r_num.bold = True
    r_num.font.size = Pt(8.8)
    r_num.font.color.rgb = ROXO_ESCURO
    r_txt = p_cap.add_run(caption + ref_suffix)
    r_txt.italic = True
    r_txt.font.size = Pt(8.8)
    r_txt.font.color.rgb = CINZA_SUAVE


def add_section_banner(doc, part_label, title):
    p_part = doc.add_paragraph()
    p_part.paragraph_format.space_before = Pt(6)
    p_part.paragraph_format.space_after = Pt(1)
    p_part.paragraph_format.keep_with_next = True
    rp = p_part.add_run(part_label.upper())
    rp.bold = True
    rp.font.size = Pt(10)
    rp.font.color.rgb = TEAL
    h = doc.add_heading(title, level=1)
    h.paragraph_format.space_before = Pt(0)
    h.paragraph_format.space_after = Pt(8)
    return h


def main():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.top_margin = Cm(2.0)
    sec.bottom_margin = Cm(2.0)
    sec.left_margin = Cm(2.0)
    sec.right_margin = Cm(2.0)
    sec.different_first_page_header_footer = True

    add_running_header(sec)
    add_page_number_footer(sec)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10)
    normal.font.color.rgb = CINZA_TEXTO
    normal.paragraph_format.space_after = Pt(4)
    normal.paragraph_format.line_spacing = 1.15

    for hname, size_pt in (("Heading 1", 16), ("Heading 2", 13), ("Heading 3", 11)):
        hs = doc.styles[hname]
        hs.font.name = "Calibri"
        hs.font.size = Pt(size_pt)
        hs.font.color.rgb = ROXO_ESCURO
        hs.paragraph_format.keep_with_next = True

    # ========================== CAPA ==========================
    p_brand = doc.add_paragraph()
    p_brand.paragraph_format.space_before = Pt(28)
    p_brand.paragraph_format.space_after = Pt(6)
    rb = p_brand.add_run("SCRIPT SCHEDULING SERVICE (SSS)")
    rb.bold = True
    rb.font.size = Pt(13)
    rb.font.color.rgb = TEAL

    p_title = doc.add_paragraph()
    p_title.paragraph_format.space_before = Pt(0)
    p_title.paragraph_format.space_after = Pt(10)
    rt = p_title.add_run("Manual do Usuário e Guia Prático de Operação")
    rt.bold = True
    rt.font.size = Pt(26)
    rt.font.color.rgb = ROXO

    p_sub = doc.add_paragraph()
    p_sub.paragraph_format.space_after = Pt(18)
    rs = p_sub.add_run(
        "Guia ilustrado de integração, treinamento e operação diária no navegador, baseado nas "
        "telas e casos homologados (Fases 1 a 5 + Arquivos de Scripts, Entradas de Scripts, "
        "Parâmetros Compartilhados, Agentes por Ambiente, Configurações, Grupos de Execução e "
        "Documentação na Tela — Upload, Entradas, Saídas, Logs e Scripts 100% em disco "
        "compartilhado)."
    )
    rs.font.size = Pt(12)
    rs.font.color.rgb = CINZA_SUAVE

    # Imagem de capa (Painel inicial do SSS)
    add_screenshot(
        doc,
        "CT-02_1.png",
        "Visão geral da interface web do SSS após autenticação no ambiente DEV",
        max_w_cm=15.8,
        max_h_cm=10.5,
    )

    add_styled_table(
        doc,
        ["Campo", "Informação"],
        [
            ("Sistema",
             "Script Scheduling Service (SSS) — Versão 1.0.0-dev (Fases 1 a 5 + Arquivos de "
             "Scripts, Entradas de Scripts, Parâmetros Compartilhados, Agentes por Ambiente, "
             "Configurações, Grupos de Execução e Documentação na Tela: sss_context.env, Upload, "
             "Entradas, Saídas, Logs e Scripts em disco e zero LOBs; %d funcionalidades)"
             % N_FEATURES),
            ("Público-alvo",
             "Novos integrantes da equipe, operadores, administradores e autores de scripts"),
            ("Base de homologação", "%s (%s)" % (EVIDENCIA_DOCX, EVIDENCIA_RESUMO)),
            ("Ambientes corporativos",
             "Servidor brtlvlty3067sl (10.129.164.55) via bastion Clone 7 (10.238.10.109) — "
             "portas 18000 (DEV) e 18001 (PROD)"),
            ("Convenção de instâncias",
             "Agentes iniciam obrigatoriamente com agente* e instâncias web com web* (web0001); "
             "os ambientes de cada agente são definidos na tela Agentes por Ambiente (padrão: "
             "agente0001 → GFPREPROD; agente0002 → CLONE1, CLONE2, CLONE6 e CLONE7)"),
        ],
        (4.8, 12.2),
    )

    doc.add_page_break()

    # ========================== SUMARIO ==========================
    doc.add_heading("Sumário", level=1)
    add_toc(doc)
    doc.add_page_break()

    # ========================== PARTE 1 ==========================
    add_section_banner(doc, "Parte 1", "Visão Geral e Conceitos Fundamentais")

    doc.add_heading("1.1 O que é o SSS", level=2)
    doc.add_paragraph(
        "O Script Scheduling Service (SSS) é o portal corporativo da equipe para executar, "
        "agendar "
        "e acompanhar rotinas automatizadas (scripts Python e Shell) nos servidores de forma "
        "segura, "
        "padronizada e auditável — sem precisar acessar cada servidor via terminal para disparar "
        "processamentos do dia a dia."
    )
    doc.add_heading("Arquitetura simplificada", level=3)
    doc.add_paragraph(
        "O funcionamento do SSS se apoia em três componentes independentes coordenados pelo Banco "
        "Oracle:"
    )
    add_code_block(
        doc,
        "  [ Seu Navegador ]\n"
        "         |\n"
        "         v  (HTTP local via Tunel SSH)\n"
        "  +----------------------------------------------------------------------+\n"
        "  | Interface Web (web0001)                                              |\n"
        "  | Recebe pedidos, valida permissoes, cria tickets e exibe logs/saidas. |\n"
        "  | (Nao executa scripts diretamente.)                                   |\n"
        "  +----------------------------------+-----------------------------------+\n"
        "                                     |\n"
        "                                     v\n"
        "  +----------------------------------------------------------------------+\n"
        "  | Banco Oracle (DEV / PROD)                                            |\n"
        "  | Guarda cadastros, fila de tickets, snapshots de respostas e auditoria|\n"
        "  | (Zero LOB no banco: Upload, Saidas, Logs e Scripts ficam em disco.)  |\n"
        "  +----------------------------------+-----------------------------------+\n"
        "                                     |\n"
        "                                     v\n"
        "  +----------------------------------------------------------------------+\n"
        "  | Agentes (agente0001, agente0002, ...)                                |\n"
        "  | Cada agente atende os ambientes definidos na tela Agentes por        |\n"
        "  | Ambiente; pega o ticket na fila, executa o script e mantem logs e    |\n"
        "  | saidas no disco compartilhado.                                       |\n"
        "  +----------------------------------------------------------------------+"
    )
    add_bullets(doc, [
        ("Execução isolada e vinculada a ambiente: ",
         "nenhuma rotina roda avulsa. Todo pedido nasce como um Ticket com snapshot imutável do "
         "solicitante, "
         "do ambiente alvo, do script e das respostas informadas."),
        ("Controle de concorrência: ",
         "os agentes respeitam um teto de execuções paralelas e ordenam a fila por prioridade e "
         "tempo de espera."),
        ("Rastreabilidade total: ",
         "cada execução gera número único (#<id>), horário de início/fim, código de retorno, "
         "comando montado "
         "(com parâmetros sigilosos mascarados), log integral e registro permanente na "
         "Auditoria."),
        ("Separação visual entre DEV e PROD: ",
         "o DEV sempre exibe uma faixa amarela no topo (\"AMBIENTE DEV — DADOS E EXECUÇÕES NÃO "
         "PRODUTIVOS\") "
         "e cabeçalho marrom; o PROD não exibe faixa de aviso."),
    ])

    doc.add_heading("1.2 Como Acessar (Túnel SSH em Duas Pernas e Portas)", level=2)
    doc.add_paragraph(
        "Por política de segurança, o servidor web do SSS no servidor corporativo brtlvlty3067sl "
        "(IP 10.129.164.55) atende somente em localhost (127.0.0.1). Para abrir o portal no "
        "navegador "
        "da sua estação, o acesso passa por um túnel SSH em duas pernas usando o bastion Clone 7 "
        "(10.238.10.109):"
    )
    add_code_block(
        doc,
        "  [ Sua Estacao Local ]  --- Perna 2 --->  [ Bastion Clone 7 ]  --- Perna 1 --->  [ "
        "Servidor 3067 ]\n"
        "   localhost:18000 (DEV)                     10.238.10.109                         "
        "10.129.164.55\n"
        "   localhost:18001 (PROD)                                                           "
        "127.0.0.1:18000 (DEV)\n"
        "                                                                                    "
        "127.0.0.1:18001 (PROD)"
    )
    add_steps(doc, [
        ("Perna 1 (Fixa no Bastion — Clone 7, 10.238.10.109): ",
         "mantida continuamente em segundo plano (nohup) pela equipe na Clone 7, redirecionando "
         "as portas "
         "18000 e 18001 para o servidor destino 10.129.164.55. Normalmente já está ativa."),
        ("Perna 2 (Na sua Estação Local): ",
         "abra um terminal na sua máquina e execute o comando abaixo, mantendo a janela aberta "
         "durante o uso:"),
    ])
    add_code_block(
        doc,
        "ssh -N -L 18000:127.0.0.1:18000 -L 18001:127.0.0.1:18001 <seu_usuario>@10.238.10.109"
    )
    add_styled_table(
        doc,
        ["Ambiente", "Porta Local", "Endereço no Navegador", "Identificação Visual"],
        [
            ("DEV (testes e treinamentos)",
             "18000",
             "http://127.0.0.1:18000/",
             "Faixa amarela AMBIENTE DEV no topo e rodapé Ambiente DEV"),
            ("PROD (operação oficial)",
             "18001",
             "http://127.0.0.1:18001/", "Sem faixa amarela no topo e rodapé Ambiente PROD"),
        ],
        (4.0, 2.2, 4.8, 6.0),
    )

    doc.add_heading("1.3 Perfis de Acesso", level=2)
    doc.add_paragraph(
        "As telas do menu e as ações disponíveis dependem do Perfil atribuído ao seu login. "
        "Qualquer ajuste de permissão feito por um administrador entra em vigor imediatamente no "
        "próximo clique."
    )
    add_styled_table(
        doc,
        ["Perfil", "Tipo", "O que vê no menu", "O que pode executar"],
        [
            ("ADMINISTRADOR", "Administrativo",
             "Operação completa (incluindo Upload, Entradas de Scripts, Saídas, Execuções de "
             "Grupos, Agenda e Agentes), Administração (Usuários, Perfis, Ambientes, Agentes "
             "por Ambiente, Scripts, Arquivos de Scripts, Parâmetros, Parâmetros Compartilhados, "
             "Diretórios de Upload, Regras de Agendamento, Grupos de Execução, Configurações e "
             "Auditoria) e Ajuda (Manual e Documentação técnica)",
             "Acesso irrestrito a todas as %d funcionalidades, todos os ambientes, gestão de "
             "scripts em disco (scripts_ambiente/), pastas de entrada por script, cadastros, "
             "Parâmetros Compartilhados, Agentes por Ambiente, diretórios de Upload, "
             "Configurações, Grupos de Execução, agendamentos e auditoria." % N_FEATURES),
            ("OPERADOR", "Operacional",
             "Operação: Rodar um script, Tickets, Execuções de Grupos, Saídas, Upload e "
             "Entradas de Scripts (quando liberados no perfil) + Ajuda (Manual do usuário)",
             "Dispara scripts e grupos liberados, acompanha e cancela tickets, baixa saídas de "
             "tickets e opera Upload e Entradas de Scripts conforme as permissões do perfil."),
            ("CONSULTA", "Somente leitura",
             "Operação: apenas Tickets",
             "Visualiza lista, detalhes e logs de tickets nos ambientes liberados. Não dispara, "
             "não cancela e não baixa/envia arquivos."),
            ("Perfis Restritos (sob medida)", "Operacional restrito",
             "Somente as telas liberadas na matriz do perfil",
             "Limitado a ambientes e scripts específicos (ex.: apenas CLONE6, CLONE7 e "
             "GFPREPROD). Itens fora do escopo não aparecem e retornam 404 na URL."),
        ],
        (3.2, 2.5, 5.2, 6.1),
    )
    add_screenshot(
        doc,
        "CT-12_1.png",
        "Perfis cadastrados na aplicação (ADMINISTRADOR, OPERADOR, CONSULTA e perfil restrito)",
    )
    add_screenshot(
        doc,
        "PREPARO_1.png",
        "Exemplo de matriz de permissões de um perfil restrito (seleção de ambientes liberados)",
    )

    doc.add_page_break()

    # ========================== PARTE 2 ==========================
    add_section_banner(doc, "Parte 2", "Guia Prático Passo a Passo")

    # --- 2.1 Primeiro Acesso e Sessao ---
    doc.add_heading("2.1 Primeiro Acesso e Sessão", level=2)
    add_routine_header(
        doc,
        "Autenticar-se com segurança no portal, reconhecer os alertas de proteção contra "
        "tentativas indevidas e trocar a senha pessoal no primeiro acesso.",
        "Login automático em http://127.0.0.1:18000/ (DEV) ou :18001/ (PROD)  |  Troca de senha: "
        "barra superior direita → Minha senha",
    )
    doc.add_heading("Passo a Passo com Campos", level=3)
    add_steps(doc, [
        ("Acesse o endereço do ambiente desejado: ", "o navegador abre a tela Entrar."),
        ("Informe suas credenciais: ",
         "preencha Usuário (sem espaços) e Senha, e clique em Entrar."),
        ("Troque a senha inicial no primeiro acesso: ",
         "no canto superior direito, clique em Minha senha e preencha Senha atual, Nova senha e "
         "Confirmação da nova senha. Em seguida, clique em Trocar senha."),
        ("Encerrar o trabalho: ",
         "clique em Sair no canto superior direito sempre que encerrar a operação."),
    ])
    doc.add_heading("O que esperar na tela", level=3)
    add_bullets(doc, [
        ("Erro de autenticação genérico: ",
         "se o usuário ou a senha estiverem errados, a tela exibe um aviso único sem confirmar se "
         "o login existe. Após 5 erros consecutivos, a conta é bloqueada por 15 minutos."),
        ("Validação de nova senha: ",
         "se a confirmação não coincidir com a nova senha, o campo é destacado em vermelho e a "
         "senha não muda."),
        ("Renovação e expiração de sessão: ",
         "ao trocar a senha, sessões antigas em outros navegadores são encerradas "
         "automaticamente. A sessão expira após 30 minutos de inatividade (ou 12 horas no "
         "máximo)."),
    ])
    add_screenshot(doc,
                   "CT-01_1.png",
                   "Tela de login (Entrar) com faixa de identificação do ambiente DEV")
    add_screenshot(doc,
                   "CT-01_2.png", "Alerta genérico exibido após tentativa com senha incorreta")
    add_screenshot(doc,
                   "CT-01_3.png",
                   "Tela Minha senha destacando validação quando a confirmação diverge")

    doc.add_page_break()

    # --- 2.2 Painel Inicial e O Que Eu Posso Fazer ---
    doc.add_heading("2.2 Painel Inicial e \"O Que Eu Posso Fazer\"", level=2)
    add_routine_header(
        doc,
        "Acompanhar o resumo das últimas 24 horas, checar a saúde dos agentes e consultar "
        "rapidamente quais funcionalidades, ambientes e scripts estão liberados ao seu usuário.",
        "Logo SSS Script Scheduling Service (topo esquerdo)  |  Botão O que eu posso fazer (topo "
        "direito)",
    )
    doc.add_heading("Passo a Passo com Campos", level=3)
    add_steps(doc, [
        ("Analise o cartão Tickets nas últimas 24 horas: ",
         "confira a contagem de pedidos por situação (Esperando, Rodando, Deu certo, Deu erro e "
         "Cancelado) e clique em Ver tickets para abrir a fila."),
        ("Consulte Meus últimos tickets: ",
         "clique em qualquer ticket recente para abrir diretamente o detalhe e o log."),
        ("Verifique a Saúde dos agentes (quando visível): ",
         "confirme que os agentes configurados (ex.: agente0001 e agente0002) estão com selo "
         "verde OK."),
        ("Abra O que eu posso fazer: ",
         "clique no botão no canto superior direito para visualizar a lista completa das suas "
         "permissões, ambientes autorizados e quantidade de rotinas disponíveis."),
    ])
    doc.add_heading("O que esperar na tela", level=3)
    add_bullets(doc, [
        ("Interface adaptada ao perfil: ",
         "cada papel vê somente os menus e cartões compatíveis com suas permissões — "
         "Administrador vê tudo; Operador e Perfis Restritos veem os itens operacionais do seu "
         "escopo; Consulta vê apenas a visão de leitura."),
        ("Transparência de escopo: ",
         "na tela O que eu posso fazer, você confirma em segundos quais ambientes e scripts estão "
         "liberados antes de tentar disparar uma rotina."),
    ])
    add_screenshot(doc,
                   "CT-02_1.png",
                   "Painel inicial do perfil ADMINISTRADOR (menu completo e saúde dos agentes)")
    add_screenshot(doc,
                   "CT-02_2.png",
                   "Painel inicial do perfil OPERADOR (menu operacional focado na execução)")
    add_screenshot(doc,
                   "CT-02_3.png",
                   "Painel inicial de um Perfil Restrito (contadores filtrados pelo escopo)")
    add_screenshot(doc, "CT-02_4.png", "Painel inicial do perfil CONSULTA (somente leitura)")
    add_screenshot(doc,
                   "CT-03_1.png",
                   "Tela O que eu posso fazer exibindo permissões, ambientes e atalho para "
                   "scripts")

    doc.add_page_break()

    # --- 2.3 Disparando uma Rotina ---
    doc.add_heading("2.3 Disparando uma Rotina (Criando Tickets)", level=2)
    add_routine_header(
        doc,
        "Selecionar um script homologado, escolher o ambiente de destino, preencher o "
        "questionário de parâmetros (ou reaproveitar a última execução) e confirmar a criação do "
        "ticket.",
        "OPERAÇÃO → Rodar um script",
    )
    doc.add_heading("Passo a Passo com Campos", level=3)
    add_steps(doc, [
        ("Etapa 1 — Busca e escolha em árvore expansível: ",
         "a tela Rodar um script organiza as rotinas em árvore expansível de 3 níveis (Grupo → "
         "Categoria → Etapa, "
         "pulando níveis vazios e exibindo trilha contextual), recolhida por padrão com contagem "
         "de rotinas e resumo "
         "compacto de situações simples por ramo. Use Expandir tudo / Recolher tudo, o filtro "
         "rápido Situação e a "
         "busca por nome, descrição, grupo, categoria ou etapa (preservando os ramos abertos "
         "manualmente). Dentro de cada ramo, os scripts seguem a Ordem de exibição do "
         "cadastro (Gestão de Scripts, de 0 a 99999, padrão 100; o menor primeiro, empate pelo "
         "nome; CR-041), e o ramo com o menor número sobe para o topo; sem ajuste, a ordem é "
         "alfabética. Clique no script desejado."),
        ("Etapa 2 — Seleção de ambiente: ",
         "escolha o ambiente onde o script vai rodar (ex.: GFPREPROD, CLONE2, CLONE6, CLONE7). "
         "Ambientes produtivos aparecem com o selo vermelho Produção. Se houver apenas um "
         "ambiente liberado, o SSS pula automaticamente para a Etapa 3."),
        ("Etapa 3 — Questionário e reaproveitamento: ",
         "preencha os campos solicitados seguindo o exemplo de formato exibido abaixo de cada "
         "campo (obrigatórios marcados com *). Se você já rodou esse script nesse ambiente antes, "
         "clique em Usar as respostas da minha última execução para preencher automaticamente os "
         "campos (campos sigilosos nunca são preenchidos sozinhos e precisam ser redigitados)."),
        ("Opções complementares da Etapa 3: ",
         "ajuste Prioridade (1 é a mais alta; padrão 2) e Agendar para (opcional — deixe em "
         "branco para rodar agora ou escolha data/hora futura no relógio do banco). O campo "
         "Interpretador (opcional) fica recolhido em Opções avançadas (interpretador) e deve "
         "permanecer em branco no uso normal."),
        ("Confirmação modal e escolha de destino: ",
         "clique em Criar ticket. Na janela Confirmar disparo, confira o resumo das respostas e o "
         "comando montado (em ambientes produtivos aparece o alerta vermelho Ambiente de "
         "produção). Em disparos imediatos, escolha entre Criar e ver detalhe ou Criar e ir para "
         "a lista. Em disparos agendados para data/hora futura, o modal oculta a opção de detalhe "
         "e leva diretamente para a listagem geral."),
    ])
    doc.add_heading("O que esperar na tela", level=3)
    add_bullets(doc, [
        ("Criação do ticket: ",
         "ao escolher Criar e ver detalhe (disparo imediato), o sistema abre o Detalhe do Ticket "
         "(#<id>) com atualização automática; ao escolher Criar e ir para a lista (ou ao agendar "
         "para data/hora futura), redireciona para a tela Tickets com a mensagem Ticket #<id> "
         "criado com sucesso."),
        ("Validação preventiva: ",
         "qualquer campo obrigatório vazio ou valor fora do padrão impede a criação do ticket e "
         "mostra exatamente o que corrigir."),
    ])
    add_screenshot(doc,
                   "CT-05_1.png",
                   "Etapa 1: busca e seleção do script nos cartões de Rodar um script")
    add_screenshot(doc,
                   "CT-04_2.png",
                   "Histórico de execuções anteriores acessível a partir do cartão do script")
    add_screenshot(doc,
                   "CT-05_2.png",
                   "Etapa 2: escolha do ambiente com destaque do selo vermelho Produção")
    add_screenshot(doc,
                   "CT-05_3.png",
                   "Etapa 3: preenchimento do questionário de parâmetros, prioridade e "
                   "agendamento")
    add_screenshot(doc,
                   "CT-05_6.png",
                   "Questionário preenchido automaticamente pelo botão Usar as respostas da minha "
                   "última execução")
    add_screenshot(doc,
                   "CT-05_4.png",
                   "Janela modal Confirmar disparo com resumo, comando montado e alerta de "
                   "produção")
    add_screenshot(doc,
                   "CT-05_5.png", "Tela de detalhe exibida imediatamente após a criação do ticket")
    add_bullets(doc, [
        ("Disparo recusado: ",
         "parâmetro fora do formato ou obrigatório vazio não cria ticket; o formulário mostra "
         "todas as mensagens de uma vez, cada uma ao lado do seu campo, e o valor sigiloso "
         "digitado não volta."),
        ("Parâmetro sigiloso: ",
         "aparece como **** na confirmação, no detalhe do ticket e no log; o valor nunca vai "
         "para a tela nem para a Auditoria, e a reexecução o reaproveita, também mascarado."),
    ])
    add_screenshot(doc,
                   "CT-43_1.png", "Disparo recusado: cada campo com a sua mensagem, nada gravado")
    add_screenshot(doc,
                   "CT-43_2.png", "Confirmação do disparo com o parâmetro sigiloso mascarado")
    add_screenshot(doc,
                   "CT-43_3.png", "Log do ticket com o parâmetro sigiloso mascarado")

    doc.add_page_break()

    # --- 2.4 Acompanhando Execucoes e Lendo Logs ---
    doc.add_heading("2.4 Acompanhando Execuções e Lendo Logs", level=2)
    add_routine_header(
        doc,
        "Filtrar tickets na fila, acompanhar execuções em tempo real pelo visualizador de log em "
        "streaming, baixar o arquivo .log, cancelar execuções em andamento/agendadas e reexecutar "
        "tickets concluídos.",
        "OPERAÇÃO → Tickets",
    )
    doc.add_heading("Passo a Passo com Campos", level=3)
    add_steps(doc, [
        ("Filtrar e ordenar a fila de tickets: ",
         "use o quadro de filtros combinando Situação (Esperando, Rodando, Deu certo, Deu erro, "
         "Cancelado), Ambiente, Script, "
         "Solicitante (login), Criado de / Criado até e Origem (Manual ou Agendamento). Clique em "
         "qualquer cabeçalho da "
         "tabela (#, Script, Ambiente, Situação, Prioridade, Solicitante, Criado em, Início ou "
         "Duração) para ordenar "
         "no navegador (▲/▼), ou em Limpar ordenação para voltar à ordem padrão; a ordenação "
         "ativa é preservada no "
         "combo Atualizar automaticamente (Não atualizar a 180 s), com aviso quando houver "
         "múltiplas páginas."),
        ("Abrir o detalhe do ticket, saída e log em streaming: ",
         "clique no número #<id>. No topo aparecem O que aconteceu, O que fazer agora e a linha "
         "do tempo das etapas, seguidos imediatamente pelo quadro Saída (quando o script gerou "
         "arquivos em SSS_OUTPUT_DIR, com lista individual para Baixar e botão Baixar tudo "
         "(.zip)) e pelo quadro Log de execução em tempo real (com Seguir o final, Pausar e "
         "Baixar log direto do disco compartilhado com sigilos mascarados). Abaixo do log ficam "
         "Respostas, Resumo técnico, Comando executado, Reexecuções e Registro."),
        ("Cancelar um ticket rodando ou agendado: ",
         "no detalhe de um ticket Esperando ou Rodando, clique em Cancelar este pedido (canto "
         "superior direito) e confirme clicando em Sim, cancelar."),
        ("Rodar novamente com as mesmas respostas (Reexecução): ",
         "em um ticket já finalizado (Deu certo, Deu erro ou Cancelado), clique em Rodar de novo "
         "com as mesmas respostas e confirme em Sim, rodar de novo. Se houver parâmetros "
         "sigilosos, o sistema abre o formulário pré-preenchido para você redigitar apenas o "
         "campo sigiloso."),
    ])
    doc.add_heading("O que esperar na tela", level=3)
    add_bullets(doc, [
        ("Explicação clara em caso de erro: ",
         "se um script falhar, o quadro superior traduz o motivo técnico em linguagem simples e "
         "aponta para o fim do log."),
        ("Cancelamento seguro: ",
         "tickets Esperando são cancelados na hora; tickets Rodando recebem sinal de parada no "
         "agente e passam para Cancelado em poucos segundos."),
        ("Histórico preservado na reexecução: ",
         "a reexecução cria um novo número de ticket sem alterar o antigo, mantendo o link "
         "cruzado na seção Reexecuções (Ticket original ↔ Reexecuções deste ticket)."),
    ])
    add_screenshot(doc,
                   "CT-06_1.png",
                   "Lista de tickets com barra de filtros e controle de atualização automática")
    add_screenshot(doc, "CT-06_2.png", "Lista de tickets filtrada pela situação Rodando")
    add_screenshot(doc, "CT-06_3.png", "Lista de tickets com atualização automática ligada (3 s)")
    add_screenshot(doc,
                   "CT-06_4.png",
                   "Lista de tickets exibindo somente os ambientes permitidos ao perfil restrito")
    add_screenshot(doc,
                   "CT-07_1.png",
                   "Detalhe de ticket Rodando com visualizador de log em streaming e botão Baixar "
                   "log")
    add_screenshot(doc,
                   "CT-07_2.png",
                   "Detalhe de ticket com status Deu erro, orientação clara e log da falha")
    add_screenshot(doc,
                   "CT-08_1.png",
                   "Janela modal de confirmação para cancelar um pedido em execução")
    add_screenshot(doc,
                   "CT-08_2.png",
                   "Detalhe do ticket imediatamente após a solicitação de cancelamento")
    add_screenshot(doc,
                   "CT-09_1.png",
                   "Modal de confirmação para rodar de novo com as mesmas respostas")
    add_screenshot(doc,
                   "CT-09_2.png",
                   "Novo ticket criado por reexecução com vínculo ao ticket original")

    doc.add_page_break()

    # --- 2.5 Gestao de Arquivos ---
    doc.add_heading(
        "2.5 Gestão de Arquivos (Upload, Entradas de Scripts, Saídas e Arquivos de Scripts)",
        level=2,
    )
    doc.add_paragraph(
        "O SSS organiza os arquivos operacionais e administrativos diretamente no disco "
        "compartilhado, eliminando armazenamento de BLOBs no banco de dados:"
    )
    add_styled_table(
        doc,
        ["Tela no Menu", "Finalidade", "Armazenamento", "Quando usar"],
        [
            ("OPERAÇÃO → Upload",
             "Navegar em diretórios corporativos cadastrados (estilo File Explorer), criar "
             "subpastas, enviar, baixar ou excluir arquivos.",
             "100% em disco (streaming atômico até 15 GiB / 15.360 MiB por padrão, sem BLOB e sem "
             "vínculo por script).",
             "Enviar remessas, planilhas ou insumos compartilhados consumidos pelos scripts via "
             "SSS_UPLOAD_<CODE>_DIR."),
            ("OPERAÇÃO → Entradas de Scripts",
             "Enviar, organizar em subpastas, baixar ou excluir arquivos na pasta de entrada "
             "exclusiva de cada script ativo.",
             "100% em disco sob [storage] input_base_dir (padrão var/inputs/script_<id>/, modo "
             "0750/0640, streaming atômico até upload_max_size_mb, symlinks bloqueados).",
             "Entregar insumos exclusivos de um script, lidos pelo agente via variável "
             "SSS_SCRIPT_INPUT_DIR no sss_context.env."),
            ("OPERAÇÃO → Saídas",
             "Navegar por saídas de tickets e baixar pacotes .zip em streaming ou arquivos "
             "individuais.",
             "100% em disco compartilhado ([storage] output_base_dir, padrão var/outputs; zero "
             "BLOB no banco; retenção padrão 730 dias).",
             "Baixar relatórios, evidências e resultados gerados pelos scripts diretamente do "
             "disco compartilhado."),
            ("ADMINISTRAÇÃO → Arquivos de Scripts",
             "Explorar, enviar, visualizar texto (512 KiB), baixar, restaurar backups (.bkp/) e "
             "vincular scripts.",
             "100% em disco sob [storage] script_base_dir (padrão scripts_ambiente/; upload "
             "múltiplo atômico até 1 GB padrão; zero tabelas extras).",
             "Publicar ou atualizar scripts, inspecionar backups .bkp/ e pré-preencher o cadastro "
             "em Gestão de Scripts."),
        ],
        (3.2, 4.8, 4.5, 4.5),
    )

    # 2.5.1 Cadastro Administrativo de Diretorios de Upload
    doc.add_heading("2.5.1 Cadastro Administrativo — Diretórios de Upload", level=3)
    add_routine_header(
        doc,
        "Cadastrar e gerenciar os diretórios físicos expostos no módulo Upload e sincronizados "
        "pelo agente em var/<agente>/upload_dirs.env (referenciado via SSS_UPLOAD_DIRS_FILE no "
        "sss_context.env).",
        "ADMINISTRAÇÃO → Diretórios de Upload  (requer permissão MANAGE_UPLOAD_DIRS)",
    )
    add_steps(doc, [
        ("Acesse o cadastro: ",
         "no menu ADMINISTRAÇÃO, clique em Diretórios de Upload e depois em Novo diretório."),
        ("Preencha os campos obrigatórios: ",
         "informe Código (apenas letras maiúsculas, dígitos e _, padrão ^[A-Z][A-Z0-9_]{1,499}$ "
         "até 500 caracteres, ex.: CARGA_FISCAL ou TABELAS_NGIN), Nome descritivo "
         "(ex.: Carga Fiscal Mensal) e Caminho em disco (absoluto ou relativo ao shared_base_dir "
         "configurado em common.ini, padrão var/shared)."),
        ("Defina as permissões operacionais do diretório: ",
         "marque conforme a política da pasta: Permitir envio / nova pasta (ALLOW_UPLOAD), "
         "Permitir download (ALLOW_DOWNLOAD), Permitir exclusão (ALLOW_DELETE) e Ativo (ACTIVE)."),
        ("Salve, valide e confirme a criação física quando necessário: ",
         "o servidor verifica se o diretório existe em disco (os.path.isdir, aceitando symlinks "
         "válidos) e se o usuário de SO possui leitura (e escrita quando envio ou exclusão "
         "estiverem ativos). Se a pasta ainda não existir (em caminho permitido), o sistema exibe "
         "aviso detalhando o caminho (0750) e as variáveis e exige o botão Confirmar, criar "
         "diretório e salvar antes de gravar."),
        ("Cadastro independente de scripts: ",
         "os diretórios de Upload são gerenciados exclusivamente pela tela Diretórios de Upload; "
         "incluir, editar, renomear, desativar ou reativar um script não cria, bloqueia nem "
         "altera diretórios de Upload automaticamente, e o agente não cria pastas físicas "
         "ausentes durante a sincronização (apenas registra aviso no log e omite o diretório)."),
    ])
    add_screenshot(doc,
                   "CT-29_1.png",
                   "Tela ADMINISTRAÇÃO → Diretórios de Upload: lista de diretórios cadastrados")
    add_screenshot(doc,
                   "CT-29_2.png",
                   "Validação preventiva de código POSIX e existência física em disco ao salvar")
    add_screenshot(doc,
                   "CT-29_3.png",
                   "Confirmação em duas etapas para criar automaticamente diretório físico "
                   "inexistente (confirm_create)")
    add_screenshot(doc,
                   "CT-29_4.png",
                   "Diretório CARGA_FISCAL cadastrado com caminho resolvido em "
                   "var/shared/carga_fiscal")
    add_screenshot(doc,
                   "CT-29_5.png",
                   "Edição de diretório de Upload exibindo operações habilitadas, situação e "
                   "quadro Registro")

    # 2.5.2 Modulo Upload estilo Explorer
    doc.add_heading("2.5.2 Upload — Navegador de Arquivos (File Explorer)", level=3)
    add_routine_header(
        doc,
        "Operar arquivos diretamente em disco (até 15 GiB / 15.360 MiB por arquivo) nos "
        "diretórios ativos cadastrados, com navegação por subpastas, criação de pastas, download "
        "e exclusão auditados.",
        "OPERAÇÃO → Upload  (requer permissão UPLOAD_ACCESS; usuários sem a permissão recebem "
        "HTTP 403)",
    )
    add_steps(doc, [
        ("Selecione o diretório ativo: ",
         "no combo Diretório ativo de OPERAÇÃO → Upload, escolha o diretório desejado — a "
         "listagem troca automaticamente ao mudar o combo (não há filtro por script; todos os "
         "diretórios ativos ficam disponíveis a quem possui UPLOAD_ACCESS)."),
        ("Navegue pelas subpastas: ",
         "clique em qualquer subpasta para entrar no nível interno. Use a barra de Breadcrumb no "
         "topo para voltar a qualquer nível anterior ou clique em Subir um nível. Tentativas de "
         "navegação fora da raiz (..) são bloqueadas."),
        ("Crie novas subpastas (quando ALLOW_UPLOAD = Y): ",
         "clique em Nova Pasta, informe um nome simples (sem / ou ..) e confirme (criada com modo "
         "explícito 0750)."),
        ("Envie arquivos com gravação atômica (quando ALLOW_UPLOAD = Y): ",
         "selecione o arquivo (até o teto upload_max_size_mb, padrão 15 GiB / 15.360 MiB) e "
         "clique em Enviar arquivo — o botão muda para Enviando… (bloqueando clique duplo) "
         "enquanto o servidor grava em streaming em .sss_upload_tmp.<uuid> (modo 0640) e promove "
         "via os.replace() ao concluir. Se o nome já existir, marque Substituir se já existir e "
         "confirme."),
        ("Baixe arquivos ou subpastas (quando ALLOW_DOWNLOAD = Y): ",
         "clique em Baixar ao lado de um arquivo para download direto ou em Baixar ZIP ao lado de "
         "uma subpasta para gerar o pacote compactado sob demanda."),
        ("Exclua arquivos, subpastas ou links simbólicos (quando ALLOW_DELETE = Y): ",
         "clique em Excluir e confirme na janela modal. Links simbólicos seguros aparecem com o "
         "selo Link simbólico e, ao excluí-los, a confirmação avisa explicitamente que apenas o "
         "atalho será removido via os.unlink(), preservando os dados reais no destino."),
    ])
    add_callout(
        doc,
        "Dupla camada de segurança e trilha de auditoria",
        "1) Camada RBAC: somente perfis com UPLOAD_ACCESS acessam OPERAÇÃO → Upload (HTTP 403 "
        "caso contrário).\n"
        "2) Flags por diretório: cada diretório controla independentemente envio/nova pasta "
        "(ALLOW_UPLOAD), "
        "download (ALLOW_DOWNLOAD) e exclusão (ALLOW_DELETE).\n"
        "Toda ação (UPLOAD_FILE, UPLOAD_MKDIR, UPLOAD_DOWNLOAD e UPLOAD_DELETE) é gravada na "
        "Auditoria com usuário, "
        "código do diretório, subcaminho, nome do item e tamanho.",
        fill_hex="EEF8F6",
        border_hex="4DAF9A",
    )
    add_screenshot(doc,
                   "CT-33_1.png",
                   "Tela OPERAÇÃO → Upload: visão inicial do File Explorer (CARGA_FISCAL)")
    add_screenshot(doc,
                   "CT-33_2.png",
                   "Navegação em subpasta com barra de Breadcrumb clicável e botão Subir um nível")
    add_screenshot(doc,
                   "CT-33_3.png",
                   "Arquivo enviado atomicamente listado na subpasta com tamanho e data de "
                   "modificação")
    add_screenshot(doc,
                   "CT-33_4.png",
                   "Proteção contra sobrescrita acidental quando já existe arquivo com o mesmo "
                   "nome")
    add_screenshot(doc,
                   "CT-33_5.png",
                   "Modal de confirmação antes de substituir arquivo atomicamente no disco")
    add_screenshot(doc,
                   "CT-33_6.png",
                   "Exclusão de link simbólico com aviso explícito de que apenas o atalho é "
                   "removido")
    add_screenshot(doc,
                   "CT-33_7.png",
                   "Log de execução mostrando consumo de SSS_UPLOAD_DIRS e "
                   "SSS_UPLOAD_CARGA_FISCAL_DIR")
    add_screenshot(doc,
                   "CT-33_8.png",
                   "Modal de confirmação antes de excluir arquivo ou subpasta do disco")
    add_screenshot(doc,
                   "CT-33_9.png", "Trilha de Auditoria registrando as operações do módulo Upload")
    add_bullets(doc, [
        ("Permissões de cada diretório: ",
         "os botões de uma operação não liberada (envio, download ou exclusão) não aparecem, e a "
         "rota direta responde 403 sem gravar nada; sem nenhuma, o diretório continua "
         "navegável."),
        ("Diretório inativo e limite de níveis: ",
         "diretório inativo sai do seletor e responde 404 pela URL; Nova Pasta dentro do nível "
         "20 é recusada com a mensagem do limite."),
    ])
    add_screenshot(doc,
                   "CT-45_1.png",
                   "Upload: diretório sem envio, download nem exclusão (só navegação)")
    add_screenshot(doc,
                   "CT-45_2.png", "Upload: diretório só com envio (sem Baixar nem Excluir)")
    add_screenshot(doc, "CT-45_3.png", "Upload: diretório inativo responde 404 pela URL")
    add_screenshot(doc,
                   "CT-45_4.png", "Upload: Nova Pasta recusada no nível 20 (limite de 20 níveis)")

    # 2.5.3 Entradas de Scripts
    doc.add_heading(
        "2.5.3 Entradas de Scripts — Pasta exclusiva por script (SCRIPT_INPUT_ACCESS)",
        level=3,
    )
    add_routine_header(
        doc,
        "Enviar, organizar em subpastas, baixar ou excluir arquivos na pasta exclusiva de "
        "entrada de cada script (<input_base_dir>/script_<id>/, padrão var/inputs/script_<id>/), "
        "disponibilizada ao script em execução via SSS_SCRIPT_INPUT_DIR no sss_context.env.",
        "OPERAÇÃO → Entradas de Scripts  (requer permissão SCRIPT_INPUT_ACCESS; atalho também no "
        "botão Entradas do script na edição do script em Gestão de Scripts)",
    )
    add_steps(doc, [
        ("Selecione o script ativo: ",
         "no combo Script ativo (#<id> — <nome>), escolha o script desejado. A tela mostra a "
         "variável SSS_SCRIPT_INPUT_DIR, o nome da pasta (script_<id>) e o caminho no servidor, "
         "criando a pasta automaticamente com modo 0750 se ainda não existir. Administradores "
         "veem todos os scripts ativos; outros perfis com SCRIPT_INPUT_ACCESS veem apenas os "
         "scripts ativos liberados no seu perfil (scripts inativos ou fora do escopo respondem "
         "HTTP 404)."),
        ("Navegue e crie subpastas: ",
         "clique em uma subpasta para entrar, use o Breadcrumb ou Subir um nível, e clique em "
         "Nova Pasta para criar subpastas (modo 0750, até 20 níveis de profundidade)."),
        ("Envie arquivos com gravação atômica: ",
         "selecione o arquivo (até upload_max_size_mb, padrão 15 GiB / 15.360 MiB) e clique em "
         "Enviar arquivo (gravação via .sss_upload_tmp.<uuid> + os.replace(), modo 0640). "
         "Arquivos com o mesmo nome exigem marcar Substituir se já existir e confirmar na "
         "modal."),
        ("Baixe ou exclua itens: ",
         "use Baixar (arquivo individual), Baixar .zip / Baixar pasta (.zip) (streaming) ou "
         "Excluir (com confirmação modal; a pasta raiz script_<id> nunca pode ser excluída)."),
        ("Consumo pelo script em execução: ",
         "antes do spawn, o agente garante a existência de script_<id> e grava o caminho em "
         "SSS_SCRIPT_INPUT_DIR no sss_context.env, sem depender de tbsss_upload_dirs."),
    ])
    add_callout(
        doc,
        "Isolamento por script, bloqueio de symlinks e auditoria",
        "• Permissão e escopo: sem SCRIPT_INPUT_ACCESS o item não aparece no menu e a rota "
        "responde HTTP 403; script inativo ou fora do perfil responde HTTP 404.\n"
        "• Segurança em disco: tentativas de path traversal e links simbólicos (symlinks) são "
        "bloqueados na listagem, navegação, envio, download e compactação .zip.\n"
        "• Auditoria: toda operação (SCRIPT_INPUT_MKDIR, SCRIPT_INPUT_UPLOAD, "
        "SCRIPT_INPUT_DOWNLOAD e SCRIPT_INPUT_DELETE) fica registrada na Auditoria (entidade "
        "Scripts).",
        fill_hex="EEF8F6",
        border_hex="4DAF9A",
    )
    add_screenshot(
        doc,
        "CT-49_1.png",
        "Tela OPERAÇÃO → Entradas de Scripts: pasta inicial exclusiva script_<id> do script",
    )
    add_screenshot(
        doc,
        "CT-49_2.png",
        "Entradas de Scripts: arquivo enviado atomicamente listado na subpasta com Breadcrumb",
    )
    add_screenshot(
        doc,
        "CT-49_3.png",
        "Log do ticket comprovando leitura de SSS_SCRIPT_INPUT_DIR e do arquivo enviado",
    )
    add_screenshot(
        doc,
        "CT-49_4.png",
        "Entradas de Scripts: modal de confirmação antes de excluir arquivo ou subpasta",
    )
    add_screenshot(
        doc,
        "CT-49_5.png",
        "Auditoria registrando as operações do módulo Entradas de Scripts (entidade Scripts)",
    )

    # 2.5.4 Saidas
    doc.add_heading("2.5.4 Saídas — Download em disco compartilhado e pacotes ZIP em streaming",
                    level=3)
    add_routine_header(
        doc,
        "Navegar diretamente no disco compartilhado pelas saídas produzidas pelos tickets "
        "(SSS_OUTPUT_DIR, retenção padrão 730 dias) e baixar o pacote .zip em streaming ou um "
        "arquivo individual.",
        "OPERAÇÃO → Saídas",
    )
    add_steps(doc, [
        ("Escolha o caminho na hierarquia: ",
         "clique em Ambiente → Script → Dia (scripts antigos renomeados/removidos mantêm o <slug> "
         "da pasta como fallback exibível; se a pasta base não estiver acessível no servidor Web, "
         "um aviso claro é exibido sem erro 500)."),
        ("Baixe o pacote ou inspecione os arquivos: ",
         "na lista de tickets do dia, clique em Baixar zip para gerar o pacote em streaming "
         "direto do disco, ou em Ver arquivos (ou no #<id>) para listar e baixar apenas o arquivo "
         "desejado (também disponível no quadro Saída do detalhe do ticket)."),
    ])
    add_bullets(doc, [
        ("Rastreabilidade garantida: ",
         "todo download feito pela tela Saídas (zip ou arquivo individual) é gravado na trilha de "
         "Auditoria."),
    ])
    add_screenshot(doc,
                   "CT-28_1.png",
                   "Tela Saídas: listagem de ambientes com contagem e data da última saída")
    add_screenshot(doc,
                   "CT-28_2.png",
                   "Tela Saídas: tickets do dia com os botões Ver arquivos e Baixar zip")
    add_screenshot(doc,
                   "CT-28_3.png",
                   "Arquivos gravados em disco pelo script na pasta de saída do ticket com botão "
                   "de download individual")

    # 2.5.5 Arquivos de Scripts
    doc.add_heading("2.5.5 Arquivos de Scripts — Gestão em disco (scripts_ambiente/) e versões "
                    ".bkp/", level=3)
    add_routine_header(
        doc,
        "Enviar, visualizar em somente leitura, baixar, restaurar backups (.bkp/) e vincular os "
        "arquivos físicos em scripts_ambiente/ diretamente pela Web.",
        "ADMINISTRAÇÃO → Arquivos de Scripts  (requer permissão MANAGE_SCRIPT_FILES; atalhos "
        "também em Gestão de Scripts e ao lado de path_file)",
    )
    add_steps(doc, [
        ("Navegue e crie subpastas (Nova Pasta): ",
         "clique nas subpastas, use o Breadcrumb ou Subir um nível; clique em Nova Pasta para "
         "criar um diretório em scripts_ambiente/ com permissão 0750."),
        ("Envie um ou mais arquivos (upload múltiplo atômico — Decisão 2A): ",
         "selecione os arquivos (até script_upload_max_size_mb, padrão 1024 MiB / 1 GB) e clique "
         "em Enviar arquivo(s). Se qualquer item do lote já existir sem confirmação de "
         "sobrescrita, todo o lote é recusado sem gravação parcial. Arquivos novos recebem modo "
         "mínimo 0750 via .sss_upload_tmp.<uuid> + os.replace()."),
        ("Filtre e visualize em somente leitura: ",
         "use o filtro instantâneo por nome ou \"Mostrar apenas não cadastrados\" e clique em "
         "Visualizar para inspecionar arquivos de texto (até 512 KiB)."),
        ("Sobrescreva com backup automático (.bkp/) e restaure versões: ",
         "ao confirmar sobrescrita na modal, a versão anterior vai para "
         "<dir>/.bkp/<arquivo>.AAAAMMDD_HHMMSS; o botão Versões (N) permite baixar backups ou "
         "clicar em Restaurar (preservando backup da versão vigente)."),
        ("Cadastre rapidamente como Script: ",
         "itens com selo Não cadastrado oferecem o botão Cadastrar como Script, abrindo Gestão de "
         "Scripts com path_file "
         "relativo preenchido e interpretador sugerido (python3 para .py, bash para .sh), "
         "bastando preencher Nome, Grupo, "
         "Categoria e Etapa (obrigatórios, até 50 caracteres cada, usados na árvore de Rodar um "
         "script)."),
    ])
    add_callout(
        doc,
        "Proteções na exclusão, symlinks e trilha de auditoria (Decisões 1A, 2A e 3A)",
        "• Exclusão protegida: arquivos ou pastas com script Ativo têm exclusão bloqueada; se "
        "houver apenas script Inativo vinculado, a modal exibe aviso explícito.\n"
        "• Decisão 1A (reativação): Gestão de Scripts bloqueia reativar script cujo arquivo "
        "físico não exista em scripts_ambiente/.\n"
        "• Decisão 3A (links simbólicos): exibem selo Link simbólico, recusam sobrescrita por "
        "upload mesmo com confirmação e são removidos apenas via os.unlink(), preservando o "
        "destino real.\n"
        "• Auditoria: ações SCRIPT_FILE_MKDIR, SCRIPT_FILE_UPLOAD, SCRIPT_FILE_DOWNLOAD, "
        "SCRIPT_FILE_RESTORE e SCRIPT_FILE_DELETE gravadas na entidade Arquivos de Scripts com "
        "tamanho, SHA-256 e referência .bkp/.",
        fill_hex="EEF8F6",
        border_hex="4DAF9A",
    )
    add_screenshot(doc,
                   "CT-34_1.png",
                   "Tela ADMINISTRAÇÃO → Arquivos de Scripts: visão inicial da raiz "
                   "scripts_ambiente/")
    add_screenshot(doc,
                   "CT-34_2.png",
                   "Arquivos enviados atomicamente na subpasta com selo Não cadastrado e ação "
                   "Cadastrar como Script")
    add_screenshot(doc,
                   "CT-34_3.png",
                   "Modal Visualizar exibindo o conteúdo somente leitura de um script")
    add_screenshot(doc,
                   "CT-34_4.png",
                   "Confirmação modal antes de sobrescrever arquivo com criação automática de "
                   "backup em .bkp/")
    add_screenshot(doc,
                   "CT-34_5.png",
                   "Modal Versões (.bkp/) listando histórico de backups para download e "
                   "restauração")
    add_screenshot(doc,
                   "CT-34_6.png",
                   "Formulário de Gestão de Scripts pré-preenchido via botão Cadastrar como "
                   "Script")
    add_screenshot(doc,
                   "CT-34_7.png",
                   "Arquivo com vínculo Ativo exibindo selo correspondente e botão Excluir "
                   "bloqueado")
    add_screenshot(doc,
                   "CT-34_8.png",
                   "Modal de exclusão exibindo aviso explícito de script Inativo vinculado")
    add_screenshot(doc,
                   "CT-34_9.png",
                   "Gestão de Scripts bloqueando reativação quando o arquivo físico está ausente "
                   "(Decisão 1A)")
    add_screenshot(doc,
                   "CT-34_11.png",
                   "Auditoria registrando as operações de Arquivos de Scripts com SHA-256 e "
                   "referência .bkp/")
    add_screenshot(doc,
                   "CT-45_5.png",
                   "Arquivos de Scripts: arquivo de 512 KiB (o limite) aberto no visualizador")
    add_screenshot(doc,
                   "CT-45_6.png",
                   "Arquivos de Scripts: arquivo binário recusado no visualizador (use Baixar)")

    doc.add_page_break()

    # --- 2.6 Agendamentos Recorrentes e Agenda ---
    doc.add_heading("2.6 Agendamentos Recorrentes e Agenda", level=2)
    add_routine_header(
        doc,
        "Configurar regras automáticas de execução recorrente (única, diária, semanal, mensal ou "
        "CRON), pausar/reativar regras e consultar a agenda consolidada dos próximos 7 dias.",
        "Criar/gerenciar regras: ADMINISTRAÇÃO → Regras de Agendamento  |  Calendário: OPERAÇÃO → "
        "Agenda",
    )
    doc.add_heading("Passo a Passo com Campos", level=3)
    add_steps(doc, [
        ("Inicie uma nova regra: ",
         "em Regras de Agendamento, clique em Nova regra, escolha o Script (Etapa 1) e o Ambiente "
         "(Etapa 2)."),
        ("Configure a recorrência: ",
         "preencha Nome da regra, escolha o Tipo de recorrência (Execução única, Diária, Semanal, "
         "Mensal ou Expressão CRON), informe Horário (no relógio do banco), dias correspondentes "
         "ou expressão CRON de 5 campos (ex.: */15 8-18 * * 1-5), Prioridade e, opcionalmente, "
         "datas de Início e Fim."),
        ("Confira a prévia automática: ",
         "observe o quadro Próximas execuções logo abaixo — ele calcula em tempo real as próximas "
         "datas e horários antes mesmo de salvar."),
        ("Preencha os Parâmetros e salve: ",
         "responda ao questionário fixo que a regra usará em cada execução automática e clique em "
         "Incluir regra (ou Salvar alterações)."),
        ("Pausar ou reativar uma regra: ",
         "na lista de Regras de Agendamento, clique em Pausar (confirme no modal) para suspender "
         "novos disparos sem apagar a regra, ou em Ativar para retomar."),
        ("Consultar a Agenda dos próximos 7 dias: ",
         "acesse OPERAÇÃO → Agenda para ver em ordem cronológica todas as execuções previstas na "
         "semana (com filtro por Ambiente e Script)."),
    ])
    doc.add_heading("O que esperar na tela", level=3)
    add_bullets(doc, [
        ("Tickets automáticos identificáveis: ",
         "quando chega o horário da regra, o agente cria o ticket automaticamente na fila com o "
         "selo agend. na tela Tickets e a referência Agendamento #<id> no detalhe."),
        ("Permissões do responsável: ",
         "a regra roda sempre com as permissões do usuário responsável atual; se outro colega "
         "editar e salvar a regra, a tela avisa explicitamente que ela passará a usar as "
         "permissões de quem salvou."),
        ("Regras pausadas fora da Agenda: ",
         "ao pausar uma regra, ela deixa de aparecer nas previsões da Agenda dos próximos 7 "
         "dias."),
    ])
    add_screenshot(doc,
                   "CT-17_1.png", "Nova regra de agendamento: Etapa 1 — busca e escolha do script")
    add_screenshot(doc, "CT-17_2.png", "Nova regra de agendamento: Etapa 2 — escolha do ambiente")
    add_screenshot(doc,
                   "CT-17_3.png",
                   "Formulário de regra exibindo tipo de recorrência e a prévia automática "
                   "Próximas execuções")
    add_screenshot(doc,
                   "CT-17_4.png",
                   "Lista de Regras de Agendamento com situação e ações de editar/pausar")
    add_screenshot(doc,
                   "CT-17_5.png", "Modal de confirmação antes de pausar uma regra de agendamento")
    add_screenshot(doc,
                   "CT-18_1.png",
                   "Tela Agenda exibindo as execuções programadas para os próximos 7 dias")
    add_screenshot(doc,
                   "CT-18_2.png",
                   "Ticket criado automaticamente pela regra exibindo o selo agend. na fila")
    add_screenshot(doc,
                   "CT-44_1.png", "Regra recusada (fim antes do início): nada é gravado")
    add_screenshot(doc,
                   "CT-44_2.png",
                   "Prévia da regra mensal no dia 31: fevereiro e abril no último dia do mês")
    add_screenshot(doc,
                   "CT-44_3.png",
                   "Lista com uma regra de cada tipo e a próxima execução de cada uma")
    add_screenshot(doc,
                   "CT-44_4.png", "Trilha da regra: inclusão, pausa e retomada")

    doc.add_page_break()

    # --- 2.7 Parametros Compartilhados ---
    doc.add_heading("2.7 Parâmetros Compartilhados (params.csv para todos os scripts)", level=2)
    add_routine_header(
        doc,
        "Cadastrar registros entregues aos scripts de todo ticket no arquivo params.csv "
        "(SSS_PARAMS_CSV). "
        "Não confundir com a tela Parâmetros, que define as perguntas respondidas em cada "
        "disparo.",
        "ADMINISTRAÇÃO → Parâmetros Compartilhados  (consulta com VIEW_PARAM_RECORDS; incluir, "
        "editar, ativar, desativar e excluir com MANAGE_PARAM_RECORDS)",
    )
    add_steps(doc, [
        ("Consulte e filtre: ",
         "a lista mostra os registros por grupo (group_code) e ordem, com filtro por grupo e "
         "situação. "
         "Um perfil só com VIEW_PARAM_RECORDS vê a lista sem as ações de escrita."),
        ("Inclua um registro: ",
         "clique em Novo parâmetro e informe Código do grupo, Ordem de classificação, Situação, "
         "Descrição (opcional) "
         "e os valores posicionais val_01 a val_10 (até 500 caracteres cada). O cadastro recusa | "
         "(pipe), quebras de linha e caracteres de controle, sem truncar."),
        ("Edite, desative, reative ou exclua: ",
         "registros desativados saem do params.csv na próxima sincronização do agente e voltam ao "
         "serem reativados. "
         "Toda ação é auditada (inclusão, alteração, desativação, reativação ACTIVATE e exclusão "
         "DELETE)."),
    ])
    add_callout(
        doc,
        "Como o script recebe os registros",
        "O agente lê os registros ativos na subida e a cada params_sync_interval_seconds (tela "
        "Configurações, padrão 30 s), "
        "sem consulta por ticket, "
        "e grava var/<agente>/params.csv (UTF-8, modo 0600, delimitado por |, cabeçalho "
        "group_code|sort_order|val_01..val_10). "
        "Só regrava quando o conteúdo muda e guarda a versão anterior em .bkp/ (retenção "
        "params_max_backups). "
        "O caminho chega ao script em SSS_PARAMS_CSV, no sss_context.env.",
        fill_hex="EEF8F6",
        border_hex="4DAF9A",
    )
    add_screenshot(doc,
                   "CT-35_1.png",
                   "Parâmetros Compartilhados: perfil somente leitura (VIEW_PARAM_RECORDS) sem "
                   "ações de escrita")
    add_screenshot(doc,
                   "CT-35_2.png",
                   "Parâmetros Compartilhados: inclusão de registro com Código do grupo, Ordem de "
                   "classificação e valores val_01 a val_10")
    add_screenshot(doc,
                   "CT-35_3.png",
                   "Parâmetros Compartilhados: registro gerenciado pelo administrador na lista")
    add_screenshot(doc,
                   "CT-35_4.png", "Detalhe do ticket cujo sss_context.env traz SSS_PARAMS_CSV")

    # --- 2.8 Agentes por Ambiente ---
    doc.add_heading("2.8 Agentes por Ambiente (quais agentes atendem cada ambiente)", level=2)
    add_routine_header(
        doc,
        "Definir, por ambiente, quais agentes o atendem. O vínculo fica no banco "
        "(tbsss_agent_envs) e o agente o relê a cada ciclo, sem reiniciar.",
        "ADMINISTRAÇÃO → Agentes por Ambiente  (requer permissão MANAGE_AGENT_ENVS; sem ela a "
        "tela responde HTTP 403 e o item não aparece no menu)",
    )
    add_steps(doc, [
        ("Confira a lista: ",
         "cada ambiente aparece com os agentes vinculados e a situação de cada agente (ativo, "
         "parado ou nunca subiu); "
         "a tela também indica agentes que subiram sem nenhum ambiente."),
        ("Abra o ambiente: ",
         "clique no ambiente para ver o formulário com os agentes vinculados já marcados."),
        ("Inclua ou retire agentes: ",
         "desmarque um agente para retirá-lo ou informe códigos no campo Incluir agentes (sempre "
         "iniciados por agente, "
         "com sugestões dos agentes conhecidos). Código fora do padrão é recusado com mensagem no "
         "campo."),
        ("Salve e acompanhe: ",
         "salvar sem mudança só avisa (Nenhuma alteração: a lista de agentes do ambiente já era "
         "esta.) e não grava. Com mudança, a alteração é auditada como Agentes do ambiente "
         "(AGENT_ENVS_UPDATE, com a lista antes e depois) e, em até um ciclo do agente (cerca de "
         "10 s), o painel "
         "Agentes passa a mostrar o ambiente na lista do agente, sem reinício."),
    ])
    add_callout(
        doc,
        "O que muda para quem opera",
        "• Retirar um ambiente de um agente impede novos tickets daquele ambiente nesse agente; o "
        "que já está rodando termina normalmente.\n"
        "• Os ambientes de cada agente vêm só desta tela: a antiga chave [agent] environments do "
        "config.ini é recusada na subida.\n"
        "• Ambiente incluído com credencial inválida fica fora da fila do agente, com erro no "
        "log, sem derrubar o agente.",
    )
    add_screenshot(doc,
                   "CT-36_1.png",
                   "Agentes por Ambiente: lista dos ambientes com os agentes e a situação de cada "
                   "um")
    add_screenshot(doc,
                   "CT-36_2.png",
                   "Agentes do ambiente CLONE6: formulário com os agentes vinculados e o campo "
                   "Incluir agentes")
    add_screenshot(doc,
                   "CT-36_3.png", "Código de agente fora do padrão agente* recusado no formulário")
    add_screenshot(doc,
                   "CT-36_4.png",
                   "Painel Agentes: agente0001 passa a atender CLONE6 sem reiniciar")
    add_screenshot(doc,
                   "CT-36_5.png",
                   "Auditoria: alteração dos agentes do ambiente (AGENT_ENVS_UPDATE)")
    add_bullets(doc, [
        ("Ambiente sem agente: ",
         "um ambiente ativo sem nenhum agente aparece com Nenhum agente: o ambiente não roda "
         "scripts. Os tickets dele ficam Esperando e o painel Agentes mostra o quadro Fila sem "
         "atendente; ao vincular um agente, o ticket roda sem reiniciar o agente."),
    ])
    add_screenshot(doc, "CT-47_1.png", "Agentes por Ambiente: ambiente sem agente")
    add_screenshot(doc, "CT-47_2.png", "Painel de agentes: fila sem atendente")
    add_screenshot(doc,
                   "CT-47_3.png",
                   "Ticket do ambiente concluído depois do vínculo, sem reiniciar o agente")

    # --- 2.9 Configurações (CR-040) ---
    # Capturas do CT-39 da rodada oficial 20261224.
    doc.add_heading("2.9 Configurações (parâmetros do sistema sem editar arquivos)", level=2)
    add_routine_header(
        doc,
        "Ajustar os parâmetros de funcionamento do SSS (limites de envio, retenções, sessão e "
        "login, nível de log, execuções simultâneas de cada agente, variáveis repassadas aos "
        "scripts e outros) sem editar o config.ini nem reiniciar os processos. Os valores ficam "
        "no banco (tbsss_settings); as pastas e a conexão com o banco continuam nos arquivos do "
        "servidor.",
        "ADMINISTRAÇÃO → Configurações  (requer permissão MANAGE_SETTINGS, só do ADMINISTRADOR; "
        "sem ela a tela responde HTTP 403 e o item não aparece no menu)",
    )
    add_steps(doc, [
        ("Confira a lista: ",
         "a tela mostra todos os parâmetros configuráveis, num quadro Global (todos os "
         "processos) e num quadro por agente e por nó web, com o Padrão do sistema, o valor Em "
         "vigor, a Situação, a Faixa aceita e Vale a partir de. Sem cadastro, a linha diz Não "
         "configurado: segue o padrão do sistema (<valor>). Para um agente que ainda não subiu, "
         "informe o código em Outro agente ou nó web."),
        ("Edite: ",
         "o formulário mostra o padrão e a faixa ao lado do campo. Valor fora da faixa é "
         "recusado no campo, com o motivo (por exemplo, O mínimo é 1 (recebido: 0).), e nada é "
         "gravado; salvar o mesmo valor só avisa (Nenhuma alteração: o valor já era este.)."),
        ("Salve e acompanhe: ",
         "a linha passa a Configurado, com quem alterou e quando. O valor vale sem reiniciar: o "
         "servidor web relê a cada 30 segundos e o agente a cada ciclo (por exemplo, o limite "
         "mostrado na tela Upload muda em até 30 segundos)."),
        ("Volte ao padrão: ",
         "o botão Voltar ao padrão apaga o valor cadastrado e só aparece quando o parâmetro está "
         "configurado."),
    ])
    add_callout(
        doc,
        "Auditoria e o que fica nos arquivos",
        "• Toda gravação e toda volta ao padrão aparecem na Auditoria como Configurações "
        "(SETTINGS_UPDATE), com o valor antes e depois, por exemplo GLOBAL upload_max_size_mb: "
        "padrao (15360) -> 7; recusas e gravações sem mudança não geram linha.\n"
        "• O quadro Arquivos (só leitura) mostra as pastas ([storage]), a conexão com o banco "
        "(sem a senha) e a pasta base publicada por cada agente: esses valores mudam só nos "
        "arquivos do servidor.",
        fill_hex="EEF8F6",
        border_hex="4DAF9A",
    )
    add_screenshot(doc,
                   "CT-39_1.png",
                   "Configurações: parâmetros sem cadastro seguem o padrão do sistema")
    add_screenshot(doc,
                   "CT-39_2.png", "Configurações: valor fora da faixa recusado no campo")
    add_screenshot(doc,
                   "CT-39_3.png",
                   "Upload mostrando o limite de 7 MiB lido da configuração, sem reiniciar")
    add_screenshot(doc,
                   "CT-39_4.png",
                   "Auditoria: Configurações (SETTINGS_UPDATE) com o valor antes e depois")
    add_screenshot(doc,
                   "CT-39_5.png", "Configurações: 403 para o perfil sem MANAGE_SETTINGS")

    # --- 2.10 Manual e documentação na tela (CR-043 / CR-044) ---
    # Capturas do CT-40 da rodada oficial 20261224.
    doc.add_heading("2.10 Manual e documentação na tela (menu Ajuda)", level=2)
    add_routine_header(
        doc,
        "Ler este manual e, para quem administra o sistema, a documentação técnica (README.md "
        "e AGENTS.md) direto na tela, sempre na versão que está no servidor.",
        "AJUDA → Manual do usuário  (todo usuário autenticado)  •  AJUDA → Documentação técnica "
        "(requer permissão VIEW_TECH_DOCS, só do ADMINISTRADOR; sem ela a tela responde HTTP 403 "
        "e o item não aparece no menu)",
    )
    add_steps(doc, [
        ("Abra o documento: ",
         "a página mostra o título e a Última alteração do arquivo; o Sumário, à esquerda (acima "
         "do texto em telas estreitas), leva a cada seção com um clique."),
        ("Leia tabelas e código: ",
         "tabelas largas e blocos de código rolam dentro do próprio quadro, sem empurrar a "
         "página."),
        ("Troque de documento: ",
         "quem pode abrir mais de um documento vê a barra de botões no topo (Manual do usuário, "
         "README (especificação) e AGENTS (regras de código)), com o atual destacado."),
    ])
    add_callout(
        doc,
        "Sempre a versão do servidor",
        "• Quando o arquivo é atualizado, a próxima abertura já mostra a versão nova, sem "
        "reiniciar nada.\n"
        "• Links para sites externos aparecem como texto, com o endereço entre parênteses, e não "
        "abrem; as capturas locais deste manual aparecem diretamente na tela pela rota "
        "docs/image/<nome> (CR-044), enquanto nos documentos técnicos ou em referências externas "
        "imagens aparecem pelo texto alternativo.\n"
        "• A leitura não gera linha na Auditoria, como as demais consultas.",
        fill_hex="EEF8F6",
        border_hex="4DAF9A",
    )
    add_screenshot(doc, "CT-40_1.png", "Manual do usuário na tela, com o sumário")
    add_screenshot(doc,
                   "CT-40_2.png",
                   "README na tela, com a barra dos três documentos (VIEW_TECH_DOCS)")
    add_screenshot(doc, "CT-40_3.png", "Manual: seção aberta pelo sumário")
    add_screenshot(doc, "CT-40_4.png", "README: 403 para o perfil CONSULTA")

    # --- 2.11 Grupos de execução (CR-042) ---
    # Capturas do CT-41 da rodada oficial 20261224.
    doc.add_heading("2.11 Grupos de execução (scripts em sequência)", level=2)
    add_routine_header(
        doc,
        "Rodar vários scripts um depois do outro, cada um no seu ambiente, com um disparo só, e "
        "acompanhar a sequência numa tela. Cada passo do grupo é um ticket comum, com log, saída, "
        "cancelamento e reexecução.",
        "ADMINISTRAÇÃO → Grupos de Execução  (cadastro; requer MANAGE_EXEC_GROUPS, só do "
        "ADMINISTRADOR)  •  OPERAÇÃO → Execuções de Grupos  (disparo com EXEC_SCRIPT; "
        "consulta com VIEW_LOGS)",
    )
    add_steps(doc, [
        ("Cadastre o grupo: ",
         "Novo grupo, nome e Salvar; depois Incluir passo, com script, ambiente, "
         "respostas fixas e a regra Se o passo falhar (Parar o grupo ou Continuar). "
         "Subir, Descer e Remover mudam a ordem; Desativar impede novos disparos."),
        ("Dispare: ",
         "em Execuções de Grupos, Disparar no grupo e a prioridade, que vale para todos "
         "os passos. É preciso poder rodar todos os passos; um grupo tem no máximo uma "
         "execução em andamento."),
        ("Acompanhe: ",
         "o detalhe mostra cada passo (Não rodou, Esperando, Rodando, Deu certo, "
         "Deu erro, Cancelado) com o ticket e o log. Quando um passo termina, o agente "
         "cria o ticket do seguinte em até um ciclo (cerca de 10 s) ou encerra a "
         "execução."),
        ("Cancele ou retome: ",
         "Cancelar execução cancela o ticket do passo atual; Retomar (execução com erro "
         "ou cancelada) roda de novo do primeiro passo que não deu certo em diante, com "
         "as mesmas respostas do disparo e o ticket novo ligado ao anterior em "
         "Reexecuções."),
    ])
    add_callout(
        doc,
        "Como termina uma execução",
        "• Deu certo: todos os passos deram certo.\n"
        "• Deu erro: um passo com Parar o grupo falhou, ou todos rodaram e algum com Continuar "
        "falhou.\n"
        "• Cancelado: o ticket do passo atual foi cancelado, qualquer que seja a regra.\n"
        "• A execução segue os passos e as respostas do disparo; mudar o cadastro depois não a "
        "altera. Tudo fica na Auditoria (GROUP_RUN_*).",
        fill_hex="EEF8F6",
        border_hex="4DAF9A",
    )
    add_screenshot(doc, "CT-41_1.png", "Cadastro de um grupo com três passos")
    add_screenshot(doc, "CT-41_2.png", "Execução do grupo logo após o disparo")
    add_screenshot(doc,
                   "CT-41_3.png",
                   "Grupo terminado com erro: o passo 2 falhou e o passo 3 rodou por causa do "
                   "Continuar")
    add_screenshot(doc,
                   "CT-41_4.png", "Ticket de um passo com a linha Grupo de execução")
    add_screenshot(doc,
                   "CT-41_5.png",
                   "Passo refeito pela retomada, com o ticket anterior em Reexecuções")
    add_screenshot(doc,
                   "CT-41_6.png", "Grupo cancelado: o passo seguinte não rodou")
    add_screenshot(doc,
                   "CT-41_7.png",
                   "Auditoria do encerramento pelo agente (GROUP_RUN_FINISH, ator "
                   "SYSTEM:<agente>)")

    doc.add_page_break()

    # ========================== PARTE 3 — GUIA TECNICO DE SCRIPTS ==========================
    add_section_banner(doc, "Parte 3", "Guia Técnico para Desenvolvimento de Scripts")

    doc.add_heading("3.1 Contexto de Execução via SSS_CONTEXT_FILE (sss_context.env)", level=2)
    doc.add_paragraph(
        "Ao iniciar qualquer script, o agente grava os metadados e caminhos da execução no "
        "arquivo "
        "sss_context.env (permissão 0600, formato POSIX com shlex.quote) dentro de SSS_WORK_DIR "
        "(var/<agent_id>/works/ticket_<id>/sss_context.env) e exporta no ambiente do processo "
        "filho "
        "apenas: variáveis essenciais do SO/Oracle, SSS_CONTEXT_FILE e parâmetros marcados como "
        "sigilosos (SENSITIVE = 'Y'). As variáveis antigas não são mais exportadas diretamente no "
        "os.environ."
    )
    add_styled_table(
        doc,
        ["Chave em sss_context.env", "Descrição"],
        [
            ("SSS_TICKET_ID / SSS_ENVIRONMENT / SSS_AGENT_ID",
             "Identificador do ticket, ambiente alvo e nome do agente (agente*)."),
            ("SSS_SCRIPT_CODE / SSS_REQUESTED_BY",
             "Código do script cadastrado e login do solicitante."),
            ("SSS_WORK_DIR",
             "Pasta persistente do ticket (var/<agent_id>/works/ticket_<id>/), retida por 365 "
             "dias (work_dir_retention_days). Contém exec/ e sss_context.env."),
            ("SSS_SCRIPT_INPUT_DIR",
             "Pasta de entrada exclusiva do script (<input_base_dir>/script_<id>/, padrão "
             "var/inputs/script_<id>/), gerenciada em OPERAÇÃO → Entradas de Scripts e garantida "
             "pelo agente (modo 0750) antes do spawn."),
            ("SSS_OUTPUT_DIR",
             "Pasta de saída do ticket em disco compartilhado ([storage] output_base_dir); os "
             "arquivos gravados permanecem diretamente no disco até output_retention_days (padrão "
             "730 dias), sem BLOB no banco."),
            ("SSS_LOG_DIR / SSS_LOG_FILE",
             "Pasta e arquivo de log em disco compartilhado ([storage] log_base_dir, retenção "
             "padrão 730 dias via log_retention_days), lido/baixado pela Web com sigilos "
             "mascarados em tempo real (sem gravação no banco)."),
            ("SSS_UPLOAD_DIRS_FILE",
             "Caminho absoluto de var/<agent_id>/upload_dirs.env (0600), sincronizado "
             "periodicamente pelo agente e que declara SSS_UPLOAD_DIRS e SSS_UPLOAD_<CODE>_DIR "
             "(com backups em .bkp/ somente quando há alteração real)."),
            ("SSS_PARAMS_CSV",
             "Caminho de var/<agent_id>/params.csv (0600), com os Parâmetros Compartilhados "
             "ativos delimitados por | (cabeçalho group_code|sort_order|val_01..val_10). Leia com "
             "csv.DictReader(handle, delimiter=\"|\")."),
            ("SSS_UPLOAD_DIRS / SSS_UPLOAD_<CODE>_DIR (via upload_dirs.env)",
             "Lista CSV dos códigos ativos acessíveis no disco e caminho absoluto de cada "
             "diretório. Ausentes no disco são omitidos com aviso sem bloquear a execução."),
        ],
        (5.5, 11.5),
    )

    doc.add_heading("Leitura em Shell Script (.sh)", level=3)
    add_screenshot(doc,
                   "CT-30_1.png",
                   "Log do ticket validando SSS_WORK_DIR persistente (works/ticket_<id>/), HOME "
                   "em exec/ e modo 0640 (child_umask=0027)")
    add_code_block(
        doc,
        'if [ -n "${SSS_CONTEXT_FILE:-}" ] && [ -f "$SSS_CONTEXT_FILE" ]; then\n'
        '    set -a\n'
        '    . "$SSS_CONTEXT_FILE"\n'
        '    if [ -n "${SSS_UPLOAD_DIRS_FILE:-}" ] && [ -f "$SSS_UPLOAD_DIRS_FILE" ]; then\n'
        '        . "$SSS_UPLOAD_DIRS_FILE"\n'
        '        . "$SSS_CONTEXT_FILE"\n'
        '    fi\n'
        '    set +a\n'
        'fi\n'
        'echo "Ticket: $SSS_TICKET_ID | Work: $SSS_WORK_DIR | Entrada: $SSS_SCRIPT_INPUT_DIR | '
        'Uploads: $SSS_UPLOAD_DIRS"'
    )

    doc.add_heading("Leitura em Python 3.6+ (autossuficiente, compatível também com python3 -I)",
                    level=3)
    doc.add_paragraph(
        "No padrão python_isolated = false (tela Configurações), os scripts rodam sem -I/-E -s "
        "(enxergando módulos da "
        "própria pasta, extra_path, /usr/local/bin, $ORACLE_HOME/bin e PYTHONPATH via "
        "env_passthrough), "
        "com umask padrão child_umask = 0027 (0640/0750). Ainda assim, incorporar "
        "load_sss_context() "
        "mantém o script 100% portátil mesmo quando python_isolated = true estiver ativo:"
    )
    add_code_block(
        doc,
        'import os\n'
        'import shlex\n\n'
        'def _parse_env_file(path):\n'
        '    if not path or not os.path.isfile(path):\n'
        '        return {}\n'
        '    data = {}\n'
        '    with open(path, "r", encoding="utf-8") as f:\n'
        '        for raw in f:\n'
        '            line = raw.strip()\n'
        '            if not line or line.startswith("#") or "=" not in line:\n'
        '                continue\n'
        '            key, val = line.split("=", 1)\n'
        '            tokens = shlex.split(val)\n'
        '            data[key.strip()] = tokens[0] if tokens else ""\n'
        '    return data\n\n'
        'def load_sss_context():\n'
        '    ticket_ctx = _parse_env_file(os.environ.get("SSS_CONTEXT_FILE"))\n'
        '    if not ticket_ctx:\n'
        '        return {}\n'
        '    upload_file = ticket_ctx.get("SSS_UPLOAD_DIRS_FILE")\n'
        '    if upload_file and os.path.isfile(upload_file):\n'
        '        merged = _parse_env_file(upload_file)\n'
        '        merged.update(ticket_ctx)\n'
        '        return merged\n'
        '    return ticket_ctx'
    )

    doc.add_heading("3.2 Parâmetros Sigilosos (SENSITIVE = 'Y') e SQL*Plus Seguro", level=2)
    doc.add_paragraph(
        "Parâmetros marcados como Sigiloso nunca vão em argv, nunca são gravados em "
        "sss_context.env "
        "e nunca aparecem em logs — chegam apenas em memória via variável de ambiente "
        "(SSS_PARAM_<NOME> "
        "ou a variável cadastrada). Para conectar no Oracle via SQL*Plus sem expor a senha no ps "
        "-ef, "
        "use sempre sqlplus -s /nolog passando o CONNECT via stdin:"
    )
    add_code_block(
        doc,
        'sqlplus -s /nolog <<EOF\n'
        'WHENEVER SQLERROR EXIT SQL.SQLCODE\n'
        'CONNECT ${SSS_ENV_USER}/${SSS_ENV_PASS}@${SSS_ENV_DSN}\n'
        'SELECT SYSDATE FROM DUAL;\n'
        'EXIT;\n'
        'EOF'
    )

    doc.add_page_break()

    # ========================== APENDICE RAPIDO ==========================
    add_section_banner(doc,
                       "Referência Rápida",
                       "Recursos Extras, Saúde dos Agentes e Dicas do Dia a Dia")

    doc.add_heading("Painel de Agentes e Tema Escuro", level=2)
    doc.add_paragraph(
        "Para perfis com acesso operacional avançado/administrativo, a tela OPERAÇÃO → Agentes "
        "permite "
        "conferir em um só lugar o estado do(s) agente(s) (obrigatoriamente nomeados como "
        "agente*, ex.: "
        "agente0001 e agente0002), os ambientes atendidos (definidos em ADMINISTRAÇÃO → Agentes "
        "por Ambiente), o servidor hospedeiro, a versão instalada e a pasta "
        "base de scripts. Toda a interface adapta-se automaticamente ao tema escuro e a telas de "
        "celular."
    )
    add_screenshot(doc,
                   "CT-20_1.png",
                   "Painel Agentes mostrando agentes saudáveis e ambientes atendidos")
    add_screenshot(doc,
                   "CT-22_1.png", "Visualização do detalhe de um ticket no modo escuro automático")

    doc.add_heading("Glossário e Boas Práticas para Novos Integrantes", level=2)
    add_styled_table(
        doc,
        ["Termo / Dica", "O que significa na prática"],
        [
            ("Ticket (#<id>)",
             "Pedido individual para rodar um script em um ambiente. Sempre informe o número do "
             "ticket ao pedir apoio."),
            ("Agente (agente*) / Web (web*)",
             "Convenção obrigatória validada na subida: agentes iniciam com agente* e nós web com "
             "web*."),
            ("Faixa amarela no topo",
             "Indica que você está no ambiente DEV (porta 18000). Para execuções oficiais, "
             "confirme a porta 18001 (PROD, sem faixa)."),
            ("Campos sigilosos",
             "Senhas ou tokens informados em parâmetros chegam apenas em os.environ, são "
             "mascarados nos logs e nunca são gravados em sss_context.env."),
            ("Módulo Upload (em disco)",
             "File Explorer web (OPERAÇÃO → Upload) gravando direto em disco (até 15 GiB / 15.360 "
             "MiB, zero BLOB) com permissão UPLOAD_ACCESS e flags por diretório."),
            ("Entradas de Scripts (SCRIPT_INPUT_ACCESS)",
             "Explorador operacional por script (OPERAÇÃO → Entradas de Scripts) sobre a pasta "
             "exclusiva <input_base_dir>/script_<id>/ (padrão var/inputs/script_<id>/), entregue "
             "ao script em SSS_SCRIPT_INPUT_DIR, com escopo RBAC de scripts ativos e bloqueio de "
             "symlinks."),
            ("Arquivos de Scripts (MANAGE_SCRIPT_FILES)",
             "Gerenciador web (ADMINISTRAÇÃO → Arquivos de Scripts) para enviar, visualizar, "
             "baixar e restaurar backups (.bkp/) em scripts_ambiente/ (upload múltiplo atômico "
             "até 1 GB, Decisões 1A/2A/3A)."),
            ("Parâmetros Compartilhados (params.csv)",
             "Registros globais (ADMINISTRAÇÃO → Parâmetros Compartilhados) entregues a todo "
             "script no arquivo apontado por SSS_PARAMS_CSV; não confundir com a tela Parâmetros, "
             "que define as perguntas do disparo."),
            ("Agentes por Ambiente",
             "Tela (MANAGE_AGENT_ENVS) que define quais agentes atendem cada ambiente; o agente "
             "relê o vínculo a cada ciclo, sem reinício."),
            ("Retenção de works, outputs e logs",
             "A pasta works/ticket_<id>/ permanece 365 dias (work_dir_retention_days), enquanto "
             "as saídas (SSS_OUTPUT_DIR) e os logs em disco compartilhado permanecem 730 dias "
             "(output_retention_days e log_retention_days) antes do expurgo automático."),
        ],
        (4.8, 12.2),
    )

    os.makedirs(os.path.dirname(OUT_DOCX), exist_ok=True)
    doc.save(OUT_DOCX)
    print("GERADO: %s | figuras embutidas: %d | tamanho: %.2f MB" % (
        OUT_DOCX, FIG_COUNTER, os.path.getsize(OUT_DOCX) / (1024.0 * 1024.0)
    ))


if __name__ == "__main__":
    main()
