# -*- coding: utf-8 -*-
"""Repositório de Configurações (tbsss_settings, CR-040, fase C2): FAKE e SQL Oracle 11gR2.

BaseRepoSettingsContract é a bateria comum aos dois backends; a parte com o Oracle real fica em
tests/integration/oracle/test_repo_settings_oracle.py (SSS_TEST_ORACLE=1, owner descartável).
"""
from tests.support import _testenv  # noqa: F401

import inspect
import os
import re
import unittest
from unittest import mock

from sss.core import security
from sss.core import sql_ident
from sss.persistence import repo_factory
from sss.persistence.contracts import repo_settings
from sss.persistence.oracle import settings as oracle_settings
from sss.persistence.repo_errors import RepoConflict, RepoViolation

_AUDIT = {"actor": "admin", "ip": "127.0.0.1", "action": "SETTINGS_UPDATE",
          "detail": "agente0001 max_parallel_jobs: padrao (8) -> 4"}


class TestSettingsScopeRule(unittest.TestCase):
    """O repositório e a CK ck_tbsss_stg_scope usam a mesma regra de escopo."""

    def test_regra_igual_a_ck(self) -> None:
        ck = sql_ident.TABLES["settings"]["cks"]["scope"]["expr"]
        pattern = re.search(r"REGEXP_LIKE\(scope, '([^']+)'\)", ck).group(1)
        self.assertEqual(repo_settings._RE_SCOPE_NAME.pattern, pattern)
        self.assertEqual(repo_settings.UK_SCOPE_KEY, "uk_tbsss_stg_scope_key")

    def test_normaliza_e_recusa_escopo(self) -> None:
        for ok, expected in (("GLOBAL", "GLOBAL"), (" agente0001 ", "agente0001"),
                             ("web0001", "web0001"), ("agente" + "x" * 24, "agente" + "x" * 24)):
            self.assertEqual(repo_settings.normalize_scope(ok), expected)
        for bad in ("global", "Global", "Agente0001", "worker1", "", None, "web 1",
                    "agente" + "x" * 25, "web" + "x" * 28, "GLOBAL;"):
            with self.subTest(scope=bad):
                with self.assertRaises(RepoViolation) as ctx:
                    repo_settings.normalize_scope(bad)
                self.assertEqual(ctx.exception.constraint, "ck_tbsss_stg_scope")

    def test_limites_de_chave_e_valor(self) -> None:
        self.assertEqual(repo_settings.check_key(" log_level "), "log_level")
        self.assertEqual(repo_settings.check_key("k" * 64), "k" * 64)
        self.assertEqual(repo_settings.check_value(" 4 "), " 4 ")
        self.assertEqual(repo_settings.check_value("v" * 1000), "v" * 1000)
        for bad_key in ("", "   ", None, "k" * 65):
            with self.assertRaises(RepoViolation):
                repo_settings.check_key(bad_key)
        for bad_value in ("", None, "v" * 1001):
            with self.assertRaises(RepoViolation):
                repo_settings.check_value(bad_value)
        self.assertIsNone(repo_settings.normalize_scopes(None))
        self.assertEqual(repo_settings.normalize_scopes(["web1", "GLOBAL", "web1"]),
                         ["GLOBAL", "web1"])


