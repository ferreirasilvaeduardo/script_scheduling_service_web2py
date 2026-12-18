# -*- coding: utf-8 -*-
"""Cadastro de grupos de execução (CR-042 G2): bateria comum ao FAKE e ao Oracle e SQL 11gR2.

BaseRepoExecGroupsContract roda no FAKE aqui; a parte com o Oracle real fica em
tests/integration/oracle/test_repo_exec_groups_oracle.py (SSS_TEST_ORACLE=1, owner descartável).
Cada teste cria a própria massa (ambientes e scripts) pelos repositórios, sem depender do seed.
"""
from tests.support import _testenv  # noqa: F401

import inspect
import os
import types
import unittest
from unittest import mock

from sss.core import security
from sss.core import sql_ident
from sss.persistence import repo_factory
from sss.persistence.contracts import repo_exec_groups
from sss.persistence.oracle import exec_groups as oracle_exec_groups
from sss.persistence.repo_errors import RepoConflict, RepoNotFound, RepoViolation
from tests.unit.persistence.test_repo_contract import _Fixtures

_AUDIT = {"actor": "admin", "ip": "127.0.0.1", "action": "CREATE", "detail": "grupo de teste"}


class GroupFixtures(object):
    """Massa comum às baterias dos grupos: ambientes, script e grupos com nome próprio do teste."""

    def obter_repo(self, name):
        raise NotImplementedError

    @property
    def m(self):
        if getattr(self, "_fixtures", None) is None:
            self._fixtures = _Fixtures(self.obter_repo)
        return self._fixtures

    def note_group(self, gid):
        """Anota o grupo criado (a limpeza do Oracle real apaga só esses)."""
        groups = getattr(self, "_groups", None)
        if groups is None:
            groups = self._groups = []
        groups.append(gid)
        return gid

    def cn(self, kind, entity, suffix):
        """Nome lógico (sempre tbsss_, README §2.5), como o RepoViolation dos dois backends."""
        return "%s_tbsss_%s_%s" % (kind, sql_ident.TABLES[entity]["abrev"], suffix)

    def base(self):
        if getattr(self, "_base", None) is None:
            env_a, env_b = self.m.environment("GA"), self.m.environment("GB")
            scr = self.m.script("g")
            self._base = {"a": env_a["name"], "b": env_b["name"], "scr": scr["id"]}
        return self._base

    def steps(self, *pairs):
        b = self.base()
        return [{"script_id": b["scr"], "environment": b[env], "on_failure": fail,
                 "params_json": params} for env, fail, params in pairs]

    def new_group(self, label="g", steps=None, **extra):
        data = dict({"name": "TST %s %s" % (self.m.suf, label), "description": "Grupo de teste",
                     "steps": steps if steps is not None else self.steps(("a", "STOP", None))},
                    **extra)
        group = self.obter_repo("exec_groups").insert(data, actor=self.m.actor)
        self.note_group(group["id"])
        return group


