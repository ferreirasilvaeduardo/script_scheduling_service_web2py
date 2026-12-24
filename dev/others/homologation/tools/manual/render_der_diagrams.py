# -*- coding: utf-8 -*-
"""Gera diagramas SVG de alta precisao (Arquitetura + DER Macro + 4 DERs por dominio)
a partir do DDL real (docs/sql/01_deploy_sss_openrisow_tbsdev.sql) e renderiza em PNG 2x via
Chrome headless.

Os PNG vao para var/manual/diagrams (fora do git) ou para SSS_MANUAL_DIAG_DIR; o
build_technical_manual_docx.py le da mesma pasta. Rode antes do manual tecnico, com o Python
que tem
acesso ao node e ao puppeteer do roteiro de homologacao (PUPPETEER_MODULE, se preciso).
"""
import html
import json
import os
import re
import subprocess
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    "..", "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(REPO, "src"))
from sss.persistence import ddl_builder  # noqa: E402

SQL_FILE = os.path.join(REPO, "docs", "sql", "01_deploy_sss_openrisow_tbsdev.sql")
OUT_DIR = os.environ.get("SSS_MANUAL_DIAG_DIR") or os.path.join(REPO, "var", "manual", "diagrams")
os.makedirs(OUT_DIR, exist_ok=True)
N_FEATURES = len(ddl_builder.FEATURE_CATALOG)


def parse_ddl():
    with open(SQL_FILE, encoding="utf-8") as f:
        sql = f.read()

    tables = {}
    for m in re.finditer(
            r"CREATE TABLE openrisow\.tbsdev_(\w+)\s*\((.*?)\)\s*(?:LOB"
            r"\s*\([^;]+)?;", sql, re.S | re.I):
        t = m.group(1)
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
                ctype = re.sub(r"\s+(DEFAULT\s+.*|NOT NULL|NULL).*$", "", cdef, flags=re.I).strip()
                ctype = re.sub(r"\s+", " ", ctype)
                cols.append({"name": cname, "type": ctype, "not_null": nn, "raw": cdef})
        tables[t] = {"name": t,
                     "cols": cols, "pks": [], "fks": [], "uks": [], "checks": [], "indexes": []}

    for m in re.finditer(
            r"ALTER TABLE openrisow\.tbsdev_(\w+)\s+ADD CONSTRAINT\s+(\S+)"
            r"\s+([^;]+);", sql, re.S | re.I):
        t, cname, expr = m.group(1), m.group(2), " ".join(m.group(3).split())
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
                    "constraint": cname.replace("tbsdev_", "tbsss_"),
                    "col": fm.group(1).strip(),
                    "ref_table": fm.group(2).strip(),
                    "ref_col": fm.group(3).strip(),
                })
        elif up.startswith("UNIQUE"):
            um = re.search(r"UNIQUE\s*\(([^)]+)\)", expr, re.I)
            tables[t]["uks"].append({
                "constraint": cname.replace("tbsdev_", "tbsss_"),
                "cols": [c.strip() for c in um.group(1).split(",")],
            })
        elif up.startswith("CHECK"):
            tables[t]["checks"].append({
                "constraint": cname.replace("tbsdev_", "tbsss_"),
                "expr": expr[5:].strip(),
            })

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

    return tables


DOMAIN_COLORS = {
    "rbac": ("#5F0684", "#F6EFFA", "#C9A5DC"),
    "catalog": ("#1D6A5C", "#EEF8F5", "#93CFC3"),
    "exec": ("#1E4E8C", "#EFF4FB", "#9DBCE2"),
    "io_audit": ("#8F5B00", "#FDF8EC", "#E5C67E"),
}

TABLE_DOMAIN = {
    "profiles": "rbac",
    "features": "rbac",
    "profile_feature": "rbac",
    "environments": "rbac",
    "profile_env": "rbac",
    "users": "rbac",
    "profile_script": "rbac",
    "scripts": "catalog",
    "script_env": "catalog",
    "parameters": "catalog",
    "script_param": "catalog",
    "param_records": "catalog",
    "schedules": "exec",
    "tickets": "exec",
    "agents": "exec",
    "agent_envs": "exec",
    "exec_groups": "exec",
    "exec_group_steps": "exec",
    "group_runs": "exec",
    "group_run_steps": "exec",
    "upload_dirs": "io_audit",
    "settings": "io_audit",
    "audit": "io_audit",
    "control": "io_audit",
}


