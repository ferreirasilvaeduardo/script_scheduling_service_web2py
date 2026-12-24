# -*- coding: utf-8 -*-
"""Daemon do agente: inicializacao fail-fast, startup check e laco (README §8.1-§8.12; CR-007 R-01 a R-04, R-11,
R-17, R-23, R-28; CR-008 R-01, R-02, R-07, R-08, R-09, R-11, R-17, R-25, R-26, E4).

Laco single-threaded com tres prazos monotonicos e nenhuma espera dentro das operacoes: a unica espera e a
de entre iteracoes (injetada, no maximo 1 s). Encerramentos pela maquina de estados do executor. NODE_OFFLINE,
desdobro, fencing completo e DRAIN ficam para o F8.4 (pontos de extensao).
As pastas de saida (Fase 3) permanecem no disco compartilhado, sem empacotamento nem BLOB no banco.

Python puro (sem web2py): o processo inteiro precisa de uma unica thread antes do primeiro spawn, por causa
do preexec_fn (README §3.1, C10). Toda primitiva de SO vem de `os_platform`; o banco, do `db_conn` e dos
repositorios internos do daemon. Cada passo que falha registra CRITICAL e sai com um codigo proprio.
"""
import datetime
import logging
import os
import socket
import sys
import threading
import time

from sss.persistence import db_conn
from sss.scheduler import schedule_expansion
from sss.scheduler import group_advance
from sss.scheduler import env_builder
from sss.scheduler import executor
from sss.scheduler import params_csv_sync
from sss.scheduler import upload_dirs_sync
from sss.core import params_compiler
from sss.config import log_paths
from sss.platform import input_area
from sss.platform import os_platform
from sss.platform import path_guard
from sss.core import rbac
from sss.config import settings_catalog, settings_runtime, sss_config, sss_logging
from sss.persistence.oracle.scheduler_schedules import RepoSchedulerSchedules
from sss.persistence.oracle.scheduler_group_runs import RepoSchedulerGroupRuns
from sss.persistence.oracle.scheduler_queue import DuplicateAgent, RegistrationLost, RepoSchedulerQueue

_log = logging.getLogger("sss_scheduler")

# Codigos de saida por passo do README §8.12 (o 0 e a parada normal).
EXIT_USER = 10
EXIT_CONFIG = 11
EXIT_SECRETS = 12
EXIT_DIRECTORIES = 13
EXIT_INSTANCE = 14
EXIT_DATABASE = 15
EXIT_REGISTRATION = 16
EXIT_ENVIRONMENTS = 17
EXIT_STARTUP = 18
EXIT_THREADS = 19
EXIT_REGISTRATION_LOST = 20
# Coluna tbsss_agents.environments (VARCHAR2(1000 CHAR)): a lista publicada do vinculo (Etapa 2).
AGENT_ENVIRONMENTS_MAX = 1000

# Motivos de encerramento -> (status, status_reason, return_code) do README §5.2.
_FINAL = {
    "TIMEOUT": ("FAILED", "TIMEOUT", -3),
    "CANCEL": ("CANCELLED", "CANCEL_USER", -1),
    "SHUTDOWN": ("FAILED", "SHUTDOWN", -6),
    "SPAWN_ERROR": ("FAILED", "SPAWN_ERROR", -4),
    # Self-fencing (README §8.9): o encerramento pedido pelo fence. Quem ja tinha resultado (o .sss_result,
    # CR-008 R-12) ou outro motivo de encerramento fica com o seu.
    "FENCED": ("FAILED", "FENCED", -2),
}
_PRECHECK = ("FAILED", "PRECHECK_FAILED", -4)
MAX_WAIT_INTERVAL_S = 1.0
DISK_WARNING_INTERVAL_S = 60

CLOCK_SKEW_S = 60
# Salto de relogio (CR-007 D3, CR-008 R-10): avanco do SYSDATE diferente do monotonico em mais que isso.
CLOCK_JUMP_S = 30
WORK_DIR_PURGE_INTERVAL_S = 3600
_DIR_PREFIX = "ticket_"


class StartupFailure(SystemExit):
    """Falha de um passo da inicializacao: o CRITICAL ja foi registrado; o codigo identifica o passo."""

    def __init__(self, code, reason):
        SystemExit.__init__(self, code)
        self.code = code
        self.reason = reason


class _Log(logging.LoggerAdapter):
    """Toda linha com agente, ticket e acao (README §13)."""

    def process(self, msg, kwargs):
        extra = dict(self.extra)
        extra.update(kwargs.pop("extra", None) or {})
        kwargs["extra"] = extra
        return msg, kwargs


def _sss_dirs(cfg):
    """Pastas do SSS onde nenhum script pode ficar (SSS_DIR, README §8.5; o interpretador nao e conferido
    contra elas desde o CR-026, risco aceito, README §14)."""
    agent = cfg.agent
    storage = getattr(cfg, "storage", None)
    input_base = getattr(storage, "input_base_dir", None) if storage is not None else None
    return tuple(d for d in (cfg.logging.log_dir, agent.work_dir,
                             getattr(agent, "output_dir", None), input_base) if d)


def _read_state(folder, name, plat):
    try:
        return plat.read_state(os.path.join(folder, name))
    except (OSError, ValueError):  # estado ilegivel: tratado como ausente, com o rastro preservado
        return None


