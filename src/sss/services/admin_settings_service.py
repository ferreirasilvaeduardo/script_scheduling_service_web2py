# -*- coding: utf-8 -*-
"""Configurações (tbsss_settings, CR-040 fase C3; README §4.3.D MANAGE_SETTINGS e §4.4).

Regras da tela Configurações: lista todas as chaves do catálogo (settings_catalog) de cada escopo,
inclusive as não configuradas, que seguem o padrão do sistema. Gravar valida pela função única
do catálogo e guarda o texto canônico; "Voltar ao padrão" apaga a linha. Versão otimista própria
(hash do valor lido ou da ausência de linha) e auditoria SETTINGS_UPDATE na entidade
tbsss_settings, com entity_id nulo e o detalhe "<escopo> <chave>: <antes> -> <depois>" (seta e
"padrao" em ASCII, decisão D-H2a). Segue docs/ADMIN_CRUD_PATTERN.md; não importa a camada web.
"""
import threading
from typing import Any, Dict, Iterable, List, Optional, Tuple, cast

from sss.config import settings_catalog as catalog
from sss.persistence.repo_errors import RepoConflict, RepoNotFound, RepoViolation
from sss.services import admin_crud
from sss.services.admin_crud import GENERAL_FIELD
from sss.ui import ui_helpers

_crud = cast(Any, admin_crud)
_ui = cast(Any, ui_helpers)

FEATURE = "MANAGE_SETTINGS"
AUDIT_ACTION = "SETTINGS_UPDATE"
AUDIT_ENTITY = "tbsss_settings"
VALUE_FIELD = "value"

INTRO = (u"Estes são os parâmetros do sistema que podem ser configurados por aqui. Um parâmetro "
         u"que não for configurado segue o valor padrão do sistema, mostrado em cada linha.")
MSG_NOT_CONFIGURED = u"Não configurado: segue o padrão do sistema (%s)"
MSG_CONFIGURED = u"Configurado"
MSG_UNCHANGED = u"Nenhuma alteração: o valor já era este."
MSG_ALREADY_DEFAULT = u"Nenhuma alteração: o parâmetro já segue o padrão do sistema."
GROUP_TITLES = {
    catalog.KIND_GLOBAL: u"Global (todos os processos)",
    catalog.KIND_AGENT: u"Agente %s",
    catalog.KIND_WEB: u"Nó web %s",
}
_AUDIT_DEFAULT = u"padrao (%s)"
FILES_INTRO = (u"Estes valores ficam nos arquivos de configuração do servidor e não mudam por "
               u"esta tela: quem decide quais pastas e qual banco o SSS usa é o administrador do "
               u"servidor (CR-040, D-C4b).")
_STORAGE_KEYS = (
    ("shared_base_dir", u"Pasta compartilhada"),
    ("output_base_dir", u"Pasta das saídas"),
    ("log_base_dir", u"Pasta dos logs"),
    ("script_base_dir", u"Pasta base dos scripts"),
)
_ORACLE_KEYS = (
    ("user", u"Usuário do banco"),
    ("dsn", u"Conexão (DSN)"),
    ("owner", u"Owner das tabelas"),
    ("table_prefix", u"Prefixo das tabelas"),
    ("driver_mode", u"Modo do driver"),
)


def version(scope: str, key: str, value: Optional[str]) -> str:
    """Versão otimista de uma chave: o valor lido, ou a ausência de linha (None)."""
    return cast(str, _crud.state_hash(["settings", scope, key, value]))


def _audit_value(key: str, value: Optional[str]) -> str:
    if value is not None:
        return value
    default = catalog.default_text(key)
    return _AUDIT_DEFAULT % (u"vazio" if default == catalog.EMPTY_TEXT else default)


def _choices(item: Any) -> List[str]:
    """Valores de escolha da tela: os do enum; no bool, o texto canônico true e false."""
    if item.type == catalog.TYPE_BOOL:
        return [u"true", u"false"]
    return list(item.allowed)