def esc(s):
    return html.escape(str(s), quote=True)


def svg_header(w, h, title):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} '
        f'{h}">\n'
        '<defs>\n'
        '  <style>\n'
        '    text { font-family: "DejaVu Sans", Arial, sans-serif; }\n'
        '    .mono { font-family: "DejaVu Sans Mono", Consolas, monospace; }\n'
        '  </style>\n'
        '  <filter id="shadow" x="-4%" y="-4%" width="108%" height="108%">\n'
        '    <feDropShadow dx="0" dy="2" stdDeviation="2.5" flood-color="#1A1025" '
        'flood-opacity="0.10"/>\n'
        '  </filter>\n'
        '  <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
        'markerHeight="7" orient="auto-start-reverse">\n'
        '    <path d="M 0 1 L 10 5 L 0 9 z" fill="#4A3F57"/>\n'
        '  </marker>\n'
        '  <marker id="arrow-purple" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
        'markerHeight="7" orient="auto-start-reverse">\n'
        '    <path d="M 0 1 L 10 5 L 0 9 z" fill="#5F0684"/>\n'
        '  </marker>\n'
        '  <marker id="arrow-teal" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
        'markerHeight="7" orient="auto-start-reverse">\n'
        '    <path d="M 0 1 L 10 5 L 0 9 z" fill="#1D6A5C"/>\n'
        '  </marker>\n'
        '  <marker id="crow-many" viewBox="0 0 14 14" refX="2" refY="7" markerWidth="10" '
        'markerHeight="10" orient="auto">\n'
        '    <path d="M 14 2 L 2 7 L 14 12 M 2 7 L 14 7" stroke="#4A3F57" stroke-width="1.6" '
        'fill="none"/>\n'
        '  </marker>\n'
        '  <marker id="crow-one" viewBox="0 0 12 12" refX="10" refY="6" markerWidth="9" '
        'markerHeight="9" orient="auto">\n'
        '    <path d="M 8 1 L 8 11 M 4 1 L 4 11" stroke="#4A3F57" stroke-width="1.6" '
        'fill="none"/>\n'
        '  </marker>\n'
        '</defs>\n'
        f'<rect width="{w}" height="{h}" fill="#FFFFFF"/>\n'
        f'<rect x="0" y="0" width="{w}" height="46" fill="#4A0A64"/>\n'
        f'<text x="20" y="29" fill="#FFFFFF" font-size="16" '
        f'font-weight="bold">{esc(title)}</text>\n'
    )