class BaseRepoSettingsContract(object):
    """Bateria comum (FAKE e Oracle real): escopos próprios do teste, limpos no fim."""

    SCOPE = "agente-c2tst"
    OTHER = "web-c2tst"

    def obter_repo(self):
        raise NotImplementedError

    def _clean(self) -> None:
        repo = self.obter_repo()
        for row in repo.list([self.SCOPE, self.OTHER]):
            repo.delete(row["scope"], row["setting_key"], row["setting_value"], actor="teste")

    def _value(self, scope, key):
        rows = [r for r in self.obter_repo().list([scope]) if r["setting_key"] == key]
        return rows[0]["setting_value"] if rows else None

    def test_inclui_altera_e_volta_ao_padrao(self) -> None:
        repo = self.obter_repo()
        self.assertEqual(repo.list([self.SCOPE]), [])
        self.assertTrue(repo.save(self.SCOPE, "max_parallel_jobs", "4", None, audit=_AUDIT))
        row = repo.list([self.SCOPE])[0]
        self.assertEqual((row["scope"], row["setting_key"], row["setting_value"]),
                         (self.SCOPE, "max_parallel_jobs", "4"))
        self.assertEqual((row["created_by"], row["updated_at"], row["updated_by"]),
                         ("admin", None, None))
        self.assertTrue(repo.save(self.SCOPE, "max_parallel_jobs", "6", "4", actor="op.prod"))
        row = repo.list([self.SCOPE])[0]
        self.assertEqual((row["setting_value"], row["created_by"], row["updated_by"]),
                         ("6", "admin", "op.prod"))
        self.assertIsNotNone(row["updated_at"])
        self.assertTrue(repo.delete(self.SCOPE, "max_parallel_jobs", "6", actor="admin"))
        self.assertEqual(repo.list([self.SCOPE]), [])
        # Voltar ao padrão sem linha não faz nada.
        self.assertFalse(repo.delete(self.SCOPE, "max_parallel_jobs", None, actor="admin"))

    def test_mesmo_valor_nao_grava(self) -> None:
        repo = self.obter_repo()
        repo.save(self.SCOPE, "python_isolated", "Y", None, actor="admin")
        before = repo.list([self.SCOPE])
        self.assertFalse(repo.save(self.SCOPE, "python_isolated", "Y", "Y", audit=_AUDIT))
        self.assertEqual(repo.list([self.SCOPE]), before)

    def test_versao_otimista(self) -> None:
        repo = self.obter_repo()
        with self.assertRaises(RepoConflict):
            repo.save(self.SCOPE, "child_umask", "0027", "0022", actor="admin")
        repo.save(self.SCOPE, "child_umask", "0027", None, actor="admin")
        with self.assertRaises(RepoConflict):
            repo.save(self.SCOPE, "child_umask", "0077", None, actor="admin")
        with self.assertRaises(RepoConflict):
            repo.delete(self.SCOPE, "child_umask", "0022", actor="admin")
        with self.assertRaises(RepoConflict):
            repo.delete(self.SCOPE, "extra_path", "/x", actor="admin")
        self.assertEqual(self._value(self.SCOPE, "child_umask"), "0027")

    def test_filtro_ordem_e_caixa(self) -> None:
        repo = self.obter_repo()
        repo.save(self.OTHER, "trusted_proxies", "10.0.0.1", None, actor="admin")
        repo.save(self.SCOPE, "max_parallel_jobs", "2", None, actor="admin")
        repo.save(self.SCOPE, "extra_path", "/opt/bin", None, actor="admin")
        # A chave diferencia maiúsculas de minúsculas, como a UK do Oracle.
        repo.save(self.SCOPE, "Extra_path", "/opt/x", None, actor="admin")
        keys = [(r["scope"], r["setting_key"]) for r in repo.list([self.OTHER, self.SCOPE])]
        scope, other = self.SCOPE, self.OTHER
        self.assertEqual(keys, [(scope, "Extra_path"), (scope, "extra_path"),
                                (scope, "max_parallel_jobs"), (other, "trusted_proxies")])
        self.assertEqual([r["setting_key"] for r in repo.list([self.OTHER])], ["trusted_proxies"])
        self.assertEqual(repo.list([]), [])

    def test_recusas_nao_gravam(self) -> None:
        repo = self.obter_repo()
        cases = (
            ((self.SCOPE, "k", "1", None), {}),  # sem ator
            (("Agente1", "k", "1", None), {"actor": "admin"}),
            ((self.SCOPE, "", "1", None), {"actor": "admin"}),
            ((self.SCOPE, "k" * 65, "1", None), {"actor": "admin"}),
            ((self.SCOPE, "k", "", None), {"actor": "admin"}),
            ((self.SCOPE, "k", "v" * 1001, None), {"actor": "admin"}),
            ((self.SCOPE, "k", "1", None), {"audit": dict(_AUDIT, detail="x" * 1001)}),
        )
        for args, kwargs in cases:
            with self.subTest(args=args[:2], kwargs=sorted(kwargs)):
                with self.assertRaises(RepoViolation):
                    repo.save(*args, **kwargs)
        self.assertEqual(repo.list([self.SCOPE]), [])


