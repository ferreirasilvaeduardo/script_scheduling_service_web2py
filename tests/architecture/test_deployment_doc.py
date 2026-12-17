# -*- coding: utf-8 -*-
"""Coerencia do docs/DEPLOYMENT.md (F9.1d): todo bin/... e scripts/....py citado existe, e toda referencia
interna (§n ou §n.m) do guia aponta para uma secao que existe. CR-032 (D15): o guia so tem o caminho real (um
usuario de SO e um de banco, sem root); os registros antigos foram para docs/architecture/DEPLOYMENT-history.md.
"""
from tests.support import _testenv  # noqa: F401

import configparser
import io
import os
import re
import unittest

from sss.persistence import ddl_builder

APP = _testenv.APP_DIR
ROOT = APP  # CR-022a: a aplicacao e a raiz do repositorio
GUIDE = os.path.join(APP, "docs", "DEPLOYMENT.md")


def _body():
    with io.open(GUIDE, encoding="utf-8") as f:
        text = f.read()
    return text


class TestDeploymentGuide(unittest.TestCase):

    def test_initial_agent_topology_partitions_seed_environments(self):
        # Etapa 2 (D6): o vinculo inicial e o seed do banco (DEFAULT_AGENT_ENVS, 01_deploy); o
        # sss-install.sh so cria as pastas dos agentes pelo padrao de SSS_AGENTES (so codigos).
        assignments = {name: list(envs) for name, envs in ddl_builder.DEFAULT_AGENT_ENVS}
        self.assertEqual(set(assignments), {"agente0001", "agente0002"})
        all_environments = [name for values in assignments.values() for name in values]
        expected = {name for name, _description, _dsn, _production in ddl_builder.DEFAULT_ENVIRONMENTS}
        self.assertEqual(set(all_environments), expected)
        self.assertEqual(len(all_environments), len(set(all_environments)))
        self.assertTrue(all("CLONE" not in name for name in assignments["agente0001"]))
        self.assertTrue(all("CLONE" in name for name in assignments["agente0002"]))

        installer = os.path.join(APP, "bin", "sss-install.sh")
        with io.open(installer, encoding="utf-8") as source:
            match = re.search(r"\$\{SSS_AGENTES:-([^}]+)\}", source.read())
        self.assertIsNotNone(match, "o sss-install.sh deve ter o padrao de SSS_AGENTES")
        self.assertEqual(match.group(1).split(), sorted(assignments))
        self.assertNotIn(":", match.group(1), "SSS_AGENTES so com codigos")

        for agent_name in sorted(assignments):
            path = os.path.join(APP, "instance", "exemplos", agent_name, "config.ini.example")
            config = configparser.ConfigParser(inline_comment_prefixes=(";", "#"))
            self.assertEqual(config.read(path, encoding="utf-8"), [path])
            self.assertEqual(config.get("app", "name"), agent_name)
            # Etapa 2 (D6): o vinculo vem do banco; o exemplo nao traz mais [agent] environments.
            self.assertFalse(config.has_option("agent", "environments"))
            self.assertTrue(config.has_option("agent", "max_parallel_jobs"))

    def test_comandos_citados_existem(self):
        body = _body()
        missing = []
        for name in sorted(set(re.findall(r"\bbin/([A-Za-z0-9_.-]+\.sh)\b", body))):
            if not os.path.isfile(os.path.join(ROOT, "bin", name)):
                missing.append("bin/" + name)
        for folder in ("scripts", "tools"):
            for name in sorted(set(re.findall(r"\b%s/([A-Za-z0-9_]+\.py)\b" % folder, body))):
                if not os.path.isfile(os.path.join(APP, folder, name)):
                    missing.append(folder + "/" + name)
        # CR-024: <base>_<owner>_<prefixo>.sql; o 03_grants so existe com --grants-to (nao vai para docs/sql).
        for name in sorted(set(re.findall(r"\bdocs/sql/([0-9]{2}_[a-z_]+\.sql)\b", body))):
            if not os.path.isfile(os.path.join(APP, "docs", "sql", name)) and not name.startswith("03_grants_sss"):
                missing.append("docs/sql/" + name)
        self.assertEqual(missing, [])

    def test_referencias_internas_existem(self):
        body = _body()
        sections = set()
        for title in re.findall(r"(?m)^#{2,4} ([0-9]+(?:\.[0-9]+)*)\.? ", body):
            sections.add(title)
        # Referencias "§n" fora de "README §n", "AGENTS §n" e "CR-... §n".
        invalid = []
        for line in body.splitlines():
            clean = re.sub(r"(README(?:\.md)?|AGENTS(?:\.md)?|CR-\d+[^§]{0,12})\s*§[0-9.]+(?:\s*(?:e|a)\s*§?[0-9.]+)*", "", line)
            for ref in re.findall(r"§([0-9]+(?:\.[0-9]+)*)", clean):
                ref = ref.rstrip(".")
                if ref not in sections:
                    invalid.append((ref, line.strip()[:90]))
        self.assertEqual(invalid, [])

    def test_sem_procedimento_do_fake_no_corpo(self):
        body = _body()
        for term in ("SSS_DEV_SEED_PASSWORD", "data_backend = FAKE", "skipped=23"):
            self.assertNotIn(term, body)

    def test_cr032_guia_enxuto_e_raiz_compartilhada(self):
        """CR-032 (D15): sem systemd, sudo, helper nem o Apendice B; roteiro da raiz compartilhada com as regras."""
        body = _body()
        guide = body.split("### 18.2", 1)[0]
        for term in ("systemctl", "/etc/sudoers.d", "useradd", "sss-helper", "## Apêndice B"):
            self.assertFalse(term in guide, term)
        shared = body.split("### 4.1 Raiz compartilhada por vários servidores", 1)[1].split("### 4.2", 1)[0]
        for rule in ("Nome único por processo", "Cada agente roda sempre no mesmo servidor",
                     "Não mude um agente de servidor com ticket rodando", "Atualização com tudo parado em todos",
                     "Credenciais efetivas dos ambientes", "A mesma conta, com o mesmo UID",
                     "Webs com nome e porta próprios", "flock"):
            self.assertIn(rule, shared)
        history = os.path.join(APP, "docs", "architecture", "DEPLOYMENT-history.md")
        with io.open(history, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("## Parte 2. Apêndice B.", text)
        self.assertIn("Notas por versão (formato anterior ao CR-028)", text)


if __name__ == "__main__":
    unittest.main()
