# -*- coding: utf-8 -*-
"""Testes do laco do agente (F8.3c; README §5.6, §8.1-§8.7, §8.10, §8.11; CR-007 R-02 a R-04, R-24, R-28;
CR-008 R-01, R-02, R-07, R-08, R-09, R-11, R-25, E4; Fase 4: logs 100% em disco).

Plataforma, executor e env_builder reais em DEV (scripts /bin/sh numa arvore temporaria travada);
banco em memoria com o contrato do RepoSchedulerQueue e falhas injetaveis por metodo. A
unica espera e a do harness (Event.wait), injetada no laco: o dublê de time.sleep falha se o laco o chamar.
"""
from tests.support import _testenv  # noqa: F401
from tests.support import settings_rows

import collections
import datetime
import json
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import unittest
from unittest import mock

from sss.scheduler import executor
from sss.core import masking
from sss.config import log_paths
from sss.platform import path_guard
from sss.platform import os_platform
from sss.core import rbac
from sss.scheduler import scheduler_loop as sl
from sss.core import sql_ident
from sss.persistence.oracle.scheduler_queue import RegistrationLost
from sss.config.sss_config import EnvironmentSecret, Secrets

FAKE_AGENT = 2 ** 31 - 3
AMB = "DEV"
ENV_PASSWORD = "SenhaDoAmbiente#2026"

_Agent = collections.namedtuple("_Agent", (
    "agent_id", "work_dir", "heartbeat_interval_s", "fence_timeout_s", "node_offline_timeout_s", "kill_grace_s",
    "misfire_policy", "misfire_tolerance_s", "cron_horizon_days", "queue_aging_min", "child_locale",
    "cancel_poll_interval_s", "orchestrator_interval_s", "max_parallel_jobs",
    "log_dir_min_free_mb", "script_timeout_s", "env_passthrough", "output_dir",
    "schedule_batch_size", "shutdown_mode", "shutdown_grace_s",
    "script_base_dir", "extra_path",
    "upload_dirs_max_backups", "upload_dirs_sync_interval_seconds",
    "params_max_backups", "params_sync_interval_seconds"))
_Agent.__new__.__defaults__ = (None, 50, "TERMINATE", 30, None, None, 100, 30, 100, 30)
_Log = collections.namedtuple("_Log", "log_dir max_local_log_size_bytes")
_Storage = collections.namedtuple(
    "_Storage",
    "work_dir_retention_days shared_base_dir upload_max_size_mb "
    "output_base_dir output_retention_days log_base_dir log_retention_days "
    "input_base_dir",
)
_Storage.__new__.__defaults__ = (None,)
_Cfg = collections.namedtuple("_Cfg", "agent logging app oracle secrets storage")
_App = collections.namedtuple("_App", "name")
_Oracle = collections.namedtuple("_Oracle", "dsn call_timeout_ms owner table_prefix")


class _NetworkError(Exception):
    def __init__(self):
        Exception.__init__(self, "DPY-4011: the database or network closed the connection")


class _PrivilegeError(Exception):
    def __init__(self):
        Exception.__init__(self, "ORA-01031: insufficient privileges")


