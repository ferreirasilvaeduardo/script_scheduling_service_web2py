# -*- coding: utf-8 -*-
"""Catálogo das configurações guardadas no banco (tbsss_settings, CR-040, fase C3).

Cada chave tem escopo fixo (GLOBAL, por agente ou por nó web), tipo, faixa e padrão (os que o
sss_config.SCHEMA tinha até a C6; `log_level` substitui `[logging] level`), além do nome simples,
da descrição e de "Vale a partir de" para a tela Configurações. Sem linha no banco, vale o padrão
daqui. `validate` é a função única de validação, da tela, do boot e da releitura. Desde a C6, as
chaves não ficam mais no SCHEMA: o arquivo as recusa
(docs/architecture/CR-040-settings-in-database.md,
§3, §6 e §7).
"""
import collections
import os
import re
from typing import Any, Dict, List, NamedTuple, Optional, Tuple, cast

from sss.config import sss_config
from sss.core import sql_ident

SCOPE_GLOBAL = sql_ident.SETTINGS_SCOPE_GLOBAL
KIND_GLOBAL = "global"
KIND_AGENT = "agent"
KIND_WEB = "web"
KINDS = (KIND_GLOBAL, KIND_AGENT, KIND_WEB)

_RE_AGENT = re.compile(sql_ident.AGENT_CODE_PATTERN)
_RE_WEB = re.compile(sql_ident.WEB_NAME_PATTERN)
_RE_CONTROL = re.compile(u"[\x00-\x1f\x7f]")
_RE_ENDPOINT = re.compile(r"[A-Za-z0-9._-]+:[0-9]{1,5}")
_RE_VAR_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_config = cast(Any, sss_config)  # sss_config ainda sem tipos no modo estrito

TYPE_INT = "int"
TYPE_ENUM = "enum"
TYPE_BOOL = "bool"
TYPE_REGEX = "regex"
TYPE_CSV = "list_csv"
TYPE_ENV_LIST = "env_list"
TYPE_PATH_LIST = "path_list"
TYPE_CONNECTION_MAP = "connection_map"
LIST_TYPES = (TYPE_CSV, TYPE_ENV_LIST, TYPE_PATH_LIST, TYPE_CONNECTION_MAP)

EMPTY_TEXT = u"(vazio)"
# Tamanho da coluna tbsss_settings.setting_value (VARCHAR2(1000 CHAR), CR-040 §4).
VALUE_MAX_LENGTH = 1000

SettingDef = NamedTuple("SettingDef", [
    ("key", str),
    ("scope_kind", str),
    ("type", str),
    ("default", Any),
    ("min_val", Optional[int]),
    ("max_val", Optional[int]),
    ("allowed", Tuple[str, ...]),
    ("regex", Optional[str]),
    ("label", str),
    ("description", str),
    ("range_text", str),
    ("applies_from", str),
    ("origin", Tuple[str, str]),
])


class SettingError(Exception):
    """Valor fora do catálogo: chave e motivo em português, para a tela e para o log."""

    def __init__(self, key: str, reason: str) -> None:
        super(SettingError, self).__init__(u"%s: %s" % (key, reason))
        self.key = key
        self.reason = reason


def _def(key: str, scope_kind: str, type_: str, default: Any, label: str, description: str,
         range_text: str, applies_from: str, origin: Tuple[str, str],
         min_val: Optional[int] = None, max_val: Optional[int] = None,
         allowed: Tuple[str, ...] = (), regex: Optional[str] = None) -> SettingDef:
    return SettingDef(key, scope_kind, type_, default, min_val, max_val, allowed, regex, label,
                      description, range_text, applies_from, origin)


_NEXT_TICKET = u"próximo ticket iniciado"
_NEXT_CLEANUP = u"próxima limpeza de pastas"
_NEXT_REQUEST = u"próxima requisição"
_AT_LEAST_ONE = u"número inteiro, 1 ou mais"
_RETENTION = u"1 a 3.650 dias"

