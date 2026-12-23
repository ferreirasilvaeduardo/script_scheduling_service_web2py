# -*- coding: utf-8 -*-
"""Testes do controller tickets (destino pos-criacao) e views de disparo/listagem."""
from tests.support import _testenv  # noqa: F401

import os
import unittest
from unittest import mock

from sss.web.controllers import tickets as tickets_ctrl


class _DummyRequest(object):

    def __init__(self, post_vars):
        self.method = "POST"
        self.post_vars = post_vars
        self.env = {}


class _DummySession(object):

    def __init__(self):
        self.flash = None


class _Redirected(Exception):

    def __init__(self, location):
        super(_Redirected, self).__init__(location)
        self.location = location


def _fake_url(c=None, f=None, args=None, **_kwargs):
    path = "/script_scheduling_service/%s/%s" % (c, f)
    if args:
        path += "/" + "/".join(str(item) for item in args)
    return path


class TestTicketsCreateRedirect(unittest.TestCase):
    """Cobre escolha de destino em disparo imediato e redirecionamento para lista em agendado."""

    def test_post_create_url_regras(self):
        with mock.patch.object(tickets_ctrl, "URL", side_effect=_fake_url):
            self.assertEqual(
                tickets_ctrl._post_create_url(42, "", "detail"),
                "/script_scheduling_service/tickets/detail/42",
            )
            self.assertEqual(
                tickets_ctrl._post_create_url(42, "", ""),
                "/script_scheduling_service/tickets/detail/42",
            )
            self.assertEqual(
                tickets_ctrl._post_create_url(42, "", "valor_desconhecido"),
                "/script_scheduling_service/tickets/detail/42",
            )
            self.assertEqual(
                tickets_ctrl._post_create_url(42, "", "list"),
                "/script_scheduling_service/tickets/index",
            )
            self.assertEqual(
                tickets_ctrl._post_create_url(42, "2026-12-20T10:00", "detail"),
                "/script_scheduling_service/tickets/index",
            )
            self.assertEqual(
                tickets_ctrl._post_create_url(42, "2026-12-20T10:00", "list"),
                "/script_scheduling_service/tickets/index",
            )
            self.assertEqual(
                tickets_ctrl._post_create_url(42, "2026-12-20T10:00", ""),
                "/script_scheduling_service/tickets/index",
            )

    def _run_create(self, post_vars):
        req = _DummyRequest(post_vars)
        sess = _DummySession()

        def _do_redirect(location):
            raise _Redirected(location)

        with mock.patch.object(tickets_ctrl, "_require_method"), \
                mock.patch.object(
                    tickets_ctrl, "_require_func", return_value={"login": "admin"}
                ), \
                mock.patch.object(tickets_ctrl, "_client_ip", return_value="127.0.0.1"), \
                mock.patch.object(tickets_ctrl, "request", req), \
                mock.patch.object(tickets_ctrl, "session", sess), \
                mock.patch.object(tickets_ctrl, "URL", side_effect=_fake_url), \
                mock.patch.object(tickets_ctrl, "redirect", side_effect=_do_redirect), \
                mock.patch.object(
                    tickets_ctrl.ticket_service, "create_ticket", return_value=(77, {})
                ):
            with self.assertRaises(_Redirected) as ctx:
                tickets_ctrl.create()
        return ctx.exception.location, sess.flash

    def test_create_imediato_detalhe_e_lista(self):
        loc_detail, flash_detail = self._run_create({
            "script_id": "1",
            "environment": "GFPREPROD",
            "priority": "2",
            "scheduled_at": "",
            "after_create": "detail",
        })
        self.assertEqual(loc_detail, "/script_scheduling_service/tickets/detail/77")
        self.assertEqual(flash_detail["kind"], "success")
        self.assertIn("#77", flash_detail["message"])

        loc_list, flash_list = self._run_create({
            "script_id": "1",
            "environment": "GFPREPROD",
            "priority": "2",
            "scheduled_at": "",
            "after_create": "list",
        })
        self.assertEqual(loc_list, "/script_scheduling_service/tickets/index")
        self.assertEqual(flash_list["kind"], "success")

    def test_create_agendado_forca_lista_mesmo_pedindo_detalhe(self):
        loc, flash = self._run_create({
            "script_id": "1",
            "environment": "GFPREPROD",
            "priority": "2",
            "scheduled_at": "2026-12-20T14:30",
            "after_create": "detail",
        })
        self.assertEqual(loc, "/script_scheduling_service/tickets/index")
        self.assertEqual(flash["kind"], "success")
        self.assertIn("#77", flash["message"])


