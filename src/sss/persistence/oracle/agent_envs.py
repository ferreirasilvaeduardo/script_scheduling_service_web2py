# -*- coding: utf-8 -*-
"""Repositório Oracle 11gR2 para tbsss_agent_envs (Agentes por Ambiente, Etapa 2).

SQL estático com binds, nomes qualificados por sql_ident, FOR UPDATE WAIT 5 no ambiente pai e
gravação por diferença (insere e exclui, nunca altera), com auditoria na mesma transação.
Nenhum driver Oracle é importado diretamente (passa por base/db_conn).
"""
from typing import Any, Dict, List, Optional, cast

from sss.persistence import db_conn
from sss.persistence.contracts.repo_agent_envs import (
    AUDIT_ENTITY, RepoAgentEnvs, normalize_agent_codes,
)
from sss.persistence.oracle import base
from sss.persistence.repo_errors import RepoConflict, RepoNotFound

_COLS_LIST = ("id", "agent_code", "environment_id", "environment_name", "created_at", "created_by")
_base = cast(Any, base)
_db = cast(Any, db_conn)


class RepoAgentEnvsOracle(base.BaseRepoOracle, RepoAgentEnvs):
    """Implementação Oracle 11gR2 de RepoAgentEnvs."""

    def __init__(self, cfg: Any = None, secrets: Any = None) -> None:
        _base.BaseRepoOracle.__init__(self, cfg=cfg, secrets=secrets)
        me = cast(Any, self)
        self._tbl = str(me.qualify_table("agent_envs"))
        self._seq = str(me.qualify_sequence("agent_envs"))
        self._env = str(me.qualify_table("environments"))
        self._aud = str(me.qualify_table("audit"))
        self._seq_aud = str(me.qualify_sequence("audit"))

    def _codes_of(self, cur: Any, environment_id: int) -> Dict[str, int]:
        cur.execute(
            "SELECT agent_code, id FROM " + self._tbl + " WHERE environment_id = :environment_id",
            {"environment_id": environment_id},
        )
        return dict((str(r[0]), int(r[1])) for r in cur.fetchall())

    def list(self) -> List[Dict[str, Any]]:
        sql = (
            "SELECT l.id, l.agent_code, l.environment_id, e.name, l.created_at, l.created_by "
            "FROM " + self._tbl + " l JOIN " + self._env + " e ON e.id = l.environment_id "
            "ORDER BY NLSSORT(e.name, 'NLS_SORT=BINARY'), NLSSORT(l.agent_code, 'NLS_SORT=BINARY')"
        )
        with self.read_context() as conn:
            cur = conn.cursor()
            try:
                cur.execute(sql)
                return [dict(cast(Any, self).tuple_to_dict(_COLS_LIST, r)) for r in cur.fetchall()]
            finally:
                cur.close()

    def get(self, environment_id: int) -> List[str]:
        eid = int(environment_id)
        with self.read_context() as conn:
            cur = conn.cursor()
            try:
                cur.execute("SELECT id FROM " + self._env + " WHERE id = :id", {"id": eid})
                if cur.fetchone() is None:
                    raise RepoNotFound("Ambiente ID %s nao encontrado" % eid)
                return sorted(self._codes_of(cur, eid))
            finally:
                cur.close()

    def save(
        self,
        environment_id: int,
        agent_codes: List[str],
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
        expected: Optional[List[str]] = None,
    ) -> List[str]:
        rec_actor = _base.validate_record_actor(audit=audit, actor=actor)
        eid = int(environment_id)
        codes = normalize_agent_codes(agent_codes)
        with self.write_transaction() as conn:
            cur = conn.cursor()
            try:
                cur.execute(
                    "SELECT id FROM " + self._env + " WHERE id = :id FOR UPDATE WAIT 5",
                    {"id": eid},
                )
                if cur.fetchone() is None:
                    raise RepoNotFound("Ambiente ID %s nao encontrado" % eid)
                current = self._codes_of(cur, eid)
                if expected is not None and normalize_agent_codes(expected) != sorted(current):
                    raise RepoConflict(
                        "Agentes do ambiente ID %s alterados por outra operacao" % eid
                    )
                remove = [{"id": current[c]} for c in sorted(current) if c not in codes]
                include = [
                    {"id": int(_db.next_id(conn, self._seq)), "agent_code": c,
                     "environment_id": eid, "actor": rec_actor}
                    for c in codes if c not in current
                ]
                if remove:
                    cur.executemany("DELETE FROM " + self._tbl + " WHERE id = :id", remove)
                if include:
                    cur.executemany(
                        "INSERT INTO " + self._tbl + " (id, agent_code, environment_id, "
                        "created_at, created_by) VALUES (:id, :agent_code, :environment_id, "
                        "SYSDATE, :actor)",
                        include,
                    )
                _base.write_audit(conn, self._aud, self._seq_aud, audit, AUDIT_ENTITY, eid)
                return sorted(self._codes_of(cur, eid))
            finally:
                cur.close()
