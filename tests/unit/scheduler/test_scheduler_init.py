# -*- coding: utf-8 -*-
"""Testes da inicializacao do agente (F8.3b; README §8.12 passos 1-9; CR-007 R-01, R-11, R-17, R-23; CR-008 R-01,
R-02, R-26, E4).

Plataforma real em DEV (pastas temporarias, /bin/sh, trava de instancia e processos de verdade) e banco simulado
(conexao, repositorio da fila e do log em memoria). Cada falha de passo sai com o proprio codigo e CRITICAL.
"""
from tests.support import _testenv  # noqa: F401

import collections
import datetime
import os
import shutil
import signal
import subprocess
import sys
import stat
import tempfile
import threading
import time
import unittest
from unittest import mock

from sss.scheduler import executor
from sss.platform import os_platform
from sss.scheduler import scheduler_loop as sl
from sss.core import sql_ident
from sss.config import sss_config
from sss.persistence.oracle.scheduler_queue import DuplicateAgent

_Agent = collections.namedtuple("_Agent", (
    "agent_id", "work_dir", "heartbeat_interval_s", "fence_timeout_s", "node_offline_timeout_s", "kill_grace_s",
    "misfire_policy", "misfire_tolerance_s", "cron_horizon_days", "queue_aging_min", "child_locale",
    "output_dir"))
# CR-012: pasta de saida opcional desligada.
_Agent.__new__.__defaults__ = (None,)
_Cfg = collections.namedtuple("_Cfg", "agent logging app oracle secrets")
_NS = collections.namedtuple("_NS", "log_dir")
_App = collections.namedtuple("_App", "name")
_Oracle = collections.namedtuple("_Oracle", "dsn call_timeout_ms owner table_prefix")


class _Cursor(object):
    def __init__(self, conn):
        self.conn = conn
        self._linha = None

    def execute(self, sql, *a, **k):
        if "SYSDATE" in sql:
            self._linha = (datetime.datetime.now().replace(microsecond=0),)
        elif "schema_version" in sql:
            self._linha = (self.conn.version,)

    def fetchone(self):
        return self._linha

    def close(self):
        pass


class _Conn(object):
    def __init__(self):
        self.version = sql_ident.SCHEMA_VERSION
        self.commits = 0
        self.rollbacks = 0

    def cursor(self):
        return _Cursor(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class _Connection(object):
    def __init__(self, ok=True):
        self.ok = ok
        self.conn = _Conn()

    def ensure(self):
        return self.ok

    def get_connection(self):
        return self.conn


class _Repo(object):
    """Fila em memoria: registra as chamadas do startup check."""

    def __init__(self):
        self.running = []
        self.calls = []
        self.duplicated = False
        self.divergent = []
        # Etapa 2 (D5): vinculo do agente em tbsss_agent_envs, (ativos, inativos).
        self.environments = (["DEV"], [])
        self.environments_error = None
        # CR-040 C5: linhas de tbsss_settings (GLOBAL e o agente) e erro opcional da leitura.
        self.settings_rows = []
        self.settings_error = None
        self.credential_rows = None
        self.published = []
        self.registro = None

    def register_agent(self, conn, data, process_exists):
        self.registro = data
        if self.duplicated:
            raise DuplicateAgent("agent_id ativo em outro-host")
        return 42

    def check_config(self, conn, agent_id, critical, offline):
        return self.divergent

    def settings(self, conn, scopes):
        if self.settings_error is not None:
            raise self.settings_error
        return [r for r in self.settings_rows if r["scope"] in scopes]

    def agent_environments(self, conn, agent_code):
        if self.environments_error is not None:
            raise self.environments_error
        return self.environments

    def publish_environments(self, conn, agent_id, hostname, pid, environments):
        self.published.append(environments)

    def environment_credentials(self, conn, served):
        if self.credential_rows is not None:
            return self.credential_rows
        return dict((name, {"name": name, "connection": None, "environment_user": None,
                            "environment_password_enc": None}) for name in served)

    def agent_running_tickets(self, conn, agent_id):
        return list(self.running)

    def return_to_queue(self, conn, tid, agent_id):
        self.calls.append(("return_to_queue", tid))
        return "DEVOLVIDO"

    def finalize(self, conn, tid, agent_id, status, reason, rc):
        self.calls.append(("finalize", tid, status, reason, rc))
        return True

    def get_ticket(self, conn, tid):
        return {
            "id": tid,
            "environment": "DEV",
            "script_name": "script_orfao",
            "started_at": datetime.datetime(2026, 10, 20, 12, 0),
            "process_id": 1000 + int(tid),
        }


def _alive(pid):
    try:
        with open("/proc/%d/stat" % pid) as f:
            content = f.read()
    except OSError:
        return False
    return content[content.rindex(")") + 2:].split()[0] != "Z"


@unittest.skipIf(os.geteuid() == 0, "o agente nunca roda como root")
class _Base(unittest.TestCase):

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="sss_init_"))
        self.work = os.path.join(self.root, "work")
        self.logs = os.path.join(self.root, "logs")
        os.mkdir(self.work, 0o700)
        os.mkdir(self.logs, 0o750)
        self.repo = _Repo()
        self.connection = _Connection()
        self.popens = []
        self.agents = []

    def tearDown(self):
        for ag in self.agents:
            ag.release_resources()
        for p in self.popens:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except OSError:
                pass
            p.wait()
        for current, dirs, _arqs in os.walk(self.root):
            for d in dirs:
                os.chmod(os.path.join(current, d), 0o700)
        shutil.rmtree(self.root, ignore_errors=True)

    def cfg(self, **agent):
        base = dict(agent_id="agente_t", work_dir=self.work,
                    heartbeat_interval_s=10, fence_timeout_s=40, node_offline_timeout_s=120, kill_grace_s=1,
                    misfire_policy="RUN_ONCE", misfire_tolerance_s=300, cron_horizon_days=366,
                    queue_aging_min=30, child_locale="C.UTF-8")
        log_dir = agent.pop("log_dir", self.logs)
        base.update(agent)
        return _Cfg(_Agent(**base), _NS(log_dir), _App(base["agent_id"]),
                    _Oracle("db:1521/x", 30000, "OWN_X", "pfx_"), None)

    def agent(self, cfg=None, plat=None, **kw):
        ag = sl.Agent(cfg=cfg or self.cfg(), secrets=kw.pop("secrets", object()), plat=plat,
                       connection=kw.pop("connection", self.connection),
                       repo=self.repo, hostname="host-t", pid=os.getpid(), **kw)
        self.agents.append(ag)
        return ag

    def failure(self, code, ag=None):
        ag = ag or self.agent()
        with self.assertLogs("sss_scheduler", "CRITICAL") as logs, self.assertRaises(sl.StartupFailure) as ctx:
            ag.initialize()
        self.assertEqual(ctx.exception.code, code)
        self.assertEqual(ctx.exception.code, code, "codigo de saida do processo")
        return logs.output


