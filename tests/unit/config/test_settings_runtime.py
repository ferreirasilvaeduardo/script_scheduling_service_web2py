# -*- coding: utf-8 -*-
"""Configuração em vigor a partir do banco (CR-040, fase C5): sss.config.settings_runtime.

Usa as configurações de exemplo reais (agente0001 e web0001): sem linha vale o padrão do sistema,
cada uma das 26 chaves chega ao campo de origem, chave de agente não afeta o web e vice-versa,
valor inválido recusa a subida e, na releitura, mantém o último válido com um aviso só; o valor
que ainda estiver no arquivo não vale mais (D-C5b).
"""
from tests.support import _testenv  # noqa: F401

import logging
import os
import shutil
import tempfile
import types
import unittest

from sss.config import settings_catalog as catalog
from sss.config import settings_runtime as runtime
from sss.config import sss_config
from sss.config import sss_logging

APP_DIR = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
AGENT_INI = os.path.join(APP_DIR, "tests", "support", "agente0001", "config.ini.example")
WEB_INI = os.path.join(APP_DIR, "tests", "support", "web0001", "config.ini.example")

# Um valor válido e diferente do padrão para cada chave (texto canônico).
SAMPLES = {
    "misfire_policy": "SKIP", "script_timeout_s": "3600", "log_dir_min_free_mb": "2048",
    "upload_dirs_max_backups": "7", "upload_dirs_sync_interval_seconds": "45",
    "params_max_backups": "9", "params_sync_interval_seconds": "50",
    "work_dir_retention_days": "30", "output_retention_days": "60", "log_retention_days": "90",
    "upload_max_size_mb": "100", "script_upload_max_size_mb": "200", "log_level": "DEBUG",
    "app_log_max_bytes": "2097152", "max_local_log_size_bytes": "1048576",
    "session_idle_timeout_s": "600", "session_max_hours": "4", "login_max_attempts": "3",
    "login_lockout_s": "300", "max_parallel_jobs": "2", "env_passthrough": "ORACLE_HOME, NLS_LANG",
    "python_isolated": "true", "child_umask": "0077", "extra_path": "/opt/a:/opt/b",
    "connection_map": "db1:1521=localhost:15211", "trusted_proxies": "10.0.0.1, 10.0.0.2",
}


def _row(scope, key, value):
    return {"scope": scope, "setting_key": key, "setting_value": value}


def _all_rows(scope):
    return [_row(catalog.SCOPE_GLOBAL if catalog.CATALOG[k].scope_kind == catalog.KIND_GLOBAL
                 else scope, k, v) for k, v in SAMPLES.items()]


class _Log(object):
    def __init__(self):
        self.warnings = []

    def warning(self, msg, *args, **kwargs):
        self.warnings.append(msg % args)


def _field(cfg, key):
    section, field = catalog.CATALOG[key].origin
    if section == "connection_map":
        return cfg.connection_map
    return getattr(getattr(cfg, section), field)


