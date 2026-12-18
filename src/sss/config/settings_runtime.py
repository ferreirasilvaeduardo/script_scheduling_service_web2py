# -*- coding: utf-8 -*-
"""Configuração em vigor a partir do banco (tbsss_settings, CR-040 fase C5; README §8.12).

Lógica pura, sem acesso ao banco: recebe as linhas já lidas (escopo GLOBAL e o nome do processo)
e devolve a configuração efetiva, trocando no objeto de configuração os campos de origem de cada
chave do catálogo (settings_catalog). Sem linha, vale o padrão do sistema; o valor das chaves
migradas que ainda estiver no config.ini ou no common.ini é ignorado (decisão D-C5b), e a subida
avisa quais são. Quem lê o banco é o agente (scheduler_queue.settings) e o web
(settings_reload_service).
"""
import configparser
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from sss.config import settings_catalog as catalog

# Problema de uma linha: (escopo, chave, valor, motivo).
Problem = Tuple[str, str, str, str]


class SettingsInvalid(Exception):
    """Valor inválido no banco na subida: o processo recusa subir (código 11, CR-040 §6)."""

    def __init__(self, problems: Sequence[Problem]) -> None:
        self.problems = list(problems)
        super().__init__("; ".join(describe(p) for p in self.problems))


def describe(problem: Problem) -> str:
    """Texto de log de um problema, sem o valor inteiro (até 80 caracteres)."""
    scope, key, value, reason = problem
    return "%s %s=%r: %s" % (scope, key, value[:80], reason)


def role_keys(scope: str) -> List[str]:
    """Chaves que valem para o processo: as globais e as do tipo do próprio escopo."""
    return catalog.keys_for(catalog.SCOPE_GLOBAL) + catalog.keys_for(scope)


def resolve(rows: Iterable[Dict[str, Any]], scope: str
            ) -> Tuple[Dict[str, Any], Dict[str, str], List[Problem], List[Tuple[str, str]]]:
    """Valores do processo a partir das linhas lidas.

    Devolve (valores, textos, inválidos, desconhecidas): valores convertidos de todas as chaves do
    processo (padrão quando não há linha), o texto canônico de cada chave com linha válida,
    as linhas inválidas e as linhas com chave fora do catálogo do escopo. Linhas de outros escopos
    são ignoradas. Uma chave inválida fica fora de `valores` (quem chama decide o que vale).
    """
    keys = role_keys(scope)
    wanted = {catalog.SCOPE_GLOBAL: set(catalog.keys_for(catalog.SCOPE_GLOBAL)),
              scope: set(catalog.keys_for(scope))}
    values = dict((key, catalog.CATALOG[key].default) for key in keys)
    texts = {}  # type: Dict[str, str]
    invalid = []  # type: List[Problem]
    unknown = []  # type: List[Tuple[str, str]]
    for row in rows:
        row_scope, key = row.get("scope"), row.get("setting_key")
        if row_scope not in wanted:
            continue
        raw = row.get("setting_value")
        if key not in wanted[row_scope]:
            unknown.append((str(row_scope), str(key)))
            continue
        try:
            value, text = catalog.validate(key, raw)
        except catalog.SettingError as exc:
            invalid.append((str(row_scope), str(key), str(raw), exc.reason))
            values.pop(str(key), None)
            continue
        values[str(key)] = value
        texts[str(key)] = text
    return values, texts, invalid, unknown


def _runtime_value(key: str, value: Any) -> Any:
    """Valor no formato que o código já usa: extra_path é texto com ':' (ou None sem pastas)."""
    if catalog.CATALOG[key].type == catalog.TYPE_PATH_LIST:
        return ":".join(value) if value else None
    return value


def apply(cfg: Any, values: Dict[str, Any]) -> Any:
    """Configuração com os campos de origem trocados pelos valores.

    Só troca em configurações do sss_config (namedtuple); seção ausente ou campo que a seção não
    tem ficam como estão.
    """
    sections = {}  # type: Dict[str, Dict[str, Any]]
    top = {}  # type: Dict[str, Any]
    for key, value in values.items():
        section, field = catalog.CATALOG[key].origin
        if section == "connection_map":
            top["connection_map"] = tuple(value)
            continue
        sections.setdefault(section, {})[field] = _runtime_value(key, value)
    for section, fields in sections.items():
        current = getattr(cfg, section, None)
        if current is None or not hasattr(current, "_replace"):
            continue
        known = dict((f, v) for f, v in fields.items() if f in current._fields)
        if known:
            top[section] = current._replace(**known)
    if not top or not hasattr(cfg, "_replace"):
        return cfg  # sem nada a trocar, ou configuracao montada a mao (testes): fica como esta
    return cfg._replace(**dict((k, v) for k, v in top.items() if k in cfg._fields))