def render_table_box(tmeta, x, y, w, compact=False, ref_only=False):
    dom = TABLE_DOMAIN[tmeta["name"]]
    hdr, bg, brd = DOMAIN_COLORS[dom]
    if ref_only:
        hdr, bg, brd = "#6B7280", "#F9FAFB", "#CBD5E1"
    row_h = 18 if not compact else 17
    hdr_h = 28
    fk_cols = {fk["col"] for fk in tmeta["fks"]}
    uk_cols = set()
    for uk in tmeta["uks"]:
        uk_cols.update(uk["cols"])
    pk_cols = set(tmeta["pks"])

    if compact:
        # Mostra apenas PK, FKs e UKs + resumo
        show_cols = []
        for c in tmeta["cols"]:
            if c["name"] in pk_cols or c["name"] in fk_cols or c["name"] in uk_cols:
                show_cols.append(c)
        extra = len(tmeta["cols"]) - len(show_cols)
    else:
        show_cols = list(tmeta["cols"])
        extra = 0

    total_rows = len(show_cols) + (1 if extra > 0 else 0)
    h = hdr_h + total_rows * row_h + 8

    out = []
    out.append('<g filter="url(#shadow)">')
    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{bg}" stroke="{brd}" '
               f'stroke-width="1.5"/>')
    out.append(f'<path d="M {x+6} {y} H {x+w-6} Q {x+w} {y} {x+w} {y+6} V {y+hdr_h} H {x} V {y+6} '
               f'Q {x} {y} {x+6} {y} Z" fill="{hdr}"/>')
    prefix_tag = "tbsss_" + tmeta["name"]
    if ref_only:
        prefix_tag += " (ref)"
    out.append(f'<text x="{x+10}" y="{y+19}" fill="#FFFFFF" font-size="12" font-weight="bold" '
               f'class="mono">{esc(prefix_tag)}</text>')

    cy = y + hdr_h + 15
    for c in show_cols:
        badges = []
        if c["name"] in pk_cols:
            badges.append(("PK", "#5F0684"))
        if c["name"] in fk_cols:
            badges.append(("FK", "#1E4E8C"))
        if c["name"] in uk_cols and c["name"] not in pk_cols:
            badges.append(("UK", "#1D6A5C"))

        bx = x + 8
        for btxt, bcol in badges:
            bw = 24 if len(btxt) <= 2 else 36
            out.append(f'<rect x="{bx}" y="{cy-11}" width="{bw}" height="13" rx="3" '
                       f'fill="{bcol}"/>')
            out.append(f'<text x="{bx+bw/2}" y="{cy-1.5}" text-anchor="middle" fill="#FFFFFF" '
                       f'font-size="8.5" font-weight="bold">{btxt}</text>')
            bx += bw + 3

        cname_x = max(x + 38, bx + 2)
        nn_mark = "" if c["not_null"] else "?"
        out.append(f'<text x="{cname_x}" y="{cy-1}" fill="#111827" font-size="10.2" '
                   f'class="mono">{esc(c["name"] + nn_mark)}</text>')
        if not compact:
            short_type = c["type"].replace("VARCHAR2(",
                                           "V2(").replace(" CHAR)",
                                                          "c)").replace("NUMBER(", "NUM(")
            out.append(f'<text x="{x+w-8}" y="{cy-1}" text-anchor="end" fill="#4B5563" '
                       f'font-size="9.2" class="mono">{esc(short_type)}</text>')
        cy += row_h

    if extra > 0:
        out.append(f'<text x="{x+10}" y="{cy-1}" fill="#6B7280" font-size="9.5" '
                   f'font-style="italic">+ {extra} coluna(s) de dados/registro</text>')

    out.append('</g>')
    return "\n".join(out), (x, y, w, h)


def connect_boxes(b1, b2, label="", color="#4A3F57", bend=0, self_loop=False):
    x1, y1, w1, h1 = b1
    x2, y2, w2, h2 = b2
    if self_loop:
        sx = x1 + w1
        sy = y1 + 42
        ey = y1 + 86
        d = f"M {sx} {sy} C {sx+55} {sy-10}, {sx+55} {ey+10}, {sx} {ey}"
        lw = len(label) * 5.6 + 8
        lx, ly = sx + 44, (sy + ey) / 2.0 + 3
        lbl = (
            f'<rect x="{lx - lw/2:.1f}" y="{ly - 10:.1f}" width="{lw:.1f}" height="14" rx="3" '
            f'fill="#FFFFFF" fill-opacity="0.95" stroke="#D1D5DB" stroke-width="0.9"/>'
            f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="middle" fill="{color}" font-size="8.6" '
            f'class="mono">{esc(label)}</text>'
        ) if label else ""
        return (f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.5" '
                f'marker-start="url(#crow-many)" marker-end="url(#crow-one)"/>', lbl)

    cx1, cy1 = x1 + w1 / 2.0, y1 + h1 / 2.0
    cx2, cy2 = x2 + w2 / 2.0, y2 + h2 / 2.0
    dx, dy = cx2 - cx1, cy2 - cy1

    if abs(dx) >= abs(dy):
        if dx >= 0:
            p1 = (x1 + w1, cy1 + bend)
            p2 = (x2, cy2 + bend)
        else:
            p1 = (x1, cy1 + bend)
            p2 = (x2 + w2, cy2 + bend)
        mx = (p1[0] + p2[0]) / 2.0
        d = (f"M {p1[0]:.1f} {p1[1]:.1f} C {mx:.1f} {p1[1]:.1f}, "
             f"{mx:.1f} {p2[1]:.1f}, {p2[0]:.1f} {p2[1]:.1f}")
        lx, ly = mx, (p1[1] + p2[1]) / 2.0 - 5
    else:
        if dy >= 0:
            p1 = (cx1 + bend, y1 + h1)
            p2 = (cx2 + bend, y2)
        else:
            p1 = (cx1 + bend, y1)
            p2 = (cx2 + bend, y2 + h2)
        my = (p1[1] + p2[1]) / 2.0
        d = (f"M {p1[0]:.1f} {p1[1]:.1f} C {p1[0]:.1f} {my:.1f}, "
             f"{p2[0]:.1f} {my:.1f}, {p2[0]:.1f} {p2[1]:.1f}")
        lx, ly = (p1[0] + p2[0]) / 2.0 + 4, my - 4

    lbl_svg = ""
    if label:
        lw = len(label) * 5.6 + 8
        lbl_svg = (
            f'<rect x="{lx - lw/2:.1f}" y="{ly - 10:.1f}" width="{lw:.1f}" height="14" rx="3" '
            f'fill="#FFFFFF" fill-opacity="0.92" stroke="#E5E7EB" stroke-width="0.8"/>'
            f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="middle" fill="{color}" font-size="8.8" '
            f'class="mono">{esc(label)}</text>'
        )
    return (f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.5" '
            f'marker-start="url(#crow-many)" marker-end="url(#crow-one)"/>', lbl_svg)