class BaseRepoExecGroupsContract(GroupFixtures):
    """Bateria comum do cadastro (FAKE e Oracle real)."""

    def test_inclui_le_e_lista(self):
        repo = self.obter_repo("exec_groups")
        group = self.new_group("L", self.steps(("a", "STOP", '{"x": "1"}'), ("b", "CONTINUE", "")))
        self.assertEqual((group["active"], group["created_by"], group["updated_by"]),
                         ("Y", self.m.actor, None))
        self.assertEqual([(s["step_order"], s["environment"], s["on_failure"], s["params_json"])
                          for s in group["steps"]],
                         [(1, self.base()["a"], "STOP", '{"x": "1"}'),
                          (2, self.base()["b"], "CONTINUE", None)])
        self.assertEqual(repo.get(group["id"]), group)
        page = repo.list({"name": "tst %s l" % self.m.suf})
        self.assertEqual(page["total"], 1)
        item = page["items"][0]
        self.assertEqual((item["id"], item["step_count"]), (group["id"], 2))
        self.assertNotIn("steps", page["items"][0])
        with self.assertRaises(RepoNotFound):
            repo.get(-1)

    def test_regras_das_colunas_e_fks_nao_gravam(self):
        repo = self.obter_repo("exec_groups")
        first = self.new_group("R")
        pattern = {"name": "tst %s r" % self.m.suf}
        cases = (
            ({"name": first["name"]}, self.cn("uk", "exec_groups", "name")),
            ({"active": "X"}, self.cn("ck", "exec_groups", "active")),
            ({"steps": [{"script_id": self.base()["scr"], "environment": self.base()["a"],
                         "on_failure": "IGNORE"}]}, self.cn("ck", "exec_group_steps", "fail")),
            ({"steps": [{"script_id": -5, "environment": self.base()["a"]}]},
             self.cn("fk", "exec_group_steps", "scr")),
            ({"steps": [{"script_id": self.base()["scr"], "environment": "TST_NAO_EXISTE"}]},
             self.cn("fk", "exec_group_steps", "env")),
        )
        for extra, constraint in cases:
            with self.subTest(constraint=constraint):
                data = dict({"name": "TST %s R2" % self.m.suf}, **extra)
                with self.assertRaises(RepoViolation) as error:
                    repo.insert(data, actor=self.m.actor)
                self.assertEqual(error.exception.constraint, constraint)
        for data in ({"name": " "}, {"name": "x" * 61}, {"name": "ok", "description": "d" * 401}):
            with self.assertRaises(RepoViolation):
                repo.insert(data, actor=self.m.actor)
        with self.assertRaises(RepoViolation):
            repo.insert({"name": "TST %s R3" % self.m.suf})  # sem ator
        self.assertEqual(repo.list(pattern)["total"], 1)

    def test_altera_passos_por_diferenca(self):
        repo = self.obter_repo("exec_groups")
        group = self.new_group("D", self.steps(("a", "STOP", None), ("b", "STOP", None),
                                               ("a", "CONTINUE", None)))
        new_steps = self.steps(("a", "STOP", None), ("b", "CONTINUE", '{"y": 2}'))
        changed = repo.update(group["id"], {"steps": new_steps, "description": None},
                              expected={"steps": group["steps"]}, actor="editor")
        self.assertEqual(len(changed["steps"]), 2)
        one, two = changed["steps"]
        self.assertEqual((one["id"], one["created_by"], one["updated_by"]),
                         (group["steps"][0]["id"], self.m.actor, None))
        self.assertEqual((two["id"], two["on_failure"], two["params_json"], two["updated_by"]),
                         (group["steps"][1]["id"], "CONTINUE", '{"y": 2}', "editor"))
        self.assertEqual((changed["description"], changed["updated_by"]), (None, "editor"))
        grown = repo.update(group["id"], {"steps": new_steps + self.steps(("b", "STOP", None))},
                            actor="editor")
        self.assertEqual([s["step_order"] for s in grown["steps"]], [1, 2, 3])
        self.assertEqual(grown["steps"][2]["created_by"], "editor")

    def test_versao_otimista_e_situacao(self):
        repo = self.obter_repo("exec_groups")
        group = self.new_group("V", self.steps(("a", "STOP", None), ("b", "STOP", None)))
        stale_steps = list(reversed(group["steps"]))
        for expected in ({"name": "outro"}, {"active": "N"}, {"steps": stale_steps},
                         {"steps": group["steps"][:1]}):
            with self.subTest(expected=expected):
                with self.assertRaises(RepoConflict):
                    repo.update(group["id"], {"name": "TST %s V2" % self.m.suf}, expected=expected,
                                actor="editor")
        self.assertEqual(repo.get(group["id"]), group)
        expected = {"active": "Y", "name": group["name"], "steps": group["steps"]}
        off = repo.update(group["id"], {"active": "N"}, expected=expected, actor="editor")
        self.assertEqual((off["active"], off["steps"]), ("N", group["steps"]))
        self.assertEqual(repo.list({"name": "tst %s v" % self.m.suf, "active": "N"})["total"], 1)
        with self.assertRaises(RepoNotFound):
            repo.update(-1, {"active": "Y"}, actor="editor")

    def test_auditoria_na_mesma_operacao(self):
        repo = self.obter_repo("exec_groups")
        audit_repo = self.obter_repo("audit")
        group = repo.insert({"name": "TST %s A" % self.m.suf,
                             "steps": self.steps(("a", "STOP", None))},
                            audit=dict(_AUDIT, actor=self.m.actor))
        self.note_group(group["id"])
        repo.update(group["id"], {"active": "N"},
                    audit=dict(_AUDIT, actor=self.m.actor, action="DEACTIVATE"))
        for action in ("CREATE", "DEACTIVATE"):
            page = audit_repo.list(filters={"action": action, "entity": "tbsss_exec_groups",
                                            "entity_id": group["id"]}, page=1, size=5)
            self.assertEqual(page["total"], 1, action)
        with self.assertRaises(RepoViolation):
            repo.update(group["id"], {"active": "Y"},
                        audit=dict(_AUDIT, actor=self.m.actor, detail="x" * 1001))
        self.assertEqual(repo.get(group["id"])["active"], "N")


