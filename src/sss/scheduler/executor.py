# -*- coding: utf-8 -*-
"""Spawn e acompanhamento dos scripts (README §8.4, §8.7; CR-007 D1, R-01 a R-04, R-17; CR-008 R-01, R-26, R-36).

Unico chamador de os_platform.start_process. Nao conhece o SO (tudo vem de plataforma) nem o banco.
Nenhuma funcao espera: o encerramento e uma maquina de estados (request_stop/advance_stop)
avancada pelo laco do daemon. Saida do script direto no arquivo de log (sem pipe de saida, AGENTS §3.2).
"""
import json
import logging
import os
import re
import shutil
import signal
import stat
import time

from sss.config import log_paths
from sss.platform import os_platform

_log = logging.getLogger("sss_scheduler")

SPAWN = ".sss_spawn"
PROC = ".sss_proc"
RESULT = ".sss_result"
MARKERS = (SPAWN, PROC, RESULT)

RC_SPAWN_ERROR = -4
DEFAULT_GRACE_S = 10

# Fases do encerramento (CR-007, R-04).
PHASE_TERM = "TERM"
PHASE_KILL = "KILL"
PHASE_END = "END"
# Grupo vivo sem identidade legivel (ORFAO_SEM_IDENTIDADE): nunca recebe sinal; a pasta fica (CR-008, R-26).
PHASE_NO_IDENTITY = "NO_IDENTITY"

# Logs abertos por open_log e ainda nao entregues a iniciar: fd -> caminho do .log.parcial.
_open_logs = {}


class PreservedDirectory(RuntimeError):
    """work_dir/ticket_<id>/ ja existe com rastro de execucao (ou estado desconhecido): nada e apagado."""


class Execution(object):
    """Um ticket em execucao (ou que falhou ao iniciar) no mapa local do agente."""

    def __init__(self, ticket_id, work_dir_ticket, log_path):
        self.ticket_id = ticket_id
        self.work_dir_ticket = work_dir_ticket
        self.log_path = log_path
        self.process = None
        self.pid = None
        self.identity = None
        # SPAWN_ERROR: sem processo (spawn_error_info) ou com processo a encerrar (failed_after_spawn).
        self.spawn_error_info = None
        self.failed_after_spawn = False
        self.returncode = None
        self.phase = None
        self.kill_deadline = None
        self.grace_s = None
        # GRUPO_NAO_ENCERRA ja registrado (grupo vivo depois do SIGKILL e de mais um prazo).
        self.stuck = False

    @property
    def no_identity(self):
        return self.phase == PHASE_NO_IDENTITY

    @property
    def spawn_error(self):
        return self.spawn_error_info is not None

    def __repr__(self):
        return "Execucao(ticket=%s, pid=%s, fase=%s, erro=%s)" % (self.ticket_id, self.pid, self.phase,
                                                                  self.spawn_error_info)


def _agent_from_label(label):
    # rotulo = 'SSS-<agent_id>-<ticket_id>' (F8.3); o agent_id pode ter '-'.
    text = str(label or "")
    if text.startswith("SSS-"):
        text = text[4:]
    return text.rsplit("-", 1)[0] if "-" in text else text


def _sss_line(log_fd, text):
    try:
        os.write(log_fd, ("[SSS] %s\n" % text).encode("utf-8", "replace"))
    except OSError as e:
        _log.warning("falha ao gravar a linha [SSS] no log (%s)", e.__class__.__name__, extra={"action": "SPAWN"})


def sss_line(log_fd, text):
    """Linha [SSS] no log do ticket, antes de iniciar o script (ex.: o interpretador usado, CR-026)."""
    _sss_line(log_fd, text)


# -----------------------------------------------------------------------------
# Preparo
# -----------------------------------------------------------------------------

