# -*- coding: utf-8 -*-
"""Contrato do repositorio de Parametros CSV (tbsss_param_records).

Paridade estrita entre RepoParamRecordsOracle e RepoParamRecordsFake.
"""
from typing import Any, Dict, List, Optional

AUDIT_ENTITY = "tbsss_param_records"
VAL_COLUMNS = (
    "val_01", "val_02", "val_03", "val_04", "val_05",
    "val_06", "val_07", "val_08", "val_09", "val_10",
)


class RepoParamRecords(object):
    """Interface de persistencia para tbsss_param_records (Oracle e FAKE)."""

    def list(
        self,
        filters: Optional[Dict[str, Any]] = None,
        page: int = 1,
        size: int = 20,
    ) -> Dict[str, Any]:
        """Lista registros paginados por group_code, sort_order e id."""
        raise NotImplementedError

    def list_active_ordered(self) -> List[Dict[str, Any]]:
        """Lista registros ativos (active = 'Y') ordenados por group_code, sort_order e id."""
        raise NotImplementedError

    def get(self, record_id: int) -> Optional[Dict[str, Any]]:
        """Retorna um registro pelo ID ou None."""
        raise NotImplementedError

    def insert(
        self,
        data: Dict[str, Any],
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Insere um novo registro e grava auditoria na mesma transacao."""
        raise NotImplementedError

    def update(
        self,
        record_id: int,
        data: Dict[str, Any],
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
        expected: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Atualiza um registro existente (FOR UPDATE WAIT 5) com auditoria."""
        raise NotImplementedError

    def set_active(
        self,
        record_id: int,
        active: str,
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Alterna o campo active ('Y'/'N') com lock FOR UPDATE WAIT 5 e auditoria."""
        raise NotImplementedError

    def delete(
        self,
        record_id: int,
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Exclui fisicamente um registro (FOR UPDATE WAIT 5) com auditoria."""
        raise NotImplementedError