class TestSettingsRuntime(unittest.TestCase):

    def setUp(self):
        self.agent = sss_config.load(AGENT_INI)
        self.web = sss_config.load(WEB_INI)

    def test_amostras_validas_e_diferentes_do_padrao(self):
        self.assertEqual(set(SAMPLES), set(catalog.CATALOG))
        for key, text in SAMPLES.items():
            self.assertEqual(catalog.validate(key, text)[1], text, key)
            self.assertNotEqual(text, catalog.to_text(key, catalog.CATALOG[key].default), key)

    def test_sem_linha_vale_o_padrao_e_o_arquivo_nao_vale(self):
        """D-C5b: o exemplo do agente tem max_parallel_jobs = 4 e env_passthrough no arquivo."""
        self.assertEqual(self.agent.agent.max_parallel_jobs, 4)
        cfg = runtime.SettingsState("agente0001", _Log()).boot(self.agent, [])
        for key in runtime.role_keys("agente0001"):
            expected = catalog.CATALOG[key].default
            if key == "extra_path":
                expected = None
            self.assertEqual(_field(cfg, key), expected, key)
        self.assertEqual(runtime.with_defaults(self.agent).agent.max_parallel_jobs, 8)

    def test_cada_chave_chega_ao_campo_de_origem(self):
        cfg = runtime.SettingsState("agente0001", _Log()).boot(self.agent, _all_rows("agente0001"))
        web = runtime.SettingsState("web0001", _Log()).boot(self.web, _all_rows("web0001"))
        for key, text in SAMPLES.items():
            value = catalog.validate(key, text)[0]
            if key == "extra_path":
                value = "/opt/a:/opt/b"
            kind = catalog.CATALOG[key].scope_kind
            if kind in (catalog.KIND_GLOBAL, catalog.KIND_AGENT):
                self.assertEqual(_field(cfg, key), value, key)
            if kind in (catalog.KIND_GLOBAL, catalog.KIND_WEB):
                self.assertEqual(_field(web, key), value, key)
        # Chave de agente não chega ao web, nem a de web ao agente.
        self.assertEqual(web.agent.max_parallel_jobs, self.web.agent.max_parallel_jobs)
        self.assertEqual(cfg.web.trusted_proxies, self.agent.web.trusted_proxies)

    def test_linhas_de_outros_escopos_sao_ignoradas(self):
        rows = [_row("agente0002", "max_parallel_jobs", "3"),
                _row("web0009", "trusted_proxies", "1.1.1.1")]
        values, texts, invalid, unknown = runtime.resolve(rows, "agente0001")
        self.assertEqual((values["max_parallel_jobs"], texts, invalid, unknown), (8, {}, [], []))

    def test_valor_invalido_recusa_a_subida(self):
        rows = [_row("GLOBAL", "misfire_policy", "X"),
                _row("agente0001", "max_parallel_jobs", "0")]
        with self.assertRaises(runtime.SettingsInvalid) as ctx:
            runtime.SettingsState("agente0001", _Log()).boot(self.agent, rows)
        self.assertEqual([(p[0], p[1]) for p in ctx.exception.problems],
                         [("GLOBAL", "misfire_policy"), ("agente0001", "max_parallel_jobs")])
        self.assertIn("misfire_policy", str(ctx.exception))

    def test_chave_fora_do_catalogo_do_escopo_avisa_uma_vez(self):
        log = _Log()
        state = runtime.SettingsState("agente0001", log)
        rows = [_row("agente0001", "log_level", "DEBUG"), _row("GLOBAL", "nao_existe", "1"),
                _row("GLOBAL", "max_parallel_jobs", "2")]
        cfg = state.boot(self.agent, rows)
        self.assertEqual((cfg.logging.level, cfg.agent.max_parallel_jobs), ("INFO", 8))
        self.assertEqual(len(log.warnings), 3)
        state.refresh(cfg, rows)
        self.assertEqual(len(log.warnings), 3, "o aviso sai uma vez por escopo e chave")

    def test_releitura_mantem_o_ultimo_valido_e_lista_mudancas(self):
        log = _Log()
        state = runtime.SettingsState("agente0001", log)
        cfg = state.boot(self.agent, [_row("agente0001", "max_parallel_jobs", "2")])
        cfg, changes = state.refresh(cfg, [_row("agente0001", "max_parallel_jobs", "5"),
                                           _row("GLOBAL", "log_level", "WARN")])
        self.assertEqual((cfg.agent.max_parallel_jobs, cfg.logging.level), (5, "WARN"))
        self.assertEqual(changes, ["log_level: INFO -> WARN", "max_parallel_jobs: 2 -> 5"])
        bad = [_row("agente0001", "max_parallel_jobs", "zero"),
               _row("GLOBAL", "log_level", "WARN")]
        for _ in range(2):
            cfg, changes = state.refresh(cfg, bad)
            self.assertEqual((cfg.agent.max_parallel_jobs, changes), (5, []))
        self.assertEqual(len(log.warnings), 1)
        self.assertIn("max_parallel_jobs", log.warnings[0])
        cfg, changes = state.refresh(cfg, [])
        self.assertEqual((cfg.agent.max_parallel_jobs, cfg.logging.level), (8, "INFO"))
        self.assertEqual(changes, ["log_level: WARN -> INFO", "max_parallel_jobs: 5 -> 8"])

    def test_configuracao_montada_a_mao_fica_como_esta(self):
        cfg = types.SimpleNamespace(agent=types.SimpleNamespace(max_parallel_jobs=1))
        self.assertIs(runtime.apply(cfg, {"max_parallel_jobs": 5}), cfg)
        self.assertEqual(cfg.agent.max_parallel_jobs, 1)

    def test_chaves_migradas_ainda_no_arquivo(self):
        root = tempfile.mkdtemp(prefix="sss_stg_")
        self.addCleanup(shutil.rmtree, root, True)
        config = os.path.join(root, "config.ini")
        common = os.path.join(root, "common.ini")
        with open(config, "w", encoding="utf-8") as f:
            f.write("[app]\nname = agente0009\n[agent]\nmax_parallel_jobs = 4\n"
                    "env_passthrough = A ; comentario\n[connection_map]\na:1 = b:2\n"
                    "[logging]\nlevel = DEBUG\n")
        with open(common, "w", encoding="utf-8") as f:
            f.write("[storage]\nlog_retention_days = 10\nshared_base_dir = /x\n")
        cfg = types.SimpleNamespace(
            app=types.SimpleNamespace(config_path=config, common_path=common))
        self.assertEqual(runtime.ignored_file_keys(cfg), [
            "[storage] log_retention_days", "[logging] level", "[agent] max_parallel_jobs",
            "[agent] env_passthrough", "[connection_map]"])
        self.assertEqual(runtime.ignored_file_keys(types.SimpleNamespace(app=None)), [])