def prepare_directory(work_dir, ticket_id, startup_concluido=False):
    """Cria work_dir/ticket_<id>/ e tmp/ (0700, estado local do agente; README §8.4 passo 2).

    Pasta preexistente so e removida depois do startup check (startup_concluido) e sem nenhum marcador
    (.sss_spawn, .sss_proc, .sss_result): sem .sss_proc nao ha grupo de processo associado. Com marcador ou
    estado desconhecido, preserva a pasta e lanca PreservedDirectory (falha fechada).
    """
    path = os.path.join(work_dir, "ticket_%d" % int(ticket_id))
    if os.path.lexists(path):
        if not startup_concluido:
            raise PreservedDirectory("ticket %s: pasta preexistente antes do startup check" % ticket_id)
        if os.path.islink(path) or not os.path.isdir(path):
            raise PreservedDirectory("ticket %s: pasta de trabalho nao e um diretorio" % ticket_id)
        try:
            names = os.listdir(path)
        except OSError as e:
            raise PreservedDirectory("ticket %s: estado desconhecido (%s)" % (ticket_id, e.__class__.__name__))
        marks = [m for m in MARKERS if m in names]
        if marks:
            raise PreservedDirectory("ticket %s: pasta com estado local %s" % (ticket_id, ",".join(marks)))
        base = os_platform.final_path(work_dir)
        real = os_platform.final_path(path)
        if real == base or os.path.commonpath([real, base]) != base:
            raise PreservedDirectory("ticket %s: pasta fora do work_dir" % ticket_id)
        _log.warning("pasta de trabalho sem estado removida", extra={"ticket": ticket_id, "action": "SPAWN"})
        shutil.rmtree(real)
    os_platform.create_work_dir(path)
    os_platform.create_work_dir(os.path.join(path, "tmp"))
    return path


def open_log(log_dir, environment, script_name, started_at, ticket_id, script_id=None):
    """Abre log_dir/<ambiente>/<pasta do script>/AAAA/MM/DD/HH/MI/ticket_<id>.log.parcial (O_EXCL, 0600)
    antes do spawn (CR-009: o ambiente do ticket e obrigatorio; vazio e ValueError).

    Cada pasta nova da cadeia recebe 0750 (log_paths.ensure_directory). script_name e o script_name do
    snapshot (README §6.5). Devolve (fd, caminho).
    """
    path = log_paths.partial_log_path(log_dir, environment, script_name, started_at, ticket_id, script_id)
    log_paths.ensure_directory(os.path.dirname(path))
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND, 0o600)
    _open_logs[fd] = path
    return fd, path


# -----------------------------------------------------------------------------
# Spawn
# -----------------------------------------------------------------------------

def _spawn_failure(execution, log_fd, error, agent):
    """SPAWN_ERROR sem processo: causa no log (sem segredos) e parcial renomeado para ticket_<id>_0.log."""
    execution.spawn_error_info = error.__class__.__name__
    _sss_line(log_fd, "falha ao iniciar: %s (agente %s)" % (execution.spawn_error_info, agent))
    try:
        os.close(log_fd)
    except OSError:
        _log.warning("log_fd ja fechado", extra={"ticket": execution.ticket_id, "action": "SPAWN"})
    if execution.log_path:
        final = os.path.join(os.path.dirname(execution.log_path),
                             log_paths.run_log_name(execution.ticket_id, 0))
        try:
            os.rename(execution.log_path, final)
            execution.log_path = final
        except OSError as e:
            _log.error("rename do log de SPAWN_ERROR falhou (%s)", e.__class__.__name__,
                       extra={"ticket": execution.ticket_id, "action": "SPAWN"})
    _log.error("SPAWN_ERROR: %s", execution.spawn_error_info, extra={"ticket": execution.ticket_id, "action": "SPAWN"})
    return execution


def failure_before_spawn(log_fd, ticket_id, error, label, work_dir_ticket=None):
    """SPAWN_ERROR depois de open_log e antes de iniciar (ex.: excecao no env_builder): grava a linha [SSS],
    fecha o descritor e renomeia o parcial para ticket_<id>_0.log, como em iniciar (README §8.4, passo 3)."""
    execution = Execution(int(ticket_id), work_dir_ticket, _open_logs.pop(log_fd, None))
    return _spawn_failure(execution, log_fd, error, _agent_from_label(label))