CATALOG = collections.OrderedDict((d.key, d) for d in (
    # 3.1 Escopo GLOBAL (todos os processos)
    _def("misfire_policy", KIND_GLOBAL, TYPE_ENUM, "RUN_ONCE",
         u"Execução perdida dos agendamentos",
         u"O que fazer com uma execução agendada que passou da hora sem rodar (agente parado): "
         u"RUN_ONCE roda uma vez só; SKIP pula para a próxima.",
         u"RUN_ONCE ou SKIP",
         u"próximo desdobro; próxima abertura da tela de agendamentos",
         ("agent", "misfire_policy"), allowed=("RUN_ONCE", "SKIP")),
    _def("script_timeout_s", KIND_GLOBAL, TYPE_INT, 604800,
         u"Tempo máximo de um script (segundos)",
         u"Limite padrão de duração de cada execução; o tempo cadastrado no próprio script, "
         u"quando existe, vale no lugar deste.",
         u"1 a 9.999.999 segundos",
         u"próximo ticket iniciado (o timeout_s do script continua vencendo)",
         ("agent", "script_timeout_s"), min_val=1, max_val=9999999),
    _def("log_dir_min_free_mb", KIND_GLOBAL, TYPE_INT, 1024,
         u"Espaço livre mínimo para logs (MB)",
         u"O agente só pega um ticket novo se a pasta de logs tiver pelo menos este espaço livre; "
         u"0 desliga a verificação.",
         u"0 a 1.048.576 MB (0 desliga)",
         u"próxima checagem antes do claim",
         ("agent", "log_dir_min_free_mb"), min_val=0, max_val=1048576),
    _def("upload_dirs_max_backups", KIND_GLOBAL, TYPE_INT, 100,
         u"Cópias guardadas do upload_dirs.env",
         u"Quantas versões anteriores do arquivo de diretórios de Upload o agente guarda.",
         _AT_LEAST_ONE, u"próxima sincronização do upload_dirs.env",
         ("agent", "upload_dirs_max_backups"), min_val=1),
    _def("upload_dirs_sync_interval_seconds", KIND_GLOBAL, TYPE_INT, 30,
         u"Intervalo de sincronização dos diretórios de Upload (segundos)",
         u"De quanto em quanto tempo o agente confere os diretórios de Upload no banco.",
         _AT_LEAST_ONE, u"próximo ciclo",
         ("agent", "upload_dirs_sync_interval_seconds"), min_val=1),
    _def("params_max_backups", KIND_GLOBAL, TYPE_INT, 100,
         u"Cópias guardadas do params.csv",
         u"Quantas versões anteriores do arquivo de parâmetros compartilhados o agente guarda.",
         _AT_LEAST_ONE, u"próxima sincronização do params.csv",
         ("agent", "params_max_backups"), min_val=1),
    _def("params_sync_interval_seconds", KIND_GLOBAL, TYPE_INT, 30,
         u"Intervalo de sincronização dos parâmetros compartilhados (segundos)",
         u"De quanto em quanto tempo o agente confere os parâmetros compartilhados no banco.",
         _AT_LEAST_ONE, u"próximo ciclo",
         ("agent", "params_sync_interval_seconds"), min_val=1),
    _def("work_dir_retention_days", KIND_GLOBAL, TYPE_INT, 365,
         u"Dias guardando as pastas de trabalho",
         u"Depois deste prazo, a pasta de trabalho de cada execução é apagada.",
         _RETENTION, _NEXT_CLEANUP,
         ("storage", "work_dir_retention_days"), min_val=1, max_val=3650),
    _def("output_retention_days", KIND_GLOBAL, TYPE_INT, 730,
         u"Dias guardando as saídas",
         u"Depois deste prazo, a pasta de saída de cada execução é apagada.",
         _RETENTION, _NEXT_CLEANUP,
         ("storage", "output_retention_days"), min_val=1, max_val=3650),
    _def("log_retention_days", KIND_GLOBAL, TYPE_INT, 730,
         u"Dias guardando os logs das execuções",
         u"Depois deste prazo, os logs de cada execução são apagados.",
         _RETENTION, _NEXT_CLEANUP,
         ("storage", "log_retention_days"), min_val=1, max_val=3650),
    _def("upload_max_size_mb", KIND_GLOBAL, TYPE_INT, 15360,
         u"Tamanho máximo de um envio no Upload (MB)",
         u"Maior arquivo aceito no módulo Upload de Arquivos.",
         u"1 a 1.048.576 MB", u"próximo envio no módulo Upload",
         ("storage", "upload_max_size_mb"), min_val=1, max_val=1048576),
    _def("script_upload_max_size_mb", KIND_GLOBAL, TYPE_INT, 1024,
         u"Tamanho máximo de um envio em Arquivos de Scripts (MB)",
         u"Maior arquivo aceito na tela Arquivos de Scripts.",
         u"1 a 1.048.576 MB", u"próximo envio em Arquivos de Scripts",
         ("storage", "script_upload_max_size_mb"), min_val=1, max_val=1048576),
    _def("log_level", KIND_GLOBAL, TYPE_ENUM, "INFO",
         u"Nível do log da aplicação",
         u"Quanto detalhe os processos gravam no log: DEBUG é o mais detalhado; ERROR, o mínimo.",
         u"DEBUG, INFO, WARN ou ERROR", u"próximo registro de log",
         ("logging", "level"), allowed=("DEBUG", "INFO", "WARN", "ERROR")),
    _def("app_log_max_bytes", KIND_GLOBAL, TYPE_INT, 10485760,
         u"Tamanho de cada arquivo do log da aplicação (bytes)",
         u"Ao passar deste tamanho, o log da aplicação começa um arquivo novo.",
         u"1.024 a 1.073.741.824 bytes", u"próxima troca de arquivo do log da aplicação",
         ("logging", "app_log_max_bytes"), min_val=1024, max_val=1073741824),
    _def("max_local_log_size_bytes", KIND_GLOBAL, TYPE_INT, 52428800,
         u"Alerta de log grande de uma execução (bytes)",
         u"Quando o log de uma execução passa deste tamanho, o agente registra um alerta; "
         u"a execução continua.",
         u"1.024 a 10.737.418.240 bytes (só alerta)", _NEXT_TICKET,
         ("logging", "max_local_log_size_bytes"), min_val=1024, max_val=10737418240),
    _def("session_idle_timeout_s", KIND_GLOBAL, TYPE_INT, 1800,
         u"Sessão encerrada sem uso (segundos)",
         u"Tempo sem nenhuma ação na tela até a sessão do usuário ser encerrada.",
         u"1 a 86.400 segundos", _NEXT_REQUEST,
         ("web", "session_idle_timeout_s"), min_val=1, max_val=86400),
    _def("session_max_hours", KIND_GLOBAL, TYPE_INT, 12,
         u"Duração máxima da sessão (horas)",
         u"Mesmo em uso, a sessão termina depois deste tempo e o usuário entra de novo.",
         u"1 a 168 horas", u"próxima requisição (sessões além do novo limite expiram)",
         ("web", "session_max_hours"), min_val=1, max_val=168),
    _def("login_max_attempts", KIND_GLOBAL, TYPE_INT, 5,
         u"Tentativas de senha antes do bloqueio",
         u"Quantas senhas erradas seguidas bloqueiam a conta por um tempo.",
         u"1 a 99 tentativas", u"próxima tentativa de login",
         ("web", "login_max_attempts"), min_val=1, max_val=99),
    _def("login_lockout_s", KIND_GLOBAL, TYPE_INT, 900,
         u"Tempo de bloqueio da conta (segundos)",
         u"Por quanto tempo a conta fica bloqueada depois das tentativas erradas.",
         u"1 a 86.400 segundos", u"próximo bloqueio",
         ("web", "login_lockout_s"), min_val=1, max_val=86400),
    # 3.2 Escopo por agente (o escopo é o nome agente*)
    _def("max_parallel_jobs", KIND_AGENT, TYPE_INT, 8,
         u"Execuções ao mesmo tempo",
         u"Quantos tickets o agente roda em paralelo.",
         u"1 a 999",
         u"próxima abertura de vagas; baixar o número não interrompe o que roda, "
         u"só deixa de abrir vagas",
         ("agent", "max_parallel_jobs"), min_val=1, max_val=999),
    _def("env_passthrough", KIND_AGENT, TYPE_ENV_LIST, (),
         u"Variáveis do agente repassadas aos scripts",
         u"Nomes de variáveis de ambiente do agente que os scripts recebem, separados por "
         u"vírgula; variáveis bloqueadas e as definidas pelo próprio SSS não são aceitas.",
         u"nomes separados por vírgula", _NEXT_TICKET,
         ("agent", "env_passthrough")),
    _def("python_isolated", KIND_AGENT, TYPE_BOOL, False,
         u"Python em modo isolado",
         u"Roda os scripts Python isolados (-I ou -E -s): sem as variáveis PYTHON* e sem os "
         u"pacotes da pasta do usuário.",
         u"true ou false", _NEXT_TICKET,
         ("agent", "python_isolated")),
    _def("child_umask", KIND_AGENT, TYPE_REGEX, "0027",
         u"Permissões dos arquivos criados (umask)",
         u"Máscara de permissões dos arquivos que os scripts criam; o último dígito sempre "
         u"tira a escrita dos outros usuários.",
         u"3 ou 4 dígitos octais, como 0027 ou 022", _NEXT_TICKET,
         ("agent", "child_umask"), regex=r"^[0-7]{2,3}[2367]$"),
    _def("extra_path", KIND_AGENT, TYPE_PATH_LIST, (),
         u"Pastas extras no PATH dos scripts",
         u"Diretórios acrescentados ao PATH de cada execução, separados por dois-pontos.",
         u"caminhos absolutos separados por :", _NEXT_TICKET,
         ("agent", "extra_path")),
    _def("connection_map", KIND_AGENT, TYPE_CONNECTION_MAP, (),
         u"Redirecionamento local de conexões",
         u"Troca o host:porta do banco de um ambiente por outro ao montar a conexão do script "
         u"(por exemplo, um túnel local).",
         u"regras origem=destino separadas por vírgula, cada lado host:porta (porta 1 a 65535)",
         _NEXT_TICKET, ("connection_map", "*")),
    # 3.3 Escopo por nó web (o escopo é o nome web*)
    _def("trusted_proxies", KIND_WEB, TYPE_CSV, (),
         u"Proxies confiáveis",
         u"Endereços dos proxies na frente deste nó web, separados por vírgula, de onde o "
         u"endereço real do usuário é aceito.",
         u"endereços separados por vírgula", _NEXT_REQUEST,
         ("web", "trusted_proxies")),
))