class _FakeBackend(object):
    def setUp(self):
        p_iter = mock.patch.object(security, "ITERATIONS", 1000)
        p_iter.start()
        self.addCleanup(p_iter.stop)
        p_env = mock.patch.dict(os.environ, {repo_factory.ENV_DEV_PASSWORD: "senha-dev-teste-123"})
        p_env.start()
        self.addCleanup(p_env.stop)
        repo_factory.configure({"app": {"data_backend": "FAKE"}})
        repo_factory.reset_singletons()
        self.addCleanup(repo_factory.reset_singletons)
        self.addCleanup(repo_factory.configure, None)
        repo_factory.get("catalog")
        self.store = repo_factory._fake_store

    def obter_repo(self, name):
        return repo_factory.get(name)


class TestRepoExecGroupsFake(_FakeBackend, BaseRepoExecGroupsContract, unittest.TestCase):
    """Bateria comum no FAKE, mais as cópias e as assinaturas."""

    def test_devolve_copias(self):
        group = self.new_group("C", self.steps(("a", "STOP", None)))
        repo = self.obter_repo("exec_groups")
        repo.get(group["id"])["steps"][0]["environment"] = "OUTRO"
        repo.list()["items"][0]["name"] = "OUTRO"
        self.assertEqual(repo.get(group["id"]), group)

    def test_assinaturas_iguais_ao_contrato_e_sem_metodo_extra(self):
        contract = repo_exec_groups.RepoExecGroups
        public = set(n for n in dir(contract) if not n.startswith("_"))
        for cls in (type(self.obter_repo("exec_groups")), oracle_exec_groups.RepoExecGroupsOracle):
            for name in public:
                self.assertEqual(list(inspect.signature(getattr(cls, name)).parameters),
                                 list(inspect.signature(getattr(contract, name)).parameters),
                                 (cls, name))
        fake = self.obter_repo("exec_groups")
        extras = set(n for n in dir(fake) if not n.startswith("_") and callable(getattr(fake, n)))
        self.assertEqual(extras - public, set())


def oracle_repo(cls):
    """Repositório Oracle montado pelo construtor real, com owner own e prefixo tbsdev_."""
    cfg = types.SimpleNamespace(oracle=types.SimpleNamespace(owner="own", table_prefix="tbsdev_"))
    return cls(cfg=cfg, secrets=object())


def fake_connection(fetchall=(), rowcount=1):
    """Conexão simulada: o cursor devolve, a cada fetchall, o próximo item de `fetchall`."""
    cursor = mock.Mock()
    cursor.fetchall.side_effect = list(fetchall) + [[]] * 20
    cursor.fetchone.return_value = (1,)
    cursor.rowcount = rowcount
    connection = mock.Mock()
    connection.cursor.return_value = cursor
    context = mock.MagicMock()
    context.__enter__.return_value = connection
    return context, cursor


