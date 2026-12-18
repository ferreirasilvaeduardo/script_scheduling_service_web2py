# -*- coding: utf-8 -*-
"""Grupos de execução (CR-042 G2) contra o Oracle real: cadastro e execuções.

Mesmas baterias de tests.unit.persistence.test_repo_exec_groups e test_repo_group_runs. Só roda
com SSS_TEST_ORACLE=1 e owner descartável (SSS_TEST_*): grava grupos, execuções e auditoria,
que num banco compartilhado ficariam para trás. Exige o esquema com 24 tabelas (README §11.1,
exceção D-G1).
A limpeza apaga as execuções e os grupos criados (os passos vão pelo ON DELETE CASCADE) antes da
massa comum (_OracleContract).
"""
import os
import unittest

from tests.support import _testenv  # noqa: F401
from tests.unit.persistence.test_repo_contract import _OracleContract
from tests.unit.persistence.test_repo_exec_groups import BaseRepoExecGroupsContract
from tests.unit.persistence.test_repo_group_runs import BaseRepoGroupRunsContract


class _ExecGroupsOracle(_OracleContract):

    @classmethod
    def setUpClass(cls):
        from tests.support import _oracle_test_support
        if _oracle_test_support.schema_mode() != _oracle_test_support.DISPOSABLE_MODE:
            raise unittest.SkipTest("Owner compartilhado: os grupos so sao gravados em owner "
                                    "descartavel SSS_TEST_* (README §2.5)")
        super(_ExecGroupsOracle, cls).setUpClass()

    def tearDown(self):
        groups = getattr(self, "_groups", None) or []
        if groups:
            repo = self.obter_repo("group_runs")
            conn = repo._obter_conexao()
            try:
                cur = conn.cursor()
                binds = dict(("g%d" % n, gid) for n, gid in enumerate(groups))
                marks = ", ".join(":" + k for k in binds)
                cur.execute("DELETE FROM " + repo.qualify_table("group_runs")
                            + " WHERE group_id IN (" + marks + ")", binds)
                cur.execute("DELETE FROM " + repo.qualify_table("exec_groups")
                            + " WHERE id IN (" + marks + ")", binds)
                conn.commit()
            finally:
                conn.close()
        super(_ExecGroupsOracle, self).tearDown()

    def set_state(self, run_id, status, steps):
        repo = self.obter_repo("group_runs")
        conn = repo._obter_conexao()
        try:
            cur = conn.cursor()
            current = max(n for n, (_, ticket) in enumerate(steps, 1) if ticket is not None)
            cur.execute("UPDATE " + repo.qualify_table("group_runs") + " SET status = :status, "
                        "current_step = :current_step, finished_at = CASE WHEN :status = "
                        "'RUNNING' THEN NULL ELSE SYSDATE END WHERE id = :id",
                        {"status": status, "current_step": current, "id": run_id})
            for order, (step_status, ticket_id) in enumerate(steps, 1):
                cur.execute("UPDATE " + repo.qualify_table("group_run_steps") + " SET status = "
                            ":status, ticket_id = :ticket_id WHERE run_id = :run_id AND "
                            "step_order = :step_order",
                            {"status": step_status, "ticket_id": ticket_id, "run_id": run_id,
                             "step_order": order})
            conn.commit()
        finally:
            conn.close()


@unittest.skipUnless(os.environ.get("SSS_TEST_ORACLE") == "1",
                     "Testes Oracle reais desligados (SSS_TEST_ORACLE=1)")
class TestRepoExecGroupsOracle(_ExecGroupsOracle, BaseRepoExecGroupsContract, unittest.TestCase):
    """Bateria comum do cadastro no Oracle."""


@unittest.skipUnless(os.environ.get("SSS_TEST_ORACLE") == "1",
                     "Testes Oracle reais desligados (SSS_TEST_ORACLE=1)")
class TestRepoGroupRunsOracle(_ExecGroupsOracle, BaseRepoGroupRunsContract, unittest.TestCase):
    """Bateria comum das execuções no Oracle."""


if __name__ == "__main__":
    unittest.main()
