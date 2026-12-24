# -*- coding: utf-8 -*-
"""Configurações do banco no nó web (CR-040, fase C5): sss.services.settings_reload_service.

Cobre a decisão D-C5a (banco fora na subida: padrões do sistema e leitura quando o banco voltar),
a recusa da subida com valor inválido (código 11 no run_web), o cache de 30 segundos da releitura,
o último valor válido mantido na releitura e os serviços do web que guardam valores (tentativas e
bloqueio do login, política de execução perdida da Agenda e, desde a C7, limites de envio do Upload
e dos Arquivos de Scripts) seguindo a configuração em vigor.
"""
from tests.support import _testenv  # noqa: F401

import os
import unittest
from unittest import mock

from sss.cli import run_web
from sss.config import app_context, settings_runtime, sss_config
from sss.persistence.repo_errors import RepoUnavailable
from sss.services import auth_service, schedules_service, script_files_service
from sss.services import script_inputs_service, upload_explorer_service
from sss.services import settings_reload_service as reload_service

APP_DIR = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
WEB_INI = os.path.join(APP_DIR, "tests", "support", "web0001", "config.ini.example")


def _row(scope, key, value):
    return {"scope": scope, "setting_key": key, "setting_value": value}


class _Log(object):
    def __init__(self):
        self.warnings = []
        self.infos = []

    def warning(self, msg, *args, **kwargs):
        self.warnings.append(msg % args)

    def info(self, msg, *args, **kwargs):
        self.infos.append(msg % args)


class _Repo(object):
    """RepoSettings falso: linhas por escopo, falha opcional e contagem de leituras."""

    def __init__(self):
        self.rows = []
        self.error = None
        self.reads = 0
        self.scopes = None

    def list(self, scopes):
        self.reads += 1
        self.scopes = list(scopes)
        if self.error is not None:
            raise self.error
        return list(self.rows)


class _Clock(object):
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class _Base(unittest.TestCase):

    def setUp(self):
        previous = app_context.get_config()
        self.addCleanup(app_context.set_config, previous)
        self.file_cfg = sss_config.load(WEB_INI)
        app_context.set_config(self.file_cfg)
        patcher = mock.patch.object(reload_service.sss_logging, "apply_settings")
        self.apply_settings = patcher.start()
        self.addCleanup(patcher.stop)
        self.repo = _Repo()
        self.log = _Log()
        self.clock = _Clock()
        self.reloader = reload_service.SettingsReloader(self.repo, self.log, "web0001",
                                                        clock=self.clock)


class TestBoot(_Base):

    def test_sem_cadastro_vale_o_padrao_e_le_global_e_o_no(self):
        cfg = self.reloader.boot()
        self.assertEqual(self.repo.scopes, ["GLOBAL", "web0001"])
        self.assertEqual(cfg.web.login_max_attempts, 5)
        self.assertIs(app_context.require_config(), cfg)
        self.apply_settings.assert_called_once_with("sss_web", cfg)
        self.assertTrue(any("0 valor(es)" in m for m in self.log.infos))

    def test_valor_do_banco_entra_em_vigor(self):
        self.repo.rows = [_row("GLOBAL", "login_max_attempts", "3"),
                          _row("web0001", "trusted_proxies", "10.0.0.1"),
                          _row("web0002", "trusted_proxies", "10.9.9.9")]
        cfg = self.reloader.boot()
        self.assertEqual((cfg.web.login_max_attempts, cfg.web.trusted_proxies),
                         (3, ("10.0.0.1",)))

    def test_valor_invalido_recusa_a_subida(self):
        self.repo.rows = [_row("GLOBAL", "login_max_attempts", "zero")]
        with self.assertRaises(settings_runtime.SettingsInvalid):
            self.reloader.boot()
        self.assertIs(app_context.require_config(), self.file_cfg, "nada instalado")

    def test_banco_fora_sobe_com_padroes_e_le_quando_voltar(self):
        """D-C5a: WARN na subida, padrões em vigor e leitura na primeira requisição seguinte."""
        self.repo.error = RepoUnavailable("fora")
        cfg = self.reloader.boot()
        self.assertEqual(cfg.web.login_max_attempts, 5)
        self.assertTrue(any("indisponiveis na subida" in m for m in self.log.warnings))
        self.repo.error = None
        self.repo.rows = [_row("GLOBAL", "login_max_attempts", "4")]
        self.assertTrue(self.reloader.refresh_if_due(), "sem esperar o cache")
        self.assertEqual(app_context.require_config().web.login_max_attempts, 4)
        self.assertTrue(any("voltou" in m for m in self.log.infos))