class TestApplyLogging(unittest.TestCase):
    """sss_logging.apply_settings: nível e tamanho do log sem recriar o handler (CR-040 C5)."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="sss_stg_log_")
        self.addCleanup(shutil.rmtree, self.root, True)
        self.name = "sss_test_apply_settings"
        cfg = types.SimpleNamespace(logging=types.SimpleNamespace(
            log_dir=self.root, level="INFO", app_log_max_bytes=1000),
            app=types.SimpleNamespace(name="web0001"))
        self.logger = sss_logging.configure(self.name, cfg)
        self.addCleanup(self._close)

    def _close(self):
        for handler in list(self.logger.handlers):
            self.logger.removeHandler(handler)
            handler.close()

    def test_nivel_e_tamanho_mudam_no_mesmo_handler(self):
        handler = self.logger.handlers[0]
        cfg = types.SimpleNamespace(
            logging=types.SimpleNamespace(level="DEBUG", app_log_max_bytes=5000))
        self.assertTrue(sss_logging.apply_settings(self.name, cfg, ("sss_test_apply_other",)))
        self.assertIs(self.logger.handlers[0], handler)
        self.assertEqual((self.logger.level, handler.level, handler.max_bytes),
                         (logging.DEBUG, logging.DEBUG, 5000))
        self.assertEqual(logging.getLogger("sss_test_apply_other").level, logging.DEBUG)
        self.assertFalse(sss_logging.apply_settings(self.name, cfg))
        cfg.logging.level = "WARN"
        sss_logging.apply_settings(self.name, cfg)
        self.assertEqual(handler.level, logging.WARNING)
        empty = types.SimpleNamespace(logging=None)
        self.assertFalse(sss_logging.apply_settings(self.name, empty))


if __name__ == "__main__":
    unittest.main()
