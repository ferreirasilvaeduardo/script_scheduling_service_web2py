# -*- coding: utf-8 -*-
"""Carga e validacao tipada da configuracao do SSS e de segredos.

Compativel estritamente com Python 3.6. Sem dependencias externas.
Valida todas as secoes e chaves do README §12.1 e §4.1 de forma declarativa e fail-fast.
"""
import base64
import collections
import configparser
import logging
import hashlib
import hmac
import os
import re
import secrets
import sys
from typing import List, Optional, Tuple
from sss.core import sql_ident


# Variaveis que nunca passam do daemon para o script (README §8.6, CR-007 R-32).
# PYTHONPATH e permitido via env_passthrough (decisao 2026-12-11), como LD_LIBRARY_PATH.
BLOCKED_ENV_VARS = frozenset([
    "LD_PRELOAD", "LD_AUDIT", "PYTHONHOME",
    "PYTHONSTARTUP", "PYTHONINSPECT", "BASH_ENV", "ENV",
    "SHELLOPTS", "BASHOPTS", "IFS", "PERL5LIB", "PERL5OPT",
    "GCONV_PATH", "LOCPATH", "NLSPATH", "HOSTALIASES", "GLIBC_TUNABLES",
    "PS4", "PROMPT_COMMAND", "CDPATH", "GLOBIGNORE",
])
# Prefixos bloqueados: LD_* (exceto LD_LIBRARY_PATH), BASH_FUNC_* e MALLOC_*.
_BLOCKED_PREFIXES = ("LD_", "BASH_FUNC_", "MALLOC_")
_ALLOWED_LD = "LD_LIBRARY_PATH"
_ALLOWED_PYTHON = "PYTHONPATH"
# Chaves que o agente define e que o env_passthrough nao pode sobrescrever (README §8.6).
_FIXED_KEYS = frozenset(["PATH", "HOME", "TMPDIR", "LANG", "TZ", "PADRAO_VALOR_RUN_CONEXAO_BD"])
# O prefixo SSS_ bloqueia tambem SSS_CONTEXT_FILE e SSS_PARAM_* (Corte Limpo).
# PYTHON* bloqueia PYTHONIOENCODING/PYTHONDONTWRITEBYTECODE/etc., exceto PYTHONPATH.
_FIXED_PREFIXES = ("LC_", "SSS_", "PYTHON")

# Versao do SSS: unico lugar (tbsss_agentes.versao e SSS_VERSION do script, CR-010). Trocada a cada release.
SSS_VERSION_BASE = "1.0.0-dev"
# Identificacao do pacote (src/sss/BUILD, gravado pelo tools/package.py): o commit curto (7 hex) ou, sem git, a
# data e a hora (AAMMDDHHMM). Sem o arquivo (o DEV do repositorio), so a base. Cabe nos 20 caracteres de
# <prefixo>agents.version.
RE_BUILD = re.compile(r"^([0-9a-f]{7}|[0-9]{10})$")
BUILD_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "BUILD")
ENVIRONMENT_PASSWORD_MAX_BYTES = 2930
ENVIRONMENT_PASSWORD_TOKEN_MAX_CHARS = 4000
CRYPTO_MASTER_KEY_MIN_BYTES = 32
# Chave mestra padrão (decisão de 17/12/2026, README §4.1): vale quando [crypto] ou master_key está ausente
# ou vazia. Ela está no git, então qualquer token gravado com ela é decifrável por quem tem o código; em
# servidores compartilhados configure chave própria (a subida avisa com WARN).
DEFAULT_CRYPTO_MASTER_KEY = "01234567899876543210012345678998"
MSG_DEFAULT_CRYPTO_MASTER_KEY = ("[crypto] master_key ausente: usando a chave padrão do código; "
                                 "configure uma chave própria no secrets.cfg")


def _enc1_key_pair(master_key, salt):
    material = hashlib.pbkdf2_hmac(
        "sha256", master_key.encode("utf-8"), salt, 100000, dklen=64
    )
    return material[:32], material[32:]


def _enc1_keystream(key, nonce, length):
    blocks = []
    counter = 0
    while sum(len(block) for block in blocks) < length:
        message = nonce + counter.to_bytes(8, "big")
        blocks.append(hmac.new(key, message, hashlib.sha256).digest())
        counter += 1
    return b"".join(blocks)[:length]


def _validate_master_key(master_key):
    if not isinstance(master_key, str) or len(master_key.encode("utf-8")) < CRYPTO_MASTER_KEY_MIN_BYTES:
        raise ConfigError("[crypto] master_key deve conter pelo menos 32 bytes UTF-8.")


def encrypt_secret(value, master_key):
    """Cifra texto no formato autenticado enc1: usando a chave mestra do servidor."""
    _validate_master_key(master_key)
    if not isinstance(value, str) or not value:
        raise ConfigError("O segredo a cifrar nao pode ser vazio.")
    plaintext = value.encode("utf-8")
    if len(plaintext) > ENVIRONMENT_PASSWORD_MAX_BYTES:
        raise ConfigError("A senha do ambiente excede o limite seguro de 2930 bytes UTF-8.")
    from sss.core.masking import register_secret
    register_secret(value)
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(16)
    enc_key, mac_key = _enc1_key_pair(master_key, salt)
    stream = _enc1_keystream(enc_key, nonce, len(plaintext))
    cipher = bytes(left ^ right for left, right in zip(plaintext, stream))
    tag = hmac.new(mac_key, salt + nonce + cipher, hashlib.sha256).digest()
    raw = salt + nonce + cipher + tag
    token = "enc1:" + base64.urlsafe_b64encode(raw).decode("ascii")
    if len(token) > ENVIRONMENT_PASSWORD_TOKEN_MAX_CHARS:
        raise ConfigError("O token cifrado excede VARCHAR2(4000 CHAR).")
    return token


