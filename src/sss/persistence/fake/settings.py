# -*- coding: utf-8 -*-
"""Repositório FAKE em memória para tbsss_settings (CR-040, C2; paridade com o Oracle).

Usa o lock_catalog do armazém, como o FOR UPDATE do Oracle. A UK (escopo, chave) diferencia
maiúsculas de minúsculas, como no Oracle, e o valor vazio é recusado como o NOT NULL ('' é NULL).
"""
import copy
from typing import Any, Dict, Iterable, List, Optional, cast

from sss.persistence.contracts.repo_settings import (
    AUDIT_ENTITY, RepoSettings, check_key, check_value, normalize_scope, normalize_scopes,
)
from sss.persistence.repo_errors import RepoConflict, RepoViolation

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


class RepoSettingsFake(RepoSettings):
    """Implementação em memória de RepoSettings com paridade estrita ao Oracle."""

    def __init__(self, store: Any) -> None:
        self._store = store

    def _find(self, scope: str, key: str) -> Optional[Dict[str, Any]]:
        for row in self._store.settings.values():
            if row["scope"] == scope and row["setting_key"] == key:
                return cast(Dict[str, Any], row)
        return None

    def _conflict(self, scope: str, key: str) -> Any:
        return RepoConflict("Configuracao %s %s alterada por outra operacao" % (scope, key))

    def list(self, scopes: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
        wanted = normalize_scopes(scopes)
        with self._store.lock_catalog:
            rows = [row for row in self._store.settings.values()
                    if wanted is None or row["scope"] in wanted]
            rows.sort(key=lambda r: (r["scope"], r["setting_key"]))
            return copy.deepcopy(rows)

    def save(
        self,
        scope: str,
        key: str,
        value: str,
        expected: Optional[str],
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
    ) -> bool:
        rec_actor = self._store.record_actor(audit=audit, actor=actor)
        scope_n, key_n, value_n = normalize_scope(scope), check_key(key), check_value(value)
        with self._store.lock_catalog:
            row = self._find(scope_n, key_n)
            current = row["setting_value"] if row is not None else None
            if current != expected:
                raise self._conflict(scope_n, key_n)
            if current == value_n:
                return False
            if audit:
                # Valida a auditoria antes de gravar (o Oracle desfaz a transação inteira).
                _check_audit(audit)
            if row is None:
                nid = self._store.next_id("tbsss_settings")
                self._store.settings[nid] = self._store.stamp_insert(
                    {"id": nid, "scope": scope_n, "setting_key": key_n,
                     "setting_value": value_n}, rec_actor)
            else:
                row["setting_value"] = value_n
                self._store.stamp_update(row, rec_actor)
            if audit:
                self._store.register_internal_audit(
                    audit["actor"], audit.get("ip"), audit["action"],
                    AUDIT_ENTITY, None, audit.get("detail"),
                )
            return True

    def delete(
        self,
        scope: str,
        key: str,
        expected: Optional[str],
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
    ) -> bool:
        self._store.record_actor(audit=audit, actor=actor)
        scope_n, key_n = normalize_scope(scope), check_key(key)
        with self._store.lock_catalog:
            row = self._find(scope_n, key_n)
            current = row["setting_value"] if row is not None else None
            if current != expected:
                raise self._conflict(scope_n, key_n)
            if row is None:
                return False
            if audit:
                _check_audit(audit)
            del self._store.settings[row["id"]]
            if audit:
                self._store.register_internal_audit(
                    audit["actor"], audit.get("ip"), audit["action"],
                    AUDIT_ENTITY, None, audit.get("detail"),
                )
            return True