class _Plat(object):
    """A plataforma real com funcoes trocadas por teste."""

    def __init__(self, **overrides):
        self._overrides = overrides

    def __getattr__(self, name):
        return self._overrides[name] if name in self._overrides else getattr(os_platform, name)


class TestSteps(_Base):

    def test_subida_completa_em_dev(self):
        with self.assertLogs("sss_scheduler", "INFO") as logs:
            ag = self.agent().initialize()
        self.assertEqual(ag.agent_db_id, 42)
        self.assertEqual(ag.claimable_environments, ["DEV"])
        self.assertEqual(ag.served_environments, ["DEV"])
        self.assertIsNotNone(ag.last_hb_ok)
        text = "\n".join(logs.output)
        self.assertIn("fence_timeout_s=40 node_offline_timeout_s=120", text)
        self.assertNotIn("SEM_EXIGENCIA_HASH", text, "CR-011: sem hash")
        r = self.repo.registro
        self.assertEqual((r["code"], r["hostname"], r["version"], r["platform"]),
                         ("agente_t", "host-t", sss_config.SSS_VERSION, os_platform.NAME))
        self.assertNotIn("interpreters", r, "CR-026: o agente nao publica lista de interpretadores")
        self.assertEqual(r["critical_config"], "call=30")
        self.assertTrue(os.path.exists(os.path.join(self.work, "sss-agente_t.lock")))

    def test_fase2_prefixo_invalido_recusado_no_boot(self):
        self.failure(sl.EXIT_CONFIG, self.agent(cfg=self.cfg(agent_id="srv-t")))
        self.failure(sl.EXIT_CONFIG, self.agent(cfg=self.cfg(agent_id="web0001")))

    def test_root_recusado(self):
        self.failure(sl.EXIT_USER, self.agent(plat=_Plat(is_privileged_user=lambda: True)))

    def test_codificacao_e_locale(self):
        with mock.patch.object(sss_config.sys, "getfilesystemencoding", return_value="ascii"):
            self.failure(sl.EXIT_CONFIG)
        # Sem nenhum locale UTF-8 no servidor: recusa.
        self.failure(sl.EXIT_CONFIG, self.agent(plat=_Plat(pick_child_locale=lambda name: None)))

    def test_interpretadores_do_cadastro_no_log(self):
        # python que e Python 2 (ex.: CentOS 6): WARNING; python3 so no log.
        found = [("python", "/usr/bin/python", "2.6.6"), ("python3", "/opt/py/bin/python3", "3.8.5")]
        ag = self.agent(plat=_Plat(interpreter_versions=lambda: found))
        with self.assertLogs("sss_scheduler", "INFO") as logs:
            ag.initialize()
        text = "\n".join(logs.output)
        self.assertIn("python -> /usr/bin/python (2.6.6); python3 -> /opt/py/bin/python3 (3.8.5)", text)
        self.assertIn('WARNING:sss_scheduler:o interpretador "python" do cadastro e o Python 2.6.6', text)
        ag.release_resources()
        ag3 = self.agent(plat=_Plat(interpreter_versions=lambda: [("python", "/usr/bin/python", "3.12.1"),
                                                                     ("python3", None, None)]))
        with self.assertLogs("sss_scheduler", "INFO") as logs:
            ag3.initialize()
        text = "\n".join(logs.output)
        self.assertIn("python3 -> nao encontrado", text)
        self.assertNotIn("cadastre scripts", text)

    def test_locale_substituto(self):
        # Servidor sem C.UTF-8 (ex.: CentOS 6): os scripts usam o substituto, com WARNING.
        ag = self.agent(plat=_Plat(pick_child_locale=lambda name: "en_US.utf8"))
        with self.assertLogs("sss_scheduler", "WARNING") as logs:
            ag.initialize()
        self.assertIn("child_locale C.UTF-8 nao consta em locale -a: os scripts usam en_US.utf8",
                      "\n".join(logs.output))
        self.assertEqual(ag.cfg.agent.child_locale, "en_US.utf8")

    def test_diretorios(self):
        # CR-026: sem [agent] interpreters, nao ha executavel a conferir na subida.
        self.failure(sl.EXIT_DIRECTORIES, self.agent(cfg=self.cfg(log_dir="/usr/local/sss-logs")))
        # CR-032 (D12): a pasta que falta e criada na subida, com o modo certo.
        created = os.path.join(self.root, "nao_work_dir")
        agent_created = self.agent(cfg=self.cfg(work_dir=created))
        agent_created.initialize()
        agent_created.release_resources()
        self.assertEqual(stat.S_IMODE(os.stat(created).st_mode), 0o700)
        blocked = os.path.join(self.root, "arquivo")
        open(blocked, "w").close()
        self.failure(sl.EXIT_DIRECTORIES, self.agent(cfg=self.cfg(work_dir=blocked)))

    def test_cr032_pastas_no_plural_renomeadas_na_subida(self):
        """CR-032 (032e, D21) + Fase 3: var/<nome>/work vira works por rename;
        pasta escrita fora de var/<nome>/ fica."""
        var = os.path.join(self.root, "var")
        base = os.path.join(var, "agente_t")
        os.makedirs(os.path.join(base, "work"), 0o700)
        with open(os.path.join(base, "work", "lote.txt"), "w") as f:
            f.write("dados")
        other = os.path.join(self.root, "fora", "work")
        os.makedirs(other)
        cfg = self.cfg(work_dir=os.path.join(base, "works"))
        with mock.patch.object(sss_config, "VAR_DIR", var), self.assertLogs("sss_scheduler", "INFO") as logs:
            agent = self.agent(cfg=cfg)
            agent.initialize()
            agent.release_resources()
        self.assertFalse(os.path.exists(os.path.join(base, "work")))
        self.assertTrue(os.path.isdir(os.path.join(base, "works")))
        with open(os.path.join(base, "works", "lote.txt")) as f:
            self.assertEqual(f.read(), "dados", "o conteudo vai junto")
        self.assertTrue(os.path.isdir(other), "pasta fora de var/<nome>/ nao e tocada")
        renamed = [line for line in logs.output if "pasta renomeada" in line]
        self.assertEqual(len(renamed), 1, renamed)

    def test_pasta_de_saida_na_subida(self):
        # CR-012 (README §8.12 passo 4): output_dir fora das pastas do sistema e existente.
        self.failure(sl.EXIT_DIRECTORIES, self.agent(cfg=self.cfg(output_dir="/usr/local/sss-output")))
        # CR-032 (D12): a pasta que falta e criada na subida, com o modo certo.
        created = os.path.join(self.root, "nao_output_dir")
        agent_created = self.agent(cfg=self.cfg(output_dir=created))
        agent_created.initialize()
        agent_created.release_resources()
        self.assertEqual(stat.S_IMODE(os.stat(created).st_mode), 0o755)
        output = os.path.join(self.root, "saida")
        os.mkdir(output, 0o755)
        self.agent(cfg=self.cfg(output_dir=output)).initialize()

    def test_instancia_unica_e_stop_antigo(self):
        stop = os.path.join(self.work, "sss-agente_t.stop")
        open(stop, "w").close()
        with self.assertLogs("sss_scheduler", "WARNING") as logs:
            self.agent().initialize()
        self.assertFalse(os.path.exists(stop))
        self.assertTrue(any(".stop antigo" in x for x in logs.output))
        code = ("import sys\nsys.path.insert(0, %r)\nfrom sss.platform import os_platform\n"
                  "try:\n    os_platform.lock_instance(%r)\nexcept os_platform.InstanceAlreadyRunning:\n"
                  "    sys.exit(7)\n" % (os.path.join(_testenv.APP_DIR, "src"),
                                        os.path.join(self.work, "sss-agente_t.lock")))
        self.assertEqual(subprocess.call([sys.executable, "-c", code]), 7, "segunda instancia recusada")

    def test_segunda_instancia_no_mesmo_processo(self):
        self.agent().initialize()
        self.failure(sl.EXIT_INSTANCE)

    def test_banco(self):
        self.failure(sl.EXIT_DATABASE, self.agent(connection=_Connection(ok=False)))
        connection = _Connection()
        connection.conn.version = sql_ident.SCHEMA_VERSION + 1
        with mock.patch.object(sl.db_conn, "_log_critical"):
            self.failure(sl.EXIT_DATABASE, self.agent(connection=connection))

    def test_registro(self):
        self.repo.duplicated = True
        self.failure(sl.EXIT_REGISTRATION)
        self.repo.duplicated = False
        self.repo.divergent = [("srv-02", "hb=20;fence=40")]
        output = self.failure(sl.EXIT_REGISTRATION)
        self.assertTrue(any("srv-02" in x and "hb=20" in x for x in output), "as duas configuracoes no log")

    def test_ambientes(self):
        # Etapa 2 (D5): a lista vem do vinculo; falha de leitura e fatal na subida (17).
        self.repo.environments_error = RuntimeError("ORA-03113")
        self.failure(sl.EXIT_ENVIRONMENTS)
        self.assertIsNone(self.repo.registro, "recusa antes do registro")
        self.repo.environments_error = None
        self.repo.environments = ([], ["DEV"])
        with self.assertLogs("sss_scheduler", "WARNING") as logs:
            ag = self.agent().initialize()
        self.assertEqual(ag.claimable_environments, [])
        self.assertEqual(ag.served_environments, ["DEV"])
        self.assertEqual(self.repo.registro["environments"], "DEV", "publica o vinculo, inativo inclusive")
        self.assertTrue(any("DEV inativo" in x for x in logs.output))

    def test_sem_vinculo_sobe_ocioso_com_warn(self):
        # Etapa 2 (D7): sem vinculo, sobe ocioso, publica a lista vazia e nao recusa.
        self.repo.environments = ([], [])
        with self.assertLogs("sss_scheduler", "WARNING") as logs:
            ag = self.agent().initialize()
        self.assertEqual((ag.served_environments, ag.claimable_environments), ([], []))
        self.assertEqual(self.repo.registro["environments"], "")
        self.assertTrue(any("sem ambiente vinculado" in x and "Agentes por Ambiente" in x
                            for x in logs.output))

    def test_varios_ambientes_vinculados_publicados_em_ordem(self):
        self.repo.environments = (["CLONE2", "CLONE1"], ["CLONE7"])
        ag = self.agent().initialize()
        self.assertEqual(ag.claimable_environments, ["CLONE1", "CLONE2"])
        self.assertEqual(self.repo.registro["environments"], "CLONE1,CLONE2,CLONE7")

    def test_lista_publicada_limitada_a_coluna(self):
        names = ["AMBIENTE_%04d_XXXXXXXXXXXXXXXX" % i for i in range(40)]
        self.repo.environments = (names, [])
        with self.assertLogs("sss_scheduler", "WARNING") as logs:
            ag = self.agent().initialize()
        published = self.repo.registro["environments"]
        self.assertLessEqual(len(published), sl.AGENT_ENVIRONMENTS_MAX)
        self.assertTrue(published.startswith(names[0] + ","))
        self.assertEqual(published.split(","), names[:len(published.split(","))])
        self.assertEqual(ag.claimable_environments, names, "o limite e so da coluna publicada")
        self.assertTrue(any("acima de 1000 caracteres" in x for x in logs.output))

    def test_preflight_aceita_credencial_do_banco_sem_fallback_legado(self):
        self.repo.credential_rows = {"DEV": {
            "name": "DEV", "connection": "db:1521/svc", "environment_user": "db_user",
            "environment_password_enc": "enc1:" + "A" * 60,
        }}
        secrets_value = sss_config.Secrets(None, None, {}, crypto_master_key="k" * 32)
        self.agent(secrets=secrets_value).initialize()
        self.assertIsNotNone(self.repo.registro)

    def test_chave_mestra_padrao_avisa_na_subida_sem_expor_a_chave(self):
        """Decisao de 17/12/2026 (README §4.1): sem chave informada, sobe com WARN e decifra com a padrao."""
        default = sss_config.DEFAULT_CRYPTO_MASTER_KEY
        self.repo.credential_rows = {"DEV": {
            "name": "DEV", "connection": "db:1521/svc", "environment_user": "db_user",
            "environment_password_enc": "enc1:" + "A" * 60,
        }}
        secrets_value = sss_config.Secrets(None, None, {}, crypto_master_key=default,
                                           crypto_master_key_is_default=True)
        with self.assertLogs("sss_scheduler", "WARNING") as logs:
            self.agent(secrets=secrets_value).initialize()
        self.assertIsNotNone(self.repo.registro)
        self.assertTrue(any(sss_config.MSG_DEFAULT_CRYPTO_MASTER_KEY in line for line in logs.output))
        self.assertFalse(any(default in line for line in logs.output))

    def test_chave_mestra_informada_nao_avisa(self):
        secrets_value = sss_config.Secrets(None, None, {}, crypto_master_key="k" * 32)
        with self.assertLogs("sss_scheduler", "INFO") as logs:
            self.agent(secrets=secrets_value).initialize()
        self.assertFalse(any(sss_config.MSG_DEFAULT_CRYPTO_MASTER_KEY in line for line in logs.output))

    def test_preflight_recusa_dsn_sem_credencial_antes_do_registro(self):
        self.repo.credential_rows = {"DEV": {
            "name": "DEV", "connection": "db:1521/svc", "environment_user": None,
            "environment_password_enc": None,
        }}
        secrets_value = sss_config.Secrets(None, None, {})
        self.failure(sl.EXIT_SECRETS, self.agent(secrets=secrets_value))
        self.assertIsNone(self.repo.registro)

    def test_preflight_recusa_token_sem_chave_mestra(self):
        self.repo.credential_rows = {"DEV": {
            "name": "DEV", "connection": "db:1521/svc", "environment_user": "db_user",
            "environment_password_enc": "enc1:" + "A" * 60,
        }}
        secrets_value = sss_config.Secrets(None, None, {})
        self.failure(sl.EXIT_SECRETS, self.agent(secrets=secrets_value))
        self.assertIsNone(self.repo.registro)

    def test_preflight_recusa_credencial_incompleta(self):
        self.repo.credential_rows = {"DEV": {
            "name": "DEV", "connection": "db:1521/svc", "environment_user": "db_user",
            "environment_password_enc": None,
        }}
        secrets_value = sss_config.Secrets(None, None, {"DEV": object()})
        self.failure(sl.EXIT_ENVIRONMENTS, self.agent(secrets=secrets_value))
        self.assertIsNone(self.repo.registro)

    def test_thread_unica(self):
        stop = threading.Event()
        t = threading.Thread(target=stop.wait, name="thread-intrusa")
        t.start()
        try:
            output = self.failure(sl.EXIT_THREADS)
        finally:
            stop.set()
            t.join()
        self.assertTrue(any("thread-intrusa" in x for x in output))