def decrypt_secret(value, master_key):
    """Decifra enc1: somente depois de validar a etiqueta de autenticacao."""
    _validate_master_key(master_key)
    if not isinstance(value, str) or not value.startswith("enc1:"):
        raise ConfigError("Formato de senha cifrada invalido.")
    if len(value) > ENVIRONMENT_PASSWORD_TOKEN_MAX_CHARS:
        raise ConfigError("O token cifrado excede VARCHAR2(4000 CHAR).")
    try:
        raw = base64.b64decode(value[5:].encode("ascii"), altchars=b"-_", validate=True)
    except (ValueError, UnicodeEncodeError) as exc:
        raise ConfigError("Token cifrado enc1: invalido: %s" % exc.__class__.__name__)
    if len(raw) < 64:
        raise ConfigError("Token cifrado enc1: invalido ou truncado.")
    salt, nonce, cipher, tag = raw[:16], raw[16:32], raw[32:-32], raw[-32:]
    enc_key, mac_key = _enc1_key_pair(master_key, salt)
    expected_tag = hmac.new(mac_key, salt + nonce + cipher, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise ConfigError("Falha de autenticacao ao decifrar senha do ambiente.")
    stream = _enc1_keystream(enc_key, nonce, len(cipher))
    try:
        plaintext = bytes(left ^ right for left, right in zip(cipher, stream)).decode("utf-8")
    except UnicodeDecodeError:
        raise ConfigError("Conteudo cifrado enc1: nao e UTF-8 valido.")
    from sss.core.masking import register_secret
    register_secret(plaintext)
    return plaintext


def _maybe_decrypt_secret(value: str, master_key: Optional[str]) -> str:
    """Mantido para os chamadores antigos; tokens enc1 exigem chave mestra."""
    if not value.startswith("enc1:"):
        return value
    if not master_key:
        raise ConfigError(
            "secrets.cfg contem valor cifrado (enc1:), mas [crypto] master_key nao foi definida."
        )
    return decrypt_secret(value, master_key)


def read_build(path=BUILD_FILE):
    """O id do pacote no arquivo BUILD, ou "" (sem arquivo ou com conteudo fora do formato)."""
    try:
        with open(path, encoding="ascii") as f:
            value = f.read().strip()
    except (OSError, ValueError):  # sem BUILD (DEV do repositorio) ou ilegivel: so a versao base
        return ""
    return value if RE_BUILD.match(value) else ""


def version_with_build(build):
    return SSS_VERSION_BASE + ("+" + build if build else "")


SSS_VERSION = version_with_build(read_build())

# Chaves que existiram e foram retiradas: ignoradas com aviso "apague a linha", nunca em silencio.
# CR-036 (D6): as chaves retiradas antes do CR-032 tambem so geram aviso (antes recusavam a subida): uma regra
# so para chave que saiu. As renomeadas (RENAMED_KEYS) continuam recusadas, para o valor nao se perder.
_OLD_REMOVED = {
    ("app", "data_backend"): "a aplicacao usa sempre o Oracle do [oracle] (owner; prefixo fixo por ambiente) (F7.3)",
    ("agent", "script_owner_uids"): "o SSS nao confere mais o dono dos scripts; o ambiente controla o conteudo (CR-011)",
    ("agent", "ambientes_exigem_hash"): "o SSS nao confere mais o hash dos scripts (CR-011)",
}

# Chaves que deixaram de existir e sao so ignoradas, com aviso (a subida segue).
_NO_PURGE = "o purge e a retencao automatica foram retirados; a limpeza e manual (README §11.3, CR-030)"
IGNORED_KEYS = dict(_OLD_REMOVED)
IGNORED_KEYS.update({
    ("agent", "interpreters"): "o interpretador vem do script (#!), do disparo ou do cadastro (CR-026)",
    ("agent", "interpretadores"): "o interpretador vem do script (#!), do disparo ou do cadastro (CR-026)",
    ("agent", "input_dir"): "a tela de Entradas e SSS_INPUT_DIR foram removidas na Fase 2; use o modulo Upload",
    ("agent", "entrada_dir"): "a tela de Entradas e SSS_INPUT_DIR foram removidas na Fase 2; use o modulo Upload",
    ("agent", "script_work_dir"): (
        "SSS_WORK_DIR foi unificada em var/<agente>/works/ticket_<id>/ na Fase 2 (retencao em [storage])"
    ),
    ("web", "input_upload_max_bytes"): "substituida por [storage] upload_max_size_mb na Fase 2",
    ("web", "files_upload_max_bytes"): "substituida por [storage] upload_max_size_mb na Fase 2",
    ("logging", "app_log_retention_days"): _NO_PURGE,
    ("logging", "local_log_retention_days"): _NO_PURGE,
    ("logging", "output_retention_days"): _NO_PURGE,
    ("logging", "script_work_retention_days"): _NO_PURGE,
    ("logging", "saida_retention_days"): _NO_PURGE,
})
# CR-032 (D2, D3, D9): ajustes finos com valor fixo no codigo. Continuam atributos do Config (quem le nao
# muda); a linha no config.ini so gera aviso. D1: chaves sem efeito, retiradas.
FIXED = {
    ("oracle", "pool_min"): 1, ("oracle", "pool_max"): 4,
    ("agent", "schedule_batch_size"): 50, ("agent", "orchestrator_interval_s"): 10,
    ("agent", "cancel_poll_interval_s"): 2, ("agent", "heartbeat_interval_s"): 10,
    ("agent", "fence_timeout_s"): 90, ("agent", "node_offline_timeout_s"): 180,
    ("agent", "kill_grace_s"): 5, ("agent", "shutdown_mode"): "TERMINATE",
    ("agent", "shutdown_grace_s"): 30, ("agent", "misfire_tolerance_s"): 300,
    ("agent", "cron_horizon_days"): 1461, ("agent", "queue_aging_min"): 60,
    ("agent", "child_locale"): "C.UTF-8",
    ("web", "log_poll_interval_s"): 3, ("web", "max_threads"): 16, ("web", "socket_timeout_s"): 30,
}
_FIXED_REASON = "valor fixo no codigo desde o CR-032"
_REMOVED_REASON = "sem efeito, retirada no CR-032"
IGNORED_KEYS.update(dict((key, "%s (%s)" % (_FIXED_REASON, value)) for key, value in FIXED.items()))
_NO_OUTPUT_LIMIT = (
    "as saidas ficam em disco compartilhado, sem limite de empacotamento em banco (Fase 3)"
)
IGNORED_KEYS.update(dict((("agent", key), _NO_OUTPUT_LIMIT)
                         for key in ("output_max_bytes", "output_max_files", "saida_max_bytes", "saida_max_arquivos")))
# CR-032 (D4): agent_id e work_dir sempre do [app] name; secrets.cfg unico da pasta acima;
# Fase 4: log de execucao removido do Oracle (max_log_size_bytes ignorada com aviso).
_DERIVED_REASON = "derivada do [app] name desde o CR-032"
IGNORED_KEYS.update({("agent", "agent_id"): _DERIVED_REASON, ("agent", "work_dir"): _DERIVED_REASON,
                     ("agent", "files_dir"): "a Pasta de Arquivos foi removida na Fase 2; use o modulo Upload",
                     ("logging", "max_log_size_bytes"): (
                         "logs de execucao ficam 100% em disco compartilhado, sem limite de tamanho no banco (Fase 4)"
                     ),
                     ("secrets", "secrets_file"): "o secrets.cfg e o unico de instance/ desde o CR-032"})
IGNORED_KEYS.update({("agent", "claim_batch_size"): _REMOVED_REASON,
                     ("agent", "max_parallel_hard_limit"): _REMOVED_REASON,
                     ("oracle", "oracle_client_lib_dir"): _REMOVED_REASON})
# CR-032 (D11): DEV e PROD com o mesmo comportamento; o ambiente mostrado vem da pasta <TIPO>.
IGNORED_KEYS[("app", "sss_env")] = ("o comportamento e o mesmo em DEV e PROD desde o CR-032; o ambiente mostrado "
                                    "vem da pasta acima da raiz")
# Prefixo fixo por ambiente (DEV = tbsdev_, PROD = tbsprd_), nao mais parametrizado pelo config.
IGNORED_KEYS[("oracle", "table_prefix")] = (
    "o prefixo nao e mais parametrizado; fixo por ambiente (tbsdev_ em DEV, tbsprd_ em PROD)"
)
# CR-032 (D7): sem usuario de execucao, sudo nem helper; tudo roda com a conta do agente.
_NO_EXEC_USER = "sem usuario de execucao desde o CR-032; os scripts rodam com a conta do agente"
IGNORED_KEYS.update(dict((("agent", key), _NO_EXEC_USER)
                         for key in ("exec_users", "usuarios_execucao", "exec_work_dir", "helper_path")))

_NO_MONITOR = "sem papel monitor desde o CR-032; o health.py usa a conta do proprio processo"
# CR-032 (D18) + Fase 2: arquivo comum do servidor, ao lado do secrets.cfg, com [oracle] e [storage].
COMMON_FILE = "common.ini"
COMMON_SECTIONS = ("oracle", "storage")
# Secoes inteiras ignoradas com aviso (CR-030): o load() registra uma linha por chave.
IGNORED_SECTIONS = {"retention": _NO_PURGE, "retencao": _NO_PURGE,
                    "secrets": "o secrets.cfg e o unico de instance/ desde o CR-032"}

# Avisos do load() que esperam o log da aplicacao (CR-026f): o load() roda antes do sss_logging.configure().
_PENDING_WARNINGS = []  # type: List[str]


def pending_warnings() -> List[str]:
    """Devolve e esvazia os avisos guardados pelo load() (o configure() do log os grava)."""
    taken = list(_PENDING_WARNINGS)
    del _PENDING_WARNINGS[:]
    return taken


# Chaves com nome novo (CR-015a): o config.ini antigo e recusado com o nome a usar, sem aceitar o antigo.
RENAMED_KEYS = {
    ("agent", "saida_dir"): "output_dir",
    # CR-016b: configuracao e operacao em ingles
    ("oracle", "modo_driver"): "driver_mode",
    ("agent", "fila_envelhecimento_min"): "queue_aging_min",
    ("agent", "log_dir_min_livre_mb"): "log_dir_min_free_mb",
    ("web", "sessao_max_horas"): "session_max_hours",
    ("web", "login_max_tentativas"): "login_max_attempts",
    ("web", "login_bloqueio_s"): "login_lockout_s",
}

# Secoes com nome novo (CR-016b), no config.ini e no secrets.cfg ([ambiente:X] -> [environment:X]).
RENAMED_SECTIONS = {"ambiente:": "environment:"}

# Atores do sistema que nao podem ser agent_id (README §4.4 e §8.12).
RESERVED_AGENT_IDS = ("init_db", "seed", "purge")
AGENT_NAME_PREFIX = "agente"
WEB_NAME_PREFIX = "web"
_RE_AGENT_NAME = re.compile(r"^agente[a-z0-9_-]{0,24}$")
_RE_WEB_NAME = re.compile(r"^web[a-z0-9_-]{0,27}$")
# Etapa 2 (D6): os ambientes do agente vem so do banco (tbsss_agent_envs), pela tela Agentes por Ambiente.
REMOVED_AGENT_ENVIRONMENTS_KEYS = ("environments", "ambientes_atendidos")
MSG_AGENT_ENVIRONMENTS_REMOVED = (
    "[agent] %s nao e mais aceita (Etapa 2): os ambientes do agente sao definidos no banco, pela tela "
    "Administracao > Agentes por Ambiente; apague a linha do config.ini")
ROLES = ("web", "agent")

_log = logging.getLogger("sss_config")


def is_blocked_variable(name):
    """Verdadeiro se a variavel nao pode ir para o ambiente do script (lista de bloqueio ou chave fixa)."""
    high = name.upper()
    if high == _ALLOWED_PYTHON:
        return False
    if high in BLOCKED_ENV_VARS:
        return True
    if high.startswith(_BLOCKED_PREFIXES) and high != _ALLOWED_LD:
        return True
    return high in _FIXED_KEYS or high.startswith(_FIXED_PREFIXES)


class ConfigError(Exception):
    """Excecao para falhas de configuracao e validacao tipada."""

    def __init__(self, section: Optional[str] = None, key: Optional[str] = None,
                 reason: Optional[str] = None) -> None:
        self.section: Optional[str]
        self.key: Optional[str]
        self.reason: Optional[str]
        if key is None and reason is None and section is not None:
            self.reason = str(section)
            self.section = None
            self.key = None
        else:
            self.section = section
            self.key = key
            self.reason = reason

        parts = []
        if self.section:
            parts.append("[%s]" % self.section)
        if self.key:
            parts.append(self.key)
        if self.reason:
            parts.append(str(self.reason))
        msg = ": ".join(parts) if parts else "Erro de configuracao"
        super(ConfigError, self).__init__(msg)


class FieldDef(object):
    """Definicao declarativa de um campo de configuracao."""

    __slots__ = (
        "kind", "required", "min_val", "max_val",
        "allowed_values", "regex", "default"
    )

    def __init__(self, kind, required=True, min_val=None, max_val=None,
                 allowed_values=None, regex=None, default=None):
        self.kind = kind  # 'str', 'int', 'bool', 'enum', 'list_csv', 'path'
        self.required = required
        self.min_val = min_val
        self.max_val = max_val
        self.allowed_values = tuple(allowed_values) if allowed_values else None
        self.regex = regex
        self.default = default


# Esquema declarativo completo de todas as secoes e chaves (README §12.1)
SCHEMA = collections.OrderedDict([
    ("app", collections.OrderedDict([
        # CR-028 (D5, D6): nome do processo (web0001, agente0001...); as pastas saem de var/<nome>/ e, no
        # agente, e o agent_id.
        ("name", FieldDef("str", required=True, regex=r"^[a-z][a-z0-9_-]{0,29}$")),
    ])),
    ("oracle", collections.OrderedDict([
        ("user", FieldDef("str", required=True)),
        ("dsn", FieldDef("str", required=True)),
        ("owner", FieldDef("str", required=True, regex=r"^[A-Za-z][A-Za-z0-9_]{0,29}$")),
        ("driver_mode", FieldDef("enum", required=False, allowed_values=("auto", "thin", "thick", "cx_oracle"), default="auto")),
        ("call_timeout_ms", FieldDef("int", required=False, min_val=1, max_val=3600000, default=30000)),
    ])),
    ("agent", collections.OrderedDict([
        ("max_parallel_jobs", FieldDef("int", required=True, min_val=1, max_val=999)),
        # Pedido do responsavel pelo produto (2026-10-27): padrao de 168 h; maximo igual ao do cadastro do
        # script (tbsss_scripts.timeout_s, NUMBER(7)).
        ("script_timeout_s", FieldDef("int", required=False, min_val=1, max_val=9999999, default=604800)),
        ("misfire_policy", FieldDef("enum", required=False, allowed_values=("RUN_ONCE", "SKIP"), default="RUN_ONCE")),
        # CR-008, R-25: espaco minimo do log_dir.
        ("log_dir_min_free_mb", FieldDef("int", required=False, min_val=0, max_val=1048576, default=1024)),
        # Fase 3: pasta base de saidas compartilhada (padrao [storage] output_base_dir; vazio desliga).
        ("output_dir", FieldDef("path", required=False, default=None)),
        # CR-023: pasta base dos scripts cadastrados com caminho relativo (vazio desliga; README §8.5).
        ("script_base_dir", FieldDef("path", required=False, default=None)),
        ("env_passthrough", FieldDef("list_csv", required=False, default=())),
        ("python_isolated", FieldDef("bool", required=False, default=False)),
        ("child_umask", FieldDef("str", required=False, regex=r"^[0-7]{2,3}[2367]$", default="0027")),
        ("extra_path", FieldDef("str", required=False, default=None)),
        ("upload_dirs_max_backups", FieldDef("int", required=False, min_val=1, default=100)),
        (
            "upload_dirs_sync_interval_seconds",
            FieldDef("int", required=False, min_val=1, default=30),
        ),
        ("params_max_backups", FieldDef("int", required=False, min_val=1, default=100)),
        (
            "params_sync_interval_seconds",
            FieldDef("int", required=False, min_val=1, default=30),
        ),
    ])),
    ("storage", collections.OrderedDict([
        # Fases 2, 3 e 4: retencao das pastas works, outputs e logs, diretorios base e limite de Upload.
        ("work_dir_retention_days", FieldDef("int", required=False, min_val=1, max_val=3650, default=365)),
        ("shared_base_dir", FieldDef("path", required=False, default="var/shared")),
        ("upload_max_size_mb", FieldDef("int", required=False, min_val=1, max_val=1048576, default=15360)),
        ("output_base_dir", FieldDef("path", required=False, default="var/outputs")),
        ("output_retention_days", FieldDef("int", required=False, min_val=1, max_val=3650, default=730)),
        ("log_base_dir", FieldDef("path", required=False, default="var/logs")),
        ("log_retention_days", FieldDef("int", required=False, min_val=1, max_val=3650, default=730)),
        ("script_base_dir", FieldDef("path", required=False, default="scripts_ambiente")),
        ("script_upload_max_size_mb", FieldDef("int", required=False, min_val=1, max_val=1048576, default=1024)),
    ])),
    ("logging", collections.OrderedDict([
        ("log_dir", FieldDef("path", required=False, default=None)),
        ("level", FieldDef("enum", required=False, allowed_values=("DEBUG", "INFO", "WARN", "ERROR"), default="INFO")),
        ("app_log_max_bytes", FieldDef("int", required=False, min_val=1024, max_val=1073741824, default=10485760)),
        ("max_local_log_size_bytes", FieldDef("int", required=False, min_val=1024, max_val=10737418240, default=52428800)),
    ])),
    ("web", collections.OrderedDict([
        ("session_idle_timeout_s", FieldDef("int", required=False, min_val=1, max_val=86400, default=1800)),
        ("session_max_hours", FieldDef("int", required=False, min_val=1, max_val=168, default=12)),
        ("login_max_attempts", FieldDef("int", required=False, min_val=1, max_val=99, default=5)),
        ("login_lockout_s", FieldDef("int", required=False, min_val=1, max_val=86400, default=900)),
        ("trusted_proxies", FieldDef("list_csv", required=False, default=())),
        ("allowed_origins", FieldDef("list_csv", required=True)),
    ])),
])


class _ItemAccessMixin(object):
    """Mixin para permitir acesso indexado por nome de atributo."""

    def __getitem__(self, item):
        if isinstance(item, str):
            try:
                return getattr(self, item)
            except AttributeError:
                raise KeyError(item)
        return super(_ItemAccessMixin, self).__getitem__(item)


class AppConfig(_ItemAccessMixin, collections.namedtuple("AppConfig",
                                                         ["name", "role", "config_path", "common_path"])):
    __slots__ = ()


# role, config_path e common_path sao opcionais na construcao direta (testes); o load() sempre os preenche
# (CR-028; CR-029: config_path e o arquivo lido, repassado a sondagem do driver; CR-032, D18: common_path e o
# instance/common.ini lido, ou None).
AppConfig.__new__.__defaults__ = ("all", None, None)


class OracleConfig(_ItemAccessMixin, collections.namedtuple("OracleConfig", [
    "user", "dsn", "owner", "table_prefix", "driver_mode",
    "call_timeout_ms",
    "pool_min", "pool_max"
])):
    __slots__ = ()


OracleConfig.__new__.__defaults__ = (sql_ident.default_prefix(), "auto", 30000, 1, 4)


class SecretsConfig(_ItemAccessMixin, collections.namedtuple("SecretsConfig", ["secrets_file"])):
    __slots__ = ()


class AgentConfig(_ItemAccessMixin, collections.namedtuple("AgentConfig", [
    "agent_id", "work_dir",
    "max_parallel_jobs", "schedule_batch_size", "orchestrator_interval_s",
    "cancel_poll_interval_s", "heartbeat_interval_s", "fence_timeout_s",
    "node_offline_timeout_s", "kill_grace_s", "script_timeout_s",
    "shutdown_mode", "shutdown_grace_s", "misfire_policy",
    "misfire_tolerance_s", "cron_horizon_days", "child_locale",
    "env_passthrough", "queue_aging_min",
    "log_dir_min_free_mb", "output_dir",
    "script_base_dir", "python_isolated", "child_umask", "extra_path",
    "upload_dirs_max_backups", "upload_dirs_sync_interval_seconds",
    "params_max_backups", "params_sync_interval_seconds",
])):
    __slots__ = ()


AgentConfig.__new__.__defaults__ = (False, "0027", None, 100, 30, 100, 30)


class StorageConfig(_ItemAccessMixin, collections.namedtuple("StorageConfig", [
    "work_dir_retention_days", "shared_base_dir", "upload_max_size_mb",
    "output_base_dir", "output_retention_days",
    "log_base_dir", "log_retention_days",
    "script_base_dir", "script_upload_max_size_mb",
])):
    __slots__ = ()


class LoggingConfig(_ItemAccessMixin, collections.namedtuple("LoggingConfig", [
    "log_dir", "level", "app_log_max_bytes", "max_local_log_size_bytes"
])):
    __slots__ = ()


class WebConfig(_ItemAccessMixin, collections.namedtuple("WebConfig", [
    "session_idle_timeout_s", "session_max_hours", "login_max_attempts", "login_lockout_s",
    "log_poll_interval_s", "trusted_proxies", "allowed_origins",
    "max_threads", "socket_timeout_s",
])):
    __slots__ = ()


class Config(_ItemAccessMixin, collections.namedtuple("Config", [
    "app", "oracle", "secrets", "agent", "logging", "web", "storage", "connection_map"
])):
    __slots__ = ()


Config.__new__.__defaults__ = ((),)


def _convert_value(section_name, key_name, cdef, raw_val):
    """Converte e valida um valor individual com base em CampoDef."""
    if raw_val is None:
        if cdef.required:
            raise ConfigError(section_name, key_name, "Chave obrigatoria ausente")
        return cdef.default

    val_str = str(raw_val).strip()

    if cdef.kind == "str":
        if not val_str:
            if cdef.required:
                raise ConfigError(section_name, key_name, "Valor obrigatorio nao pode ser vazio")
            return cdef.default
        if cdef.regex and not re.fullmatch(cdef.regex, val_str):
            raise ConfigError(
                section_name, key_name,
                "Valor '%s' nao atende ao padrao exigido '%s'" % (val_str, cdef.regex)
            )
        return val_str

    elif cdef.kind == "path":
        if not val_str:
            if cdef.required:
                raise ConfigError(section_name, key_name, "Caminho obrigatorio nao pode ser vazio")
            return cdef.default
        return os.path.normpath(val_str)

    elif cdef.kind == "int":
        if not val_str:
            if cdef.required:
                raise ConfigError(section_name, key_name, "Valor inteiro obrigatorio ausente")
            return cdef.default
        try:
            val_int = int(val_str)
        except ValueError:
            raise ConfigError(section_name, key_name, "Valor inteiro invalido: '%s'" % val_str)

        if cdef.min_val is not None and val_int < cdef.min_val:
            raise ConfigError(
                section_name, key_name,
                "Valor %d abaixo do minimo permitido (%d)" % (val_int, cdef.min_val)
            )
        if cdef.max_val is not None and val_int > cdef.max_val:
            raise ConfigError(
                section_name, key_name,
                "Valor %d acima do maximo permitido (%d)" % (val_int, cdef.max_val)
            )
        return val_int

    elif cdef.kind == "bool":
        if not val_str:
            if cdef.required:
                raise ConfigError(section_name, key_name, "Valor booleano obrigatorio ausente")
            return cdef.default
        low = val_str.lower()
        if low in ("true", "1", "yes", "on"):
            return True
        elif low in ("false", "0", "no", "off"):
            return False
        raise ConfigError(section_name, key_name, "Valor booleano invalido: '%s'" % val_str)

    elif cdef.kind == "enum":
        if not val_str:
            if cdef.required:
                raise ConfigError(section_name, key_name, "Valor obrigatorio ausente")
            return cdef.default
        if cdef.allowed_values and val_str not in cdef.allowed_values:
            raise ConfigError(
                section_name, key_name,
                "Valor '%s' invalido. Permitidos: %s" % (
                    val_str, ", ".join(cdef.allowed_values)
                )
            )
        return val_str

    elif cdef.kind == "list_csv":
        if not val_str:
            if cdef.required:
                raise ConfigError(section_name, key_name, "Lista obrigatoria nao pode ser vazia")
            return cdef.default

        parts = [p.strip() for p in val_str.split(",") if p.strip()]
        if cdef.required and not parts:
            raise ConfigError(section_name, key_name, "Lista obrigatoria nao pode ser vazia")

        return tuple(parts)

    elif cdef.kind == "map_csv":
        # "CHAVE=valor,CHAVE=valor" -> tupla de pares, na ordem, sem chave repetida.
        if not val_str:
            if cdef.required:
                raise ConfigError(section_name, key_name, "Lista obrigatoria nao pode ser vazia")
            return cdef.default
        pairs = []
        seen = set()
        for item in [p.strip() for p in val_str.split(",") if p.strip()]:
            if item.count("=") != 1:
                raise ConfigError(section_name, key_name, "Item invalido (esperado CHAVE=valor): '%s'" % item)
            k, v = [x.strip() for x in item.split("=")]
            if not k or not v:
                raise ConfigError(section_name, key_name, "Item invalido (esperado CHAVE=valor): '%s'" % item)
            if k in seen:
                raise ConfigError(section_name, key_name, "Chave repetida: '%s'" % k)
            seen.add(k)
            pairs.append((k, v))
        return tuple(pairs)

    raise ConfigError(section_name, key_name, "Tipo de campo desconhecido no schema: '%s'" % cdef.kind)


# CR-028: estrutura por processo. A raiz da aplicacao (src/sss/config/ -> raiz) guarda instance/<nome>/,
# var/<nome>/ e scripts_ambiente/, iguais em DEV, HML e PROD.
APP_DIR = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
VAR_DIR = os.path.join(APP_DIR, "var")
SCRIPTS_DIR = os.path.join(APP_DIR, "scripts_ambiente")
# Pasta <TIPO> acima da raiz (CR-028, D1): DEV ou PROD. CR-032 (D11): so o que se mostra na tela e no log de
# subida; o comportamento e o mesmo em todo <TIPO>.
INSTALL_TYPE = os.path.basename(os.path.dirname(APP_DIR)).upper()
# Pasta dev/ do repositorio (CR-032, D11): a tela /dev, o FAKE e os scripts em dev/ so valem onde ela existe; o
# pacote de implantacao nao a leva.
APP_DEV_DIR = os.path.join(APP_DIR, "dev")
# Secoes que cada papel nao usa (CR-028, D4): o papel vem do proprio arquivo.
_ROLE_SKIPPED = {"web": ("agent",), "agent": ("web",)}
# Chaves de [agent] que o web tambem usa (painel de saude, agendamentos, fila) e que precisam ser iguais as dos
# agentes (revisao do CR-028, A1): o config do web aceita um [agent] parcial so com elas, sem mudar o papel.
# CR-032 (D2, D3): os tempos de saude e os ajustes do desdobro ficaram fixos; sobra so a politica de misfire.
WEB_AGENT_KEYS = ("misfire_policy",)
# Chaves que so o agente tem: um [agent] com qualquer delas e o do formato unico, e nao o parcial do web.
# Etapa 2 (D6): max_parallel_jobs e o unico sinal do papel de agente (o mesmo no sss-ctl.sh e no
# sss-keepalive.sh).
_AGENT_ONLY_REQUIRED = ("max_parallel_jobs",)


def env_label(install_type: Optional[str] = None) -> str:
    """Ambiente mostrado na tela e na linha de subida (CR-028, D12; CR-032, D11).

    Sem argumento, a mesma regra do prefixo das tabelas (install_env(): SSS_ENV, senao SSS_INSTALL_TYPE, senao a
    pasta <TIPO>), para a tela nunca mostrar um ambiente diferente das tabelas.
    """
    tipo = install_env() if install_type is None else install_type
    return tipo.upper() or "?"


def install_env() -> str:
    """Ambiente que fixa o prefixo das tabelas: SSS_ENV, senao SSS_INSTALL_TYPE, senao a pasta <TIPO>."""
    return os.environ.get("SSS_ENV") or os.environ.get("SSS_INSTALL_TYPE") or INSTALL_TYPE


def table_prefix() -> str:
    """Prefixo fisico das tabelas do ambiente (tbsdev_ ou tbsprd_), pela regra de install_env()."""
    return str(sql_ident.default_prefix(install_env()))


def has_dev_dir() -> bool:
    """CR-032 (D11): a pasta dev/ existe (o repositorio); no pacote, nao."""
    return os.path.isdir(APP_DEV_DIR)


def role_of(sections):
    """Papel do config.ini pelas secoes (CR-028, D4): [web] sem [agent] e o web; [agent] sem [web] e o agente.
    Com as duas, ou nenhuma, "all": o formato unico, recusado desde o CR-032 (D4) pelo load()."""
    present = set(sections)
    if "web" in present and "agent" not in present:
        return "web"
    if "agent" in present and "web" not in present:
        return "agent"
    return "all"


# CR-032 (032e, D21) + Fase 2: pastas derivadas de works no plural.
LEGACY_DIR_NAMES = collections.OrderedDict([
    ("works", "work"),
])


def default_storage_config() -> StorageConfig:
    """Configuracao padrao da secao [storage] (Fases 2, 3, 4 e Arquivos de Scripts)."""
    return StorageConfig(
        365,
        os.path.normpath(os.path.join(APP_DIR, "var", "shared")),
        15360,
        os.path.normpath(os.path.join(APP_DIR, "var", "outputs")),
        730,
        os.path.normpath(os.path.join(APP_DIR, "var", "logs")),
        730,
        os.path.normpath(SCRIPTS_DIR),
        1024,
    )


StorageConfig.__new__.__defaults__ = (
    os.path.normpath(os.path.join(APP_DIR, "var", "outputs")),
    730,
    os.path.normpath(os.path.join(APP_DIR, "var", "logs")),
    730,
    os.path.normpath(SCRIPTS_DIR),
    1024,
)
Config.__new__.__defaults__ = (default_storage_config(),)


def resolve_shared_base_dir(value: Optional[str]) -> str:
    """Resolve [storage] shared_base_dir: relativo a raiz APP_DIR quando nao absoluto."""
    raw = (value or "var/shared").strip()
    if os.path.isabs(raw):
        return os.path.normpath(raw)
    return os.path.normpath(os.path.join(APP_DIR, raw))


def resolve_output_base_dir(value: Optional[str]) -> str:
    """Resolve [storage] output_base_dir: relativo a raiz APP_DIR quando nao absoluto."""
    raw = (value or "var/outputs").strip()
    if os.path.isabs(raw):
        return os.path.normpath(raw)
    return os.path.normpath(os.path.join(APP_DIR, raw))


def resolve_log_base_dir(value: Optional[str]) -> str:
    """Resolve [storage] log_base_dir e [logging] log_dir: relativo a APP_DIR quando nao absoluto."""
    raw = (value or "var/logs").strip()
    if os.path.isabs(raw):
        return os.path.normpath(raw)
    return os.path.normpath(os.path.join(APP_DIR, raw))


def resolve_script_base_dir(value: Optional[str]) -> str:
    """Resolve [storage] script_base_dir: relativo a APP_DIR quando nao absoluto."""
    raw = (value or "scripts_ambiente").strip()
    if os.path.isabs(raw):
        return os.path.normpath(raw)
    return os.path.normpath(os.path.join(APP_DIR, raw))


def web_script_base_dir(cfg: "Config") -> str:
    """Pasta base de scripts para a Web e agentes sem override ([storage] script_base_dir)."""
    storage = getattr(cfg, "storage", None)
    base_dir = getattr(storage, "script_base_dir", None) if storage is not None else None
    if base_dir:
        return str(base_dir)
    return SCRIPTS_DIR


def upload_max_size_bytes(cfg: "Config") -> int:
    """Teto de upload HTTP em bytes derivado de [storage] upload_max_size_mb."""
    mb = cfg.storage.upload_max_size_mb if getattr(cfg, "storage", None) is not None else 15360
    return int(mb) * 1024 * 1024


def script_upload_max_size_bytes(cfg: "Config") -> int:
    """Teto de upload HTTP de scripts em bytes derivado de [storage] script_upload_max_size_mb."""
    storage = getattr(cfg, "storage", None)
    mb = getattr(storage, "script_upload_max_size_mb", None) if storage is not None else None
    if mb is None:
        mb = 1024
    return int(mb) * 1024 * 1024


def validate_instance_name(name: str, role: str) -> None:
    """Valida a convencao obrigatoria de prefixo por papel (Fase 2): agente* e web*."""
    if role == "agent":
        if not _RE_AGENT_NAME.fullmatch(name or ""):
            raise ConfigError(
                section="app", key="name",
                reason="Identificador de agente invalido ('%s'): deve iniciar com '%s' "
                       "(ex.: agente0001, agente_fiscal)" % (name, AGENT_NAME_PREFIX),
            )
    elif role == "web":
        if not _RE_WEB_NAME.fullmatch(name or ""):
            raise ConfigError(
                section="app", key="name",
                reason="Identificador de instancia web invalido ('%s'): deve iniciar com '%s' "
                       "(ex.: web0001, web0002)" % (name, WEB_NAME_PREFIX),
            )


def _derived_paths(name, role, present):
    """Pastas que saem do nome do processo quando a chave nao esta escrita (CR-028, D5). agent_id, work_dir e
    log_dir saem sempre do nome (CR-032, D4): nao sao mais chaves do config."""
    return {}


def common_path_for(ini_path: str) -> str:
    """CR-032 (D18): o instance/common.ini do servidor, na pasta de cima da do config (como o secrets.cfg)."""
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(ini_path))), COMMON_FILE)