class TestRefresh(_Base):

    def setUp(self):
        super().setUp()
        self.reloader.boot()
        self.reads = self.repo.reads

    def test_cache_de_30_segundos(self):
        self.repo.rows = [_row("GLOBAL", "login_lockout_s", "120")]
        self.clock.now += reload_service.CACHE_S - 1
        self.assertFalse(self.reloader.refresh_if_due())
        self.assertEqual(self.repo.reads, self.reads)
        self.clock.now += 1
        self.assertTrue(self.reloader.refresh_if_due())
        self.assertEqual(app_context.require_config().web.login_lockout_s, 120)
        self.assertIn("configuracao em vigor: login_lockout_s: 900 -> 120", self.log.infos)
        self.assertFalse(self.reloader.refresh_if_due(), "novo prazo de 30 s")

    def test_sem_mudanca_nao_reinstala(self):
        installed = app_context.require_config()
        self.clock.now += reload_service.CACHE_S
        self.assertTrue(self.reloader.refresh_if_due())
        self.assertIs(app_context.require_config(), installed)

    def test_invalido_mantem_o_ultimo_valido(self):
        self.repo.rows = [_row("GLOBAL", "login_max_attempts", "7")]
        self.clock.now += reload_service.CACHE_S
        self.reloader.refresh_if_due()
        self.repo.rows = [_row("GLOBAL", "login_max_attempts", "-1")]
        for _ in range(2):
            self.clock.now += reload_service.CACHE_S
            self.reloader.refresh_if_due()
        self.assertEqual(app_context.require_config().web.login_max_attempts, 7)
        self.assertEqual(len([m for m in self.log.warnings if "login_max_attempts" in m]), 1)

    def test_banco_fora_mantem_valores_e_avisa_uma_vez(self):
        self.repo.rows = [_row("GLOBAL", "login_max_attempts", "6")]
        self.clock.now += reload_service.CACHE_S
        self.reloader.refresh_if_due()
        self.repo.error = RepoUnavailable("fora")
        for _ in range(3):
            self.clock.now += reload_service.CACHE_S
            self.assertFalse(self.reloader.refresh_if_due())
        self.assertEqual(app_context.require_config().web.login_max_attempts, 6)
        self.assertEqual(len([m for m in self.log.warnings if "falhou" in m]), 1)

    def test_outra_thread_relendo_nao_espera(self):
        self.clock.now += reload_service.CACHE_S
        self.reloader._lock.acquire()
        try:
            self.assertFalse(self.reloader.refresh_if_due())
        finally:
            self.reloader._lock.release()
        self.assertEqual(self.repo.reads, self.reads)


class TestModule(_Base):

    def test_sem_leitor_a_releitura_nada_faz(self):
        reload_service.reset_default()
        reload_service.refresh_if_due()

    def test_boot_do_processo_usa_o_repositorio_e_o_nome_do_no(self):
        self.addCleanup(reload_service.reset_default)
        with mock.patch("sss.persistence.repo_factory.get", return_value=self.repo) as get:
            cfg = reload_service.boot()
        get.assert_called_once_with("settings")
        self.assertEqual(self.repo.scopes, ["GLOBAL", "web0001"])
        self.assertIs(app_context.require_config(), cfg)
        self.repo.rows = [_row("GLOBAL", "session_max_hours", "2")]
        # Relógio depois do cache: a releitura do processo acontece.
        with mock.patch.object(reload_service._default, "_clock", return_value=10.0 ** 9):
            reload_service.refresh_if_due()
        self.assertEqual(app_context.require_config().web.session_max_hours, 2)