class TestSettings(_Base):
    """CR-040 C5: configuracoes do banco na subida (passo 6) e a cada ciclo do orquestrador."""

    def _row(self, scope, key, value):
        return {"scope": scope, "setting_key": key, "setting_value": value}

    def test_valor_do_banco_em_vigor_e_log_da_subida(self):
        self.repo.settings_rows = [self._row("GLOBAL", "misfire_policy", "SKIP"),
                                   self._row("agente_outro", "misfire_policy", "X")]
        with self.assertLogs("sss_scheduler", "INFO") as logs:
            ag = self.agent().initialize()
        self.assertEqual(ag.cfg.agent.misfire_policy, "SKIP")
        self.assertTrue(any("1 valor(es) cadastrado(s) (GLOBAL misfire_policy)" in x for x in logs.output))

    def test_valor_invalido_recusa_com_11_antes_do_registro(self):
        self.repo.settings_rows = [self._row("agente_t", "child_umask", "0020")]
        output = self.failure(sl.EXIT_CONFIG)
        self.assertTrue(any("child_umask" in x and "Administracao > Configuracoes" in x for x in output))
        self.assertIsNone(self.repo.registro, "recusa antes do registro")

    def test_tabela_ausente_recusa_com_15(self):
        self.repo.settings_error = RuntimeError("ORA-00942: table or view does not exist")
        output = self.failure(sl.EXIT_DATABASE)
        self.assertTrue(any("tbsss_settings ausente" in x and "README §11.1" in x for x in output))
        self.repo.settings_error = RuntimeError("ORA-03113: end-of-file on communication channel")
        output = self.failure(sl.EXIT_DATABASE)
        self.assertTrue(any("leitura das configuracoes" in x for x in output))

    def test_chave_fora_do_catalogo_so_avisa(self):
        self.repo.settings_rows = [self._row("agente_t", "log_level", "DEBUG"),
                                   self._row("GLOBAL", "chave_antiga", "1")]
        with self.assertLogs("sss_scheduler", "WARNING") as logs:
            ag = self.agent().initialize()
        self.assertEqual(ag.agent_db_id, 42)
        text = "\n".join(logs.output)
        self.assertIn("log_level fora do catalogo do escopo agente_t", text)
        self.assertIn("chave_antiga fora do catalogo do escopo GLOBAL", text)

    def test_releitura_sem_reiniciar(self):
        ag = self.agent().initialize()
        ag.expansion = mock.Mock()
        self.repo.settings_rows = [self._row("GLOBAL", "misfire_policy", "SKIP")]
        with self.assertLogs("sss_scheduler", "INFO") as logs:
            ag._refresh_settings()
        self.assertEqual(ag.cfg.agent.misfire_policy, "SKIP")
        self.assertIs(ag.expansion.cfg, ag.cfg.agent, "o desdobro usa a politica nova")
        self.assertTrue(any("configuracao em vigor: misfire_policy: RUN_ONCE -> SKIP" in x
                            for x in logs.output))
        # Valor invalido gravado por fora da tela: mantem o ultimo valido, com um aviso so.
        self.repo.settings_rows = [self._row("GLOBAL", "misfire_policy", "NUNCA")]
        with self.assertLogs("sss_scheduler", "WARNING") as logs:
            ag._refresh_settings()
            ag._refresh_settings()
        self.assertEqual(ag.cfg.agent.misfire_policy, "SKIP")
        self.assertEqual(len([x for x in logs.output if "misfire_policy" in x]), 1)
        # Banco fora: valem os ultimos valores; um aviso e, na volta, um INFO.
        self.repo.settings_error = RuntimeError("ORA-03113")
        with self.assertLogs("sss_scheduler", "WARNING") as logs:
            ag._refresh_settings()
            ag._refresh_settings()
        self.assertEqual(len(logs.output), 1)
        self.assertEqual(ag.cfg.agent.misfire_policy, "SKIP")
        self.repo.settings_error = None
        self.repo.settings_rows = []
        with self.assertLogs("sss_scheduler", "INFO") as logs:
            ag._refresh_settings()
        self.assertEqual(ag.cfg.agent.misfire_policy, "RUN_ONCE")
        self.assertTrue(any("releitura das configuracoes voltou" in x for x in logs.output))

    def test_ciclo_do_orquestrador_rele(self):
        ag = self.agent().initialize()
        self.repo.settings_rows = [self._row("GLOBAL", "misfire_policy", "SKIP")]
        with mock.patch.object(ag, "_refresh_environments"), mock.patch.object(ag, "_node_offline"), \
                mock.patch.object(ag, "_expansion"), mock.patch.object(ag, "_group_advance"), \
                mock.patch.object(ag, "_claims"), \
                mock.patch.object(ag, "_purge_expired_work_dirs"), \
                mock.patch.object(ag, "_purge_expired_output_dirs"), \
                mock.patch.object(ag, "_purge_expired_log_dirs"):
            ag._orchestrator_cycle()
        self.assertEqual(ag.cfg.agent.misfire_policy, "SKIP")