def _merge_common(cp: configparser.ConfigParser, ini_path: str) -> Optional[str]:
    """CR-032 (D18): junta ao config do processo o [oracle] do common.ini, se existir. Uma chave escrita no
    config.ini do processo vale no lugar da comum. O common.ini so aceita [oracle]. Devolve o caminho lido."""
    path = common_path_for(ini_path)
    if not os.path.exists(path):
        return None
    common = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=(";", "#"))
    try:
        with open(path, "r", encoding="utf-8") as f:
            common.read_file(f)
    except Exception as e:
        raise ConfigError(reason="Erro ao ler %s: %s" % (path, e))
    for sec in common.sections():
        if sec not in COMMON_SECTIONS:
            raise ConfigError(section=sec, key=None,
                              reason="O %s so aceita %s (CR-032, D18)"
                                     % (COMMON_FILE, ", ".join("[%s]" % x for x in COMMON_SECTIONS)))
        if not cp.has_section(sec):
            cp.add_section(sec)
        for k, v in common[sec].items():
            # Revisao do CR-032 (achado 12): aviso e recusa citam o common.ini, nao o config.ini do processo.
            if (sec, k) in IGNORED_KEYS:
                _PENDING_WARNINGS.append("%s: chave [%s] %s ignorada: %s; apague a linha"
                                         % (COMMON_FILE, sec, k, IGNORED_KEYS[(sec, k)]))
                continue
            if k not in SCHEMA[sec]:
                raise ConfigError(section=sec, key=k, reason="Chave desconhecida no %s: %s" % (COMMON_FILE, k))
            if k not in cp[sec]:
                cp[sec][k] = v
    return path


