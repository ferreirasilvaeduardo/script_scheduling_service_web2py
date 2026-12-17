# -*- coding: utf-8 -*-
"""Contrato do repositorio de Diretorios de Upload (tbsss_upload_dirs, Fase 2).

Paridade estrita entre RepoUploadDirsOracle e RepoUploadDirsFake.
"""
from typing import Any, Dict, List, Optional

AUDIT_ENTITY = "tbsss_upload_dirs"
ACTION_UPLOAD_FILE = "UPLOAD_FILE"
ACTION_UPLOAD_MKDIR = "UPLOAD_MKDIR"
ACTION_UPLOAD_DOWNLOAD = "UPLOAD_DOWNLOAD"
ACTION_UPLOAD_DELETE = "UPLOAD_DELETE"


class RepoUploadDirs(object):
    """Interface de persistencia para tbsss_upload_dirs (Oracle e FAKE)."""

    def list(
        self,
        filters: Optional[Dict[str, Any]] = None,
        page: int = 1,
        size: int = 20,
    ) -> Dict[str, Any]:
        """Lista diretorios de Upload paginados por code."""
        raise NotImplementedError

    def list_active(self) -> List[Dict[str, Any]]:
        """Lista todos os diretorios ativos (active = 'Y') ordenados por code."""
        raise NotImplementedError

    def get(self, dir_id: int) -> Optional[Dict[str, Any]]:
        """Retorna um diretorio pelo ID ou None."""
        raise NotImplementedError

    def get_by_code(self, code: str) -> Optional[Dict[str, Any]]:
        """Retorna um diretorio pelo CODE ou None."""
        raise NotImplementedError

    def insert(
        self,
        data: Dict[str, Any],
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Insere um novo diretorio de Upload e registra auditoria na mesma transacao."""
        raise NotImplementedError

    def update(
        self,
        dir_id: int,
        data: Dict[str, Any],
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
        expected: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Atualiza um diretorio de Upload existente (FOR UPDATE WAIT 5) com auditoria.

        Com `expected`, compara cada campo com a linha travada e lança RepoConflict se algum
        divergir (versão otimista conferida na mesma transação, ADMIN_CRUD_PATTERN.md);
        sem ele, grava direto.
        """
        raise NotImplementedError

    def register_operation_audit(
        self,
        dir_id: Optional[int],
        actor: str,
        ip: Optional[str],
        action: str,
        detail: str,
    ) -> None:
        """Registra operacao do Explorer (UPLOAD_FILE/MKDIR/DOWNLOAD/DELETE) em tbsss_audit."""
        raise NotImplementedError
