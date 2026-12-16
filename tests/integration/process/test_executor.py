# -*- coding: utf-8 -*-
"""Testes do executor (README §8.4, §8.7; AGENTS §3.2 e §7.4; CR-007 R-01 a R-04, R-17; CR-008 R-01, R-26, R-36).

Spawn real (POSIX, DEV sem usuario de execucao) em diretorio temporario. As esperas deste arquivo sao so do
harness de teste (_esperar): o executor nunca espera. Todo processo e encerrado no tearDown pela mesma
maquina de estados (request_stop/advance_stop).
"""
from tests.support import _testenv  # noqa: F401

import collections
import datetime
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from sss.scheduler import env_builder
from sss.scheduler import executor
from sss.scheduler import upload_dirs_sync
from sss.core import params_compiler as pc
from sss.platform import path_guard
from sss.platform import os_platform
from sss.config.sss_config import Secrets

FAKE_AGENT = 2 ** 31 - 3
STARTED_AT = datetime.datetime(2026, 10, 16, 14, 5, 33)
SH = "/bin/sh"

_AgentStub = collections.namedtuple("_Agente", "agent_id child_locale env_passthrough")
_Cfg = collections.namedtuple("_Cfg", "agent")
_CfgSnap = collections.namedtuple("_CfgSnap", "search_path")  # CR-026: nomes no PATH do agente


def _wait(condition, deadline=10.0):
    """So do harness de teste."""
    limit = time.monotonic() + deadline
    while time.monotonic() < limit:
        if condition():
            return True
        time.sleep(0.02)
    return condition()


def _alive(pid):
    try:
        with open("/proc/%d/stat" % pid) as f:
            content = f.read()
    except OSError:
        return False
    return content[content.rindex(")") + 2:].split()[0] != "Z"


def _read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return ""


@unittest.skipIf(os.geteuid() == 0, "o agente nunca roda como root")
class _Base(unittest.TestCase):

    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="sss_exec_"))
        self.work = os.path.join(self.root, "work")
        self.logs = os.path.join(self.root, "logs")
        os.mkdir(self.work, 0o700)
        os.mkdir(self.logs, 0o750)
        self.execs = []
        self.extras = []

    def tearDown(self):
        for ex in self.execs:
            if ex.process is None:
                continue
            ex.phase = None if ex.phase == executor.PHASE_END else ex.phase
            executor.request_stop(ex, time.monotonic(), grace_s=0)
            _wait(lambda: executor.advance_stop(ex, time.monotonic()), 5)
            if ex.process.popen is not None:
                ex.process.popen.wait(5)
        for p in self.extras:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except OSError:
                pass
            p.wait()
        for current, dirs, _arqs in os.walk(self.root):
            for d in dirs:
                os.chmod(os.path.join(current, d), 0o700)
        shutil.rmtree(self.root, ignore_errors=True)

    def start(self, command, ticket_id=1, argv=None, env=None, label=None):
        wd = executor.prepare_directory(self.work, ticket_id)
        fd, _partial = executor.open_log(self.logs, "DEV", "Teste Script", STARTED_AT, ticket_id)
        ex = executor.start(ticket_id, argv or [SH, "-c", command], fd, env or {"PATH": "/usr/bin:/bin"}, wd,
                              os_platform.DEFAULT_RLIMITS, label or "SSS-srv-01-%d" % ticket_id)
        self.execs.append(ex)
        return ex

    def dir_log(self):
        return os.path.join(self.logs, "dev", "teste_script", "2026", "10", "16", "14", "05")

    def until_exit(self, ex, deadline=10):
        self.assertTrue(_wait(lambda: executor.check(ex) is not None, deadline), "o script nao terminou")
        return ex.returncode

    def stop(self, ex, grace_s=1, deadline=10):
        """Ciclo do laco do daemon: cada chamada volta logo; o harness so repete ate o grupo acabar."""
        start = time.monotonic()
        executor.request_stop(ex, time.monotonic(), grace_s=grace_s)
        self.assertLess(time.monotonic() - start, 0.5)

        def _passo():
            t = time.monotonic()
            end = executor.advance_stop(ex, time.monotonic())
            self.assertLess(time.monotonic() - t, 0.5, "avancar_encerramento nao pode bloquear")
            return end
        self.assertTrue(_wait(_passo, deadline), "o grupo nao acabou")
        return time.monotonic() - start