def build_architecture_svg(n_tables):
    w, h = 1320, 760
    s = [svg_header(w, h,
                    "SSS — Arquitetura em Camadas (src/sss/) e Topologia de Execução (3067)")]

    # Coluna esquerda: Fluxo de Rede & Runtime (460px)
    s.append('<rect x="20" y="64" width="470" height="676" rx="8" fill="#FAF8FC" stroke="#D8C9E3" '
             'stroke-width="1.5"/>')
    s.append('<text x="36" y="88" fill="#4A0A64" font-size="13.5" font-weight="bold">Topologia '
             'Corporativa (DEV / PROD — brtlvlty3067sl)</text>')

    nodes = [
        (45, 108, 420, 62,
         "#5F0684",
         "#FFFFFF",
         "1. Estação Local (Navegador + Túnel Perna 2)",
         "http://127.0.0.1:18000 (DEV) | :18001 (PROD) → Clone 7"),
        (45, 200, 420, 62,
         "#2F7D6D",
         "#FFFFFF",
         "2. Bastion Clone 7 (10.238.10.109 — Perna 1 nohup)",
         "Encaminha 18000/18001 → 10.129.164.55 (127.0.0.1)"),
        (45, 294, 420, 78,
         "#4A0A64",
         "#FFFFFF",
         "3. Nó Web (web* — scripts/run_web.py)",
         "WSGI próprio (sem web2py) · CSP estrita · Cookie assinado\nUpload, Entradas, Saídas, "
         "Logs e Scripts em disco · instance/env.sh"),
        (45, 408, 420, 90,
         "#1E4E8C",
         "#FFFFFF",
         "4. Oracle Database 11gR2+ / 19c (GFPR — openrisow)",
         "Esquemas fixos: tbsdev_* (DEV) e tbsprd_* (PROD)\n%d tabelas · Zero LOBs (VARCHAR2(4000 "
         "CHAR)) · driver=cx_oracle\nCliente Oracle 12.2 · Binds obrigatórios · SQL "
         "11gR2" % n_tables),
        (45, 536, 420, 96,
         "#8F5B00",
         "#FFFFFF",
         "5. Agentes agente* (ambientes vindos do banco — Etapa 2)",
         "Vínculo em tbsss_agent_envs (Agentes por Ambiente), relido a cada ciclo\nContexto: "
         "SSS_CONTEXT_FILE + SSS_SCRIPT_INPUT_DIR + SSS_PARAMS_CSV\nSync periódica + .bkp/ · "
         "Retenção works (365d), outputs e logs (730d)"),
        (45, 656, 420, 66,
         "#374151",
         "#FFFFFF",
         "6. Disco Compartilhado (var/, logs, outputs, shared, inputs)",
         "works/ (365d), logs/ e outputs/ (730d), shared/, inputs/, scripts_ambiente/\n"
         "bin/sss-ctl.sh · bin/sss-keepalive.sh (cron) · bin/sss-update.sh"),
    ]
    for x, y, nw, nh, hdr, fg, t1, t2 in nodes:
        s.append('<g filter="url(#shadow)">')
        s.append(f'<rect x="{x}" y="{y}" width="{nw}" height="{nh}" rx="7" fill="#FFFFFF" '
                 f'stroke="{hdr}" stroke-width="1.6"/>')
        s.append(f'<path d="M {x+7} {y} H {x+nw-7} Q {x+nw} {y} {x+nw} {y+7} V {y+24} H {x} V '
                 f'{y+7} Q {x} {y} {x+7} {y} Z" fill="{hdr}"/>')
        s.append(f'<text x="{x+12}" y="{y+16}" fill="{fg}" font-size="11.2" '
                 f'font-weight="bold">{esc(t1)}</text>')
        for i, line in enumerate(t2.split("\n")):
            s.append(f'<text x="{x+12}" y="{y+41 + i*16}" fill="#1F2937" '
                     f'font-size="10">{esc(line)}</text>')
        s.append('</g>')

    for y1, y2 in ((170, 200), (262, 294), (372, 408), (498, 536), (632, 656)):
        s.append(f'<line x1="255" y1="{y1}" x2="255" y2="{y2}" stroke="#4A0A64" stroke-width="2" '
                 f'marker-end="url(#arrow-purple)"/>')

    # Coluna direita: Arquitetura de Camadas de src/sss/ (780px)
    s.append('<rect x="515" y="64" width="785" height="676" rx="8" fill="#FAF8FC" '
             'stroke="#D8C9E3" stroke-width="1.5"/>')
    s.append('<text x="535" y="88" fill="#4A0A64" font-size="13.5" font-weight="bold">Arquitetura '
             'de Camadas — Pacote src/sss/ (regra estrita: só importa camadas abaixo)</text>')

    layers = [
        (538, 108, 740, 56, "#4A0A64", "cli  (topo — invocada por scripts/<nome>.py)",
         "run_web · run_scheduler · init_db · generate_sql · check_env · health · probe_driver · "
         "migrations/"),
        (538, 178, 495, 76, "#5F0684", "web  (núcleo próprio — sem web2py nem Alpine)",
         "framework/ (app, routing, request, response, session, template, server, "
         "multipart)\napp/ (bootstrap, context, security) · controllers/ · templates/ · static/"),
        (1048, 178, 230, 236, "#8F5B00", "scheduler (agente)",
         "scheduler_loop\nexecutor · "
         "env_builder\nupload_dirs_sync\nparams_csv_sync\nschedule_expansion\ngroup_advance\n"
         "(upload_dirs, params.csv;\nSSS_SCRIPT_INPUT_DIR;\nLogs/saídas em disco;\n"
         "Expurgo 365d / 730d;\nnão importa ui/web)"),
        (538, 268, 495, 68, "#7B2D9E", "services  (regras de negócio e transações)",
         "auth · permissions · ticket · schedules · agents · audit · script_files\n"
         "script_inputs · output_browse · upload_explorer · docs · exec_groups · admin_*"),
        (538, 350, 495, 64, "#2F7D6D", "ui  (camada de apresentação pura)",
         "ui_helpers (status simples, catálogo MESSAGES, SVG) · ui_menu (menu por RBAC)"),
        (538, 428, 740, 74, "#1E4E8C", "persistence  (porta única do Oracle 11gR2+)",
         "db_conn (driver adaptativo, pool, binds) · ddl_builder (DDL + seed ASCII) · "
         "repo_factory\ncontracts/ (interfaces) · oracle/ (repositórios + scheduler_*) · fake/ "
         "(somente testes)"),
        (538, 516, 740, 62, "#2563EB", "config  (configuração, contexto e logs)",
         "sss_config · settings_catalog · settings_runtime · app_context · log_paths · "
         "sss_logging"),
        (538, 592, 740, 64, "#1D6A5C", "core  (regras puras sem I/O)",
         "sql_ident (%d tabelas, SCHEMA_VERSION=1) · security (PBKDF2 200k) · masking\nrbac (%d "
         "funcionalidades) · params_compiler · cron_parser · recurrence · markdown_html"
         % (n_tables, N_FEATURES)),
        (538, 670, 740, 56,
         "#374151", "platform  (base — somente biblioteca padrão, POSIX estrito)",
         "os_platform/ (posix) · input_area · upload_area · output_area · log_area · "
         "script_area · path_guard"),
    ]
    for x, y, lw, lh, hdr, t1, t2 in layers:
        s.append('<g filter="url(#shadow)">')
        s.append(f'<rect x="{x}" y="{y}" width="{lw}" height="{lh}" rx="6" fill="#FFFFFF" '
                 f'stroke="{hdr}" stroke-width="1.5"/>')
        s.append(f'<path d="M {x+6} {y} H {x+lw-6} Q {x+lw} {y} {x+lw} {y+6} V {y+22} H {x} V '
                 f'{y+6} Q {x} {y} {x+6} {y} Z" fill="{hdr}"/>')
        s.append(f'<text x="{x+10}" y="{y+15}" fill="#FFFFFF" font-size="11" '
                 f'font-weight="bold">{esc(t1)}</text>')
        for i, line in enumerate(t2.split("\n")):
            s.append(f'<text x="{x+10}" y="{y+38 + i*15}" fill="#1F2937" font-size="9.8" '
                     f'class="mono">{esc(line)}</text>')
        s.append('</g>')

    # Setas de dependencia entre camadas
    for y1, y2 in ((164, 178), (254, 268), (336, 350), (414, 428), (502, 516), (578, 592),
                   (656, 670)):
        s.append(f'<line x1="785" y1="{y1}" x2="785" y2="{y2}" stroke="#4A3F57" '
                 f'stroke-width="1.6" marker-end="url(#arrow)"/>')
    s.append('<line x1="1163" y1="164" x2="1163" y2="178" stroke="#4A3F57" stroke-width="1.6" '
             'marker-end="url(#arrow)"/>')
    s.append('<line x1="1163" y1="414" x2="1163" y2="428" stroke="#4A3F57" stroke-width="1.6" '
             'marker-end="url(#arrow)"/>')

    s.append('</svg>')
    path = os.path.join(OUT_DIR, "01_arquitetura_camadas.svg")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(s))
    return path, w, h


