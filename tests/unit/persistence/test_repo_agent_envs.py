# -*- coding: utf-8 -*-
"""Repositório de Agentes por Ambiente (tbsss_agent_envs, Etapa 2): FAKE e SQL Oracle 11gR2."""
from tests.support import _testenv  # noqa: F401

import inspect
import os
import unittest
from unittest import mock

from sss.config import sss_config
from sss.core import security
from sss.core import sql_ident
from sss.persistence import repo_factory
from sss.persistence.contracts import repo_agent_envs
from sss.persistence.oracle import agent_envs as oracle_agent_envs
from sss.persistence.repo_errors import RepoConflict, RepoNotFound, RepoViolation

_AUDIT = {"actor": "admin", "ip": "127.0.0.1", "action": "UPDATE", "detail": "agentes"}


class TestAgentCodeRule(unittest.TestCase):
    """A CK, o repositório e a subida do agente usam a mesma regra de nome (agente*)."""

    def test_regra_unica_de_codigo(self) -> None:
        self.assertEqual(sql_ident.AGENT_CODE_PATTERN, sss_config._RE_AGENT_NAME.pattern)
        ck = sql_ident.TABLES["agent_envs"]["cks"]["code"]["expr"]
        self.assertEqual(ck, "REGEXP_LIKE(agent_code, '%s')" % sql_ident.AGENT_CODE_PATTERN)

    def test_normaliza_ordena_e_recusa_fora_do_padrao(self) -> None:
        codes = [" agente02", "agente01", "agente02"]
        self.assertEqual(repo_agent_envs.normalize_agent_codes(codes), ["agente01", "agente02"])
        self.assertEqual(repo_agent_envs.normalize_agent_codes(None), [])
        self.assertEqual(repo_agent_envs.normalize_agent_codes(["agente" + "x" * 24]),
                         ["agente" + "x" * 24])
        for bad in ("Agente01", "agente" + "x" * 25, "web0001", "agente 01", "", "agente01;"):
            with self.subTest(code=bad):
                with self.assertRaises(RepoViolation) as ctx:
                    repo_agent_envs.normalize_agent_codes([bad])
                self.assertEqual(ctx.exception.constraint, "ck_tbsss_aenv_code")