class TestLogAndOutput(_Base):

    def test_log_por_minuto_rename_e_permissoes(self):
        old = os.umask(0o077)
        try:
            ex = self.start("echo ola")
        finally:
            os.umask(old)
        self.assertEqual(self.until_exit(ex), 0)
        final = os.path.join(self.dir_log(), "ticket_1_%d.log" % ex.pid)
        self.assertEqual(ex.log_path, final)
        self.assertEqual(_read(final), "ola\n")
        self.assertFalse(os.path.exists(os.path.join(self.dir_log(), "ticket_1.log.parcial")), "rename atomico")
        self.assertEqual(os.stat(final).st_mode & 0o777, 0o600)
        dir_value = self.logs
        for level in ("dev", "teste_script", "2026", "10", "16", "14", "05"):
            dir_value = os.path.join(dir_value, level)
            self.assertEqual(os.stat(dir_value).st_mode & 0o777, 0o750, dir_value)
        self.stop(ex)

    def test_log_com_o_excl(self):
        fd, path = executor.open_log(self.logs, "DEV", "Teste Script", STARTED_AT, 9)
        try:
            with self.assertRaises(FileExistsError):
                executor.open_log(self.logs, "DEV", "Teste Script", STARTED_AT, 9)
        finally:
            executor._open_logs.pop(fd, None)
            os.close(fd)
        self.assertTrue(path.endswith("/ticket_9.log.parcial"))

    def test_saida_de_2_mb_sem_travar(self):
        ex = self.start("head -c 2097152 /dev/zero | tr '\\000' a")
        self.assertEqual(self.until_exit(ex, 20), 0)
        self.assertEqual(os.path.getsize(ex.log_path), 2097152)
        self.stop(ex)

    def test_abrir_log_exige_ambiente(self):
        for empty in (None, "", "INTERNAL"):
            with self.assertRaises(ValueError):
                executor.open_log(self.logs, empty, "Teste Script", STARTED_AT, 30)
        self.assertEqual(os.listdir(self.logs), [], "nada criado sem ambiente")

    def test_stdin_nulo(self):
        ex = self.start("cat; echo fim")
        self.assertEqual(self.until_exit(ex), 0)
        self.assertEqual(_read(ex.log_path), "fim\n")
        self.stop(ex)


class TestStop(_Base):

    def test_neto_morre_com_o_principal_ja_terminado(self):
        grandchild = os.path.join(self.root, "neto.pid")
        ex = self.start("sleep 300 & echo $! > %s" % grandchild)
        self.assertEqual(self.until_exit(ex), 0)
        pid_grandchild = int(_read(grandchild).strip())
        self.assertTrue(_alive(pid_grandchild))
        with self.assertLogs("sss_scheduler", "WARNING") as logs:
            self.stop(ex)
        self.assertIn("NETOS_ENCERRADOS", logs.output[0])
        self.assertTrue(_wait(lambda: not _alive(pid_grandchild)))

    def test_neto_morre_com_o_principal_vivo(self):
        grandchild = os.path.join(self.root, "neto.pid")
        ex = self.start("sleep 300 & echo $! > %s; sleep 300" % grandchild)
        self.assertTrue(_wait(lambda: _read(grandchild).strip().isdigit()))
        pid_grandchild = int(_read(grandchild).strip())
        self.stop(ex)
        self.assertFalse(_alive(ex.pid))
        self.assertTrue(_wait(lambda: not _alive(pid_grandchild)))
        self.assertEqual(executor.check(ex), -signal.SIGTERM)

    def test_grupo_que_ignora_sigterm_morre_dentro_de_grace_mais_1(self):
        ready = os.path.join(self.root, "pronto")
        ex = self.start("trap '' TERM; touch %s; sleep 300 & sleep 300" % ready)
        self.assertTrue(_wait(lambda: os.path.exists(ready)))
        duration = self.stop(ex, grace_s=1, deadline=5)
        self.assertLess(duration, 2.0)
        self.assertEqual(ex.phase, executor.PHASE_END)
        self.assertEqual(executor.check(ex), -signal.SIGKILL)

    def test_timeout_pelo_laco(self):
        ex = self.start("sleep 300")
        limit = time.monotonic() + 0.3
        # Laco do daemon: verificar a cada volta; passou do tempo, pede o encerramento.
        while executor.check(ex) is None and ex.phase is None:
            if time.monotonic() >= limit:
                executor.request_stop(ex, time.monotonic(), grace_s=1)
            time.sleep(0.02)
        self.assertTrue(_wait(lambda: executor.advance_stop(ex, time.monotonic())))
        self.assertEqual(executor.check(ex), -signal.SIGTERM)

    def test_avancar_sem_pedido(self):
        ex = self.start("sleep 300")
        with self.assertRaises(RuntimeError):
            executor.advance_stop(ex, time.monotonic())

    def test_sem_identidade_nao_recebe_sinal_e_termina_a_maquina(self):
        # Revisao F8.0-F8.2 (A2): ORFAO_SEM_IDENTIDADE nao fica preso em KILL; a pasta e preservada.
        ex = self.start("sleep 300", ticket_id=40)
        ex.process.no_identity = True
        with self.assertLogs("sss_scheduler", "WARNING") as logs:
            executor.request_stop(ex, time.monotonic(), grace_s=0)
        self.assertIn("ORFAO_SEM_IDENTIDADE", logs.output[0])
        self.assertTrue(ex.no_identity)
        self.assertTrue(executor.advance_stop(ex, time.monotonic() + 100))
        self.assertTrue(_alive(ex.pid), "nenhum sinal enviado")
        with self.assertRaises(RuntimeError):
            executor.clean(ex)
        self.assertTrue(os.path.isdir(ex.work_dir_ticket), "pasta preservada (CR-008, R-26)")
        ex.process.no_identity = False
        ex.phase = None

    def test_grupo_que_nao_morre_gera_erro_uma_vez(self):
        # Revisao F8.0-F8.2 (M3): grupo vivo depois do SIGKILL e de mais um prazo.
        ex = self.start("sleep 300", ticket_id=41)
        with mock.patch.object(os_platform, "group_alive", return_value=True), \
                mock.patch.object(os_platform, "signal_group", return_value=True):
            executor.request_stop(ex, 0.0, grace_s=2)
            self.assertFalse(executor.advance_stop(ex, 2.0))
            self.assertEqual(ex.phase, executor.PHASE_KILL)
            self.assertFalse(executor.advance_stop(ex, 3.0))
            self.assertFalse(ex.stuck)
            with self.assertLogs("sss_scheduler", "ERROR") as logs:
                self.assertFalse(executor.advance_stop(ex, 4.0))
                self.assertFalse(executor.advance_stop(ex, 9.0))
        self.assertEqual(len(logs.output), 1)
        self.assertIn("GRUPO_NAO_ENCERRA", logs.output[0])
        self.assertTrue(ex.stuck)
        ex.phase = None

    def test_traduzir_retorno(self):
        self.assertEqual(executor.translate_return(0, "LINUX"), ("SUCCESS", "EXIT_OK", 0))
        self.assertEqual(executor.translate_return(3, "LINUX"), ("FAILED", "EXIT_ERROR", 3))
        self.assertEqual(executor.translate_return(-9, "UNIX"), ("FAILED", "KILLED_SIGNAL", 137))
        self.assertEqual(executor.translate_return(-15, "LINUX"), ("FAILED", "KILLED_SIGNAL", 143))
        with self.assertRaises(ValueError):
            executor.translate_return(0, "WINDOWS")


