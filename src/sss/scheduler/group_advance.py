# -*- coding: utf-8 -*-
"""Avanço das execuções de grupo no ciclo do orquestrador (CR-042 G6, D-G2; §4 e §6).

Uma transação por execução, sem espera: trava a execução (SKIP LOCKED), relê os passos, confere
que ainda há o que fazer (idempotência), copia o estado do ticket para o passo, decide pela tabela
do §4 (contracts/repo_group_runs.advance_decision) e cria o ticket do passo seguinte ou encerra a
execução com GROUP_RUN_FINISH, com o COMMIT único aqui. Uma execução com defeito nunca trava as
demais: o erro desfaz só a transação dela, vai para o log como ERROR e ela volta no ciclo seguinte;
conexão perdida interrompe o ciclo, e o laço reconecta. Páginas por id com orçamento de tempo, como
o desdobro. Qualquer agente avança qualquer execução: não depende dos ambientes que ele atende.
"""
import logging
from typing import Any, Callable, Dict, Optional, cast

from sss.persistence import db_conn
from sss.persistence.contracts.repo_group_runs import TERMINAL, advance_decision, finish_detail

_log = logging.getLogger("sss_scheduler")
_db = cast(Any, db_conn)
ACTION = "GRUPO"


class GroupAdvance(object):
    """Ciclo de avanço de um agente sobre o repositório interno (oracle/scheduler_group_runs)."""

    def __init__(self, repo: Any, agent_id: str, agent_cfg: Any, clock: Callable[[], float],
                 log: Optional[Any] = None) -> None:
        self.repo = repo
        self.agent_id = agent_id
        self.cfg = agent_cfg
        self.clock = clock
        self.log = log or _log

    def run(self, conn: Any, keep_going: Optional[Callable[[], bool]] = None) -> Dict[str, int]:
        """Páginas de execuções a avançar até vir uma incompleta ou gastar o orçamento.

        O orçamento é heartbeat_interval_s / 2, como no desdobro.

        keep_going(): False interrompe entre execuções (fencing ou parada). Devolve contadores.
        """
        start = self.clock()
        budget = self.cfg.heartbeat_interval_s / 2.0
        batch = int(self.cfg.schedule_batch_size)
        last_id = 0
        stats = {"execucoes": 0, "avancos": 0, "encerradas": 0, "puladas": 0, "erros": 0}
        while True:
            page = self.repo.due_runs(conn, batch, last_id)
            conn.rollback()  # a leitura não trava nada; cada execução abre a própria transação
            for run_id in page:
                if (keep_going is not None and not keep_going()) or self.clock() - start > budget:
                    return stats
                last_id = run_id
                stats["execucoes"] += 1
                outcome = self.process(conn, run_id)
                key = {"NEXT": "avancos", "FINISH": "encerradas", "OTHER_AGENT": "puladas",
                       "ERROR": "erros"}.get(outcome)
                if key:
                    stats[key] += 1
            if len(page) < batch or self.clock() - start > budget:
                return stats

    def process(self, conn: Any, run_id: int) -> str:
        """Uma execução numa transação; devolve o desfecho (texto, para o log e os testes)."""
        try:
            return self._process(conn, run_id)
        except Exception as exc:  # noqa: BLE001 - nenhuma execução derruba o ciclo (CR-042 §6)
            conn.rollback()
            self._extra_log("error", run_id, "erro no avanco (%s): transacao desfeita; nova "
                            "tentativa no proximo ciclo", exc.__class__.__name__,
                            exc_info=not self._is_db_error(exc))
            if _db.is_network_error(exc):
                raise  # conexão perdida: o ciclo para e o agente reconecta (o laço trata)
            return "ERROR"

    @staticmethod
    def _is_db_error(exc: Exception) -> bool:
        pfx, _num = _db.classify_error(exc)
        return bool(pfx is not None or _db.is_network_error(exc) or _db.is_timeout(exc))

    def _process(self, conn: Any, run_id: int) -> str:
        run = self.repo.lock_run(conn, run_id)
        if run is None:
            conn.rollback()
            return "OTHER_AGENT"
        if run["status"] != "RUNNING":
            conn.rollback()
            return "NOTHING"
        current = int(run["current_step"])
        steps = self.repo.load_steps(conn, run_id)
        step = [s for s in steps if int(s["step_order"]) == current]
        ticket_status = step[0]["ticket_status"] if step else None
        if not step or step[0]["status"] != "QUEUED" or ticket_status not in TERMINAL:
            conn.rollback()
            return "NOTHING"
        self.repo.finish_step(conn, run_id, current, ticket_status, self.agent_id)
        step[0]["status"] = ticket_status
        kind, value = advance_decision(steps, current, ticket_status)
        count = int(run["step_count"])
        if kind == "NEXT":
            following = [s for s in steps if int(s["step_order"]) == value][0]
            ticket_id = self.repo.queue_next(conn, run, following, self.agent_id)
            conn.commit()
            self._extra_log("info", run_id, "passo %d de %d %s; passo %d com o ticket %d",
                            current, count, ticket_status, value, ticket_id)
            return "NEXT"
        name = self.repo.group_name(conn, int(run["group_id"]))
        self.repo.finish_run(conn, run_id, value, self.agent_id,
                             finish_detail(name, run_id, current, count, ticket_status, value))
        conn.commit()
        self._extra_log("info", run_id, "passo %d de %d %s; execucao encerrada %s",
                        current, count, ticket_status, value)
        return "FINISH"

    def _extra_log(self, level: str, run_id: int, msg: str, *args: Any, **kw: Any) -> None:
        extra = {"agent": self.agent_id, "ticket": "-", "action": ACTION}
        getattr(self.log, level)("execucao de grupo %d: " % int(run_id) + msg, *args,
                                 extra=extra, **kw)
