# -*- coding: utf-8 -*-
"""Navegacao derivada das funcionalidades do perfil (README §4.3.D).

Funcao pura: nao importa gluon nem acessa repositorios.
"""

# CANCEL_TICKET e uma acao dentro das telas de tickets, nao uma tela propria; fica fora do menu.
# O codigo do item pode ser uma tupla: o item aparece com qualquer um deles. Tickets vale para
# EXEC_SCRIPT (proprios) e VIEW_LOGS (ambientes), como ticket_service.can_query (CR-017).
_CATALOG = (
    ("OPERATION", u"Operação", (
        # Um so caminho para rodar: os cartoes levam ao disparo ja com script e ambiente (CR-017b).
        ("EXEC_SCRIPT", u"Rodar um script", "tickets", "catalog", "icon-play"),
        (("VIEW_LOGS", "EXEC_SCRIPT"), u"Tickets", "tickets", "index", "icon-list"),
        # Disparo e acompanhamento dos grupos de execucao (CR-042 G5), no escopo da lista de tickets.
        (("EXEC_SCRIPT", "VIEW_LOGS"), u"Execuções de Grupos", "exec_groups", "index", "icon-play"),
        # Navegacao pelas saidas guardadas no banco, com download do zip ou de um arquivo (CR-020a).
        ("DOWNLOAD_OUTPUT", u"Saídas", "outputs", "index", "icon-download"),
        # Modulo Upload 100% em disco (Fase 2): File Explorer sobre diretorios ativos cadastrados.
        ("UPLOAD_ACCESS", u"Upload", "upload", "index", "icon-folder"),
        # Explorador de arquivos de entrada exclusivos por script (<input_base_dir>/script_<id>/).
        ("SCRIPT_INPUT_ACCESS", u"Entradas de Scripts", "inputs", "index", "icon-folder"),
        # Telas que antes so abriam por botao ou aba (CR-017c): o que vai rodar e a saude dos agentes.
        ("MANAGE_SCHEDULES", u"Agenda", "schedules", "agenda", "icon-calendar"),
        ("VIEW_AUDIT", u"Agentes", "audit", "agents", "icon-server"),
    )),
    ("ADMIN", u"Administração", (
        ("MANAGE_USERS", u"Gestão de Usuários", "admin_users", "index", "icon-users"),
        ("MANAGE_PROFILES", u"Gestão de Perfis", "admin_profiles", "index", "icon-shield"),
        ("MANAGE_ENVIRONMENTS", u"Gestão de Ambientes", "admin_environments", "index", "icon-server"),
        # Quais agentes atendem cada ambiente (Etapa 2, D4): o agente relê o vínculo a cada ciclo.
        ("MANAGE_AGENT_ENVS", u"Agentes por Ambiente", "admin_agent_envs", "index", "icon-server"),
        ("MANAGE_SCRIPTS", u"Gestão de Scripts", "admin_scripts", "index", "icon-file-code"),
        ("MANAGE_SCRIPT_FILES", u"Arquivos de Scripts", "script_files", "index", "icon-folder"),
        ("MANAGE_PARAMETERS", u"Gestão de Parâmetros", "admin_parameters", "index", "icon-sliders"),
        (("VIEW_PARAM_RECORDS", "MANAGE_PARAM_RECORDS"), u"Parâmetros Compartilhados", "admin_param_records",
         "index", "icon-sliders"),
        ("MANAGE_SCHEDULES", u"Regras de Agendamento", "schedules", "index", "icon-calendar"),
        # Scripts em sequencia, cada passo no seu ambiente (CR-042 G4): so o cadastro.
        ("MANAGE_EXEC_GROUPS", u"Grupos de Execução", "admin_exec_groups", "index", "icon-list"),
        ("MANAGE_UPLOAD_DIRS", u"Diretórios de Upload", "admin_upload_dirs", "index", "icon-folder"),
        # Parametros do sistema guardados no banco; sem cadastro vale o padrao (CR-040, C4).
        ("MANAGE_SETTINGS", u"Configurações", "admin_settings", "index", "icon-sliders"),
        ("VIEW_AUDIT", u"Auditoria", "audit", "index", "icon-audit"),
    )),
    # Documentos em HTML (CR-043): o manual vale para todo usuario autenticado (codigo None, sem
    # funcionalidade exigida); a documentacao tecnica abre o README, e a barra da pagina, o AGENTS.
    ("HELP", u"Ajuda", (
        (None, u"Manual do usuário", "docs", "manual", "icon-eye"),
        ("VIEW_TECH_DOCS", u"Documentação técnica", "docs", "readme", "icon-file-code"),
    )),
)


def build_menu(features, is_admin, current_route=None):
    """Monta as secoes OPERACAO, ADMIN e AJUDA visiveis ao perfil.

    features: iteravel de codigos concedidos ao perfil.
    is_admin: perfil administrativo (True ou 'Y') ve todo o catalogo.
    current_route: tupla (controller, function) para marcar o item ativo.
    Retorna lista de {section, title, items: [{code, label, route, icon, active}]},
    omitindo secoes sem itens. Item de codigo None (manual do usuario, CR-043) aparece para todo
    usuario ativo; quem chama so monta o menu de sessao revalidada.
    """
    admin = is_admin is True or is_admin == "Y"
    granted = frozenset(features or ())
    current = tuple(current_route) if current_route else None

    menu = []
    for section, title, items in _CATALOG:
        visible = []
        for code, label, controller, function, icon in items:
            codes = code if isinstance(code, tuple) else (code,)
            if code is not None and not (admin or granted.intersection(codes)):
                continue
            visible.append({
                "code": codes[0],
                "label": label,
                "route": (controller, function),
                "icon": icon,
                "active": current == (controller, function),
            })
        if visible:
            menu.append({"section": section, "title": title, "items": visible})
    return menu