def _group_title(scope: str, kind: str) -> str:
    title = GROUP_TITLES[kind]
    return title if kind == catalog.KIND_GLOBAL else title % scope


class AdminSettingsService(object):
    """Regras da tela Configurações com repositórios e log injetados."""

    def __init__(self, settings: Any, agents: Any, agent_envs: Any, log: Any) -> None:
        self._settings = settings
        self._agents = agents
        self._agent_envs = agent_envs
        self._log = log

    @staticmethod
    def _check(scope: Any, key: Any) -> Tuple[str, str]:
        """(escopo, tipo do escopo); escopo inválido ou chave ausente ou de outro escopo:
        RepoNotFound."""
        scope_n = str(scope if scope is not None else "").strip()
        kind = catalog.scope_kind(scope_n)
        if kind is None:
            raise RepoNotFound("escopo de configuracao invalido")
        if not isinstance(key, str) or key not in catalog.keys_for(scope_n):
            raise RepoNotFound("chave fora do escopo")
        return scope_n, kind

    def _rows(self, scopes: Optional[Iterable[str]] = None) -> Dict[Tuple[str, str], Any]:
        return dict(((r["scope"], r["setting_key"]), r) for r in self._settings.list(scopes))

    def _item(self, scope: str, key: str, row: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        item = catalog.CATALOG[key]
        default = catalog.default_text(key)
        value = row["setting_value"] if row is not None else None
        changed_by = changed_at = None
        if row is not None:
            changed_by = row.get("updated_by") or row.get("created_by")
            changed_at = row.get("updated_at") or row.get("created_at")
        return {
            "scope": scope, "key": key, "label": item.label, "description": item.description,
            "default_text": default, "value": value,
            "effective_text": value if value is not None else default,
            "configured": value is not None,
            "status_text": MSG_CONFIGURED if value is not None else MSG_NOT_CONFIGURED % default,
            "changed_by": changed_by, "changed_at": changed_at,
            "range_text": item.range_text, "applies_from": item.applies_from,
            "is_list": item.type in catalog.LIST_TYPES,
            "allowed": _choices(item), "version": version(scope, key, value),
        }

    def _known_scopes(self, rows: Dict[Tuple[str, str], Any], web_name: Optional[str],
                      extra_scope: Optional[str] = None) -> List[str]:
        agents = set(a.get("code") for a in self._agents.list())
        agents.update(r.get("agent_code") for r in self._agent_envs.list())
        known = set(scope for scope, _ in rows)
        known.update(c for c in agents if c)
        for name in (web_name, extra_scope):
            kind = catalog.scope_kind(name or "")
            if kind is not None and kind != catalog.KIND_GLOBAL:
                known.add(cast(str, name))
        kinds = dict((s, catalog.scope_kind(s)) for s in known)
        return ([s for s in sorted(known) if kinds[s] == catalog.KIND_AGENT]
                + [s for s in sorted(known) if kinds[s] == catalog.KIND_WEB])

    def overview(self, ctx: Dict[str, Any], web_name: Optional[str] = None,
                 extra_scope: Optional[str] = None) -> Dict[str, Any]:
        """Todos os parâmetros configuráveis: Global, cada agente conhecido e cada nó web.

        extra_scope: código agente* ou web* pedido na tela, mostrado mesmo sem linha; código
        inválido é ignorado (a tela avisa pela valid_scope).
        """
        _crud.require_feature(ctx, FEATURE)
        rows = self._rows()
        groups = []
        scopes = self._known_scopes(rows, web_name, extra_scope)
        for scope in [catalog.SCOPE_GLOBAL] + scopes:
            kind = cast(str, catalog.scope_kind(scope))
            groups.append({
                "scope": scope, "kind": kind, "title": _group_title(scope, kind),
                "items": [self._item(scope, key, rows.get((scope, key)))
                          for key in catalog.keys_for(scope)],
            })
        return {"intro": INTRO, "groups": groups}

    def files_panel(self, ctx: Dict[str, Any], cfg: Any) -> Dict[str, Any]:
        """Quadro "Arquivos", só leitura: caminhos do [storage], [oracle] sem senha, origens
        aceitas do nó web atual e a pasta base de scripts publicada por cada agente."""
        _crud.require_feature(ctx, FEATURE)
        storage = getattr(cfg, "storage", None)
        oracle = getattr(cfg, "oracle", None)
        web = getattr(cfg, "web", None)
        origins = getattr(web, "allowed_origins", None) or ()
        agents = [{"code": a.get("code"), "script_base_dir": a.get("script_base_dir")}
                  for a in self._agents.list() if a.get("code")]
        return {
            "intro": FILES_INTRO,
            "storage": [{"key": k, "label": label, "value": getattr(storage, k, None)}
                        for k, label in _STORAGE_KEYS],
            "oracle": [{"key": k, "label": label, "value": getattr(oracle, k, None)}
                       for k, label in _ORACLE_KEYS],
            "allowed_origins": u", ".join(str(o) for o in origins),
            "agents": agents,
        }

    def form(self, ctx: Dict[str, Any], scope: Any, key: Any) -> Dict[str, Any]:
        """Uma chave de um escopo (inclusive agente ou nó web ainda sem linha)."""
        _crud.require_feature(ctx, FEATURE)
        scope_n, kind = self._check(scope, key)
        row = self._rows([scope_n]).get((scope_n, str(key)))
        result = self._item(scope_n, str(key), row)
        result["title"] = _group_title(scope_n, kind)
        result["intro"] = INTRO
        return result

    def _audit(self, ctx: Dict[str, Any], ip: str, scope: str, key: str,
               before: Optional[str], after: Optional[str]) -> Dict[str, Any]:
        detail = _crud.free_detail(u"%s %s: %s -> %s" % (
            scope, key, _audit_value(key, before), _audit_value(key, after)))
        return cast(Dict[str, Any], _crud.audit_entry(ctx, ip, AUDIT_ACTION, detail))

    def _current(self, scope: str, key: str) -> Optional[str]:
        row = self._rows([scope]).get((scope, key))
        return row["setting_value"] if row is not None else None

    def _write(self, ctx: Dict[str, Any], scope: str, key: str, call: Any,
               ) -> Optional[Dict[str, str]]:
        """Executa a gravação no repositório; devolve os erros da tela ou None."""
        try:
            call()
        except RepoConflict:
            return {GENERAL_FIELD: _ui.message("conflict")}
        except RepoViolation as exc:
            self._log.warning("configuracao rejeitada pelo repositorio (login=%s scope=%s key=%s "
                              "constraint=%s)", ctx.get("login"), scope, key,
                              getattr(exc, "constraint", None), extra={"action": AUDIT_ACTION})
            return {GENERAL_FIELD: _ui.message("internal_error")}
        return None

    def save(self, ctx: Dict[str, Any], ip: str, scope: Any, key: Any,
             raw: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Dict[str, str]]:
        """Valida e grava o valor; lista em branco volta ao padrão.

        raw: value (texto digitado) e version (lida pela tela). Retorna (resultado, erros);
        resultado traz `changed`, `value` (None = padrão) e `message` quando nada mudou.
        """
        _crud.require_feature(ctx, FEATURE)
        scope_n, _ = self._check(scope, key)
        key_n = str(key)
        current = self._current(scope_n, key_n)
        if (raw.get("version") or "") != version(scope_n, key_n, current):
            return None, {GENERAL_FIELD: _ui.message("conflict")}
        try:
            _, text = catalog.validate(key_n, raw.get(VALUE_FIELD))
        except catalog.SettingError as exc:
            return None, {VALUE_FIELD: exc.reason[:1].upper() + exc.reason[1:] + u"."}
        if not text:
            return self._reset(ctx, ip, scope_n, key_n, current)
        if text == current:
            return {"changed": False, "value": current, "message": MSG_UNCHANGED}, {}
        audit = self._audit(ctx, ip, scope_n, key_n, current, text)
        errors = self._write(ctx, scope_n, key_n, lambda: self._settings.save(
            scope_n, key_n, text, current, audit=audit, actor=ctx.get("login")))
        if errors:
            return None, errors
        self._log.info("configuracao alterada (login=%s scope=%s key=%s)", ctx.get("login"),
                       scope_n, key_n, extra={"action": AUDIT_ACTION})
        return {"changed": True, "value": text}, {}

    def reset(self, ctx: Dict[str, Any], ip: str, scope: Any, key: Any,
              raw: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Dict[str, str]]:
        """"Voltar ao padrão": apaga a linha da chave; sem linha, nada muda."""
        _crud.require_feature(ctx, FEATURE)
        scope_n, _ = self._check(scope, key)
        key_n = str(key)
        current = self._current(scope_n, key_n)
        if (raw.get("version") or "") != version(scope_n, key_n, current):
            return None, {GENERAL_FIELD: _ui.message("conflict")}
        return self._reset(ctx, ip, scope_n, key_n, current)

    def _reset(self, ctx: Dict[str, Any], ip: str, scope: str, key: str,
               current: Optional[str]) -> Tuple[Optional[Dict[str, Any]], Dict[str, str]]:
        if current is None:
            return {"changed": False, "value": None, "message": MSG_ALREADY_DEFAULT}, {}
        audit = self._audit(ctx, ip, scope, key, current, None)
        errors = self._write(ctx, scope, key, lambda: self._settings.delete(
            scope, key, current, audit=audit, actor=ctx.get("login")))
        if errors:
            return None, errors
        self._log.info("configuracao voltou ao padrao (login=%s scope=%s key=%s)",
                       ctx.get("login"), scope, key, extra={"action": AUDIT_ACTION})
        return {"changed": True, "value": None}, {}


_default = None  # type: Optional[AdminSettingsService]
_default_lock = threading.Lock()


def _service() -> AdminSettingsService:
    global _default
    with _default_lock:
        if _default is None:
            # pylint: disable=import-outside-toplevel
            from sss.config import app_context, sss_logging
            from sss.persistence import repo_factory
            cfg = app_context.require_config()
            _default = AdminSettingsService(
                settings=repo_factory.get("settings"),
                agents=repo_factory.get("agents"),
                agent_envs=repo_factory.get("agent_envs"),
                log=sss_logging.get_logger("sss_web", cfg),
            )
        return _default


def reset_default() -> None:
    """Descarta o singleton padrão (uso em testes)."""
    global _default
    with _default_lock:
        _default = None


def valid_scope(scope: Any) -> bool:
    """Código de agente (agente*) ou nó web (web*) aceito pela regra da CK do escopo."""
    kind = catalog.scope_kind(scope if isinstance(scope, str) else "")
    return kind is not None and kind != catalog.KIND_GLOBAL


def overview(ctx: Dict[str, Any], web_name: Optional[str] = None,
             extra_scope: Optional[str] = None) -> Dict[str, Any]:
    """Todos os parâmetros configuráveis (serviço padrão)."""
    return _service().overview(ctx, web_name, extra_scope)


def files_panel(ctx: Dict[str, Any], cfg: Any) -> Dict[str, Any]:
    """Quadro "Arquivos" (serviço padrão)."""
    return _service().files_panel(ctx, cfg)


def form(ctx: Dict[str, Any], scope: Any, key: Any) -> Dict[str, Any]:
    """Uma chave de um escopo (serviço padrão)."""
    return _service().form(ctx, scope, key)


def save(ctx: Dict[str, Any], ip: str, scope: Any, key: Any,
         raw: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Dict[str, str]]:
    """Grava o valor de uma chave (serviço padrão)."""
    return _service().save(ctx, ip, scope, key, raw)


def reset(ctx: Dict[str, Any], ip: str, scope: Any, key: Any,
          raw: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Dict[str, str]]:
    """"Voltar ao padrão" de uma chave (serviço padrão)."""
    return _service().reset(ctx, ip, scope, key, raw)