def scope_kind(scope: Any) -> Optional[str]:
    """global, agent ou web pelo escopo (GLOBAL, agente*, web*); outro texto devolve None."""
    text = str(scope if scope is not None else "")
    if text == SCOPE_GLOBAL:
        return KIND_GLOBAL
    if _RE_AGENT.match(text):
        return KIND_AGENT
    if _RE_WEB.match(text):
        return KIND_WEB
    return None


def keys_for(scope: Any) -> List[str]:
    """Chaves do catálogo que pertencem ao escopo, na ordem do catálogo."""
    kind = scope_kind(scope)
    return [k for k, d in CATALOG.items() if d.scope_kind == kind]


def definition(key: Any) -> SettingDef:
    """Definição da chave; chave fora do catálogo lança SettingError."""
    item = CATALOG.get(str(key if key is not None else ""))
    if item is None:
        raise SettingError(str(key)[:64], u"chave fora do catálogo de configurações")
    return item


def is_list(key: str) -> bool:
    """Verdadeiro se o padrão da chave é a lista vazia (em branco volta ao padrão)."""
    return definition(key).type in LIST_TYPES


def to_text(key: str, value: Any) -> str:
    """Texto canônico de um valor já convertido (o que é gravado e mostrado)."""
    item = definition(key)
    if item.type == TYPE_BOOL:
        return "true" if value else "false"
    if item.type == TYPE_CONNECTION_MAP:
        return ", ".join("%s=%s" % pair for pair in value)
    if item.type == TYPE_PATH_LIST:
        return ":".join(value)
    if item.type in (TYPE_CSV, TYPE_ENV_LIST):
        return ", ".join(value)
    return str(value)


