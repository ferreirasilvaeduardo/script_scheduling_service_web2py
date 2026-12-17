# -*- coding: utf-8 -*-
"""Testes do gerador SQL de credenciais de ambiente, sem Oracle e sem segredo real."""
from tests.support import _testenv  # noqa: F401

import io
import os
import re
import secrets
import stat
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from sss.cli import generate_environment_seed
from sss.config import sss_config
from sss.persistence import ddl_builder


class TestEnvironmentSeedSql(unittest.TestCase):
    def _secrets(self, key):
        environments = {}
        passwords = {}
        for name, _description, _connection, _production in ddl_builder.DEFAULT_ENVIRONMENTS:
            username = "app_%s" % name.lower()
            password = "Pw-%s-2026!" % name
            passwords[name] = password
            environments[name] = sss_config.EnvironmentSecret(username, password)
        return sss_config.Secrets(None, None, environments, crypto_master_key=key), passwords

    def test_sql_contem_cinco_credenciais_cifradas_sem_chave_ou_senha_clara(self):
        key = secrets.token_hex(32)
        secret_values, passwords = self._secrets(key)
        script = generate_environment_seed.build_environment_seed_sql(
            "openrisow", "tbsdev_", secret_values)
        script.encode("ascii")
        self.assertIn("WHENEVER SQLERROR EXIT SQL.SQLCODE ROLLBACK", script)
        self.assertIn("COMMIT;", script)
        self.assertNotIn(key, script)
        tokens = re.findall(r"environment_password_enc = '(enc1:[A-Za-z0-9_=-]+)'", script)
        self.assertEqual(len(tokens), 5)
        for password in passwords.values():
            self.assertNotIn(password, script)
        for token, password in zip(tokens, passwords.values()):
            self.assertEqual(sss_config.decrypt_secret(token, key), password)
        for name, _description, _connection, _production in ddl_builder.DEFAULT_ENVIRONMENTS:
            self.assertIn("'" + name + "'", script)

    def test_sql_recusa_chave_ou_credencial_ausente(self):
        key = secrets.token_hex(32)
        secret_values, _passwords = self._secrets(key)
        no_key = sss_config.Secrets(None, None, secret_values.environments)
        with self.assertRaises(ValueError) as error:
            generate_environment_seed.build_environment_seed_sql("openrisow", "tbsdev_", no_key)
        self.assertIn("master_key ausente", str(error.exception))
        self.assertNotIn(key, str(error.exception))

        incomplete = dict(secret_values.environments)
        incomplete.pop("CLONE2")
        no_environment = sss_config.Secrets(None, None, incomplete, crypto_master_key=key)
        with self.assertRaises(ValueError) as error:
            generate_environment_seed.build_environment_seed_sql(
                "openrisow", "tbsdev_", no_environment)
        self.assertIn("CLONE2", str(error.exception))
        self.assertNotIn(key, str(error.exception))

    def test_cli_gera_sql_atomico_sem_segredos_em_claro(self):
        key = secrets.token_hex(32)
        environment_data = dict((name, ("app_%s" % name.lower(), "Pw-%s-2026!" % name))
                                for name, _description, _connection, _production
                                in ddl_builder.DEFAULT_ENVIRONMENTS)
        with tempfile.TemporaryDirectory() as directory:
            secrets_path = os.path.join(directory, "secrets.cfg")
            output_path = os.path.join(directory, "credentials.sql")
            rows = [
                "[oracle]", "password = OracleTestOnly123", "", "[crypto]", "master_key = " + key,
            ]
            for name, values in environment_data.items():
                rows.extend(["", "[environment:%s]" % name, "user = " + values[0],
                             "password = " + values[1]])
            with open(secrets_path, "w", encoding="utf-8") as stream:
                stream.write("\n".join(rows) + "\n")
            os.chmod(secrets_path, 0o600)

            self.assertEqual(generate_environment_seed.main([
                "--secrets-file", secrets_path, "--owner", "openrisow", "--prefix", "tbsdev_",
                "--out-file", output_path,
            ]), 0)
            with open(output_path, "r", encoding="ascii") as stream:
                sql = stream.read()
            self.assertEqual(stat.S_IMODE(os.stat(output_path).st_mode), 0o600)
            self.assertNotIn(key, sql)
            self.assertNotIn("OracleTestOnly123", sql)
            for username, password in environment_data.values():
                self.assertIn(username, sql)
                self.assertNotIn(password, sql)

    def test_cli_sem_chave_usa_padrao_sem_imprimir_segredos(self):
        with tempfile.TemporaryDirectory() as directory:
            secrets_path = os.path.join(directory, "secrets.cfg")
            output_path = os.path.join(directory, "credentials.sql")
            rows = ["[oracle]", "password = OracleTestOnly123"]
            for name, _description, _connection, _production in ddl_builder.DEFAULT_ENVIRONMENTS:
                rows.extend(["", "[environment:%s]" % name, "user = app_%s" % name.lower(),
                             "password = Pw-%s-2026!" % name])
            with open(secrets_path, "w", encoding="utf-8") as stream:
                stream.write("\n".join(rows) + "\n")
            os.chmod(secrets_path, 0o600)
            error = io.StringIO()
            output = io.StringIO()
            with redirect_stderr(error), redirect_stdout(output):
                result = generate_environment_seed.main([
                    "--secrets-file", secrets_path, "--owner", "openrisow", "--prefix", "tbsdev_",
                    "--out-file", output_path,
                ])
            # Sem [crypto], o gerador usa a chave padrao (decisao de 17/12/2026, README §4.1).
            self.assertEqual(result, 0)
            with open(output_path, encoding="utf-8") as stream:
                sql = stream.read()
            tokens = re.findall(r"environment_password_enc = '(enc1:[A-Za-z0-9_=-]+)'", sql)
            self.assertEqual(len(tokens), len(ddl_builder.DEFAULT_ENVIRONMENTS))
            default = sss_config.DEFAULT_CRYPTO_MASTER_KEY
            self.assertTrue(sss_config.decrypt_secret(tokens[0], default).startswith("Pw-"))
            for text in (error.getvalue(), output.getvalue(), sql):
                self.assertNotIn("OracleTestOnly123", text)
                self.assertNotIn("Pw-CLONE", text)
                self.assertNotIn(default, text)


if __name__ == "__main__":
    unittest.main()
