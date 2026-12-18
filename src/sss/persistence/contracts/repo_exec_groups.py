# -*- coding: utf-8 -*-
"""Contrato do cadastro de grupos de execução (CR-042 G2).

Tabelas tbsss_exec_groups e tbsss_exec_group_steps.

Paridade estrita entre RepoExecGroupsOracle e RepoExecGroupsFake. O grupo tem nome, descrição,
situação e a lista ordenada de passos (script, ambiente, regra de falha e respostas fixas). Os
passos são numerados de 1 em diante, na ordem da lista recebida, e gravados por diferença: o passo
igual na mesma ordem fica como está (created_* preservado, CR-006). Grupo nunca é apagado, só
desativado (CR-042 §8.1). As validações de negócio (script ativo, ambiente homologado, respostas)
são do serviço (G3); aqui ficam só as regras das colunas (CK, tamanhos e NOT NULL).
"""
from typing import Any, Dict, List, Optional, Tuple, cast

from sss.persistence.repo_errors import RepoConflict, RepoViolation

AUDIT_ENTITY = "tbsss_exec_groups"
ON_FAILURE = ("STOP", "CONTINUE")
NAME_MAX = 60
DESCRIPTION_MAX = 400
ENVIRONMENT_MAX = 30
PARAMS_MAX = 4000
STEP_MAX = 999
UK_NAME = "uk_tbsss_egr_name"
CK_ACTIVE = "ck_tbsss_egr_active"
CK_FAIL = "ck_tbsss_egs_fail"
CK_ORDER = "ck_tbsss_egs_ord"
FK_SCRIPT = "fk_tbsss_egs_scr"
FK_ENVIRONMENT = "fk_tbsss_egs_env"
GROUP_FIELDS = ("name", "description", "active")
STEP_FIELDS = ("step_order", "script_id", "environment", "on_failure", "params_json")
_violation = cast(Any, RepoViolation)
_conflict = cast(Any, RepoConflict)


def _text(value: Any) -> Optional[str]:
    """Texto sem espaços nas pontas; vazio vira None ('' é NULL no Oracle)."""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _too_long(field: str) -> Any:
    return _violation("%s excede o tamanho da coluna (ORA-12899)" % field)


def check_group(data: Dict[str, Any]) -> Dict[str, Any]:
    """Nome obrigatório (até 60), descrição até 400 e situação 'Y' ou 'N' (padrão 'Y')."""
    name = _text(data.get("name"))
    if not name:
        raise _violation("nome do grupo e obrigatorio")
    if len(name) > NAME_MAX:
        raise _too_long("nome do grupo")
    description = _text(data.get("description"))
    if description is not None and len(description) > DESCRIPTION_MAX:
        raise _too_long("descricao do grupo")
    active = _text(data.get("active")) or "Y"
    if active not in ("Y", "N"):
        raise _violation("situacao do grupo invalida", constraint=CK_ACTIVE)
    return {"name": name, "description": description, "active": active}


def check_steps(steps: Any) -> List[Dict[str, Any]]:
    """Passos numerados de 1 em diante na ordem da lista, com as regras das colunas de egs.

    script_id obrigatório (inteiro), ambiente obrigatório (até 30), on_failure STOP ou CONTINUE
    (padrão STOP) e params_json até 4.000 (vazio vira None). Mais de 999 passos estoura o
    NUMBER(3) de step_order (ORA-01438).
    """
    items = list(steps or [])
    if len(items) > STEP_MAX:
        raise _violation("grupo com passos demais (ORA-01438)", constraint=CK_ORDER)
    result = []
    for order, step in enumerate(items, 1):
        try:
            script_id = int(step.get("script_id"))
        except (TypeError, ValueError):
            raise _violation("script do passo %d e obrigatorio" % order)
        environment = _text(step.get("environment"))
        if not environment:
            raise _violation("ambiente do passo %d e obrigatorio" % order)
        if len(environment) > ENVIRONMENT_MAX:
            raise _too_long("ambiente do passo %d" % order)
        on_failure = _text(step.get("on_failure")) or "STOP"
        if on_failure not in ON_FAILURE:
            raise _violation("regra de falha do passo %d invalida" % order, constraint=CK_FAIL)
        params = step.get("params_json")
        params = None if params in (None, "") else str(params)
        if params is not None and len(params) > PARAMS_MAX:
            raise _too_long("respostas do passo %d" % order)
        result.append({"step_order": order, "script_id": script_id, "environment": environment,
                       "on_failure": on_failure, "params_json": params})
    return result