class TestLocalState(_Base):

    def test_marcadores_spawn_proc_result(self):
        original = os_platform.start_process
        seen = {}

        def _confere(spec, log_fd):
            wd = os.path.join(self.work, "ticket_3")
            seen["spawn"] = os_platform.read_state(os.path.join(wd, executor.SPAWN))
            seen["proc"] = os.path.exists(os.path.join(wd, executor.PROC))
            seen["spec"] = spec
            return original(spec, log_fd)

        with mock.patch.object(os_platform, "start_process", side_effect=_confere):
            ex = self.start("sleep 300", ticket_id=3)
        self.assertEqual(seen["spawn"]["ticket_id"], 3)
        self.assertNotIn("exec_user", seen["spawn"], "CR-032 (D7): sem usuario de execucao")
        self.assertIn("monotonic", seen["spawn"])
        self.assertFalse(seen["proc"], ".sss_proc so depois do Popen")
        self.assertEqual(seen["spec"]["cwd"], os.path.join(self.work, "ticket_3", "exec"))
        proc = os_platform.read_state(os.path.join(ex.work_dir_ticket, executor.PROC))
        self.assertEqual(proc, {"ticket_id": 3, "pid": ex.pid, "pgid": ex.pid, "process_start": ex.identity})
        self.assertIsNotNone(ex.identity)
        self.stop(ex)
        self.assertFalse(os.path.exists(os.path.join(ex.work_dir_ticket, executor.RESULT)))
        executor.record_result(ex, "FAILED", "TIMEOUT", -3)
        self.assertEqual(os_platform.read_state(os.path.join(ex.work_dir_ticket, executor.RESULT)),
                         {"ticket_id": 3, "status": "FAILED", "status_reason": "TIMEOUT", "return_code": -3})
        executor.clean(ex)
        self.assertFalse(os.path.exists(ex.work_dir_ticket))

    def test_diretorio_com_marcador_e_preservado(self):
        wd = os.path.join(self.work, "ticket_5")
        for marker in executor.MARKERS:
            os.makedirs(wd, exist_ok=True)
            with open(os.path.join(wd, marker), "w") as f:
                f.write("{}")
            for startup in (False, True):
                with self.assertRaises(executor.PreservedDirectory):
                    executor.prepare_directory(self.work, 5, startup_concluido=startup)
            self.assertTrue(os.path.exists(os.path.join(wd, marker)), "rastro nunca apagado")
            os.unlink(os.path.join(wd, marker))

    def test_diretorio_sem_marcador_so_apos_startup(self):
        wd = os.path.join(self.work, "ticket_6")
        os.makedirs(os.path.join(wd, "exec"))
        with open(os.path.join(wd, "exec", "velho.txt"), "w") as f:
            f.write("x")
        with self.assertRaises(executor.PreservedDirectory):
            executor.prepare_directory(self.work, 6)
        self.assertTrue(os.path.exists(os.path.join(wd, "exec", "velho.txt")))
        with self.assertLogs("sss_scheduler", "WARNING"):
            self.assertEqual(executor.prepare_directory(self.work, 6, startup_concluido=True), wd)
        self.assertEqual(sorted(os.listdir(wd)), ["tmp"])
        self.assertEqual(os.stat(wd).st_mode & 0o777, 0o700)
        self.assertEqual(os.stat(os.path.join(wd, "tmp")).st_mode & 0o777, 0o700)

    def test_diretorio_que_e_link_e_preservado(self):
        outside = os.path.join(self.root, "fora")
        os.mkdir(outside)
        os.symlink(outside, os.path.join(self.work, "ticket_8"))
        with self.assertRaises(executor.PreservedDirectory):
            executor.prepare_directory(self.work, 8, startup_concluido=True)
        self.assertTrue(os.path.isdir(outside))

    def test_limpar_com_grupo_vivo_recusa(self):
        ex = self.start("sleep 300", ticket_id=4)
        with self.assertRaises(RuntimeError):
            executor.clean(ex)
        self.assertTrue(os.path.isdir(ex.work_dir_ticket))
        self.stop(ex)
        executor.clean(ex)
        self.assertFalse(os.path.exists(ex.work_dir_ticket))


