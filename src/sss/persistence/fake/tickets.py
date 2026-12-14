# -*- coding: utf-8 -*-
"""Implementacao em memoria do repositorio de tickets (README §2.5, §5, §10)."""
import copy

from sss.persistence.repo_errors import RepoNotFound, RepoViolation
from sss.persistence.fake.store import paginate
from sss.persistence.contracts.repo_tickets import RepoTickets

_COLUMNS_CLOB = ("submitted_params",)


def _without(record, columns):
    """Copia do registro sem as colunas indicadas (paridade com o Oracle, que nao as seleciona)."""
    return dict((k, copy.deepcopy(v)) for k, v in record.items() if k not in columns)


class RepoTicketsFake(RepoTickets):
    """Implementacao em memoria com semantica Oracle para tickets."""

    def __init__(self, store):
        self._store = store

    def now(self):
        """Emula SYSDATE com o relogio injetavel do armazem."""
        return self._store.now()

    def create(self, ticket, answers, actor=None):
        """Cria ticket e respostas vinculadas atomicamente, com auditoria TICKET_CREATE ou TICKET_RERUN.

        created_by do ticket e das respostas: actor= ou, sem ele, o solicitante (CR-006, README §10).
        """
        with self._store.lock_tickets:
            script_id = int(ticket.get("script_id", 0))
            environment = ticket.get("environment")
            requester = ticket.get("requested_by")
            actor = self._store.record_actor(actor=actor or requester)

            if not script_id:
                raise RepoViolation("script_id e obrigatorio")
            if not environment:
                raise RepoViolation("ambiente e obrigatorio")
            if not requester:
                raise RepoViolation("solicitante e obrigatorio")

            prio = int(ticket.get("priority", 2))
            if not (1 <= prio <= 4):
                raise RepoViolation("prioridade deve estar entre 1 e 4", constraint="ck_tbsss_tck_prio")

            status = ticket.get("status", "PENDING")
            if status not in ("PENDING", "RUNNING", "SUCCESS", "FAILED", "CANCELLED"):
                raise RepoViolation("Status invalido", constraint="ck_tbsss_tck_stat")

            parent_id = ticket.get("parent_ticket_id")
            if parent_id is not None and parent_id not in self._store.tickets:
                raise RepoViolation("ticket pai inexistente", constraint="fk_tbsss_tck_parent")
            # FKs e UK checadas antes de gravar qualquer linha: a operacao e atomica como no Oracle.
            self._store.check_fk(script_id in self._store.scripts, "fk_tbsss_tck_scr")
            self._store.check_fk(self._store.environment_exists(environment), "fk_tbsss_tck_env")
            self._store.check_fk(self._store.login_exists(requester), "fk_tbsss_tck_usr")
            seen = set()
            for resp in (answers or []):
                pid = int(resp["parameter_id"])
                self._store.check_fk(pid in self._store.parameters, "fk_tbsss_tans_prm")
                if pid in seen:
                    raise RepoViolation("resposta repetida para o parametro %s" % pid, constraint="uk_tbsss_tans_tck_prm")
                seen.add(pid)

            tid = self._store.next_id("tbsss_tickets")
            now = self._store.now()
            sched = ticket.get("scheduled_at") or now

            if ticket.get("schedule_id") is not None:
                sch_id = int(ticket["schedule_id"])
                for t in self._store.tickets.values():
                    if t.get("schedule_id") == sch_id and t.get("scheduled_at") == sched:
                        raise RepoViolation("ocorrencia duplicada para este agendamento", constraint="ix_tbsss_tck_occur")

            new_ticket = {
                "id": tid,
                "script_id": script_id,
                "environment": environment,
                "requested_by": requester,
                "source_ip": ticket.get("source_ip"),
                "agent_id": ticket.get("agent_id"),
                "process_id": ticket.get("process_id"),
                "process_start": ticket.get("process_start"),
                "script_path": ticket.get("script_path"),
                "interpreter_path": ticket.get("interpreter_path"),
                "interpreter_used": ticket.get("interpreter_used"),
                "status": status,
                "priority": prio,
                "cancel_requested": ticket.get("cancel_requested", "N"),
                "status_reason": ticket.get("status_reason"),
                "parent_ticket_id": parent_id,
                "schedule_id": ticket.get("schedule_id"),
                "submitted_params": ticket.get("submitted_params", "{}"),
                "return_code": ticket.get("return_code"),
                "scheduled_at": sched,
                "started_at": ticket.get("started_at"),
                "heartbeat_at": ticket.get("heartbeat_at"),
                "finished_at": ticket.get("finished_at"),
                "created_at": ticket.get("created_at") or now,
            }
            self._store.stamp_insert(new_ticket, actor)
            self._store.tickets[tid] = copy.deepcopy(new_ticket)

            # Insercao das respostas
            for resp in (answers or []):
                rid = self._store.next_id("tbsss_ticket_answer")
                nresp = {
                    "id": rid,
                    "ticket_id": tid,
                    "parameter_id": int(resp["parameter_id"]),
                    "answer_value": resp.get("answer_value"),
                    "created_at": now,
                }
                self._store.stamp_insert(nresp, actor)
                self._store.ticket_answer[rid] = copy.deepcopy(nresp)

            # Auditoria na mesma transacao (lock)
            if parent_id is None:
                action = "TICKET_CREATE"
                detail = "Ticket criado para script %s em %s" % (script_id, environment)
            else:
                action = "TICKET_RERUN"
                detail = "Reexecucao do ticket %s para script %s em %s" % (parent_id, script_id, environment)
            if ticket.get("interpreter_override"):
                # CR-025: o interpretador digitado no disparo fica na trilha.
                detail += "; interpretador informado: %s" % ticket["interpreter_override"]
            self._store.register_internal_audit(
                actor=requester,
                ip=ticket.get("source_ip"),
                action=action,
                entity="tbsss_tickets",
                entity_id=tid,
                detail=detail,
            )

            return tid

    def get(self, id):
        """Retorna dict com dados do ticket pelo ID ou lanca RepoNotFound."""
        with self._store.lock_tickets:
            if id not in self._store.tickets:
                raise RepoNotFound("Ticket ID %s nao encontrado" % id)
            return copy.deepcopy(self._store.tickets[id])

    def list(self, filters=None, page=1, size=20, environment_scope=None):
        """Lista tickets com paginacao, filtros e escopo de ambientes."""
        filters = filters or {}
        with self._store.lock_tickets:
            items = list(self._store.tickets.values())

            # Escopo de ambientes autorizados ao perfil
            if environment_scope is not None:
                envs_allowed = set(environment_scope)
                items = [t for t in items if t.get("environment") in envs_allowed]

            stat_f = filters.get("status")
            if stat_f:
                if isinstance(stat_f, (list, tuple, set)):
                    stat_set = set(stat_f)
                    items = [t for t in items if t.get("status") in stat_set]
                else:
                    items = [t for t in items if t.get("status") == stat_f]

            env_f = filters.get("environment")
            if env_f:
                items = [t for t in items if t.get("environment") == env_f]

            sid_f = filters.get("script_id")
            if sid_f is not None:
                items = [t for t in items if t.get("script_id") == int(sid_f)]

            usr_f = filters.get("requested_by")
            if usr_f:
                items = [t for t in items if t.get("requested_by") == usr_f]

            pair_f = filters.get("parent_ticket_id")
            if pair_f is not None:
                items = [t for t in items if t.get("parent_ticket_id") == int(pair_f)]

            source_f = filters.get("source")
            if source_f == "manual":
                items = [t for t in items if t.get("schedule_id") is None]
            elif source_f == "agendamento":
                items = [t for t in items if t.get("schedule_id") is not None]

            dt_ini = filters.get("created_from")
            if dt_ini:
                items = [t for t in items if t.get("created_at") and t["created_at"] >= dt_ini]

            dt_end = filters.get("created_to")
            if dt_end:
                items = [t for t in items if t.get("created_at") and t["created_at"] < dt_end]

            # Ordenacao estavel padrao: created_at DESC, id DESC
            items.sort(key=lambda x: (x.get("created_at") or self._store.now(), x["id"]), reverse=True)
            # Listagens nunca trazem CLOB (contrato RepoTickets.listar).
            return paginate([_without(t, _COLUMNS_CLOB) for t in items], page=page, size=size)

    def last_runs(self, script_ids, environment_scope=None, requester=None):
        """Ultimo ticket de cada script no escopo, sem LOB (contrato RepoTickets)."""
        ids = set(int(i) for i in script_ids)
        envs = None if environment_scope is None else set(environment_scope)
        with self._store.lock_tickets:
            best = {}
            for t in self._store.tickets.values():
                if t["script_id"] not in ids or (envs is not None and t["environment"] not in envs):
                    continue
                if requester is not None and t["requested_by"] != requester:
                    continue
                key = (t["created_at"], t["id"])
                current = best.get(t["script_id"])
                if current is None or key > (current["created_at"], current["id"]):
                    best[t["script_id"]] = t
            return dict((sid, {"id": t["id"], "status": t["status"], "status_reason": t.get("status_reason"),
                               "created_at": t["created_at"], "finished_at": t.get("finished_at")})
                        for sid, t in best.items())

    def script_history(self, script_id, since, environment_scope=None, requester=None, limit=5000):
        """Tickets do script desde a data, no escopo, sem LOB (contrato RepoTickets)."""
        envs = None if environment_scope is None else set(environment_scope)
        with self._store.lock_tickets:
            items = [t for t in self._store.tickets.values()
                     if t["script_id"] == int(script_id) and t["created_at"] >= since
                     and (envs is None or t["environment"] in envs)
                     and (requester is None or t["requested_by"] == requester)]
            items.sort(key=lambda t: (t["created_at"], t["id"]))
            items = items[-int(limit):] if limit else items
            return [dict((k, t.get(k)) for k in ("id", "status", "status_reason", "created_at", "started_at",
                                                 "finished_at")) for t in items]

    def answers(self, ticket_id):
        """Retorna lista de dicts com respostas do ticket."""
        with self._store.lock_tickets:
            resps = [
                r for r in self._store.ticket_answer.values()
                if r["ticket_id"] == ticket_id
            ]
            resps.sort(key=lambda x: x["id"])
            return copy.deepcopy(resps)

    def request_cancel(self, id, actor, ip):
        """Logica de cancelamento do no web (README §5.6), auditada em nome de quem cancelou.

        Cancelar ou sinalizar grava updated_* com o ator; as solicitacoes sem efeito nao (CR-006).
        """
        with self._store.lock_tickets:
            actor = self._store.record_actor(actor=actor)
            if id not in self._store.tickets:
                raise RepoNotFound("Ticket ID %s nao encontrado" % id)

            t = self._store.tickets[id]
            st = t.get("status")

            def auditar(result):
                self._store.register_internal_audit(
                    actor=actor, ip=ip, action="TICKET_CANCEL", entity="tbsss_tickets", entity_id=id,
                    detail=u"resultado: %s" % result)

            if st not in ("PENDING", "RUNNING"):
                auditar(u"sem efeito: ticket encerrado")
                return "TERMINAL"
            if st == "RUNNING" and t.get("cancel_requested") == "Y":
                auditar(u"já sinalizado")
                return "JA_SINALIZADO"

            if st == "PENDING":
                t["cancel_requested"] = "Y"
                t["status"] = "CANCELLED"
                t["status_reason"] = "CANCEL_USER"
                t["return_code"] = -1
                t["finished_at"] = self._store.now()
                self._store.stamp_update(t, actor)

                auditar(u"cancelado")
                return "CANCELADO"

            if st == "RUNNING":
                t["cancel_requested"] = "Y"
                self._store.stamp_update(t, actor)

                auditar(u"sinalizado")
                return "SINALIZADO"