def start(ticket_id, argv, log_fd, env, work_dir_ticket, rlimits, label,
          output=None, context_content=None, context_file=None, umask=None):
    """Inicia o script e devolve a Execucao (README §8.4 passos 3 a 5; CR-008 R-01; Fase 2).

    Ordem: pastas + sss_context.env (0600) -> .sss_spawn -> os_platform.start_process -> rename
    do log para ticket_<id>_<PID>.log -> identidade -> .sss_proc -> os.close(log_fd).
    Qualquer excecao antes do processo: SPAWN_ERROR com o log ticket_<id>_0.log.
    Qualquer falha depois dele: failed_after_spawn e SIGTERM ao grupo (sem esperar); o chamador
    acompanha a execucao ate o grupo acabar e so entao finaliza SPAWN_ERROR.

    output: (base, relativo) da pasta de saida (CR-012), criada pela plataforma antes do script.
    context_content: texto POSIX de sss_context.env (gravado com 0600 antes de .sss_spawn).
    context_file: caminho explicito opcional para o arquivo de contexto.
    """
    agent = _agent_from_label(label)
    execution = Execution(int(ticket_id), work_dir_ticket, _open_logs.pop(log_fd, None))
    try:
        if execution.log_path is None:
            raise ValueError("log_fd nao foi aberto por abrir_log")
        # O cwd/HOME e a pasta exec de work_dir/ticket_<id> (preservada apos o ticket ate retencao).
        cwd = os_platform.create_work_dir(os.path.join(work_dir_ticket, "exec"))
        os_platform.create_work_dir(os.path.join(cwd, "tmp"))
        spec = {"argv": list(argv), "cwd": cwd, "env": dict(env), "rlimits": dict(rlimits or {})}
        if umask is not None:
            spec["umask"] = int(umask)
        if output is not None:
            os_platform.create_output_dir(output[0], output[1])
        if context_content is not None:
            ctx_target = context_file or os.path.join(work_dir_ticket, "sss_context.env")
            os_platform.write_text_restricted(ctx_target, context_content)
        os_platform.write_state(os.path.join(work_dir_ticket, SPAWN), {
            "ticket_id": int(ticket_id),
            "monotonic": time.monotonic(), "wall": time.time()})
    except Exception as e:  # noqa: BLE001 - CR-007 R-17: qualquer excecao no spawn e SPAWN_ERROR
        return _spawn_failure(execution, log_fd, e, agent)

    try:
        process = os_platform.start_process(spec, log_fd)
    except Exception as e:  # noqa: BLE001
        return _spawn_failure(execution, log_fd, e, agent)

    execution.process = process
    execution.pid = process.pid
    try:
        final = os.path.join(os.path.dirname(execution.log_path),
                             log_paths.run_log_name(execution.ticket_id, process.pid))
        os.rename(execution.log_path, final)
        execution.log_path = final
        execution.identity = os_platform.process_identity(process.pid)
        process.identity = execution.identity
        os_platform.write_state(os.path.join(work_dir_ticket, PROC), {
            "ticket_id": execution.ticket_id, "pid": process.pid, "pgid": process.pgid,
            "process_start": execution.identity})
    except Exception as e:  # noqa: BLE001
        return _after_spawn_failed(execution, process, log_fd, e, agent)
    os.close(log_fd)
    return execution


