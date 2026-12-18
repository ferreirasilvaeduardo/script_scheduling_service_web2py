# -*- coding: utf-8 -*-
"""Rodar um script e historico do script (README §5.8, CR-004 U5/U7) sobre o FAKE."""
from tests.support import _testenv  # noqa: F401

import datetime
import logging
import os
import unittest
from unittest import mock

from sss.services import auth_service
from sss.persistence import repo_factory
from sss.core import security
from sss.services.ticket_service import TicketService

SESSIONS = {
    "admin": {"user_id": 1, "login": "admin", "profile_id": 1, "perm_version": 1, "session_epoch": 0},
    "op.prod": {"user_id": 2, "login": "op.prod", "profile_id": 2, "perm_version": 1, "session_epoch": 0},
}


class _Base(unittest.TestCase):

    def setUp(self):
        patcher = mock.patch.object(security, "ITERATIONS", 1000)
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ, {repo_factory.ENV_DEV_PASSWORD: "senha-dev-de-teste-123"})
        env.start()
        self.addCleanup(env.stop)
        repo_factory.configure({"app": {"data_backend": "FAKE"}})
        repo_factory.reset_singletons()
        self.addCleanup(repo_factory.reset_singletons)
        self.addCleanup(repo_factory.configure, None)
        self.catalog = repo_factory.get("catalog")
        self.tickets = repo_factory.get("tickets")
        log = logging.getLogger("sss_teste_catalogo")
        log.addHandler(logging.NullHandler())
        log.propagate = False
        auth = auth_service.AuthService(repo_factory.get("users"), repo_factory.get("rbac"), self.catalog,
                                        repo_factory.get("audit"), 5, 900, log)
        self.ctx = dict((login, auth.revalidate(session)) for login, session in SESSIONS.items())
        self.svc = TicketService(self.catalog, self.tickets, log)

    def _without(self, login, *features_ids):
        ctx = dict(self.ctx[login])
        ctx["features"] = frozenset(ctx["features"] - set(features_ids))
        return ctx


class TestLastRuns(_Base):

    def test_contrato_ultimo_por_script_no_escopo(self):
        all_value = self.tickets.list(page=1, size=100)["items"]
        expected = {}
        for t in all_value:
            if t["environment"] == "HOMOLOGACAO":
                current = expected.get(t["script_id"])
                if current is None or (t["created_at"], t["id"]) > (current["created_at"], current["id"]):
                    expected[t["script_id"]] = t
        r = self.tickets.last_runs([1, 2, 3, 4], ["HOMOLOGACAO"])
        self.assertEqual(dict((k, v["id"]) for k, v in r.items()), dict((k, v["id"]) for k, v in expected.items()))
        only_mine = self.tickets.last_runs([1, 2, 3, 4], None, "op.prod")
        for sid, u in only_mine.items():
            self.assertEqual(self.tickets.get(u["id"])["requested_by"], "op.prod")
        self.assertEqual(self.tickets.last_runs([], None), {})


class _Counting(object):
    """Repositorio que conta as chamadas por metodo (CR-018c)."""

    def __init__(self, inner):
        self._inner, self.calls = inner, {}

    def __getattr__(self, name):
        target = getattr(self._inner, name)
        if not callable(target):
            return target

        def counted(*args, **kwargs):
            self.calls[name] = self.calls.get(name, 0) + 1
            return target(*args, **kwargs)
        return counted


class TestQueries(_Base):
    """CR-018c: as telas de execucao leem o catalogo uma vez, nao uma homologacao e um ambiente por script."""

    def test_cartoes_sem_leitura_por_script_do_catalogo(self):
        counting = _Counting(self.catalog)
        svc = TicketService(counting, self.tickets, self.svc._log)
        groups = svc.routine_catalog(self.ctx["admin"])
        cards = sum(len(g["cards"]) for g in groups)
        self.assertTrue(cards)
        calls = counting.calls
        self.assertEqual(calls.get("homologation_get", 0) + calls.get("environments_get", 0) +
                         calls.get("scripts_get", 0), 0, calls)
        self.assertEqual((calls["environments_list"], calls["scripts_list"], calls["executable_scripts"]), (1, 1, 1))
        # Sobram as perguntas de cada cartao (vinculos do script).
        self.assertEqual(calls["script_params_get"], cards)
        self.assertEqual(groups, self.svc.routine_catalog(self.ctx["admin"]))

    def test_disparo_e_permissoes_com_tres_leituras(self):
        counting = _Counting(self.catalog)
        svc = TicketService(counting, self.tickets, self.svc._log)
        svc.available_scripts(self.ctx["op.prod"])
        self.assertEqual(sum(counting.calls.values()), 3, counting.calls)