class TestRepoAgentEnvsFake(unittest.TestCase):
    """Gravação por diferença, versão otimista, auditoria e regras no RepoAgentEnvsFake."""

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
        self.repo = repo_factory.get("agent_envs")
        self.store = repo_factory._fake_store

    def _snapshot(self):
        return sorted((r["agent_code"], r["environment_id"])
                      for r in self.store.agent_envs.values())

    def test_seed_e_leitura(self) -> None:
        self.assertEqual(self.repo.get(1), ["agente-host01"])
        self.assertEqual(self.repo.get(2), ["agente-host02"])
        self.assertEqual(self.repo.get(3), ["agente-host02"])
        self.assertEqual(self.repo.get(4), [])
        rows = self.repo.list()
        self.assertEqual([(r["environment_name"], r["agent_code"]) for r in rows], [
            ("DESENV", "agente-host02"), ("HOMOLOGACAO", "agente-host02"),
            ("PRODUCAO", "agente-host01"),
        ])
        self.assertEqual(rows[0]["created_by"], "SYSTEM:seed")
        # O vínculo do seed é o mesmo que cada agente publica em tbsss_agents.environments.
        for agent in self.store.agents.values():
            linked = sorted(r["environment_name"] for r in rows
                            if r["agent_code"] == agent["code"])
            self.assertEqual(linked, sorted(agent["environments"].split(",")))

    def test_grava_por_diferenca_com_auditoria_sem_tocar_o_ambiente(self) -> None:
        env_before = dict(self.store.environments[1])
        kept = [r for r in self.store.agent_envs.values() if r["environment_id"] == 1][0]
        result = self.repo.save(1, ["agente0003", " agente0003 ", "agente-host01"], audit=_AUDIT,
                                expected=["agente-host01"])
        self.assertEqual(result, ["agente-host01", "agente0003"])
        self.assertEqual(self.repo.get(1), result)
        # Quem continua mantém o created_*; o novo leva o ator.
        self.assertIn(kept["id"], self.store.agent_envs)
        self.assertEqual(self.store.agent_envs[kept["id"]]["created_by"], "SYSTEM:seed")
        new = [r for r in self.store.agent_envs.values() if r["agent_code"] == "agente0003"][0]
        self.assertEqual((new["created_by"], new["updated_at"], new["updated_by"]),
                         ("admin", None, None))
        # Auditoria na entidade do ambiente; o ambiente não recebe updated_* (versão própria).
        audit = list(self.store.audit.values())[-1]
        self.assertEqual((audit["entity"], audit["entity_id"], audit["action"], audit["actor"]),
                         ("tbsss_environments", 1, "UPDATE", "admin"))
        self.assertEqual(self.store.environments[1], env_before)
        # Remover todos deixa o ambiente sem agente.
        self.assertEqual(self.repo.save(1, [], actor="admin", expected=result), [])
        self.assertEqual(self.repo.get(1), [])

    def test_mesmo_agente_em_varios_ambientes(self) -> None:
        self.repo.save(2, ["agente-host01", "agente-host02"], actor="admin")
        self.assertEqual(self.repo.get(1), ["agente-host01"])
        self.assertEqual(self.repo.get(2), ["agente-host01", "agente-host02"])

    def test_versao_otimista_recusa_lista_desatualizada(self) -> None:
        before = self._snapshot()
        audits = len(self.store.audit)
        with self.assertRaises(RepoConflict):
            self.repo.save(1, ["agente0009"], audit=_AUDIT, expected=[])
        self.assertEqual(self._snapshot(), before)
        self.assertEqual(len(self.store.audit), audits)
        # Sem expected grava direto; a ordem da lista lida não importa.
        self.repo.save(2, ["agente-host02", "agente0009"], actor="admin",
                       expected=["agente-host02"])
        self.repo.save(2, ["agente0009"], actor="admin", expected=["agente0009", "agente-host02"])
        self.assertEqual(self.repo.get(2), ["agente0009"])

    def test_recusas_nao_gravam_nada(self) -> None:
        before = self._snapshot()
        audits = len(self.store.audit)
        with self.assertRaises(RepoViolation) as ctx:
            self.repo.save(1, ["agente-host01", "Agente9"], audit=_AUDIT)
        self.assertEqual(ctx.exception.constraint, "ck_tbsss_aenv_code")
        with self.assertRaises(RepoViolation):
            self.repo.save(1, ["agente0009"])  # sem ator
        with self.assertRaises(RepoViolation):
            self.repo.save(1, ["agente0009"], audit=dict(_AUDIT, detail="x" * 1001))
        with self.assertRaises(RepoNotFound):
            self.repo.save(999, ["agente0009"], audit=_AUDIT)
        with self.assertRaises(RepoNotFound):
            self.repo.get(999)
        self.assertEqual(self._snapshot(), before)
        self.assertEqual(len(self.store.audit), audits)

    def test_assinatura_igual_ao_contrato(self) -> None:
        for cls in (repo_agent_envs.RepoAgentEnvs, type(self.repo),
                    oracle_agent_envs.RepoAgentEnvsOracle):
            params = list(inspect.signature(cls.save).parameters)
            self.assertEqual(params, ["self", "environment_id", "agent_codes", "audit", "actor",
                                      "expected"], cls)