class _ConnectionMapParser(configparser.ConfigParser):
    def optionxform(self, optionstr: str) -> str:
        return optionstr


def _read_config_file(
    ini_path: str,
) -> Tuple[configparser.ConfigParser, configparser.ConfigParser]:
    cp = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=(";", "#"))
    mapping = _ConnectionMapParser(
        interpolation=None, inline_comment_prefixes=(";", "#"), delimiters=("=",)
    )
    main_lines: List[str] = []
    mapping_lines: List[str] = []
    in_mapping = False
    option_indent: Optional[int] = None
    with open(ini_path, "r", encoding="utf-8") as source:
        for line in source:
            value = line.strip()
            indent = len(line) - len(line.lstrip())
            continuation = option_indent is not None and indent > option_indent
            header = cp.SECTCRE.match(value) if not continuation else None
            if header:
                in_mapping = header.group("header") == "connection_map"
                option_indent = None
            elif value and not value.startswith((";", "#")) and not continuation:
                option_indent = indent
            main_lines.append("\n" if in_mapping else line)
            mapping_lines.append(line if in_mapping else "\n")
    cp.read_file(main_lines, source=ini_path)
    mapping.read_file(mapping_lines, source=ini_path)
    return cp, mapping


def _connection_map(mapping: configparser.ConfigParser) -> Tuple[Tuple[str, str], ...]:
    if not mapping.has_section("connection_map"):
        return ()
    entries: List[Tuple[str, str]] = []
    for origin, destination in mapping.items("connection_map", raw=True):
        for endpoint in (origin, destination):
            if not re.fullmatch(r"[A-Za-z0-9._-]+:[0-9]{1,5}", endpoint):
                raise ConfigError("connection_map", None, "Use host:porta = host:porta")
            port = int(endpoint.rsplit(":", 1)[1])
            if not 1 <= port <= 65535:
                raise ConfigError("connection_map", None, "A porta deve estar entre 1 e 65535")
        entries.append((origin, destination))
    return tuple(entries)