class TestSpawnFailures(_Base):

    def test_falha_no_proc_depois_do_popen_real(self):
        grandchild = os.path.join(self.root, "neto.pid")
        original = os_platform.write_state

        def _grava(path, data):
            if path.endswith(executor.PROC):
                raise OSError(28, "No space left on device")
            return original(path, data)

        with mock.patch.object(os_platform, "write_state", side_effect=_grava), \
                self.assertLogs("sss_scheduler", "ERROR"):
            ex = self.start("sleep 300 & echo $! > %s; sleep 300" % grandchild, ticket_id=7)
        self.assertTrue(ex.failed_after_spawn)
        self.assertEqual(ex.spawn_error_info, "OSError")
        self.assertIn(ex.phase, (executor.PHASE_TERM, executor.PHASE_END), "encerramento ja iniciado")
        self.assertFalse(os.path.exists(os.path.join(ex.work_dir_ticket, executor.PROC)))
        # Acompanhada no mapa local ate o grupo acabar (SIGKILL quando o prazo vence).
        self.assertTrue(_wait(lambda: executor.advance_stop(ex, time.monotonic() + 60)))
        self.assertFalse(_alive(ex.pid))
        if _read(grandchild).strip().isdigit():
            self.assertTrue(_wait(lambda: not _alive(int(_read(grandchild).strip()))))
        self.assertIn("[SSS] falha ao iniciar: OSError (agente srv-01)", _read(ex.log_path))

    def test_falha_antes_do_spawn_fecha_e_renomeia_o_log(self):
        # Revisao F8.0-F8.2 (M2): falha entre open_log e iniciar (ex.: env_builder).
        fd, partial = executor.open_log(self.logs, "DEV", "Teste Script", STARTED_AT, 42)
        with self.assertLogs("sss_scheduler", "ERROR"):
            ex = executor.failure_before_spawn(fd, 42, ValueError("x"), "SSS-srv-01-42")
        self.assertEqual(ex.spawn_error_info, "ValueError")
        self.assertNotIn(fd, executor._open_logs)
        with self.assertRaises(OSError):
            os.fstat(fd)
        self.assertFalse(os.path.exists(partial))
        self.assertEqual(_read(os.path.join(self.dir_log(), "ticket_42_0.log")),
                         "[SSS] falha ao iniciar: ValueError (agente srv-01)\n")

    def test_excecao_que_nao_e_oserror_vira_spawn_error(self):
        error = UnicodeEncodeError("utf-8", "x", 0, 1, "surrogates not allowed")
        with mock.patch.object(os_platform, "start_process", side_effect=error), \
                self.assertLogs("sss_scheduler", "ERROR"):
            ex = self.start("echo nunca", ticket_id=12, label="SSS-srv-linux-prod-01-12")
        self.assertTrue(ex.spawn_error)
        self.assertFalse(ex.failed_after_spawn)
        self.assertIsNone(ex.process)
        self.assertEqual(ex.spawn_error_info, "UnicodeEncodeError")
        final = os.path.join(self.dir_log(), "ticket_12_0.log")
        self.assertEqual(ex.log_path, final)
        self.assertEqual(_read(final), "[SSS] falha ao iniciar: UnicodeEncodeError (agente srv-linux-prod-01)\n")
        self.assertFalse(os.path.exists(os.path.join(self.dir_log(), "ticket_12.log.parcial")))

    def test_falha_no_marcador_de_spawn_nao_inicia(self):
        with mock.patch.object(os_platform, "write_state", side_effect=PermissionError(13, "negado")), \
                mock.patch.object(os_platform, "start_process") as starts, \
                self.assertLogs("sss_scheduler", "ERROR"):
            ex = self.start("echo nunca", ticket_id=13)
        starts.assert_not_called()
        self.assertEqual(ex.spawn_error_info, "PermissionError")
        self.assertTrue(ex.log_path.endswith("ticket_13_0.log"))

    def test_fase2_expurgo_work_dir_respeita_retencao_e_ativos(self):
        """Fase 2: expurga apenas ticket_<id> concluidos antigos; ignora ativos e em execucao."""
        old_dir = executor.prepare_directory(self.work, 101)
        os_platform.write_state(os.path.join(old_dir, executor.SPAWN), {"ticket_id": 101})
        os_platform.write_state(os.path.join(old_dir, executor.RESULT), {"ticket_id": 101, "status": "SUCCESS"})
        os_platform.write_text_restricted(os.path.join(old_dir, "sss_context.env"), "SSS_TICKET_ID='101'\n")

        recent_dir = executor.prepare_directory(self.work, 102)
        os_platform.write_state(os.path.join(recent_dir, executor.SPAWN), {"ticket_id": 102})
        os_platform.write_state(os.path.join(recent_dir, executor.RESULT), {"ticket_id": 102, "status": "SUCCESS"})

        inflight_dir = executor.prepare_directory(self.work, 103)
        os_platform.write_state(os.path.join(inflight_dir, executor.SPAWN), {"ticket_id": 103})

        active_dir = executor.prepare_directory(self.work, 104)
        os_platform.write_state(os.path.join(active_dir, executor.SPAWN), {"ticket_id": 104})
        os_platform.write_state(os.path.join(active_dir, executor.RESULT), {"ticket_id": 104, "status": "SUCCESS"})

        now_wall = time.time()
        old_ts = now_wall - (400 * 86400)
        for p in (old_dir, os.path.join(old_dir, executor.RESULT), inflight_dir,
                  active_dir, os.path.join(active_dir, executor.RESULT)):
            os.utime(p, (old_ts, old_ts))

        removed = executor.purge_expired_work_dirs(
            self.work, retention_days=365, now_wall=now_wall, active_ticket_ids=(104,)
        )
        self.assertEqual(removed, [101])
        self.assertFalse(os.path.exists(old_dir))
        self.assertTrue(os.path.isdir(recent_dir), "recente preservado")
        self.assertTrue(os.path.isdir(inflight_dir), ".sss_spawn sem .sss_result preservado")
        self.assertTrue(os.path.isdir(active_dir), "ativo em memoria preservado")