class TestRepoExecGroupsOracleSql(unittest.TestCase):
    """SQL do RepoExecGroupsOracle com conexão simulada."""

    GROUP = (7, "FECHAMENTO", None, "Y", None, "admin", None, None)

    def step(self, order, env="AMB_A", fail="STOP", params=None):
        return (70 + order, order, 3, env, fail, params, None, "admin", None, None)

    def test_estrutura_sql_11g_e_nomes(self):
        repo = oracle_repo(oracle_exec_groups.RepoExecGroupsOracle)
        self.assertIsInstance(repo, repo_exec_groups.RepoExecGroups)
        self.assertIn("own.tbsdev_exec_groups", repo._sql["LOCK"])
        self.assertTrue(repo._sql["LOCK"].endswith("FOR UPDATE WAIT 5"))
        with open(oracle_exec_groups.__file__, encoding="utf-8") as handle:
            src = handle.read()
        for forbidden in ("FETCH FIRST", "OFFSET", "MERGE", "%s'", "oracledb", "cx_Oracle"):
            self.assertNotIn(forbidden, src)

    def test_inclusao_grava_grupo_passos_e_auditoria(self):
        repo = oracle_repo(oracle_exec_groups.RepoExecGroupsOracle)
        context, cursor = fake_connection([[self.GROUP], [self.step(1), self.step(2)]])
        ids = iter(range(500, 600))
        with mock.patch.object(repo, "write_transaction", return_value=context), \
                mock.patch.object(oracle_exec_groups.db_conn, "next_id",
                                  side_effect=lambda c, s: next(ids)), \
                mock.patch.object(oracle_exec_groups.base, "write_audit") as audit:
            repo.insert({"name": " FECHAMENTO ", "steps": [
                {"script_id": "3", "environment": "AMB_A"},
                {"script_id": 3, "environment": "AMB_A", "on_failure": "CONTINUE",
                 "params_json": ""}]},
                audit=_AUDIT)
        calls = [c[0] for c in cursor.execute.call_args_list]
        self.assertIn("INSERT INTO own.tbsdev_exec_groups", calls[0][0])
        self.assertEqual(calls[0][1], {"name": "FECHAMENTO", "description": None, "active": "Y",
                                       "id": 500, "actor": "admin"})
        step_sql = "INSERT INTO own.tbsdev_exec_group_steps"
        inserts = [b for sql, b in calls if sql.startswith(step_sql)]
        self.assertEqual([(b["id"], b["step_order"], b["on_failure"], b["params_json"])
                          for b in inserts],
                         [(501, 1, "STOP", None), (502, 2, "CONTINUE", None)])
        self.assertEqual(audit.call_args[0][3:], (_AUDIT, "tbsss_exec_groups", 500))

    def test_alteracao_por_diferenca_e_conflito(self):
        repo = oracle_repo(oracle_exec_groups.RepoExecGroupsOracle)
        current = [self.step(1), self.step(2), self.step(3)]
        context, cursor = fake_connection([[self.GROUP], current, [self.GROUP], current[:2]])
        with mock.patch.object(repo, "write_transaction", return_value=context), \
                mock.patch.object(oracle_exec_groups.base, "write_audit"):
            repo.update(7, {"steps": [{"script_id": 3, "environment": "AMB_A"},
                                      {"script_id": 3, "environment": "AMB_B"}]}, actor="editor")
        sqls = [c[0][0] for c in cursor.execute.call_args_list]
        self.assertTrue(sqls[0].endswith("FOR UPDATE WAIT 5"))
        self.assertEqual(sum(s.startswith("UPDATE own.tbsdev_exec_group_steps") for s in sqls), 1)
        deletes = [s for s in sqls if s.startswith("DELETE FROM own.tbsdev_exec_group_steps")]
        self.assertEqual(len(deletes), 1)
        self.assertFalse(any(s.startswith("INSERT") for s in sqls))
        update = [c[0][1] for c in cursor.execute.call_args_list
                  if c[0][0].startswith("UPDATE own.tbsdev_exec_group_steps")][0]
        self.assertEqual((update["step_order"], update["environment"]), (2, "AMB_B"))
        context, cursor = fake_connection([[self.GROUP], current])
        with mock.patch.object(repo, "write_transaction", return_value=context):
            with self.assertRaises(RepoConflict):
                repo.update(7, {"active": "N"}, expected={"active": "N"}, actor="editor")
        self.assertEqual(cursor.execute.call_count, 2)  # só a trava e a leitura dos passos

    def test_lista_com_binds_e_rownum(self):
        repo = oracle_repo(oracle_exec_groups.RepoExecGroupsOracle)
        context, cursor = fake_connection([[self.GROUP + (2, 1)]])
        with mock.patch.object(repo, "read_context", return_value=context):
            page = repo.list({"name": "fe%", "active": "Y"}, page=2, size=10)
        count_sql, count_binds = cursor.execute.call_args_list[0][0]
        page_sql, page_binds = cursor.execute.call_args_list[1][0]
        self.assertIn("ROWNUM <= 10001", count_sql)
        self.assertIn("UPPER(g.name) LIKE :name_f ESCAPE", page_sql)
        self.assertIn("ORDER BY NLSSORT(g.name, 'NLS_SORT=BINARY'), g.id", page_sql)
        self.assertEqual(count_binds, {"name_f": "%FE\\%%", "active_f": "Y"})
        self.assertEqual((page_binds["start_ts"], page_binds["end_ts"]), (10, 20))
        self.assertEqual(page["items"][0]["step_count"], 2)


if __name__ == "__main__":
    unittest.main()