class TestRoutineCatalog(_Base):

    def test_agendar_so_com_manage_schedules(self):
        # CR-017c: o atalho Agendar dos cartoes segue MANAGE_SCHEDULES (admin tem todas).
        self.assertTrue(self.svc.can_schedule(self.ctx["admin"]))
        self.assertFalse(self.svc.can_schedule(self.ctx["op.prod"]))
        self.assertTrue(self.svc.can_schedule(dict(self.ctx["op.prod"],
                                                   features=frozenset(["EXEC_SCRIPT", "MANAGE_SCHEDULES"]))))

    def test_cartoes_iguais_ao_disparo_e_ultima_no_escopo(self):
        ctx = self.ctx["op.prod"]
        groups = self.svc.routine_catalog(ctx)
        ids = sorted(c["id"] for g in groups for c in g["cards"])
        self.assertEqual(ids, sorted(s["id"] for g in self.svc.available_scripts(ctx) for s in g["scripts"]))
        for g in groups:
            for c in g["cards"]:
                self.assertTrue(c["environments"])
                if c["last_run"]:
                    t = self.tickets.get(c["last_run"]["id"])
                    self.assertIn(t["environment"], ctx["environments"])
                    self.assertTrue(c["last_run"]["when"].startswith(u"há "))

    def test_sem_ver_logs_so_os_proprios(self):
        ctx = self._without("op.prod", "VIEW_LOGS")
        for g in self.svc.routine_catalog(ctx):
            for c in g["cards"]:
                if c["last_run"]:
                    self.assertEqual(self.tickets.get(c["last_run"]["id"])["requested_by"], "op.prod")

    def test_perguntas_com_obrigatorio(self):
        cards = dict((c["name"], c) for g in self.svc.routine_catalog(self.ctx["admin"]) for c in g["cards"])
        questions = cards["carga_diaria"]["questions"]
        self.assertIn({"label": u"Data de Referencia", "required": True}, questions)

    def test_sem_exec_script_vazio(self):
        self.assertEqual(self.svc.routine_catalog(self._without("op.prod", "EXEC_SCRIPT")), [])
        self.assertEqual(self.svc.routine_catalog_tree(self._without("op.prod", "EXEC_SCRIPT")), [])

    def test_arvore_tres_niveis_salto_nulos_trilha_e_resumo_escopo(self):
        from sss.services import ticket_service as ts_mod
        cards = [
            {"id": 1, "name": "s1", "script_group": "OPERACIONAL", "category": "SCRIPTS",
             "stage": "EXECUCAO_BASE", "status_code": "FAILED"},
            {"id": 2, "name": "s2", "script_group": "OPERACIONAL", "category": "SCRIPTS",
             "stage": "EXECUCAO_BASE", "status_code": "SUCCESS"},
            {"id": 3, "name": "s3", "script_group": "OPERACIONAL", "category": None,
             "stage": "DIRETO_ETAPA", "status_code": "RUNNING"},
            {"id": 4, "name": "s4", "script_group": None, "category": "AVULSOS",
             "stage": "  ", "status_code": "NONE"},
            {"id": 5, "name": "s5", "script_group": "", "category": None,
             "stage": "", "status_code": "CANCELLED"},
        ]
        tree = ts_mod.build_catalog_tree(cards)
        by_label = dict((n["label"], n) for n in tree)
        self.assertEqual(sorted(by_label), ["AVULSOS", "OPERACIONAL", u"Sem classificação"])

        op = by_label["OPERACIONAL"]
        self.assertEqual((op["level"], op["trail"], op["routine_count"]), (1, "", 3))
        self.assertEqual([(s["status"], s["count"]) for s in op["status_summary"]],
                         [("FAILED", 1), ("RUNNING", 1), ("SUCCESS", 1)])
        op_children = dict((c["label"], c) for c in op["children"])
        self.assertEqual(sorted(op_children), ["DIRETO_ETAPA", "SCRIPTS"])

        # Nivel 2 pulando categoria vazia liga Etapa direto sob Grupo com trilha Exemplo 2.
        direto = op_children["DIRETO_ETAPA"]
        self.assertEqual((direto["kind"], direto["level"], direto["trail"]),
                         ("stage", 2, "em OPERACIONAL"))
        self.assertEqual([c["id"] for c in direto["cards"]], [3])

        scripts = op_children["SCRIPTS"]
        self.assertEqual((scripts["level"], scripts["trail"], scripts["routine_count"]),
                         (2, "em OPERACIONAL", 2))
        etapa = scripts["children"][0]
        self.assertEqual((etapa["label"], etapa["level"], etapa["trail"], etapa["routine_count"]),
                         ("EXECUCAO_BASE", 3, "em OPERACIONAL > SCRIPTS", 2))
        self.assertEqual([c["id"] for c in etapa["cards"]], [1, 2])

        # Sem grupo nem etapa -> fica direto no nivel 1 em Categoria.
        av = by_label["AVULSOS"]
        self.assertEqual((av["kind"], av["level"], av["routine_count"]), ("category", 1, 1))
        self.assertEqual([s["status"] for s in av["status_summary"]], ["NONE"])

        # Escopo RBAC na arvore real (op.prod x sem VIEW_LOGS).
        tree_admin = self.svc.routine_catalog_tree(self.ctx["admin"])
        self.assertTrue(tree_admin)
        ctx_no_logs = self._without("op.prod", "VIEW_LOGS")
        tree_no_logs = self.svc.routine_catalog_tree(ctx_no_logs)
        self.assertTrue(tree_no_logs)
        for n1 in tree_no_logs:
            all_cards = list(n1["cards"])
            for n2 in n1["children"]:
                all_cards.extend(n2["cards"])
                for n3 in n2["children"]:
                    all_cards.extend(n3["cards"])
            for c in all_cards:
                if c["last_run"]:
                    t = self.tickets.get(c["last_run"]["id"])
                    self.assertEqual(t["requested_by"], "op.prod")