def load(ini_path: str) -> "Config":
    """Carrega e valida o config.ini de forma declarativa e fail-fast.

    CR-028: o papel (web, agente ou o formato unico anterior) vem das secoes do arquivo; com [app] name, as
    pastas nao escritas saem de var/<nome>/. Retorna uma instancia imutavel de Config.
    """
    if not os.path.exists(ini_path):
        raise ConfigError(reason="Arquivo de configuracao nao encontrado: %s" % ini_path)

    try:
        cp, mapping = _read_config_file(ini_path)
    except Exception as e:
        raise ConfigError(reason="Erro ao ler arquivo de configuracao %s: %s" % (ini_path, e))
    common_path = _merge_common(cp, ini_path)

    # 1. Validar secoes desconhecidas
    for sec in cp.sections():
        if sec in IGNORED_SECTIONS:
            for k in cp[sec]:
                _PENDING_WARNINGS.append("config.ini: chave [%s] %s ignorada: %s; apague a linha"
                                         % (sec, k, IGNORED_SECTIONS[sec]))
            cp.remove_section(sec)
            continue
        if sec in RENAMED_SECTIONS:
            raise ConfigError(section=sec, key=None, reason="Secao renomeada: [%s] passou a se chamar [%s] (CR-016b)"
                             % (sec, RENAMED_SECTIONS[sec]))
        if sec not in SCHEMA:
            raise ConfigError(section=sec, key=None, reason="Secao desconhecida no config.ini: [%s]" % sec)

    # Etapa 2 (D6): a lista de ambientes saiu do config; a linha antiga e recusada (codigo 11) apontando a tela.
    if cp.has_section("agent"):
        for k in REMOVED_AGENT_ENVIRONMENTS_KEYS:
            if k in cp["agent"]:
                raise ConfigError(section="agent", key=k, reason=MSG_AGENT_ENVIRONMENTS_REMOVED % k)

    # 2. Validar presenca e chaves de cada secao
    role = role_of(cp.sections())
    if role == "all" and "web" in cp and "agent" in cp and not any(k in cp["agent"] for k in _AGENT_ONLY_REQUIRED):
        # CR-028 (A1): [web] com um [agent] parcial e o web; o [agent] so leva as chaves de WEB_AGENT_KEYS.
        role = "web"
        for k in cp["agent"]:
            if k not in WEB_AGENT_KEYS and ("agent", k) not in IGNORED_KEYS:
                raise ConfigError(section="agent", key=k,
                                  reason="No config do web, [agent] so aceita: %s" % ", ".join(WEB_AGENT_KEYS))
    if role == "all":
        # CR-032 (D4): sem formato unico; um config.ini por processo, em instance/<nome>/.
        raise ConfigError(reason="O config.ini precisa ser de um processo: [web] (no web) ou [agent] (agente), "
                                 "nao os dois nem nenhum (CR-032; modelos em instance/exemplos/)")
    if role != "agent" and mapping.has_section("connection_map"):
        raise ConfigError("connection_map", None,
                          "A secao connection_map e permitida apenas no agente")
    connection_map = _connection_map(mapping)
    raw_name = cp["app"].get("name", "").strip() if cp.has_section("app") else ""
    present = set((sec, k) for sec in cp.sections() for k in cp[sec])
    derived = _derived_paths(raw_name, role, present) if raw_name else {}
    data_sections = {}
    for sec_name, sec_fields in SCHEMA.items():
        if sec_name in _ROLE_SKIPPED[role]:
            # CR-028 (D4): secao que o papel nao usa fica com os padroes (obrigatorias sem valor).
            data_sections[sec_name] = dict((k, cdef.default) for k, cdef in sec_fields.items())
            if sec_name in cp:
                for k in cp[sec_name]:
                    if (sec_name, k) in IGNORED_KEYS:
                        _PENDING_WARNINGS.append("config.ini: chave [%s] %s ignorada: %s; apague a linha"
                                                 % (sec_name, k, IGNORED_KEYS[(sec_name, k)]))
                        continue
                    data_sections[sec_name][k] = _convert_value(sec_name, k, sec_fields[k], cp[sec_name][k])
            continue
        if sec_name not in cp.sections():
            # CR-026: secao sem chave obrigatoria (ex.: [secrets]) pode faltar; vale o padrao de cada chave.
            if any(cdef.required and (sec_name, k) not in derived for k, cdef in sec_fields.items()):
                raise ConfigError(section=sec_name, key=None, reason="Secao obrigatoria ausente: [%s]" % sec_name)
            cp_sec = {}
        else:
            cp_sec = cp[sec_name]

        # Chaves desconhecidas na secao
        for k in cp_sec:
            if (sec_name, k) in IGNORED_KEYS:
                _PENDING_WARNINGS.append("config.ini: chave [%s] %s ignorada: %s; apague a linha"
                                         % (sec_name, k, IGNORED_KEYS[(sec_name, k)]))
                continue
            if (sec_name, k) in RENAMED_KEYS:
                raise ConfigError(section=sec_name, key=k, reason="Chave renomeada: %s passou a se chamar %s (CR-015a)"
                                 % (k, RENAMED_KEYS[(sec_name, k)]))
            if k not in sec_fields:
                raise ConfigError(section=sec_name, key=k, reason="Chave desconhecida na secao [%s]: %s" % (sec_name, k))

        # Validar e converter cada chave esperada
        data_sec = {}
        for k, cdef in sec_fields.items():
            if (sec_name, k) in derived:
                data_sec[k] = derived[(sec_name, k)]
                continue
            if k not in cp_sec:
                if cdef.required:
                    raise ConfigError(
                        section=sec_name, key=k,
                        reason="Chave obrigatoria ausente na secao [%s]: %s" % (sec_name, k)
                    )
                data_sec[k] = cdef.default
            else:
                raw = cp_sec[k]
                data_sec[k] = _convert_value(sec_name, k, cdef, raw)

        data_sections[sec_name] = data_sec

    # CR-032: os ajustes finos fixos entram sempre com o valor do codigo.
    for (sec_name, k), value in FIXED.items():
        data_sections[sec_name][k] = value

    app_name = data_sections["app"]["name"]
    # CR-034 (D9): reservado em todo papel (antes so no agente, cujo nome vai ao banco como ator).
    if app_name in RESERVED_AGENT_IDS:
        raise ConfigError(section="app", key="name",
                          reason="Nome reservado do sistema: %s (README §4.4 e §8.12)" % app_name)
    validate_instance_name(app_name, role)
    folder = os.path.dirname(os.path.realpath(ini_path))
    if (app_name and os.path.dirname(folder) == os.path.realpath(os.path.join(APP_DIR, "instance"))
            and os.path.basename(folder) != app_name):
        # Revisao do CR-028 (A2): pasta copiada sem trocar o name subiria (e pararia) outro processo.
        raise ConfigError(section="app", key="name",
                          reason="O name (%s) deve ser o nome da pasta instance/%s/ (CR-028)"
                                 % (app_name, os.path.basename(folder)))
    # CR-032 (D4) + Fase 4: agent_id e work_dir saem do [app] name;
    # log_dir segue [logging] log_dir se preenchido ou [storage] log_base_dir (padrao var/logs).
    base = os.path.join(VAR_DIR, app_name)
    data_sections["agent"]["agent_id"] = app_name if role == "agent" else None
    data_sections["agent"]["work_dir"] = os.path.join(base, "works") if role == "agent" else None
    data_sections["storage"]["shared_base_dir"] = resolve_shared_base_dir(
        data_sections["storage"]["shared_base_dir"]
    )
    data_sections["storage"]["output_base_dir"] = resolve_output_base_dir(
        data_sections["storage"]["output_base_dir"]
    )
    data_sections["storage"]["log_base_dir"] = resolve_log_base_dir(
        data_sections["storage"]["log_base_dir"]
    )
    data_sections["storage"]["script_base_dir"] = resolve_script_base_dir(
        data_sections["storage"]["script_base_dir"]
    )
    explicit_log_dir = data_sections["logging"].get("log_dir")
    data_sections["logging"]["log_dir"] = (
        resolve_log_base_dir(explicit_log_dir)
        if explicit_log_dir
        else data_sections["storage"]["log_base_dir"]
    )
    if role != "web" and ("agent", "output_dir") not in present:
        data_sections["agent"]["output_dir"] = data_sections["storage"]["output_base_dir"]
    if role != "web" and ("agent", "script_base_dir") not in present:
        data_sections["agent"]["script_base_dir"] = data_sections["storage"]["script_base_dir"]
    data_sections["app"]["role"] = role
    data_sections["app"]["config_path"] = os.path.abspath(ini_path)
    data_sections["app"]["common_path"] = common_path

    # CR-032 (D14): um secrets.cfg por servidor, na pasta de cima da do config (instance/secrets.cfg). O antigo,
    # na pasta do processo, ainda e lido, com aviso para mover.
    shared = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(ini_path))), "secrets.cfg")
    old = os.path.join(os.path.dirname(os.path.abspath(ini_path)), "secrets.cfg")
    if not os.path.exists(shared) and os.path.exists(old):
        _PENDING_WARNINGS.append("secrets.cfg: lido de %s; mova-o para %s, unico do servidor (CR-032)" % (old, shared))
        shared = old
    data_sections["secrets"] = {"secrets_file": shared}

    # 3. Validacao de env_passthrough contra a lista de bloqueio e as chaves fixas (README §8.6)
    agent_dict = data_sections["agent"]
    for env_var in agent_dict["env_passthrough"]:
        if is_blocked_variable(env_var):
            raise ConfigError(
                section="agent", key="env_passthrough",
                reason="Variavel bloqueada nao permitida em env_passthrough: '%s'" % env_var
            )
    raw_extra_path = agent_dict.get("extra_path") or ""
    if raw_extra_path:
        cleaned_paths = []
        for entry in raw_extra_path.split(":"):
            entry = entry.strip()
            if not entry:
                continue
            if any(ord(c) < 32 or ord(c) == 127 for c in entry) or not os.path.isabs(entry):
                raise ConfigError(
                    section="agent", key="extra_path",
                    reason="Cada diretorio em extra_path deve ser absoluto e sem caracteres de controle: '%s'" % entry
                )
            cleaned_paths.append(os.path.normpath(entry))
        agent_dict["extra_path"] = ":".join(cleaned_paths)

    # 4. Invariantes
    app_dict = data_sections["app"]
    oracle_dict = data_sections["oracle"]
    oracle_dict["table_prefix"] = table_prefix()
    # CR-032 (D3): os tempos de saude sao fixos (heartbeat 10, fence 90, offline 180); as invariantes I3/I4 so
    # limitam o call_timeout_ms (ate 40 s), em _validate_cr007.
    _validate_cr007(
        app_dict, oracle_dict, agent_dict, data_sections["logging"], data_sections["storage"], role
    )

    # 5. Instanciar arvore de configuracao imutavel
    app_cfg = AppConfig(**app_dict)
    oracle_cfg = OracleConfig(**oracle_dict)
    secrets_cfg = SecretsConfig(**data_sections["secrets"])
    agent_cfg = AgentConfig(**agent_dict)
    logging_cfg = LoggingConfig(**data_sections["logging"])
    web_cfg = WebConfig(**data_sections["web"])
    storage_cfg = StorageConfig(**data_sections["storage"])

    return Config(
        app=app_cfg,
        oracle=oracle_cfg,
        secrets=secrets_cfg,
        agent=agent_cfg,
        logging=logging_cfg,
        web=web_cfg,
        storage=storage_cfg,
        connection_map=connection_map,
    )


