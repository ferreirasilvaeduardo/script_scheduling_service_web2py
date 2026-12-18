# -*- coding: utf-8 -*-
"""Contrato do repositório de Configurações (tbsss_settings, CR-040, fase C2).

Paridade estrita entre RepoSettingsOracle e RepoSettingsFake. Cada linha guarda o valor de uma
chave do catálogo num escopo (GLOBAL, agente* ou web*); sem linha, vale o padrão do catálogo. O
repositório não conhece o catálogo: a chave e o valor são validados pelo serviço (C3). A gravação
e a exclusão ("Voltar ao padrão") usam versão otimista pelo valor lido (None = sem linha) e
auditam na mesma transação, na entidade tbsss_settings com entity_id nulo (CR-040 §8).
"""
import re
from typing import Any, Dict, Iterable, List, Optional, cast

from sss.core import sql_ident
from sss.persistence.repo_errors import RepoViolation

AUDIT_ENTITY = "tbsss_settings"
CK_SCOPE = "ck_tbsss_stg_scope"
UK_SCOPE_KEY = "uk_tbsss_stg_scope_key"
KEY_MAX = 64
VALUE_MAX = 1000
_RE_SCOPE_NAME = re.compile(
    "^(" + sql_ident.AGENT_CODE_PATTERN[1:-1] + "|" + sql_ident.WEB_NAME_PATTERN[1:-1] + ")$"
)
_violation = cast(Any, RepoViolation)


def normalize_scope(scope: Any) -> str:
    """Escopo sem espaços nas pontas; fora de GLOBAL, agente* e web* lança RepoViolation (CK)."""
    text = str(scope if scope is not None else "").strip()
    if text != sql_ident.SETTINGS_SCOPE_GLOBAL and not _RE_SCOPE_NAME.match(text):
        raise _violation("Escopo de configuracao invalido: %s" % text[:40], constraint=CK_SCOPE)
    return text


def check_key(key: Any) -> str:
    """Chave sem espaços nas pontas, obrigatória e com até 64 caracteres (NOT NULL e ORA-12899)."""
    text = str(key if key is not None else "").strip()
    if not text:
        raise _violation("chave de configuracao e obrigatoria")
    if len(text) > KEY_MAX:
        raise _violation("chave de configuracao excede o tamanho da coluna (ORA-12899)")
    return text


def check_value(value: Any) -> str:
    """Valor obrigatório (no Oracle, '' é NULL) e com até 1.000 caracteres (ORA-12899)."""
    text = "" if value is None else str(value)
    if not text:
        raise _violation("valor de configuracao e obrigatorio (vazio volta ao padrao)")
    if len(text) > VALUE_MAX:
        raise _violation("valor de configuracao excede o tamanho da coluna (ORA-12899)")
    return text


def normalize_scopes(scopes: Optional[Iterable[Any]]) -> Optional[List[str]]:
    """Lista ordenada e sem repetição dos escopos do filtro; None mantém "todos"."""
    if scopes is None:
        return None
    return sorted(set(normalize_scope(scope) for scope in scopes))


class RepoSettings(object):
    """Interface de persistência para tbsss_settings (Oracle e FAKE)."""

    def list(self, scopes: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
        """Linhas gravadas, por escopo e chave em ordem binária; `scopes` filtra (vazio = nada).

        Cada item: id, scope, setting_key, setting_value, created_at, created_by, updated_at,
        updated_by. Tabela vazia devolve lista vazia (vale o padrão do catálogo).
        """
        raise NotImplementedError

    def save(
        self,
        scope: str,
        key: str,
        value: str,
        expected: Optional[str],
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
    ) -> bool:
        """Grava o valor da chave no escopo e devolve se gravou.

        `expected` é o valor lido pela tela (None = sem linha); diferente do atual, RepoConflict
        sem gravar. Mesmo valor: não grava nem audita (False). Sem linha, INSERT com created_*;
        com linha, UPDATE com updated_*. Escopo fora da CK, chave ou valor vazio ou longo demais e
        falta de ator lançam RepoViolation. audit: opcional, na mesma transação.
        """
        raise NotImplementedError

    def delete(
        self,
        scope: str,
        key: str,
        expected: Optional[str],
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
    ) -> bool:
        """Apaga a linha ("Voltar ao padrão") e devolve se apagou.

        Sem linha e `expected` None: nada a fazer (False). Valor atual diferente de `expected`:
        RepoConflict sem apagar. audit: opcional, na mesma transação.
        """
        raise NotImplementedError