class Agent(object):
    """Daemon de um no agente. inicializar() executa os passos 1 a 9 do README §8.12, em ordem."""

    def __init__(self, cfg=None, secrets=None, plat=None, connection=None, repo=None,
                 clock=None, wall_clock=None, hostname=None, pid=None, load_config=None,
                 load_secrets=None, repo_schedules=None, repo_group_runs=None):
        self.cfg = cfg
        self.secrets = secrets
        self.plat = plat or os_platform
        self.connection = connection
        self.repo = repo
        self.repo_schedules = repo_schedules
        self.expansion = None
        self.repo_group_runs = repo_group_runs
        self.group_advance = None
        self.clock = clock or time.monotonic
        self.wall_clock = wall_clock or time.time
        self.hostname = hostname or socket.gethostname()
        self.pid = pid or os.getpid()
        self._load_config = load_config or (lambda: sss_config.get_config(log_name="sss_scheduler"))
        self._load_secrets = load_secrets
        self.log = _Log(_log, {"agent": "-", "ticket": "-", "action": "INICIO"})
        self.lock = None
        self.agent_db_id = None
        self.last_hb_ok = None
        # Etapa 2 (D5): ambientes do vinculo em tbsss_agent_envs, relidos a cada ciclo do orquestrador.
        # served: vinculados com credencial valida (publicados e expurgados); claimable: os ativos entre eles.
        self.served_environments = []
        self.claimable_environments = []
        self._credential_problems = {}
        self._inactive_warned = set()
        self._published_environments = None
        self._environments_read_failed = False
        # Startup check: grupos ainda em encerramento (o laco avanca e limpa) e pastas preservadas.
        self.stopping = {}
        self.preserved = set()
        self.upload_dirs_file = None
        self._upload_dirs_synced_on_startup = False
        self._missing_upload_dirs = ()
        self.params_csv_file = None
        self._params_csv_synced_on_startup = False
        # CR-040 C5: configuracoes do banco (tbsss_settings), lidas na subida e a cada ciclo.
        self.settings_state = None
        self._settings_read_failed = False

    # ------------------------------------------------------------------ util

    def _fail(self, code, reason, *args):
        text = reason % args if args else reason
        self.log.critical("Subida abortada: %s", text, extra={"action": "INICIO"})
        raise StartupFailure(code, text)

    @property
    def agent_id(self):
        return self.cfg.agent.agent_id

    def _conn(self):
        return self.connection.get_connection()

    # --------------------------------------------------------------- passos

    def initialize(self):
        """Passos 1 a 9 do README §8.12 e a checagem de thread unica. Falha: StartupFailure, com a trava
        de instancia e a conexao ja liberadas."""
        try:
            self._steps()
        except StartupFailure:
            self.release_resources()
            raise
        self.log.info("agente inicializado (versao %s, %d grupo(s) em encerramento, %d pasta(s) preservada(s))",
                      sss_config.SSS_VERSION, len(self.stopping), len(self.preserved))
        # CR-032: a instalacao (pasta <TIPO>) e o caminho, ja que o config nao diz mais o ambiente.
        self.log.info("ambiente da instalacao: %s (%s); [oracle] de %s", sss_config.env_label(), sss_config.APP_DIR,
                      getattr(self.cfg.app, "common_path", None) or "config.ini do processo")
        return self

    def release_resources(self):
        """Fecha a conexao e solta a trava de instancia (falha na subida e parada)."""
        if self.connection is not None and hasattr(self.connection, "close"):
            self.connection.close()
        if self.lock is not None:
            self.plat.release_instance(self.lock)
            self.lock = None

    def _steps(self):
        self._step1_user()
        self._step2_config()
        self._step3_secrets()
        self._step4_directories()
        self._step5_instance()
        self._step6_database()
        self._step6_settings()
        self._step6_environment_credentials()
        self._step7_registration()
        self._step8_environments()
        self._step_sync_upload_dirs()
        self._step_sync_params_csv()
        self._step9_startup_check()
        self._check_single_thread()

    def _step1_user(self):
        if self.plat.is_privileged_user():
            self._fail(EXIT_USER, "o agente nao pode rodar como root (README §8.12 passo 1)")

    def _step2_config(self):
        if self.cfg is None:
            try:
                self.cfg = self._load_config()
            except sss_config.ConfigError as exc:  # get_config ja registrou o CRITICAL (README §12.1)
                raise StartupFailure(EXIT_CONFIG, str(exc))
        agent = self.cfg.agent
        self.log.extra["agent"] = agent.agent_id
        try:
            sss_config.validate_instance_name(agent.agent_id, "agent")
            sss_config.check_encoding()
        except sss_config.ConfigError as exc:
            self._fail(EXIT_CONFIG, "%s", exc)
        chosen = self.plat.pick_child_locale(agent.child_locale)
        if not chosen:
            self._fail(EXIT_CONFIG, "child_locale %s nao consta em locale -a, e nao ha outro locale UTF-8 "
                       "(CR-007, R-17)", agent.child_locale)
        if chosen != agent.child_locale:
            # Servidor sem C.UTF-8 (ex.: CentOS 6): os scripts recebem o substituto em LANG e LC_ALL.
            self.log.warning("child_locale %s nao consta em locale -a: os scripts usam %s",
                             agent.child_locale, chosen)
            self.cfg = self.cfg._replace(agent=agent._replace(child_locale=chosen))
            agent = self.cfg.agent
        self._log_interpreters()
        db_conn.connection_budget_s(self.cfg.oracle.dsn, sss_config.call_timeout_s(self.cfg.oracle.call_timeout_ms))
        # Conferencia entre nos no E2E (README §8.9, "Mesmos tempos em todos os nos").
        self.log.info("tempos do fencing: fence_timeout_s=%s node_offline_timeout_s=%s",
                      agent.fence_timeout_s, agent.node_offline_timeout_s)

    def _log_interpreters(self):
        """O python e o python3 do cadastro neste servidor (PATH do agente); python que e Python 2: WARNING."""
        found = self.plat.interpreter_versions()
        self.log.info("interpretadores no PATH do agente: %s", "; ".join(
            "%s -> %s" % (name, "%s (%s)" % (path, version or "versao desconhecida") if path else "nao encontrado")
            for name, path, version in found), extra={"action": "INICIO"})
        for name, path, version in found:
            if name == "python" and version and version.startswith("2."):
                self.log.warning('o interpretador "python" do cadastro e o Python %s (%s): cadastre scripts '
                                 'Python 3 como python3', version, path, extra={"action": "INICIO"})

    def _step3_secrets(self):
        if self.secrets is None:
            try:
                load = self._load_secrets or (
                    lambda: sss_config.load_secrets(self.cfg.secrets.secrets_file, cfg=self.cfg, role="agent"))
                self.secrets = load()
            except sss_config.ConfigError as exc:
                self._fail(EXIT_SECRETS, "secrets.cfg invalido: %s", exc)
        if getattr(self.secrets, "crypto_master_key_is_default", False):
            self.log.warning(sss_config.MSG_DEFAULT_CRYPTO_MASTER_KEY, extra={"action": "INICIO"})

    def _ensure_dir(self, key, path, mode):
        """CR-032 (D12): cria a pasta que falta, fora das pastas do sistema (o prepare_dirs.py saiu)."""
        if self.plat.validate_restricted_dir(path) != "NOT_FOUND":
            return
        try:
            if self.plat.ensure_dir(path, mode):
                self.log.info("pasta criada: %s %s (%04o)", key, path, mode, extra={"action": "INICIO"})
        except OSError as exc:
            self._fail(EXIT_DIRECTORIES, "%s %s nao pode ser criada: %s", key, path, exc.__class__.__name__)

    def _rename_legacy_dirs(self):
        """CR-032 (032e, D21) + Fase 2: pastas derivadas no plural (works, outputs). Na subida, a pasta
        com o nome anterior vira a nova por rename (mesma particao, sem copia), so quando a chave nao
        foi escrita no config (a pasta e a derivada), a anterior existe e a nova nao."""
        agent = self.cfg.agent
        base = os.path.join(sss_config.VAR_DIR, str(agent.agent_id))
        for key in ("work_dir",):
            path = getattr(agent, key, None)
            if not path or os.path.dirname(path) != base:
                continue
            legacy = sss_config.LEGACY_DIR_NAMES.get(os.path.basename(path))
            if not legacy:
                continue
            old = os.path.join(base, legacy)
            if not os.path.isdir(old) or os.path.islink(old) or os.path.lexists(path):
                continue
            try:
                os.rename(old, path)
            except OSError as exc:
                self._fail(EXIT_DIRECTORIES, "%s %s nao pode ser renomeada para %s: %s", key, old, path,
                           exc.__class__.__name__)
            self.log.info("pasta renomeada: %s %s -> %s (CR-032)", key, old, path, extra={"action": "INICIO"})

    def _step4_directories(self):
        agent = self.cfg.agent
        self._rename_legacy_dirs()
        for name, path in (("log_dir", self.cfg.logging.log_dir), ("work_dir", agent.work_dir)):
            self._ensure_dir(name, path, 0o750 if name == "log_dir" else 0o700)
            code = self.plat.validate_restricted_dir(path)
            if code:
                self._fail(EXIT_DIRECTORIES, "%s %s recusado: %s", name, path, code)
        # CR-026: sem [agent] interpreters; o interpretador e conferido a cada ticket (#!, digitado, cadastro).
        # CR-032 (D7): sem usuario de execucao nem helper; tudo roda com a conta do agente.
        for key in ("output_dir",):
            self._check_user_dir(key)
        self._check_script_base_dir()

    def _check_script_base_dir(self) -> None:
        """CR-023 (D5): pasta base inexistente so e avisada; os tickets com caminho relativo dao NOT_FOUND.
        CR-032 (D12): a pasta que falta e criada (vazia)."""
        base = getattr(self.cfg.agent, "script_base_dir", None)
        if base and os.path.isabs(base) and not os.path.lexists(base):
            try:
                if self.plat.ensure_dir(base, 0o755):
                    self.log.info("pasta criada: script_base_dir %s (0755)", base, extra={"action": "INICIO"})
            except OSError as exc:
                self.log.warning("pasta base dos scripts %s nao pode ser criada (%s)", base, exc.__class__.__name__,
                                 extra={"action": "INICIO"})
        if not base:
            self.log.info("sem pasta base dos scripts ([agent] script_base_dir): so caminho absoluto",
                          extra={"action": "INICIO"})
        elif os.path.isdir(base):
            self.log.info("pasta base dos scripts: %s", base, extra={"action": "INICIO"})
        else:
            self.log.warning("pasta base dos scripts %s nao existe: scripts com caminho relativo vao terminar "
                             "em PRECHECK_FAILED (NOT_FOUND)", base, extra={"action": "INICIO"})

    def _check_user_dir(self, key):
        """README §8.12 passo 4: a pasta da chave (CR-012, CR-014, CR-019), criada se faltar, gravavel e fora das
        pastas do sistema."""
        agent = self.cfg.agent
        folder = getattr(agent, key, None)
        if not folder:
            return
        self._ensure_dir(key, folder, 0o755)
        code = self.plat.validate_restricted_dir(folder)
        if code:
            self._fail(EXIT_DIRECTORIES, "%s %s recusado: %s", key, folder, code)

    def _step5_instance(self):
        work = self.cfg.agent.work_dir
        try:
            self.lock = self.plat.lock_instance(os.path.join(work, "sss-%s.lock" % self.agent_id))
        except self.plat.InstanceAlreadyRunning as exc:
            self._fail(EXIT_INSTANCE, "%s", exc)
        stop = os.path.join(work, "sss-%s.stop" % self.agent_id)
        if os.path.exists(stop):
            os.unlink(stop)
            self.log.warning("arquivo .stop antigo removido (CR-007, R-32)")

    def _step6_database(self):
        try:
            if self.connection is None:
                selection = db_conn.select_driver(self.cfg, self.secrets)
                db_conn.initialize(selection, self.cfg)
                self.connection = db_conn.ResilientConnection(self.cfg, self.secrets, role="agent")
            if not self.connection.ensure():
                self._fail(EXIT_DATABASE, "sem conexao com o Oracle")
            conn = self._conn()
            if self.repo is None:
                self.repo = RepoSchedulerQueue.from_config(self.cfg)
            if self.repo_schedules is None:
                self.repo_schedules = RepoSchedulerSchedules.from_config(self.cfg)
            if self.repo_group_runs is None:
                self.repo_group_runs = RepoSchedulerGroupRuns.from_config(self.cfg)
            now_db = db_conn.db_now(conn)
            local = self.wall_clock()
            divergence = abs((datetime.datetime.fromtimestamp(local) - now_db).total_seconds())
            if divergence > CLOCK_SKEW_S:
                self.log.warning("relogio local diverge do SYSDATE em %d s (README §7.1)", divergence)
            db_conn.check_schema_version(conn, owner=self.cfg.oracle.owner.strip(),
                                            prefix=self.cfg.oracle.table_prefix.strip())
        except StartupFailure:
            raise
        except Exception as exc:  # noqa: BLE001 - driver, versao do esquema ou leitura: CRITICAL
            self._fail(EXIT_DATABASE, "banco: %s", exc)

    def _read_linked(self, conn):
        """(ativos, inativos) do vinculo do agente em tbsss_agent_envs (Etapa 2, D5)."""
        active, inactive = self.repo.agent_environments(conn, self.agent_id)
        return list(active), list(inactive)

    def _check_credentials(self, conn, names):
        """{ambiente: (codigo de saida, motivo)} das credenciais invalidas, sem decifrar (README §8.12 passo 6)."""
        if not names:
            return {}
        credentials = self.repo.environment_credentials(conn, names)
        legacy = getattr(self.secrets, "environments", {}) or {}
        problems = {}
        for name in names:
            environment = credentials.get(name)
            if environment is None:
                continue
            user = environment.get("environment_user")
            encrypted = environment.get("environment_password_enc")
            if bool(user) != bool(encrypted):
                problems[name] = (EXIT_ENVIRONMENTS, "credencial incompleta no cadastro do ambiente %s" % name)
            elif encrypted:
                if not encrypted.startswith("enc1:") or len(encrypted) > 4000:
                    problems[name] = (EXIT_ENVIRONMENTS, "token de credencial invalido no ambiente %s" % name)
                elif not getattr(self.secrets, "crypto_master_key", None):
                    problems[name] = (EXIT_SECRETS,
                                      "[crypto] master_key obrigatoria para credenciais do ambiente %s" % name)
            elif environment.get("connection") and name not in legacy:
                problems[name] = (EXIT_SECRETS, "ambiente %s com DSN sem credencial no banco ou secrets.cfg" % name)
        return problems

    def _settings_scopes(self):
        return [settings_catalog.SCOPE_GLOBAL, self.agent_id]

    def _step6_settings(self):
        """Configuracoes do banco (CR-040 C5, README §8.12 passo 6): GLOBAL e o proprio nome, numa consulta.

        Valor invalido recusa a subida (11); tabela ausente (v1 anterior ao CR-040) recusa como banco (15);
        chave fora do catalogo e chave migrada ainda no arquivo so avisam (D-C5b)."""
        try:
            rows = self.repo.settings(self._conn(), self._settings_scopes())
        except Exception as exc:  # noqa: BLE001 - consulta de startup; detalhe seguro do erro
            if db_conn.classify_error(exc) == ("ORA", 942):
                self._fail(EXIT_DATABASE, "tabela tbsss_settings ausente: esquema v1 anterior ao CR-040, recrie o "
                           "banco (README §11.1)")
            self._fail(EXIT_DATABASE, "leitura das configuracoes (tbsss_settings): %s", exc)
        self.settings_state = settings_runtime.SettingsState(self.agent_id, self.log)
        try:
            self.cfg = self.settings_state.boot(self.cfg, rows)
        except settings_runtime.SettingsInvalid as exc:
            self._fail(EXIT_CONFIG, "configuracao invalida no banco (tela Administracao > Configuracoes): %s", exc)
        sss_logging.apply_settings("sss_scheduler", self.cfg, sss_logging.DAEMON_EXTRA_LOGGERS)
        configured = sorted(set("%s %s" % (r.get("scope"), r.get("setting_key")) for r in rows))
        self.log.info("configuracoes do banco: %d valor(es) cadastrado(s)%s; as demais seguem o padrao do sistema",
                      len(configured), (" (%s)" % ", ".join(configured)) if configured else "",
                      extra={"action": "INICIO"})

    def _refresh_settings(self):
        """Releitura a cada ciclo do orquestrador (CR-040 C5, D-C5): sem reiniciar o agente.

        Falha de leitura mantem os ultimos valores (aviso uma vez); valor invalido mantem o ultimo valido."""
        try:
            rows = self.repo.settings(self._conn(), self._settings_scopes())
        except Exception as exc:  # noqa: BLE001 - falha transitoria: mantem os ultimos valores
            if not self._settings_read_failed:
                self.log.warning("releitura das configuracoes falhou: mantidos os ultimos valores (%s)",
                                 exc.__class__.__name__, extra={"action": "CONFIG"})
            self._settings_read_failed = True
            return
        if self._settings_read_failed:
            self.log.info("releitura das configuracoes voltou", extra={"action": "CONFIG"})
        self._settings_read_failed = False
        self.cfg, changes = self.settings_state.refresh(self.cfg, rows)
        if not changes:
            return
        for change in changes:
            self.log.info("configuracao em vigor: %s", change, extra={"action": "CONFIG"})
        if self.expansion is not None:
            self.expansion.cfg = self.cfg.agent
        sss_logging.apply_settings("sss_scheduler", self.cfg, sss_logging.DAEMON_EXTRA_LOGGERS)

    def _step6_environment_credentials(self):
        """Le o vinculo do agente e valida a credencial efetiva de cada ambiente, sem decifrar (Etapa 2, D5/D7).

        Na subida, credencial invalida recusa (12 ou 17); sem vinculo, o agente sobe ocioso com WARN (D7)."""
        try:
            conn = self._conn()
            active, inactive = self._read_linked(conn)
            problems = self._check_credentials(conn, sorted(active + inactive))
        except Exception as exc:  # noqa: BLE001 - consulta de startup; detalhe seguro do erro
            self._fail(EXIT_ENVIRONMENTS, "leitura dos ambientes vinculados e das credenciais: %s", exc)
        for code in (EXIT_ENVIRONMENTS, EXIT_SECRETS):
            reasons = [problems[n][1] for n in sorted(problems) if problems[n][0] == code]
            if reasons:
                self._fail(code, "%s", "; ".join(reasons))
        self.served_environments = sorted(active + inactive)
        self.claimable_environments = sorted(active)
        if not self.served_environments:
            self.log.warning("agente sem ambiente vinculado: sobe ocioso ate ser vinculado na tela Agentes por "
                             "Ambiente (Etapa 2, D7)", extra={"action": "INICIO"})

    def _step7_registration(self):
        agent = self.cfg.agent
        critical = sss_config.critical_config(self.cfg)
        start = self.clock()
        try:
            self.agent_db_id = self.repo.register_agent(self._conn(), {
                "code": agent.agent_id, "hostname": self.hostname, "pid": self.pid,
                "version": sss_config.SSS_VERSION,
                "environments": self._environments_csv(self.served_environments),
                "platform": self.plat.NAME,
                "script_base_dir": getattr(agent, "script_base_dir", None),
                "critical_config": critical, "node_offline_timeout_s": agent.node_offline_timeout_s,
            }, self.plat.process_exists)
            divergent = self.repo.check_config(self._conn(), agent.agent_id, critical,
                                                    agent.node_offline_timeout_s)
        except DuplicateAgent as exc:
            self._fail(EXIT_REGISTRATION, "agent_id duplicado: %s", exc)
        except Exception as exc:  # noqa: BLE001
            self._fail(EXIT_REGISTRATION, "registro do agente: %s", exc)
        if divergent:
            for code, other in divergent:
                self.log.critical("config_criticos diverge do agente %s: local=%s remoto=%s", code, critical, other)
            self._fail(EXIT_REGISTRATION, "configuracao critica diferente da dos outros agentes (CR-007, R-23)")
        self.last_hb_ok = start
        self._published_environments = self._environments_csv(self.served_environments)

    def _step8_environments(self):
        """Ambiente vinculado inativo: WARN e ignorado ate ser reativado (README §8.12 passo 8)."""
        for name in sorted(set(self.served_environments) - set(self.claimable_environments)):
            self.log.warning("ambiente atendido %s inativo: ignorado ate ser reativado", name)
            self._inactive_warned.add(name)

    def _environments_csv(self, names):
        """Lista publicada em tbsss_agents.environments, limitada a coluna (1000 caracteres)."""
        text = ""
        for name in names:
            candidate = name if not text else text + "," + name
            if len(candidate) > AGENT_ENVIRONMENTS_MAX:
                self.log.warning("lista de ambientes do agente acima de %d caracteres: publicada ate %s",
                                 AGENT_ENVIRONMENTS_MAX, text.rsplit(",", 1)[-1], extra={"action": "AMBIENTES"})
                break
            text = candidate
        return text

    def _refresh_environments(self):
        """Releitura do vinculo a cada ciclo do orquestrador (Etapa 2, D5).

        Ambiente novo tem a credencial validada aqui, sem derrubar o agente: invalido fica fora do claim, com
        ERROR uma vez por mudanca. Ambiente retirado deixa de receber claim novo (o que roda termina). Falha de
        leitura mantem a ultima lista. A lista efetiva e regravada em tbsss_agents.environments quando muda.
        """
        conn = self._conn()
        try:
            active, inactive = self._read_linked(conn)
            linked = sorted(active + inactive)
            problems = self._check_credentials(conn, linked)
        except Exception as exc:  # noqa: BLE001 - falha transitoria: mantem a ultima lista (D5)
            if not self._environments_read_failed:
                self.log.warning("releitura dos ambientes vinculados falhou: mantida a ultima lista (%s)",
                                 exc.__class__.__name__, extra={"action": "AMBIENTES"})
            self._environments_read_failed = True
            return
        if self._environments_read_failed:
            self.log.info("releitura dos ambientes vinculados voltou", extra={"action": "AMBIENTES"})
        self._environments_read_failed = False
        for name in sorted(problems):
            if self._credential_problems.get(name) != problems[name]:
                self.log.error("ambiente %s fora do claim: %s", name, problems[name][1],
                               extra={"action": "AMBIENTES"})
        for name in sorted(set(self._credential_problems) - set(problems)):
            if name in linked:
                self.log.info("ambiente %s com credencial valida: volta ao claim", name,
                              extra={"action": "AMBIENTES"})
        self._credential_problems = problems
        served = [n for n in linked if n not in problems]
        claimable = [n for n in sorted(active) if n not in problems]
        for name in sorted(set(inactive) - self._inactive_warned):
            if name not in problems:
                self.log.warning("ambiente atendido %s inativo: ignorado ate ser reativado", name,
                                 extra={"action": "AMBIENTES"})
        self._inactive_warned = set(inactive)
        added = sorted(set(claimable) - set(self.claimable_environments))
        removed = sorted(set(self.claimable_environments) - set(claimable))
        if added or removed:
            self.log.info("ambientes do agente: incluidos %s; retirados %s (claim novo so nos atuais)",
                          ", ".join(added) or "-", ", ".join(removed) or "-", extra={"action": "AMBIENTES"})
        if self.served_environments and not served:
            self.log.warning("agente sem ambiente vinculado: fica ocioso ate ser vinculado na tela Agentes por "
                             "Ambiente (Etapa 2, D7)", extra={"action": "AMBIENTES"})
        self.served_environments = served
        self.claimable_environments = claimable
        csv = self._environments_csv(served)
        if csv != self._published_environments:
            self.repo.publish_environments(conn, self.agent_id, self.hostname, self.pid, csv)
            self._published_environments = csv

    def _sync_upload_dirs(self, startup=False):
        """Sincroniza var/<agent_id>/upload_dirs.env com os diretorios ativos do banco."""
        agent = self.cfg.agent
        action = "INICIO" if startup else "UPLOAD_SYNC"
        sync_log = _Log(_log, {"agent": self.agent_id, "ticket": "-", "action": action})
        target_path = env_builder.upload_dirs_file_path(agent.work_dir)
        self.upload_dirs_file = target_path
        if self.repo is not None and hasattr(self.repo, "active_upload_dirs"):
            try:
                rows = self.repo.active_upload_dirs(self._conn())
            except Exception as exc:  # noqa: BLE001
                if startup:
                    self._fail(EXIT_ENVIRONMENTS, "leitura dos diretorios de upload: %s", exc)
                raise
        else:
            rows = []
        storage = getattr(self.cfg, "storage", None)
        shared_base = (
            storage.shared_base_dir
            if storage is not None
            else sss_config.resolve_shared_base_dir(None)
        )
        resolved, missing = upload_dirs_sync.resolve_active_upload_dirs(
            rows, shared_base, logger=sync_log
        )
        max_backups = getattr(
            agent, "upload_dirs_max_backups", upload_dirs_sync.DEFAULT_MAX_BACKUPS
        )
        result = upload_dirs_sync.sync_upload_dirs_file(
            env_builder.agent_data_dir(agent.work_dir),
            resolved,
            max_backups=max_backups,
            plat=self.plat,
            wall_clock=self.wall_clock,
            pid=self.pid,
            logger=sync_log,
            missing_codes=missing,
        )
        if result.error:
            if startup and not os.path.isfile(target_path):
                self._fail(
                    EXIT_DIRECTORIES, "falha ao gravar %s: %s", target_path, result.error
                )
            return result
        self._missing_upload_dirs = result.missing_codes
        if result.changed:
            sync_log.info(
                "%s atualizado (%d diretorio(s), backup=%s, expurgados=%d)",
                env_builder.UPLOAD_DIRS_FILENAME,
                len(resolved),
                result.backup_path or "-",
                result.pruned,
                extra={"action": action},
            )
        return result

    def _step_sync_upload_dirs(self):
        result = self._sync_upload_dirs(startup=True)
        if not result.error:
            self._upload_dirs_synced_on_startup = True

    def _upload_dirs_sync_cycle(self):
        self._sync_upload_dirs(startup=False)

    def _sync_params_csv(self, startup=False):
        """Sincroniza var/<agent_id>/params.csv com os registros ativos do banco."""
        agent = self.cfg.agent
        action = "INICIO" if startup else "PARAMS_SYNC"
        sync_log = _Log(_log, {"agent": self.agent_id, "ticket": "-", "action": action})
        target_path = env_builder.params_csv_file_path(agent.work_dir)
        self.params_csv_file = target_path
        if self.repo is not None and hasattr(self.repo, "active_param_records"):
            try:
                rows = self.repo.active_param_records(self._conn())
            except Exception as exc:  # noqa: BLE001
                if startup:
                    self._fail(EXIT_ENVIRONMENTS, "leitura dos parametros CSV: %s", exc)
                raise
        else:
            rows = []
        max_backups = getattr(
            agent, "params_max_backups", params_csv_sync.DEFAULT_MAX_BACKUPS
        )
        result = params_csv_sync.sync_params_csv_file(
            env_builder.agent_data_dir(agent.work_dir),
            rows,
            max_backups=max_backups,
            plat=self.plat,
            wall_clock=self.wall_clock,
            pid=self.pid,
            logger=sync_log,
        )
        if result.error:
            if startup and not os.path.isfile(target_path):
                self._fail(
                    EXIT_DIRECTORIES, "falha ao gravar %s: %s", target_path, result.error
                )
            return result
        if result.changed:
            sync_log.info(
                "%s atualizado (%d registro(s), backup=%s, expurgados=%d)",
                env_builder.PARAMS_CSV_FILENAME,
                result.record_count,
                result.backup_path or "-",
                result.pruned,
                extra={"action": action},
            )
        return result

    def _step_sync_params_csv(self):
        result = self._sync_params_csv(startup=True)
        if not result.error:
            self._params_csv_synced_on_startup = True

    def _params_csv_sync_cycle(self):
        self._sync_params_csv(startup=False)

    def _check_single_thread(self):
        if threading.active_count() != 1:
            names = ", ".join(sorted(t.name for t in threading.enumerate()))
            self._fail(EXIT_THREADS, "o processo tem %d threads antes do primeiro spawn (%s); o preexec_fn "
                                       "exige thread unica (README §3.1)", threading.active_count(), names)

    # -------------------------------------------------------- startup check

    def _local_dirs(self):
        """{ticket_id: pasta} das pastas work_dir/ticket_<id> (nao segue links)."""
        work = self.cfg.agent.work_dir
        dirs = {}
        for name in sorted(os.listdir(work)):
            path = os.path.join(work, name)
            suffix = name[len(_DIR_PREFIX):]
            if name.startswith(_DIR_PREFIX) and suffix.isdigit() and os.path.isdir(path) \
                    and not os.path.islink(path):
                dirs[int(suffix)] = path
        return dirs

    def _step9_startup_check(self):
        """O disco do agente e a fonte de verdade sobre o que ele iniciou (README §8.12 passo 9)."""
        try:
            self._startup_check()
        except StartupFailure:
            raise
        except Exception as exc:  # noqa: BLE001
            self._fail(EXIT_STARTUP, "startup check: %s", exc)

    def _startup_check(self):
        agent = self.cfg.agent
        conn = self._conn()
        running = dict((t["id"], t) for t in self.repo.agent_running_tickets(conn, self.agent_id))
        dirs = self._local_dirs()
        results = {}
        for tid, dir_value in sorted(dirs.items()):
            log = _Log(_log, {"agent": self.agent_id, "ticket": tid, "action": "STARTUP"})
            proc = _read_state(dir_value, executor.PROC, self.plat)
            spawn = _read_state(dir_value, executor.SPAWN, self.plat)
            results[tid] = _read_state(dir_value, executor.RESULT, self.plat)
            if proc is not None:
                self._reopen(tid, dir_value, proc, log)
            elif spawn is not None:
                # Talvez iniciado (CR-008, R-01): nunca volta a fila. Unica espera da subida (kill_grace_s).
                if self.plat.stop_ticket(agent.work_dir, tid, agent.kill_grace_s) == "UNSUPPORTED":
                    # O processo pode seguir vivo: a pasta fica como rastro (CR-008, R-26).
                    self.preserved.add(tid)
                    log.warning("TALVEZ_INICIADO sem meio de encerrar nesta plataforma")
                log.error("TALVEZ_INICIADO: .sss_spawn sem .sss_proc")
        for tid, ticket in sorted(running.items()):
            log = _Log(_log, {"agent": self.agent_id, "ticket": tid, "action": "STARTUP"})
            if tid in dirs:
                res = results.get(tid)
                if res is not None:
                    self._finalize(tid, res["status"], res["status_reason"], res["return_code"], log,
                                    "resultado local gravado antes da queda")
                else:
                    self._finalize(tid, "FAILED", "ORPHAN_PROCESS", -2, log, "processo sem acompanhamento")
                    if tid not in self.stopping and tid not in self.preserved:
                        try:
                            executor.record_result(
                                executor.Execution(tid, dirs[tid], None), "FAILED", "ORPHAN_PROCESS", -2
                            )
                        except OSError:
                            pass
            elif ticket["process_id"] is None:
                outcome = self.repo.return_to_queue(conn, tid, self.agent_id)
                (log.warning if outcome != "PERDIDO" else log.info)("ticket sem pasta local e sem PID: %s",
                                                                     outcome)
            else:
                self._finalize(tid, "FAILED", "ORPHAN_PROCESS", -2, log, "PID sem pasta local")
        # Fase 2: work_dir/ticket_<id>/ concluidos ficam preservados ate o expurgo por retencao.
        conn.commit()

    def _reopen(self, tid, folder, proc, log):
        process = self.plat.reopen_group(proc)
        if process is None:
            return
        execution = executor.Execution(tid, folder, None)
        execution.process = process
        execution.pid = process.pid
        execution.identity = process.identity
        executor.request_stop(execution, self.clock(), grace_s=self.cfg.agent.kill_grace_s)
        if execution.no_identity:
            self.preserved.add(tid)  # CR-008, R-26: o unico rastro do processo fica
        elif not executor.advance_stop(execution, self.clock()):
            self.stopping[tid] = execution  # o laco avanca o encerramento e limpa a pasta depois
            log.warning("grupo do ticket em encerramento na subida (pid %s)", process.pid)

    def _finalize(self, tid, status, reason, rc, log, detail):
        """Finaliza o ticket RUNNING deste agente com a linha [SSS] no log em disco (README §5.2; Fase 4)."""
        conn = self._conn()
        self._linha_sss(conn, tid, "%s: %s (agente %s)" % (reason, detail, self.agent_id))
        if not self.repo.finalize(conn, tid, self.agent_id, status, reason, rc):
            log.warning("OWNERSHIP_LOST na subida: o ticket ja nao era deste agente")
        elif status == "SUCCESS":
            log.info("ticket finalizado na subida pelo resultado local: %s/%s", status, reason)
        else:
            log.error("ticket finalizado na subida: %s/%s (%s)", status, reason, detail)

    def _linha_sss(self, conn, tid, text, ticket=None):
        target = ticket
        if target is None and conn is not None:
            try:
                target = self.repo.get_ticket(conn, tid)
            except Exception as exc:  # noqa: BLE001 - leitura pontual; a finalizacao segue
                _log.warning("leitura do ticket para linha [SSS] falhou (%s)", exc.__class__.__name__,
                             extra={"agent": self.agent_id, "ticket": tid, "action": "LOG"})
                return
        if target is None:
            return
        try:
            executor.append_ticket_sss_line(self.cfg.logging.log_dir, target, text)
        except OSError as exc:  # a linha e informativa; a finalizacao segue
            _log.warning("linha [SSS] nao gravada no log do ticket (%s)", exc.__class__.__name__,
                         extra={"agent": self.agent_id, "ticket": tid, "action": "LOG"})

    def _clean_dir(self, tid, folder):
        execution = executor.Execution(tid, folder, None)
        try:
            executor.clean(execution)
        except Exception as exc:  # noqa: BLE001 - a pasta fica para a proxima subida
            self.preserved.add(tid)
            _log.warning("pasta do ticket nao removida na subida (%s)", exc.__class__.__name__,
                         extra={"agent": self.agent_id, "ticket": tid, "action": "STARTUP"})

    # ======================================================================
    # Laco (README §8.1)
    # ======================================================================

    def prepare_loop(self, wait):
        """Estado do laco: mapa local, controle de retencao e os tres prazos.

        esperar(segundos): a unica espera do daemon, entre iteracoes (no maximo 1 s); o run_scheduler injeta a
        real e os testes, um duble. Nenhuma operacao do laco espera (CR-007, R-04)."""
        self.executions = {}
        self.pending_returns = set()
        self._next_work_purge = 0.0
        self._next_output_purge = 0.0
        self._next_log_purge = 0.0
        # Parada (README §8.11; F8.4d): _stopping suspende claim e desdobro.
        self._stopping = False
        self._terminating = False
        self._drain_until = None
        # Self-fencing e NODE_OFFLINE (F8.4c; README §8.8 e §8.9).
        self.fenced = False
        self._clock_ref = None          # (SYSDATE, monotonico) do ultimo SYSDATE lido
        self._node_offline_suspended_until = None
        self._wait = wait
        now = self.clock()
        sync_interval = getattr(
            self.cfg.agent,
            "upload_dirs_sync_interval_seconds",
            upload_dirs_sync.DEFAULT_SYNC_INTERVAL_S,
        )
        params_interval = getattr(
            self.cfg.agent,
            "params_sync_interval_seconds",
            params_csv_sync.DEFAULT_SYNC_INTERVAL_S,
        )
        self.upload_dirs_file = env_builder.upload_dirs_file_path(self.cfg.agent.work_dir)
        self.params_csv_file = env_builder.params_csv_file_path(self.cfg.agent.work_dir)
        self.deadlines = {
            "rapido": now,
            "heartbeat": now,
            "orquestrador": now,
            "upload_dirs": (now + sync_interval) if self._upload_dirs_synced_on_startup else now,
            "params_csv": (now + params_interval) if self._params_csv_synced_on_startup else now,
        }
        self._last_disk_warning = None
        self.exit_code = 0
        return self

    def _secret_values(self):
        seg = self.secrets
        values = [getattr(seg, "oracle_password", None)]
        for cred in (getattr(seg, "environments", None) or {}).values():
            values.append(getattr(cred, "password", None))
        return values

    def run(self, stop_event, wait=None, until=None, limit_s=None):
        """Laco principal ate a parada (flag com is_set() ou arquivo .stop). Devolve o codigo de saida.

        ate/limit_s: so para os testes (condicao de termino e prazo maximo do harness).
        """
        if not hasattr(self, "executions"):
            self.prepare_loop(wait)
        agent = self.cfg.agent
        stop = os.path.join(agent.work_dir, "sss-%s.stop" % self.agent_id)
        end = None if limit_s is None else self.clock() + limit_s
        while True:
            # CR-040 C5: a configuracao em vigor pode mudar a cada ciclo do orquestrador (tbsss_settings).
            agent = self.cfg.agent
            # Antes dos ciclos: com a parada ja pedida, o orquestrador desta volta nao pode fazer claim nem
            # desdobro (README §8.11).
            code = self._handle_stop(stop_event, stop)
            if code is not None:
                return code
            self._iteration()
            self._check_fence()
            now = self.clock()
            try:
                if now >= self.deadlines["rapido"]:
                    self.deadlines["rapido"] = now + agent.cancel_poll_interval_s
                    self._cycle("rapido", self._fast_cycle)
                    self._check_fence()
                if now >= self.deadlines["heartbeat"]:
                    self.deadlines["heartbeat"] = now + agent.heartbeat_interval_s
                    self._cycle("heartbeat", self._heartbeat_cycle)
                    self._check_fence()
                if now >= self.deadlines["orquestrador"]:
                    self.deadlines["orquestrador"] = now + agent.orchestrator_interval_s
                    if not self.fenced:
                        self._cycle("orquestrador", self._orchestrator_cycle)
                        self._check_fence()
                if now >= self.deadlines["upload_dirs"]:
                    sync_interval = getattr(
                        agent,
                        "upload_dirs_sync_interval_seconds",
                        upload_dirs_sync.DEFAULT_SYNC_INTERVAL_S,
                    )
                    self.deadlines["upload_dirs"] = now + sync_interval
                    if not self.fenced:
                        self._cycle("upload_dirs", self._upload_dirs_sync_cycle)
                        self._check_fence()
                if now >= self.deadlines["params_csv"]:
                    params_interval = getattr(
                        agent,
                        "params_sync_interval_seconds",
                        params_csv_sync.DEFAULT_SYNC_INTERVAL_S,
                    )
                    self.deadlines["params_csv"] = now + params_interval
                    if not self.fenced:
                        self._cycle("params_csv", self._params_csv_sync_cycle)
                        self._check_fence()
            except RegistrationLost as exc:
                self.log.critical("REGISTRO_PERDIDO: %s; encerramento TERMINATE", exc, extra={"action": "HB"})
                self.stop_all("TERMINATE", registration_lost=True)
                return EXIT_REGISTRATION_LOST
            # Depois dos ciclos: um sinal que chegou durante eles e tratado sem esperar a proxima volta.
            code = self._handle_stop(stop_event, stop)
            if code is not None:
                return code
            if (until is not None and until()) or (end is not None and self.clock() >= end):
                return self.exit_code
            wait_s = min(self.deadlines.values()) - self.clock()
            self._wait(max(0.0, min(MAX_WAIT_INTERVAL_S, wait_s)))

    # ---------------------------------------------------- parada DRAIN (README §8.11)

    def _handle_stop(self, stop_event, stop_path):
        """Parada pedida (flag ou arquivo .stop): TERMINATE encerra ja; DRAIN suspende claim e desdobro e
        encerra ao drenar ou ao vencer shutdown_grace_s. Devolve o codigo de saida, ou None para seguir."""
        if not (stop_event.is_set() or os.path.exists(stop_path)):
            return None
        if self.cfg.agent.shutdown_mode != "DRAIN":
            return self.stop_all("TERMINATE")
        if self._drain_until is None:
            self._start_drain()
        if self._drained() or self.clock() >= self._drain_until:
            return self.stop_all("DRAIN")
        return None

    def _start_drain(self):
        """DRAIN: para claim e desdobro e aguarda os filhos por ate shutdown_grace_s, mantendo heartbeat,
        varredura, saida e fence pelo laco normal (CR-007, R-04)."""
        self._stopping = True
        self._drain_until = self.clock() + self.cfg.agent.shutdown_grace_s
        self.log.warning("DRAIN: parada pedida; sem claim nem desdobro, aguardando %d execucao(oes) por ate %d s",
                         len(self.executions), self.cfg.agent.shutdown_grace_s, extra={"action": "PARADA"})

    def _drained(self):
        return not (self.executions or self.stopping)

    # ---------------------------------------------------- self-fencing (README §8.9)

    def _fence_expired(self):
        return self.last_hb_ok is not None and self.clock() - self.last_hb_ok > self.cfg.agent.fence_timeout_s

    def _check_fence(self):
        """A cada iteracao e depois de cada chamada ao banco (CR-007, R-04): sem heartbeat confirmado ha mais de
        fence_timeout_s (medido do inicio da transacao, CR-008 R-09), encerra TODAS as execucoes de uma vez pela
        maquina de estados (SIGTERM em todas, SIGKILL nas restantes depois de kill_grace_s), suspende claims,
        desdobro e NODE_OFFLINE e registra CRITICAL FENCED. Sai do modo cercado so com um heartbeat confirmado."""
        if self.fenced or not self._fence_expired():
            return
        self.fenced = True
        running = [item for item in self.executions.values() if item.phase == _Item.RODANDO]
        for item in running:
            self._stop(item, "FENCED")
        self.log.critical("FENCED: sem heartbeat confirmado ha %.0f s (fence_timeout_s %d); %d execucao(oes) "
                          "encerrada(s), claims e desdobro suspensos ate o banco voltar",
                          self.clock() - self.last_hb_ok, self.cfg.agent.fence_timeout_s, len(running),
                          extra={"action": "FENCE"})

    def _leave_fence(self):
        self.fenced = False
        self.log.warning("FENCED encerrado: heartbeat confirmado; os tickets que o agente possuia sao finalizados "
                         "pelo resultado local ou como FENCED", extra={"action": "FENCE"})

    def _clock_jump(self, sysdate):
        """CR-007 D3 / CR-008 R-10: True (e inicia a suspensao do NODE_OFFLINE) se o avanco do SYSDATE diferir do
        avanco do monotonico em mais de CLOCK_JUMP_S desde o ultimo SYSDATE lido."""
        now = self.clock()
        ref, self._clock_ref = self._clock_ref, (sysdate, now)
        if ref is None or sysdate is None:
            return False
        difference = (sysdate - ref[0]).total_seconds() - (now - ref[1])
        if abs(difference) <= CLOCK_JUMP_S:
            return False
        self._node_offline_suspended_until = now + self.cfg.agent.node_offline_timeout_s
        self.log.warning("SALTO_RELOGIO: o SYSDATE andou %.0f s diferente do relogio monotonico; NODE_OFFLINE "
                         "suspenso por %d s", difference, self.cfg.agent.node_offline_timeout_s, extra={"action": "HB"})
        return True

    def _cycle(self, name, function):
        """Um ciclo isolado: erro registrado com contexto; erro de rede descarta a conexao (reconexao no
        ciclo seguinte, uma tentativa por ciclo, sem esperar)."""
        if not self.connection.ensure():
            if name == "rapido":
                self._iteration_without_db()
            return
        try:
            function()
        except RegistrationLost:
            raise
        except Exception as exc:  # noqa: BLE001 - o laco nunca cai por um ciclo
            self.log.error("ciclo %s falhou: %s", name, exc, exc_info=not db_conn.is_network_error(exc),
                           extra={"action": name.upper()})
            self.connection.notify_error(exc)

    def _iteration_without_db(self):
        """Sem banco, os processos seguem acompanhados localmente (timeout e teto local)."""
        self._check_limits()

    # ---------------------------------------------------- toda iteracao

    def _iteration(self):
        """Maquinas de encerramento, coleta dos processos que terminaram e finalizacao."""
        now = self.clock()
        for tid, ex in list(self.stopping.items()):
            if executor.advance_stop(ex, now):
                del self.stopping[tid]
                if not os.path.exists(os.path.join(ex.work_dir_ticket, executor.RESULT)):
                    try:
                        executor.record_result(ex, "FAILED", "ORPHAN_PROCESS", -2)
                    except OSError:
                        pass
        for tid, item in sorted(self.executions.items()):
            ex = item.execution
            if item.phase == _Item.RODANDO:
                if executor.check(ex) is not None:
                    # Terminou sozinho: o grupo e encerrado mesmo assim (R-02), prevalece o resultado real.
                    self._stop(item, None)
                continue
            if item.phase == _Item.ENCERRANDO:
                if executor.advance_stop(ex, now):
                    item.phase = _Item.FINALIZAR
                continue
            if item.phase == _Item.FINALIZAR:
                self._finalize_execution(item)

    def _stop(self, item, reason):
        """Pede o encerramento do grupo (SIGTERM, prazo, SIGKILL) sem esperar. motivo None: saida natural."""
        if item.phase != _Item.RODANDO:
            return
        ex = item.execution
        if reason is not None and executor.check(ex) is not None:
            reason = None  # o processo ja tinha terminado: prevalece o resultado real (README §5.6)
        item.reason = reason
        executor.request_stop(ex, self.clock(), grace_s=self.cfg.agent.kill_grace_s)
        item.phase = _Item.ENCERRANDO
        if reason is not None:
            item.log.warning("encerramento pedido: %s", reason, extra={"action": "ENCERRAR"})

    def _result(self, item):
        if item.reason in _FINAL:
            return _FINAL[item.reason]
        rc = executor.check(item.execution)
        if rc is None:
            # Lider reaberto ou coletado por outro caminho: sem returncode, o agente nao sabe o desfecho.
            return ("FAILED", "ORPHAN_PROCESS", -2)
        return executor.translate_return(rc, self.plat.NAME)

    def _finalize_execution(self, item):
        """Passos finais de encerramento (README §8.7; Fase 4: log integral ja esta em disco)."""
        conn = self._conn()
        if conn is None:
            return False
        if item.reason == "OWNERSHIP_LOST":
            item.log.error("OWNERSHIP_LOST: o ticket ja nao e deste agente; nenhum status gravado",
                           extra={"action": "FINALIZAR"})
            self._remove(item)
            return False
        if item.result is None:
            item.result = self._result(item)
            executor.record_result(item.execution, *item.result)
        try:
            wrote = self.repo.finalize(conn, item.tid, self.agent_id, *item.result)
        except Exception as exc:  # noqa: BLE001 - finalizacao pendente (CR-007 R-03), refeita no ciclo rapido
            if not item.finalize_pending:
                item.log.warning("finalizacao pendente (%s)", exc.__class__.__name__, extra={"action": "FINALIZAR"})
            item.finalize_pending = True
            self.connection.notify_error(exc)
            return False
        if wrote:
            item.log.info("ticket finalizado: %s/%s rc=%s", *item.result, extra={"action": "FINALIZAR"})
            if item.output_dir and item.output_base:
                try:
                    executor.cleanup_empty_output_dir(item.output_base, item.output_dir)
                except OSError as exc:
                    item.log.warning("limpeza de pasta de saida vazia falhou (%s)",
                                     exc.__class__.__name__, extra={"action": "SAIDA"})
        else:
            item.log.error("OWNERSHIP_LOST na finalizacao: o resultado fica so no log local",
                           extra={"action": "FINALIZAR"})
        self._remove(item)
        return True

    def _remove(self, item):
        self.executions.pop(item.tid, None)
        # Fase 2: work_dir/ticket_<id>/ (exec/ e sss_context.env) fica preservada ate retencao.

    def _clean(self, tid, folder, execution=None):
        """Preservado apenas como ponto explicito de remocao quando solicitado fora do fim normal."""
        if not folder:
            return
        if execution is None:
            return self._clean_dir(tid, folder)
        try:
            executor.clean(execution)
        except Exception as exc:  # noqa: BLE001 - a pasta fica para a proxima subida
            _log.warning("pasta do ticket nao removida (%s)", exc.__class__.__name__,
                         extra={"agent": self.agent_id, "ticket": tid, "action": "LIMPEZA"})

    # ---------------------------------------------------- ciclo rapido

    def _fast_cycle(self):
        self._check_limits()
        if self.fenced:
            return  # em modo cercado, so o heartbeat tenta o banco (README §8.9)
        conn = self._conn()
        own = self.repo.own_sweep(conn, self.agent_id)
        for tid, item in list(self.executions.items()):
            if item.phase == _Item.RESERVADO:
                continue
            if tid not in own:
                if item.phase == _Item.RODANDO:
                    self._stop(item, "OWNERSHIP_LOST")
                elif item.phase in (_Item.ENCERRANDO, _Item.FINALIZAR) and item.reason != "OWNERSHIP_LOST" \
                        and not item.finalize_pending:
                    item.reason = "OWNERSHIP_LOST"
                continue
            if own[tid] == "Y" and item.phase == _Item.RODANDO:
                self._stop(item, "CANCEL")
        for tid in sorted(set(own) - set(self.executions) - set(self.stopping) - self.pending_returns):
            self._reconcile(tid)
        self._pending()

    def _active_ticket_ids_for_purge(self):
        active_ids = (
            set(getattr(self, "executions", ()))
            | set(getattr(self, "stopping", ()))
            | set(getattr(self, "preserved", ()))
            | set(getattr(self, "pending_returns", ()))
        )
        conn = self._conn() if self.connection is not None else None
        if conn is not None and self.repo is not None:
            try:
                for row in self.repo.agent_running_tickets(conn, self.agent_id):
                    active_ids.add(int(row["id"]))
            except Exception as exc:  # noqa: BLE001 - falha pontual nao bloqueia expurgo de ja finalizados
                self.log.warning("leitura de tickets ativos no expurgo falhou (%s)",
                                 exc.__class__.__name__, extra={"action": "RETENCAO"})
                return None
        return active_ids

    def _purge_expired_work_dirs(self, force=False):
        """Rotina periodica de expurgo de work_dir/ticket_* por retencao (Fase 2)."""
        now = self.clock()
        if not force and now < getattr(self, "_next_work_purge", 0.0):
            return []
        self._next_work_purge = now + WORK_DIR_PURGE_INTERVAL_S
        storage = getattr(self.cfg, "storage", None)
        retention_days = storage.work_dir_retention_days if storage is not None else 365
        active_ids = self._active_ticket_ids_for_purge()
        if active_ids is None:
            return []
        removed = executor.purge_expired_work_dirs(
            self.cfg.agent.work_dir, retention_days,
            now_wall=self.wall_clock(), active_ticket_ids=active_ids, plat=self.plat,
        )
        if removed:
            self.log.info("expurgo de retencao (%d dias): %d pasta(s) de ticket removida(s)",
                          retention_days, len(removed), extra={"action": "RETENCAO"})
        return removed

    def _purge_expired_output_dirs(self, force=False):
        """Rotina periodica de expurgo de saidas em disco por retencao (Fase 3; padrao 730 dias)."""
        now = self.clock()
        if not force and now < getattr(self, "_next_output_purge", 0.0):
            return []
        self._next_output_purge = now + WORK_DIR_PURGE_INTERVAL_S
        base_dir = getattr(self.cfg.agent, "output_dir", None)
        if not base_dir:
            return []
        storage = getattr(self.cfg, "storage", None)
        retention_days = storage.output_retention_days if storage is not None else 730
        active_ids = self._active_ticket_ids_for_purge()
        if active_ids is None:
            return []
        env_dirs = []
        for env in self.served_environments:
            try:
                env_dirs.append(log_paths.environment_dir(env))
            except ValueError:
                continue
        removed = executor.purge_expired_output_dirs(
            base_dir, env_dirs, retention_days,
            now_wall=self.wall_clock(), active_ticket_ids=active_ids, plat=self.plat,
        )
        if removed:
            self.log.info("expurgo de saidas (%d dias): %d pasta(s) removida(s)",
                          retention_days, len(removed), extra={"action": "RETENCAO"})
        return removed

    def _purge_expired_log_dirs(self, force=False):
        """Rotina periodica de expurgo de logs de execucao em disco por retencao (Fase 4; padrao 730 dias)."""
        now = self.clock()
        if not force and now < getattr(self, "_next_log_purge", 0.0):
            return []
        self._next_log_purge = now + WORK_DIR_PURGE_INTERVAL_S
        base_dir = self.cfg.logging.log_dir
        if not base_dir:
            return []
        storage = getattr(self.cfg, "storage", None)
        retention_days = storage.log_retention_days if storage is not None else 730
        active_ids = self._active_ticket_ids_for_purge()
        if active_ids is None:
            return []
        env_dirs = []
        for env in self.served_environments:
            try:
                env_dirs.append(log_paths.environment_dir(env))
            except ValueError:
                continue
        removed = executor.purge_expired_log_dirs(
            base_dir, env_dirs, retention_days,
            now_wall=self.wall_clock(), active_ticket_ids=active_ids, plat=self.plat,
        )
        if removed:
            self.log.info("expurgo de logs (%d dias): %d arquivo(s) removido(s)",
                          retention_days, len(removed), extra={"action": "RETENCAO"})
        return removed

    def _check_limits(self):
        now = self.clock()
        limit_bytes = self.cfg.logging.max_local_log_size_bytes
        for item in list(self.executions.values()):
            if item.phase != _Item.RODANDO:
                continue
            if item.timeout_s and now - item.start > item.timeout_s:
                self._stop(item, "TIMEOUT")
            elif (
                not item.log_limit_warned
                and executor.local_log_exceeded(item.execution, limit_bytes)
            ):
                self._warn_log_limit(item)

    def _warn_log_limit(self, item):
        """CR-036 (D1): log em disco acima de max_local_log_size_bytes so alerta, uma vez por ticket;
        o script continua. O disco segue protegido pelo log_dir_min_free_mb do claim."""
        item.log_limit_warned = True
        limit_bytes = self.cfg.logging.max_local_log_size_bytes
        # abaixo de 1 MB (o minimo da chave e 1.024 bytes), em KB, para nao sair "acima de 0 MB"
        limit = ("%d MB" % (limit_bytes // (1024 * 1024)) if limit_bytes >= 1024 * 1024
                 else "%d KB" % (limit_bytes // 1024))
        item.log.warning("log local acima de %s (max_local_log_size_bytes): alerta, o script continua",
                         limit, extra={"action": "LOG"})
        note = "log local acima de %s (alerta; o script continua)" % limit
        try:
            executor.append_local_line(item.execution, note)
        except OSError as exc:  # a linha e informativa; o ticket segue
            item.log.warning("linha [SSS] do alerta de log nao gravada (%s)", exc.__class__.__name__,
                             extra={"action": "LOG"})

    def _reconcile(self, tid):
        """Ticket RUNNING deste agente fora do mapa local (CR-007 R-03; CR-008 R-01, R-02): mesmo tratamento do
        startup check para esse ticket."""
        conn = self._conn()
        dir_value = os.path.join(self.cfg.agent.work_dir, "ticket_%d" % tid)
        log = _Log(_log, {"agent": self.agent_id, "ticket": tid, "action": "VARREDURA"})
        if os.path.isdir(dir_value) and not os.path.islink(dir_value):
            proc = _read_state(dir_value, executor.PROC, self.plat)
            spawn = _read_state(dir_value, executor.SPAWN, self.plat)
            res = _read_state(dir_value, executor.RESULT, self.plat)
            if proc is not None:
                self._reopen(tid, dir_value, proc, log)
            elif spawn is not None:
                if self.plat.stop_ticket(self.cfg.agent.work_dir, tid, self.cfg.agent.kill_grace_s) == "UNSUPPORTED":
                    self.preserved.add(tid)
                    log.warning("TALVEZ_INICIADO sem meio de encerrar nesta plataforma")
                log.error("TALVEZ_INICIADO: .sss_spawn sem .sss_proc")
            if res is not None:
                self._finalize(tid, res["status"], res["status_reason"], res["return_code"], log,
                                "resultado local")
            else:
                self._finalize(tid, "FAILED", "ORPHAN_PROCESS", -2, log, "processo sem acompanhamento")
            if tid not in self.stopping and tid not in self.preserved:
                self._clean_dir(tid, dir_value)
            return
        ticket = self.repo.get_ticket(conn, tid)
        if ticket is not None and ticket.get("process_id") is None:
            self._return_to_queue(tid, log)
        else:
            self._finalize(tid, "FAILED", "ORPHAN_PROCESS", -2, log, "PID sem pasta local")

    def _return_to_queue(self, tid, log):
        try:
            outcome = self.repo.return_to_queue(self._conn(), tid, self.agent_id)
        except Exception as exc:  # noqa: BLE001 - devolucao pendente (CR-008, R-08)
            self.pending_returns.add(tid)
            log.warning("devolucao pendente (%s)", exc.__class__.__name__, extra={"action": "DEVOLVER"})
            self.connection.notify_error(exc)
            return
        self.pending_returns.discard(tid)
        if outcome == "DEVOLVIDO":
            log.info("devolucao: %s", outcome, extra={"action": "DEVOLVER"})
        else:
            log.warning("devolucao: %s", outcome, extra={"action": "DEVOLVER"})

    def _pending(self):
        """Finalizacao, devolucao e PID pendentes (CR-007 R-03; CR-008 R-08), ate rowcount 1 ou 0."""
        for tid in sorted(self.pending_returns):
            self._return_to_queue(tid, _Log(_log, {"agent": self.agent_id, "ticket": tid, "action": "DEVOLVER"}))
        for item in list(self.executions.values()):
            if item.pid_pending:
                self._register_pid(item)
            if item.finalize_pending and item.phase == _Item.FINALIZAR:
                self._finalize_execution(item)

    # ---------------------------------------------------- heartbeat

    def _heartbeat_cycle(self):
        conn = self._conn()
        ids = sorted(set(self.executions) | self.pending_returns)
        start = self.clock()  # CR-008, R-09: instante antes do primeiro UPDATE
        lost, sysdate = self.repo.heartbeat(conn, self.agent_id, self.hostname, self.pid, ids)
        self.last_hb_ok = start
        self._clock_jump(sysdate)
        if self.fenced:
            self._leave_fence()
        for tid in lost:
            item = self.executions.get(tid)
            if item is not None and item.phase == _Item.RODANDO:
                self._stop(item, "OWNERSHIP_LOST")
            elif item is not None:
                item.reason = "OWNERSHIP_LOST"
            self.pending_returns.discard(tid)

    # ---------------------------------------------------- orquestrador e claim

    def _orchestrator_cycle(self):
        conn = self._conn()
        if self.settings_state is not None:
            self._refresh_settings()
        agent = self.cfg.agent
        self._refresh_environments()
        critical = sss_config.critical_config(self.cfg)
        for code, other in self.repo.check_config(conn, self.agent_id, critical, agent.node_offline_timeout_s):
            self.log.error("CONFIG_DIVERGENTE: agente %s local=%s remoto=%s", code, critical, other,
                           extra={"action": "CONFIG"})
        self._node_offline()
        self._expansion()
        self._group_advance()
        self._claims()
        self._purge_expired_work_dirs()
        self._purge_expired_output_dirs()
        self._purge_expired_log_dirs()

    def _node_offline(self):
        """Deteccao de no offline (README §8.8; F8.4c): so com o proprio heartbeat em dia (menos de
        fence_timeout_s / 2), fora do modo cercado e fora da suspensao por salto de relogio, que tambem e
        conferido na propria transacao (CR-008, R-10)."""
        agent = self.cfg.agent
        now = self.clock()
        if self.fenced or self.last_hb_ok is None or now - self.last_hb_ok >= agent.fence_timeout_s / 2.0:
            return
        if self._node_offline_suspended_until is not None:
            if now < self._node_offline_suspended_until:
                return
            self._node_offline_suspended_until = None
        marked = self.repo.mark_node_offline(self._conn(), self.agent_id, agent.node_offline_timeout_s,
                                                 self._clock_jump)
        if marked:
            self.log.info("NODE_OFFLINE: ticket(s) %s marcado(s) (heartbeat de outro agente vencido ha mais de %d s)",
                          ", ".join(str(i) for i in marked), agent.node_offline_timeout_s,
                          extra={"action": "NODE_OFFLINE"})

    def _expansion(self):
        """Desdobro dos agendamentos (README §7.5; F8.4b): uma transacao por regra, com orcamento de tempo.
        Suspenso na parada (e, no F8.4c, em modo cercado)."""
        if self._stopping or self.fenced:
            return
        if self.expansion is None:
            self.expansion = schedule_expansion.Expansion(self.repo_schedules, self.repo, self.agent_id, self.cfg.agent,
                                              self.clock)
        stats = self.expansion.run(self._conn(), keep_going=self._can_continue)
        if stats["regras"]:
            self.log.info("desdobro: %(regras)d regra(s), %(tickets)d ticket(s), %(pausas)d pausa(s), "
                          "%(puladas)d com outro agente", stats, extra={"action": "DESDOBRO"})

    def _group_advance(self):
        """Avanco das execucoes de grupo (CR-042 G6, D-G2): uma transacao por execucao, com orcamento de tempo.
        Suspenso na parada e em modo cercado, como o desdobro; qualquer agente avanca qualquer execucao."""
        if self._stopping or self.fenced:
            return
        if self.group_advance is None:
            self.group_advance = group_advance.GroupAdvance(self.repo_group_runs, self.agent_id, self.cfg.agent,
                                                            self.clock)
        stats = self.group_advance.run(self._conn(), keep_going=self._can_continue)
        if stats["avancos"] or stats["encerradas"] or stats["erros"]:
            self.log.info("grupos: %(execucoes)d execucao(oes), %(avancos)d avanco(s), %(encerradas)d "
                          "encerrada(s), %(puladas)d com outro agente, %(erros)d erro(s)", stats,
                          extra={"action": group_advance.ACTION})

    def _can_continue(self):
        """Entre chamadas ao banco do desdobro e do claim: para se o fence venceu (e cerca) ou se ha parada."""
        self._check_fence()
        return not (self._stopping or self.fenced)

    def _claims(self):
        agent = self.cfg.agent
        slots = agent.max_parallel_jobs - len(self.executions)
        if slots <= 0 or not self.claimable_environments or not self._can_continue():
            return
        free = self.plat.free_space_mb(self.cfg.logging.log_dir)
        if free < agent.log_dir_min_free_mb:
            now = self.clock()
            if self._last_disk_warning is None or now - self._last_disk_warning >= DISK_WARNING_INTERVAL_S:
                self._last_disk_warning = now
                self.log.warning("DISCO_LOG: %d MB livres em log_dir (minimo %d): sem claim", free,
                                 agent.log_dir_min_free_mb, extra={"action": "CLAIM"})
            return
        if agent.output_dir:
            free_output = self.plat.free_space_mb(agent.output_dir)
            if free_output < agent.log_dir_min_free_mb:
                now = self.clock()
                if self._last_disk_warning is None or now - self._last_disk_warning >= DISK_WARNING_INTERVAL_S:
                    self._last_disk_warning = now
                    self.log.warning("DISCO_SAIDA: %d MB livres em output_dir (minimo %d): sem claim", free_output,
                                     agent.log_dir_min_free_mb, extra={"action": "CLAIM"})
                return
        start = self.clock()
        budget = agent.heartbeat_interval_s / 2.0
        conn = self._conn()
        # CR-026: o agente atende qualquer interpretador; a escolha e so pelo ambiente.
        for cand in self.repo.candidates(conn, self.claimable_environments, slots, agent.queue_aging_min):
            if len(self.executions) >= agent.max_parallel_jobs or self.clock() - start > budget \
                    or not self._can_continue():
                break
            ok, reason, started_at = self.repo.claim(conn, cand["id"], cand["script_id"], cand["environment"],
                                                     self.agent_id)
            if not ok:
                if reason == "LOCK":  # esperado e tratado: WARN com o codigo, sem stack trace (README §13, R-32)
                    self.log.warning("claim do ticket %s pulado: linha do script %s travada por outra sessao (%s, "
                                     "FOR UPDATE WAIT 5)", cand["id"], cand["script_id"], started_at,
                                     extra={"action": "CLAIM"})
                continue
            # CR-007, R-03: no mapa local logo depois do COMMIT do claim, antes de qualquer outra operacao.
            item = _Item(cand["id"], started_at, _Log(_log, {"agent": self.agent_id, "ticket": cand["id"],
                                                             "action": "SPAWN"}))
            self.executions[item.tid] = item
            self._start(item)

    # ---------------------------------------------------- pre-validacao e spawn

    def _start(self, item):
        """Pre-validacao (README §8.4 passo 1), releitura do cancelamento, spawn e registro do PID."""
        try:
            pre = self._prevalidate(item)
        except Exception as exc:  # noqa: BLE001
            return self._error_before_spawn(item, exc)
        if pre is None:
            return
        snap, argv, script_real, context = pre
        try:
            if self.repo.is_cancel_requested(self._conn(), item.tid):
                return self._finalize_without_spawn(item, ("CANCELLED", "CANCEL_USER", -1), None)
        except Exception as exc:  # noqa: BLE001
            return self._error_before_spawn(item, exc)
        self._spawn(item, snap, argv, script_real, context)

    def _prevalidate(self, item):
        """Devolve (snap, argv, script_real, contexto) ou None (ticket ja finalizado PRECHECK_FAILED).

        CR-011: o conteudo do arquivo nao e conferido (sem hash); o caminho pode ter link simbolico."""
        conn = self._conn()
        ticket = self.repo.get_ticket(conn, item.tid)
        item.ticket = ticket
        context = self.repo.execution_context(conn, ticket)
        script, environment = context["script"], context["environment"]
        notes = []
        try:
            snap, argv, script_real = params_compiler.validate_snapshot(ticket["submitted_params"],
                                                                       self._cfg_snapshot(), notes=notes)
        except params_compiler.SnapshotError as exc:
            code = exc.reason[len("PATH_GUARD_"):] if exc.reason.startswith("PATH_GUARD_") else exc.reason
            return self._refuse(item, code, notes)
        item.notes = notes
        # Snapshot v5/v6 guarda a chave logica anterior ao CR-026: compara pelo nome equivalente.
        if script is None or snap["path_file"] != script["path_file"] \
                or path_guard.registered_name(snap["interpreter"]) != script["interpreter"]:
            return self._refuse(item, "REGISTRATION_CHANGED")
        if script.get("active") != "Y":
            return self._refuse(item, "SCRIPT_INACTIVE")
        if not self.repo.active_homologated_script(conn, script["id"], ticket["environment"]):
            return self._refuse(item, "NOT_HOMOLOGATED")
        if environment is None or environment.get("active") != "Y":
            return self._refuse(item, "ENVIRONMENT_INACTIVE")
        ok, _reason = rbac.can_execute(context["ctx"], script, environment, context["homologations"])
        if not ok:
            return self._refuse(item, "NO_PERMISSION")
        for code in getattr(self, "_missing_upload_dirs", ()):
            item.log.warning(
                "diretorio de upload ativo ausente no disco na ultima sincronizacao; "
                "omitido de %s (code=%s)",
                env_builder.UPLOAD_DIRS_FILENAME,
                code,
                extra={"action": "PRECHECK"},
            )
            item.notes.append(
                u"aviso: diretorio de upload ausente no disco (omitido): %s" % code
            )
        return snap, argv, script_real, context

    def _effective_search_path(self, agent):
        parts = [p for p in os.environ.get("PATH", os.defpath).split(os.pathsep) if p]

        def _append(folder):
            if folder and os.path.isabs(folder):
                norm = os.path.normpath(folder)
                if norm not in parts:
                    parts.append(norm)

        if os.path.isdir("/usr/local/bin"):
            _append("/usr/local/bin")
        oracle_home = os.environ.get("ORACLE_HOME")
        if oracle_home:
            oracle_bin = os.path.join(str(oracle_home).strip(), "bin")
            if os.path.isdir(oracle_bin):
                _append(oracle_bin)
        extra_path = getattr(agent, "extra_path", None) or ""
        for entry in str(extra_path).split(":"):
            entry = entry.strip()
            if entry:
                _append(entry)
        py_dir = os.path.dirname(sys.executable or "")
        _append(py_dir)
        return os.pathsep.join(parts)

    def _cfg_snapshot(self):
        agent = self.cfg.agent
        effective_path = self._effective_search_path(agent)

        class _Cfg(object):
            sss_dirs = _sss_dirs(self.cfg)
            script_base_dir = getattr(agent, "script_base_dir", None)
            # CR-025/CR-026: os nomes (digitado e cadastro) sao buscados no PATH efetivo.
            search_path = effective_path
            python_isolated = bool(getattr(agent, "python_isolated", False))
        return _Cfg()

    def _refuse(self, item, code, notes=()):
        item.log.warning("pre-validacao recusada: %s", code, extra={"action": "PRECHECK"})
        # CR-027: as tentativas de interpretador puladas vem antes da recusa, cada uma na sua linha [SSS].
        lines = list(notes) + ["pre-validacao recusada: %s (agente %s)" % (code, self.agent_id)]
        self._finalize_without_spawn(item, _PRECHECK, "\n[SSS] ".join(lines))
        return None

    def _error_before_spawn(self, item, exc):
        """Erro de banco antes do spawn (CR-008, R-07): rede ou prazo devolvem; o resto e PRECHECK_FAILED."""
        if db_conn.is_network_error(exc) or db_conn.is_timeout(exc):
            item.log.warning("banco indisponivel antes do spawn: devolucao (%s)", exc.__class__.__name__,
                             extra={"action": "PRECHECK"})
            self.connection.notify_error(exc)
            self.executions.pop(item.tid, None)
            self.pending_returns.add(item.tid)
            if self.connection.get_connection() is not None:
                self._return_to_queue(item.tid, item.log)
            return None
        pfx, num = db_conn.classify_error(exc)
        if pfx:
            line = "DB_ERROR: %s-%05d" % (pfx, num)
        else:
            line = "pre-validacao recusada: %s (agente %s)" % (exc.__class__.__name__, self.agent_id)
        item.log.error("falha antes do spawn: %s", line, exc_info=not pfx, extra={"action": "PRECHECK"})
        self._finalize_without_spawn(item, _PRECHECK, line)
        return None

    def _finalize_without_spawn(self, item, result, sss_line):
        """Finaliza o ticket que nao chegou a iniciar (PRECHECK_FAILED ou CANCELLED), com a linha [SSS]."""
        conn = self._conn()
        if sss_line:
            self._linha_sss(conn, item.tid, sss_line, ticket=item.ticket)
        item.result = result
        item.phase = _Item.FINALIZAR
        self._finalize_execution_without_process(item)

    def _finalize_execution_without_process(self, item):
        try:
            wrote = self.repo.finalize(self._conn(), item.tid, self.agent_id, *item.result)
        except Exception as exc:  # noqa: BLE001 - finalizacao pendente
            item.finalize_pending = True
            item.log.warning("finalizacao pendente (%s)", exc.__class__.__name__, extra={"action": "FINALIZAR"})
            self.connection.notify_error(exc)
            return
        if not wrote:
            item.log.error("OWNERSHIP_LOST: o ticket ja nao e deste agente", extra={"action": "FINALIZAR"})
        else:
            item.log.info("ticket finalizado sem execucao: %s/%s", item.result[0], item.result[1],
                          extra={"action": "FINALIZAR"})
        self.executions.pop(item.tid, None)

    def _spawn(self, item, snap, argv, script_real, context):
        agent = self.cfg.agent
        ticket = item.ticket
        item.script_path = script_real
        item.interpreter_used = argv[0] if argv else None
        label = "SSS-%s-%s" % (self.agent_id, item.tid)
        try:
            work_dir_ticket = executor.prepare_directory(agent.work_dir, item.tid, startup_concluido=True)
            fd, path = executor.open_log(self.cfg.logging.log_dir, ticket["environment"], snap["script_name"],
                                             item.started_at, item.tid, snap.get("script_id"))
        except Exception as exc:  # noqa: BLE001 - CR-007 R-17: sem arquivo de log, registra e tenta [SSS] em disco
            item.log.error("falha antes do spawn: %s", exc, extra={"action": "SPAWN"})
            return self._finalize_without_spawn(item, _FINAL["SPAWN_ERROR"], "falha ao iniciar: %s (agente %s)" % (
                exc.__class__.__name__, self.agent_id))
        # CR-026/CR-027: as tentativas puladas (digitado, #!, troca python <-> python3) e o usado abrem o log.
        for note in getattr(item, "notes", None) or []:
            executor.sss_line(fd, note)
        executor.sss_line(fd, "interpretador usado: %s" % item.interpreter_used)
        timeout = context["script"].get("timeout_s") or agent.script_timeout_s
        output_spec = None
        output_folder = None
        output_base = agent.output_dir
        try:
            if output_base:
                # Fase 3: pasta de saida em disco compartilhado com as partes do log.
                out_env_base, relative = log_paths.output_dir(
                    output_base, ticket["environment"], snap["script_name"],
                    item.started_at, item.tid, snap.get("script_id"),
                )
                output_spec = (out_env_base, relative)
                output_folder = os.path.join(out_env_base, relative)
            ticket_env = dict(ticket, started_at=item.started_at)
            upload_dirs_file = self.upload_dirs_file or env_builder.upload_dirs_file_path(
                agent.work_dir
            )
            params_csv_file = self.params_csv_file or env_builder.params_csv_file_path(
                agent.work_dir
            )
            script_input_dir = None
            storage_cfg = getattr(self.cfg, "storage", None)
            input_base = (
                getattr(storage_cfg, "input_base_dir", None)
                if storage_cfg is not None else None
            )
            script_id = snap.get("script_id")
            if input_base and script_id is not None:
                try:
                    script_input_dir, _created = input_area.ensure_script_input_dir(
                        input_base, script_id
                    )
                except (OSError, input_area.InputAreaError) as exc:
                    item.log.warning(
                        "nao foi possivel preparar diretorio de entrada do script #%s: %s",
                        script_id, exc, extra={"action": "SPAWN"},
                    )
                    executor.sss_line(
                        fd,
                        "aviso: SSS_SCRIPT_INPUT_DIR indisponivel (%s)" % exc.__class__.__name__,
                    )
            env, context_vars = env_builder.build(
                self.cfg, self.secrets, ticket_env, context["environment"], script_real,
                work_dir_ticket, dict(os.environ), self.plat.NAME, snapshot=snap,
                schedule=context["schedule"], log_path=path,
                timeout_sec=timeout, hostname=self.hostname, version=sss_config.SSS_VERSION,
                output_dir=output_folder,
                upload_dirs_file=upload_dirs_file,
                params_csv_file=params_csv_file,
                script_input_dir=script_input_dir,
            )
            context_content = env_builder.format_context(context_vars)
            context_file = env.get(env_builder.CONTEXT_FILE_VAR)
        except Exception as exc:  # noqa: BLE001 - CR-007 R-17: SPAWN_ERROR
            ex = executor.failure_before_spawn(fd, item.tid, exc, label, work_dir_ticket)
            return self._after_start(item, ex)
        raw_umask = getattr(agent, "child_umask", None)
        child_umask = int(str(raw_umask), 8) if raw_umask else None
        ex = executor.start(
            item.tid, argv, fd, env, work_dir_ticket, dict(self.plat.DEFAULT_RLIMITS), label,
            output=output_spec,
            context_content=context_content, context_file=context_file,
            umask=child_umask,
        )
        if not ex.spawn_error and output_folder:
            item.output_base = output_base
            item.output_dir = output_folder
        item.timeout_s = timeout
        self._after_start(item, ex)

    def _after_start(self, item, ex):
        item.execution = ex
        item.start = self.clock()
        if ex.spawn_error and not ex.failed_after_spawn:
            item.reason = "SPAWN_ERROR"
            item.phase = _Item.FINALIZAR
            return
        if ex.failed_after_spawn:
            # CR-008, R-01: o grupo ja recebeu SIGTERM; acompanhado ate morrer, sem register_pid.
            item.reason = "SPAWN_ERROR"
            item.phase = _Item.ENCERRANDO
            return
        item.phase = _Item.RODANDO
        item.pid_pending = True
        self._register_pid(item)

    def _register_pid(self, item):
        ex = item.execution
        try:
            ok = self.repo.register_pid(self._conn(), item.tid, self.agent_id, ex.pid, ex.identity,
                                        script_path=item.script_path,
                                        interpreter_used=item.interpreter_used)
        except Exception as exc:  # noqa: BLE001 - PID pendente (CR-008, R-08)
            if not item.pid_warned:
                item.pid_warned = True
                item.log.warning("PID pendente (%s)", exc.__class__.__name__, extra={"action": "SPAWN"})
            self.connection.notify_error(exc)
            return
        item.pid_pending = False
        if not ok:
            self._stop(item, "OWNERSHIP_LOST")
        else:
            item.log.info("script iniciado (pid %s)", ex.pid, extra={"action": "SPAWN"})

    # ---------------------------------------------------- parada

    def stop_all(self, mode, registration_lost=False):
        """Fim da parada (README §8.11): TERMINATE nos grupos que restarem (todos, no TERMINATE; os que passaram
        de shutdown_grace_s, no DRAIN), finalizados SHUTDOWN; flush dos logs, PARADO com AGENT_STOP, remocao
        do .stop, recursos liberados e saida 0."""
        self.log.warning("encerramento %s: %d execucao(oes) local(is)", mode, len(self.executions),
                         extra={"action": "PARADA"})
        self._stopping = True
        self._terminating = True
        for item in list(self.executions.values()):
            self._stop(item, "SHUTDOWN")
        limit = self.clock() + self.cfg.agent.kill_grace_s + 5
        while (self.executions or self.stopping) and self.clock() < limit:
            self._iteration()
            if self.executions or self.stopping:
                self._wait(0.05)
        conn = self._conn() if self.connection.ensure() else None
        if conn is not None and not registration_lost:
            try:
                self.repo.stop_agent(conn, self.agent_id, self.hostname, self.pid, mode)
            except Exception as exc:  # noqa: BLE001 - a parada segue
                self.log.error("registro de parada falhou: %s", exc, extra={"action": "PARADA"})
        stop = os.path.join(self.cfg.agent.work_dir, "sss-%s.stop" % self.agent_id)
        if os.path.exists(stop):
            os.unlink(stop)
        self.release_resources()
        return 0



class _Item(object):
    """Um ticket no mapa local do agente (README §8.7)."""

    RESERVADO = "RESERVADO"
    RODANDO = "RODANDO"
    ENCERRANDO = "ENCERRANDO"
    FINALIZAR = "FINALIZAR"

    def __init__(self, tid, started_at, log):
        self.tid = tid
        self.started_at = started_at
        self.log = log
        self.phase = _Item.RESERVADO
        self.ticket = None
        self.execution = None
        self.reason = None
        self.result = None
        self.start = None
        self.timeout_s = None
        self.pid_pending = False
        self.pid_warned = False
        self.log_limit_warned = False  # CR-036 (D1): alerta do log local acima do limite, uma vez
        self.finalize_pending = False
        self.output_base = None  # Fase 3: diretorio base de saida do agente
        self.output_dir = None  # Fase 3: pasta do ticket no disco compartilhado
        self.script_path = None  # CR-023 (D6): caminho real executado, gravado junto com o PID
        self.interpreter_used = None  # CR-026: interpretador executado (argv[0]), gravado junto com o PID
        self.notes = []  # CR-026/CR-027: linhas [SSS] da pre-validacao (tentativas de interpretador puladas)
