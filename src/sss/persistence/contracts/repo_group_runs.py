# -*- coding: utf-8 -*-
"""Contrato das execuções de grupo (tbsss_group_runs e tbsss_group_run_steps, CR-042 G2).

Paridade estrita entre RepoGroupRunsOracle e RepoGroupRunsFake. O web grava o disparo, o
cancelamento e a retomada (CR-042 §5 e §7), cada um numa transação só, junto com o ticket do passo
e as auditorias (TICKET_CREATE ou TICKET_RERUN e TICKET_CANCEL, pelo repositório de tickets, e
GROUP_RUN_CREATE, GROUP_RUN_CANCEL ou GROUP_RUN_RESUME, na entidade tbsss_group_runs). O avanço
pelo agente (D-G2) fica no repositório interno oracle/scheduler_group_runs.py (G6), que usa a
decisão advance_decision e o detalhe finish_detail daqui. As permissões (EXEC_SCRIPT,
can_execute, CANCEL_TICKET) e a compilação dos snapshots são do serviço (G5).

Nenhuma leitura devolve o submitted_params dos passos (snapshot com valores sigilosos,
AGENTS §4.13).
"""
import json
from typing import Any, Dict, Iterable, List, Optional, Tuple, cast

from sss.persistence.repo_errors import RepoViolation

AUDIT_ENTITY = "tbsss_group_runs"
RUN_STATUS = ("RUNNING", "SUCCESS", "FAILED", "CANCELLED")
STEP_STATUS = ("WAITING", "QUEUED", "SUCCESS", "FAILED", "CANCELLED")
RESUMABLE = ("FAILED", "CANCELLED")
# Estados terminais do ticket que o avanço copia para o passo (CR-042 §4).
TERMINAL = ("SUCCESS", "FAILED", "CANCELLED")
IX_RUNNING = "ix_tbsss_grn_run"
CK_PRIORITY = "ck_tbsss_grn_prio"
CK_STEP = "ck_tbsss_grn_step"
CK_FAIL = "ck_tbsss_grs_fail"
PARAMS_MAX = 4000
IP_MAX = 45
STEP_MAX = 999
DETAIL_MAX = 1000
# Resultado do cancelamento do ticket na auditoria do grupo (ASCII, D-H2a).
CANCEL_RESULTS = {"CANCELADO": "cancelado", "SINALIZADO": "sinalizado",
                  "JA_SINALIZADO": "ja sinalizado", "TERMINAL": "sem efeito: ticket encerrado"}
_violation = cast(Any, RepoViolation)


def check_run(run: Dict[str, Any], steps: Any) -> Dict[str, Any]:
    """Regras das colunas do disparo: grupo, prioridade 1 a 4, solicitante, IP e os passos.

    Devolve {'group_id', 'priority', 'requested_by', 'source_ip', 'steps'}, com os passos
    numerados de 1 em diante na ordem da lista. Sem passo, a CK ck_tbsss_grn_step recusa.
    """
    try:
        group_id = int(cast(Any, run.get("group_id")))
    except (TypeError, ValueError):
        raise _violation("grupo da execucao e obrigatorio")
    try:
        priority = int(run.get("priority", 2))
    except (TypeError, ValueError):
        priority = 0
    if not 1 <= priority <= 4:
        raise _violation("prioridade deve estar entre 1 e 4", constraint=CK_PRIORITY)
    requester = str(run.get("requested_by") or "").strip()
    if not requester:
        raise _violation("solicitante da execucao e obrigatorio")
    source_ip = run.get("source_ip") or None
    if source_ip is not None and len(source_ip) > IP_MAX:
        raise _violation("IP excede o tamanho da coluna (ORA-12899)")
    items = list(steps or [])
    if not items or len(items) > STEP_MAX:
        raise _violation("execucao precisa de 1 a %d passos" % STEP_MAX, constraint=CK_STEP)
    checked = []
    for order, step in enumerate(items, 1):
        try:
            script_id = int(step.get("script_id"))
        except (TypeError, ValueError):
            raise _violation("script do passo %d e obrigatorio" % order)
        environment = str(step.get("environment") or "").strip()
        if not environment:
            raise _violation("ambiente do passo %d e obrigatorio" % order)
        on_failure = step.get("on_failure") or "STOP"
        if on_failure not in ("STOP", "CONTINUE"):
            raise _violation("regra de falha do passo %d invalida" % order, constraint=CK_FAIL)
        params = step.get("submitted_params")
        if not params:
            raise _violation("snapshot do passo %d e obrigatorio" % order)
        if len(params) > PARAMS_MAX:
            raise _violation("snapshot do passo %d excede o tamanho da coluna (ORA-12899)" % order)
        checked.append({"step_order": order, "script_id": script_id, "environment": environment,
                        "on_failure": on_failure, "submitted_params": params})
    return {"group_id": group_id, "priority": priority, "requested_by": requester,
            "source_ip": source_ip, "steps": checked}