class TestServicesFollowConfig(_Base):
    """Os serviços do web que guardam valores leem a configuração em vigor a cada uso."""

    def test_limites_do_login(self):
        default = mock.Mock()
        self.addCleanup(setattr, auth_service, "_default", auth_service._default)
        auth_service._default = default
        app_context.set_config(self.file_cfg._replace(
            web=self.file_cfg.web._replace(login_max_attempts=3, login_lockout_s=60)))
        self.assertIs(auth_service._service(), default)
        default.set_limits.assert_called_once_with(3, 60)

    def test_set_limits_troca_tentativas_e_mensagem(self):
        users = mock.Mock()
        service = auth_service.AuthService(users, mock.Mock(), mock.Mock(), mock.Mock(),
                                           5, 900, self.log)
        before = service.lockout_message
        service.set_limits(3, 120)
        self.assertEqual((service._max, service._lockout_s), (3, 120))
        self.assertNotEqual(service.lockout_message, before)

    def test_politica_de_execucao_perdida(self):
        default = mock.Mock()
        self.addCleanup(setattr, schedules_service, "_default", schedules_service._default)
        schedules_service._default = default
        app_context.set_config(self.file_cfg._replace(
            agent=self.file_cfg.agent._replace(misfire_policy="SKIP")))
        self.assertIs(schedules_service._service(), default)
        default.set_misfire_policy.assert_called_once_with("SKIP")

    def test_limite_do_upload(self):
        # CR-040 C7 (D-C7c): o serviço já criado passa a usar o limite relido.
        default = mock.Mock()
        self.addCleanup(setattr, upload_explorer_service, "_default",
                        upload_explorer_service._default)
        upload_explorer_service._default = default
        app_context.set_config(self.file_cfg._replace(
            storage=self.file_cfg.storage._replace(upload_max_size_mb=7)))
        self.assertIs(upload_explorer_service._service(), default)
        default.set_max_bytes.assert_called_once_with(7 * 1024 * 1024)

    def test_limite_das_entradas_de_scripts(self):
        default = mock.Mock()
        self.addCleanup(setattr, script_inputs_service, "_default",
                        script_inputs_service._default)
        script_inputs_service._default = default
        app_context.set_config(self.file_cfg._replace(
            storage=self.file_cfg.storage._replace(upload_max_size_mb=9)))
        self.assertIs(script_inputs_service._service(), default)
        default.set_max_bytes.assert_called_once_with(9 * 1024 * 1024)

    def test_limite_dos_arquivos_de_scripts(self):
        default = mock.Mock()
        self.addCleanup(setattr, script_files_service, "_default", script_files_service._default)
        script_files_service._default = default
        app_context.set_config(self.file_cfg._replace(
            storage=self.file_cfg.storage._replace(script_upload_max_size_mb=3)))
        self.assertIs(script_files_service._service(), default)
        default.set_max_bytes.assert_called_once_with(3 * 1024 * 1024)

    def test_set_max_bytes_troca_o_limite_mostrado_e_conferido(self):
        upload = upload_explorer_service.UploadExplorerService(mock.Mock(), "/tmp", 1024, self.log)
        upload.set_max_bytes(5 * 1024 * 1024)
        self.assertEqual(upload._max_bytes, 5 * 1024 * 1024)
        files = script_files_service.ScriptFilesService(mock.Mock(), mock.Mock(), "/tmp", 1024,
                                                        self.log)
        files.set_max_bytes(2 * 1024 * 1024)
        self.assertEqual(files._max_bytes, 2 * 1024 * 1024)


class TestRunWeb(unittest.TestCase):

    def test_valor_invalido_no_banco_sai_com_11(self):
        problem = ("GLOBAL", "login_max_attempts", "zero", "inteiro invalido")
        log = mock.Mock()
        with mock.patch.object(run_web.bootstrap, "load_config"), \
                mock.patch.object(run_web.bootstrap, "make_app"), \
                mock.patch.object(run_web.security, "log", return_value=log), \
                mock.patch.object(run_web.settings_reload_service, "boot",
                                  side_effect=settings_runtime.SettingsInvalid([problem])), \
                mock.patch.object(run_web, "make_server") as make_server:
            code = run_web.main(["--config", WEB_INI])
        self.assertEqual(code, run_web.EXIT_SETTINGS)
        self.assertEqual(code, 11)
        make_server.assert_not_called()
        self.assertIn("login_max_attempts", str(log.critical.call_args))

    def test_check_nao_le_o_banco(self):
        with mock.patch.object(run_web.bootstrap, "load_config"), \
                mock.patch.object(run_web.bootstrap, "make_app"), \
                mock.patch.object(run_web.settings_reload_service, "boot") as boot, \
                mock.patch("sys.stdout"):
            self.assertEqual(run_web.main(["--config", WEB_INI, "--check"]), 0)
        boot.assert_not_called()


if __name__ == "__main__":
    unittest.main()
