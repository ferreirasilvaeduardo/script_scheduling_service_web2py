# -*- coding: utf-8 -*-
"""Contrato do repositório de Agentes por Ambiente (tbsss_agent_envs, Etapa 2).

Paridade estrita entre RepoAgentEnvsOracle e RepoAgentEnvsFake. O vínculo é editado por ambiente:
a gravação substitui a lista de agentes do ambiente por diferença, sob o lock do ambiente, com
versão otimista própria (a lista lida) e auditoria na entidade tbsss_environments. O ambiente não
recebe updated_* na gravação do vínculo, para não mexer na versão do formulário de ambientes.
"""
import re
from typing import Any, Dict, Iterable, List, Optional, cast

from sss.core import sql_ident
from sss.persistence.repo_errors import RepoViolation

AUDIT_ENTITY = "tbsss_environments"
CK_AGENT_CODE = "ck_tbsss_aenv_code"
_RE_AGENT_CODE = re.compile(sql_ident.AGENT_CODE_PATTERN)
_violation = cast(Any, RepoViolation)


def normalize_agent_codes(agent_codes: Optional[Iterable[Any]]) -> List[str]:
    """Lista ordenada e sem repetição dos códigos; código fora de agente* lança RepoViolation."""
    codes = sorted(set(str(code).strip() for code in (agent_codes or ())))
    for code in codes:
        if not _RE_AGENT_CODE.match(code):
            raise _violation("Codigo de agente invalido: %s" % code[:40],
                             constraint=CK_AGENT_CODE)
    return codes


class RepoAgentEnvs(object):
    """Interface de persistência para tbsss_agent_envs (Oracle e FAKE)."""

    def list(self) -> List[Dict[str, Any]]:
        """Lista todos os vínculos, ordenados por nome do ambiente e código do agente.

        Cada item: id, agent_code, environment_id, environment_name, created_at, created_by.
        """
        raise NotImplementedError

    def get(self, environment_id: int) -> List[str]:
        """Códigos de agente do ambiente, em ordem; ambiente inexistente lança RepoNotFound."""
        raise NotImplementedError

    def save(
        self,
        environment_id: int,
        agent_codes: List[str],
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
        expected: Optional[List[str]] = None,
    ) -> List[str]:
        """Substitui os agentes do ambiente por diferença e retorna a lista resultante.

        Código fora de agente* lança RepoViolation (ck_tbsss_aenv_code); ambiente inexistente,
        RepoNotFound; `expected` (lista lida pela tela) diferente da atual, RepoConflict.
        audit: opcional (entidade tbsss_environments), na mesma transação.
        """
        raise NotImplementedError