class TestDisplayOrder(_Base):
    """CR-041: ordem de exibicao (sort_order) na arvore de Rodar um script e no disparo."""

    def test_chave_unica_padrao_e_desempate(self):
        from sss.services import ticket_service as ts_mod
        items = [{"id": 4, "name": "beta"}, {"id": 3, "name": "Alfa", "sort_order": 100},
                 {"id": 2, "name": "zeta", "sort_order": 10}, {"id": 1, "name": "alfa", "sort_order": None},
                 {"id": 5, "name": "omega", "sort_order": 0}]
        ordered = sorted(items, key=ts_mod.script_sort_key)
        # 0 e 10 primeiro; sem valor vale 100; empate pelo nome sem maiusculas, depois o nome e o id.
        self.assertEqual([i["id"] for i in ordered], [5, 2, 3, 1, 4])
        self.assertEqual(ts_mod.script_sort_key({"name": "x"})[0], 100)

    def test_arvore_ramos_pelo_menor_e_cartoes_pela_chave(self):
        from sss.services import ticket_service as ts_mod
        cards = [
            {"id": 1, "name": "a1", "script_group": "ALFA", "category": "C", "stage": "E", "status_code": "NONE"},
            {"id": 2, "name": "z1", "script_group": "ZULU", "category": "C1", "stage": "E",
             "status_code": "NONE", "sort_order": 100},
            {"id": 3, "name": "z2", "script_group": "ZULU", "category": "C2", "stage": "E",
             "status_code": "NONE", "sort_order": 5},
            {"id": 4, "name": "z0", "script_group": "ZULU", "category": "C2", "stage": "E",
             "status_code": "NONE", "sort_order": 50},
        ]
        tree = ts_mod.build_catalog_tree(cards)
        # ZULU tem um script com 5 em um subnivel: vem antes de ALFA (100).
        self.assertEqual([n["label"] for n in tree], ["ZULU", "ALFA"])
        self.assertEqual([n["label"] for n in tree[0]["children"]], ["C2", "C1"])
        self.assertEqual([c["id"] for c in tree[0]["children"][0]["children"][0]["cards"]], [3, 4])

    def test_sem_cadastro_a_ordem_e_a_alfabetica(self):
        from sss.services import ticket_service as ts_mod
        cards = [{"id": i, "name": n, "script_group": g, "category": "C", "stage": "E", "status_code": "NONE",
                  "sort_order": 100}
                 for i, (n, g) in enumerate((("b", "G2"), ("A", "G1"), ("c", "G1"), ("a", "G2")), 1)]
        tree = ts_mod.build_catalog_tree(cards)
        self.assertEqual([n["label"] for n in tree], ["G1", "G2"])
        self.assertEqual([c["name"] for c in tree[1]["children"][0]["children"][0]["cards"]], ["a", "b"])

    def test_disparo_e_arvore_reais_seguem_o_cadastro(self):
        admin = self.ctx["admin"]
        sid = self.catalog.scripts_insert(
            {"name": "zz_carga", "script_group": "CARGAS", "category": "DAILY", "stage": "PROCESSAMENTO",
             "interpreter": "python3", "path_file": "zz_carga.py", "param_type": "NONE", "sort_order": 50},
            actor="admin")["id"]
        self.catalog.homologation_save(sid, [1], actor="admin")
        group = [g for g in self.svc.available_scripts(admin) if g["script_group"] == "CARGAS"][0]
        self.assertEqual([s["name"] for s in group["scripts"]], ["zz_carga", "carga_diaria"])
        fiscal = [s for s in self.catalog.scripts_list(page=1, size=100)["items"]
                  if s["name"] == "validacao_fiscal"][0]
        self.catalog.scripts_update(fiscal["id"], {"sort_order": 1}, actor="admin")
        tree = self.svc.routine_catalog_tree(admin)
        self.assertEqual(tree[0]["label"], "FISCAL")
        # Os grupos do disparo continuam em ordem alfabetica (README §5.8).
        labels = [g["script_group"] for g in self.svc.available_scripts(admin)]
        self.assertEqual(labels, sorted(labels))


