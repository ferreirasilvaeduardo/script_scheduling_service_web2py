# -*- coding: utf-8 -*-
"""Agentes por Ambiente (tbsss_agent_envs, Etapa 2; README §2.4.3, §4.3.D MANAGE_AGENT_ENVS).

Tela própria, editada por ambiente (decisão D4): a lista de agentes do ambiente é substituída por
diferença no repositório, com versão otimista própria (hash da lista lida) e auditoria
AGENT_ENVS_UPDATE na entidade tbsss_environments. A situação de cada agente vem de tbsss_agents:
ativo, parado ou nunca subiu. Segue docs/ADMIN_CRUD_PATTERN.md; não importa a camada web.
"""
import re
import threading
from typing import Any, Dict, Iterable, List, Optional, Tuple, cast

from sss.core import sql_ident
from sss.persistence.repo_errors import RepoConflict, RepoNotFound, RepoViolation
from sss.services import admin_crud
from sss.services.admin_crud import GENERAL_FIELD
from sss.ui import ui_helpers

_crud = cast(Any, admin_crud)
_ui = cast(Any, ui_helpers)

FEATURE = "MANAGE_AGENT_ENVS"
AUDIT_ACTION = "AGENT_ENVS_UPDATE"
NEW_FIELD = "new_agents"
AGENT_CODE_MAX = 30
MAX_AGENTS = 100
_RE_ID = re.compile(r"[0-9]{1,10}")
_RE_AGENT_CODE = re.compile(sql_ident.AGENT_CODE_PATTERN)
_RE_SEPARATORS = re.compile(r"[\s,;]+")
_RE_NAME_FILTER = re.compile(r"[A-Za-z0-9_]{1,30}")

ACTIVE = "ACTIVE"
STOPPED = "STOPPED"
NEVER = "NEVER"
# situação -> (rótulo, classe do selo, ícone); cor + ícone + texto, como no painel de agentes.
_STATUS = {
    ACTIVE: (u"Ativo", "sss-status-success", "status-success"),
    STOPPED: (u"Parado", "sss-status-cancelled", "status-cancelled"),
    NEVER: (u"Nunca subiu", "sss-status-pending", "status-pending"),
}

MSG_AGENT_INVALID = (u"Código de agente inválido: %s. Use agente seguido de até 24 letras "
                     u"minúsculas, dígitos, _ ou - (ex.: agente0001).")
MSG_TOO_MANY = u"Informe no máximo %d agentes por ambiente." % MAX_AGENTS
MSG_UNCHANGED = u"Nenhuma alteração: a lista de agentes do ambiente já era esta."


def _id(value: Any) -> Optional[int]:
    if isinstance(value, int) and not isinstance(value, bool):
        return value if value >= 1 else None
    txt = _crud.text(value, 11)
    if txt is None or not _RE_ID.fullmatch(txt) or int(txt) < 1:
        return None
    return int(txt)


def version(agent_codes: Iterable[str]) -> str:
    """Versão otimista da lista de agentes do ambiente (independe da ordem)."""
    return cast(str, _crud.state_hash(["agents", sorted(agent_codes)]))


def status_info(code: str) -> Dict[str, str]:
    """{code, label, css_class, icon} da situação do agente."""
    label, css_class, icon = _STATUS[code]
    return {"code": code, "label": label, "css_class": css_class, "icon": icon}