def build_macro_der_svg(tables):
    w, h = 1560, 1180
    total_fks = sum(len(t["fks"]) for t in tables.values())
    s = [svg_header(w, h,
                    "DER Macro — Panorama das %d Tabelas e %d Relacionamentos (Oracle 11gR2+, "
                    "SCHEMA_VERSION = 1)" % (len(tables), total_fks))]

    # Legenda no topo
    legends = [
        (20, "Domínio 1: Identidade e RBAC", "rbac"),
        (355, "Domínio 2: Catálogo e Parâmetros", "catalog"),
        (715, "Domínio 3: Agendamento, Fila, Grupos e Execução", "exec"),
        (1145, "Domínio 4: Upload, Config, Auditoria e Controle", "io_audit"),
    ]
    legends = [(lx,
                "%s (%d tabelas)" % (ltxt, sum(1 for v in TABLE_DOMAIN.values() if v == dom)), dom)
               for lx, ltxt, dom in legends]
    for lx, ltxt, dom in legends:
        hdr, bg, brd = DOMAIN_COLORS[dom]
        s.append(f'<rect x="{lx}" y="58" width="14" height="14" rx="3" fill="{hdr}"/>')
        s.append(f'<text x="{lx+20}" y="69" fill="#1F2937" font-size="11.2" '
                 f'font-weight="bold">{esc(ltxt)}</text>')

    # Posicionamento limpo em 5 faixas horizontais sem sobreposicao (24 tabelas)
    pos = {
        # Linha 1: RBAC
        "features": (25, 92, 200),
        "profile_feature": (245, 92, 210),
        "profiles": (475, 92, 200),
        "users": (695, 92, 210),
        "profile_env": (925, 92, 205),
        "environments": (1150, 92, 215),
        "profile_script": (475, 285, 205),
        # Linha 2: Catalogo
        "parameters": (25, 305, 210),
        "script_param": (255, 305, 205),
        "scripts": (700, 305, 215),
        "script_env": (940, 305, 205),
        "param_records": (1170, 305, 215),
        # Linha 3: Execucao (nucleo)
        "schedules": (35, 535, 280),
        "tickets": (385, 515, 340),
        "agents": (805, 535, 270),
        "agent_envs": (1145, 535, 250),
        # Linha 4: Execucao (grupos encadeados CR-042)
        "exec_groups": (35, 735, 260),
        "exec_group_steps": (355, 720, 300),
        "group_runs": (725, 735, 280),
        "group_run_steps": (1085, 720, 320),
        # Linha 5: Upload, Configuracoes, Auditoria e Controle
        "upload_dirs": (90, 940, 270),
        "settings": (430, 940, 270),
        "audit": (770, 940, 260),
        "control": (1100, 940, 260),
    }

    boxes = {}
    box_svgs = []
    for tname, (x, y, bw) in pos.items():
        svg_str, rect = render_table_box(tables[tname], x, y, bw, compact=True)
        boxes[tname] = rect
        box_svgs.append(svg_str)

    # Desenhar linhas de FK por baixo dos cards para clareza visual
    lines = []
    for tname, tmeta in tables.items():
        if tname not in boxes:
            continue
        for idx, fk in enumerate(tmeta["fks"]):
            rt = fk["ref_table"]
            if rt not in boxes:
                continue
            self_loop = (tname == rt)
            bend = (idx - 1) * 8 if len(tmeta["fks"]) > 1 else 0
            p_svg, _ = connect_boxes(boxes[tname], boxes[rt],
                                     label="", color="#7C6F8C", bend=bend, self_loop=self_loop)
            lines.append(p_svg)

    s.extend(lines)
    s.extend(box_svgs)

    # Nota de rodape
    s.append('<rect x="20" y="1128" width="1520" height="32" rx="4" fill="#F3EFF7" '
             'stroke="#D8C9E3"/>')
    s.append('<text x="34" y="1148" fill="#4A0A64" font-size="10.5">Prefixo lógico tbsss_* → '
             'físico fixo tbsdev_* (DEV) e tbsprd_* (PROD). Legenda: PK = Chave Primária · FK = '
             'Chave Estrangeira · UK = Chave Única · Zero LOBs (VARCHAR2 4000 CHAR) · Notação: '
             'pé-de-galinha (N) → traço duplo (1).</text>')
    s.append('</svg>')
    path = os.path.join(OUT_DIR, "02_der_macro.svg")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(s))
    return path, w, h