def _after_spawn_failed(execution, process, log_fd, error, agent):
    """CR-008, R-01: o grupo existe sem .sss_proc; inicia o encerramento e devolve failed_after_spawn."""
    execution.process = process
    execution.pid = process.pid
    execution.failed_after_spawn = True
    execution.spawn_error_info = error.__class__.__name__
    _sss_line(log_fd, "falha ao iniciar: %s (agente %s)" % (execution.spawn_error_info, agent))
    try:
        os.close(log_fd)
    except OSError:
        _log.warning("log_fd ja fechado", extra={"ticket": execution.ticket_id, "action": "SPAWN"})
    _log.error("falha depois do spawn (%s): encerrando o grupo", execution.spawn_error_info,
               extra={"ticket": execution.ticket_id, "action": "SPAWN"})
    request_stop(execution, time.monotonic())
    return execution


# -----------------------------------------------------------------------------
# Acompanhamento e encerramento (maquina de estados)
# -----------------------------------------------------------------------------

def check(execution):
    """None enquanto o processo direto roda; o returncode quando terminou (Popen.poll, sem esperar)."""
    process = execution.process
    if process is None or process.popen is None:
        return execution.returncode
    rc = process.popen.poll()
    if rc is not None:
        execution.returncode = rc
    return rc


def request_stop(execution, now_monotonic, grace_s=DEFAULT_GRACE_S):
    """SIGTERM ao grupo e prazo do SIGKILL (CR-007, R-04). Chamado em TODA finalizacao, mesmo com o lider
    ja terminado (R-02): grupo com membros nesse caso gera WARN NETOS_ENCERRADOS. Nao espera."""
    if execution.phase is not None:
        return
    process = execution.process
    if process is None or not os_platform.group_alive(process):
        execution.phase = PHASE_END
        return
    if process.no_identity:
        # Sem identidade nao ha sinal seguro (PID pode ter sido reciclado): o chamador finaliza ORPHAN_PROCESS
        # e o limpar preserva a pasta enquanto o grupo existir (CR-008, R-26).
        _log.warning("ORFAO_SEM_IDENTIDADE: grupo vivo sem identidade, nenhum sinal enviado",
                     extra={"ticket": execution.ticket_id, "action": "ENCERRAR"})
        execution.phase = PHASE_NO_IDENTITY
        return
    if check(execution) is not None:
        _log.warning("NETOS_ENCERRADOS: o grupo tinha processos depois da saida do principal",
                     extra={"ticket": execution.ticket_id, "action": "ENCERRAR"})
    os_platform.signal_group(process, signal.SIGTERM)
    execution.phase = PHASE_TERM
    execution.grace_s = grace_s
    execution.kill_deadline = now_monotonic + grace_s


def advance_stop(execution, now_monotonic):
    """Avanca o encerramento sem esperar: SIGKILL quando o prazo vence. True quando o grupo acabou ou
    quando nao ha mais o que fazer (PHASE_NO_IDENTITY). Grupo vivo depois do SIGKILL e de mais um prazo:
    ERROR GRUPO_NAO_ENCERRA uma vez (travado), e o laco segue tentando a cada chamada."""
    if execution.phase is None:
        raise RuntimeError("encerramento nao foi pedido")
    if execution.phase in (PHASE_END, PHASE_NO_IDENTITY):
        return True
    check(execution)
    if not os_platform.group_alive(execution.process):
        execution.phase = PHASE_END
        return True
    if execution.phase == PHASE_TERM and now_monotonic >= execution.kill_deadline:
        os_platform.signal_group(execution.process, signal.SIGKILL)
        execution.phase = PHASE_KILL
    elif execution.phase == PHASE_KILL and not execution.stuck \
            and now_monotonic >= execution.kill_deadline + (execution.grace_s or 0):
        execution.stuck = True
        _log.error("GRUPO_NAO_ENCERRA: grupo vivo depois do SIGKILL", extra={"ticket": execution.ticket_id,
                                                                         "action": "ENCERRAR"})
        os_platform.signal_group(execution.process, signal.SIGKILL)
    return False


