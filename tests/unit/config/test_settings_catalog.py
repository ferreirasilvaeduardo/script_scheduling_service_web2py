# -*- coding: utf-8 -*-
"""Catálogo das configurações no banco (CR-040, fase C3): sss.config.settings_catalog.

Confere o catálogo contra as tabelas do CR-040 §3 (chaves, escopos, padrões e "Vale a partir de")
e contra o sss_config (desde a C6 as chaves saíram do SCHEMA), e a função única de validação.
"""
from tests.support import _testenv  # noqa: F401

import os
import re
import unittest

from sss.config import settings_catalog as catalog
from sss.config import sss_config
from sss.core import sql_ident

_SPEC = os.path.join(_testenv.APP_DIR, "docs", "architecture", "CR-040-settings-in-database.md")
_KINDS = {"3.1": catalog.KIND_GLOBAL, "3.2": catalog.KIND_AGENT, "3.3": catalog.KIND_WEB}


def _spec_rows():
    """(subseção, células) de cada linha das tabelas do CR-040 §3, na ordem."""
    with open(_SPEC, "r", encoding="utf-8") as handle:
        text = handle.read()
    section = text[text.index("## 3. "):text.index("## 4. ")]
    rows = []
    current = None
    for line in section.split("\n"):
        match = re.match(r"### (3\.\d) ", line)
        if match:
            current = match.group(1)
        elif line.startswith("| `"):
            rows.append((current, [c.strip() for c in line.strip().strip("|").split("|")]))
    return rows


class TestCatalogMatchesSpec(unittest.TestCase):
    """As 26 chaves do CR-040 §3, com escopo, padrão e "Vale a partir de" iguais."""

    def test_chaves_e_escopos_na_ordem(self):
        rows = _spec_rows()
        self.assertEqual(len(rows), 26)
        self.assertEqual([c[0].strip("`") for _, c in rows], list(catalog.CATALOG))
        for sub, cells in rows:
            key = cells[0].strip("`")
            self.assertEqual(catalog.CATALOG[key].scope_kind, _KINDS[sub], key)

    def test_padrao_e_vale_a_partir_de(self):
        for _, cells in _spec_rows():
            key = cells[0].strip("`")
            default_cell = cells[2]
            if default_cell == "vazio":
                self.assertEqual(catalog.default_text(key), catalog.EMPTY_TEXT, key)
            else:
                expected = re.match(r"`([^`]*)`", default_cell).group(1)
                self.assertEqual(catalog.default_text(key), expected, key)
            self.assertEqual(catalog.CATALOG[key].applies_from, cells[-1].replace("`", ""), key)

    def test_textos_da_tela_preenchidos(self):
        for key, item in catalog.CATALOG.items():
            for field in ("label", "description", "range_text", "applies_from"):
                self.assertTrue(getattr(item, field).strip(), (key, field))
            self.assertLessEqual(len(key), 64, key)


class TestCatalogMatchesSchema(unittest.TestCase):
    """Desde a C6, o catálogo é a única fonte das chaves do banco: nenhuma delas fica no
    sss_config.SCHEMA (o arquivo as recusa), e o load() preenche os campos de origem com o
    padrão."""

    def test_chaves_fora_do_schema_e_padroes_no_load(self):
        schema = set((sec, k) for sec, fields in sss_config.SCHEMA.items() for k in fields)
        self.assertEqual(sorted(sss_config.migrated_keys()),
                         sorted(item.origin for item in catalog.CATALOG.values()
                                if item.origin[0] != "connection_map"))
        for key, item in catalog.CATALOG.items():
            self.assertNotIn(item.origin, schema, key)
        cfg = sss_config.load(os.path.join(_testenv.APP_DIR, "tests", "support", "agente0001",
                                           "config.ini.example"))
        for key, item in catalog.CATALOG.items():
            section, name = item.origin
            if section == "connection_map":
                value = cfg.connection_map
            else:
                value = getattr(getattr(cfg, section), name)
            expected = None if key == "extra_path" else item.default
            self.assertEqual(value, expected, key)
        # o padrão do instalador (CR-040 §3.2)
        self.assertEqual(catalog.CATALOG["max_parallel_jobs"].default, 8)

    def test_log_level_substitui_logging_level(self):
        self.assertEqual(catalog.CATALOG["log_level"].origin, ("logging", "level"))
        self.assertNotIn("level", catalog.CATALOG)


class TestScopes(unittest.TestCase):

    def test_tipo_do_escopo_e_chaves(self):
        self.assertEqual(catalog.SCOPE_GLOBAL, sql_ident.SETTINGS_SCOPE_GLOBAL)
        self.assertEqual(catalog.scope_kind("GLOBAL"), catalog.KIND_GLOBAL)
        self.assertEqual(catalog.scope_kind("agente0001"), catalog.KIND_AGENT)
        self.assertEqual(catalog.scope_kind("web0001"), catalog.KIND_WEB)
        for bad in ("global", "Agente1", "worker", "", None, "agente" + "x" * 25):
            self.assertIsNone(catalog.scope_kind(bad), bad)
        self.assertEqual(len(catalog.keys_for("GLOBAL")), 19)
        self.assertEqual(catalog.keys_for("agente0001"),
                         ["max_parallel_jobs", "env_passthrough", "python_isolated",
                          "child_umask", "extra_path", "connection_map"])
        self.assertEqual(catalog.keys_for("web0001"), ["trusted_proxies"])
        self.assertEqual(catalog.keys_for("outro"), [])

    def test_chave_fora_do_catalogo(self):
        with self.assertRaises(catalog.SettingError):
            catalog.definition("level")
        with self.assertRaises(catalog.SettingError):
            catalog.validate("nao_existe", "1")