def step_ticket(run: Dict[str, Any], step: Dict[str, Any], source_ip: Optional[str],
                parent_ticket_id: Optional[int] = None) -> Dict[str, Any]:
    """Ticket PENDING de um passo, com o solicitante e a prioridade da execução (CR-042 §5).

    O interpretador digitado no snapshot vai para interpreter_path e para a auditoria, como no
    disparo de ticket (CR-025 e CR-026, D4).
    """
    try:
        override = json.loads(step["submitted_params"]).get("interpreter_override")
    except (TypeError, ValueError, AttributeError):
        override = None
    return {"script_id": int(step["script_id"]), "environment": step["environment"],
            "requested_by": run["requested_by"], "source_ip": source_ip, "status": "PENDING",
            "priority": int(run["priority"]), "submitted_params": step["submitted_params"],
            "parent_ticket_id": parent_ticket_id, "interpreter_override": override,
            "interpreter_path": override}


def first_to_redo(steps: Iterable[Dict[str, Any]]) -> Optional[int]:
    """Ordem do primeiro passo que não terminou em SUCCESS (D-G6); None se todos terminaram bem."""
    for step in sorted(steps, key=lambda s: int(s["step_order"])):
        if step["status"] != "SUCCESS":
            return int(step["step_order"])
    return None


def _detail(text: str) -> str:
    return text[:DETAIL_MAX]


def create_detail(group_name: str, run_id: int, step_count: int, priority: int) -> str:
    return _detail("grupo %s execucao #%d: disparo com %d passo(s), prioridade %d"
                   % (group_name, run_id, step_count, priority))


def cancel_detail(group_name: str, run_id: int, step: int, step_count: int, ticket_id: int,
                  code: str) -> str:
    return _detail("grupo %s execucao #%d: cancelamento do passo %d de %d (ticket #%d): %s"
                   % (group_name, run_id, step, step_count, ticket_id, CANCEL_RESULTS[code]))


def resume_detail(group_name: str, run_id: int, step: int, step_count: int, status: str,
                  old_ticket: Optional[int], new_ticket: int) -> str:
    old = "#%d" % old_ticket if old_ticket is not None else "sem ticket"
    return _detail("grupo %s execucao #%d: retomada do passo %d de %d "
                   "(%s -> RUNNING; ticket %s -> #%d)"
                   % (group_name, run_id, step, step_count, status, old, new_ticket))


def advance_decision(steps: Iterable[Dict[str, Any]], current: int,
                     ticket_status: str) -> Tuple[str, Any]:
    """Decisão do avanço pela tabela do CR-042 §4 (D-G7), quando o ticket do passo atual terminou.

    steps: passos da execução com step_order, on_failure e status, o atual já com o estado do
    ticket. Devolve ('NEXT', ordem do passo seguinte) ou ('FINISH', estado final da execução).
    Ticket CANCELLED encerra CANCELLED qualquer que seja o on_failure; FAILED com STOP encerra
    FAILED; com passo seguinte, avança; no último, SUCCESS só se todos os passos deram certo.
    """
    if ticket_status not in TERMINAL:
        raise ValueError("ticket do passo %d nao terminou (%s)" % (current, ticket_status))
    ordered = sorted(steps, key=lambda s: int(s["step_order"]))
    step = [s for s in ordered if int(s["step_order"]) == current][0]
    if ticket_status == "CANCELLED":
        return "FINISH", "CANCELLED"
    if ticket_status == "FAILED" and step["on_failure"] != "CONTINUE":
        return "FINISH", "FAILED"
    if current < len(ordered):
        return "NEXT", current + 1
    if all(s["status"] == "SUCCESS" for s in ordered):
        return "FINISH", "SUCCESS"
    return "FINISH", "FAILED"


def finish_detail(group_name: str, run_id: int, step: int, step_count: int, ticket_status: str,
                  result: str) -> str:
    return _detail("grupo %s execucao #%d: passo %d de %d %s -> %s"
                   % (group_name, run_id, step, step_count, ticket_status, result))