def translate_return(returncode, platform_name):
    """returncode -> (status, status_reason, return_code) do README §5.2 (POSIX; sinal = 128 + signum)."""
    if platform_name not in ("LINUX", "UNIX"):
        raise ValueError("Plataforma nao suportada: %s" % platform_name)
    rc = int(returncode)
    if rc == 0:
        return "SUCCESS", "EXIT_OK", 0
    if rc > 0:
        return "FAILED", "EXIT_ERROR", rc
    return "FAILED", "KILLED_SIGNAL", 128 + abs(rc)


def record_result(execution, status, reason, rc):
    """Grava .sss_result antes do UPDATE de finalizacao (CR-007, R-01)."""
    os_platform.write_state(os.path.join(execution.work_dir_ticket, RESULT), {
        "ticket_id": execution.ticket_id, "status": status, "status_reason": reason, "return_code": rc})


def append_local_line(execution, text):
    """Acrescenta uma linha [SSS] ao arquivo de log local do ticket em execucao (CR-012)."""
    fd = os.open(execution.log_path, os.O_WRONLY | os.O_APPEND)
    try:
        _sss_line(fd, text)
    finally:
        os.close(fd)


def local_log_exceeded(execution, limit_bytes):
    """True se o arquivo de log do ticket ultrapassou max_local_log_size_bytes (alerta)."""
    if execution is None or not execution.log_path:
        return False
    try:
        return os.path.getsize(execution.log_path) > int(limit_bytes)
    except OSError:
        return False


def _script_name_from_ticket(ticket):
    raw = ticket.get("submitted_params")
    if raw:
        try:
            snap = json.loads(raw)
            if isinstance(snap, dict) and snap.get("script_name"):
                return snap["script_name"]
        except (TypeError, ValueError):
            pass
    sid = ticket.get("script_id")
    return "script_%s" % sid if sid is not None else "script"


def _find_existing_ticket_log(folder, ticket_id, pid=None):
    tid = int(ticket_id)
    if pid is not None and int(pid) > 0:
        exact = os.path.join(folder, log_paths.run_log_name(tid, int(pid)))
        if os.path.isfile(exact) and not os.path.islink(exact):
            return exact
    prefix = "ticket_%d_" % tid
    candidates = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return None
    for name in names:
        if name.startswith(prefix) and name.endswith(".log"):
            suf = name[len(prefix):-4]
            if suf.isdigit():
                path = os.path.join(folder, name)
                if os.path.isfile(path) and not os.path.islink(path):
                    candidates.append((int(suf), path))
    if candidates:
        candidates.sort()
        return candidates[-1][1]
    partial = os.path.join(folder, log_paths.partial_log_name(tid))
    if os.path.isfile(partial) and not os.path.islink(partial):
        return partial
    return None


def append_ticket_sss_line(log_dir, ticket, text):
    """Grava linha(s) [SSS] diretamente no arquivo de log do ticket em disco compartilhado (Fase 4)."""
    if not log_dir or not ticket or not text:
        return False
    tid = ticket.get("id")
    env = ticket.get("environment")
    when = ticket.get("started_at") or ticket.get("created_at") or ticket.get("scheduled_at")
    if tid is None or not env or when is None:
        return False
    script_id = ticket.get("script_id")
    script_name = _script_name_from_ticket(ticket)
    folder = log_paths.run_log_dir(log_dir, env, script_name, when, script_id)
    log_paths.ensure_directory(folder)
    pid = ticket.get("process_id")
    target = _find_existing_ticket_log(folder, tid, pid)
    if target is None:
        target = os.path.join(folder, log_paths.run_log_name(int(tid), pid or 0))
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(target, flags, 0o600)
    try:
        _sss_line(fd, text)
    finally:
        os.close(fd)
    return True