class TestRepoSettingsFake(BaseRepoSettingsContract, unittest.TestCase):
    """Bateria comum no FAKE, mais auditoria e o armazém."""

    def setUp(self) -> None:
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
        self.repo = repo_factory.get("settings")
        self.store = repo_factory._fake_store

    def obter_repo(self):
        return self.repo

    def test_comeca_vazio(self) -> None:
        self.assertEqual(self.repo.list(), [])
        self.assertEqual(len(self.store.settings), 0)

    def test_auditoria_na_mesma_operacao(self) -> None:
        audits = len(self.store.audit)
        self.repo.save("agente0001", "max_parallel_jobs", "4", None, audit=_AUDIT)
        self.repo.save("agente0001", "max_parallel_jobs", "4", "4", audit=_AUDIT)  # sem mudança
        back = dict(_AUDIT, detail="agente0001 max_parallel_jobs: 4 -> padrao (8)")
        self.repo.delete("agente0001", "max_parallel_jobs", "4", audit=back)
        self.repo.delete("agente0001", "max_parallel_jobs", None, audit=_AUDIT)  # nada a apagar
        rows = list(self.store.audit.values())[audits:]
        self.assertEqual([(a["entity"], a["entity_id"], a["action"], a["actor"]) for a in rows],
                         [("tbsss_settings", None, "SETTINGS_UPDATE", "admin")] * 2)
        self.assertEqual(rows[1]["detail"], "agente0001 max_parallel_jobs: 4 -> padrao (8)")

    def test_auditoria_invalida_nao_grava(self) -> None:
        self.repo.save("GLOBAL", "log_level", "DEBUG", None, actor="admin")
        before, audits = dict(self.store.settings), len(self.store.audit)
        bad = dict(_AUDIT, detail="x" * 1001)
        with self.assertRaises(RepoViolation):
            self.repo.save("GLOBAL", "log_level", "INFO", "DEBUG", audit=bad)
        with self.assertRaises(RepoViolation):
            self.repo.delete("GLOBAL", "log_level", "DEBUG", audit=bad)
        self.assertEqual(self.store.settings, before)
        self.assertEqual(self.store.settings[1]["setting_value"], "DEBUG")
        self.assertEqual(len(self.store.audit), audits)

    def test_lista_devolve_copia(self) -> None:
        self.repo.save("GLOBAL", "log_level", "DEBUG", None, actor="admin")
        self.repo.list()[0]["setting_value"] = "ERROR"
        self.assertEqual(self.repo.list()[0]["setting_value"], "DEBUG")

    def test_assinaturas_iguais_ao_contrato(self) -> None:
        for name in ("list", "save", "delete"):
            contract = getattr(repo_settings.RepoSettings, name)
            expected = list(inspect.signature(contract).parameters)
            for cls in (type(self.repo), oracle_settings.RepoSettingsOracle):
                params = list(inspect.signature(getattr(cls, name)).parameters)
                self.assertEqual(params, expected, (cls, name))