class TestTicketsViewsControls(unittest.TestCase):
    """Confere marcacao dos controles novos nas views de disparo e listagem."""

    def test_view_new_tem_botoes_de_destino_e_aviso_agendado(self):
        path = os.path.join(_testenv.WEB_DIR, "templates", "tickets", "new.html")
        with open(path, "r", encoding="utf-8") as fh:
            content = fh.read()
        self.assertIn('name="after_create" value="detail"', content)
        self.assertIn('name="after_create" value="list"', content)
        self.assertIn('data-ref="submitDetail"', content)
        self.assertIn('data-ref="submitList"', content)
        self.assertIn('data-ref="scheduledNote"', content)
        self.assertIn("Criar e ver detalhe", content)
        self.assertIn("Criar e ir para a lista", content)

    def test_view_index_tem_combo_intervalos_e_atualizar_agora(self):
        path = os.path.join(_testenv.WEB_DIR, "templates", "tickets", "index.html")
        with open(path, "r", encoding="utf-8") as fh:
            content = fh.read()
        self.assertIn('id="auto-refresh"', content)
        self.assertIn('data-action="changeInterval"', content)
        self.assertIn('data-action="refreshNow"', content)
        self.assertIn('data-ref="badge"', content)
        for sec in ("0", "3", "5", "10", "30", "60", "120", "180"):
            self.assertIn('value="%s"' % sec, content)

    def test_view_index_load_mostra_agendado_para_futuro(self):
        path = os.path.join(_testenv.WEB_DIR, "templates", "tickets", "index.load")
        with open(path, "r", encoding="utf-8") as fh:
            content = fh.read()
        self.assertIn("scheduled_future", content)
        self.assertIn("Agendado p/", content)

    def test_view_detail_coloca_saida_e_log_acima_do_resumo_tecnico(self):
        path = os.path.join(_testenv.WEB_DIR, "templates", "tickets", "detail.html")
        with open(path, "r", encoding="utf-8") as fh:
            content = fh.read()
        pos_expl = content.index('id="title-explanation"')
        pos_out = content.index('id="title-output"')
        pos_log = content.index('id="title-log"')
        pos_ans = content.index('id="title-answers"')
        pos_sum = content.index('id="title-summary"')
        self.assertLess(pos_expl, pos_out)
        self.assertLess(pos_out, pos_log)
        self.assertLess(pos_log, pos_ans)
        self.assertLess(pos_ans, pos_sum)

    def test_view_new_recolhe_interpretador_em_opcoes_avancadas(self):
        path = os.path.join(_testenv.WEB_DIR, "templates", "tickets", "new.html")
        with open(path, "r", encoding="utf-8") as fh:
            content = fh.read()
        self.assertIn('id="advanced-options"', content)
        self.assertIn("Opções avançadas (interpretador)", content)

    def test_view_default_index_tem_atalhos_rapidos_por_rbac(self):
        path = os.path.join(_testenv.WEB_DIR, "templates", "default", "index.html")
        with open(path, "r", encoding="utf-8") as fh:
            content = fh.read()
        self.assertIn('aria-label="Atalhos rápidos"', content)
        self.assertIn("_qa.get('can_exec')", content)
        self.assertIn("_qa.get('can_tickets')", content)
        self.assertIn("_qa.get('can_upload')", content)

    def test_view_upload_tem_troca_automatica_e_indicador_de_envio(self):
        path = os.path.join(_testenv.WEB_DIR, "templates", "upload", "index.html")
        with open(path, "r", encoding="utf-8") as fh:
            content = fh.read()
        self.assertIn('data-ref="dirForm"', content)
        self.assertIn('data-action="change-dir"', content)
        self.assertIn('data-ref="uploadProgress"', content)

    def test_views_admin_scripts_e_parametros_ajudas_e_aria(self):
        scr_path = os.path.join(_testenv.WEB_DIR, "templates", "admin_scripts", "form.html")
        with open(scr_path, "r", encoding="utf-8") as fh:
            scr = fh.read()
        self.assertNotIn("SSS_ENTRADA_<NOME>", scr)
        self.assertIn("Nome único do script, até 60 caracteres", scr)
        self.assertIn("Código do script", scr)
        self.assertIn("Diretório de entrada exclusivo", scr)
        self.assertNotIn("style=", scr)
        self.assertIn("NOMEADO passa --flag valor", scr)
        prm_path = os.path.join(_testenv.WEB_DIR, "templates", "admin_parameters", "form.html")
        with open(prm_path, "r", encoding="utf-8") as fh:
            prm = fh.read()
        self.assertIn("'field-%s-help'", prm)
        self.assertIn("'field-%s-error'", prm)
        self.assertNotIn("'field-%s-ajuda'", prm)
        self.assertNotIn("'field-%s-erro'", prm)


if __name__ == "__main__":
    unittest.main()