class TestGroupAdvanceInCycle(_Base):
    """CR-042 G6 (§6): o avanço dos grupos roda depois do desdobro e antes do claim, suspenso na
    parada e em modo cercado, com o repositório interno criado na subida."""

    def test_ordem_no_ciclo(self):
        ag = self.agent().initialize()
        self.assertEqual(type(ag.repo_group_runs).__name__, "RepoSchedulerGroupRuns")
        calls = mock.Mock()
        with mock.patch.object(ag, "_refresh_environments"), \
                mock.patch.object(ag, "_node_offline"), \
                mock.patch.object(ag, "_expansion", calls.expansion), \
                mock.patch.object(ag, "_group_advance", calls.group_advance), \
                mock.patch.object(ag, "_claims", calls.claims), \
                mock.patch.object(ag, "_purge_expired_work_dirs"), \
                mock.patch.object(ag, "_purge_expired_output_dirs"), \
                mock.patch.object(ag, "_purge_expired_log_dirs"):
            ag._orchestrator_cycle()
        self.assertEqual([c[0] for c in calls.mock_calls], ["expansion", "group_advance", "claims"])

    def test_suspenso_na_parada_e_cercado_e_contadores_no_log(self):
        repo = mock.Mock()
        repo.due_runs.return_value = []
        ag = self.agent(repo_group_runs=repo).initialize()
        self.assertIs(ag.repo_group_runs, repo)
        for attr in ("_stopping", "fenced"):
            setattr(ag, attr, True)
            ag._group_advance()
            setattr(ag, attr, False)
        self.assertIsNone(ag.group_advance, "nada criado nem lido na parada ou cercado")
        repo.due_runs.assert_not_called()
        ag.cfg = ag.cfg._replace(agent=collections.namedtuple(
            "_AgentBatch", ag.cfg.agent._fields + ("schedule_batch_size",))(*ag.cfg.agent, 50))
        ag._group_advance()
        repo.due_runs.assert_called_once()
        self.assertEqual(repo.due_runs.call_args[0][1:], (50, 0))
        self.assertIs(ag.group_advance.cfg, ag.cfg.agent)
        stats = {"execucoes": 2, "avancos": 1, "encerradas": 1, "puladas": 0, "erros": 0}
        with mock.patch.object(ag.group_advance, "run", return_value=stats), \
                self.assertLogs("sss_scheduler", "INFO") as logs:
            ag._group_advance()
        self.assertTrue(any("grupos: 2 execucao(oes), 1 avanco(s), 1 encerrada(s)" in x
                            for x in logs.output))


