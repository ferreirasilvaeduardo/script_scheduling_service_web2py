# -*- coding: utf-8 -*-
"""Armazem em memoria compartilhado para o backend FAKE (README §2.5).

Mantem tabelas, sequencias, relogio injetavel e locks de sincronizacao por agregado.
"""
import collections
import copy
import datetime
import threading

from sss.persistence.repo_errors import RepoViolation
from sss.core.sql_ident import ACTOR_MAX

# Limites de tbsss_audit (README §4.4, §10 tabela 16).
_ACTOR_MAX = 40
_DETAIL_MAX = 1000


class FakeDataStore(object):
    """Armazenamento central em memoria simulando as tabelas Oracle."""

    def __init__(self, clock=None):
        self.lock_users = threading.RLock()
        self.lock_rbac = threading.RLock()
        self.lock_catalog = threading.RLock()
        self.lock_tickets = threading.RLock()
        self.lock_schedules = threading.RLock()
        self.lock_audit = threading.RLock()
        self.lock_agents = threading.RLock()
        self.lock_upload_dirs = threading.RLock()
        self.lock_param_records = threading.RLock()
        # Grupos de execucao (CR-042 G2). Ordem: lock_group_runs antes de lock_exec_groups.
        self.lock_group_runs = threading.RLock()
        self.lock_exec_groups = threading.RLock()

        self._clock_fn = clock or (lambda: datetime.datetime.now().replace(microsecond=0))

        self.environments = collections.OrderedDict()
        self.profiles = collections.OrderedDict()
        self.features = collections.OrderedDict()
        self.profile_feature = collections.OrderedDict()
        self.profile_env = collections.OrderedDict()
        self.profile_script = collections.OrderedDict()
        self.scripts = collections.OrderedDict()
        self.script_env = collections.OrderedDict()
        self.users = collections.OrderedDict()
        self.parameters = collections.OrderedDict()
        self.script_param = collections.OrderedDict()
        self.schedules = collections.OrderedDict()
        self.tickets = collections.OrderedDict()
        self.agents = collections.OrderedDict()
        # Diretorios de Upload em disco (tabela 17, Fase 2/5).
        self.upload_dirs = collections.OrderedDict()
        # Parametros CSV globais (tabela 18).
        self.param_records = collections.OrderedDict()
        # Agentes por Ambiente (tabela 19, Etapa 2): protegido por lock_catalog, como o ambiente pai.
        self.agent_envs = collections.OrderedDict()
        # Configuracoes (tabela 20, CR-040 C1): comeca vazia, sem seed; o repositorio chega na C2.
        self.settings = collections.OrderedDict()
        # Grupos de execucao (tabelas 21 a 24, CR-042): comecam vazias, sem seed.
        self.exec_groups = collections.OrderedDict()
        self.exec_group_steps = collections.OrderedDict()
        self.group_runs = collections.OrderedDict()
        self.group_run_steps = collections.OrderedDict()
        self.audit = collections.OrderedDict()
        # Linha unica de controle (tabela 16, CR-007 D4): versao do esquema.
        self.control = collections.OrderedDict()

        self.seqs = collections.defaultdict(int)
        # Agentes "vivos" do seed: o heartbeat acompanha o relogio a cada leitura (protegido por lock_agents).
        self.agents_hb_simulated = set()

    def now(self):
        """Retorna o instante atual naive sem microssegundos conforme o relogio injetavel."""
        dt = self._clock_fn()
        if hasattr(dt, "replace"):
            return dt.replace(microsecond=0)
        return dt

    def set_clock(self, clock):
        """Atualiza a funcao de relogio injetavel."""
        self._clock_fn = clock

    def next_id(self, table):
        """Simula a obtencao de sequence.NEXTVAL do Oracle."""
        self.seqs[table] += 1
        return self.seqs[table]

    def register_internal_audit(self, actor, ip, action, entity, entity_id=None, detail=None, id=None):
        """Grava registro de auditoria dentro do lock do agregado atual."""
        # Paridade com o Oracle (README §2.5): ator NOT NULL e limites de coluna, sem valor padrao.
        if not actor:
            raise RepoViolation("ator da auditoria e obrigatorio")
        if len(actor) > _ACTOR_MAX or (detail is not None and len(detail) > _DETAIL_MAX):
            raise RepoViolation("auditoria excede o tamanho da coluna (ORA-12899)")
        with self.lock_audit:
            aid = id if id is not None else self.next_id("tbsss_audit")
            if aid in self.audit:
                raise RepoViolation("id de auditoria ja usado", constraint="pk_tbsss_audit")
            reg = {
                "id": aid,
                "actor": actor,
                "source_ip": ip,
                "action": action,
                "entity": entity,
                "entity_id": entity_id,
                "detail": detail,
                "created_at": self.now(),
            }
            self.audit[aid] = copy.deepcopy(reg)
            return copy.deepcopy(reg)

    def record_actor(self, audit=None, actor=None):
        """Ator das colunas de registro (CR-006, README §10): audit['actor'] ou actor=, obrigatorio.

        Chamado antes de qualquer gravacao: sem ator, nada e gravado (paridade com created_by NOT NULL).
        """
        value = (audit or {}).get("actor") or actor
        if not value:
            raise RepoViolation("ator das colunas de registro e obrigatorio")
        if len(value) > ACTOR_MAX:
            raise RepoViolation("ator excede o tamanho da coluna (ORA-12899)")
        return value

    def stamp_insert(self, reg, actor):
        """created_at (o informado ou SYSDATE) e created_by; updated_* nulos ate a 1a alteracao."""
        if not reg.get("created_at"):
            reg["created_at"] = self.now()
        reg["created_by"] = actor
        reg["updated_at"] = None
        reg["updated_by"] = None
        return reg

    def stamp_update(self, reg, actor):
        """updated_at = SYSDATE e updated_by em toda alteracao de negocio; created_* nunca muda."""
        reg["updated_at"] = self.now()
        reg["updated_by"] = actor
        return reg

    def check_fk(self, exists, constraint):
        """FK do Oracle emulada: referencia inexistente vira RepoViolation com o nome da FK (README §2.5)."""
        if not exists:
            raise RepoViolation("Referencia inexistente (%s)" % constraint, constraint=constraint)

    def environment_exists(self, name):
        return any(a["name"] == name for a in self.environments.values())

    def login_exists(self, login):
        return any(u["login"] == login for u in self.users.values())

    def reset(self):
        """Limpa todas as colecoes e sequencias em memoria."""
        with self.lock_users:
            with self.lock_rbac:
                with self.lock_catalog:
                    with self.lock_tickets:
                        with self.lock_schedules:
                            with self.lock_audit:
                                with self.lock_agents, self.lock_upload_dirs, \
                                        self.lock_group_runs, self.lock_exec_groups:
                                    self.environments.clear()
                                    self.profiles.clear()
                                    self.features.clear()
                                    self.profile_feature.clear()
                                    self.profile_env.clear()
                                    self.profile_script.clear()
                                    self.scripts.clear()
                                    self.script_env.clear()
                                    self.users.clear()
                                    self.parameters.clear()
                                    self.script_param.clear()
                                    self.schedules.clear()
                                    self.tickets.clear()
                                    self.agents.clear()
                                    self.upload_dirs.clear()
                                    self.agent_envs.clear()
                                    self.settings.clear()
                                    self.exec_groups.clear()
                                    self.exec_group_steps.clear()
                                    self.group_runs.clear()
                                    self.group_run_steps.clear()
                                    self.audit.clear()
                                    self.control.clear()
                                    self.seqs.clear()
                                    self.agents_hb_simulated.clear()


LIMIT_TOTAL_PAGINATION = 10001


def paginate(items, page=1, size=20):
    """Pagina deterministica com total limitado a 10.001 (README §10)."""
    total_capped = len(items) >= LIMIT_TOTAL_PAGINATION
    total = min(len(items), LIMIT_TOTAL_PAGINATION)
    # Valor nao numerico propaga ValueError/TypeError: o controller valida a entrada antes.
    p = 1 if page is None else int(page)
    t = 20 if size is None else int(size)

    if p < 1:
        p = 1
    if t < 1:
        t = 20

    start = (p - 1) * t
    end = start + t
    slice_value = items[start:end]
    return {
        "items": copy.deepcopy(slice_value),
        "total": total,
        "page": p,
        "size": t,
        "total_capped": total_capped,
    }