class TestRepoSettingsOracle(unittest.TestCase):
    """SQL do RepoSettingsOracle com conexão simulada: lock, binds, conflito e auditoria."""

    def _repo(self):
        repo = object.__new__(oracle_settings.RepoSettingsOracle)
        repo._tbl, repo._seq = "own.tbsdev_settings", "own.sq_tbsdev_settings"
        repo._aud, repo._seq_aud = "own.tbsdev_audit", "own.sq_tbsdev_audit"
        return repo

    def _run(self, method, current, *args, **kwargs):
        repo = self._repo()
        cursor = mock.Mock()
        cursor.fetchone.return_value = current
        connection = mock.Mock()
        connection.cursor.return_value = cursor
        transaction = mock.MagicMock()
        transaction.__enter__.return_value = connection
        with mock.patch.object(repo, "write_transaction", return_value=transaction), \
                mock.patch.object(oracle_settings.db_conn, "next_id", return_value=501), \
                mock.patch.object(oracle_settings.base, "write_audit") as audit:
            result = getattr(repo, method)(*args, **kwargs)
        return result, cursor, audit

    def test_estrutura_herda_contrato_e_sql_11g(self) -> None:
        self.assertTrue(issubclass(oracle_settings.RepoSettingsOracle, repo_settings.RepoSettings))
        with open(oracle_settings.__file__, encoding="utf-8") as handle:
            src = handle.read()
        self.assertIn("FOR UPDATE WAIT 5", src)
        for forbidden in ("FETCH FIRST", "OFFSET", "MERGE", "%s'"):
            self.assertNotIn(forbidden, src)

    def test_inclusao_com_lock_binds_e_auditoria(self) -> None:
        result, cursor, audit = self._run("save", None, " agente0001 ", "max_parallel_jobs", "4",
                                          None, audit=_AUDIT)
        self.assertTrue(result)
        lock_sql, lock_binds = cursor.execute.call_args_list[0][0]
        self.assertIn("FOR UPDATE WAIT 5", lock_sql)
        self.assertEqual(lock_binds, {"scope": "agente0001", "setting_key": "max_parallel_jobs"})
        insert_sql, insert_binds = cursor.execute.call_args_list[1][0]
        self.assertIn("INSERT INTO own.tbsdev_settings", insert_sql)
        self.assertEqual(insert_binds, {"id": 501, "scope": "agente0001",
                                        "setting_key": "max_parallel_jobs", "setting_value": "4",
                                        "actor": "admin"})
        audit.assert_called_once()
        self.assertEqual(audit.call_args[0][4:], ("tbsss_settings", None))

    def test_alteracao_e_exclusao(self) -> None:
        result, cursor, audit = self._run("save", (7, "4"), "GLOBAL", "log_level", "DEBUG", "4",
                                          actor="admin")
        self.assertTrue(result)
        update_sql, binds = cursor.execute.call_args_list[1][0]
        self.assertIn("UPDATE own.tbsdev_settings SET setting_value = :setting_value", update_sql)
        self.assertIn("updated_by = :actor", update_sql)
        self.assertEqual(binds, {"setting_value": "DEBUG", "actor": "admin", "id": 7})
        result, cursor, audit = self._run("delete", (7, "DEBUG"), "GLOBAL", "log_level", "DEBUG",
                                          audit=_AUDIT)
        self.assertTrue(result)
        self.assertEqual(cursor.execute.call_args_list[1][0],
                         ("DELETE FROM own.tbsdev_settings WHERE id = :id", {"id": 7}))
        self.assertEqual(audit.call_args[0][4:], ("tbsss_settings", None))

    def test_conflito_e_mesmo_valor_sem_dml(self) -> None:
        for method, current, args in (
            ("save", (7, "4"), ("GLOBAL", "k", "5", "3")),
            ("save", None, ("GLOBAL", "k", "5", "3")),
            ("save", (7, "4"), ("GLOBAL", "k", "5", None)),
            ("delete", (7, "4"), ("GLOBAL", "k", "3")),
            ("delete", None, ("GLOBAL", "k", "3")),
        ):
            with self.subTest(method=method, current=current, args=args):
                with self.assertRaises(RepoConflict):
                    self._run(method, current, *args, actor="admin")
        for method, current, args in (("save", (7, "4"), ("GLOBAL", "k", "4", "4")),
                                      ("delete", None, ("GLOBAL", "k", None))):
            result, cursor, audit = self._run(method, current, *args, actor="admin")
            self.assertFalse(result)
            self.assertEqual(cursor.execute.call_count, 1)
            audit.assert_not_called()

    def test_corrida_na_uk_vira_conflito(self) -> None:
        repo = self._repo()
        uk = RepoViolation("ORA-00001", constraint="uk_tbsss_stg_scope_key")
        transaction = mock.MagicMock()
        transaction.__enter__.side_effect = uk
        with mock.patch.object(repo, "write_transaction", return_value=transaction):
            with self.assertRaises(RepoConflict):
                repo.save("GLOBAL", "log_level", "DEBUG", None, actor="admin")
        other = RepoViolation("ORA-02290", constraint="ck_tbsss_stg_scope")
        transaction.__enter__.side_effect = other
        with mock.patch.object(repo, "write_transaction", return_value=transaction):
            with self.assertRaises(RepoViolation):
                repo.save("GLOBAL", "log_level", "DEBUG", None, actor="admin")

    def test_lista_filtra_por_binds_e_mantem_o_valor(self) -> None:
        repo = self._repo()
        cursor = mock.Mock()
        cursor.fetchall.return_value = [(1, "GLOBAL", "k", " ", None, "admin", None, None)]
        connection = mock.Mock()
        connection.cursor.return_value = cursor
        context = mock.MagicMock()
        context.__enter__.return_value = connection
        with mock.patch.object(repo, "read_context", return_value=context):
            rows = repo.list(["web0001", "GLOBAL"])
            self.assertEqual(repo.list([]), [])
        sql, binds = cursor.execute.call_args[0]
        self.assertIn("WHERE scope IN (:scope0, :scope1)", sql)
        self.assertEqual(binds, {"scope0": "GLOBAL", "scope1": "web0001"})
        self.assertIn("ORDER BY NLSSORT(scope, 'NLS_SORT=BINARY')", sql)
        self.assertEqual(rows[0]["setting_value"], " ")
        self.assertEqual(cursor.execute.call_count, 1)


if __name__ == "__main__":
    unittest.main()