class TestScriptHistory(_Base):
    """CR-004 U7 (README §5.8)."""

    def test_contrato_sem_lob_ordenado_e_limitado(self):
        since = self.tickets.now() - datetime.timedelta(days=30)
        items = self.tickets.script_history(1, since)
        self.assertTrue(items)
        self.assertEqual(set(items[0]), {"id", "status", "status_reason", "created_at", "started_at", "finished_at"})
        self.assertEqual(items, sorted(items, key=lambda t: (t["created_at"], t["id"])))
        self.assertEqual(len(self.tickets.script_history(1, since, limit=2)), 2)
        self.assertTrue(all(self.tickets.get(t["id"])["environment"] == "HOMOLOGACAO"
                            for t in self.tickets.script_history(1, since, ["HOMOLOGACAO"])))

    def test_numeros_batem_com_o_grafico_e_a_taxa(self):
        h = self.svc.script_history(self.ctx["admin"], "1")
        c = h["counts"]
        self.assertEqual(sum(c.values()), h["total"])
        by_day = sum(sum(d[k] for k in c) for d in h["days"])
        self.assertEqual(by_day, h["total"])
        self.assertEqual(len(h["days"]), 30)
        finished = c["succeeded"] + c["error"] + c["cancelled"]
        if finished:
            self.assertEqual(h["rate"], int(round(100.0 * c["succeeded"] / finished)))
            self.assertTrue(h["rate_phrase"].startswith(u"De cada 10 vezes,"))
        self.assertEqual(h["list_filter"]["script"], 1)

    def test_duracao_tipica_curta_sem_cerca_de(self):
        """Execucoes abaixo de 1 minuto: 'menos de 1 minuto', nunca 'cerca de menos de 1 minuto'."""
        now = self.tickets.now()
        rows = [{"id": 900 + i, "status": "SUCCESS", "status_reason": "EXIT_OK", "created_at": now,
                 "started_at": now, "finished_at": now + datetime.timedelta(seconds=10)} for i in range(3)]
        with mock.patch.object(self.tickets, "script_history", return_value=rows):
            h = self.svc.script_history(self.ctx["admin"], "1")
        self.assertEqual(h["typical_duration"], u"menos de 1 minuto")
        rows = [dict(r, finished_at=now + datetime.timedelta(minutes=4)) for r in rows]
        with mock.patch.object(self.tickets, "script_history", return_value=rows):
            h = self.svc.script_history(self.ctx["admin"], "1")
        self.assertEqual(h["typical_duration"], u"cerca de 4 minutos")

    def test_fora_das_rotinas_e_404(self):
        from sss.persistence.repo_errors import RepoNotFound
        with self.assertRaises(RepoNotFound):
            self.svc.script_history(self.ctx["op.prod"], "5")  # backup_extra: inativo
        with self.assertRaises(RepoNotFound):
            self.svc.script_history(self._without("op.prod", "EXEC_SCRIPT"), "1")

    def test_escopo_sem_ver_logs_so_os_proprios(self):
        h = self.svc.script_history(self._without("op.prod", "VIEW_LOGS"), "1")
        since = self.tickets.now() - datetime.timedelta(days=30)
        self.assertEqual(h["total"], len(self.tickets.script_history(1, since, None, "op.prod")))


class TestStackedBars(unittest.TestCase):

    def test_geometria(self):
        from sss.ui import ui_helpers
        days = [{"label": "01/10", "succeeded": 2, "error": 1, "cancelled": 0, "in_progress": 0},
                {"label": "02/10", "succeeded": 0, "error": 0, "cancelled": 0, "in_progress": 0}]
        g = ui_helpers.stacked_bars(days, width=200, height=100)
        self.assertEqual(g["maximum"], 3)
        self.assertEqual([b["css_class"] for b in g["bars"]], ["sss-graf-succeeded", "sss-graf-error"])
        right, error = g["bars"]
        self.assertLess(error["y"], right["y"])  # empilhado de baixo para cima
        self.assertIn(u"01/10: Deu erro — 1", error["title"])
        self.assertEqual(ui_helpers.stacked_bars([], 200, 100)["bars"], [])


if __name__ == "__main__":
    unittest.main()