class TestRepoAgentEnvsOracle(unittest.TestCase):
    """SQL do RepoAgentEnvsOracle com conexão simulada: lock, diferença e binds."""

    def _repo(self):
        repo = object.__new__(oracle_agent_envs.RepoAgentEnvsOracle)
        repo._tbl, repo._seq = "own.tbsdev_agent_envs", "own.sq_tbsdev_agent_envs"
        repo._env = "own.tbsdev_environments"
        repo._aud, repo._seq_aud = "own.tbsdev_audit", "own.sq_tbsdev_audit"
        return repo

    def _run_save(self, current, codes, expected=None, env_found=True):
        repo = self._repo()
        cursor = mock.Mock()
        cursor.fetchone.return_value = (1,) if env_found else None
        final = sorted(codes)
        cursor.fetchall.side_effect = [list(current), [(c, 90 + i) for i, c in enumerate(final)]]
        connection = mock.Mock()
        connection.cursor.return_value = cursor
        transaction = mock.MagicMock()
        transaction.__enter__.return_value = connection
        with mock.patch.object(repo, "write_transaction", return_value=transaction), \
                mock.patch.object(oracle_agent_envs.db_conn, "next_id", side_effect=[501, 502]), \
                mock.patch.object(oracle_agent_envs.base, "write_audit") as audit:
            result = repo.save(7, codes, audit=_AUDIT, expected=expected)
        return result, cursor, audit

    def test_estrutura_herda_contrato_e_sql_11g(self) -> None:
        self.assertTrue(issubclass(oracle_agent_envs.RepoAgentEnvsOracle,
                                   repo_agent_envs.RepoAgentEnvs))
        with open(oracle_agent_envs.__file__, encoding="utf-8") as handle:
            src = handle.read()
        self.assertIn("FOR UPDATE WAIT 5", src)
        self.assertNotIn("UPDATE \" + self._tbl", src)
        self.assertNotIn("FETCH FIRST", src)

    def test_save_insere_e_exclui_so_a_diferenca(self) -> None:
        result, cursor, audit = self._run_save(
            [("agente-host01", 11), ("agente-velho", 12)], ["agente-host01", "agente0003"],
            expected=["agente-velho", "agente-host01"])
        self.assertEqual(result, ["agente-host01", "agente0003"])
        lock_sql, lock_binds = cursor.execute.call_args_list[0][0]
        self.assertIn("FOR UPDATE WAIT 5", lock_sql)
        self.assertEqual(lock_binds, {"id": 7})
        deletes, inserts = cursor.executemany.call_args_list
        self.assertIn("DELETE FROM own.tbsdev_agent_envs WHERE id = :id", deletes[0][0])
        self.assertEqual(deletes[0][1], [{"id": 12}])
        self.assertIn("INSERT INTO own.tbsdev_agent_envs", inserts[0][0])
        self.assertEqual(inserts[0][1], [{"id": 501, "agent_code": "agente0003",
                                          "environment_id": 7, "actor": "admin"}])
        audit.assert_called_once()
        self.assertEqual(audit.call_args[0][4:], ("tbsss_environments", 7))
        # Nenhum UPDATE em tbsss_environments: o ambiente não muda de versão.
        for call in cursor.execute.call_args_list:
            self.assertNotIn("UPDATE", call[0][0].replace("FOR UPDATE WAIT 5", ""))

    def test_save_recusa_lista_desatualizada_antes_do_dml(self) -> None:
        with self.assertRaises(RepoConflict):
            self._run_save([("agente-host01", 11)], ["agente0003"], expected=[])
        with self.assertRaises(RepoNotFound):
            self._run_save([], ["agente0003"], env_found=False)

    def test_save_conflito_nao_executa_dml(self) -> None:
        repo = self._repo()
        cursor = mock.Mock()
        cursor.fetchone.return_value = (1,)
        cursor.fetchall.return_value = [("agente-host01", 11)]
        connection = mock.Mock()
        connection.cursor.return_value = cursor
        transaction = mock.MagicMock()
        transaction.__enter__.return_value = connection
        with mock.patch.object(repo, "write_transaction", return_value=transaction):
            with self.assertRaises(RepoConflict):
                repo.save(7, ["agente0003"], actor="admin", expected=["agente-outro"])
        cursor.executemany.assert_not_called()
        self.assertEqual(cursor.execute.call_count, 2)


if __name__ == "__main__":
    unittest.main()