class _Db(object):
    """Banco em memoria: tickets, scripts, ambiente, homologacao e contexto RBAC."""

    def __init__(self, root):
        self.lock = threading.Lock()
        self.tickets = {}
        self.scripts = {}
        self.environment = {"id": 1, "name": AMB, "description": "Desenvolvimento", "connection": "db:1521/dev", "active": "Y"}
        self.homologados = set()
        self.ctx = rbac.user_context({
            "user_id": 9, "login": "ana", "profile_id": 2, "active_user": "Y", "active_profile": "Y",
            "is_admin": "N", "perm_version": 1, "features": ["EXEC_SCRIPT"], "environments": [AMB],
            "scripts": []})
        self.failures = collections.defaultdict(list)
        self.calls = collections.defaultdict(int)
        self.claim_answers = []
        self.heartbeats = []
        self.active_agent = True
        self.stopped_flag = None
        self.max_running = 0
        self.seq = 100
        self.unit = 2
        # F8.4c: tickets de outro agente que o NODE_OFFLINE deve marcar, chamadas e o deslocamento do SYSDATE.
        self.offline = set()
        self.node_offline_calls = 0
        self.sysdate_offset_s = 0
        self.upload_dirs = []
        self.param_records = []
        # Etapa 2 (D5): ambientes vinculados ao agente (tbsss_agent_envs) e as listas publicadas.
        self.linked = [AMB]
        self.settings_rows = []  # CR-040 C5: tbsss_settings
        self.published = []

    def _fail(self, method):
        self.calls[method] += 1
        if self.failures[method]:
            error = self.failures[method].pop(0)
            if error is not None:
                raise error

    # -- massa

    def script(self, body, timeout=None, active="Y", max_par=5, interpreter="sh", homologate=True):
        self.seq += 1
        sid = self.seq
        path = os.path.join(self.base, "s%d.sh" % sid)
        with open(path, "w") as f:
            f.write(body)
        os.chmod(path, 0o444)
        self.scripts[sid] = {"id": sid, "name": "Script %d" % sid, "interpreter": interpreter,
                             "path_file": path, "active": active, "timeout_s": timeout,
                             "max_parallel_env": max_par}
        if homologate:
            self.homologados.add(sid)
        self.ctx = dict(self.ctx, scripts=frozenset(set(self.ctx["scripts"]) | {sid}))
        return sid

    def ticket(self, sid, version=7, args=(), path_file=None, interpreter=None, schedule_id=None,
               override=None):
        self.seq += 1
        s = self.scripts[sid]
        snap = {"version": version, "script_id": sid, "script_name": s["name"],
                "interpreter": interpreter or s["interpreter"], "path_file": path_file or s["path_file"],
                "param_type": "NAMED", "args": list(args), "answers": {}, "sensitive": [],
                "compiled_at": "2026-10-20 10:00:00"}
        if version >= 6:
            snap["interpreter_override"] = override
        self.tickets[self.seq] = {
            "id": self.seq, "script_id": sid, "environment": AMB, "requested_by": "ana", "status": "PENDING",
            "priority": 2, "cancel_requested": "N", "agent_id": None, "process_id": None, "process_start": None,
            "parent_ticket_id": None, "schedule_id": schedule_id, "scheduled_at": None, "started_at": None,
            "created_at": None, "submitted_params": json.dumps(snap),
            "status_reason": None, "return_code": None, "updated_by": None}
        return self.seq

    # -- contrato do RepoSchedulerQueue

    def settings(self, conn, scopes):
        self._fail("settings")
        return [dict(r) for r in self.settings_rows if r["scope"] in scopes]

    def agent_environments(self, conn, agent_code):
        self._fail("agent_environments")
        active = [n for n in self.linked if n != AMB or self.environment["active"] == "Y"]
        return sorted(active), sorted(n for n in self.linked if n not in active)

    def publish_environments(self, conn, agent_id, hostname, pid, environments):
        self._fail("publish_environments")
        self.published.append(environments)

    def environment_credentials(self, conn, served):
        self._fail("environment_credentials")
        rows = {}
        for name in served:
            if name == AMB:
                rows[AMB] = {"name": AMB, "connection": self.environment["connection"],
                             "environment_user": self.environment.get("environment_user"),
                             "environment_password_enc": self.environment.get("environment_password_enc")}
            else:
                rows[name] = {"name": name, "connection": None, "environment_user": None,
                              "environment_password_enc": None}
        return rows

    def active_upload_dirs(self, conn):
        self._fail("active_upload_dirs")
        return list(self.upload_dirs)

    def active_param_records(self, conn):
        self._fail("active_param_records")
        return list(self.param_records)

    def check_config(self, conn, agent_id, critical, offline):
        self._fail("check_config")
        return []

    def candidates(self, conn, environments, batch, env_min):
        # CR-026: qualquer interpretador; so o ambiente escolhe.
        self._fail("candidates")
        with self.lock:
            return [{"id": t["id"], "script_id": t["script_id"], "environment": t["environment"]}
                    for t in sorted(self.tickets.values(), key=lambda x: x["id"])
                    if t["status"] == "PENDING" and t["cancel_requested"] == "N"][:batch]

    def claim(self, conn, tid, sid, environment, agent_id):
        self._fail("claim")
        if self.claim_answers:
            answer = self.claim_answers.pop(0)
            if answer is not None:
                return answer
        with self.lock:
            t = self.tickets[tid]
            running = sum(1 for x in self.tickets.values() if x["status"] == "RUNNING" and x["script_id"] == sid)
            if running >= self.scripts[sid]["max_parallel_env"]:
                return False, "TETO", None
            if t["status"] != "PENDING" or t["cancel_requested"] != "N":
                return False, "PERDIDO", None
            t.update(status="RUNNING", agent_id=agent_id, started_at=datetime.datetime(2026, 10, 20, 14, 5),
                     updated_by="SYSTEM:%s" % agent_id)
            self.max_running = max(self.max_running, sum(1 for x in self.tickets.values() if x["status"] == "RUNNING"))
            return True, None, t["started_at"]

    def get_ticket(self, conn, tid):
        self._fail("get_ticket")
        return dict(self.tickets[tid]) if tid in self.tickets else None

    def execution_context(self, conn, ticket):
        self._fail("execution_context")
        s = self.scripts.get(ticket["script_id"])
        return {"script": dict(s) if s else None, "environment": dict(self.environment),
                "homologations": frozenset({1}) if ticket["script_id"] in self.homologados else frozenset(),
                "ctx": self.ctx, "schedule": None}

    def active_homologated_script(self, conn, sid, environment):
        return self.scripts[sid]["active"] == "Y" and sid in self.homologados

    def is_cancel_requested(self, conn, tid):
        self._fail("is_cancel_requested")
        return self.tickets[tid]["cancel_requested"] == "Y"

    def register_pid(self, conn, tid, agent_id, pid, start, script_path=None, interpreter_used=None):
        self._fail("register_pid")
        t = self.tickets[tid]
        if t["status"] != "RUNNING" or t["agent_id"] != agent_id:
            return False
        t.update(process_id=pid, process_start=start, script_path=script_path, interpreter_used=interpreter_used)
        return True

    def return_to_queue(self, conn, tid, agent_id):
        self._fail("return_to_queue")
        t = self.tickets[tid]
        if t["status"] == "RUNNING" and t["agent_id"] == agent_id and t["process_id"] is None:
            if t["cancel_requested"] == "N":
                t.update(status="PENDING", agent_id=None)
                return "DEVOLVIDO"
            t.update(status="CANCELLED", status_reason="CANCEL_USER", return_code=-1)
            return "CANCELADO"
        return "PERDIDO"

    def finalize(self, conn, tid, agent_id, status, reason, rc):
        self._fail("finalize")
        t = self.tickets[tid]
        if t["status"] != "RUNNING" or t["agent_id"] != agent_id:
            return False
        t.update(status=status, status_reason=reason, return_code=rc, updated_by="SYSTEM:%s" % agent_id)
        return True

    def own_sweep(self, conn, agent_id):
        self._fail("own_sweep")
        return dict((t["id"], t["cancel_requested"]) for t in self.tickets.values()
                    if t["status"] == "RUNNING" and t["agent_id"] == agent_id)

    def agent_running_tickets(self, conn, agent_id):
        return [{"id": t["id"], "process_id": t["process_id"], "process_start": t["process_start"],
                 "cancel_requested": t["cancel_requested"]} for t in self.tickets.values()
                if t["status"] == "RUNNING" and t["agent_id"] == agent_id]

    def heartbeat(self, conn, agent_id, hostname, pid, ids):
        self._fail("heartbeat")
        if not self.active_agent:
            raise RegistrationLost("registro assumido")
        self.heartbeats.append(list(ids))
        lost = [i for i in ids if self.tickets[i]["status"] != "RUNNING" or self.tickets[i]["agent_id"] != agent_id]
        return lost, self.sysdate()

    def sysdate(self):
        return datetime.datetime.now() + datetime.timedelta(seconds=self.sysdate_offset_s)

    def mark_node_offline(self, conn, agent_id, timeout_s, clock_jump):
        self._fail("mark_node_offline")
        self.node_offline_calls += 1
        if clock_jump(self.sysdate()):
            return None
        marked = []
        for tid in sorted(self.offline):
            t = self.tickets[tid]
            if t["status"] == "RUNNING" and t["agent_id"] != agent_id:
                t.update(status="FAILED", status_reason="NODE_OFFLINE", return_code=-2,
                         updated_by="SYSTEM:%s" % agent_id)
                marked.append(tid)
        return marked

    def register_agent(self, conn, data, process_exists):
        self.registered_environments = data["environments"]
        return 1

    def stop_agent(self, conn, agent_id, hostname, pid, mode):
        self.stopped_flag = mode
        return True


class _EmptyAgenda(object):
    """Sem regras vencidas: o desdobro (F8.4b) e testado no test_scheduler_ha."""

    def due_rules(self, conn, batch, last_next=None, last_id=0):
        return []


class _EmptyRuns(object):
    """Sem execucoes de grupo a avancar: o avanco (CR-042 G6) e testado no test_group_advance."""

    def due_runs(self, conn, batch, last_id=0):
        return []


class _Conn(object):
    def cursor(self):
        return _Cursor()

    def commit(self):
        pass

    def rollback(self):
        pass


class _Cursor(object):
    def execute(self, sql, *a, **k):
        self._linha = (datetime.datetime.now().replace(microsecond=0),) if "SYSDATE" in sql else (sql_ident.SCHEMA_VERSION,)

    def fetchone(self):
        return self._linha

    def close(self):
        pass


class _Connection(object):
    def __init__(self):
        self.conn = _Conn()
        self.down = False
        self.closings = 0

    def ensure(self):
        return not self.down

    def get_connection(self):
        return None if self.down else self.conn

    def close(self):
        self.closings += 1

    def notify_error(self, exc):
        pass


