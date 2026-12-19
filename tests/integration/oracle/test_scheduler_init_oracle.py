# -*- coding: utf-8 -*-
"""Testes da inicializacao do agente (F8.3b; README §8.12 passos 1-9; CR-007 R-01, R-11, R-17, R-23; CR-008 R-01,

Parte que precisa do Oracle real (SSS_TEST_ORACLE=1), separada de tests.unit.scheduler.test_scheduler_init (CR-022b1)."""
from tests.support import _testenv  # noqa: F401
import os
import time
import unittest
from sss.scheduler import scheduler_loop as sl
from sss.config import sss_config
from tests.unit.scheduler.test_scheduler_init import _Base  # noqa: F401


@unittest.skipUnless(os.environ.get("SSS_TEST_ORACLE") == "1", "Testes Oracle reais desligados (SSS_TEST_ORACLE=1)")
class TestStartupOracle(_Base):
    """Subida real no owner do config.ini, com agent_id de teste e pastas temporarias; registro removido no fim."""

    def setUp(self):
        _Base.setUp(self)
        from tests.support._oracle_test_support import prepare_disposable_schema
        self.cfg_real = prepare_disposable_schema("agent")
        self.code = "agente_tst_%d" % (int(time.time() * 1000) % 100000000)
        self.addCleanup(self._clean_registration)

    def _clean_registration(self):
        from sss.persistence import db_conn
        from sss.core import sql_ident
        seg = sss_config.load_secrets(self.cfg_real.secrets.secrets_file, cfg=self.cfg_real, role="agent")
        conn = db_conn.connect(self.cfg_real, seg, "agent")
        try:
            o, p = self.cfg_real.oracle.owner.strip(), self.cfg_real.oracle.table_prefix.strip()
            agt = sql_ident.table(o, p, "agents")
            aud = sql_ident.table(o, p, "audit")
            cur = conn.cursor()
            cur.execute("SELECT id FROM " + agt + " WHERE code = :c", c=self.code)
            for (aid,) in cur.fetchall():
                cur.execute("DELETE FROM " + aud + " WHERE entity = 'tbsss_agents' AND entity_id = :id", id=aid)
                cur.execute("DELETE FROM " + agt + " WHERE id = :id", id=aid)
            conn.commit()
        finally:
            conn.close()

    def test_subida_real_e_parada(self):
        from sss.persistence import db_conn
        cfg = self.cfg_real
        seg = sss_config.load_secrets(cfg.secrets.secrets_file, cfg=cfg, role="agent")
        conn = db_conn.connect(cfg, seg, "agent")
        try:
            from sss.persistence import ddl_builder
            from sss.core import sql_ident
            names = sorted(a[0] for a in ddl_builder.DEFAULT_ENVIRONMENTS)
            binds = dict(("n%d" % i, n) for i, n in enumerate(names))
            cur = conn.cursor()
            env_table = sql_ident.table(cfg.oracle.owner.strip(), cfg.oracle.table_prefix.strip(), "environments")
            cur.execute("SELECT id, name FROM " + env_table
                        + " WHERE active = 'Y' AND name IN (" + ", ".join(":" + b for b in sorted(binds)) + ")"
                        " ORDER BY NLSSORT(name, 'NLS_SORT=BINARY')", binds)
            active = cur.fetchall()
        finally:
            conn.close()
        self.assertTrue(active, "o seed precisa de um ambiente ativo")
        env_id, env_name = active[0]
        # Etapa 2 (D6): os ambientes do agente vem so do banco. O agente de teste entra no vinculo do ambiente
        # (expected: sem sobrescrever outra gravacao) e sai na limpeza, sem tocar nos vinculos que ja existiam.
        from sss.persistence.oracle.agent_envs import RepoAgentEnvsOracle
        links = RepoAgentEnvsOracle(cfg, seg)
        before = links.get(env_id)
        links.save(env_id, before + [self.code], actor=self.code, expected=before)
        self.addCleanup(lambda: links.save(env_id, [c for c in links.get(env_id) if c != self.code],
                                           actor=self.code))
        # Revisao do CR-032 (032e) + Fase 2: todas as pastas do agente na pasta temporaria.
        agent = cfg.agent._replace(
            agent_id=self.code,
            work_dir=self.work,
            output_dir=os.path.join(self.root, "outputs"),
        )
        cfg = cfg._replace(agent=agent, logging=cfg.logging._replace(log_dir=self.logs))
        ag = sl.Agent(cfg=cfg, secrets=seg, hostname="host-tst", pid=os.getpid())
        self.agents.append(ag)
        with self.assertLogs("sss_scheduler", "INFO"):
            ag.initialize()
        self.assertIsInstance(ag.agent_db_id, int)
        self.assertEqual(ag.claimable_environments, [env_name])
        # Segunda subida do mesmo agent_id, de outro host, enquanto o primeiro esta ativo: recusada.
        other = sl.Agent(cfg=cfg._replace(agent=agent._replace(work_dir=self.root)), secrets=seg,
                          hostname="outro-host", pid=os.getpid())
        self.agents.append(other)
        os.makedirs(os.path.join(self.root, "logs2"), exist_ok=True)
        self.failure(sl.EXIT_REGISTRATION, other)
        self.assertTrue(ag.repo.stop_agent(ag.connection.get_connection(), self.code, "host-tst", os.getpid(),
                                                "TERMINATE"))


if __name__ == "__main__":
    unittest.main()
