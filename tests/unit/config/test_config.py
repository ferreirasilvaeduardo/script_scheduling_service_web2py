# -*- coding: utf-8 -*-
"""Testes unitarios para sss_config, sss_logging e launchers (F0.2).

Segue rigorosamente AGENTS.md (§2.1, §3.3, §6, §7 e §8).
Python 3.6 estrito, sem fixtures com segredos reais (usa secrets.token_hex).
"""
import configparser
import io
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

from tests.support import _testenv
from sss.config import settings_catalog, sss_config
from sss.platform import path_guard
from sss.config import sss_logging


class TestConfig(unittest.TestCase):
    """Bateria de testes para validacao tipada de config.ini e secrets.cfg."""

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="sss_test_")
        self.app_dir = _testenv.APP_DIR
        self.repo_root = self.app_dir  # CR-022a: a aplicacao e a raiz do repositorio
        # CR-032 (D4): um modelo por processo, so para os testes.
        self.example_ini = os.path.join(self.app_dir, "tests", "support", "agente0001", "config.ini.example")
        self.example_web = os.path.join(self.app_dir, "tests", "support", "web0001", "config.ini.example")

        # O substituto registra o que load_secrets entrega (sss_config importa sss.core.masking dentro da funcao).
        self.masked = []
        masking_stub = types.ModuleType("sss.core.masking")
        masking_stub.register_secret = self.masked.append
        patcher = mock.patch.dict(sys.modules, {"sss.core.masking": masking_stub})
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        if os.path.exists(self.tmp_dir):
            shutil.rmtree(self.tmp_dir)

    def _copy_and_edit_ini(self, changes=None, sections_to_remove=None, keys_to_remove=None):
        """Gera <tmp>/<nome>/config.ini a partir do modelo do agente ou, quando so [web] muda, do web
        (CR-032, D4: sem formato unico). O secrets.cfg compartilhado fica em <tmp>/ (D14)."""
        web = bool(changes) and "web" in changes and "agent" not in changes
        cp = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=(";", "#"))
        with open(self.example_web if web else self.example_ini, "r", encoding="utf-8") as f:
            cp.read_file(f)

        if changes:
            for sec, keys in changes.items():
                if not cp.has_section(sec):
                    cp.add_section(sec)
                for k, v in keys.items():
                    cp.set(sec, k, str(v))

        if keys_to_remove:
            for sec, k in keys_to_remove:
                if cp.has_section(sec) and cp.has_option(sec, k):
                    cp.remove_option(sec, k)

        if sections_to_remove:
            for sec in sections_to_remove:
                if cp.has_section(sec):
                    cp.remove_section(sec)

        folder = os.path.join(self.tmp_dir, "web0001" if web else "agente0001")
        os.makedirs(folder, exist_ok=True)
        path_dest = os.path.join(folder, "config.ini")
        with open(path_dest, "w", encoding="utf-8") as f:
            cp.write(f)
        return path_dest

    def _create_temp_secrets(self, mode=0o600, include_oracle=True, tokens=None):
        """Cria secrets.cfg com valores pseudo-aleatorios (secrets.token_hex)."""
        if tokens is None:
            tokens = {
                "oracle_pwd": secrets.token_hex(16),
                "cookie_key": secrets.token_hex(32),
                "prod_pwd": secrets.token_hex(16),
                "hml_pwd": secrets.token_hex(16),
            }

        path = os.path.join(self.tmp_dir, "secrets.cfg")
        rows = []
        if include_oracle:
            rows.extend([
                "[oracle]",
                "password = %s" % tokens["oracle_pwd"],
                ""
            ])
        rows.extend([
            "[web]",
            "cookie_key = %s" % tokens["cookie_key"],
            "",
            "[environment:PRODUCAO]",
            "user = app_prod",
            "password = %s" % tokens["prod_pwd"],
            "",
            "[environment:HOMOLOGACAO]",
            "user = app_hml",
            "password = %s" % tokens["hml_pwd"],
            ""
        ])

        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(rows))

        os.chmod(path, mode)
        return path, tokens

    def _assert_migrated(self, section, key, path=None, **changes):
        """CR-040 C6 (D-C3): chave que foi para o banco recusa a subida e aponta a tela."""
        with self.assertRaises(sss_config.ConfigError) as ctx:
            sss_config.load(path or self._copy_and_edit_ini(changes=changes))
        self.assertEqual((ctx.exception.section, ctx.exception.key), (section, key), str(ctx.exception))
        self.assertIn("nao e mais aceita", str(ctx.exception))
        self.assertIn("Configuracoes", str(ctx.exception))

    def _db_value(self, key, text):
        """Valor pela validacao unica do catalogo (CR-040): a faixa saiu do arquivo e vale no banco."""
        return settings_catalog.validate(key, text)[0]

    def _db_refusal(self, key, text):
        with self.assertRaises(settings_catalog.SettingError, msg="%s=%r" % (key, text)):
            settings_catalog.validate(key, text)

    def test_config_criticos_canonica_com_timeout_oracle(self):
        cfg = sss_config.load(self.example_ini)
        self.assertEqual(sss_config.critical_config(cfg), "call=30")

    def test_connection_map_recusada_no_arquivo(self):
        """CR-040 C6: [connection_map] saiu do arquivo (chave connection_map do agente, na tela)."""
        for body in ("HostA:1521 = DestA:1522\n", ""):
            path = self._copy_and_edit_ini()
            with open(path, "a", encoding="utf-8") as handle:
                handle.write("\n[connection_map]\n" + body)
            with self.assertRaises(sss_config.ConfigError) as ctx:
                sss_config.load(path)
            self.assertEqual(ctx.exception.section, "connection_map")
            self.assertIn("Configuracoes", str(ctx.exception))
        self.assertEqual(self._db_value("connection_map", "HostA:1521=DestA:1522, HostA:1523=DestB:1524"),
                         (("HostA:1521", "DestA:1522"), ("HostA:1523", "DestB:1524")))

    def test_connection_map_ausente_vale_vazio(self):
        self.assertEqual(sss_config.load(self._copy_and_edit_ini()).connection_map, ())

    def test_connection_map_rejects_invalid_entries(self):
        entries = (
            "source = target:1521", "source:1521 = target", "source:0 = target:1521",
            "source:1521 = target:65536", "source:xyz = target:1521",
            "source:1521 = target:1521/service", "source:1521: target:1522",
            "source:1521 = target:1522\nsource:1521 = target:1523",
            "source:1521 = target:1522\n[connection_map]\nother:1521 = target:1523",
        )
        for entry in entries:
            path = self._copy_and_edit_ini()
            with open(path, "a", encoding="utf-8") as handle:
                handle.write("\n[connection_map]\n%s\n" % entry)
            with self.assertRaises(sss_config.ConfigError, msg=entry):
                sss_config.load(path)

    def test_connection_map_rejected_for_web(self):
        path = self._copy_and_edit_ini(changes={"web": {}})
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("\n[connection_map]\nsource:1521 = target:1522\n")
        with self.assertRaises(sss_config.ConfigError):
            sss_config.load(path)

    def test_connection_map_header_in_multiline_value_is_not_section(self):
        path = self._copy_and_edit_ini()
        with open(path, encoding="utf-8") as handle:
            content = handle.read()
        content = content.replace("dsn = localhost:2424/servico_homolog",
                                  "dsn = localhost:2424/servico_homolog\n    [connection_map]")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)
        cfg = sss_config.load(path)
        self.assertIn("[connection_map]", cfg.oracle.dsn)
        self.assertEqual(cfg.connection_map, ())

    def test_separador_dois_pontos_nas_outras_secoes(self):
        """O leitor separa a secao [connection_map]; nas demais, "chave : valor" continua aceito."""
        path = self._copy_and_edit_ini()
        with open(path, encoding="utf-8") as handle:
            content = handle.read()
        content = content.replace("owner = openrisow", "owner : openrisow")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)
        self.assertEqual(sss_config.load(path).oracle.owner, "openrisow")

    def test_config_valido(self):
        """Verifica carga do config.ini.example valido e integridade dos tipos."""
        cfg = sss_config.load(self.example_ini)

        # [app]
        self.assertFalse(hasattr(cfg.app, "sss_env"), "CR-032 (D11): sem sss_env")
        self.assertFalse(hasattr(cfg.app, "data_backend"))

        # [oracle]
        self.assertEqual(cfg.oracle.user, "sss_agente")
        self.assertEqual(cfg.oracle.dsn, "localhost:2424/servico_homolog")
        self.assertEqual(cfg.oracle.owner, "openrisow")
        self.assertEqual(cfg.oracle.table_prefix, "tbsdev_")
        self.assertEqual(cfg.oracle.driver_mode, "thick")
        self.assertFalse(hasattr(cfg.oracle, "oracle_client_lib_dir"), "CR-032 (D1)")
        self.assertEqual(cfg.oracle.call_timeout_ms, 30000)
        self.assertEqual(cfg.oracle.pool_min, 1)
        self.assertEqual(cfg.oracle.pool_max, 4)

        # [secrets]
        self.assertEqual(cfg.secrets.secrets_file, os.path.join(self.app_dir, "tests", "support", "secrets.cfg"))

        # [agent]
        # CR-032 (D4): agent_id, work_dir e log_dir saem sempre do name.
        self.assertEqual((cfg.app.name, cfg.app.role, cfg.agent.agent_id), ("agente0001", "agent", "agente0001"))
        # Etapa 2 (D6): os ambientes do agente vem so do banco; o config nao os tem mais.
        self.assertNotIn("environments", sss_config.AgentConfig._fields)
        self.assertFalse(hasattr(cfg.agent, "base_script_dirs"))
        self.assertEqual(cfg.agent.work_dir, os.path.join(sss_config.VAR_DIR, "agente0001", "works"))
        self.assertFalse(hasattr(cfg.agent, "script_owner_uids"), "CR-011")
        self.assertEqual(cfg.agent.max_parallel_jobs, 8, "CR-040: padrao do catalogo ate ler o banco")
        self.assertFalse(hasattr(cfg.agent, "max_parallel_hard_limit"), "CR-032 (D1)")
        self.assertFalse(hasattr(cfg.agent, "claim_batch_size"), "CR-032 (D1)")
        self.assertEqual(cfg.agent.schedule_batch_size, 50)
        self.assertEqual(cfg.agent.orchestrator_interval_s, 10)
        self.assertEqual(cfg.agent.cancel_poll_interval_s, 2)
        self.assertEqual(cfg.agent.heartbeat_interval_s, 10)
        self.assertEqual(cfg.agent.fence_timeout_s, 90)
        self.assertEqual(cfg.agent.node_offline_timeout_s, 180)
        self.assertEqual(cfg.agent.kill_grace_s, 5)
        self.assertEqual(cfg.agent.script_timeout_s, 604800)
        self.assertEqual(cfg.agent.shutdown_mode, "TERMINATE")
        self.assertEqual(cfg.agent.shutdown_grace_s, 30)
        self.assertEqual(cfg.agent.misfire_policy, "RUN_ONCE")
        self.assertEqual(cfg.agent.misfire_tolerance_s, 300)
        self.assertEqual(cfg.agent.cron_horizon_days, 1461)
        self.assertEqual(cfg.agent.child_locale, "C.UTF-8")
        self.assertEqual(cfg.agent.env_passthrough, (), "CR-040: vem do banco")

        # [logging] (Fase 4: padrao vem de [storage] log_base_dir = var/logs)
        expected_log_dir = os.path.normpath(os.path.join(sss_config.APP_DIR, "var", "logs"))
        self.assertEqual(cfg.logging.log_dir, expected_log_dir)
        self.assertEqual(cfg.logging.level, "INFO")
        self.assertEqual(cfg.logging.app_log_max_bytes, 10485760)
        self.assertEqual(cfg.storage.log_base_dir, expected_log_dir)
        self.assertEqual(cfg.storage.log_retention_days, 730)

        # [web]
        self.assertEqual(cfg.web.session_idle_timeout_s, 1800)
        self.assertEqual(cfg.web.login_max_attempts, 5)
        self.assertEqual(cfg.web.login_lockout_s, 900)
        self.assertEqual(cfg.web.log_poll_interval_s, 3)
        self.assertEqual(cfg.web.trusted_proxies, ())
        self.assertFalse(hasattr(cfg.web, "input_upload_max_bytes"))
        self.assertFalse(hasattr(cfg.web, "files_upload_max_bytes"))
        self.assertEqual(cfg.storage.work_dir_retention_days, 365)
        self.assertEqual(cfg.storage.shared_base_dir,
                         os.path.normpath(os.path.join(sss_config.APP_DIR, "var", "shared")))
        self.assertEqual(cfg.storage.upload_max_size_mb, 15360)
        web = sss_config.load(self.example_web)
        self.assertEqual((web.app.role, web.web.allowed_origins, web.agent.agent_id),
                         ("web", ("http://127.0.0.1:18000",), None))

        # CR-030: sem [retention]
        self.assertFalse(hasattr(cfg, "retention"))

        # Acesso via indexacao estilo dict
        self.assertEqual(cfg["app"]["name"], "agente0001")
        self.assertEqual(cfg["oracle"]["owner"], "openrisow")

        # Imutabilidade estrita
        with self.assertRaises(AttributeError):
            cfg.app.name = "outro"

    def test_chave_ausente(self):
        """Verifica rejeicao fail-fast quando chave obrigatoria esta ausente."""
        ini = self._copy_and_edit_ini(keys_to_remove=[("oracle", "dsn")])
        with self.assertRaises(sss_config.ConfigError) as ctx:
            sss_config.load(ini)
        self.assertEqual(ctx.exception.section, "oracle")
        self.assertEqual(ctx.exception.key, "dsn")

    def test_secao_ausente(self):
        """Verifica rejeicao fail-fast quando secao inteira esta ausente."""
        ini = self._copy_and_edit_ini(sections_to_remove=["oracle"])
        with self.assertRaises(sss_config.ConfigError) as ctx:
            sss_config.load(ini)
        self.assertEqual(ctx.exception.section, "oracle")
        # CR-040 C6: o papel vem do nome; o agente nao aceita [web], e o web precisa dela.
        with self.assertRaises(sss_config.ConfigError) as ctx:
            sss_config.load(self._copy_and_edit_ini(changes={"web": {"allowed_origins": "http://x"},
                                                             "app": {"name": "agente0001"}}))
        self.assertEqual(ctx.exception.section, "web")
        self.assertIn("so do config do web", str(ctx.exception))
        with self.assertRaises(sss_config.ConfigError) as ctx:
            sss_config.load(self._copy_and_edit_ini(sections_to_remove=["web"],
                                                    changes={"web": {}}))
        self.assertEqual(ctx.exception.section, "web")

    def test_chave_desconhecida(self):
        """Verifica rejeicao de chave desconhecida no config.ini."""
        ini = self._copy_and_edit_ini(changes={"oracle": {"chave_fantasma": "123"}})
        with self.assertRaises(sss_config.ConfigError) as ctx:
            sss_config.load(ini)
        self.assertEqual(ctx.exception.section, "oracle")
        self.assertEqual(ctx.exception.key, "chave_fantasma")

        # Chaves legadas driver e use_thick_mode removidas no F7.0
        for key_legacy, val in (("driver", "oracledb"), ("use_thick_mode", "true")):
            ini_leg = self._copy_and_edit_ini(changes={"oracle": {key_legacy: val}})
            with self.assertRaises(sss_config.ConfigError) as ctx_leg:
                sss_config.load(ini_leg)
            self.assertEqual(ctx_leg.exception.section, "oracle")
            self.assertEqual(ctx_leg.exception.key, key_legacy)

    def test_secao_desconhecida(self):
        """Verifica rejeicao de secao nao documentada no config.ini."""
        ini = self._copy_and_edit_ini(changes={"secao_estranha": {"foo": "bar"}})
        with self.assertRaises(sss_config.ConfigError) as ctx:
            sss_config.load(ini)
        self.assertEqual(ctx.exception.section, "secao_estranha")

    def test_tipo_invalido(self):
        """Verifica rejeicao de valores com tipo incompativel."""
        # int invalido
        ini_int = self._copy_and_edit_ini(changes={"oracle": {"call_timeout_ms": "um"}})
        with self.assertRaises(sss_config.ConfigError):
            sss_config.load(ini_int)

        # driver_mode invalido
        ini_mode = self._copy_and_edit_ini(changes={"oracle": {"driver_mode": "invalido"}})
        with self.assertRaises(sss_config.ConfigError):
            sss_config.load(ini_mode)

        # enum invalido: misfire_policy saiu do arquivo (CR-040) e e validada pelo catalogo
        self._assert_migrated("agent", "misfire_policy", agent={"misfire_policy": "SKIP"})
        self._db_refusal("misfire_policy", "TALVEZ")

        # Chaves removidas no CR-011: so aviso, com orientacao (CR-036, D6; antes recusavam a subida).
        for key in ("script_owner_uids", "ambientes_exigem_hash"):
            sss_config.pending_warnings()
            sss_config.load(self._copy_and_edit_ini(changes={"agent": {key: "0"}}))
            self.assertTrue(any("%s ignorada" % key in m and "apague a linha" in m
                                for m in sss_config.pending_warnings()), key)

        # CR-015a: chaves com nome em ingles; a antiga e recusada com o nome novo, nunca aceita.
        for (section, old), new in sss_config.RENAMED_KEYS.items():
            ini = self._copy_and_edit_ini(changes={section: {old: "1"}})
            with self.assertRaises(sss_config.ConfigError) as ctx:
                sss_config.load(ini)
            self.assertIn("%s passou a se chamar %s" % (old, new), str(ctx.exception))

        # CR-030: [retencao] e [retention] sao ignoradas com aviso (o purge saiu).
        ini = self._copy_and_edit_ini()
        with open(ini, "a", encoding="utf-8") as f:
            f.write("\n[retencao]\npurge_user = x\n")
        sss_config.pending_warnings()
        sss_config.load(ini)
        self.assertTrue(any("[retencao] purge_user ignorada" in w for w in sss_config.pending_warnings()))

    def test_fora_da_faixa(self):
        """Verifica rejeicao de valores fora das faixas minimas/maximas."""
        ini = self._copy_and_edit_ini(changes={"oracle": {"call_timeout_ms": "0"}})
        with self.assertRaises(sss_config.ConfigError):
            sss_config.load(ini)
        # CR-040: max_parallel_jobs e app_log_max_bytes ficam no banco; a faixa vale no catalogo.
        self._db_refusal("max_parallel_jobs", "1000")
        self._db_refusal("app_log_max_bytes", "500")
        self._assert_migrated("logging", "app_log_max_bytes", logging={"app_log_max_bytes": "2048"})

        # app_log_backups sai no CR-005 e passa a ser recusada como desconhecida
        ini_old = self._copy_and_edit_ini(changes={"logging": {"app_log_backups": "10"}})
        with self.assertRaises(sss_config.ConfigError) as ctx_old:
            sss_config.load(ini_old)
        self.assertEqual(ctx_old.exception.key, "app_log_backups")

    def test_cada_invariante(self):
        """CR-032 (D1, D2, D3): os tempos de saude, o teto e o pool sao fixos; as linhas antigas viram aviso
        e o valor fixo vale."""
        sss_config.pending_warnings()
        ini = self._copy_and_edit_ini(changes={
            "agent": {"max_parallel_hard_limit": "2", "fence_timeout_s": "100", "heartbeat_interval_s": "31",
                      "claim_batch_size": "1", "kill_grace_s": "60", "shutdown_mode": "DRAIN"},
            "oracle": {"pool_min": "5", "pool_max": "4", "oracle_client_lib_dir": "/opt/ic"}})
        cfg = sss_config.load(ini)
        web = sss_config.load(self._copy_and_edit_ini(changes={"web": {"max_threads": "1"}}))
        self.assertEqual((cfg.agent.fence_timeout_s, cfg.agent.heartbeat_interval_s, cfg.agent.kill_grace_s,
                          cfg.agent.shutdown_mode, cfg.oracle.pool_min, cfg.oracle.pool_max, web.web.max_threads),
                         (90, 10, 5, "TERMINATE", 1, 4, 16))
        warnings = "\n".join(sss_config.pending_warnings())
        for key in ("[agent] max_parallel_hard_limit", "[agent] fence_timeout_s", "[oracle] pool_min",
                    "[oracle] oracle_client_lib_dir", "[web] max_threads", "[agent] shutdown_mode"):
            self.assertIn(key, warnings)
        self.assertIn("valor fixo no codigo desde o CR-032 (90)", warnings)
        self.assertIn("sem efeito, retirada no CR-032", warnings)

    def test_data_backend_removida(self):
        """F7.3: a aplicacao usa sempre o Oracle; a chave antiga so gera aviso, que diz isso (CR-036, D6)."""
        for value in ("FAKE", "ORACLE"):
            sss_config.pending_warnings()
            cfg = sss_config.load(self._copy_and_edit_ini(changes={"app": {"data_backend": value}}))
            self.assertFalse(hasattr(cfg.app, "data_backend"))
            self.assertTrue(any("data_backend ignorada" in m and "sempre o Oracle" in m
                                for m in sss_config.pending_warnings()), value)

    def test_prefixo_fixo_por_ambiente(self):
        """O prefixo nao e mais parametrizado: fixo por ambiente (tbsdev_ em DEV, tbsprd_ em PROD)."""
        sss_config.pending_warnings()
        ini = self._copy_and_edit_ini(changes={"oracle": {"table_prefix": "qualquer_"}})
        cfg = sss_config.load(ini)
        self.assertEqual(cfg.oracle.table_prefix, "tbsdev_")
        self.assertTrue(any("table_prefix ignorada" in m for m in sss_config.pending_warnings()))

    def test_pastas_base_recusadas(self):
        """CR-005 (README §12.1): base_script_dirs e a antiga base_script_dir nao existem; desde o CR-040,
        qualquer chave nao ignorada de [agent] recusa a subida porque a secao saiu do arquivo."""
        for key, value in (("base_script_dirs", "ROTINAS=/opt/automacoes/scripts"),
                             ("base_script_dir", "/opt/automacoes/scripts"),
                             ("script_owner_sids", "S-1-5-32-544")):
            ini = self._copy_and_edit_ini(changes={"agent": {key: value}})
            with self.assertRaises(sss_config.ConfigError, msg=key) as ctx:
                sss_config.load(ini)
            self.assertEqual(ctx.exception.key, key)
            self.assertIn("saiu do config.ini", ctx.exception.reason)

    def test_login_max_tentativas_cabe_em_number_2(self):
        """CR-003 P2: tentativas_falha e NUMBER(2), entao o teto e 99 (no catalogo, CR-040)."""
        self._db_refusal("login_max_attempts", "100")
        self.assertEqual(self._db_value("login_max_attempts", "99"), 99)
        self._assert_migrated("web", "login_max_attempts", web={"login_max_attempts": "99"})

    def _patch_var_dir(self, folder=None):
        """APP_DIR/VAR_DIR na pasta temporaria: o log nunca vai para o var/ real do DEV (CR-032/Fase 4)."""
        base = folder or self.tmp_dir
        p1 = mock.patch.object(sss_config, "APP_DIR", base)
        p2 = mock.patch.object(sss_config, "VAR_DIR", os.path.join(base, "var"))
        p1.start()
        p2.start()
        self.addCleanup(p2.stop)
        self.addCleanup(p1.stop)

    def _get_with_ini(self, ini, log_name="sss_web"):
        sss_config.reset_config_cache()
        self.addCleanup(sss_config.reset_config_cache)
        return sss_config.get_config(log_name, path=ini)

    def _read_app_log(self, log_dir, log_name, instance_name="web0001"):
        """Fase 4: CRITICAL inicial fica em log_dir/internal/app/<instancia>/AAAA/MM/DD/HH/MI/<log_name>_<PID>.log."""
        expected = "%s_%d.log" % (log_name, os.getpid())
        found = []
        for root, _dirs, files in os.walk(log_dir):
            found.extend(os.path.join(root, a) for a in files)
        self.assertFalse(os.path.exists(os.path.join(log_dir, log_name + ".log")))
        self.assertEqual(len(found), 1, found)
        self.assertEqual(os.path.basename(found[0]), expected)
        parts = os.path.relpath(os.path.dirname(found[0]), log_dir).split(os.sep)
        self.assertEqual(parts[:3], ["internal", "app", instance_name])
        self.assertEqual(len(parts), 8)
        self.assertEqual(stat.S_IMODE(os.stat(found[0]).st_mode), 0o640)
        with open(found[0], encoding="utf-8") as f:
            return f.read()

    def test_configuracao_invalida_gera_critical_no_log(self):
        """CR-003 P2: CRITICAL com secao, chave e motivo no log da aplicacao quando log_dir e utilizavel."""
        self._patch_var_dir()
        log_dir = os.path.join(self.tmp_dir, "var", "logs")
        os.makedirs(log_dir)
        ini = self._copy_and_edit_ini(changes={"web": {"login_max_attempts": "100"}})
        with self.assertRaises(sss_config.ConfigError):
            self._get_with_ini(ini)
        content = self._read_app_log(log_dir, "sss_web", instance_name="web0001")
        self.assertIn(" CRITICAL ", content)
        self.assertIn("login_max_attempts", content)
        self.assertIn("[action=INICIO]", content)
        # Falha repetida no mesmo minuto e processo (nova requisicao) vai para o mesmo arquivo.
        with self.assertRaises(sss_config.ConfigError):
            self._get_with_ini(ini)
        self.assertEqual(self._read_app_log(log_dir, "sss_web", instance_name="web0001").count(" CRITICAL "), 2)

    def test_configuracao_invalida_sem_log_dir_vai_para_stderr(self):
        """CR-003 P2: sem log_dir utilizavel, o CRITICAL vai para o stderr no mesmo formato."""
        self._patch_var_dir(os.path.join(self.tmp_dir, "nao", "existe"))
        ini = self._copy_and_edit_ini(changes={"oracle": {"owner": "1_invalido"}})
        with mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            with self.assertRaises(sss_config.ConfigError):
                self._get_with_ini(ini)
        self.assertIn(" CRITICAL ", err.getvalue())
        self.assertIn("owner", err.getvalue())

    def test_segredos_invalidos_geram_critical_sem_valor(self):
        """CR-003 P2: falha em secrets.cfg vira CRITICAL sem nenhum valor de segredo."""
        self._patch_var_dir()
        log_dir = os.path.join(self.tmp_dir, "var", "logs")
        os.makedirs(log_dir)
        # CR-032 (D14): o secrets.cfg compartilhado fica na pasta de cima da do config (<tmp>/secrets.cfg).
        path_sec, tokens = self._create_temp_secrets(mode=0o600)
        ini = self._copy_and_edit_ini()
        self._get_with_ini(ini)
        sss_config.reset_secrets_cache()
        self.addCleanup(sss_config.reset_secrets_cache)
        if os.geteuid() != 0:
            os.chmod(path_sec, 0o000)
        else:
            with open(path_sec, "w", encoding="utf-8") as fh:
                fh.write("[oracle]\npassword = %s\n" % tokens["oracle"])
        try:
            with self.assertRaises(sss_config.ConfigError):
                sss_config.get_secrets("sss_web")
        finally:
            if os.path.exists(path_sec):
                os.chmod(path_sec, 0o600)
        content = self._read_app_log(log_dir, "sss_web", instance_name="agente0001")
        self.assertIn(" CRITICAL ", content)
        for value in tokens.values():
            self.assertNotIn(value, content)

    def test_owner_invalido_comeca_com_digito(self):
        """Verifica restricao de regex de owner."""
        ini_owner = self._copy_and_edit_ini(changes={
            "oracle": {"owner": "1_invalido"}
        })
        with self.assertRaises(sss_config.ConfigError) as ctx:
            sss_config.load(ini_owner)
        self.assertEqual(ctx.exception.key, "owner")
        with self.assertRaises(sss_config.ConfigError):
            sss_config.load(ini_owner)

        # CR-032 (D4): o agent_id e o name; name com caractere proibido e recusado
        with self.assertRaises(sss_config.ConfigError):
            sss_config.load(self._copy_and_edit_ini(changes={"app": {"name": "srv linux prod"}}))

        # init_db, seed e purge sao atores reservados do sistema (CR-006, README §8.12)
        for reserved in ("init_db", "seed", "purge"):
            with self.assertRaises(sss_config.ConfigError) as ctx_res:
                sss_config.load(self._copy_and_edit_ini(changes={"app": {"name": reserved}}))
            self.assertEqual(ctx_res.exception.key, "name")
        # Fase 2: agente deve comecar com 'agente' e web com 'web'.
        for invalid in ("seed01", "srv-01"):
            with self.assertRaises(sss_config.ConfigError) as ctx_inv:
                sss_config.load(self._copy_and_edit_ini(changes={"app": {"name": invalid}}))
            self.assertEqual(ctx_inv.exception.key, "name")
        ini_ok = self._copy_and_edit_ini(changes={"app": {"name": "agente_fiscal"}})
        self.assertEqual(sss_config.load(ini_ok).agent.agent_id, "agente_fiscal")
        # CR-040 C6: o nome decide o papel; agente0001 com [web] e um agente com secao alheia.
        for invalid_web, section in (("agente0001", "web"), ("app_web", "app"), ("portal01", "app")):
            with self.assertRaises(sss_config.ConfigError) as ctx_inv:
                sss_config.load(self._copy_and_edit_ini(changes={
                    "app": {"name": invalid_web}, "web": {"allowed_origins": "http://127.0.0.1:18000"},
                }))
            self.assertEqual(ctx_inv.exception.section, section, invalid_web)
        ini_web_ok = self._copy_and_edit_ini(changes={
            "app": {"name": "web_portal"}, "web": {"allowed_origins": "http://127.0.0.1:18000"},
        })
        self.assertEqual(sss_config.load(ini_web_ok).app.name, "web_portal")

    def test_env_passthrough_com_ld_preload(self):
        """Variaveis perigosas bloqueadas no passthrough (validacao do catalogo, CR-040)."""
        self._db_refusal("env_passthrough", "ORACLE_HOME,LD_PRELOAD")
        # PYTHONHOME e PYTHONSTARTUP continuam bloqueados; PYTHONPATH e permitido (decisao 2026-12-11)
        self._db_refusal("env_passthrough", "PYTHONHOME")
        self.assertIn("PYTHONPATH", self._db_value("env_passthrough", "ORACLE_HOME,PYTHONPATH"))
        self._assert_migrated("agent", "env_passthrough", agent={"env_passthrough": "ORACLE_HOME"})

    def test_secrets_modo_0644_e_sem_leitura(self):
        """Verifica que secrets.cfg exige apenas permissao minima de leitura (R_OK)."""
        path_sec, _ = self._create_temp_secrets(mode=0o644)
        secrets_value = sss_config.load_secrets(path_sec)
        self.assertIsNotNone(secrets_value)

        if os.geteuid() != 0:
            os.chmod(path_sec, 0o000)
            try:
                with self.assertRaises(sss_config.ConfigError) as ctx:
                    sss_config.load_secrets(path_sec)
                self.assertIn("sem permissao de leitura", str(ctx.exception))
            finally:
                os.chmod(path_sec, 0o600)

    def test_repr_segredos_sem_valores(self):
        """Verifica que repr() e str() de Segredos nunca vazam credenciais."""
        path_sec, tokens = self._create_temp_secrets(mode=0o600)
        secrets_value = sss_config.load_secrets(path_sec)
        # CR-032 (D14): o arquivo e compartilhado; o web le [web], o agente le os ambientes.
        agent_secrets = sss_config.load_secrets(path_sec, role="agent")

        repr_str = repr(secrets_value) + repr(agent_secrets)
        str_str = str(secrets_value) + str(agent_secrets)

        # Nenhum token pode aparecer em repr ou str
        for name_tok, value_tok in tokens.items():
            self.assertNotIn(
                value_tok, repr_str,
                "Token %s vazou no repr(segredos)!" % name_tok
            )
            self.assertNotIn(
                value_tok, str_str,
                "Token %s vazou no str(segredos)!" % name_tok
            )

        # Checagem nos sub-objetos
        self.assertNotIn(tokens["oracle_pwd"], repr(secrets_value.oracle))
        self.assertNotIn(tokens["cookie_key"], repr(secrets_value.web))
        self.assertNotIn(tokens["prod_pwd"], repr(agent_secrets.get_environment("PRODUCAO")))

        # Os valores estao acessiveis pelas propriedades internas
        self.assertEqual(secrets_value.oracle_password, tokens["oracle_pwd"])
        self.assertEqual(secrets_value.cookie_key, tokens["cookie_key"])
        self.assertEqual(agent_secrets.get_environment("PRODUCAO").password, tokens["prod_pwd"])
        self.assertIsNone(secrets_value.get_environment("PRODUCAO"), "o web nao le os ambientes")

    def test_secrets_dev_fake_sem_oracle(self):
        """Verifica que [oracle] e opcional no secrets.cfg somente em DEV com FAKE."""
        path_sec, tokens = self._create_temp_secrets(mode=0o600, include_oracle=False)

        # Em DEV e FAKE -> sucesso
        seg_dev = sss_config.load_secrets(path_sec, data_backend="FAKE")
        self.assertIsNone(seg_dev.oracle_password)
        self.assertEqual(seg_dev.cookie_key, tokens["cookie_key"])

        # Em PROD e ORACLE -> erro por [oracle] ausente
        with self.assertRaises(sss_config.ConfigError):
            sss_config.load_secrets(path_sec, data_backend="ORACLE")

    def test_segredos_carregados_sao_registrados_no_masking(self):
        """Regressao: todo segredo carregado e entregue a masking.register_secret (AGENTS §3.3)."""
        path_sec, tokens = self._create_temp_secrets(mode=0o600)
        # CR-032 (D14): cada papel le o que precisa do arquivo compartilhado; revisao do CR-032 (achado 3): os
        # segredos das secoes do outro papel tambem entram no masking (o script le o mesmo arquivo).
        # Sem [crypto] no arquivo, a chave padrao tambem e segredo carregado (decisao de 17/12/2026).
        everything = sorted([tokens["oracle_pwd"], tokens["cookie_key"], tokens["prod_pwd"], tokens["hml_pwd"],
                             sss_config.DEFAULT_CRYPTO_MASTER_KEY])
        seg = sss_config.load_secrets(path_sec)
        self.assertEqual(sorted(self.masked), everything)
        self.assertEqual(seg.environments, {}, "o web nao le os ambientes")
        del self.masked[:]
        seg = sss_config.load_secrets(path_sec, role="agent")
        self.assertEqual(sorted(self.masked), everything)
        self.assertIsNone(seg.cookie_key, "o agente nao le o cookie_key")

        del self.masked[:]
        path_sec, tokens = self._create_temp_secrets(mode=0o600, include_oracle=False)
        sss_config.load_secrets(path_sec, data_backend="FAKE")
        self.assertEqual(sorted(self.masked), sorted([tokens["cookie_key"], tokens["prod_pwd"], tokens["hml_pwd"],
                                                      sss_config.DEFAULT_CRYPTO_MASTER_KEY]))

    def test_enc1_round_trip_limite_e_autenticacao(self):
        key = secrets.token_hex(32)
        password = u"S3nh@-ambiente-ç"
        token = sss_config.encrypt_secret(password, key)
        self.assertTrue(token.startswith("enc1:"))
        self.assertLessEqual(len(token), sss_config.ENVIRONMENT_PASSWORD_TOKEN_MAX_CHARS)
        self.assertEqual(sss_config.decrypt_secret(token, key), password)
        self.assertIn(password, self.masked)
        with self.assertRaises(sss_config.ConfigError):
            sss_config.decrypt_secret(token, secrets.token_hex(32))
        tampered = token[:30] + ("A" if token[30] != "A" else "B") + token[31:]
        with self.assertRaises(sss_config.ConfigError):
            sss_config.decrypt_secret(tampered, key)

        maximum = sss_config.encrypt_secret("p" * 2930, key)
        self.assertLessEqual(len(maximum), 4000)
        with self.assertRaises(sss_config.ConfigError):
            sss_config.encrypt_secret("p" * 2931, key)

    def test_crypto_master_key_e_lida_e_mascarada(self):
        path_sec, _tokens = self._create_temp_secrets(mode=0o600)
        key = secrets.token_hex(32)
        with open(path_sec, "a", encoding="utf-8") as f:
            f.write("\n[crypto]\nmaster_key = %s\n" % key)
        web_secrets = sss_config.load_secrets(path_sec, role="web")
        agent_secrets = sss_config.load_secrets(path_sec, role="agent")
        self.assertEqual(web_secrets.crypto_master_key, key)
        self.assertEqual(agent_secrets.crypto_master_key, key)
        self.assertFalse(web_secrets.crypto_master_key_is_default)
        self.assertFalse(agent_secrets.crypto_master_key_is_default)
        self.assertIn(key, self.masked)
        self.assertNotIn(key, repr(web_secrets))
        self.assertNotIn(key, str(agent_secrets))

    def test_crypto_master_key_padrao_quando_ausente_ou_vazia(self):
        """Decisao de 17/12/2026 (README §4.1): sem [crypto], sem master_key ou com ela vazia vale o padrao."""
        default = sss_config.DEFAULT_CRYPTO_MASTER_KEY
        self.assertGreaterEqual(len(default.encode("utf-8")), sss_config.CRYPTO_MASTER_KEY_MIN_BYTES)
        for extra in ("", "\n[crypto]\n", "\n[crypto]\nmaster_key =\n", "\n[crypto]\nmaster_key =    \n"):
            with self.subTest(extra=extra):
                del self.masked[:]
                path_sec, _tokens = self._create_temp_secrets(mode=0o600)
                with open(path_sec, "a", encoding="utf-8") as f:
                    f.write(extra)
                for role in ("web", "agent"):
                    loaded = sss_config.load_secrets(path_sec, role=role)
                    self.assertEqual(loaded.crypto_master_key, default)
                    self.assertTrue(loaded.crypto_master_key_is_default)
                    self.assertNotIn(default, repr(loaded))
                self.assertIn(default, self.masked)
        token = sss_config.encrypt_secret("SenhaAmbienteSegura", default)
        self.assertEqual(sss_config.decrypt_secret(token, default), "SenhaAmbienteSegura")
        self.assertNotIn(default, sss_config.MSG_DEFAULT_CRYPTO_MASTER_KEY)

    def test_crypto_master_key_valida_faixa_e_chaves_desconhecidas(self):
        path_sec, _tokens = self._create_temp_secrets(mode=0o600)
        with open(path_sec, "a", encoding="utf-8") as f:
            f.write("\n[crypto]\nmaster_key = %s\n" % ("x" * 31))
        with self.assertRaises(sss_config.ConfigError) as ctx:
            sss_config.load_secrets(path_sec)
        self.assertIn("pelo menos 32 bytes", str(ctx.exception))
        self.assertNotIn("x" * 31, str(ctx.exception))

        path_sec, _tokens = self._create_temp_secrets(mode=0o600)
        with open(path_sec, "a", encoding="utf-8") as f:
            f.write("\n[crypto]\nmaster_key = %s\nextra = nao-permitida\n" % ("k" * 32))
        with self.assertRaises(sss_config.ConfigError) as ctx:
            sss_config.load_secrets(path_sec)
        self.assertIn("Chave desconhecida em [crypto]", str(ctx.exception))

    def test_carga_de_segredos_sem_masking_falha(self):
        """Regressao: sem masking.py a carga falha, em vez de seguir sem mascaramento."""
        path_sec, _ = self._create_temp_secrets(mode=0o600)
        with mock.patch.dict(sys.modules, {"sss.core.masking": None}):
            with self.assertRaises(ImportError):
                sss_config.load_secrets(path_sec)

    def _cfg_with_log_dir(self, log_dir):
        cfg = sss_config.load(self.example_ini)
        return cfg._replace(logging=cfg.logging._replace(log_dir=log_dir))

    def test_log_dir_criado_com_0750_independente_da_umask(self):
        """O chmod apos makedirs garante 0o750 mesmo com umask restritiva."""
        log_dir = os.path.join(self.tmp_dir, "logs_novos")
        umask_previous = os.umask(0o077)
        try:
            logger = sss_logging.configure("teste_umask", self._cfg_with_log_dir(log_dir))
        finally:
            os.umask(umask_previous)
        for h in list(logger.handlers):
            logger.removeHandler(h)
            h.close()
        self.assertEqual(stat.S_IMODE(os.stat(log_dir).st_mode), 0o750)

    def test_falha_no_chmod_do_log_dir_propaga(self):
        """Regressao: falha no chmod do log_dir aborta a configuracao (antes: except OSError: pass)."""
        log_dir = os.path.join(self.tmp_dir, "logs_chmod")
        with mock.patch("sss.config.sss_logging.os.chmod", side_effect=PermissionError(1, "Operation not permitted")):
            with self.assertRaises(OSError):
                sss_logging.configure("teste_chmod", self._cfg_with_log_dir(log_dir))

    def test_formato_log_readme_13(self):
        """Valida que o log gerado segue fielmente o formato do README §13."""
        sss_config.pending_warnings()  # avisos de outros testes iriam para este log
        cfg = sss_config.load(self.example_ini)
        # Substitui log_dir para diretorio temporario do teste
        cfg_tmp = cfg._replace(logging=cfg.logging._replace(log_dir=self.tmp_dir))

        logger = sss_logging.configure("teste_formato", cfg_tmp)
        logger.info("Mensagem padrao sem contexto explicito")

        adapter = sss_logging.get_adapter(logger, agent="srv-prod-01", ticket="9876", action="SPAWN")
        adapter.info("Processo filho instanciado com sucesso")

        log_path = logger.handlers[0].baseFilename
        self.assertTrue(os.path.isfile(log_path))
        self.assertIn(os.path.join(self.tmp_dir, "internal", "app"), log_path)

        with open(log_path, "r", encoding="utf-8") as f:
            rows = [line.strip() for line in f if line.strip()]

        self.assertGreaterEqual(len(rows), 2)

        # Regex estrita do formato README §13:
        # %(asctime)s %(levelname)s [pid=%(process)d] [agent=<id>] [ticket=<id|->] [action=<CLAIM|SPAWN|HB|...>] %(message)s
        # asctime: data ISO local com offset: YYYY-MM-DDTHH:MM:SS(.microseconds)?(Z|[+-]HH:MM)
        default = (
            r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[+-]\d{2}:\d{2}|Z)\s+"
            r"(DEBUG|INFO|WARN|WARNING|ERROR|CRITICAL)\s+"
            r"\[pid=\d+\]\s+\[agent=[^\]]+\]\s+\[ticket=[^\]]+\]\s+\[action=[^\]]+\]\s+.*$"
        )

        for line in rows:
            self.assertRegex(line, default, "Linha de log fora do padrao README §13: %s" % line)

        # Verifica campos da linha emitida pelo adapter
        line_adapter = rows[1]
        self.assertIn("[agent=srv-prod-01]", line_adapter)
        self.assertIn("[ticket=9876]", line_adapter)
        self.assertIn("[action=SPAWN]", line_adapter)
        self.assertIn("Processo filho instanciado com sucesso", line_adapter)

    def test_launchers_syntax_bash_n(self):
        """Verifica a sintaxe dos launchers bin/sss-web.sh e bin/sss-scheduler.sh."""
        web_sh = os.path.join(self.repo_root, "bin", "sss-web.sh")
        scheduler_sh = os.path.join(self.repo_root, "bin", "sss-scheduler.sh")

        self.assertTrue(os.path.isfile(web_sh), "Arquivo ausente: %s" % web_sh)
        self.assertTrue(os.path.isfile(scheduler_sh), "Arquivo ausente: %s" % scheduler_sh)

        res_web = subprocess.run(["bash", "-n", web_sh])
        self.assertEqual(res_web.returncode, 0, "bash -n falhou em sss-web.sh")

        res_sched = subprocess.run(["bash", "-n", scheduler_sh])
        self.assertEqual(res_sched.returncode, 0, "bash -n falhou em sss-scheduler.sh")

    @unittest.skipIf(os.geteuid() == 0, "o launcher recusa root antes de checar os argumentos")
    def test_launcher_web_recusa_comando_arbitrario(self):
        """CR-003 P10 (README §12.2): so o processo Python do SSS; nada de exec de comando arbitrario."""
        web_sh = os.path.join(self.repo_root, "bin", "sss-web.sh")
        # CR-021e2: so o run_web.py; web2py.py e qualquer outro script sao recusados.
        for args in (["/bin/sh", "-c", "id"], ["/usr/bin/python3", "outro.py"], ["python3", "web2py.py"]):
            res = subprocess.run(["bash", web_sh] + args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.assertEqual(res.returncode, 2, args)


if __name__ == "__main__":
    unittest.main()


class TestBuild(unittest.TestCase):
    """Versao com o id do pacote (src/sss/BUILD): <base>+<build>, ate 20 caracteres (<prefixo>agents.version)."""

    def test_le_o_build_valido(self):
        folder = tempfile.mkdtemp(prefix="sss_build_")
        self.addCleanup(shutil.rmtree, folder, True)
        path = os.path.join(folder, "BUILD")
        self.assertEqual(sss_config.read_build(path), "", "sem arquivo: so a base")
        for content, expected in (("97d7352\n", "97d7352"), ("2610301111", "2610301111"),
                                  ("97D7352", ""), ("1; rm -rf /", ""), ("", "")):
            with open(path, "w") as f:
                f.write(content)
            self.assertEqual(sss_config.read_build(path), expected, content)

    def test_cabe_na_coluna_version(self):
        for build in ("97d7352", "2610301111"):
            version = sss_config.version_with_build(build)
            self.assertEqual(version, sss_config.SSS_VERSION_BASE + "+" + build)
            self.assertLessEqual(len(version), 20, version)
        self.assertEqual(sss_config.version_with_build(""), sss_config.SSS_VERSION_BASE)


class TestConfigCR007(unittest.TestCase):
    """CR-007 (README §4.1, §8.6, §8.9, §12.1): chaves novas, invariantes I3/I4 e segredos por papel."""

    setUp = TestConfig.setUp
    tearDown = TestConfig.tearDown
    _copy_and_edit_ini = TestConfig._copy_and_edit_ini
    _create_temp_secrets = TestConfig._create_temp_secrets
    _assert_migrated = TestConfig._assert_migrated
    _db_value = TestConfig._db_value
    _db_refusal = TestConfig._db_refusal

    def _load(self, **changes):
        return sss_config.load(self._copy_and_edit_ini(changes=changes))

    def _refusal(self, key_name, **changes):
        with self.assertRaises(sss_config.ConfigError) as ctx:
            self._load(**changes)
        self.assertEqual(ctx.exception.key, key_name, str(ctx.exception))
        return ctx.exception

    def test_padroes_das_chaves_novas(self):
        cfg = self._load()
        self.assertFalse(hasattr(cfg.agent, "exec_users"), "CR-032 (D7): sem usuario de execucao")
        self.assertEqual(cfg.agent.queue_aging_min, 60)

    def test_agent_id_purge_reservado(self):
        self._refusal("name", app={"name": "purge"})
        self._refusal("name", app={"name": "purge01"})
        self.assertEqual(self._load(app={"name": "agente_purge01"}).agent.agent_id, "agente_purge01")

    def test_faixas_novas(self):
        # CR-008, R-32: minimo de 1461 dias (cobre o 29/02).
        self.assertEqual(self._load().agent.cron_horizon_days, 1461, "CR-032: fixo")
        self.assertEqual(self._load().agent.log_dir_min_free_mb, 1024)
        # CR-040: as faixas valem no catalogo; no arquivo, a chave e recusada.
        self.assertEqual(self._db_value("log_dir_min_free_mb", "0"), 0)
        self._db_refusal("log_dir_min_free_mb", "-1")
        self._db_refusal("log_retention_days", "0")
        self._db_refusal("log_retention_days", "3651")
        self._assert_migrated("storage", "log_retention_days", storage={"log_retention_days": "90"})
        sss_config.pending_warnings()
        cfg_ign = self._load(logging={"max_log_size_bytes": "5242880"})
        self.assertFalse(hasattr(cfg_ign.logging, "max_log_size_bytes"))
        self.assertTrue(any("max_log_size_bytes ignorada" in w for w in sss_config.pending_warnings()))
        # Precedencia de log_dir (Fase 4): [logging] log_dir > [storage] log_base_dir
        cfg_st_log = self._load(storage={"log_base_dir": "/mnt/sss_shared/logs"})
        self.assertEqual(cfg_st_log.storage.log_base_dir, "/mnt/sss_shared/logs")
        self.assertEqual(cfg_st_log.logging.log_dir, "/mnt/sss_shared/logs")
        cfg_ovr_log = self._load(
            storage={"log_base_dir": "/mnt/sss_shared/logs"},
            logging={"log_dir": "/mnt/sss_local/override_logs"},
        )
        self.assertEqual(cfg_ovr_log.logging.log_dir, "/mnt/sss_local/override_logs")
        self.assertEqual(self._load(agent={"queue_aging_min": "0"}).agent.queue_aging_min, 60, "CR-032: fixo")

    def test_cr026_interpreters_ignorado_com_aviso(self):
        """CR-026 (D1): a linha antiga nao impede a subida; o aviso espera o log da aplicacao (026f)."""
        sss_config.pending_warnings()
        for key in ("interpreters", "interpretadores"):
            ini = self._copy_and_edit_ini(changes={"agent": {key: "PYTHON3=/usr/bin/python3,SH=/bin/sh"}})
            cfg = sss_config.load(ini)
            warnings = sss_config.pending_warnings()
            self.assertEqual(len(warnings), 1, warnings)
            self.assertIn("[agent] %s ignorada" % key, warnings[0])
            self.assertEqual(sss_config.pending_warnings(), [], "entregue uma vez so")
            self.assertFalse(hasattr(cfg.agent, "interpreters"))

    def _ini_text(self, text):
        # <tmp>/proc/config.ini: o secrets.cfg compartilhado fica em <tmp>/ (CR-032, D14).
        os.makedirs(os.path.join(self.tmp_dir, "proc"), exist_ok=True)
        path = os.path.join(self.tmp_dir, "proc", "config.ini")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    _ORACLE = "[oracle]\nuser = sss_app\ndsn = x:1/y\nowner = own\ntable_prefix = tbsss_\n"

    def test_cr034_nome_reservado_tambem_no_web(self):
        """CR-034 (D9): init_db, seed e purge recusados como name de qualquer processo, nao so do agente."""
        for reserved in ("init_db", "seed", "purge"):
            with self.assertRaises(sss_config.ConfigError) as ctx:
                sss_config.load(self._ini_text("[app]\nname = %s\n" % reserved + self._ORACLE +
                                               "[web]\nallowed_origins = https://x\n"))
            # CR-040 C6: o nome reservado nao comeca com agente nem web; recusado pelo papel do nome.
            self.assertEqual(ctx.exception.key, "name")

    def test_cr040_papel_pelo_nome_e_pastas_pelo_nome(self):
        """CR-040 C6 (D-C4a): o papel vem do prefixo do nome; CR-028 (D5, D6): pastas de var/<nome>/;
        D-C6a: a pasta de saida e a base dos scripts do agente vem sempre do [storage]."""
        web = sss_config.load(self._ini_text("[app]\nsss_env = PROD\nname = web0001\n" + self._ORACLE +
                                             "[web]\nallowed_origins = https://x\n"))
        var = sss_config.VAR_DIR
        shared_logs = os.path.normpath(os.path.join(sss_config.APP_DIR, "var", "logs"))
        self.assertEqual((web.app.role, web.app.name, web.logging.log_dir, web.agent.agent_id,
                          web.agent.output_dir), ("web", "web0001", shared_logs, None, None))
        self.assertEqual(web.agent.heartbeat_interval_s, 10, "o web usa os padroes do agente (fila, saude)")
        agent = sss_config.load(self._ini_text("[app]\nsss_env = PROD\nname = agente0001\n" + self._ORACLE))
        base = os.path.join(var, "agente0001")
        self.assertEqual((agent.app.role, agent.agent.agent_id, agent.agent.work_dir, agent.logging.log_dir,
                          agent.agent.script_base_dir, agent.agent.output_dir),
                         ("agent", "agente0001", os.path.join(base, "works"), shared_logs,
                          sss_config.SCRIPTS_DIR, agent.storage.output_base_dir))
        self.assertEqual(agent.secrets.secrets_file, os.path.join(self.tmp_dir, "secrets.cfg"))
        self.assertEqual([sss_config.role_of_name(n) for n in ("agente_x", "web_x")], ["agent", "web"])
        for name in ("srv01", "Agente01", "agent01"):
            with self.assertRaises(sss_config.ConfigError) as ctx:
                sss_config.role_of_name(name)
            self.assertEqual(ctx.exception.key, "name")

    def test_cr028_validacoes_por_papel(self):
        # CR-032 (D7): web e agente sobem sem usuario de execucao.
        sss_config.load(self._ini_text("[app]\nsss_env = PROD\nname = web0001\n" + self._ORACLE +
                                       "[web]\nallowed_origins = https://x\n"))
        sss_config.load(self._ini_text("[app]\nsss_env = PROD\nname = agente0001\n" + self._ORACLE))
        # CR-032 (D4): agent_id escrito e ignorado com aviso; vale o name.
        sss_config.pending_warnings()
        cfg = sss_config.load(self._ini_text("[app]\nsss_env = DEV\nname = agente0001\n" + self._ORACLE +
                                             "[agent]\nagent_id = outro\n"))
        self.assertEqual(cfg.agent.agent_id, "agente0001")
        self.assertTrue(any("[agent] agent_id ignorada" in w for w in sss_config.pending_warnings()))
        with self.assertRaises(sss_config.ConfigError):
            sss_config.load(self._ini_text("[app]\nsss_env = DEV\nname = Agente 1\n" + self._ORACLE +
                                           "[web]\nallowed_origins = https://x\n"))
        # CR-032 (D4): sem name nao ha processo.
        with self.assertRaises(sss_config.ConfigError) as ctx:
            sss_config.load(self._ini_text("[app]\nsss_env = DEV\n" + self._ORACLE +
                                           "[web]\nallowed_origins = https://x\n"))
        self.assertEqual(ctx.exception.key, "name")

    def test_cr040_agent_saiu_do_arquivo(self):
        """CR-040 C6: [agent] saiu do arquivo (no web e no agente); so as chaves ignoradas seguem com aviso."""
        base = ("[app]\nsss_env = PROD\nname = web0001\n" + self._ORACLE +
                "[web]\nallowed_origins = https://x\n[agent]\n")
        sss_config.pending_warnings()
        web = sss_config.load(self._ini_text(base + "queue_aging_min = 15\n"))
        self.assertEqual((web.app.role, web.agent.queue_aging_min, web.agent.misfire_policy),
                         ("web", 60, "RUN_ONCE"), "CR-032: fixo com aviso; CR-040: padrao do catalogo")
        self.assertTrue(any("[agent] queue_aging_min ignorada" in w for w in sss_config.pending_warnings()))
        self._assert_migrated("agent", "misfire_policy", path=self._ini_text(base + "misfire_policy = SKIP\n"))
        agent = "[app]\nname = agente0001\n" + self._ORACLE + "[agent]\n"
        for key, target in (("output_dir", "output_base_dir"), ("script_base_dir", "script_base_dir")):
            with self.assertRaises(sss_config.ConfigError) as ctx:
                sss_config.load(self._ini_text(agent + "%s = /tmp/x\n" % key))
            self.assertEqual(ctx.exception.key, key)
            self.assertIn("use [storage] %s" % target, str(ctx.exception))
        self._assert_migrated("agent", "max_parallel_jobs",
                              path=self._ini_text(agent + "max_parallel_jobs = 4\n"))

    def test_cr028_name_igual_a_pasta(self):
        """Revisao do CR-028 (A2): em instance/<pasta>/, o name diferente da pasta e recusado."""
        # Raiz temporaria: nao depende do instance/common.ini real nem cria pasta no instance/ do repositorio.
        patcher = mock.patch.object(sss_config, "APP_DIR", self.tmp_dir)
        patcher.start()
        self.addCleanup(patcher.stop)
        folder = os.path.join(self.tmp_dir, "instance", "agente_a2")
        os.makedirs(folder)
        text = "[app]\nsss_env = DEV\nname = %s\n" + self._ORACLE
        path = os.path.join(folder, "config.ini")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text % "agente0001")
        with self.assertRaises(sss_config.ConfigError) as ctx:
            sss_config.load(path)
        self.assertEqual(ctx.exception.key, "name")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text % "agente_a2")
        self.assertEqual(sss_config.load(path).agent.agent_id, "agente_a2")

    def test_cr028_env_label(self):
        """CR-028 (D12), CR-032 (D11): a tela e a linha de subida mostram o nome da pasta <TIPO> acima da raiz."""
        for tipo, shown in (("PROD", "PROD"), ("dev", "DEV"), ("OUTRA", "OUTRA"), ("", "?")):
            self.assertEqual(sss_config.env_label(tipo), shown, tipo)
        limpo = {k: v for k, v in os.environ.items() if k not in ("SSS_ENV", "SSS_INSTALL_TYPE")}
        with mock.patch.dict(os.environ, limpo, clear=True):
            self.assertEqual(sss_config.env_label(), sss_config.INSTALL_TYPE)
        self.assertTrue(sss_config.has_dev_dir(), "o repositorio tem a pasta dev/")
        self.assertEqual(sss_config.INSTALL_TYPE,
                         os.path.basename(os.path.dirname(sss_config.APP_DIR)).upper())

    def test_env_label_mesma_regra_do_prefixo(self):
        """A faixa da tela segue install_env() (SSS_ENV, senao SSS_INSTALL_TYPE, senao a pasta), como o prefixo."""
        limpo = {k: v for k, v in os.environ.items() if k not in ("SSS_ENV", "SSS_INSTALL_TYPE")}
        casos = (({}, sss_config.INSTALL_TYPE or "?", None),
                 ({"SSS_ENV": "PROD"}, "PROD", "tbsprd_"),
                 ({"SSS_INSTALL_TYPE": "PROD"}, "PROD", "tbsprd_"),
                 ({"SSS_ENV": "prod", "SSS_INSTALL_TYPE": "DEV"}, "PROD", "tbsprd_"),
                 ({"SSS_ENV": "DEV", "SSS_INSTALL_TYPE": "PROD"}, "DEV", "tbsdev_"))
        for extra, label, prefix in casos:
            env = dict(limpo)
            env.update(extra)
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertEqual(sss_config.env_label(), label, extra)
                if prefix is not None:
                    self.assertEqual(sss_config.table_prefix(), prefix, extra)
                self.assertEqual(sss_config.env_label(), sss_config.install_env().upper() or "?", extra)

    def test_cr032_sem_usuario_de_execucao(self):
        """CR-032 (D7): exec_users, exec_work_dir e helper_path ficam so com aviso; a subida segue."""
        agent_ini = ("[app]\nsss_env = PROD\nname = agente0001\n" + self._ORACLE + "[agent]\n")
        sss_config.pending_warnings()
        cfg = sss_config.load(self._ini_text(agent_ini + "exec_users = A=sssprd\nexec_work_dir = /srv/exec\n"
                                             "helper_path = /opt/sss/bin/sss-helper\nusuarios_execucao = A=x\n"))
        for key in ("exec_users", "exec_work_dir", "helper_path"):
            self.assertFalse(hasattr(cfg.agent, key), key)
        warnings = "\n".join(sss_config.pending_warnings())
        for key in ("exec_users", "exec_work_dir", "helper_path", "usuarios_execucao"):
            self.assertIn("[agent] %s ignorada: sem usuario de execucao" % key, warnings)

    def test_cr028_caminho_pelo_nome_e_exemplos(self):
        self.assertEqual(sss_config.config_path(None, "agente0001"),
                         os.path.join(sss_config.APP_DIR, "instance", "agente0001", "config.ini"))
        self.assertEqual(sss_config.config_path("/x.ini", "agente0001"), "/x.ini")
        # CR-029 (D1, opcao A): sem --name nem --config, erro com a lista dos processos de instance/.
        with self.assertRaises(sss_config.ConfigError) as ctx:
            sss_config.config_path(None, None)
        self.assertIn("Informe o processo", str(ctx.exception))
        with mock.patch.object(sss_config, "APP_DIR", self.tmp_dir):
            os.makedirs(os.path.join(self.tmp_dir, "instance", "web0001"))
            os.makedirs(os.path.join(self.tmp_dir, "instance", "exemplos", "agente0001"))
            open(os.path.join(self.tmp_dir, "instance", "web0001", "config.ini"), "w").close()
            open(os.path.join(self.tmp_dir, "instance", "exemplos", "agente0001", "config.ini"), "w").close()
            self.assertEqual(sss_config.processes(), ["web0001"], "sem os modelos de exemplos/")
        sss_config.reset_config_cache()
        self.addCleanup(sss_config.reset_config_cache)
        with self.assertRaises(sss_config.ConfigError):
            sss_config.get_config()
        cfg = sss_config.load(self.example_ini)
        self.assertEqual(cfg.app.config_path, self.example_ini, "caminho repassado a sondagem do driver")
        for bad in ("Agente", "a/b", "../x", ""):
            if bad:
                with self.assertRaises(sss_config.ConfigError):
                    sss_config.config_path(None, bad)
        # CR-032 (D18): os modelos de processo nao tem [oracle]; ele vem do common.ini.example.
        common = os.path.join(self.tmp_dir, "common.ini")
        shutil.copyfile(os.path.join(self.app_dir, "instance", "exemplos", "common.ini.example"), common)
        for name, role in (("web0001", "web"), ("agente0001", "agent")):
            example = os.path.join(self.app_dir, "instance", "exemplos", name, "config.ini.example")
            with open(example, encoding="utf-8") as handle:
                text = handle.read()
            self.assertNotIn("\n[oracle]", text, example)
            cfg = sss_config.load(self._ini_text(text))
            self.assertEqual((cfg.app.role, cfg.app.name, cfg.app.common_path), (role, name, common), example)

    def test_cr032_common_ini(self):
        """CR-032 (D18): o [oracle] e os caminhos do [storage] do instance/common.ini valem para web e agente; o
        processo sobrepoe chave a chave; o common.ini so aceita [oracle] e [storage]; sem ele, o [oracle] inteiro
        no config do processo. CR-040 C6: chave migrada no common.ini recusa a subida citando o common.ini."""
        common = os.path.join(self.tmp_dir, "common.ini")
        agent = "[app]\nname = agente0001\n"
        web = "[app]\nname = web0001\n[web]\nallowed_origins = http://x\n"
        with self.assertRaises(sss_config.ConfigError) as ctx:
            sss_config.load(self._ini_text(agent))
        self.assertEqual(ctx.exception.section, "oracle", "sem common.ini nem [oracle]")
        with open(common, "w", encoding="utf-8") as f:
            f.write("[oracle]\nuser = conta_unica\ndsn = banco:1521/svc\nowner = own\n"
                    "[storage]\nshared_base_dir = var/compartilhado\n")
        for text, role in ((agent, "agent"), (web, "web")):
            cfg = sss_config.load(self._ini_text(text))
            self.assertEqual((cfg.app.role, cfg.oracle.user, cfg.oracle.dsn, cfg.app.common_path),
                             (role, "conta_unica", "banco:1521/svc", common))
            self.assertEqual(cfg.storage.shared_base_dir,
                             os.path.normpath(os.path.join(sss_config.APP_DIR, "var", "compartilhado")))
        cfg = sss_config.load(self._ini_text(
            agent + "[oracle]\nuser = outra_conta\n[storage]\nshared_base_dir = /srv/sss/shared\n"))
        self.assertEqual((cfg.oracle.user, cfg.oracle.dsn, cfg.storage.shared_base_dir),
                         ("outra_conta", "banco:1521/svc", "/srv/sss/shared"), "chave do processo vence")
        with open(common, "a", encoding="utf-8") as f:
            f.write("upload_max_size_mb = 2048\n")
        with self.assertRaises(sss_config.ConfigError) as ctx:
            sss_config.load(self._ini_text(agent))
        self.assertEqual((ctx.exception.section, ctx.exception.key), ("storage", "upload_max_size_mb"))
        self.assertIn("no common.ini", str(ctx.exception))
        self.assertIn("Configuracoes", str(ctx.exception))
        sss_config.pending_warnings()
        with open(common, "w", encoding="utf-8") as f:
            f.write("[oracle]\nuser = conta_unica\ndsn = banco:1521/svc\nowner = own\npool_min = 2\n")
        sss_config.load(self._ini_text(agent))
        self.assertTrue(any(w.startswith("common.ini: chave [oracle] pool_min ignorada")
                            for w in sss_config.pending_warnings()), "aviso cita o common.ini")
        with open(common, "a", encoding="utf-8") as f:
            f.write("chave_estranha = 1\n")
        with self.assertRaises(sss_config.ConfigError) as ctx:
            sss_config.load(self._ini_text(agent))
        self.assertEqual(ctx.exception.key, "chave_estranha")
        self.assertIn("common.ini", str(ctx.exception))
        with open(common, "w", encoding="utf-8") as f:
            f.write("[web]\nallowed_origins = http://y\n")
        with self.assertRaises(sss_config.ConfigError) as ctx:
            sss_config.load(self._ini_text(agent))
        self.assertIn("common.ini so aceita [oracle], [storage]", str(ctx.exception))
        os.remove(common)
        self.assertIsNone(sss_config.load(self._ini_text(agent + self._ORACLE)).app.common_path)

    def test_cr026_readme_tabela_igual_ao_schema(self):
        """CR-026: a tabela do README §12.1 lista toda chave do SCHEMA, com a obrigatoriedade e o padrao do codigo."""
        with open(os.path.join(self.app_dir, "README.md"), "r", encoding="utf-8") as f:
            text = f.read()
        section = text[text.index("### 12.1 `instance/<nome>/config.ini`"):text.index("### 12.2 Launchers")]
        rows = {}
        for line in section.splitlines():
            m = re.match(r"^\| `\[(\w+)\]` \| (.+?) \| (sim|não|fora de DEV) \| (.+?) \| .+ \|$", line)
            if not m:
                continue
            keys = re.findall(r"`(\w+)`", m.group(2).split(" (")[0])
            defaults = [d.strip().strip("`") for d in m.group(4).split(",")] if len(keys) > 1 else [m.group(4)]
            for i, key in enumerate(keys):
                rows[(m.group(1), key)] = (m.group(3), defaults[i] if i < len(defaults) else None)
        expected = set((sec, k) for sec, fields in sss_config.SCHEMA.items() for k in fields)
        self.assertEqual(set(rows), expected)
        for (sec, key), (required, default) in rows.items():
            cdef = sss_config.SCHEMA[sec][key]
            self.assertEqual(required == "sim", cdef.required, (sec, key))
            if cdef.default not in (None, ()) and key != "secrets_file":
                self.assertEqual(default.strip("`"), str(cdef.default), (sec, key))

    def test_cr026_config_minimo_com_padroes(self):
        """CR-026 (D8, D9): sem os ajustes finos nem [secrets], valem os padroes do config.ini.example."""
        optional = [(sec, k) for sec, fields in sss_config.SCHEMA.items() for k, cdef in fields.items()
                    if not cdef.required]
        ini = self._copy_and_edit_ini(keys_to_remove=optional)
        with open(ini, "r", encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn("call_timeout_ms", text)
        cfg = sss_config.load(ini)
        self.assertEqual(cfg.secrets.secrets_file, os.path.join(self.tmp_dir, "secrets.cfg"))
        expected = {("oracle", "call_timeout_ms"): 30000, ("oracle", "pool_min"): 1, ("oracle", "pool_max"): 4,
                    ("agent", "schedule_batch_size"): 50, ("agent", "orchestrator_interval_s"): 10,
                    ("agent", "cancel_poll_interval_s"): 2, ("agent", "heartbeat_interval_s"): 10,
                    ("agent", "fence_timeout_s"): 90, ("agent", "node_offline_timeout_s"): 180,
                    ("agent", "kill_grace_s"): 5, ("agent", "script_timeout_s"): 604800,
                    ("agent", "shutdown_mode"): "TERMINATE", ("agent", "shutdown_grace_s"): 30,
                    ("agent", "misfire_policy"): "RUN_ONCE", ("agent", "misfire_tolerance_s"): 300,
                    ("agent", "cron_horizon_days"): 1461, ("agent", "child_locale"): "C.UTF-8",
                    ("agent", "python_isolated"): False, ("agent", "child_umask"): "0027",
                    ("agent", "extra_path"): None,
                    ("agent", "upload_dirs_max_backups"): 100,
                    ("agent", "upload_dirs_sync_interval_seconds"): 30,
                    ("logging", "level"): "INFO", ("logging", "app_log_max_bytes"): 10485760,
                    ("logging", "log_dir"): os.path.normpath(os.path.join(sss_config.APP_DIR, "var", "logs")),
                    ("logging", "max_local_log_size_bytes"): 52428800,
                    ("web", "session_idle_timeout_s"): 1800, ("web", "login_max_attempts"): 5,
                    ("web", "login_lockout_s"): 900, ("web", "log_poll_interval_s"): 3,
                    ("storage", "work_dir_retention_days"): 365,
                    ("storage", "shared_base_dir"): os.path.normpath(os.path.join(sss_config.APP_DIR, "var", "shared")),
                    ("storage", "upload_max_size_mb"): 15360,
                    ("storage", "output_base_dir"): os.path.normpath(os.path.join(sss_config.APP_DIR, "var", "outputs")),
                    ("storage", "output_retention_days"): 730,
                    ("storage", "log_base_dir"): os.path.normpath(os.path.join(sss_config.APP_DIR, "var", "logs")),
                    ("storage", "log_retention_days"): 730,
                    ("storage", "script_base_dir"): os.path.normpath(sss_config.SCRIPTS_DIR),
                    ("storage", "script_upload_max_size_mb"): 1024,
                    ("storage", "input_base_dir"): os.path.normpath(
                        os.path.join(sss_config.APP_DIR, "var", "inputs")
                    )}
        for (sec, key), value in expected.items():
            self.assertEqual(getattr(getattr(cfg, sec), key), value, key)
        # Os obrigatorios: name, oracle (user, dsn, owner; prefixo e fixo por ambiente),
        # e allowed_origins (CR-032, D4: agent_id, work_dir e log_dir saem do name; CR-040: o papel tambem).
        required = sorted((sec, k) for sec, fields in sss_config.SCHEMA.items() for k, cdef in fields.items()
                          if cdef.required)
        self.assertEqual(required, sorted([
            ("app", "name"), ("oracle", "user"), ("oracle", "dsn"), ("oracle", "owner"),
            ("web", "allowed_origins")]))

    def test_pasta_de_saida(self):
        # D-C6a (CR-040): sem "vazio desliga"; o agente sempre usa [storage] output_base_dir e script_base_dir.
        cfg = self._load()
        self.assertEqual(cfg.agent.output_dir, cfg.storage.output_base_dir)
        self.assertEqual(cfg.agent.script_base_dir, cfg.storage.script_base_dir)
        self.assertFalse(hasattr(cfg.agent, "output_max_bytes"))
        self.assertFalse(hasattr(cfg.agent, "output_max_files"))
        self.assertEqual(cfg.storage.output_retention_days, 730)
        self.assertEqual(
            cfg.storage.output_base_dir,
            os.path.normpath(os.path.join(sss_config.APP_DIR, "var", "outputs")),
        )
        cfg_st_out = self._load(storage={"output_base_dir": "/mnt/sss_shared/saidas"})
        self.assertEqual(cfg_st_out.storage.output_base_dir, "/mnt/sss_shared/saidas")
        self.assertEqual(cfg_st_out.agent.output_dir, "/mnt/sss_shared/saidas")
        self._db_refusal("output_retention_days", "0")
        self._db_refusal("output_retention_days", "3651")
        self._assert_migrated("storage", "output_retention_days", storage={"output_retention_days": "180"})
        for value in (os.path.join(cfg.agent.work_dir, "output"), os.path.join(cfg.logging.log_dir, "output"),
                      os.path.dirname(cfg.logging.log_dir)):
            self._refusal("output_base_dir", storage={"output_base_dir": value})
        # Fase 2: input_dir, script_work_dir, input_upload_max_bytes e files_upload_max_bytes sao ignoradas com aviso.
        for sec, key, val in (("agent", "input_dir", "/tmp/in"), ("agent", "script_work_dir", "/tmp/sw"),
                              ("web", "input_upload_max_bytes", "1048576"),
                              ("web", "files_upload_max_bytes", "1048576")):
            sss_config.pending_warnings()
            cfg_ign = self._load(**{sec: {key: val}})
            self.assertFalse(hasattr(getattr(cfg_ign, sec), key), key)
            self.assertTrue(any(key in m for m in sss_config.pending_warnings()), key)
        # Ajustes do agente e limites de upload: validados no catalogo (CR-040).
        for value in ("0999", "0000", "0020"):
            self._db_refusal("child_umask", value)
        self._db_refusal("extra_path", "relativo/bin")
        self.assertEqual(self._db_value("extra_path", "/opt/oracle/bin:/opt/sparta/bin/"),
                         ("/opt/oracle/bin", "/opt/sparta/bin"))
        self.assertTrue(self._db_value("python_isolated", "true"))
        for key in ("upload_dirs_max_backups", "upload_dirs_sync_interval_seconds"):
            for value in ("0", "-1", "abc", "1.5"):
                self._db_refusal(key, value)
        for key in ("work_dir_retention_days", "upload_max_size_mb", "script_upload_max_size_mb"):
            self._db_refusal(key, "0")
            self._assert_migrated("storage", key, storage={key: "30"})
        ok_st = self._load(storage={"shared_base_dir": "var/uploads",
                                    "script_base_dir": "/opt/sss_teste/scripts_comuns",
                                    "input_base_dir": "var/entradas"})
        self.assertEqual(sss_config.upload_max_size_bytes(ok_st), 15360 * 1024 * 1024)
        self.assertEqual(sss_config.script_upload_max_size_bytes(ok_st), 1024 * 1024 * 1024)
        self.assertEqual(sss_config.web_script_base_dir(ok_st), "/opt/sss_teste/scripts_comuns")
        self.assertEqual(ok_st.agent.script_base_dir, "/opt/sss_teste/scripts_comuns")
        self.assertEqual(
            sss_config.web_input_base_dir(ok_st),
            os.path.normpath(os.path.join(sss_config.APP_DIR, "var", "entradas")),
        )
        self.assertEqual(
            sss_config.resolve_input_base_dir("var/entradas"),
            os.path.normpath(os.path.join(sss_config.APP_DIR, "var", "entradas")),
        )
        for bad_in in ("/etc/sss_in", os.path.join(cfg.agent.work_dir, "in"),
                       os.path.join(cfg.logging.log_dir, "in"),
                       os.path.join(cfg.storage.output_base_dir, "in"),
                       os.path.join(sss_config.SCRIPTS_DIR, "in"),
                       os.path.join(path_guard.APP_DIR, "src", "in")):
            self._refusal("input_base_dir", storage={"input_base_dir": bad_in})
        self.assertEqual(
            sss_config.resolve_script_base_dir("scripts_ambiente"),
            os.path.normpath(os.path.join(sss_config.APP_DIR, "scripts_ambiente")),
        )
        self.assertEqual(ok_st.storage.shared_base_dir,
                         os.path.normpath(os.path.join(sss_config.APP_DIR, "var", "uploads")))
        self.assertEqual(sss_config.resolve_shared_base_dir("var/uploads"),
                         os.path.normpath(os.path.join(sss_config.APP_DIR, "var", "uploads")))
        # CR-023 (README §8.5): a pasta pode nao existir (so aviso na subida); normalizada na carga.
        ok = self._load(storage={"script_base_dir": "/opt/sss_teste/base_inexistente"})
        self.assertEqual(ok.agent.script_base_dir, "/opt/sss_teste/base_inexistente")
        app_dev = os.path.join(path_guard.APP_DIR, "dev", "scripts")
        self.assertEqual(self._load(storage={"script_base_dir": app_dev}).agent.script_base_dir, app_dev)
        self.assertEqual(self._load(storage={"script_base_dir": "/opt//sss_teste/"}).agent.script_base_dir,
                         "/opt/sss_teste")
        for value in ("/etc/sss", os.path.join(cfg.agent.work_dir, "s"), os.path.join(cfg.logging.log_dir, "s"),
                      os.path.join(path_guard.APP_DIR, "src")):
            self._refusal("script_base_dir", storage={"script_base_dir": value})
        # CR-021e (D5): servidor web proprio.
        web_cfg = self._load().web
        self.assertEqual((web_cfg.max_threads, web_cfg.socket_timeout_s), (16, 30), "CR-032: fixos")
        # Fase 3: limites antigos de empacotamento sao ignorados com aviso e sem atributos no AgentConfig.
        for key in ("output_max_bytes", "output_max_files", "saida_max_bytes", "saida_max_arquivos"):
            sss_config.pending_warnings()
            cfg_key = self._load(agent={key: "5"})
            self.assertFalse(hasattr(cfg_key.agent, "output_max_bytes"), key)
            self.assertTrue(any(key in m and "Fase 3" in m for m in sss_config.pending_warnings()), key)

    def test_invariantes_i3_e_i4(self):
        # CR-032 (D3): com heartbeat 10, fence 90, offline 180 e kill 5 fixos, I3 limita o call_timeout_ms a 40 s.
        self._refusal("call_timeout_ms", oracle={"call_timeout_ms": "41000"})
        self.assertEqual(self._load(oracle={"call_timeout_ms": "40000"}).oracle.call_timeout_ms, 40000)
        self.assertEqual(sss_config.call_timeout_s(30001), 31)
        self._load()  # o exemplo atende I3 = 70 <= 90 e I4 = 127 <= 180

    def test_params_csv_opcoes_e_limites(self):
        cfg = self._load()
        self.assertEqual(cfg.agent.params_sync_interval_seconds, 30)
        self.assertEqual(cfg.agent.params_max_backups, 100)
        for key in ("params_sync_interval_seconds", "params_max_backups"):
            for value in ("0", "-1", "abc"):
                self._db_refusal(key, value)
            self.assertEqual(self._db_value(key, "1"), 1)
            self._assert_migrated("agent", key, agent={key: "1"})

    def test_cr030_sem_purge_nem_retencao(self):
        """CR-030: [retention], as retencoes de [logging] e [purge] dos segredos sao ignoradas com aviso."""
        sss_config.pending_warnings()
        cfg = self._load(retention={"purge_user": "sss_purge", "ticket_retention_days": "0"},
                         logging={"app_log_retention_days": "0", "output_retention_days": "x"},
                         oracle={"user": "sss_web"})
        self.assertFalse(hasattr(cfg, "retention"))
        warnings = "\n".join(sss_config.pending_warnings())
        for key in ("[retention] purge_user", "[retention] ticket_retention_days", "[logging] app_log_retention_days",
                    "[logging] output_retention_days"):
            self.assertIn(key, warnings)
        with self.assertLogs("sss_config", level="WARNING") as logs:
            seg = sss_config.load_secrets(self._secrets([("oracle", {"password": "senha-agt-123"}),
                                                          ("purge", {"password": "senha-prg-123"})]),
                                          data_backend="ORACLE", role="agent")
        self.assertIn("secao [purge] ignorada", "\n".join(logs.output))
        self.assertNotIn("senha-prg-123", self.masked)
        self.assertFalse(hasattr(seg, "purge_password"))

    def test_cr032_conta_igual_ao_owner_e_sss_env_ignorado(self):
        """CR-032 (D11): a conta igual ao owner e aceita; o sss_env antigo so gera aviso e nao muda nada."""
        sss_config.pending_warnings()
        for env in ("DEV", "HML", "PROD"):
            cfg = self._load(app={"sss_env": env}, oracle={"user": "OPENRISOW"})
            self.assertEqual(cfg.oracle.user, "OPENRISOW")
            self.assertFalse(hasattr(cfg.app, "sss_env"))
        self.assertTrue(any("[app] sss_env ignorada" in w for w in sss_config.pending_warnings()))

    def test_cr008_sessao_max_horas(self):
        self.assertEqual(self._load().web.session_max_hours, 12)
        self.assertEqual(self._db_value("session_max_hours", "168"), 168)
        for value in ("0", "169", "x"):
            self._db_refusal("session_max_hours", value)
        self._assert_migrated("web", "session_max_hours", web={"session_max_hours": "12"})

    def test_env_passthrough_lista_de_bloqueio_e_chaves_fixas(self):
        for var in ("BASH_FUNC_x%%", "LD_DEBUG", "MALLOC_ARENA_MAX", "GLIBC_TUNABLES", "PS4", "PATH", "LC_ALL",
                    "SSS_TICKET_ID", "SSS_CONTEXT_FILE", "SSS_PARAM_TOKEN", "PYTHONIOENCODING",
                    "PADRAO_VALOR_RUN_CONEXAO_BD", "lang"):
            self._db_refusal("env_passthrough", "ORACLE_HOME," + var)
        value = self._db_value("env_passthrough", "ORACLE_HOME,LD_LIBRARY_PATH,NLS_LANG,TNS_ADMIN")
        self.assertIn("LD_LIBRARY_PATH", value)

    def test_etapa2_environments_recusada_apontando_a_tela(self):
        # Etapa 2 (D6): a lista de ambientes saiu do config; a linha antiga recusa a subida (codigo 11).
        for key in ("environments", "ambientes_atendidos"):
            with self.subTest(key=key):
                exc = self._refusal(key, agent={key: "PRODUCAO"})
                self.assertEqual(exc.section, "agent")
                self.assertIn("Agentes por Ambiente", str(exc))
                self.assertIn("apague a linha", str(exc))

    def test_cr040_web_no_config_do_agente_recusada(self):
        # CR-040 C6: o nome agente* e o agente; um [web] no arquivo dele e recusado.
        with self.assertRaises(sss_config.ConfigError) as ctx:
            sss_config.load(self._copy_and_edit_ini(changes={"web": {"allowed_origins": "http://x"},
                                                             "app": {"name": "agente0001"}}))
        self.assertEqual(ctx.exception.section, "web")
        self.assertFalse(hasattr(sss_config, "_AGENT_ONLY_REQUIRED"))

    def _secrets(self, sections):
        path = os.path.join(self.tmp_dir, "secrets_papel.cfg")
        with open(path, "w", encoding="utf-8") as f:
            for name, keys in sections:
                f.write("[%s]\n" % name)
                for k, v in keys.items():
                    f.write("%s = %s\n" % (k, v))
        os.chmod(path, 0o600)
        return path

    def test_cr016b_secao_ambiente_antiga_recusada(self):
        old = [("oracle", {"password": "senha-agt-123"}), ("ambiente:PRODUCAO", {"user": "app", "password": "s-123"})]
        with self.assertRaises(sss_config.ConfigError) as ctx:
            sss_config.load_secrets(self._secrets(old), data_backend="ORACLE", role="agent")
        self.assertIn("[ambiente:PRODUCAO] passou a se chamar [environment:PRODUCAO]", str(ctx.exception))
        self.assertNotIn("s-123", str(ctx.exception))

    def test_segredos_por_papel(self):
        web = [("oracle", {"password": "senha-web-123"}), ("web", {"cookie_key": "chave-cookie-123"})]
        agent = [("oracle", {"password": "senha-agt-123"}),
                  ("environment:PRODUCAO", {"user": "app", "password": "senha-amb-123"})]
        seg = sss_config.load_secrets(self._secrets(agent), data_backend="ORACLE", role="agent")
        self.assertIsNone(seg.cookie_key)
        self.assertIn("senha-amb-123", self.masked)
        self.assertNotIn("senha-amb-123", repr(seg))
        # CR-032 (D14): um secrets.cfg por servidor; a secao dos outros processos e ignorada sem aviso.
        shared = self._secrets(agent + [("web", {"cookie_key": "x" * 20})])
        self.assertIsNone(sss_config.load_secrets(shared, data_backend="ORACLE",
                                                  role="agent").cookie_key)
        seg_web = sss_config.load_secrets(self._secrets(web + agent[1:]), data_backend="ORACLE")
        self.assertEqual((seg_web.cookie_key, seg_web.environments), ("chave-cookie-123", {}))
        with self.assertRaises(sss_config.ConfigError):
            sss_config.load_secrets(self._secrets(web), role="agente_x")

        # CR-032 (D8): sem papel monitor.
        with self.assertRaises(sss_config.ConfigError):
            sss_config.load_secrets(self._secrets(web), role="monitor")

    def test_segredos_legados_podem_ser_parciais_ate_a_validacao_no_banco(self):
        """O agente valida credenciais efetivas depois de consultar os ambientes no Oracle."""
        cfg = self._load()
        only_prod = [("oracle", {"password": "senha-agt-123"}),
                   ("environment:PRODUCAO", {"user": "app", "password": "senha-amb-123"})]
        loaded = sss_config.load_secrets(self._secrets(only_prod), cfg=cfg, role="agent")
        self.assertEqual(loaded.get_environment("PRODUCAO").user, "app")
        self.assertIsNone(loaded.get_environment("HOMOLOGACAO"))

    def test_secao_legada_incompleta_e_ignorada_sem_vazar_senha_no_masking(self):
        path = self._secrets([
            ("oracle", {"password": "senha-oracle-123"}),
            ("environment:PRODUCAO", {"password": "senha-legada-parcial-123"}),
        ])
        with self.assertLogs(sss_config._log, "WARNING") as logs:
            loaded = sss_config.load_secrets(path, role="agent")
        self.assertIsNone(loaded.get_environment("PRODUCAO"))
        self.assertIn("PRODUCAO", logs.output[0])
        self.assertNotIn("senha-legada-parcial-123", logs.output[0])
        self.assertIn("senha-legada-parcial-123", self.masked)

    def test_codificacao_utf8_obrigatoria(self):
        with mock.patch.object(sss_config.sys, "getfilesystemencoding", return_value="ascii"):
            with self.assertRaises(sss_config.ConfigError) as ctx:
                sss_config.check_encoding()
        self.assertIn("UTF-8", str(ctx.exception))
        for code in ("utf-8", "UTF8"):
            with mock.patch.object(sss_config.sys, "getfilesystemencoding", return_value=code):
                sss_config.check_encoding()