def call_timeout_s(call_timeout_ms):
    """call_timeout_ms arredondado para cima em segundos (invariantes I3 e I4, README §8.9)."""
    return (int(call_timeout_ms) + 999) // 1000


def _inside(path, folder):
    path, folder = os.path.normpath(path), os.path.normpath(folder)
    return os.path.commonpath([path, folder]) == folder


def _validate_script_base_dir(
    base: str,
    log_dir: str,
    work_dir: Optional[str] = None,
    output_dir: Optional[str] = None,
    section: str = "agent",
) -> None:
    """CR-023 (D5): formato da pasta base; a existencia so e avisada na subida (README §8.5)."""
    # pylint: disable=import-outside-toplevel
    from sss.platform import path_guard
    if not os.path.isabs(base) or os.path.normpath(base) != base:
        raise ConfigError(section=section, key="script_base_dir",
                          reason="Deve ser um caminho absoluto e normalizado")
    sss_dirs = (work_dir, log_dir, output_dir)
    try:
        path_guard.check_forbidden_dirs(base, sss_dirs)
    except path_guard.PathGuardError as exc:
        reasons = {"SYSTEM_DIR": "Nao pode ficar numa pasta do sistema",
                   "SSS_DIR": "Nao pode ficar dentro de uma pasta do SSS (log, trabalho, saida)",
                   "APP_DIR": "Nao pode ficar dentro da pasta da aplicacao "
                              "(so em dev/ ou scripts_ambiente/, onde existem)"}
        raise ConfigError(section=section, key="script_base_dir",
                          reason=reasons.get(exc.code, exc.code))