class TestValidate(unittest.TestCase):

    def _ok(self, key, raw, value, text):
        self.assertEqual(catalog.validate(key, raw), (value, text), (key, raw))

    def _bad(self, key, raw):
        with self.assertRaises(catalog.SettingError, msg=(key, raw)) as ctx:
            catalog.validate(key, raw)
        self.assertEqual(ctx.exception.key, key)
        return ctx.exception.reason

    def test_inteiro_nos_limites(self):
        self._ok("max_parallel_jobs", " 04 ", 4, "4")
        self._ok("max_parallel_jobs", "1", 1, "1")
        self._ok("max_parallel_jobs", "999", 999, "999")
        self._ok("log_dir_min_free_mb", "0", 0, "0")
        self._ok("max_local_log_size_bytes", "10737418240", 10737418240, "10737418240")
        self._ok("params_max_backups", "100000", 100000, "100000")
        for raw in ("0", "1000", "-1", "1.5", "4a", "0x10", "1e3"):
            self._bad("max_parallel_jobs", raw)
        self.assertIn(u"mínimo", self._bad("params_max_backups", "0"))
        self.assertIn(u"máximo", self._bad("session_max_hours", "169"))

    def test_enum_bool_e_regex(self):
        self._ok("misfire_policy", "SKIP", "SKIP", "SKIP")
        self._bad("misfire_policy", "skip")
        self._ok("log_level", "DEBUG", "DEBUG", "DEBUG")
        self._bad("log_level", "WARNING")
        for raw, value in (("ON", True), ("1", True), ("yes", True), ("off", False), ("0", False)):
            self._ok("python_isolated", raw, value, "true" if value else "false")
        self._bad("python_isolated", "talvez")
        self._ok("child_umask", "022", "022", "022")
        self._ok("child_umask", "0077", "0077", "0077")
        for raw in ("0020", "0021", "8", "00227"):
            self._bad("child_umask", raw)

    def test_em_branco(self):
        for key in ("env_passthrough", "extra_path", "connection_map", "trusted_proxies"):
            self.assertEqual(catalog.validate(key, "  "), ((), ""), key)
            self.assertEqual(catalog.validate(key, None), ((), ""), key)
        for key in ("max_parallel_jobs", "log_level", "python_isolated", "child_umask"):
            self.assertIn(u"Voltar ao padrão", self._bad(key, " "))

    def test_caracteres_de_controle(self):
        for key, raw in (("trusted_proxies", "10.0.0.1\n10.0.0.2"), ("log_level", "INFO\t"),
                         ("extra_path", "/opt/bin\x00")):
            self.assertIn("controle", self._bad(key, raw))

    def test_listas(self):
        self._ok("trusted_proxies", " 10.0.0.1 ,, 10.0.0.2 ", ("10.0.0.1", "10.0.0.2"),
                 "10.0.0.1, 10.0.0.2")
        self._ok("env_passthrough", "ORACLE_HOME, PYTHONPATH,LD_LIBRARY_PATH",
                 ("ORACLE_HOME", "PYTHONPATH", "LD_LIBRARY_PATH"),
                 "ORACLE_HOME, PYTHONPATH, LD_LIBRARY_PATH")
        for blocked in ("LD_PRELOAD", "PATH", "SSS_TICKET_ID", "LC_ALL", "PYTHONHOME", "HOME"):
            self.assertIn("bloqueada", self._bad("env_passthrough", "ORACLE_HOME, " + blocked))
        self._bad("env_passthrough", "MINHA-VAR")
        self._ok("extra_path", " /opt/bin/ :: /usr//local/bin ", ("/opt/bin", "/usr/local/bin"),
                 "/opt/bin:/usr/local/bin")
        self.assertIn("absoluto", self._bad("extra_path", "/opt/bin:bin"))

    def test_tamanho_maximo_da_coluna(self):
        """O texto canônico cabe em setting_value (VARCHAR2(1000 CHAR), CR-040 §4)."""
        path = "/" + "a" * 999
        self._ok("extra_path", path, (path,), path)
        self.assertEqual(len(path), 1000)
        self.assertIn("1000", self._bad("extra_path", path + "b"))
        self.assertIn("1000", self._bad("trusted_proxies", ", ".join(["10.0.0.1"] * 200)))

    def test_connection_map(self):
        self._ok("connection_map", " db1:1521 = localhost:15211 ,db2:1522=localhost:15212",
                 (("db1:1521", "localhost:15211"), ("db2:1522", "localhost:15212")),
                 "db1:1521=localhost:15211, db2:1522=localhost:15212")
        for raw in ("db1:1521", "db1:1521=localhost:15211=x", "db1=localhost:1",
                    "db1:0=localhost:1", "db1:1521=localhost:65536", "db 1:1521=h:1",
                    "h:1=a:1, h:1=b:2"):
            self._bad("connection_map", raw)
        self.assertIn("repetida", self._bad("connection_map", "h:1=a:1, h:1=b:2"))

    def test_texto_canonico_estavel(self):
        """Validar o texto canônico devolve o mesmo texto (o mesmo valor não regrava)."""
        samples = {"max_parallel_jobs": "4", "python_isolated": "true", "child_umask": "0022",
                   "extra_path": "/a:/b", "connection_map": "a:1=b:2, c:3=d:4",
                   "env_passthrough": "A, B", "trusted_proxies": "1.1.1.1, 2.2.2.2"}
        for key, text in samples.items():
            self.assertEqual(catalog.validate(key, text)[1], text, key)
        for key in catalog.CATALOG:
            default = catalog.CATALOG[key].default
            text = catalog.to_text(key, default)
            self.assertEqual(catalog.validate(key, text)[1], text, key)


if __name__ == "__main__":
    unittest.main()