def default_text(key: str) -> str:
    """Padrão do sistema como texto da tela; lista vazia vira "(vazio)"."""
    item = definition(key)
    if item.type in LIST_TYPES and not item.default:
        return EMPTY_TEXT
    return to_text(key, item.default)


def _csv(text: str) -> List[str]:
    return [p.strip() for p in text.split(",") if p.strip()]


def _parse_int(item: SettingDef, text: str) -> int:
    if not re.fullmatch(r"[+-]?[0-9]+", text):
        raise SettingError(item.key, u"informe um número inteiro (recebido: %s)" % text[:40])
    number = int(text)
    if item.min_val is not None and number < item.min_val:
        raise SettingError(item.key, u"o mínimo é %d (recebido: %d)" % (item.min_val, number))
    if item.max_val is not None and number > item.max_val:
        raise SettingError(item.key, u"o máximo é %d (recebido: %d)" % (item.max_val, number))
    return number


def _parse_bool(item: SettingDef, text: str) -> bool:
    low = text.lower()
    if low in ("true", "1", "yes", "on"):
        return True
    if low in ("false", "0", "no", "off"):
        return False
    raise SettingError(item.key, u"use true ou false (recebido: %s)" % text[:40])


def _parse_env_list(item: SettingDef, text: str) -> Tuple[str, ...]:
    names = _csv(text)
    for name in names:
        if not _RE_VAR_NAME.fullmatch(name):
            raise SettingError(item.key, u"nome de variável inválido: %s" % name[:40])
        if _config.is_blocked_variable(name):
            raise SettingError(item.key, u"variável bloqueada ou definida pelo SSS: %s"
                               % name[:40])
    return tuple(names)