def _validate_cr007(app, oracle, agent, logging_dict, storage_dict, role="all"):
    """Validacoes cruzadas do CR-007: invariantes I3/I4, execucao e a conta Oracle. CR-028 (D4): no papel web,
    so as que valem para ele (invariantes e a conta Oracle); as do agente ficam de fora. CR-030: sem purge."""
    call_s = call_timeout_s(oracle["call_timeout_ms"])
    i3 = agent["heartbeat_interval_s"] + 2 * call_s
    i4 = agent["fence_timeout_s"] + call_s + agent["kill_grace_s"] + 2
    if i3 > agent["fence_timeout_s"] or i4 > agent["node_offline_timeout_s"]:
        # CR-032 (D3): com os tempos de saude fixos, I3 e I4 (README §8.9) so limitam o call_timeout_ms.
        raise ConfigError(
            section="oracle", key="call_timeout_ms",
            reason="call_timeout_ms (%d) acima do limite dos tempos de saude fixos: no maximo 40000 "
                   "(invariantes I3 e I4, README §8.9)" % oracle["call_timeout_ms"])

    _validate_script_base_dir(
        storage_dict["script_base_dir"],
        logging_dict["log_dir"],
        agent.get("work_dir"),
        agent.get("output_dir"),
        section="storage",
    )
    if role != "web":
        _validate_agent_paths(app, agent, logging_dict)
    # CR-032 (D11): a conta igual ao owner do esquema e aceita (ambiente com um usuario de banco so).


def _validate_agent_paths(app, agent, logging_dict):
    """Validacoes do agente (CR-007, CR-012, CR-023): pastas."""
    if agent["output_dir"]:
        # CR-012: a pasta de saida nao se sobrepoe as pastas do SSS (README §8.13).
        if not os.path.isabs(agent["output_dir"]):
            raise ConfigError(section="agent", key="output_dir", reason="Deve ser um caminho absoluto")
        for name, other in (("work_dir", agent["work_dir"]), ("log_dir", logging_dict["log_dir"])):
            if other and (_inside(agent["output_dir"], other) or _inside(other, agent["output_dir"])):
                raise ConfigError(section="agent", key="output_dir",
                                 reason="Nao pode ficar dentro de %s nem conte-lo" % name)
    if agent["script_base_dir"]:
        _validate_script_base_dir(
            agent["script_base_dir"],
            logging_dict["log_dir"],
            agent.get("work_dir"),
            agent.get("output_dir"),
            section="agent",
        )


def check_encoding(log_name=None, log_dir=None):
    """Aborta (ConfigErro) se a codificacao do sistema de arquivos nao for UTF-8 (CR-007, R-17)."""
    code = (sys.getfilesystemencoding() or "").lower().replace("-", "")
    if code != "utf8":
        exc = ConfigError(reason="Codificacao do sistema de arquivos '%s' nao e UTF-8: exporte LANG/LC_ALL "
                                "(por exemplo C.UTF-8) antes de iniciar (README §12.2)" % sys.getfilesystemencoding())
        if log_name:
            _abort(log_name, exc, log_dir)
        raise exc


class OracleSecret(object):
    """Representacao de credenciais Oracle, sem exibir senha no repr."""

    __slots__ = ("_password",)

    def __init__(self, password):
        self._password = password

    @property
    def password(self):
        return self._password

    def __repr__(self):
        return "<OracleSegredo: password=***>"

    def __str__(self):
        return "<OracleSegredo: ***redacted***>"


class WebSecret(object):
    """Representacao da chave de sessao web, sem exibir no repr."""

    __slots__ = ("_cookie_key",)

    def __init__(self, cookie_key):
        self._cookie_key = cookie_key

    @property
    def cookie_key(self):
        return self._cookie_key

    def __repr__(self):
        return "<WebSegredo: cookie_key=***>"

    def __str__(self):
        return "<WebSegredo: ***redacted***>"


class EnvironmentSecret(object):
    """Credenciais de acesso para um ambiente catalogado."""

    __slots__ = ("_user", "_password")

    def __init__(self, user, password):
        self._user = user
        self._password = password

    @property
    def user(self):
        return self._user

    @property
    def password(self):
        return self._password

    def __repr__(self):
        return "<AmbienteSegredo: user=%r, password=***>" % (self._user,)

    def __str__(self):
        return "<AmbienteSegredo: user=%r, password=***>" % (self._user,)


class Secrets(object):
    """Container seguro de segredos carregados do secrets.cfg."""

    __slots__ = ("_oracle", "_web", "_environments", "_crypto_master_key", "_crypto_master_key_is_default")

    def __init__(self, oracle_password, cookie_key, environments, crypto_master_key=None,
                 crypto_master_key_is_default=False):
        self._oracle = OracleSecret(oracle_password) if oracle_password is not None else None
        self._web = WebSecret(cookie_key) if cookie_key is not None else None
        self._environments = dict(environments)
        self._crypto_master_key = crypto_master_key
        self._crypto_master_key_is_default = bool(crypto_master_key_is_default)

    @property
    def oracle(self):
        return self._oracle

    @property
    def oracle_password(self):
        return self._oracle.password if self._oracle else None

    @property
    def web(self):
        return self._web

    @property
    def cookie_key(self):
        return self._web.cookie_key if self._web else None

    @property
    def environments(self):
        return self._environments

    @property
    def crypto_master_key(self):
        return self._crypto_master_key

    @property
    def crypto_master_key_is_default(self):
        """True quando a chave veio de DEFAULT_CRYPTO_MASTER_KEY (nenhuma chave informada)."""
        return self._crypto_master_key_is_default

    def get_environment(self, name):
        return self._environments.get(name)

    def __getitem__(self, item):
        if item == "oracle":
            if self._oracle is None:
                raise KeyError(item)
            return {"password": self.oracle_password}
        elif item == "web":
            if self._web is None:
                raise KeyError(item)
            return {"cookie_key": self.cookie_key}
        elif item.startswith("environment:"):
            name = item.split(":", 1)[1]
            env = self.get_environment(name)
            if env is None:
                raise KeyError(item)
            return {"user": env.user, "password": env.password}
        elif item in self._environments:
            env = self._environments[item]
            return {"user": env.user, "password": env.password}
        raise KeyError(item)

    def __repr__(self):
        return "<Segredos: oracle=%s, web=%s, environments=%r>" % (
            "***" if self._oracle else "None", "***" if self._web else "None",
            sorted(list(self._environments.keys()))
        )

    def __str__(self):
        return "<Segredos: ***redacted***>"


