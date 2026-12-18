# -*- coding: utf-8 -*-
"""Repositório Oracle 11gR2 para tbsss_settings (Configurações, CR-040, fase C2).

SQL estático com binds, nomes qualificados por sql_ident e FOR UPDATE WAIT 5 na linha da chave.
A inclusão concorrente da mesma chave esbarra na UK uk_tbsss_stg_scope_key e vira RepoConflict,
como a versão otimista. Auditoria na mesma transação (entidade tbsss_settings, entity_id nulo).
Nenhum driver Oracle é importado diretamente (passa por base/db_conn).
"""
from typing import Any, Dict, Iterable, List, Optional, Tuple, cast

from sss.persistence import db_conn
from sss.persistence.contracts.repo_settings import (
    AUDIT_ENTITY, UK_SCOPE_KEY, RepoSettings, check_key, check_value, normalize_scope,
    normalize_scopes,
)
from sss.persistence.oracle import base
from sss.persistence.repo_errors import RepoConflict, RepoViolation

_COLS = ("id", "scope", "setting_key", "setting_value", "created_at", "created_by",
         "updated_at", "updated_by")
_base = cast(Any, base)
_db = cast(Any, db_conn)


class RepoSettingsOracle(base.BaseRepoOracle, RepoSettings):
    """Implementação Oracle 11gR2 de RepoSettings."""

    def __init__(self, cfg: Any = None, secrets: Any = None) -> None:
        _base.BaseRepoOracle.__init__(self, cfg=cfg, secrets=secrets)
        me = cast(Any, self)
        self._tbl = str(me.qualify_table("settings"))
        self._seq = str(me.qualify_sequence("settings"))
        self._aud = str(me.qualify_table("audit"))
        self._seq_aud = str(me.qualify_sequence("audit"))

    def _lock_row(self, cur: Any, scope: str, key: str) -> Optional[Tuple[int, str]]:
        cur.execute(
            "SELECT id, setting_value FROM " + self._tbl + " WHERE scope = :scope "
            "AND setting_key = :setting_key FOR UPDATE WAIT 5",
            {"scope": scope, "setting_key": key},
        )
        row = cur.fetchone()
        return (int(row[0]), str(row[1])) if row is not None else None

    def _conflict(self, scope: str, key: str) -> Any:
        return RepoConflict("Configuracao %s %s alterada por outra operacao" % (scope, key))

    def list(self, scopes: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
        wanted = normalize_scopes(scopes)
        if wanted is not None and not wanted:
            return []
        sql = "SELECT " + ", ".join(_COLS) + " FROM " + self._tbl
        binds: Dict[str, Any] = {}
        if wanted is not None:
            names = [":scope%d" % i for i in range(len(wanted))]
            binds = dict(("scope%d" % i, s) for i, s in enumerate(wanted))
            sql += " WHERE scope IN (" + ", ".join(names) + ")"
        sql += (" ORDER BY NLSSORT(scope, 'NLS_SORT=BINARY'), "
                "NLSSORT(setting_key, 'NLS_SORT=BINARY')")
        with self.read_context() as conn:
            cur = conn.cursor()
            try:
                cur.execute(sql, binds)
                rows = []
                for r in cur.fetchall():
                    item = dict(cast(Any, self).tuple_to_dict(_COLS, r))
                    # O valor volta como gravado (tuple_to_dict apara textos de 1 caractere).
                    item["setting_value"] = r[3]
                    rows.append(item)
                return rows
            finally:
                cur.close()

    def save(
        self,
        scope: str,
        key: str,
        value: str,
        expected: Optional[str],
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
    ) -> bool:
        rec_actor = _base.validate_record_actor(audit=audit, actor=actor)
        scope_n, key_n, value_n = normalize_scope(scope), check_key(key), check_value(value)
        try:
            with self.write_transaction() as conn:
                cur = conn.cursor()
                try:
                    row = self._lock_row(cur, scope_n, key_n)
                    current = row[1] if row is not None else None
                    if current != expected:
                        raise self._conflict(scope_n, key_n)
                    if current == value_n:
                        return False
                    if row is None:
                        cur.execute(
                            "INSERT INTO " + self._tbl + " (id, scope, setting_key, "
                            "setting_value, created_at, created_by) VALUES (:id, :scope, "
                            ":setting_key, :setting_value, SYSDATE, :actor)",
                            {"id": int(_db.next_id(conn, self._seq)), "scope": scope_n,
                             "setting_key": key_n, "setting_value": value_n,
                             "actor": rec_actor},
                        )
                    else:
                        cur.execute(
                            "UPDATE " + self._tbl + " SET setting_value = :setting_value, "
                            "updated_at = SYSDATE, updated_by = :actor WHERE id = :id",
                            {"setting_value": value_n, "actor": rec_actor, "id": row[0]},
                        )
                    _base.write_audit(conn, self._aud, self._seq_aud, audit, AUDIT_ENTITY, None)
                    return True
                finally:
                    cur.close()
        except RepoViolation as exc:
            # Duas inclusões ao mesmo tempo da mesma chave: a segunda é um conflito de versão.
            if getattr(exc, "constraint", None) == UK_SCOPE_KEY:
                raise self._conflict(scope_n, key_n)
            raise

    def delete(
        self,
        scope: str,
        key: str,
        expected: Optional[str],
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
    ) -> bool:
        _base.validate_record_actor(audit=audit, actor=actor)
        scope_n, key_n = normalize_scope(scope), check_key(key)
        with self.write_transaction() as conn:
            cur = conn.cursor()
            try:
                row = self._lock_row(cur, scope_n, key_n)
                current = row[1] if row is not None else None
                if current != expected:
                    raise self._conflict(scope_n, key_n)
                if row is None:
                    return False
                cur.execute("DELETE FROM " + self._tbl + " WHERE id = :id", {"id": row[0]})
                _base.write_audit(conn, self._aud, self._seq_aud, audit, AUDIT_ENTITY, None)
                return True
            finally:
                cur.close()