@unittest.skipIf(os.geteuid() == 0, "o agente nunca roda como root")
class _Base(unittest.TestCase):

    _WITH_CTX = (
        'if [ -n "${SSS_CONTEXT_FILE:-}" ] && [ -f "$SSS_CONTEXT_FILE" ]; then '
        'set -a; . "$SSS_CONTEXT_FILE"; '
        'if [ -n "${SSS_UPLOAD_DIRS_FILE:-}" ] && [ -f "$SSS_UPLOAD_DIRS_FILE" ]; then '
        '. "$SSS_UPLOAD_DIRS_FILE"; . "$SSS_CONTEXT_FILE"; fi; '
        'set +a; fi\n'
    )

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="sss_laco_"))
        self.work = os.path.join(self.root, "work")
        self.logs = os.path.join(self.root, "logs")
        os.mkdir(self.work, 0o700)
        os.mkdir(self.logs, 0o750)
        self.db = _Db(self.root)
        self.db.base = os.path.join(self.root, "scripts")
        os.mkdir(self.db.base)
        self.connection = _Connection()
        self.stopped = threading.Event()
        self._wait_s = threading.Event()
        self.ag = None

    def tearDown(self):
        if self.ag is not None:
            for item in list(getattr(self.ag, "executions", {}).values()):
                if item.execution is not None and item.execution.process is not None:
                    try:
                        os.killpg(item.execution.pgid if hasattr(item.execution, "pgid") else item.execution.pid,
                                  signal.SIGKILL)
                    except OSError:
                        pass
                    if item.execution.process.popen is not None:
                        item.execution.process.popen.wait(5)
            self.ag.release_resources()
        for current, dirs, _arqs in os.walk(self.root):
            for d in dirs:
                os.chmod(os.path.join(current, d), 0o700)
        shutil.rmtree(self.root, ignore_errors=True)

    def cfg(self, **changes):
        base = dict(agent_id="agente_t", work_dir=self.work,
                    heartbeat_interval_s=0.2, fence_timeout_s=40, node_offline_timeout_s=120, kill_grace_s=1,
                    misfire_policy="RUN_ONCE", misfire_tolerance_s=300, cron_horizon_days=366,
                    queue_aging_min=30, child_locale="C.UTF-8",
                    cancel_poll_interval_s=0.05, orchestrator_interval_s=0.05, max_parallel_jobs=4,
                    log_dir_min_free_mb=1, script_timeout_s=60, env_passthrough=())
        local = changes.pop("max_local_log_size_bytes", 10 * 1024 * 1024)
        retention = changes.pop("work_dir_retention_days", 365)
        out_retention = changes.pop("output_retention_days", 730)
        log_retention = changes.pop("log_retention_days", 730)
        input_base_dir = changes.pop("input_base_dir", None)
        base.update(changes)
        return _Cfg(_Agent(**base), _Log(self.logs, local), _App(base["agent_id"]),
                    _Oracle("db:1521/x", 30000, "OWN_X", "pfx_"), None,
                    _Storage(retention, "var/shared", 15360,
                             base.get("output_dir") or self.root, out_retention, self.logs,
                             log_retention, input_base_dir))

    def start_agent(self, **changes):
        secrets_value = Secrets("SenhaOracle#1", None, {AMB: EnvironmentSecret("app_dev", ENV_PASSWORD)})
        plat = changes.pop("plat", None)
        clock = changes.pop("clock", None)
        cfg = self.cfg(**changes)
        # CR-040 C5: os valores do teste chegam ao agente pelo banco (tbsss_settings), como em producao.
        self.db.settings_rows = settings_rows.rows_from_config(cfg, cfg.app.name) + self.db.settings_rows
        with mock.patch.object(sl.os, "geteuid", return_value=FAKE_AGENT):
            self.ag = sl.Agent(cfg=cfg, secrets=secrets_value, plat=plat, connection=self.connection,
                                repo=self.db, hostname="host-t", pid=os.getpid(),
                                clock=clock, repo_schedules=_EmptyAgenda(),
                                repo_group_runs=_EmptyRuns())
            self.ag.initialize()
        self.ag.prepare_loop(lambda s: self._wait_s.wait(min(s, 0.02)))
        return self.ag

    def _read_disk_log(self, tid):
        prefix = "ticket_%d" % tid
        found = []
        for current, _dirs, files in os.walk(self.logs):
            for name in files:
                if name.startswith(prefix + "_") and name.endswith(".log"):
                    found.append(os.path.join(current, name))
                elif name == prefix + ".log.parcial":
                    found.append(os.path.join(current, name))
        self.assertTrue(found, "log nao encontrado em disco para ticket %d" % tid)
        with open(sorted(found)[0], "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()

    def run_loop(self, until, limit=15):
        with mock.patch.object(time, "sleep", side_effect=AssertionError("time.sleep dentro do laco")):
            code = self.ag.run(self.stopped, until=until, limit_s=limit)
        return code

    def finished(self, tid):
        return lambda: self.db.tickets[tid]["status"] not in ("PENDING", "RUNNING") and tid not in self.ag.executions

    def final(self, tid):
        t = self.db.tickets[tid]
        return t["status"], t["status_reason"], t["return_code"]


class TestExecution(_Base):

    def test_sucesso_com_log_mascarado_e_limpeza(self):
        sid = self.db.script(
            'if [ -n "${SSS_TICKET_ID:-}" ]; then echo vazou_os_environ; fi\n'
            + self._WITH_CTX
            + 'echo inicio\necho "connection=$PADRAO_VALOR_RUN_CONEXAO_BD"\necho "$SSS_TICKET_ID"\n'
        )
        tid = self.db.ticket(sid)
        self.start_agent()
        self.run_loop(self.finished(tid))
        self.assertEqual(self.final(tid), ("SUCCESS", "EXIT_OK", 0))
        t = self.db.tickets[tid]
        raw_log = self._read_disk_log(tid)
        snap = json.loads(t["submitted_params"])
        masked_log = masking.ticket_masker(
            snapshot=snap, extra_secrets=[ENV_PASSWORD, "SenhaOracle#1"]
        ).mask(raw_log)
        self.assertNotIn("vazou_os_environ", raw_log)
        self.assertNotIn("sha256", raw_log, "CR-011: sem hash")
        self.assertIn("inicio\n", raw_log)
        self.assertIn("connection=****\n", masked_log, "a connect string inteira e segredo na leitura Web")
        self.assertNotIn(ENV_PASSWORD, masked_log)
        self.assertIn("%d\n" % tid, raw_log)
        self.assertIsNotNone(t["process_id"])
        self.assertEqual(t["updated_by"], "SYSTEM:agente_t")
        ticket_dir = os.path.join(self.work, "ticket_%d" % tid)
        self.assertTrue(os.path.isdir(ticket_dir), "Fase 2: work_dir preservado apos o fim do ticket")
        ctx_file = os.path.join(ticket_dir, "sss_context.env")
        self.assertTrue(os.path.isfile(ctx_file), "Fase 2: sss_context.env preservado com 0600")
        self.assertEqual(os.stat(ctx_file).st_mode & 0o777, 0o600)

    def test_script_input_dir_garantido_e_exportado_no_contexto(self):
        inputs_base = os.path.join(self.root, "inputs")
        sid = self.db.script(
            self._WITH_CTX + 'echo "IN=$SSS_SCRIPT_INPUT_DIR|OLD=${SSS_INPUT_DIR:-}"\n'
        )
        tid = self.db.ticket(sid)
        self.start_agent(input_base_dir=inputs_base)
        self.run_loop(self.finished(tid))
        self.assertEqual(self.final(tid), ("SUCCESS", "EXIT_OK", 0))
        expected = os.path.realpath(os.path.join(inputs_base, "script_%d" % sid))
        self.assertTrue(os.path.isdir(expected))
        self.assertEqual(os.stat(expected).st_mode & 0o777, 0o750)
        raw_log = self._read_disk_log(tid)
        self.assertIn("IN=%s|OLD=\n" % expected, raw_log)

    def test_falha_ao_preparar_script_input_dir_apenas_avisa_sem_derrubar_ticket(self):
        sid = self.db.script(
            self._WITH_CTX + 'echo "IN=${SSS_SCRIPT_INPUT_DIR:-AUSENTE}"\n'
        )
        tid = self.db.ticket(sid)
        self.start_agent(input_base_dir="/etc/sss_proibido")
        self.run_loop(self.finished(tid))
        self.assertEqual(self.final(tid), ("SUCCESS", "EXIT_OK", 0))
        raw_log = self._read_disk_log(tid)
        self.assertIn("aviso: SSS_SCRIPT_INPUT_DIR indisponivel", raw_log)
        self.assertIn("IN=AUSENTE\n", raw_log)

    def test_script_cadastrado_por_link_executa_o_real(self):
        # CR-011: o caminho cadastrado e um link; o agente executa o arquivo real e informa os dois.
        sid = self.db.script(self._WITH_CTX + "echo \"$SSS_SCRIPT_FILE|$SSS_SCRIPT_LINK\"\n")
        real = self.db.scripts[sid]["path_file"]
        os.chmod(self.db.base, 0o755)
        link = os.path.join(self.db.base, "atalho.sh")
        os.symlink(real, link)
        os.chmod(self.db.base, 0o555)
        self.db.scripts[sid]["path_file"] = link
        tid = self.db.ticket(sid)
        self.start_agent()
        self.run_loop(self.finished(tid))
        self.assertEqual(self.final(tid), ("SUCCESS", "EXIT_OK", 0))
        self.assertIn("%s|%s\n" % (real, link), self._read_disk_log(tid))

    def test_cr023_relativo_junto_da_base_e_caminho_gravado(self):
        # CR-023: o relativo vira base/<relativo>; o real vai para script_path junto com o PID.
        sid = self.db.script(self._WITH_CTX + "echo \"$SSS_SCRIPT_FILE|$SSS_SCRIPT_LINK\"\n")
        real = self.db.scripts[sid]["path_file"]
        relative = os.path.basename(real)
        self.db.scripts[sid]["path_file"] = relative
        tid = self.db.ticket(sid)
        self.start_agent(script_base_dir=self.db.base)
        self.run_loop(self.finished(tid))
        self.assertEqual(self.final(tid), ("SUCCESS", "EXIT_OK", 0))
        self.assertIn("%s|\n" % real, self._read_disk_log(tid))
        self.assertEqual(self.db.tickets[tid]["script_path"], real)

    def test_cr027_ordem_digitado_shebang_cadastro(self):
        # CR-027: o digitado vence o #!; sem digitado, o #!; sem os dois, o cadastro (qualquer interpretador:
        # o agente nao filtra). Quem nao existe e pulado, com linha [SSS]. O usado vai com o PID.
        sh = os.path.abspath(shutil.which("sh"))
        bash = os.path.abspath(shutil.which("bash"))
        typed_over_shebang = self.db.ticket(self.db.script("#!/bin/sh\necho shebang\n", interpreter="bash"),
                                            override="bash")
        by_shebang = self.db.ticket(self.db.script("#!/bin/sh\necho shebang\n", interpreter="bash"))
        typed = self.db.ticket(self.db.script("echo digitado\n", interpreter="bash"), override="sh")
        registered = self.db.ticket(self.db.script("echo cadastro\n", interpreter="bash"))
        ignored = self.db.ticket(self.db.script("#!/nao/existe/sh\necho ignorado\n"))
        missing_typed = self.db.ticket(self.db.script("echo x\n"), override="interpretador_que_nao_existe")
        legacy = self.db.ticket(self.db.script("echo legado\n"), version=5, interpreter="SH")
        tids = (typed_over_shebang, by_shebang, typed, registered, ignored, missing_typed, legacy)
        self.start_agent()
        self.run_loop(lambda: all(self.finished(t)() for t in tids))
        for tid in tids:
            self.assertEqual(self.final(tid), ("SUCCESS", "EXIT_OK", 0), tid)
        used = dict((tid, self.db.tickets[tid]["interpreter_used"]) for tid in tids)
        self.assertEqual(used, {typed_over_shebang: bash, by_shebang: "/bin/sh", typed: sh, registered: bash,
                                ignored: sh, missing_typed: sh, legacy: sh})
        self.assertIn("[SSS] interpretador usado: /bin/sh", self._read_disk_log(by_shebang))
        self.assertIn("[SSS] #! ignorado: /nao/existe/sh nao encontrado", self._read_disk_log(ignored))
        self.assertIn("[SSS] interpretador informado nao encontrado neste servidor: interpretador_que_nao_existe",
                      self._read_disk_log(missing_typed))

    def test_cr027_nenhum_interpretador_existe(self):
        # Digitado, #! e cadastro inexistentes (o PATH do agente nao tem bash): INTERPRETER_NOT_FOUND.
        nome = self.db.ticket(self.db.script("#!/nao/existe/sh\necho x\n", interpreter="bash"),
                              override="interpretador_que_nao_existe")
        self.start_agent()
        with mock.patch.dict(os.environ, {"PATH": self.db.base}), \
                self.assertLogs("sss_scheduler", "WARNING") as logs:
            self.run_loop(self.finished(nome))
        self.assertEqual(self.final(nome)[:2], ("FAILED", "PRECHECK_FAILED"))
        self.assertIn("INTERPRETER_NOT_FOUND", "\n".join(logs.output))
        # CR-027 (decisao A do 027b): as tentativas puladas vem antes da recusa, uma linha [SSS] cada.
        log = self._read_disk_log(nome)
        first = log.index("[SSS] interpretador informado nao encontrado neste servidor: interpretador_que_nao_existe")
        second = log.index("[SSS] #! ignorado: /nao/existe/sh nao encontrado")
        self.assertLess(first, second)
        self.assertLess(second, log.index("[SSS] pre-validacao recusada: INTERPRETER_NOT_FOUND"))

    def test_cr023_relativo_sem_base_e_precheck(self):
        sid = self.db.script("echo nunca\n")
        self.db.scripts[sid]["path_file"] = os.path.basename(self.db.scripts[sid]["path_file"])
        tid = self.db.ticket(sid)
        self.start_agent()
        with self.assertLogs("sss_scheduler", "WARNING") as logs:
            self.run_loop(self.finished(tid))
        self.assertEqual(self.final(tid)[:2], ("FAILED", "PRECHECK_FAILED"))
        self.assertTrue(any("NO_BASE_DIR" in line for line in logs.output))

    def test_fase2_upload_dirs_injetados_no_contexto(self):
        up1 = os.path.join(self.root, "carga_fiscal")
        up2 = os.path.join(self.root, "tabelas_ngin")
        os.mkdir(up1, 0o755)
        os.mkdir(up2, 0o755)
        self.db.upload_dirs = [
            {"code": "CARGA_FISCAL", "path": up1},
            {"code": "TABELAS_NGIN", "path": up2},
        ]
        sid = self.db.script(
            self._WITH_CTX
            + 'echo "ud_file=${SSS_UPLOAD_DIRS_FILE:-}"\n'
            + 'echo "dirs=$SSS_UPLOAD_DIRS"\n'
            + 'echo "c1=$SSS_UPLOAD_CARGA_FISCAL_DIR"\n'
            + 'echo "c2=$SSS_UPLOAD_TABELAS_NGIN_DIR"\n'
            + 'echo "wd=$SSS_WORK_DIR"\n'
            + 'echo "leg=${SSS_INPUT_DIR:-}|${SSS_FILES_INPUTS_DIR:-}|${SSS_FILES_OUTPUTS_DIR:-}"\n'
        )
        tid = self.db.ticket(sid)
        tid2 = self.db.ticket(sid)
        self.start_agent()
        calls_after_startup = self.db.calls["active_upload_dirs"]
        self.assertEqual(calls_after_startup, 1)
        self.run_loop(lambda: self.finished(tid)() and self.finished(tid2)())
        self.assertEqual(self.final(tid), ("SUCCESS", "EXIT_OK", 0))
        self.assertEqual(self.final(tid2), ("SUCCESS", "EXIT_OK", 0))
        self.assertEqual(self.db.calls["active_upload_dirs"], calls_after_startup)
        expected_ud_file = os.path.join(self.root, "upload_dirs.env")
        self.assertTrue(os.path.isfile(expected_ud_file))
        with open(
            os.path.join(self.work, "ticket_%d" % tid, "sss_context.env"),
            "r",
            encoding="utf-8",
        ) as ctx_handle:
            ctx_text = ctx_handle.read()
        self.assertIn("SSS_UPLOAD_DIRS_FILE=", ctx_text)
        self.assertNotIn("SSS_UPLOAD_DIRS=", ctx_text)
        log = self._read_disk_log(tid)
        self.assertIn("ud_file=%s\n" % expected_ud_file, log)
        self.assertIn("dirs=CARGA_FISCAL,TABELAS_NGIN\n", log)
        self.assertIn("c1=%s\n" % up1, log)
        self.assertIn("c2=%s\n" % up2, log)
        self.assertIn("wd=%s\n" % os.path.join(self.work, "ticket_%d" % tid), log)
        self.assertIn("leg=||\n", log)

    def test_upload_dirs_sincronizado_apenas_no_intervalo_do_ini(self):
        up1 = os.path.join(self.root, "carga_inicial")
        up2 = os.path.join(self.root, "carga_nova")
        os.mkdir(up1, 0o755)
        os.mkdir(up2, 0o755)
        self.db.upload_dirs = [{"code": "CARGA_1", "path": up1}]
        ticks = [1000.0]
        self.start_agent(clock=lambda: ticks[0], upload_dirs_sync_interval_seconds=25)
        self.assertEqual(self.db.calls["active_upload_dirs"], 1)
        self.assertEqual(len(self.ag.deadlines), 5)
        self.ag.prepare_loop(lambda _s: None)
        # Avanca 20s (< 25s): nao consulta o banco nem cria backup.
        self.db.upload_dirs = [
            {"code": "CARGA_1", "path": up1},
            {"code": "CARGA_2", "path": up2},
        ]
        ticks[0] = 1020.0
        self.ag.run(self.stopped, wait=lambda _s: None, limit_s=0.0)
        self.assertEqual(self.db.calls["active_upload_dirs"], 1)
        bkp_dir = os.path.join(self.root, ".bkp")
        self.assertFalse(os.path.exists(bkp_dir))
        # Avanca para 1025s (>= 25s): sincroniza, grava backup do anterior e atualiza o ativo.
        ticks[0] = 1025.0
        self.ag.run(self.stopped, wait=lambda _s: None, limit_s=0.0)
        self.assertEqual(self.db.calls["active_upload_dirs"], 2)
        self.assertTrue(os.path.isdir(bkp_dir))
        self.assertEqual(len(os.listdir(bkp_dir)), 1)
        with open(os.path.join(self.root, "upload_dirs.env"), "r", encoding="utf-8") as f:
            text = f.read()
        self.assertIn("CARGA_1,CARGA_2", text)

    def test_params_csv_sync_no_startup_sem_consulta_por_ticket(self):
        self.db.param_records = [{"id": 1, "group_code": "A", "sort_order": 0}]
        sid = self.db.script(self._WITH_CTX + 'echo "csv=$SSS_PARAMS_CSV"\n')
        tid = self.db.ticket(sid)
        self.start_agent()
        self.assertEqual(self.db.calls["active_param_records"], 1)
        self.run_loop(self.finished(tid))
        self.assertEqual(self.db.calls["active_param_records"], 1)
        self.assertEqual(self.final(tid), ("SUCCESS", "EXIT_OK", 0))
        path = os.path.join(self.root, "params.csv")
        self.assertIn("csv=%s\n" % path, self._read_disk_log(tid))
        self.assertTrue(os.path.isfile(path))

    def test_params_csv_sync_respects_interval(self):
        ticks = [1000.0]
        self.start_agent(clock=lambda: ticks[0], params_sync_interval_seconds=25)
        self.assertEqual(self.db.calls["active_param_records"], 1)
        self.ag.prepare_loop(lambda _s: None)
        self.db.param_records = [{"id": 1, "group_code": "A", "sort_order": 0}]
        ticks[0] = 1024.0
        self.ag.run(self.stopped, wait=lambda _s: None, limit_s=0.0)
        self.assertEqual(self.db.calls["active_param_records"], 1)
        ticks[0] = 1025.0
        self.ag.run(self.stopped, wait=lambda _s: None, limit_s=0.0)
        self.assertEqual(self.db.calls["active_param_records"], 2)
        with open(os.path.join(self.root, "params.csv"), encoding="utf-8") as handle:
            self.assertIn("A|0|", handle.read())

    def test_fase2_upload_dir_ausente_emite_aviso_e_nao_bloqueia_ticket(self):
        existing = os.path.join(self.root, "up_ok")
        os.makedirs(existing)
        missing = os.path.join(self.root, "nao_existe")
        self.db.upload_dirs = [
            {"code": "CARGA_FISCAL", "path": missing},
            {"code": "TABELAS_NGIN", "path": existing},
        ]
        sid = self.db.script(
            self._WITH_CTX
            + 'echo "dirs=${SSS_UPLOAD_DIRS:-}"\n'
            + 'echo "ok=${SSS_UPLOAD_TABELAS_NGIN_DIR:-}"\n'
            + 'echo "miss=${SSS_UPLOAD_CARGA_FISCAL_DIR:-}"\n'
        )
        tid = self.db.ticket(sid)
        self.start_agent()
        with self.assertLogs("sss_scheduler", "WARNING") as logs:
            self.run_loop(self.finished(tid))
        self.assertEqual(self.final(tid), ("SUCCESS", "EXIT_OK", 0))
        log = self._read_disk_log(tid)
        self.assertIn("aviso: diretorio de upload ausente no disco (omitido): CARGA_FISCAL", log)
        self.assertIn("dirs=TABELAS_NGIN\n", log)
        self.assertIn("ok=%s\n" % existing, log)
        self.assertIn("miss=\n", log)
        self.assertTrue(any("CARGA_FISCAL" in m and "ausente" in m for m in logs.output))

    def test_extra_path_entra_no_search_path_do_precheck(self):
        extra_bin = os.path.join(self.root, "extra_bin")
        os.mkdir(extra_bin, 0o755)
        custom_sh = os.path.join(extra_bin, "custom_interp")
        with open(custom_sh, "w") as handle:
            handle.write("#!/bin/sh\necho ok\n")
        os.chmod(custom_sh, 0o755)
        self.start_agent(extra_path=extra_bin)
        snap = self.ag._cfg_snapshot()
        self.assertIn(extra_bin, snap.search_path.split(os.pathsep))
        self.assertEqual(path_guard.find_executable("custom_interp", snap.search_path), custom_sh)

    def test_fase2_expurgo_work_dir_respeita_retencao_e_ativos(self):
        old_dir = executor.prepare_directory(self.work, 501)
        fresh_dir = executor.prepare_directory(self.work, 502)
        active_dir = executor.prepare_directory(self.work, 503)
        spawn_dir = executor.prepare_directory(self.work, 504)
        os_platform.write_state(os.path.join(spawn_dir, executor.SPAWN), {"ticket_id": 504})
        old_ts = time.time() - (400 * 86400)
        for d in (old_dir, active_dir, spawn_dir):
            os.utime(d, (old_ts, old_ts))
        removed = executor.purge_expired_work_dirs(
            self.work, 365, time.time(), frozenset([503]), os_platform
        )
        self.assertEqual(removed, [501])
        self.assertFalse(os.path.exists(old_dir))
        self.assertTrue(os.path.isdir(fresh_dir))
        self.assertTrue(os.path.isdir(active_dir))
        self.assertTrue(os.path.isdir(spawn_dir))

    def test_exit_error(self):
        tid = self.db.ticket(self.db.script("echo falhou\nexit 3\n"))
        self.start_agent()
        self.run_loop(self.finished(tid))
        self.assertEqual(self.final(tid), ("FAILED", "EXIT_ERROR", 3))

    def test_timeout_mata_o_neto(self):
        grandchild = os.path.join(self.root, "neto.pid")
        tid = self.db.ticket(self.db.script("sleep 300 &\necho $! > %s\nsleep 300\n" % grandchild, timeout=1))
        self.start_agent()
        self.run_loop(self.finished(tid))
        self.assertEqual(self.final(tid), ("FAILED", "TIMEOUT", -3))
        pid_grandchild = int(open(grandchild).read().strip())
        self.assertFalse(_alive(pid_grandchild))

    def test_cancelamento_durante_a_execucao(self):
        ready = os.path.join(self.root, "pronto")
        tid = self.db.ticket(self.db.script("touch %s\nsleep 300\n" % ready))
        self.start_agent()
        self.run_loop(lambda: os.path.exists(ready))
        self.db.tickets[tid]["cancel_requested"] = "Y"
        self.run_loop(self.finished(tid))
        self.assertEqual(self.final(tid), ("CANCELLED", "CANCEL_USER", -1))

    def test_cancelamento_entre_o_claim_e_o_spawn(self):
        tid = self.db.ticket(self.db.script("echo nunca\n"))
        original = self.db.is_cancel_requested
        def _pedido(conn, t):
            self.db.tickets[t]["cancel_requested"] = "Y"
            return original(conn, t)
        self.db.is_cancel_requested = _pedido
        self.start_agent()
        self.run_loop(self.finished(tid))
        self.assertEqual(self.final(tid), ("CANCELLED", "CANCEL_USER", -1))
        self.assertIsNone(self.db.tickets[tid]["process_id"], "nenhum processo iniciado")

    def test_processo_que_terminou_antes_do_cancelamento_prevalece(self):
        self.start_agent()
        item = sl._Item(1, None, self.ag.log)
        item.phase = sl._Item.RODANDO
        p = subprocess.Popen(["true"], start_new_session=True)
        p.wait()
        item.execution = executor.Execution(1, self.work, None)
        item.execution.process = os_platform.Process(p.pid, None, popen=p)
        item.execution.pid = p.pid
        self.ag._stop(item, "CANCEL")
        self.assertIsNone(item.reason)
        self.assertEqual(self.ag._result(item), ("SUCCESS", "EXIT_OK", 0))

    def test_log_limit_so_alerta(self):
        # CR-036 (D1): acima de max_local_log_size_bytes o script continua ate o fim; uma linha [SSS] e um
        # WARNING, uma vez (antes: FAILED/LOG_LIMIT).
        tid = self.db.ticket(self.db.script("head -c 5000 /dev/zero | tr '\\000' x\nsleep 1\n"
                                            "head -c 5000 /dev/zero | tr '\\000' y\necho fim-do-script\n"))
        self.start_agent(max_local_log_size_bytes=2048)
        with self.assertLogs("sss_scheduler", "WARNING") as logs:
            self.run_loop(self.finished(tid))
        self.assertEqual(self.final(tid), ("SUCCESS", "EXIT_OK", 0))
        alerts = [m for m in logs.output if "log local acima de" in m]
        self.assertEqual(len(alerts), 1, logs.output)
        disk_log = self._read_disk_log(tid)
        self.assertIn("fim-do-script", disk_log)
        self.assertIn("[SSS] log local acima de 2 KB (alerta; o script continua)", disk_log)
        self.assertEqual(disk_log.count("log local acima de"), 1, "uma vez so")

    def test_ownership_lost_na_varredura(self):
        ready = os.path.join(self.root, "pronto")
        tid = self.db.ticket(self.db.script("touch %s\nsleep 300\n" % ready))
        self.start_agent()
        self.run_loop(lambda: os.path.exists(ready))
        pid = self.db.tickets[tid]["process_id"]
        self.db.tickets[tid].update(status="FAILED", status_reason="NODE_OFFLINE", return_code=-2)
        with self.assertLogs("sss_scheduler", "ERROR") as logs:
            self.run_loop(lambda: tid not in self.ag.executions)
        self.assertEqual(self.final(tid), ("FAILED", "NODE_OFFLINE", -2), "nenhum status gravado")
        self.assertTrue(any("OWNERSHIP_LOST" in x for x in logs.output))
        self.assertFalse(_alive(pid))

    def test_teto_paralelo(self):
        sid = self.db.script("sleep 0.5\n", max_par=10)
        tids = [self.db.ticket(sid) for _ in range(5)]
        self.start_agent(max_parallel_jobs=2)
        self.run_loop(lambda: all(self.finished(t)() for t in tids), limit=30)
        self.assertEqual(self.db.max_running, 2)
        self.assertEqual([self.final(t)[0] for t in tids], ["SUCCESS"] * 5)

    def test_teto_paralelo_muda_pelo_banco_sem_reiniciar(self):
        """CR-040 C5: max_parallel_jobs relido a cada ciclo do orquestrador (tbsss_settings)."""
        sid = self.db.script("sleep 0.5\n", max_par=10)
        self.start_agent(max_parallel_jobs=4)
        self.db.settings_rows = [{"scope": "agente_t", "setting_key": "max_parallel_jobs",
                                  "setting_value": "1"}]
        tids = [self.db.ticket(sid) for _ in range(3)]
        self.run_loop(lambda: all(self.finished(t)() for t in tids), limit=30)
        self.assertEqual(self.ag.cfg.agent.max_parallel_jobs, 1)
        self.assertEqual(self.db.max_running, 1)
        self.assertEqual([self.final(t)[0] for t in tids], ["SUCCESS"] * 3)

    def test_lock_no_claim_tenta_de_novo(self):
        tid = self.db.ticket(self.db.script("echo ok\n"))
        self.db.claim_answers = [(False, "LOCK", "ORA-30006"), (False, "TETO", None)]
        self.start_agent()
        with self.assertLogs("sss_scheduler", "WARNING") as logs:
            self.run_loop(self.finished(tid))
        warnings_value = [r.getMessage() for r in logs.records if "pulado" in r.getMessage()]
        self.assertEqual(len(warnings_value), 1, "WARN so no LOCK, nao no TETO (README §13, CR-007 R-32)")
        self.assertIn("claim do ticket %d pulado: linha do script" % tid, warnings_value[0])
        self.assertIn("(ORA-30006, FOR UPDATE WAIT 5)", warnings_value[0])
        self.assertFalse([r for r in logs.records if "pulado" in r.getMessage() and r.exc_info], "sem stack trace")
        self.assertEqual(self.final(tid), ("SUCCESS", "EXIT_OK", 0))
        self.assertGreaterEqual(self.db.calls["claim"], 3)


class TestPrevalidation(_Base):

    def _refusal(self, tid, code, **start_agent):
        self.start_agent(**start_agent)
        self.run_loop(self.finished(tid))
        self.assertEqual(self.final(tid), ("FAILED", "PRECHECK_FAILED", -4))
        self.assertIn("[SSS] pre-validacao recusada: %s (agente agente_t)" % code, self._read_disk_log(tid))
        self.assertIsNone(self.db.tickets[tid]["process_id"])

    def test_script_dentro_da_saida_e_pasta_do_sss(self):
        dir_value = os.path.join(self.root, "output_dir")
        os.mkdir(dir_value, 0o700)
        sid = self.db.script("echo nao deveria rodar\n")
        path = os.path.join(dir_value, "s%d.sh" % sid)
        os.rename(self.db.scripts[sid]["path_file"], path)
        self.db.scripts[sid]["path_file"] = path
        tid = self.db.ticket(sid)
        self._refusal(tid, "SSS_DIR", output_dir=dir_value)
        self.ag.release_resources()

    def test_snapshots_antigos(self):
        sid = self.db.script("echo x\n")
        tids = [self.db.ticket(sid, version=version) for version in (1, 2, 3, 4)]
        self.start_agent()
        self.run_loop(lambda: all(self.finished(t)() for t in tids))
        for tid in tids:
            self.assertEqual(self.final(tid), ("FAILED", "PRECHECK_FAILED", -4))
            self.assertIn("[SSS] pre-validacao recusada: UNSUPPORTED_VERSION", self._read_disk_log(tid))

    def test_caminho_inexistente(self):
        sid = self.db.script("echo x\n")
        t1 = self.db.ticket(sid, path_file=os.path.join(self.db.base, "nao.sh"))
        self._refusal(t1, "NOT_FOUND")

    def test_cadastro_mudou(self):
        sid = self.db.script("echo x\n")
        other = self.db.script("echo y\n")
        tid = self.db.ticket(sid, path_file=self.db.scripts[other]["path_file"])
        self._refusal(tid, "REGISTRATION_CHANGED")

    def test_sem_permissao(self):
        sid = self.db.script("echo x\n")
        tid = self.db.ticket(sid)
        self.db.ctx = dict(self.db.ctx, scripts=frozenset())
        self._refusal(tid, "NO_PERMISSION")

    def test_script_inativo(self):
        tid = self.db.ticket(self.db.script("echo x\n", active="N"))
        self._refusal(tid, "SCRIPT_INACTIVE")

    def test_nao_homologado(self):
        tid = self.db.ticket(self.db.script("echo x\n", homologate=False))
        self._refusal(tid, "NOT_HOMOLOGATED")

    def test_erro_de_rede_antes_do_spawn_devolve(self):
        tid = self.db.ticket(self.db.script("echo x\n"))
        self.db.failures["execution_context"] = [_NetworkError()]
        self.start_agent()
        self.run_loop(self.finished(tid))
        self.assertEqual(self.final(tid), ("SUCCESS", "EXIT_OK", 0), "devolvido e executado no ciclo seguinte")
        self.assertGreaterEqual(self.db.calls["return_to_queue"], 1)

    def test_erro_de_banco_nao_transitorio_e_precheck(self):
        tid = self.db.ticket(self.db.script("echo x\n"))
        self.db.failures["execution_context"] = [_PrivilegeError()]
        self.start_agent()
        with self.assertLogs("sss_scheduler", "ERROR"):
            self.run_loop(self.finished(tid))
        self.assertEqual(self.final(tid), ("FAILED", "PRECHECK_FAILED", -4))
        self.assertIn("[SSS] DB_ERROR: ORA-01031", self._read_disk_log(tid))


class TestPending(_Base):

    def test_finalizacao_pendente_ate_gravar(self):
        tid = self.db.ticket(self.db.script("echo ok\n"))
        self.db.failures["finalize"] = [_NetworkError(), _NetworkError()]
        self.start_agent()
        with self.assertLogs("sss_scheduler", "WARNING") as logs:
            self.run_loop(self.finished(tid))
        self.assertEqual(self.final(tid), ("SUCCESS", "EXIT_OK", 0))
        self.assertEqual(self.db.calls["finalize"], 3)
        self.assertTrue(any("finalizacao pendente" in x for x in logs.output))

    def test_pid_pendente_recebe_heartbeat(self):
        ready = os.path.join(self.root, "pronto")
        tid = self.db.ticket(self.db.script("touch %s\nsleep 1\n" % ready))
        self.db.failures["register_pid"] = [_NetworkError()]
        self.start_agent()
        self.run_loop(self.finished(tid))
        self.assertEqual(self.final(tid)[0], "SUCCESS")
        self.assertIsNotNone(self.db.tickets[tid]["process_id"])
        self.assertTrue(any(tid in ids for ids in self.db.heartbeats))

    def test_posse_perdida_no_registrar_pid(self):
        tid = self.db.ticket(self.db.script("sleep 300\n"))
        original = self.db.register_pid
        def _perdeu(conn, t, *a, **kw):
            self.db.tickets[t]["agent_id"] = "outro"
            return original(conn, t, *a, **kw)
        self.db.register_pid = _perdeu
        self.start_agent()
        with self.assertLogs("sss_scheduler", "ERROR"):
            self.run_loop(lambda: tid not in self.ag.executions and self.db.calls["own_sweep"] > 0)
        self.assertEqual(self.db.tickets[tid]["status"], "RUNNING", "nenhum status gravado pelo agente")

    def test_falha_no_proc_depois_do_spawn_e_spawn_error(self):
        tid = self.db.ticket(self.db.script("sleep 300\n"))
        original = os_platform.write_state
        def _grava(path, data):
            if path.endswith(executor.PROC):
                raise OSError(28, "No space left on device")
            return original(path, data)
        self.start_agent()
        with mock.patch.object(os_platform, "write_state", side_effect=_grava), \
                self.assertLogs("sss_scheduler", "ERROR"):
            self.run_loop(self.finished(tid))
        self.assertEqual(self.final(tid), ("FAILED", "SPAWN_ERROR", -4))
        self.assertEqual(self.db.calls["register_pid"], 0)
        self.assertIn("[SSS] falha ao iniciar: OSError (agente agente_t)", self._read_disk_log(tid))

    def test_reconciliacao_de_ticket_fora_do_mapa(self):
        sid = self.db.script("echo x\n")
        without_pid, with_pid = self.db.ticket(sid), self.db.ticket(sid)
        self.start_agent()
        for tid, pid in ((without_pid, None), (with_pid, 4242)):
            self.db.tickets[tid].update(status="RUNNING", agent_id="agente_t", process_id=pid)
        self.db.candidates = lambda *a: []
        self.run_loop(lambda: self.db.tickets[with_pid]["status"] == "FAILED"
                   and self.db.tickets[without_pid]["status"] == "PENDING")
        self.assertEqual(self.final(with_pid), ("FAILED", "ORPHAN_PROCESS", -2))


class TestLinkedEnvironments(_Base):
    """Etapa 2 (D5, D7): o vinculo relido a cada ciclo, sem reiniciar o agente."""

    def _lines(self, logs, text):
        return [x for x in logs.output if text in x]

    def test_sem_vinculo_fica_ocioso_e_entra_em_operacao_pela_releitura(self):
        self.db.linked = []
        tid = self.db.ticket(self.db.script("echo ok\n"))
        self.start_agent()
        self.assertEqual(self.db.registered_environments, "")
        self.run_loop(lambda: False, limit=0.4)
        self.assertEqual(self.db.tickets[tid]["status"], "PENDING", "ocioso: sem claim")
        self.assertEqual(self.db.calls["candidates"], 0)
        self.assertEqual(self.db.published, [], "lista vazia ja publicada no registro")
        self.db.linked = [AMB]
        with self.assertLogs("sss_scheduler", "INFO") as logs:
            self.run_loop(self.finished(tid))
        self.assertEqual(self.db.tickets[tid]["status"], "SUCCESS")
        self.assertEqual(self.db.published, [AMB], "regravada uma vez, quando mudou")
        self.assertTrue(self._lines(logs, "incluidos DEV"))

    def test_retirado_nao_recebe_claim_novo_e_o_que_roda_termina(self):
        ready = os.path.join(self.root, "pronto")
        release = os.path.join(self.root, "libera")
        running = self.db.ticket(self.db.script(
            "touch %s\nwhile [ ! -e %s ]; do sleep 0.05; done\n" % (ready, release)))
        self.start_agent()
        self.run_loop(lambda: os.path.exists(ready))
        self.db.linked = []
        waiting = self.db.ticket(self.db.script("echo novo\n"))
        with self.assertLogs("sss_scheduler", "WARNING") as logs:
            self.run_loop(lambda: self.db.published == [""], limit=5)
        self.assertTrue(self._lines(logs, "sem ambiente vinculado"))
        open(release, "w").close()
        self.run_loop(self.finished(running))
        self.assertEqual(self.db.tickets[running]["status"], "SUCCESS", "o que ja rodava termina")
        self.run_loop(lambda: False, limit=0.3)
        self.assertEqual(self.db.tickets[waiting]["status"], "PENDING", "sem claim novo")
        self.assertEqual(self.ag.claimable_environments, [])

    def test_credencial_ruim_no_ciclo_tira_do_claim_sem_derrubar(self):
        self.start_agent()
        self.db.environment["environment_user"] = "app_dev"  # usuario sem o token: par incompleto
        tid = self.db.ticket(self.db.script("echo ok\n"))
        with self.assertLogs("sss_scheduler", "INFO") as logs:
            for _ in range(4):
                self.ag._refresh_environments()
        errors = self._lines(logs, "ERROR:sss_scheduler:ambiente DEV fora do claim")
        self.assertEqual(len(errors), 1, "ERROR uma vez por mudanca")
        self.assertIn("credencial incompleta", errors[0])
        self.assertNotIn("app_dev", errors[0])
        self.assertEqual((self.ag.claimable_environments, self.ag.served_environments), ([], []))
        self.assertEqual(self.db.published, [""])
        self.run_loop(lambda: False, limit=0.3)
        self.assertEqual(self.db.tickets[tid]["status"], "PENDING")
        del self.db.environment["environment_user"]
        with self.assertLogs("sss_scheduler", "INFO") as logs:
            self.run_loop(self.finished(tid))
        self.assertTrue(self._lines(logs, "ambiente DEV com credencial valida: volta ao claim"))
        self.assertEqual(self.db.published, ["", AMB])

    def test_falha_na_releitura_mantem_a_ultima_lista(self):
        self.start_agent()
        self.db.failures["agent_environments"] = [_NetworkError(), _NetworkError()]
        with self.assertLogs("sss_scheduler", "INFO") as logs:
            for _ in range(2):
                self.ag._refresh_environments()
                self.assertEqual(self.ag.claimable_environments, [AMB], "lista mantida na falha")
                self.assertEqual(self.ag.served_environments, [AMB])
            self.ag._refresh_environments()
        self.assertEqual(len(self._lines(logs, "mantida a ultima lista")), 1, "WARN so na primeira")
        self.assertEqual(len(self._lines(logs, "releitura dos ambientes vinculados voltou")), 1)
        self.assertEqual(self.ag.claimable_environments, [AMB])
        self.assertEqual(self.db.published, [])

    def test_inativo_avisa_uma_vez_e_sai_do_claim(self):
        self.db.linked = [AMB, "HML"]
        self.start_agent()
        self.assertEqual(self.db.registered_environments, "DEV,HML")
        self.db.environment["active"] = "N"
        with self.assertLogs("sss_scheduler", "WARNING") as logs:
            for _ in range(3):
                self.ag._refresh_environments()
        self.assertEqual(len(self._lines(logs, "ambiente atendido DEV inativo")), 1)
        self.assertEqual(self.ag.claimable_environments, ["HML"])
        self.assertEqual(self.ag.served_environments, [AMB, "HML"], "inativo continua publicado")
        self.assertEqual(self.db.published, [], "lista efetiva nao mudou")

    def test_expurgos_usam_a_lista_efetiva(self):
        self.db.linked = [AMB, "HML"]
        self.start_agent(output_dir=self.root)
        self.db.linked = ["HML"]
        self.ag._refresh_environments()
        with mock.patch.object(sl.executor, "purge_expired_output_dirs", return_value=[]) as out, \
                mock.patch.object(sl.executor, "purge_expired_log_dirs", return_value=[]) as logs_purge:
            self.ag._purge_expired_output_dirs(force=True)
            self.ag._purge_expired_log_dirs(force=True)
        self.assertEqual(out.call_args[0][1], [log_paths.environment_dir("HML")])
        self.assertEqual(logs_purge.call_args[0][1], [log_paths.environment_dir("HML")])


class TestCycles(_Base):

    def test_heartbeat_sem_tickets_e_instante_de_referencia(self):
        self.start_agent()
        instants = []
        original = self.db.heartbeat
        def _hb(*a):
            instants.append(self.ag.clock())
            time_ = original(*a)
            return time_
        self.db.heartbeat = _hb
        self.run_loop(lambda: len(instants) >= 2)
        self.assertEqual(self.db.heartbeats[-1], [])
        self.assertLessEqual(self.ag.last_hb_ok, instants[-1], "R-09: o instante e o de antes do UPDATE")

    def test_registro_perdido_sai_com_codigo_proprio(self):
        self.start_agent()
        self.db.active_agent = False
        with self.assertLogs("sss_scheduler", "CRITICAL"):
            self.assertEqual(self.run_loop(lambda: False, limit=5), sl.EXIT_REGISTRATION_LOST)

    def test_disco_baixo_sem_claim(self):
        tid = self.db.ticket(self.db.script("echo x\n"))
        plat = _PlatDisk()
        self.start_agent(plat=plat, log_dir_min_free_mb=1024)
        with self.assertLogs("sss_scheduler", "WARNING") as logs:
            self.run_loop(lambda: False, limit=0.5)
        self.assertEqual(self.db.tickets[tid]["status"], "PENDING")
        self.assertEqual(self.db.calls["candidates"], 0)
        self.assertEqual(len([x for x in logs.output if "DISCO_LOG" in x]), 1, "uma vez por minuto")

    def test_pump_com_tres_tickets_verbosos(self):
        sid = self.db.script(self._WITH_CTX
                             + "i=0\nwhile [ $i -lt 400 ]; do echo \"linha $i $SSS_TICKET_ID xxxxxxxxxxxxxxxxxxxxxxxxxx\"; "
                             + "i=$((i+1)); done\n", max_par=5)
        tids = [self.db.ticket(sid) for _ in range(3)]
        self.start_agent()
        self.run_loop(lambda: all(self.finished(t)() for t in tids), limit=30)
        for t in tids:
            self.assertEqual(self._read_disk_log(t).count("linha "), 400)

    def test_parada_pelo_stop(self):
        ready = os.path.join(self.root, "pronto")
        tid = self.db.ticket(self.db.script("touch %s\nsleep 300\n" % ready))
        self.start_agent()
        self.run_loop(lambda: os.path.exists(ready))
        open(os.path.join(self.work, "sss-agente_t.stop"), "w").close()
        self.assertEqual(self.run_loop(lambda: False, limit=15), 0)
        self.assertEqual(self.final(tid), ("FAILED", "SHUTDOWN", -6))
        self.assertEqual(self.db.stopped_flag, "TERMINATE")
        self.assertFalse(os.path.exists(os.path.join(self.work, "sss-agente_t.stop")))

    def test_sem_banco_o_processo_segue_acompanhado(self):
        tid = self.db.ticket(self.db.script("sleep 300\n", timeout=1))
        self.start_agent()
        self.run_loop(lambda: self.db.tickets[tid]["process_id"] is not None)
        self.connection.down = True
        self.run_loop(lambda: self.ag.executions[tid].phase != sl._Item.RODANDO, limit=10)
        self.connection.down = False
        self.run_loop(self.finished(tid))
        self.assertEqual(self.final(tid), ("FAILED", "TIMEOUT", -3))


class _PlatDisk(object):
    def __getattr__(self, name):
        if name == "free_space_mb":
            return lambda path: 10
        return getattr(os_platform, name)


def _alive(pid):
    try:
        with open("/proc/%d/stat" % pid) as f:
            content = f.read()
    except OSError:
        return False
    return content[content.rindex(")") + 2:].split()[0] != "Z"


if __name__ == "__main__":
    unittest.main()