def clean(execution):
    """Remove explicitamente work_dir/ticket_<id>/ quando permitido (ex.: expurgo ou limpeza forcada).

    So depois de o grupo estar vazio: com membros vivos, lanca RuntimeError e nada e apagado.
    """
    if execution.process is not None and os_platform.group_alive(execution.process):
        raise RuntimeError("ticket %s: grupo ainda tem processos" % execution.ticket_id)
    dir_value = execution.work_dir_ticket
    if os.path.basename(dir_value) != "ticket_%d" % execution.ticket_id or os.path.islink(dir_value):
        raise RuntimeError("ticket %s: pasta de trabalho inesperada" % execution.ticket_id)
    if os.path.isdir(dir_value):
        shutil.rmtree(dir_value)


def cleanup_empty_output_dir(output_base_dir, ticket_output_dir):
    """Remove ticket_<id> e pais vazios ate o nivel de ambiente quando nenhum arquivo foi gerado."""
    if not output_base_dir or not ticket_output_dir:
        return False
    if os.path.islink(ticket_output_dir) or not os.path.isdir(ticket_output_dir):
        return False
    base_real = os_platform.final_path(output_base_dir)
    real = os_platform.final_path(ticket_output_dir)
    try:
        if real == base_real or os.path.commonpath([real, base_real]) != base_real:
            return False
        entries = os.listdir(real)
    except (OSError, ValueError):
        return False
    if entries:
        return False
    rel = os.path.relpath(real, base_real)
    parts = rel.split(os.sep)
    if len(parts) < 2:
        return False
    env_real = os.path.join(base_real, parts[0])
    try:
        os.rmdir(real)
    except OSError:
        return False
    _prune_empty_parents(os.path.dirname(real), env_real)
    return True


def _prune_empty_parents(start_dir, stop_dir):
    """Remove diretorios vazios subindo de start_dir ate parar antes de stop_dir."""
    cur = os.path.abspath(start_dir)
    stop = os.path.abspath(stop_dir)
    while cur and cur != stop:
        try:
            if os.path.commonpath([cur, stop]) != stop:
                break
        except ValueError:
            break
        if os.path.islink(cur):
            break
        try:
            os.rmdir(cur)
        except OSError:
            break
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent


def _is_real_dir_entry(path):
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISDIR(st.st_mode)


def _iter_real_dirs(parent, pattern=None):
    try:
        names = sorted(os.listdir(parent))
    except OSError:
        return []
    out = []
    for name in names:
        if name in (".", "..") or "/" in name or "\\" in name:
            continue
        if pattern is not None and not pattern.fullmatch(name):
            continue
        full = os.path.join(parent, name)
        if _is_real_dir_entry(full):
            out.append((name, full))
    return out


def _output_tree_mtime(ticket_real):
    """Maior mtime da pasta ticket_<id> e dos itens internos sem seguir symlinks."""
    latest = os.lstat(ticket_real).st_mtime
    for root, dirs, names in os.walk(ticket_real, followlinks=False):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]
        for entry in list(dirs) + list(names):
            full = os.path.join(root, entry)
            try:
                st = os.lstat(full)
            except OSError:
                continue
            if st.st_mtime > latest:
                latest = st.st_mtime
    return latest


_RE_OUT_YEAR = re.compile(r"^\d{4}$")
_RE_OUT_TWO = re.compile(r"^\d{2}$")
_RE_OUT_TICKET = re.compile(r"^ticket_([1-9]\d{0,9})$")
_RE_LOG_FILE = re.compile(r"^ticket_([1-9]\d{0,9})(?:_(\d+)\.log|\.log\.parcial)$")


