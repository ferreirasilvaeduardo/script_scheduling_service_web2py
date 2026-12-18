# -*- coding: utf-8 -*-
"""Repositório de Configurações (tbsss_settings, CR-040, C2) contra o Oracle real.

Mesma bateria de tests.unit.persistence.test_repo_settings. Só roda com SSS_TEST_ORACLE=1 e owner
descartável (SSS_TEST_*): grava linhas e auditoria, que num banco compartilhado ficariam para trás.
Exige o esquema com 20 tabelas (README §11.1, exceção D-C2).
"""
import os
import unittest

from tests.support import _testenv  # noqa: F401
from tests.unit.persistence.test_repo_contract import _OracleContract
from tests.unit.persistence.test_repo_settings import BaseRepoSettingsContract


@unittest.skipUnless(os.environ.get("SSS_TEST_ORACLE") == "1",
                     "Testes Oracle reais desligados (SSS_TEST_ORACLE=1)")
class TestRepoSettingsOracle(_OracleContract, BaseRepoSettingsContract, unittest.TestCase):
    """Bateria comum do RepoSettings no Oracle, com escopos próprios limpos a cada teste."""

    @classmethod
    def setUpClass(cls):
        from tests.support import _oracle_test_support
        if _oracle_test_support.schema_mode() != _oracle_test_support.DISPOSABLE_MODE:
            raise unittest.SkipTest("Owner compartilhado: as configuracoes so sao gravadas em "
                                    "owner descartavel SSS_TEST_* (README §2.5)")
        super(TestRepoSettingsOracle, cls).setUpClass()

    def setUp(self):
        super(TestRepoSettingsOracle, self).setUp()
        self._clean()

    def tearDown(self):
        self._clean()
        super(TestRepoSettingsOracle, self).tearDown()

    def obter_repo(self):
        from sss.persistence import repo_factory
        return repo_factory.get("settings")


if __name__ == "__main__":
    unittest.main()