def step_key(step: Dict[str, Any]) -> Tuple[Any, ...]:
    """Conteúdo comparável de um passo (ordem, script, ambiente, regra e respostas)."""
    params = step.get("params_json")
    return (int(step["step_order"]), int(step["script_id"]), step["environment"],
            step["on_failure"], None if params == "" else params)


def same_value(current: Any, expected: Any) -> bool:
    """Comparação nula-segura do expected ('' é NULL no Oracle)."""
    return (None if current == "" else current) == (None if expected == "" else expected)


def check_expected(current: Dict[str, Any], expected: Optional[Dict[str, Any]],
                   group_id: Any) -> None:
    """Versão otimista: cada campo de expected (inclusive 'steps') igual ao atual.

    Valor diferente lança RepoConflict.
    """
    for field, value in (expected or {}).items():
        if field == "steps":
            equal = [step_key(s) for s in current.get("steps") or []] == \
                [step_key(s) for s in value or []]
        else:
            equal = same_value(current.get(field), value)
        if not equal:
            raise _conflict("Grupo ID %s alterado por outra operacao (%s)" % (group_id, field))


def plan_steps(current: List[Dict[str, Any]], new: List[Dict[str, Any]]) -> Dict[str, List[Any]]:
    """Diferença por ordem: {'update': [passo novo], 'insert': [passo novo], 'delete': [ordem]}."""
    by_order = dict((int(s["step_order"]), s) for s in current)
    plan = {"update": [], "insert": [], "delete": []}  # type: Dict[str, List[Any]]
    for step in new:
        old = by_order.get(step["step_order"])
        if old is None:
            plan["insert"].append(step)
        elif step_key(old) != step_key(step):
            plan["update"].append(step)
    plan["delete"] = sorted(o for o in by_order if o > len(new))
    return plan


class RepoExecGroups(object):
    """Interface de persistência dos grupos de execução (Oracle e FAKE).

    Colunas de registro (CR-006): toda gravação exige o ator, por audit['actor'] ou actor=;
    sem ator, RepoViolation sem gravar nada. audit: opcional, gravada na mesma transação, na
    entidade tbsss_exec_groups com o id do grupo.
    """

    def list(self, filters: Optional[Dict[str, Any]] = None, page: int = 1,
             size: int = 20) -> Dict[str, Any]:
        """Grupos por nome (ordem binária) e id, em páginas: {'items', 'total', 'page', 'size'}.

        Cada item: id, name, description, active, step_count e as colunas de registro. Filtros
        opcionais: name (trecho, sem diferenciar maiúsculas) e active ('Y' ou 'N').
        """
        raise NotImplementedError

    def get(self, id: int) -> Dict[str, Any]:
        """Grupo com a lista 'steps' em ordem (id, step_order, script_id, environment,
        on_failure, params_json e as colunas de registro); inexistente lança RepoNotFound."""
        raise NotImplementedError

    def insert(self, data: Dict[str, Any], audit: Optional[Dict[str, Any]] = None,
               actor: Optional[str] = None) -> Dict[str, Any]:
        """Inclui o grupo e os passos (data['steps']) numa transação e devolve o get dele.

        Nome repetido: RepoViolation com uk_tbsss_egr_name; script ou ambiente inexistente:
        RepoViolation com a FK do passo.
        """
        raise NotImplementedError

    def update(self, id: int, data: Dict[str, Any], expected: Optional[Dict[str, Any]] = None,
               audit: Optional[Dict[str, Any]] = None,
               actor: Optional[str] = None) -> Dict[str, Any]:
        """Altera os campos presentes em data (name, description, active, steps) e devolve o get.

        Trava o grupo, compara expected (campo a campo; 'steps' pela lista inteira) e, se algum
        valor mudou, RepoConflict sem gravar. Com 'steps', grava por diferença na ordem: passo
        igual fica, passo diferente é alterado, passo novo é incluído e o que sobra é excluído.
        Ativar e desativar são um update de 'active' (padrão dos cadastros).
        """
        raise NotImplementedError