def process_scope(cfg: Any) -> str:
    """Escopo do processo: o nome em [app] name (agente* ou web*)."""
    return str(getattr(getattr(cfg, "app", None), "name", None) or "")


def with_defaults(cfg: Any) -> Any:
    """Configuração com os padrões do catálogo nas chaves do processo (antes da leitura do banco).

    O valor que ainda estiver no arquivo deixa de valer (D-C5b); o log da subida usa o padrão.
    """
    return apply(cfg, dict((k, catalog.CATALOG[k].default) for k in role_keys(process_scope(cfg))))


def _file_keys(path: Optional[str]) -> Set[Tuple[str, str]]:
    if not path:
        return set()
    parser = configparser.ConfigParser(interpolation=None, strict=False,
                                       inline_comment_prefixes=(";", "#"))
    try:
        with open(path, encoding="utf-8") as handle:
            parser.read_file(handle)
    except (OSError, configparser.Error, UnicodeDecodeError):
        return set()  # o loader do config já recusou ou avisou sobre o arquivo
    found = set()
    for section in parser.sections():
        for option in parser.options(section):
            found.add((section.strip().lower(), option.strip().lower()))
    return found


def ignored_file_keys(cfg: Any) -> List[str]:
    """Chaves migradas ainda escritas no config.ini ou no common.ini do processo (D-C5b).

    O valor delas não vale mais. max_parallel_jobs continua obrigatória no config do agente
    como sinal do papel até a fase C6, mas o valor também vem do banco.
    """
    app = getattr(cfg, "app", None)
    found = set()  # type: Set[Tuple[str, str]]
    for path in (getattr(app, "config_path", None), getattr(app, "common_path", None)):
        found.update(_file_keys(path))
    result = []
    for key, item in catalog.CATALOG.items():
        section, field = item.origin
        if section == "connection_map":
            if any(s == "connection_map" for s, _ in found):
                result.append("[connection_map]")
        elif (section, field) in found:
            result.append("[%s] %s" % (section, field))
    return result


class SettingsState(object):
    """Últimos valores válidos de um processo e os avisos já dados (releitura, CR-040 §6).

    boot() recusa valor inválido (SettingsInvalid); refresh() mantém o último valor válido da
    chave inválida e avisa uma vez por escopo, chave e valor. Linhas com chave fora do catálogo
    geram WARN uma vez por escopo e chave.
    """

    def __init__(self, scope: str, log: Any) -> None:
        self.scope = scope
        self._log = log
        self._values = None  # type: Optional[Dict[str, Any]]
        self._warned = set()  # type: Set[Tuple[str, ...]]

    @property
    def values(self) -> Dict[str, Any]:
        """Valores em vigor (padrões antes da primeira leitura)."""
        if self._values is None:
            return dict((k, catalog.CATALOG[k].default) for k in role_keys(self.scope))
        return dict(self._values)

    def _warn_unknown(self, unknown: Sequence[Tuple[str, str]]) -> None:
        for scope, key in unknown:
            mark = ("unknown", scope, key)
            if mark not in self._warned:
                self._warned.add(mark)
                self._log.warning("configuracao ignorada: chave %s fora do catalogo do escopo %s "
                                  "(CR-040)", key[:64], scope, extra={"action": "CONFIG"})

    def boot(self, cfg: Any, rows: Iterable[Dict[str, Any]]) -> Any:
        """Primeira leitura: valor inválido recusa a subida; devolve a configuração efetiva."""
        values, _, invalid, unknown = resolve(rows, self.scope)
        if invalid:
            raise SettingsInvalid(invalid)
        self._warn_unknown(unknown)
        self._values = values
        return apply(cfg, values)

    def refresh(self, cfg: Any, rows: Iterable[Dict[str, Any]]) -> Tuple[Any, List[str]]:
        """Releitura: devolve (configuração efetiva, mudanças "chave: antes -> depois")."""
        before = self.values
        values, _, invalid, unknown = resolve(rows, self.scope)
        for problem in invalid:
            scope, key, value, _ = problem
            values[key] = before[key]
            mark = ("invalid", scope, key, value)
            if mark not in self._warned:
                self._warned.add(mark)
                self._log.warning("configuracao invalida ignorada, segue o ultimo valor "
                                  "valido: %s",
                                  describe(problem), extra={"action": "CONFIG"})
        self._warn_unknown(unknown)
        changes = []
        for key in role_keys(self.scope):
            old, new = catalog.to_text(key, before[key]), catalog.to_text(key, values[key])
            if old != new:
                changes.append("%s: %s -> %s" % (key, old or "(vazio)", new or "(vazio)"))
        self._values = values
        return apply(cfg, values), changes