def build_domain_svg(filename, title, tables, layout, ref_tables=(), w=1420, h=860):
    s = [svg_header(w, h, title)]
    boxes = {}
    box_svgs = []
    for tname, (x, y, bw) in layout.items():
        is_ref = tname in ref_tables
        svg_str, rect = render_table_box(tables[tname], x, y, bw, compact=is_ref, ref_only=is_ref)
        boxes[tname] = rect
        box_svgs.append(svg_str)

    lines = []
    labels = []
    for tname in layout:
        if tname in ref_tables:
            continue
        tmeta = tables[tname]
        for idx, fk in enumerate(tmeta["fks"]):
            rt = fk["ref_table"]
            if rt not in boxes:
                continue
            self_loop = (tname == rt)
            bend = (idx - 1) * 14 if len(tmeta["fks"]) > 1 else 0
            p_svg, l_svg = connect_boxes(boxes[tname], boxes[rt], label=fk["col"],
                                         color="#4A3F57", bend=bend, self_loop=self_loop)
            lines.append(p_svg)
            if l_svg:
                labels.append(l_svg)

    s.extend(lines)
    s.extend(box_svgs)
    s.extend(labels)
    s.append('</svg>')
    path = os.path.join(OUT_DIR, filename)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(s))
    return path, w, h