def normalize_filters(input_value: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Filtros da lista: name (trecho do ambiente) e active ('Y' | 'N')."""
    raw = input_value or {}
    filters = {}  # type: Dict[str, str]
    name = _crud.text(raw.get("name"), 30)
    if name and _RE_NAME_FILTER.fullmatch(name):
        filters["name"] = name
    active = _crud.text(raw.get("active"), 1)
    if active in ("Y", "N"):
        filters["active"] = active
    return filters


def split_codes(text: Any) -> List[str]:
    """Códigos digitados no campo livre, separados por vírgula, ponto e vírgula ou espaço."""
    return [c for c in _RE_SEPARATORS.split(str(text or "")) if c]


def _detail(codes: List[str]) -> str:
    return u", ".join(codes) if codes else u"(nenhum)"


class AdminAgentEnvsService(object):
    """Regras da tela Agentes por Ambiente com repositórios e log injetados."""

    def __init__(self, agent_envs: Any, catalog: Any, agents: Any, log: Any) -> None:
        self._agent_envs = agent_envs
        self._catalog = catalog
        self._agents = agents
        self._log = log

    def _known_agents(self) -> Dict[str, Dict[str, Any]]:
        return {a["code"]: a for a in self._agents.list() if a.get("code")}

    @staticmethod
    def _agent(code: str, known: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        row = known.get(code)
        if row is None:
            state = NEVER
        else:
            state = ACTIVE if row.get("status") == "ACTIVE" else STOPPED
        return {"code": code, "status": status_info(state),
                "hostname": (row or {}).get("hostname")}

    def _environment(self, environment_id: Any) -> Dict[str, Any]:
        eid = _id(environment_id)
        if eid is None:
            raise RepoNotFound("ambiente invalido")
        return cast(Dict[str, Any], self._catalog.environments_get(eid))

    def list(self, ctx: Dict[str, Any], filters: Dict[str, str], page: int,
             size: int) -> Dict[str, Any]:
        """Página de ambientes, cada um com os agentes vinculados e a situação de cada agente.

        Inclui `unlinked`: agentes de tbsss_agents sem nenhum ambiente (ficam ociosos, D7).
        """
        admin_crud.require_feature(ctx, FEATURE)
        result = dict(self._catalog.environments_list(filters=filters, page=page, size=size))
        links = {}  # type: Dict[int, List[str]]
        linked = set()
        for item in self._agent_envs.list():
            links.setdefault(item["environment_id"], []).append(item["agent_code"])
            linked.add(item["agent_code"])
        known = self._known_agents()
        items = []
        for env in result["items"]:
            row = dict(env)
            row.pop("environment_password_enc", None)
            row["agents"] = [self._agent(c, known) for c in sorted(links.get(env["id"], ()))]
            items.append(row)
        result["items"] = items
        result["unlinked"] = [self._agent(c, known) for c in sorted(set(known) - linked)]
        return result

    def form(self, ctx: Dict[str, Any], environment_id: Any) -> Dict[str, Any]:
        """Dados do formulário do ambiente: agentes vinculados, sugestões e versão.

        Lança RepoNotFound para id inexistente ou inválido.
        """
        admin_crud.require_feature(ctx, FEATURE)
        env = self._environment(environment_id)
        codes = self._agent_envs.get(env["id"])
        known = self._known_agents()
        return {
            "id": env["id"],
            "name": env["name"],
            "active": env.get("active") or "Y",
            "is_production": env.get("is_production") or "N",
            "agents": [self._agent(c, known) for c in codes],
            "suggestions": [c for c in sorted(known) if c not in codes],
            "marked": list(codes),
            "new_agents": "",
            "version": version(codes),
        }

    def save(self, ctx: Dict[str, Any], ip: str, environment_id: Any,
             raw: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Dict[str, str]]:
        """Valida e grava a lista de agentes do ambiente.

        raw: agents (lista marcada), new_agents (texto livre) e version (lida pela tela).
        Retorna (resultado, erros); resultado traz `agents` e `changed`.
        """
        admin_crud.require_feature(ctx, FEATURE)
        env = self._environment(environment_id)
        current = self._agent_envs.get(env["id"])
        errors = {}  # type: Dict[str, str]
        if (raw.get("version") or "") != version(current):
            errors[GENERAL_FIELD] = _ui.message("conflict")
        marked = [str(c).strip() for c in (raw.get("agents") or ()) if str(c).strip()]
        typed = split_codes(raw.get(NEW_FIELD))
        for code in marked + typed:
            if len(code) > AGENT_CODE_MAX or not _RE_AGENT_CODE.match(code):
                errors[NEW_FIELD] = MSG_AGENT_INVALID % code[:AGENT_CODE_MAX + 10]
                break
        wanted = sorted(set(marked + typed))
        if NEW_FIELD not in errors and len(wanted) > MAX_AGENTS:
            errors[NEW_FIELD] = MSG_TOO_MANY
        if errors:
            return None, errors
        if wanted == current:
            return {"agents": current, "changed": False}, {}
        detail = _crud.free_detail(u"agents: %s -> %s" % (_detail(current), _detail(wanted)))
        audit = _crud.audit_entry(ctx, ip, AUDIT_ACTION, detail)
        try:
            saved = self._agent_envs.save(env["id"], wanted, audit=audit,
                                          actor=ctx.get("login"), expected=current)
        except RepoConflict:
            return None, {GENERAL_FIELD: _ui.message("conflict")}
        except RepoViolation as exc:
            self._log.warning("vinculo de agentes rejeitado pelo repositorio (login=%s "
                              "constraint=%s)", ctx.get("login"), getattr(exc, "constraint", None),
                              extra={"action": AUDIT_ACTION})
            return None, {GENERAL_FIELD: _ui.message("internal_error")}
        self._log.info("agentes do ambiente alterados (login=%s environment=%s agents=%s)",
                       ctx.get("login"), env["name"], _detail(saved),
                       extra={"action": AUDIT_ACTION})
        return {"agents": saved, "changed": True}, {}


_default = None  # type: Optional[AdminAgentEnvsService]
_default_lock = threading.Lock()


def _service() -> AdminAgentEnvsService:
    global _default
    with _default_lock:
        if _default is None:
            # pylint: disable=import-outside-toplevel
            from sss.config import app_context, sss_logging
            from sss.persistence import repo_factory
            cfg = app_context.require_config()
            _default = AdminAgentEnvsService(
                agent_envs=repo_factory.get("agent_envs"),
                catalog=repo_factory.get("catalog"),
                agents=repo_factory.get("agents"),
                log=sss_logging.get_logger("sss_web", cfg),
            )
        return _default


def reset_default() -> None:
    """Descarta o singleton padrão (uso em testes)."""
    global _default
    with _default_lock:
        _default = None


def list_page(ctx: Dict[str, Any], filters: Dict[str, str], page: int,
              size: int) -> Dict[str, Any]:
    """Página de ambientes com os agentes (serviço padrão)."""
    return _service().list(ctx, filters, page, size)


def form(ctx: Dict[str, Any], environment_id: Any) -> Dict[str, Any]:
    """Formulário do vínculo de um ambiente (serviço padrão)."""
    return _service().form(ctx, environment_id)


def save(ctx: Dict[str, Any], ip: str, environment_id: Any,
         raw: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Dict[str, str]]:
    """Grava a lista de agentes do ambiente (serviço padrão)."""
    return _service().save(ctx, ip, environment_id, raw)