def load_secrets(path, cfg=None, data_backend=None, role="web"):
    """Valida e carrega segredos de arquivo com modo 0600 e ownership restrito.

    papel ('web' ou 'agent', CR-007 D1b) define as secoes lidas e exigidas; as do outro papel sao ignoradas, mas
    mascaradas (README §4.1; CR-032, D14).
    A aplicacao usa sempre o Oracle, entao [oracle] password e obrigatoria para web e agente.
    data_backend='FAKE' so pode vir como parametro explicito de teste (DEV), nunca do config.ini.
    """
    if role not in ROLES:
        raise ConfigError(reason="Papel de segredos invalido: %r" % (role,))
    if not os.path.exists(path):
        raise ConfigError(reason="Arquivo de segredos nao encontrado: %s" % path)

    from sss.platform import os_platform
    try:
        code, _st = os_platform.validate_restricted_file(path)
    except OSError as e:
        raise ConfigError(reason="Erro ao obter informacoes do arquivo de segredos %s: %s" % (path, e))

    if code == "NAO_REGULAR":
        raise ConfigError(reason="Arquivo de segredos deve ser um arquivo regular: %s" % path)

    if code == "SEM_LEITURA":
        raise ConfigError(reason="Arquivo de segredos sem permissao de leitura: %s" % path)

    backend = data_backend

    cp = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=(";", "#"))
    try:
        with open(path, "r", encoding="utf-8") as f:
            cp.read_file(f)
    except Exception as e:
        raise ConfigError(reason="Erro ao ler arquivo de segredos %s: %s" % (path, e))

    # [web] cookie_key: obrigatorio no papel web; o agente nao o le (README §4.1)
    cookie_key = None
    if role == "web":
        if "web" not in cp.sections():
            raise ConfigError(section="web", key=None, reason="Secao [web] obrigatoria ausente em secrets.cfg")
        if "cookie_key" not in cp["web"]:
            raise ConfigError(section="web", key="cookie_key", reason="Chave cookie_key obrigatoria ausente em [web]")
        cookie_key = cp["web"]["cookie_key"].strip()
        if not cookie_key:
            raise ConfigError(section="web", key="cookie_key", reason="cookie_key nao pode ser vazio")
    # CR-032 (D14): um secrets.cfg por servidor; as secoes dos outros processos sao ignoradas sem aviso (nao
    # validadas), mas os valores delas entram no masking (revisao do CR-032, achado 3): o script roda com a conta
    # do agente e pode ler o arquivo, e o cookie_key ou a senha de um ambiente nunca podem sair num log.
    other_values = []
    if role != "web" and "web" in cp.sections():
        other_values.append(cp["web"].get("cookie_key", "").strip())

    crypto_master_key = None
    if "crypto" in cp.sections():
        unknown_crypto_keys = set(cp["crypto"].keys()) - {"master_key"}
        if unknown_crypto_keys:
            key = sorted(unknown_crypto_keys)[0]
            raise ConfigError(section="crypto", key=key, reason="Chave desconhecida em [crypto].")
        crypto_master_key = cp["crypto"].get("master_key", "").strip() or None
    crypto_master_key_is_default = not crypto_master_key
    if crypto_master_key_is_default:
        crypto_master_key = DEFAULT_CRYPTO_MASTER_KEY
    else:
        try:
            _validate_master_key(crypto_master_key)
        except ConfigError:
            raise ConfigError(section="crypto", key="master_key",
                              reason="Deve conter pelo menos 32 bytes UTF-8.")

    # [oracle] password: em DEV e FAKE e opcional; obrigatorio para web e agente
    oracle_password = None
    is_dev_fake = backend == "FAKE"
    if "oracle" in cp.sections():
        if "password" not in cp["oracle"]:
            if not is_dev_fake:
                raise ConfigError(section="oracle", key="password", reason="Chave password obrigatoria ausente em [oracle]")
        else:
            pwd = cp["oracle"]["password"].strip()
            if not pwd and not is_dev_fake:
                raise ConfigError(section="oracle", key="password", reason="password do oracle nao pode ser vazio")
            oracle_password = pwd if pwd else None
    else:
        if not is_dev_fake:
            raise ConfigError(section="oracle", key=None, reason="Secao [oracle] obrigatoria ausente em secrets.cfg")

    # [purge]: o purge foi retirado (CR-030); a secao antiga so gera aviso, e o valor nunca e lido.
    if "purge" in cp.sections():
        _log.warning("secrets.cfg: secao [purge] ignorada: %s; apague a secao", _NO_PURGE)
    # [monitor]: o papel monitor foi retirado (CR-032, D8); o health.py usa a conta do proprio processo.
    if "monitor" in cp.sections():
        _log.warning("secrets.cfg: secao [monitor] ignorada: %s; apague a secao", _NO_MONITOR)

    # [environment:<NOME>]: so no papel agente
    environments = {}
    for sec in cp.sections():
        if sec in ("oracle", "web", "crypto", "purge", "monitor"):
            continue
        if sec.startswith("environment:"):
            if role != "agent":
                other_values.append(cp[sec].get("password", "").strip())
                continue
            name = sec.split(":", 1)[1].strip()
            if not name:
                raise ConfigError(section=sec, key=None, reason="Nome de ambiente invalido na secao [%s]" % sec)
            u = cp[sec].get("user", "").strip()
            p = cp[sec].get("password", "").strip()
            if u and p:
                environments[name] = EnvironmentSecret(user=u, password=p)
            else:
                if p:
                    other_values.append(p)
                _log.warning("secrets.cfg: credencial legada incompleta para o ambiente %s; ignorada", name)
        elif sec.startswith("ambiente:"):
            raise ConfigError(section=sec, key=None, reason="Secao renomeada: [%s] passou a se chamar [environment:%s] "
                             "(CR-016b)" % (sec, sec.split(":", 1)[1]))
        else:
            raise ConfigError(section=sec, key=None, reason="Secao desconhecida em secrets.cfg: [%s]" % sec)

    secrets_value = Secrets(oracle_password=oracle_password, cookie_key=cookie_key,
                           environments=environments, crypto_master_key=crypto_master_key,
                           crypto_master_key_is_default=crypto_master_key_is_default)

    # Import tardio para nao acoplar carregar() ao masking. Sem masking.py a carga de
    # segredos falha (ImportError): segredo sem mascaramento nunca chega aos logs (AGENTS §3.3).
    from sss.core.masking import register_secret

    if oracle_password:
        register_secret(oracle_password)
    if cookie_key:
        register_secret(cookie_key)
    if crypto_master_key:
        register_secret(crypto_master_key)
    for env_name in environments.values():
        register_secret(env_name.password)
    for value in other_values:
        if value:
            register_secret(value)

    return secrets_value


_CONFIG_CACHE = None


_RE_PROCESS_NAME = re.compile(r"^[a-z][a-z0-9_-]{0,29}$")


def processes() -> List[str]:
    """Processos configurados: pastas de instance/ com config.ini (sem os modelos de exemplos/)."""
    base = os.path.join(APP_DIR, "instance")
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return []
    return [n for n in names if n != "exemplos" and os.path.isfile(os.path.join(base, n, "config.ini"))]


def missing_process_error() -> ConfigError:
    """CR-029 (D1, opcao A): sem --name nem --config nao ha config padrao; a mensagem lista os processos."""
    found = processes()
    return ConfigError(reason="Informe o processo: --name <nome> (em instance/: %s) ou --config <arquivo> (CR-029)"
                              % (", ".join(found) if found else "nenhum; veja instance/exemplos/"))


def config_path(config: "Optional[str]" = None, name: "Optional[str]" = None) -> str:
    """config.ini pedido na linha de comando (CR-028, D7): --config vence; --name <nome> e
    instance/<nome>/config.ini; sem os dois, ConfigError com a lista dos processos (CR-029)."""
    if config:
        return config
    if name:
        if not _RE_PROCESS_NAME.match(name):
            raise ConfigError(reason="Nome de processo invalido: '%s' (ex.: web0001, agente0001)" % name)
        return os.path.join(APP_DIR, "instance", name, "config.ini")
    raise missing_process_error()


def _raw_instance_name(ini_path):
    """[app] name lido sem validacao para isolar o CRITICAL de subida por instancia."""
    try:
        cp = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=(";", "#"))
        with open(ini_path, "r", encoding="utf-8") as f:
            cp.read_file(f)
        name = cp.get("app", "name", fallback="").strip()
        return name if _RE_PROCESS_NAME.match(name) else None
    except (OSError, ValueError, configparser.Error):
        return None


def _raw_log_dir(ini_path):
    """[logging] log_dir ou [storage] log_base_dir (config.ini -> common.ini -> var/logs) sem validacao."""
    try:
        cp = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=(";", "#"))
        with open(ini_path, "r", encoding="utf-8") as f:
            cp.read_file(f)
        explicit = cp.get("logging", "log_dir", fallback="").strip()
        if explicit:
            return resolve_log_base_dir(explicit)
        base = cp.get("storage", "log_base_dir", fallback="").strip()
        if base:
            return resolve_log_base_dir(base)
        common_file = common_path_for(ini_path)
        if os.path.isfile(common_file):
            common_cp = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=(";", "#"))
            with open(common_file, "r", encoding="utf-8") as cf:
                common_cp.read_file(cf)
            c_base = common_cp.get("storage", "log_base_dir", fallback="").strip()
            if c_base:
                return resolve_log_base_dir(c_base)
        return resolve_log_base_dir("var/logs")
    except (OSError, ValueError, configparser.Error):
        return None


def _abort(log_name, exc, log_dir, instance_name=None):
    from sss.config import sss_logging
    sss_logging.log_initial_critical(
        log_name, "Subida abortada: configuracao invalida: %s" % exc, log_dir,
        instance_name=instance_name,
    )


def get_config(log_name=None, path=None):
    """Retorna a configuracao validada, carregada uma unica vez por processo.

    Com log_name ('sss_web' ou 'sss_scheduler'), uma falha e registrada em CRITICAL antes de
    ser relancada (README §12.1, "Falha de configuracao"). caminho: outro config.ini (so o
    agente, por --config do run_scheduler; README §12.2). Sem ele e sem cache, ConfigError: nao ha
    config padrao (CR-029).
    """
    global _CONFIG_CACHE
    if _CONFIG_CACHE is None:
        if not path:
            raise missing_process_error()
        try:
            # Corrida entre threads do servidor web apenas recarrega o mesmo arquivo imutavel.
            _CONFIG_CACHE = load(path)
        except ConfigError as exc:
            if log_name:
                _abort(log_name, exc, _raw_log_dir(path), instance_name=_raw_instance_name(path))
            raise
    return _CONFIG_CACHE


def reset_config_cache():
    """Descarta a configuracao em cache (uso em testes)."""
    global _CONFIG_CACHE
    _CONFIG_CACHE = None


_SECRETS_CACHE = None


def get_secrets(log_name=None, role="web"):
    """Retorna os segredos validados de [secrets] secrets_file, carregados uma unica vez por processo.

    papel: 'web' (nó web) ou 'agent' (daemon), README §4.1.
    Com log_name, uma falha e registrada em CRITICAL (sem valores de segredo) antes de ser relancada.
    """
    global _SECRETS_CACHE
    if _SECRETS_CACHE is None:
        cfg = get_config(log_name)
        try:
            _SECRETS_CACHE = load_secrets(cfg.secrets.secrets_file, cfg=cfg, role=role)
        except ConfigError as exc:
            if log_name:
                _abort(log_name, exc, cfg.logging.log_dir, instance_name=cfg.app.name)
            raise
    return _SECRETS_CACHE


def reset_secrets_cache():
    """Descarta os segredos em cache (uso em testes)."""
    global _SECRETS_CACHE
    _SECRETS_CACHE = None


def critical_config(cfg):
    """Texto canonico dos parametros que precisam coincidir nos nos (README §8.12). CR-032 (D16): os demais
    sao fixos no codigo; sobra o call_timeout_ms (em segundos). CR-040 C5: a misfire_policy vem do banco
    (tbsss_settings, GLOBAL) e e a mesma para todos, entao saiu do texto."""
    return "call=%s" % (call_timeout_s(cfg.oracle.call_timeout_ms),)