def purge_expired_log_dirs(
    log_base_dir,
    env_dirs,
    retention_days,
    now_wall=None,
    active_ticket_ids=(),
    plat=None,
):
    """Expurga logs <log_base_dir>/<env>/.../ticket_<id>_*.log apos retention_days (Fase 4; padrao 730)."""
    if not log_base_dir or not os.path.isdir(log_base_dir):
        return []
    days = max(1, int(retention_days))
    cutoff = (time.time() if now_wall is None else float(now_wall)) - (days * 86400.0)
    active = set(int(t) for t in (active_ticket_ids or ()))
    platform = plat or os_platform
    base_real = platform.final_path(log_base_dir)
    removed = []
    for env_dir in (env_dirs or ()):
        if (
            not env_dir
            or env_dir == log_paths.INTERNAL_DIR
            or env_dir in (".", "..")
            or "/" in env_dir
            or "\\" in env_dir
        ):
            continue
        env_cand = os.path.join(base_real, env_dir)
        if not _is_real_dir_entry(env_cand):
            continue
        env_real = platform.final_path(env_cand)
        try:
            if env_real == base_real or os.path.commonpath([env_real, base_real]) != base_real:
                continue
        except ValueError:
            continue
        for _scr_name, scr_path in _iter_real_dirs(env_real):
            for _y_name, y_path in _iter_real_dirs(scr_path, _RE_OUT_YEAR):
                for _m_name, m_path in _iter_real_dirs(y_path, _RE_OUT_TWO):
                    for _d_name, d_path in _iter_real_dirs(m_path, _RE_OUT_TWO):
                        for _h_name, h_path in _iter_real_dirs(d_path, _RE_OUT_TWO):
                            for _mi_name, mi_path in _iter_real_dirs(h_path, _RE_OUT_TWO):
                                removed_here = False
                                try:
                                    entries = sorted(os.listdir(mi_path))
                                except OSError:
                                    continue
                                for entry in entries:
                                    match = _RE_LOG_FILE.fullmatch(entry)
                                    if not match:
                                        continue
                                    tid = int(match.group(1))
                                    if tid in active:
                                        continue
                                    fpath = os.path.join(mi_path, entry)
                                    try:
                                        st = os.lstat(fpath)
                                    except OSError:
                                        continue
                                    if not stat.S_ISREG(st.st_mode):
                                        continue
                                    try:
                                        f_real = platform.final_path(fpath)
                                        if os.path.commonpath([f_real, env_real]) != env_real:
                                            continue
                                    except (OSError, ValueError):
                                        continue
                                    if st.st_mtime >= cutoff:
                                        continue
                                    try:
                                        os.unlink(f_real)
                                        if tid not in removed:
                                            removed.append(tid)
                                        removed_here = True
                                    except OSError as exc:
                                        _log.warning(
                                            "expurgo do log do ticket %s falhou (%s)",
                                            tid, exc.__class__.__name__,
                                            extra={"ticket": tid, "action": "RETENCAO"},
                                        )
                                if removed_here:
                                    _prune_empty_parents(mi_path, env_real)
    return removed


def purge_expired_output_dirs(
    output_base_dir,
    env_dirs,
    retention_days,
    now_wall=None,
    active_ticket_ids=(),
    plat=None,
):
    """Expurga pastas <output_base_dir>/<env>/.../ticket_<id> apos retention_days (padrao 730)."""
    if not output_base_dir or not os.path.isdir(output_base_dir):
        return []
    days = max(1, int(retention_days))
    cutoff = (time.time() if now_wall is None else float(now_wall)) - (days * 86400.0)
    active = set(int(t) for t in (active_ticket_ids or ()))
    platform = plat or os_platform
    base_real = platform.final_path(output_base_dir)
    removed = []
    for env_dir in (env_dirs or ()):
        if not env_dir or env_dir in (".", "..") or "/" in env_dir or "\\" in env_dir:
            continue
        env_cand = os.path.join(base_real, env_dir)
        if not _is_real_dir_entry(env_cand):
            continue
        env_real = platform.final_path(env_cand)
        try:
            if env_real == base_real or os.path.commonpath([env_real, base_real]) != base_real:
                continue
        except ValueError:
            continue
        for _scr_name, scr_path in _iter_real_dirs(env_real):
            for _y_name, y_path in _iter_real_dirs(scr_path, _RE_OUT_YEAR):
                for _m_name, m_path in _iter_real_dirs(y_path, _RE_OUT_TWO):
                    for _d_name, d_path in _iter_real_dirs(m_path, _RE_OUT_TWO):
                        for _h_name, h_path in _iter_real_dirs(d_path, _RE_OUT_TWO):
                            for _mi_name, mi_path in _iter_real_dirs(h_path, _RE_OUT_TWO):
                                for t_name, t_path in _iter_real_dirs(mi_path, _RE_OUT_TICKET):
                                    match = _RE_OUT_TICKET.fullmatch(t_name)
                                    if not match:
                                        continue
                                    tid = int(match.group(1))
                                    if tid in active:
                                        continue
                                    t_real = platform.final_path(t_path)
                                    try:
                                        if (
                                            t_real == env_real
                                            or os.path.commonpath([t_real, env_real]) != env_real
                                        ):
                                            continue
                                        mtime = _output_tree_mtime(t_real)
                                    except (OSError, ValueError):
                                        continue
                                    if mtime >= cutoff:
                                        continue
                                    try:
                                        shutil.rmtree(t_real)
                                        removed.append(tid)
                                        _prune_empty_parents(mi_path, env_real)
                                    except OSError as exc:
                                        _log.warning(
                                            "expurgo da saida do ticket %s falhou (%s)",
                                            tid, exc.__class__.__name__,
                                            extra={"ticket": tid, "action": "RETENCAO"},
                                        )
    return removed