class RepoGroupRuns(object):
    """Interface de persistência das execuções de grupo (Oracle e FAKE).

    Toda gravação exige o ator (CR-006); sem ele, RepoViolation sem gravar nada.
    """

    def create(self, run: Dict[str, Any], steps: List[Dict[str, Any]], actor: str,
               ip: Optional[str] = None) -> int:
        """Disparo (CR-042 §5) numa transação; devolve o id da execução.

        run: group_id, priority, requested_by e source_ip; steps: script_id, environment,
        on_failure e submitted_params (snapshot já compilado), na ordem. Trava o grupo: inexistente
        lança RepoNotFound; inativo, RepoConflict. Grava a execução RUNNING no passo 1, os passos
        WAITING, o ticket do passo 1 (TICKET_CREATE), o passo 1 QUEUED com o ticket e a auditoria
        GROUP_RUN_CREATE. Outra execução RUNNING do grupo (D-G3): RepoViolation com
        ix_tbsss_grn_run, sem gravar nada.
        """
        raise NotImplementedError

    def get(self, id: int) -> Dict[str, Any]:
        """Execução com group_name e a lista 'steps' em ordem, sem snapshot; inexistente lança
        RepoNotFound.

        Cada passo: id, step_order, script_id, script_name, environment, on_failure, ticket_id,
        status e ticket_status (estado atual do ticket, ou None).
        """
        raise NotImplementedError

    def list(self, filters: Optional[Dict[str, Any]] = None, page: int = 1, size: int = 20,
             environment_scope: Optional[Iterable[str]] = None,
             requester: Optional[str] = None) -> Dict[str, Any]:
        """Execuções por created_at DESC, id DESC, em páginas com total limitado a 10.001.

        Visibilidade (CR-042 §9), um OU: as que `requester` disparou, ou aquelas em que todos os
        passos estão em `environment_scope`. environment_scope None não restringe (vê todas);
        vazio não vê nenhuma pelo escopo. Filtros opcionais: group_id, status (valor ou lista) e
        requested_by. Cada item: id, group_id, group_name, status, priority, requested_by,
        source_ip, current_step, step_count, started_at, finished_at e as colunas de registro.
        """
        raise NotImplementedError

    def running_for_group(self, group_id: int) -> Optional[int]:
        """Id da execução RUNNING do grupo (no máximo uma, D-G3), ou None."""
        raise NotImplementedError

    def last_by_group(self, group_ids: Iterable[int]) -> Dict[int, Dict[str, Any]]:
        """Execução mais recente (created_at DESC, id DESC) de cada grupo pedido, sem escopo.

        {group_id: {id, status, current_step, step_count, started_at, finished_at}}; grupos sem
        execução ficam de fora.
        """
        raise NotImplementedError

    def by_ticket(self, ticket_id: int) -> Optional[Dict[str, Any]]:
        """Passo cujo ticket atual é `ticket_id`: {run_id, group_id, group_name, step_order,
        step_count}, ou None (ticket fora de grupo ou substituído numa retomada)."""
        raise NotImplementedError

    def request_cancel(self, id: int, actor: str, ip: Optional[str] = None) -> str:
        """Cancela o ticket do passo atual (README §5.6) e audita GROUP_RUN_CANCEL na mesma
        transação; devolve o código do ticket ('CANCELADO', 'SINALIZADO', 'JA_SINALIZADO' ou
        'TERMINAL'). Execução inexistente: RepoNotFound; fora de RUNNING: RepoConflict. A
        execução vira CANCELLED no avanço seguinte (G6)."""
        raise NotImplementedError

    def resume(self, id: int, actor: str, ip: Optional[str] = None) -> Dict[str, Any]:
        """Retomada (D-G6 e D-G10) numa transação; devolve {'step_order', 'ticket_id'}.

        Execução FAILED ou CANCELLED de grupo ativo (senão RepoConflict; inexistente,
        RepoNotFound). Do primeiro passo sem SUCCESS em diante, os passos voltam a WAITING e
        guardam o ticket anterior; o primeiro ganha ticket novo com o snapshot guardado e
        parent_ticket_id igual ao ticket anterior (TICKET_RERUN) e fica QUEUED. A execução volta a
        RUNNING nesse passo, com started_at novo e finished_at nulo, e grava GROUP_RUN_RESUME.
        Outra execução RUNNING do grupo: RepoViolation com ix_tbsss_grn_run, sem gravar nada.
        """
        raise NotImplementedError