class TestSnapshotV4(_Base):

    def setUp(self):
        _Base.setUp(self)
        self.base = os.path.join(self.root, "scripts")
        os.makedirs(os.path.join(self.base, "faturamento"))
        self.script = os.path.join(self.base, "faturamento", "carga.py")
        with open(self.script, "w") as f:
            f.write(
                "import json, os, shlex, sys\n"
                "def load_sss_context():\n"
                "    cf = os.environ.get('SSS_CONTEXT_FILE')\n"
                "    if not cf or not os.path.isfile(cf):\n"
                "        return {}\n"
                "    ctx = {}\n"
                "    with open(cf, 'r', encoding='utf-8') as fh:\n"
                "        for line in fh:\n"
                "            line = line.strip()\n"
                "            if not line or line.startswith('#') or '=' not in line:\n"
                "                continue\n"
                "            k, v = line.split('=', 1)\n"
                "            t = shlex.split(v)\n"
                "            ctx[k.strip()] = t[0] if t else ''\n"
                "    return ctx\n"
                "ctx = load_sss_context()\n"
                "json.dump([os.getcwd(), ctx.get('SSS_SCRIPT_DIR'), os.environ.get('HOME'),\n"
                "           sys.flags.isolated, sys.argv[1:],\n"
                "           dict((k, v) for k, v in os.environ.items() if k.startswith('SSS_')),\n"
                "           ctx],\n"
                "          open('saida.json', 'w'))\n"
            )
        os.chmod(self.script, 0o444)
        os.chmod(os.path.join(self.base, "faturamento"), 0o555)
        os.chmod(self.base, 0o555)

    def test_argv_do_snapshot_e_sss_context_env(self):
        snap_js = json.dumps({
            "version": 5, "script_id": 12, "script_name": "Carga Faturas",
            "interpreter": "PYTHON3", "path_file": self.script, "param_type": "NAMED",
            "args": ["--data", "2026-10-13"],
            "answers": {"data": "2026-10-13", "token_api": "segredo-super-123"},
            "sensitive": ["token_api"], "compiled_at": "2026-10-13 10:47:00",
        }, ensure_ascii=False, sort_keys=True)
        # Snapshot v5: PYTHON3 vira python3 do PATH do agente sem -I (default); sensitive vai em SSS_PARAM_*.
        python3 = os.path.join(os.path.dirname(sys.executable), "python3")
        snap, argv, script_real = pc.validate_snapshot(
            snap_js, _CfgSnap(os.path.dirname(sys.executable))
        )
        self.assertEqual(argv, [python3, script_real, "--data", "2026-10-13"])
        wd = executor.prepare_directory(self.work, 21)
        cfg = _Cfg(_AgentStub("srv-01", "C.UTF-8", ()))
        fd, partial = executor.open_log(
            self.logs, "DEV", snap["script_name"], STARTED_AT, 21, snap["script_id"]
        )
        ticket = {
            "id": 21, "environment": "DEV", "schedule_id": 5, "parent_ticket_id": None,
            "priority": 3, "requested_by": "op.prod",
            "started_at": STARTED_AT, "scheduled_at": STARTED_AT,
        }
        with self.assertLogs("sss_scheduler", "WARNING"):
            env, ctx_vars = env_builder.build(
                cfg, Secrets("x" * 8, None, {}), ticket,
                {"name": "DEV", "connection": None, "description": "Desenvolvimento"},
                script_real, wd, {}, os_platform.NAME, snapshot=snap,
                schedule={"name": "Diario DEV", "recurrence_type": "DAILY"},
                log_path=partial, timeout_sec=60, hostname="host-dev", version="t",
            )
        ctx_text = env_builder.format_context(ctx_vars)
        ex = executor.start(
            21, argv, fd, env, wd, os_platform.DEFAULT_RLIMITS, "SSS-srv-01-21",
            context_content=ctx_text,
        )
        self.execs.append(ex)
        ctx_path = os.path.join(wd, "sss_context.env")
        self.assertTrue(os.path.isfile(ctx_path))
        self.assertEqual(os.stat(ctx_path).st_mode & 0o777, 0o600)
        self.assertEqual(self.until_exit(ex), 0, _read(ex.log_path))
        cwd = os.path.join(wd, "exec")
        with open(os.path.join(cwd, "saida.json")) as f:
            output = json.load(f)
        self.assertEqual(output[:5], [cwd, os.path.dirname(script_real), cwd, 0, ["--data", "2026-10-13"]])
        # os.environ do filho leva apenas SSS_CONTEXT_FILE e SSS_PARAM_* (sem antigos SSS_*).
        sss_env = output[5]
        self.assertEqual(sss_env, {
            "SSS_CONTEXT_FILE": ctx_path,
            "SSS_PARAM_TOKEN_API": "segredo-super-123",
        })
        # sss_context.env traz metadados e nao contem segredos nem parametros comuns.
        sss_ctx = output[6]
        self.assertEqual((sss_ctx["SSS_TICKET_ID"], sss_ctx["SSS_EXECUTION_TYPE"], sss_ctx["SSS_RECURRENCE"]),
                         ("21", "AGENDADA", "DAILY"))
        self.assertEqual(sss_ctx["SSS_REQUESTED_BY"], "op.prod")
        self.assertEqual((sss_ctx["SSS_ENVIRONMENT"], sss_ctx["SSS_ENVIRONMENT_DESCRIPTION"]),
                         ("DEV", "Desenvolvimento"))
        self.assertEqual(sss_ctx["SSS_STARTED_AT"], "2026-10-16 14:05:33")
        self.assertEqual(sss_ctx["SSS_SCRIPT_FILE"], script_real)
        self.assertEqual(os.path.join(sss_ctx["SSS_LOG_DIR"], sss_ctx["SSS_LOG_FILE"]), partial)
        self.assertEqual(os.path.dirname(ex.log_path), sss_ctx["SSS_LOG_DIR"])
        self.assertTrue(ex.log_path.startswith(os.path.join(self.logs, "dev", "carga_faturas", "2026")))
        self.assertNotIn("SSS_PARAM_TOKEN_API", _read(ctx_path))
        self.assertNotIn("segredo-super-123", _read(ctx_path))
        self.stop(ex)
        executor.clean(ex)
        self.assertFalse(os.path.exists(ctx_path), "sss_context.env removido na limpeza do ticket")

    def test_shell_source_sss_context_com_shlex_quote_seguro(self):
        snap = {
            "version": 7, "script_id": 15, "script_name": "Shell Seguro",
            "interpreter": "sh", "path_file": self.script, "param_type": "NONE",
            "args": [], "answers": {"tok": "sec-abc"}, "sensitive": ["tok"],
        }
        wd = executor.prepare_directory(self.work, 22)
        cfg = _Cfg(_AgentStub("srv-01", "C.UTF-8", ()))
        fd, partial = executor.open_log(self.logs, "DEV", "Shell Seguro", STARTED_AT, 22, 15)
        ticket = {
            "id": 22, "environment": "DEV", "schedule_id": 9, "priority": 2,
            "requested_by": "op.prod", "started_at": STARTED_AT, "scheduled_at": STARTED_AT,
        }
        tricky_desc = "Obs $HOME `id` 'aspas' \"duplas\""
        with self.assertLogs("sss_scheduler", "WARNING"):
            env, ctx_vars = env_builder.build(
                cfg, Secrets("x" * 8, None, {}), ticket,
                {"name": "DEV", "connection": None, "description": tricky_desc},
                self.script, wd, {}, os_platform.NAME, snapshot=snap,
                schedule={"name": "Regra $USER `echo x`", "recurrence_type": "DAILY"},
                log_path=partial,
            )
        shell_cmd = (
            'if [ -n "${SSS_TICKET_ID:-}" ]; then echo VAZOU; fi\n'
            'if [ -n "${SSS_CONTEXT_FILE:-}" ] && [ -f "$SSS_CONTEXT_FILE" ]; then '
            'set -a; . "$SSS_CONTEXT_FILE"; set +a; fi\n'
            'printf "DESC=%s|SCHED=%s|REQ=%s|TOK=%s\\n" '
            '"$SSS_ENVIRONMENT_DESCRIPTION" "$SSS_SCHEDULE_NAME" "$SSS_REQUESTED_BY" "$SSS_PARAM_TOK"\n'
        )
        ex = executor.start(
            22, [SH, "-c", shell_cmd], fd, env, wd, os_platform.DEFAULT_RLIMITS, "SSS-srv-01-22",
            context_content=env_builder.format_context(ctx_vars),
        )
        self.execs.append(ex)
        self.assertEqual(self.until_exit(ex), 0)
        log_text = _read(ex.log_path)
        self.assertNotIn("VAZOU", log_text)
        self.assertIn("DESC=%s|SCHED=Regra $USER `echo x`|REQ=op.prod|TOK=sec-abc\n" % tricky_desc,
                      log_text)
        self.stop(ex)

    def test_falha_gravar_context_antes_do_spawn_nao_grava_marcador(self):
        wd = executor.prepare_directory(self.work, 23)
        fd, _ = executor.open_log(self.logs, "DEV", "Teste", STARTED_AT, 23)
        with mock.patch.object(os_platform, "write_text_restricted", side_effect=OSError("disk full")):
            ex = executor.start(
                23, [SH, "-c", "echo nao_roda"], fd, {"PATH": "/usr/bin:/bin"}, wd,
                os_platform.DEFAULT_RLIMITS, "SSS-srv-01-23", context_content="SSS_TICKET_ID='23'\n",
            )
        self.assertTrue(ex.spawn_error)
        self.assertFalse(ex.failed_after_spawn)
        self.assertFalse(os.path.exists(os.path.join(wd, executor.SPAWN)))

    def test_child_umask_0027_e_import_local_sem_flag_isolado(self):
        # Valida umask 0027 padrao (arquivo 0640, sss_context.env continua 0600) e import de modulo vizinho.
        mod_dir = os.path.join(self.base, "mod_local")
        os.chmod(self.base, 0o755)
        os.makedirs(mod_dir)
        helper_py = os.path.join(mod_dir, "helper_local.py")
        main_py = os.path.join(mod_dir, "main_script.py")
        with open(helper_py, "w", encoding="utf-8") as f:
            f.write("VALOR = 'IMPORT_LOCAL_OK'\n")
        with open(main_py, "w", encoding="utf-8") as f:
            f.write(
                "import helper_local\n"
                "with open('gerado.txt', 'w') as out:\n"
                "    out.write(helper_local.VALOR)\n"
                "print(helper_local.VALOR)\n"
            )
        os.chmod(helper_py, 0o444)
        os.chmod(main_py, 0o444)
        os.chmod(mod_dir, 0o555)
        os.chmod(self.base, 0o555)

        wd = executor.prepare_directory(self.work, 24)
        fd, _ = executor.open_log(self.logs, "DEV", "ModLocal", STARTED_AT, 24)
        ex = executor.start(
            24, [sys.executable, main_py], fd, {"PATH": "/usr/bin:/bin"}, wd,
            os_platform.DEFAULT_RLIMITS, "SSS-srv-01-24",
            context_content="SSS_TICKET_ID='24'\n",
        )
        self.execs.append(ex)
        self.assertEqual(self.until_exit(ex), 0)
        self.assertIn("IMPORT_LOCAL_OK", _read(ex.log_path))
        gen_mode = stat.S_IMODE(os.stat(os.path.join(wd, "exec", "gerado.txt")).st_mode)
        ctx_mode = stat.S_IMODE(os.stat(os.path.join(wd, "sss_context.env")).st_mode)
        self.assertEqual(gen_mode, 0o640)
        self.assertEqual(ctx_mode, 0o600)
        self.stop(ex)

    def test_oito_processos_paralelos_leem_upload_dirs_file_durante_sync_atomica(self):
        agent_dir = os.path.dirname(self.work)
        shared_a = os.path.join(self.root, "sh_a")
        shared_b = os.path.join(self.root, "sh_b")
        os.makedirs(shared_a, 0o755)
        os.makedirs(shared_b, 0o755)
        res = upload_dirs_sync.sync_upload_dirs_file(
            agent_dir,
            [{"code": "ALPHA", "path": shared_a}],
            max_backups=5,
        )
        self.assertIsNone(res.error)
        ud_file = res.file_path

        py_script = os.path.join(self.base, "read_parallel.py")
        os.chmod(self.base, 0o755)
        util_dir = os.path.join(_testenv.APP_DIR, "scripts_ambiente", "utilitarios")
        with open(py_script, "w", encoding="utf-8") as f:
            f.write(
                "import sys\n"
                "sys.path.insert(0, %r)\n"
                "import sss_context\n"
                "ctx = sss_context.load_sss_context()\n"
                "assert ctx.get('SSS_TICKET_ID'), ctx\n"
                "assert ctx.get('SSS_UPLOAD_DIRS_FILE') == %r, ctx\n"
                "assert 'SSS_UPLOAD_DIRS' in ctx and ctx['SSS_UPLOAD_DIRS'], ctx\n"
                "print('PY_OK:' + ctx['SSS_TICKET_ID'] + ':' + ctx['SSS_UPLOAD_DIRS'])\n"
                % (util_dir, ud_file)
            )
        os.chmod(py_script, 0o444)
        os.chmod(self.base, 0o555)

        cfg = _Cfg(_AgentStub("agente0001", "C.UTF-8", ()))
        execs = []
        for idx in range(8):
            tid = 300 + idx
            wd = executor.prepare_directory(self.work, tid)
            fd, partial = executor.open_log(self.logs, "DEV", "Paralelo", STARTED_AT, tid, 15)
            snap = {
                "version": 7, "script_id": 15, "script_name": "Paralelo",
                "interpreter": "sh" if idx % 2 == 0 else "python3",
                "path_file": self.script if idx % 2 == 0 else py_script,
                "param_type": "NONE", "args": [], "answers": {}, "sensitive": [],
            }
            ticket = {
                "id": tid, "environment": "DEV", "priority": 2,
                "requested_by": "op.prod", "started_at": STARTED_AT,
            }
            env, ctx_vars = env_builder.build(
                cfg, Secrets("x" * 8, None, {}), ticket,
                {"name": "DEV", "connection": None, "description": "Dev"},
                self.script if idx % 2 == 0 else py_script,
                wd, {}, os_platform.NAME, snapshot=snap, log_path=partial,
                upload_dirs_file=ud_file,
            )
            if idx % 2 == 0:
                sh_cmd = (
                    'set -e\n'
                    '. "$SSS_CONTEXT_FILE"\n'
                    'if [ -n "${SSS_UPLOAD_DIRS_FILE:-}" ] && [ -f "$SSS_UPLOAD_DIRS_FILE" ]; '
                    'then . "$SSS_UPLOAD_DIRS_FILE"; . "$SSS_CONTEXT_FILE"; fi\n'
                    '[ -n "${SSS_UPLOAD_DIRS:-}" ]\n'
                    'echo "SH_OK:${SSS_TICKET_ID}:${SSS_UPLOAD_DIRS}"\n'
                )
                argv = [SH, "-c", sh_cmd]
            else:
                argv = [sys.executable, py_script]
            ex = executor.start(
                tid, argv, fd, env, wd, os_platform.DEFAULT_RLIMITS, "SSS-agente0001-%d" % tid,
                context_content=env_builder.format_context(ctx_vars),
            )
            self.execs.append(ex)
            execs.append((tid, idx % 2 == 0, ex))

        # Atualiza atomicamente upload_dirs.env enquanto os filhos estao sendo processados.
        upload_dirs_sync.sync_upload_dirs_file(
            agent_dir,
            [{"code": "ALPHA", "path": shared_a}, {"code": "BETA", "path": shared_b}],
            max_backups=5,
        )
        for tid, is_sh, ex in execs:
            self.assertEqual(self.until_exit(ex), 0, _read(ex.log_path))
            log_text = _read(ex.log_path)
            marker = ("SH_OK:%d:" if is_sh else "PY_OK:%d:") % tid
            self.assertIn(marker, log_text)
            self.stop(ex)