def purge_expired_work_dirs(
    work_dir,
    retention_days,
    now_wall=None,
    active_ticket_ids=(),
    plat=None,
):
    """Expurga pastas work_dir/ticket_<id> concluidas cujo mtime excedeu retention_days (Fase 2).

    Seguranca contra concorrencia:
      - Nunca remove ticket listado em active_ticket_ids (em execucao/claim/encerramento/saida).
      - Nunca remove pasta com .sss_spawn ativo sem .sss_result (em andamento ou nao finalizada).
      - Nunca remove pasta cujo .sss_proc aponte para grupo de processo vivo.
    Devolve a lista de ticket_ids removidos.
    """
    if not work_dir or not os.path.isdir(work_dir):
        return []
    days = max(1, int(retention_days))
    cutoff = (time.time() if now_wall is None else float(now_wall)) - (days * 86400.0)
    active = set(int(t) for t in (active_ticket_ids or ()))
    platform = plat or os_platform
    base_real = platform.final_path(work_dir)
    removed = []
    try:
        entries = sorted(os.listdir(work_dir))
    except OSError:
        return []
    for name in entries:
        if not name.startswith("ticket_"):
            continue
        suffix = name[7:]
        if not suffix.isdigit():
            continue
        tid = int(suffix)
        if tid in active:
            continue
        folder = os.path.join(work_dir, name)
        if os.path.islink(folder) or not os.path.isdir(folder):
            continue
        real = platform.final_path(folder)
        try:
            if real == base_real or os.path.commonpath([real, base_real]) != base_real:
                continue
        except ValueError:
            continue
        spawn_path = os.path.join(real, SPAWN)
        result_path = os.path.join(real, RESULT)
        proc_path = os.path.join(real, PROC)
        # Pasta com .sss_spawn sem .sss_result indica ticket em curso ou pendente de reconciliacao.
        if os.path.exists(spawn_path) and not os.path.exists(result_path):
            continue
        if os.path.exists(proc_path):
            try:
                proc_data = platform.read_state(proc_path)
            except (OSError, ValueError):
                continue
            if proc_data is not None and platform.reopen_group(proc_data) is not None:
                continue
        try:
            mtime = os.lstat(real).st_mtime
            if os.path.exists(result_path):
                mtime = max(mtime, os.lstat(result_path).st_mtime)
        except OSError:
            continue
        if mtime >= cutoff:
            continue
        try:
            shutil.rmtree(real)
            removed.append(tid)
        except OSError as exc:
            _log.warning("expurgo da pasta do ticket %s falhou (%s)", tid, exc.__class__.__name__,
                         extra={"ticket": tid, "action": "RETENCAO"})
    return removed