def _parse_path_list(item: SettingDef, text: str) -> Tuple[str, ...]:
    paths = []
    for entry in text.split(":"):
        entry = entry.strip()
        if not entry:
            continue
        if not os.path.isabs(entry):
            raise SettingError(item.key, u"cada diretório precisa ser um caminho absoluto: %s"
                               % entry[:80])
        paths.append(os.path.normpath(entry))
    return tuple(paths)


def _parse_connection_map(item: SettingDef, text: str) -> Tuple[Tuple[str, str], ...]:
    pairs = []  # type: List[Tuple[str, str]]
    seen = set()
    for rule in _csv(text):
        if rule.count("=") != 1:
            raise SettingError(item.key, u"use origem=destino em cada regra: %s" % rule[:80])
        origin, destination = [side.strip() for side in rule.split("=")]
        for endpoint in (origin, destination):
            if not _RE_ENDPOINT.fullmatch(endpoint):
                raise SettingError(item.key, u"cada lado precisa ser host:porta: %s"
                                   % endpoint[:80])
            port = int(endpoint.rsplit(":", 1)[1])
            if not 1 <= port <= 65535:
                raise SettingError(item.key, u"a porta deve estar entre 1 e 65535: %s"
                                   % endpoint[:80])
        if origin in seen:
            raise SettingError(item.key, u"origem repetida: %s" % origin[:80])
        seen.add(origin)
        pairs.append((origin, destination))
    return tuple(pairs)


def validate(key: Any, raw: Any) -> Tuple[Any, str]:
    """Valida o texto de uma chave e devolve (valor convertido, texto canônico a gravar).

    Texto em branco: nas chaves de lista, é o padrão (lista vazia, texto ""); nas demais,
    SettingError. Caracteres de controle são sempre recusados.
    """
    item = definition(key)
    text = "" if raw is None else str(raw)
    if _RE_CONTROL.search(text):
        raise SettingError(item.key, u"o valor contém caracteres de controle (como quebra de "
                                     u"linha ou tabulação)")
    text = text.strip()
    if not text:
        if item.type in LIST_TYPES:
            return item.default, ""
        raise SettingError(item.key, u"informe um valor ou use Voltar ao padrão")
    value = None  # type: Any
    if item.type == TYPE_INT:
        value = _parse_int(item, text)
    elif item.type == TYPE_ENUM:
        if text not in item.allowed:
            raise SettingError(item.key, u"use %s (recebido: %s)"
                               % (u" ou ".join(item.allowed), text[:40]))
        value = text
    elif item.type == TYPE_BOOL:
        value = _parse_bool(item, text)
    elif item.type == TYPE_REGEX:
        if not re.fullmatch(str(item.regex), text):
            raise SettingError(item.key, u"formato inválido: %s (%s)"
                               % (text[:40], item.range_text))
        value = text
    elif item.type == TYPE_ENV_LIST:
        value = _parse_env_list(item, text)
    elif item.type == TYPE_PATH_LIST:
        value = _parse_path_list(item, text)
    elif item.type == TYPE_CONNECTION_MAP:
        value = _parse_connection_map(item, text)
    else:
        value = tuple(_csv(text))
    canonical = to_text(item.key, value)
    if len(canonical) > VALUE_MAX_LENGTH:
        raise SettingError(item.key, u"o valor passa de %d caracteres" % VALUE_MAX_LENGTH)
    return value, canonical


def defaults() -> Dict[str, Any]:
    """Padrões do sistema de todas as chaves (valor convertido)."""
    return dict((key, item.default) for key, item in CATALOG.items())