class TestSource(unittest.TestCase):

    def test_examples_consume_params_csv(self):
        with tempfile.TemporaryDirectory() as root:
            csv_path = os.path.join(root, "params.csv")
            context_path = os.path.join(root, "sss_context.env")
            content = env_builder.format_params_csv([
                {"id": 1, "group_code": "A", "sort_order": 2, "val_01": '"valor"'}
            ])
            with open(csv_path, "w", encoding="utf-8") as handle:
                handle.write(content)
            with open(context_path, "w", encoding="utf-8") as handle:
                handle.write(env_builder.format_context({"SSS_PARAMS_CSV": csv_path}))
            env = dict(os.environ, SSS_CONTEXT_FILE=context_path)
            base = os.path.join(_testenv.APP_DIR, "scripts_ambiente", "diagnostico")
            python_output = subprocess.check_output(
                [sys.executable, os.path.join(base, "params_csv.py")], env=env
            ).decode("utf-8")
            shell_output = subprocess.check_output(
                [SH, os.path.join(base, "params_csv.sh")], env=env
            ).decode("utf-8")
            self.assertEqual(python_output, 'A 2 "valor"\n')
            self.assertEqual(shell_output, "1\n")

    def test_executor_sem_espera_pipe_shell_ou_environ(self):
        with open(executor.__file__, encoding="utf-8") as f:
            source = f.read()
        for forbidden in ("time.sleep", ".wait(", "PIPE", "shell=" + "True", "os.environ", "os.killpg", "subprocess",
                         "def encerrar("):
            self.assertFalse(forbidden in source, forbidden)


if __name__ == "__main__":
    unittest.main()
