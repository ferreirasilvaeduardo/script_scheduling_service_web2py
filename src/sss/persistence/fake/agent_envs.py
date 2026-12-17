# -*- coding: utf-8 -*-
"""Repositório FAKE em memória para tbsss_agent_envs (Etapa 2, paridade com o Oracle).

Usa o lock_catalog do armazém, o mesmo do ambiente pai, como o FOR UPDATE do Oracle.
"""
import copy
from typing import Any, Dict, List, Optional, cast

from sss.persistence.contracts.repo_agent_envs import (
    AUDIT_ENTITY, RepoAgentEnvs, normalize_agent_codes,
)
from sss.persistence.repo_errors import RepoConflict, RepoNotFound, RepoViolation

# Limites de tbsss_audit (README §4.4), os mesmos do armazém e do base.validate_audit_fields.
_ACTOR_MAX = 40
_DETAIL_MAX = 1000
_violation = cast(Any, RepoViolation)


def _check_audit(audit: Dict[str, Any]) -> None:
    actor, detail = audit.get("actor"), audit.get("detail")
    if not actor:
        raise _violation("ator da auditoria e obrigatorio")
    if len(actor) > _ACTOR_MAX or (detail is not None and len(detail) > _DETAIL_MAX):
        raise _violation("auditoria excede o tamanho da coluna (ORA-12899)")


class RepoAgentEnvsFake(RepoAgentEnvs):
    """Implementação em memória de RepoAgentEnvs com paridade estrita ao Oracle."""

    def __init__(self, store: Any) -> None:
        self._store = store

    def _codes_of(self, environment_id: int) -> Dict[str, int]:
        return dict((row["agent_code"], key) for key, row in self._store.agent_envs.items()
                    if row["environment_id"] == environment_id)

    def list(self) -> List[Dict[str, Any]]:
        with self._store.lock_catalog:
            rows = []
            for row in self._store.agent_envs.values():
                env = self._store.environments.get(row["environment_id"])
                if env is None:
                    continue
                rows.append({
                    "id": row["id"], "agent_code": row["agent_code"],
                    "environment_id": row["environment_id"], "environment_name": env["name"],
                    "created_at": row.get("created_at"), "created_by": row.get("created_by"),
                })
            rows.sort(key=lambda r: (r["environment_name"], r["agent_code"]))
            return copy.deepcopy(rows)

    def get(self, environment_id: int) -> List[str]:
        eid = int(environment_id)
        with self._store.lock_catalog:
            if eid not in self._store.environments:
                raise RepoNotFound("Ambiente ID %s nao encontrado" % eid)
            return sorted(self._codes_of(eid))

    def save(
        self,
        environment_id: int,
        agent_codes: List[str],
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
        expected: Optional[List[str]] = None,
    ) -> List[str]:
        rec_actor = self._store.record_actor(audit=audit, actor=actor)
        eid = int(environment_id)
        codes = normalize_agent_codes(agent_codes)
        with self._store.lock_catalog:
            if eid not in self._store.environments:
                raise RepoNotFound("Ambiente ID %s nao encontrado" % eid)
            current = self._codes_of(eid)
            if expected is not None and normalize_agent_codes(expected) != sorted(current):
                raise RepoConflict(
                    "Agentes do ambiente ID %s alterados por outra operacao" % eid)
            if audit:
                # Valida a auditoria antes de gravar (o Oracle desfaz a transação inteira).
                _check_audit(audit)
            for code, key in current.items():
                if code not in codes:
                    del self._store.agent_envs[key]
            for code in codes:
                if code not in current:
                    nid = self._store.next_id("tbsss_agent_envs")
                    self._store.agent_envs[nid] = self._store.stamp_insert(
                        {"id": nid, "agent_code": code, "environment_id": eid}, rec_actor)
            if audit:
                self._store.register_internal_audit(
                    audit["actor"], audit.get("ip"), audit["action"],
                    AUDIT_ENTITY, eid, audit.get("detail"),
                )
            return sorted(self._codes_of(eid))