def main():
    tables = parse_ddl()
    specs = []

    specs.append(build_architecture_svg(len(tables)))
    specs.append(build_macro_der_svg(tables))

    # Dominio 1: RBAC
    specs.append(build_domain_svg(
        "03_der_dominio_rbac.svg",
        "DER Detalhado — Domínio 1: Identidade, Perfis e Controle de Acesso (RBAC)",
        tables,
        layout={
            "features": (25, 70, 290),
            "profile_feature": (360, 70, 280),
            "profiles": (690, 70, 300),
            "users": (1040, 70, 345),
            "profile_env": (360, 370, 290),
            "environments": (700, 370, 310),
            "profile_script": (25, 370, 290),
            "scripts": (25, 620, 290),
        },
        ref_tables=("scripts",),
        w=1410, h=790,
    ))

    # Dominio 2: Catalogo
    specs.append(build_domain_svg(
        "04_der_dominio_catalogo.svg",
        "DER Detalhado — Domínio 2: Catálogo de Scripts, Homologação e Parâmetros",
        tables,
        layout={
            "parameters": (25, 70, 330),
            "script_param": (410, 70, 310),
            "scripts": (775, 70, 335),
            "script_env": (1145, 70, 275),
            "environments": (1145, 340, 275),
            "profile_script": (775, 470, 300),
            "param_records": (410, 400, 330),
        },
        ref_tables=("environments", "profile_script"),
        w=1445, h=820,
    ))

    # Dominio 3: Execucao (8 tabelas + 3 referencias)
    specs.append(build_domain_svg(
        "05_der_dominio_execucao.svg",
        "DER Detalhado — Domínio 3: Agendamentos, Fila de Tickets, Agentes e Grupos de "
        "Execução",
        tables,
        layout={
            "schedules": (25, 70, 345),
            "tickets": (420, 70, 405),
            "agents": (925, 70, 325),
            "agent_envs": (1285, 70, 305),
            "scripts": (25, 570, 290),
            "users": (925, 445, 290),
            "environments": (1285, 310, 305),
            "exec_groups": (25, 775, 340),
            "exec_group_steps": (410, 755, 360),
            "group_runs": (815, 735, 360),
            "group_run_steps": (1220, 735, 370),
        },
        ref_tables=("scripts", "users", "environments"),
        w=1615, h=1070,
    ))

    # Dominio 4: Upload em Disco, Configuracoes, Auditoria e Controle (4 tabelas)
    specs.append(build_domain_svg(
        "06_der_dominio_upload_auditoria.svg",
        "DER Detalhado — Domínio 4: Upload em Disco, Configurações (CR-040), Auditoria e "
        "Controle",
        tables,
        layout={
            "upload_dirs": (25, 75, 365),
            "settings": (425, 75, 360),
            "audit": (820, 75, 345),
            "control": (1200, 75, 315),
        },
        ref_tables=(),
        w=1540, h=390,
    ))

    # Renderiza todos os SVGs para PNG 2x via Node+Puppeteer
    manifest = [{"svg": p, "png": p.replace(".svg", ".png"), "w": w, "h": h} for p, w, h in specs]
    manifest_file = os.path.join(OUT_DIR, "manifest.json")
    with open(manifest_file, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    js = r"""
const fs = require('fs');
const os = require('os');
const path = require('path');
const candidates = [process.env.PUPPETEER_MODULE, 'puppeteer',
  path.join(os.homedir(), '.npm/_npx/668c188756b835f3/node_modules/puppeteer')].filter(Boolean);
let puppeteer;
for (const c of candidates) { try { puppeteer = require(c); break; } catch (e) {} }
const chrome = path.join(os.homedir(),
  '.cache/puppeteer/chrome/linux-131.0.6778.204/chrome-linux64/chrome');
const items = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
(async () => {
  const browser = await puppeteer.launch({
    headless: 'new',
    executablePath: fs.existsSync(chrome) ? chrome : undefined,
    args: ['--no-sandbox', '--disable-setuid-sandbox'],
  });
  try {
    const page = await browser.newPage();
    for (const it of items) {
      await page.setViewport({ width: it.w, height: it.h, deviceScaleFactor: 2 });
      const svg = fs.readFileSync(it.svg, 'utf8');
      const head = '<!doctype html><html><body style="margin:0;padding:0;background:#fff">';
      await page.setContent(head + svg + '</body></html>');
      await page.screenshot({ path: it.png, clip: { x: 0, y: 0, width: it.w, height: it.h } });
      console.log('PNG:', path.basename(it.png), `${it.w*2}x${it.h*2}`);
    }
  } finally {
    await browser.close();
  }
})();
"""
    js_path = os.path.join(OUT_DIR, "render_svgs.js")
    with open(js_path, "w", encoding="utf-8") as f:
        f.write(js)

    subprocess.run(["node", js_path, manifest_file], check=True)


if __name__ == "__main__":
    main()