class TestStartupCheck(_Base):

    def _dir(self, tid, **states):
        dir_value = executor.prepare_directory(self.work, tid)
        for name, data in states.items():
            os_platform.write_state(os.path.join(dir_value, "." + name), data)
        return dir_value

    def _group(self, command="sleep 300 & sleep 300"):
        p = subprocess.Popen(["/bin/sh", "-c", command], start_new_session=True)
        self.popens.append(p)
        time.sleep(0.2)
        return p

    def _start_agent(self, **kw):
        with self.assertLogs("sss_scheduler", "INFO") as logs:
            ag = self.agent(**kw).initialize()
        return ag, "\n".join(logs.output)

    def test_grupo_vivo_e_encerrado_e_ticket_orfao(self):
        p = self._group()
        dir_value = self._dir(5, sss_proc={"ticket_id": 5, "pid": p.pid, "pgid": p.pid, "exec_user": None,
                                         "process_start": os_platform.process_identity(p.pid)})
        self.repo.running = [{"id": 5, "process_id": p.pid, "process_start": None, "cancel_requested": "N"}]
        ag, _logs = self._start_agent()
        self.assertIn(("finalize", 5, "FAILED", "ORPHAN_PROCESS", -2), self.repo.calls)
        found = []
        for root, _dirs, files in os.walk(self.logs):
            for fname in files:
                if fname.startswith("ticket_5_") and fname.endswith(".log"):
                    found.append(os.path.join(root, fname))
        self.assertEqual(len(found), 1, found)
        with open(found[0], "r", encoding="utf-8") as fh:
            self.assertTrue(fh.read().startswith("[SSS] ORPHAN_PROCESS: "))
        self.assertIn(5, ag.stopping, "o laco termina o encerramento e so entao limpa")
        self.assertTrue(os.path.isdir(dir_value))
        ex = ag.stopping[5]
        limit = time.monotonic() + 5
        while not executor.advance_stop(ex, time.monotonic() + 10) and time.monotonic() < limit:
            time.sleep(0.05)
        self.assertEqual(p.wait(5), -signal.SIGTERM)

    def test_ticket_ja_finalizado_por_outro_no_com_filho_vivo(self):
        # NODE_OFFLINE no banco com o filho vivo: o disco manda; o grupo e encerrado e nada e finalizado.
        p = self._group()
        self._dir(6, sss_proc={"ticket_id": 6, "pid": p.pid, "pgid": p.pid, "exec_user": None,
                                 "process_start": os_platform.process_identity(p.pid)})
        ag, _logs = self._start_agent()
        self.assertEqual(self.repo.calls, [])
        self.assertIn(6, ag.stopping)
        self.assertEqual(ag.stopping[6].phase, executor.PHASE_TERM)

    def test_pid_reciclado_nao_recebe_sinal(self):
        p = self._group("sleep 300")
        dir_value = self._dir(7, sss_proc={"ticket_id": 7, "pid": p.pid, "pgid": p.pid, "exec_user": None,
                                         "process_start": os_platform.process_identity(p.pid) + 1})
        self.repo.running = [{"id": 7, "process_id": p.pid, "process_start": None, "cancel_requested": "N"}]
        ag, _logs = self._start_agent()
        self.assertTrue(_alive(p.pid), "PID reciclado: o processo de agora nao e o do ticket")
        self.assertIn(("finalize", 7, "FAILED", "ORPHAN_PROCESS", -2), self.repo.calls)
        self.assertTrue(os.path.isdir(dir_value), "Fase 2: pasta preservada para retencao")

    def test_resultado_local_prevalece(self):
        dir_value = self._dir(8, sss_proc={"ticket_id": 8, "pid": 2 ** 31 - 2, "pgid": 2 ** 31 - 2,
                                         "exec_user": None, "process_start": 1},
                            sss_result={"ticket_id": 8, "status": "SUCCESS", "status_reason": "EXIT_OK",
                                        "return_code": 0})
        self.repo.running = [{"id": 8, "process_id": 1, "process_start": 1, "cancel_requested": "N"}]
        self._start_agent()
        self.assertIn(("finalize", 8, "SUCCESS", "EXIT_OK", 0), self.repo.calls)
        self.assertTrue(os.path.isdir(dir_value), "Fase 2: pasta preservada para retencao")

    def test_sem_identidade_preserva_a_pasta(self):
        p = self._group("sleep 300")
        dir_value = self._dir(9, sss_proc={"ticket_id": 9, "pid": p.pid, "pgid": p.pid, "exec_user": None,
                                         "process_start": None})
        self.repo.running = [{"id": 9, "process_id": p.pid, "process_start": None, "cancel_requested": "N"}]
        plat = _Plat(reopen_group=lambda state: os_platform.Process(p.pid, None, no_identity=True))
        ag, logs = self._start_agent(plat=plat)
        self.assertIn("ORFAO_SEM_IDENTIDADE", logs)
        self.assertTrue(_alive(p.pid), "sem identidade nunca recebe sinal")
        self.assertIn(9, ag.preserved)
        self.assertTrue(os.path.isdir(dir_value), "CR-008, R-26: o unico rastro do processo fica")
        self.assertIn(("finalize", 9, "FAILED", "ORPHAN_PROCESS", -2), self.repo.calls)

    def test_talvez_iniciado_nunca_volta_a_fila(self):
        dir_value = self._dir(10, sss_spawn={"ticket_id": 10, "exec_user": None})
        grandchild = subprocess.Popen(["sleep", "300"], cwd=os.path.join(dir_value, "tmp"), start_new_session=True)
        self.popens.append(grandchild)
        self.repo.running = [{"id": 10, "process_id": None, "process_start": None, "cancel_requested": "N"}]
        _ag, logs = self._start_agent()
        self.assertIn("TALVEZ_INICIADO", logs)
        self.assertNotIn(("return_to_queue", 10), self.repo.calls)
        self.assertIn(("finalize", 10, "FAILED", "ORPHAN_PROCESS", -2), self.repo.calls)
        self.assertEqual(grandchild.wait(5), -signal.SIGTERM, "encerrado pelo diretorio atual na pasta do ticket")
        self.assertTrue(os.path.isdir(dir_value), "Fase 2: pasta preservada para retencao")

    def test_talvez_iniciado_nao_suportado_preserva(self):
        dir_value = self._dir(11, sss_spawn={"ticket_id": 11, "exec_user": None})
        self.repo.running = [{"id": 11, "process_id": None, "process_start": None, "cancel_requested": "N"}]
        ag, logs = self._start_agent(plat=_Plat(stop_ticket=lambda *a: "UNSUPPORTED"))
        self.assertIn("sem meio de encerrar", logs)
        self.assertIn(11, ag.preserved)
        self.assertTrue(os.path.isdir(dir_value))
        self.assertIn(("finalize", 11, "FAILED", "ORPHAN_PROCESS", -2), self.repo.calls)

    def test_running_sem_pasta(self):
        self.repo.running = [{"id": 12, "process_id": None, "process_start": None, "cancel_requested": "N"},
                             {"id": 13, "process_id": 999, "process_start": 1, "cancel_requested": "N"}]
        self._start_agent()
        self.assertIn(("return_to_queue", 12), self.repo.calls)
        self.assertIn(("finalize", 13, "FAILED", "ORPHAN_PROCESS", -2), self.repo.calls)

    def test_pasta_sem_estado_preservada_e_link_ignorado(self):
        dir_value = self._dir(14)
        outside = os.path.join(self.root, "fora")
        os.mkdir(outside)
        os.symlink(outside, os.path.join(self.work, "ticket_15"))
        self._start_agent()
        self.assertTrue(os.path.isdir(dir_value), "Fase 2: pasta preservada para retencao")
        self.assertTrue(os.path.isdir(outside), "link simbolico nunca seguido")
        self.assertEqual(self.repo.calls, [])

    def test_falha_de_banco_no_startup_check(self):
        def _erro(*a):
            raise RuntimeError("ORA-03113: end-of-file on communication channel")
        self.repo.agent_running_tickets = _erro
        self.failure(sl.EXIT_STARTUP)


class TestSource(unittest.TestCase):

    def test_sem_primitivas_de_so_nem_gluon(self):
        with open(sl.__file__, encoding="utf-8") as f:
            source = f.read()
        for forbidden in ("os.killpg", "os.kill(", "time.sleep", "subprocess", "sys.platform", "gluon", "/proc/"):
            self.assertFalse(forbidden in source, forbidden)


if __name__ == "__main__":
    unittest.main()
