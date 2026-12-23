# -*- coding: utf-8 -*-
"""Testes de admin_scripts_service.py (F4.5) sobre o backend FAKE e uma arvore temporaria de scripts."""
from tests.support import _testenv  # noqa: F401

import datetime
import json
import logging
import os
import shutil
import stat
import tempfile
import unittest
from unittest import mock

from sss.services import admin_crud
from sss.platform import path_guard
from sss.services import admin_scripts_service as scr_mod
from sss.services import auth_service
from sss.persistence import repo_factory
from sss.core import security
from sss.services.admin_crud import GENERAL_FIELD, AccessDenied, OperationDenied
from sss.services.admin_scripts_service import AdminScriptsService
from sss.platform.path_guard import Code
from sss.persistence.repo_errors import RepoConflict, RepoNotFound, RepoViolation

# UID fictício do agente: o dono dos arquivos de teste é o usuário do teste (CR-007, R-15).
FAKE_AGENT = 2 ** 31 - 3

IP = "10.5.5.5"
NOW = datetime.datetime(2026, 10, 15, 10, 0, 0)
SESSIONS = {
    "admin": {"user_id": 1, "login": "admin", "profile_id": 1, "perm_version": 1, "session_epoch": 0},
    "op.prod": {"user_id": 2, "login": "op.prod", "profile_id": 2, "perm_version": 1, "session_epoch": 0},
}
# Seed FAKE: script 1 carga_diaria (NOMEADO, python3, vinculos data_ref, limite_linhas, modo_exec, verbose,
# documento_cliente sensivel), 3 cleanup_tmp (NENHUM). Ambientes 1 PRODUCAO, 2 HOMOLOGACAO, 3 DESENV (inativo).
# Parametros: 1 data_ref (--data-ref), 5 codigo_filial (--filial), 10 descricao_lote (--descricao), sem flag: nenhum
# no seed, por isso o teste cria um.
S_CARGA, S_CLEANUP = 1, 3
AMB_PROD, AMB_HML, AMB_DESENV = 1, 2, 3
FILES = ("carga_diaria.py", "relatorio_mensal.py", "cleanup_tmp.sh", "sync_tabelas.sh", "validacao_fiscal.py",
            "novo.py")


def _tree():
    base = tempfile.mkdtemp(prefix="sss_scr_")
    os.mkdir(os.path.join(base, "sub"))
    for name in FILES:
        with open(os.path.join(base, name), "w") as f:
            f.write("# teste\n")
        os.chmod(os.path.join(base, name), 0o444)
    with open(os.path.join(base, "gravavel.py"), "w") as f:
        f.write("# teste\n")
    os.chmod(os.path.join(base, "gravavel.py"), 0o666)
    with open(os.path.join(base, "sub", "interno.sh"), "w") as f:
        f.write("# teste\n")
    os.chmod(os.path.join(base, "sub", "interno.sh"), 0o444)
    os.chmod(os.path.join(base, "sub"), 0o555)
    os.chmod(base, 0o555)
    return os.path.realpath(base)


def _remove(base):
    for root, dirs, _arqs in os.walk(base):
        for d in dirs:
            os.chmod(os.path.join(root, d), stat.S_IRWXU)
    os.chmod(base, stat.S_IRWXU)
    shutil.rmtree(base)


_SKIP_ROOT = unittest.skipIf(os.geteuid() == 0, "path_guard rejeita qualquer arquivo quando executado como root")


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
        self.audit = repo_factory.get("audit")
        self.log = logging.getLogger("sss_teste_scripts")
        self.log.addHandler(logging.NullHandler())
        self.log.propagate = False
        auth = auth_service.AuthService(repo_factory.get("users"), repo_factory.get("rbac"), self.catalog,
                                        self.audit, 5, 900, self.log)
        self.ctx = dict((login, auth.revalidate(session)) for login, session in SESSIONS.items())
        self.ctx["gestor"] = dict(self.ctx["op.prod"], features=frozenset(["MANAGE_SCRIPTS"]))
        self.base = _tree()
        self.addCleanup(_remove, self.base)
        self.svc = self._service()
        self.aud_base = max([a["id"] for a in self.audit.list(page=1, size=1000)["items"]] or [0])

    def _service(self):
        return AdminScriptsService(self.catalog, repo_factory.get("schedules"), self.log, lambda: NOW,
                                   rbac=repo_factory.get("rbac"))

    def _p(self, name):
        return os.path.join(self.base, name)

    def _audits(self, action):
        return [a for a in self.audit.list(filters={"action": action}, page=1, size=100)["items"]
                if a["entity"] == "tbsss_scripts" and a["id"] > self.aud_base]

    def _insert(self, svc=None, **changes):
        data = {"name": "Novo script", "script_group": "OPERACIONAL", "category": "SCRIPTS",
                 "stage": "EXECUCAO", "interpreter": "python3", "path_file": self._p("novo.py"),
                 "param_type": "POSITIONAL", "max_parallel_env": "2", "timeout_s": ""}
        data.update(changes)
        return (svc or self.svc).save(self.ctx["admin"], IP, None, data)

    def _edit(self, sid, **changes):
        f = self.svc.form(self.ctx["admin"], str(sid))
        data = dict((c, "" if f[c] is None else str(f[c])) for c in scr_mod.EDITABLE_FIELDS)
        data["version"] = f["version"]
        data.update(changes)
        return self.svc.save(self.ctx["admin"], IP, str(sid), data)

    def _links_json(self, sid):
        screen = self.svc.parameters(self.ctx["admin"], str(sid))
        return screen, [{"parameter_id": v["id"], "required": v["required"],
                       "default_value_override": v["default_value_override"], "keep_secret": v["sensitive"]}
                      for v in screen["links"]]


@_SKIP_ROOT
class TestRegistration(_Base):

    def test_inclusao_ok_e_auditoria(self):
        sid, errors, warning = self._insert()
        self.assertEqual((errors, warning), ({}, None))
        s = self.catalog.scripts_get(sid)
        self.assertEqual((s["interpreter"], s["path_file"], s["max_parallel_env"], s["timeout_s"]),
                         ("python3", self._p("novo.py"), 2, None))
        self.assertNotIn("pasta_base", s)
        self.assertIn("path_file: %s" % self._p("novo.py"), self._audits("CREATE")[0]["detail"])

    def test_interpretador_fora_da_allowlist(self):
        for cmd in ("/bin/ls", "/usr/bin/python3", "python3 -c", "PYTHON3", "SHELL_SCRIPT", "CMD", "POWERSHELL", "",
                    None):
            _sid, errors, _ = self._insert(interpreter=cmd)
            self.assertEqual(errors.get("interpreter"), scr_mod.PATH_MESSAGES[Code.INTERPRETER_NOT_ALLOWED], cmd)

    def test_cr026_quatro_nomes_de_interpretador(self):
        """CR-026 (D3): o cadastro aceita so python3, python, bash e sh; o formulario lista os quatro."""
        self.assertEqual([k for k, _l in scr_mod.INTERPRETER_LABELS], ["python3", "python", "bash", "sh"])
        for i, key in enumerate(("python", "bash", "sh")):
            _sid, errors, _ = self._insert(name="Int %s" % key, interpreter=key, path_file="relatorios/x%d.py" % i)
            self.assertEqual(errors, {}, key)

    def test_cr023_relativo_e_pasta_da_aplicacao(self):
        """CR-023: o relativo so tem o formato conferido no cadastro; a pasta da aplicacao e recusada,
        salvo dev/ onde ela existe (CR-032, D11: no pacote, sem dev/, tambem e recusada)."""
        _sid, errors, _ = self._insert(path_file="relatorios/novo.py")
        self.assertEqual(errors, {})
        app_src = os.path.join(path_guard.APP_DIR, "src", "x.py")
        app_dev = os.path.join(path_guard.APP_DIR, "dev", "scripts", "x.py")
        without_dev = os.path.join(path_guard.APP_DIR, "pasta_que_nao_existe")
        for has_dev, path, expected in ((True, app_src, Code.APP_DIR), (False, app_src, Code.APP_DIR),
                                        (False, app_dev, Code.APP_DIR), (True, app_dev, None)):
            with mock.patch.object(path_guard, "APP_DEV_DIR", path_guard.APP_DEV_DIR if has_dev else without_dev):
                _sid, errors, _ = self._insert(name="App %s %s" % (has_dev, path[-12:]), path_file=path)
            self.assertEqual(errors.get("path_file"),
                             scr_mod.PATH_MESSAGES[expected] if expected else None, (has_dev, path))

    def test_path_file_invalidos(self):
        # CR-005 (README §8.5): caminho absoluto, normalizado e fora das pastas do sistema; vale em DEV e PROD.
        cases = (("./novo.py", Code.PATH_NOT_NORMALIZED), ("../novo.py", Code.HAS_DOTS),
                 ("/etc/passwd", Code.SYSTEM_DIR),
                 ("/usr/local/bin/x.py", Code.SYSTEM_DIR), ("/etc/nao_existe.py", Code.SYSTEM_DIR),
                 (self.base + "/../x.py", Code.HAS_DOTS), (self.base + "//novo.py", Code.PATH_NOT_NORMALIZED),
                 ("/opt\\x.py", Code.INVALID_SEPARATOR))
        for env in ("DEV", "HML"):
            svc = self._service()
            for path, code in cases:
                _sid, errors, _ = self._insert(svc=svc, path_file=path)
                self.assertEqual(errors.get("path_file"), scr_mod.PATH_MESSAGES[code], (env, path))
        _sid, errors, _ = self._insert(path_file="/opt/" + "a" * 500)
        self.assertEqual(errors.get("path_file"), u"Use no máximo 500 caracteres.")

    def test_symlink_para_pasta_do_sistema(self):
        os.chmod(self.base, stat.S_IRWXU)
        os.symlink("/etc/hostname", self._p("fuga.py"))
        os.chmod(self.base, 0o555)
        _sid, errors, _ = self._insert(path_file=self._p("fuga.py"))
        self.assertEqual(errors, {"path_file": scr_mod.PATH_MESSAGES[Code.SYSTEM_DIR]})

    def test_arquivo_nao_e_conferido_no_cadastro(self):
        # CR-011 (S1): ausente, gravavel ou pasta neste servidor nao importam aqui; o agente confere ao executar.
        for env in ("DEV", "HML", "PROD"):
            for i, path in enumerate(("/opt/automacoes/scripts/nao_existe.py", self._p("gravavel.py"), self._p("sub"))):
                sid, errors, warning = self._insert(svc=self._service(), name="Sem conferencia %s %d" % (env, i),
                                                  path_file=path)
                self.assertEqual((errors, warning), ({}, None), (env, path))
                self.assertIsNotNone(sid)

    def test_campos_numericos_e_nome(self):
        for value in ("0", "1000", "x", ""):
            _sid, errors, _ = self._insert(max_parallel_env=value)
            self.assertEqual(errors.get("max_parallel_env"), scr_mod.MSG_PARALLEL, value)
        _sid, errors, _ = self._insert(timeout_s="0")
        self.assertEqual(errors.get("timeout_s"), scr_mod.MSG_TIMEOUT)
        _sid, errors, _ = self._insert(name="carga_diaria")
        self.assertEqual(errors, {"name": scr_mod.MSG_NAME_DUPLICATE})
        _sid, errors, _ = self._insert(name="nome\x07estranho")
        self.assertEqual(errors, {"name": scr_mod.MSG_CONTROL_CHARS})
        # Nome unico diferencia maiusculas (README §8.5), como a UK no Oracle.
        _sid, errors, _a = self._insert(name="CARGA_DIARIA")
        self.assertNotIn("name", errors)

    def test_grupo_categoria_etapa_obrigatorios_e_limite_50(self):
        """Grupo, categoria e etapa exigidos (sem truncar >50 e sem controle) no CRUD."""
        expected_msgs = {
            "script_group": scr_mod.MSG_GROUP_REQUIRED,
            "category": scr_mod.MSG_CATEGORY_REQUIRED,
            "stage": scr_mod.MSG_STAGE_REQUIRED,
        }
        for field, msg in expected_msgs.items():
            for blank in ("", "   ", None):
                _sid, errors, _ = self._insert(**{field: blank})
                self.assertEqual(errors.get(field), msg, (field, blank))
            _sid, errors, _ = self._insert(**{field: "abc\x07def"})
            self.assertEqual(errors.get(field), scr_mod.MSG_CONTROL_CHARS, field)
            _sid, errors, _ = self._insert(**{field: "X" * 51})
            self.assertEqual(errors.get(field), u"Use no máximo 50 caracteres.", field)

        # Exatamente 50 caracteres aceitos na inclusao e preservados sem truncar na edicao.
        val_50 = "G" * 50
        sid, errors, _ = self._insert(
            name="Script 50 Chars",
            script_group=val_50,
            category="C" * 50,
            stage="E" * 50,
        )
        self.assertEqual(errors, {})
        saved = self.catalog.scripts_get(sid)
        self.assertEqual((saved["script_group"], saved["category"], saved["stage"]),
                         (val_50, "C" * 50, "E" * 50))
        _sid2, edit_err_blank, _ = self._edit(sid, script_group="   ", stage="Y" * 51)
        self.assertEqual(edit_err_blank.get("script_group"), scr_mod.MSG_GROUP_REQUIRED)
        self.assertEqual(edit_err_blank.get("stage"), u"Use no máximo 50 caracteres.")
        _sid3, edit_ok, _ = self._edit(sid, stage="S" * 50)
        self.assertEqual(edit_ok, {})
        self.assertEqual(self.catalog.scripts_get(sid)["stage"], "S" * 50)

    def test_nome_reservado_app(self):
        # CR-005 D7: a pasta de log do script nao pode ser 'app'.
        for name in ("app", "APP", "App.", "_app_", u"Áṕp"):
            _sid, errors, _ = self._insert(name=name)
            self.assertEqual(errors.get("name"), scr_mod.MSG_NAME_RESERVED, name)
        for name in ("app2", "minha app", "aplicacao"):
            _sid, errors, _ = self._insert(name=name)
            self.assertNotIn("name", errors, name)

    def test_edicao_e_reativacao_sem_conferir_o_arquivo(self):
        # CR-011 (S1): o estado do arquivo neste servidor nao impede editar, desativar nem reativar.
        svc = self._service()
        sid = self.catalog.scripts_insert({"name": "Gravavel", "script_group": "OPERACIONAL",
                                             "category": "SCRIPTS", "stage": "EXECUCAO",
                                             "interpreter": "python3",
                                             "path_file": self._p("gravavel.py"), "param_type": "POSITIONAL"}, actor="teste")["id"]
        f = svc.form(self.ctx["admin"], str(sid))
        data = dict((c, "" if f[c] is None else str(f[c])) for c in scr_mod.EDITABLE_FIELDS)
        _sid, errors, _a = svc.save(self.ctx["admin"], IP, str(sid), dict(data, version=f["version"], description="Nova"))
        self.assertEqual(errors, {})
        _sid, errors, _a = svc.save(self.ctx["admin"], IP, str(sid),
                                     dict(data, version=svc.form(self.ctx["admin"], str(sid))["version"],
                                          interpreter="bash"))
        self.assertEqual(errors, {})
        svc.toggle_active(self.ctx["admin"], IP, str(sid), svc.form(self.ctx["admin"], str(sid))["version"])
        self.assertEqual(self.catalog.scripts_get(sid)["active"], "N")
        svc.toggle_active(self.ctx["admin"], IP, str(sid), svc.form(self.ctx["admin"], str(sid))["version"])
        self.assertEqual(self.catalog.scripts_get(sid)["active"], "Y")
        # Reativar ainda confere o formato e as pastas do sistema.
        self.catalog.scripts_update(sid, {"path_file": "/etc/sumiu.py", "active": "N"}, actor="teste")
        with self.assertRaises(OperationDenied):
            svc.toggle_active(self.ctx["admin"], IP, str(sid), svc.form(self.ctx["admin"], str(sid))["version"])

    @_SKIP_ROOT
    def test_reativacao_decisao_1a_valida_arquivo_no_script_base_dir_e_aceita_externo(self):
        ext = os.path.realpath(tempfile.mkdtemp(prefix="sss_ext_scr_"))
        self.addCleanup(shutil.rmtree, ext, True)
        svc = AdminScriptsService(
            self.catalog,
            repo_factory.get("schedules"),
            self.log,
            lambda: NOW,
            rbac=repo_factory.get("rbac"),
            script_base_dir=self.base,
        )
        # 1) Relativo existente na base: reativa normalmente.
        sid_rel = self.catalog.scripts_insert({
            "name": "Rel Ok", "script_group": "OPERACIONAL", "category": "SCRIPTS", "stage": "EXECUCAO",
            "interpreter": "python3",
            "path_file": "carga_diaria.py", "param_type": "POSITIONAL", "active": "N",
        }, actor="teste")["id"]
        ver = svc.form(self.ctx["admin"], str(sid_rel))["version"]
        self.assertEqual(svc.toggle_active(self.ctx["admin"], IP, str(sid_rel), ver)["active"], "Y")

        # 2) Relativo inexistente em script_base_dir: reativacao recusada.
        sid_miss_rel = self.catalog.scripts_insert({
            "name": "Rel Ausente", "script_group": "OPERACIONAL", "category": "SCRIPTS", "stage": "EXECUCAO",
            "interpreter": "python3",
            "path_file": "nao_existe.py", "param_type": "POSITIONAL", "active": "N",
        }, actor="teste")["id"]
        ver_mr = svc.form(self.ctx["admin"], str(sid_miss_rel))["version"]
        with self.assertRaises(OperationDenied):
            svc.toggle_active(self.ctx["admin"], IP, str(sid_miss_rel), ver_mr)

        # 3) Absoluto dentro de script_base_dir ausente: reativacao recusada.
        sid_miss_abs = self.catalog.scripts_insert({
            "name": "Abs Interno Ausente", "script_group": "OPERACIONAL", "category": "SCRIPTS", "stage": "EXECUCAO",
            "interpreter": "python3",
            "path_file": os.path.join(self.base, "sumiu.py"),
            "param_type": "POSITIONAL", "active": "N",
        }, actor="teste")["id"]
        ver_ma = svc.form(self.ctx["admin"], str(sid_miss_abs))["version"]
        with self.assertRaises(OperationDenied):
            svc.toggle_active(self.ctx["admin"], IP, str(sid_miss_abs), ver_ma)

        # 4) Absoluto externo fora de script_base_dir: aceito sem exigir existencia local.
        sid_ext = self.catalog.scripts_insert({
            "name": "Externo Remoto", "script_group": "OPERACIONAL", "category": "SCRIPTS", "stage": "EXECUCAO",
            "interpreter": "python3",
            "path_file": os.path.join(ext, "remoto.py"),
            "param_type": "POSITIONAL", "active": "N",
        }, actor="teste")["id"]
        ver_ext = svc.form(self.ctx["admin"], str(sid_ext))["version"]
        self.assertEqual(
            svc.toggle_active(self.ctx["admin"], IP, str(sid_ext), ver_ext)["active"], "Y"
        )

    def test_troca_de_tipo_param_revalida_vinculos(self):
        _sid, errors, _ = self._edit(S_CARGA, param_type="NONE")
        self.assertEqual(errors, {"param_type": scr_mod.MSG_NONE_LINKED})
        # Script SEQUENCIAL com parametro sem flag nao pode virar NOMEADO.
        pid = self.catalog.parameters_insert({"code": "sem_flag", "label": "Sem flag", "component_type": "TEXT"}, actor="teste")["id"]
        sid, _e, _a = self._insert()
        self.catalog.script_params_save(sid, [{"parameter_id": pid, "sort_order": 1, "required": "N"}], actor="teste")
        _sid, errors, _ = self._edit(sid, param_type="NAMED")
        self.assertIn("sem_flag", errors["param_type"])
        with self.assertRaises(RepoViolation) as cm:
            self.catalog.scripts_update(sid, {"param_type": "NAMED"}, actor="teste")
        self.assertEqual(cm.exception.constraint, "sss_scr_nomeado_sem_flag")

    def test_desativacao_com_agendamentos_e_conflito(self):
        f = self.svc.form(self.ctx["admin"], str(S_CARGA))
        self.assertEqual(f["active_schedules"], 2)
        self.assertEqual(self.svc.toggle_active(self.ctx["admin"], IP, str(S_CARGA), f["version"])["active"], "N")
        self.assertIn("agendamentos ativos afetados: 2", self._audits("DEACTIVATE")[0]["detail"])
        with self.assertRaises(RepoConflict):
            self.svc.toggle_active(self.ctx["admin"], IP, str(S_CARGA), f["version"])

    def test_formulario_sem_pastas_base(self):
        f = self.svc.form(self.ctx["admin"])
        for key in ("pasta_base", "pastas", "base_exibicao"):
            self.assertNotIn(key, f)
        # CR-023: o seed do FAKE cadastra os scripts com caminho relativo a pasta base do agente.
        self.assertEqual(self.svc.form(self.ctx["gestor"], str(S_CARGA))["path_file"], "carga_diaria.py")


@_SKIP_ROOT
class TestSortOrder(_Base):
    """CR-041: campo Ordem de exibicao (sort_order) no cadastro."""

    def test_em_branco_vale_100_e_entra_na_auditoria(self):
        self.assertEqual(self.svc.form(self.ctx["admin"])["sort_order"], 100)
        sid, errors, _ = self._insert(sort_order="")
        self.assertEqual(errors, {})
        self.assertEqual(self.catalog.scripts_get(sid)["sort_order"], 100)
        self.assertIn("sort_order: 100", self._audits("CREATE")[0]["detail"])
        sid2, errors, _ = self._insert(name="Outro", sort_order="0")
        self.assertEqual((errors, self.catalog.scripts_get(sid2)["sort_order"]), ({}, 0))

    def test_fora_da_faixa_recusado_sem_gravar(self):
        for value in ("-1", "100000", "x", "1.5"):
            sid, errors, _ = self._insert(sort_order=value)
            self.assertIsNone(sid, value)
            self.assertEqual(errors.get("sort_order"), scr_mod.MSG_SORT_ORDER, value)
        self.assertEqual(scr_mod.MSG_SORT_ORDER,
                         u"Informe um número de 0 a 99999, ou deixe em branco para o padrão (100).")

    def test_edicao_muda_versao_audita_e_desativar_preserva(self):
        before = self.svc.form(self.ctx["admin"], str(S_CARGA))
        self.assertEqual(before["sort_order"], 100)
        _sid, errors, _ = self._edit(S_CARGA, sort_order="20")
        self.assertEqual(errors, {})
        after = self.svc.form(self.ctx["admin"], str(S_CARGA))
        self.assertEqual(after["sort_order"], 20)
        self.assertNotEqual(after["version"], before["version"])
        self.assertIn("sort_order: 100 -> 20", self._audits("UPDATE")[0]["detail"])
        self.svc.toggle_active(self.ctx["admin"], IP, str(S_CARGA), after["version"])
        self.assertEqual(self.catalog.scripts_get(S_CARGA)["sort_order"], 20)

    def test_ck_no_repositorio(self):
        with self.assertRaises(RepoViolation) as cm:
            self.catalog.scripts_update(S_CARGA, {"sort_order": 100000}, actor="admin")
        self.assertEqual(cm.exception.constraint, "ck_tbsss_scr_sort")
        self.assertEqual(scr_mod._FIELD_BY_CONSTRAINT["ck_tbsss_scr_sort"],
                         ("sort_order", scr_mod.MSG_SORT_ORDER))


@_SKIP_ROOT
class TestHomologation(_Base):

    def test_homologacao_com_auditoria_e_inativo(self):
        screen = self.svc.homologation(self.ctx["admin"], str(S_CARGA))
        names = [a["name"] for a in screen["environments"]]
        self.assertNotIn("DESENV", names)
        diff, errors = self.svc.save_homologation(self.ctx["admin"], IP, str(S_CARGA), [str(AMB_PROD)], screen["version"])
        self.assertEqual(errors, {})
        self.assertIn("-HOMOLOGACAO", diff)
        self.assertEqual(self.catalog.homologation_get(S_CARGA), [AMB_PROD])
        self.assertIn(u"homologação:", self._audits("UPDATE")[0]["detail"])
        screen = self.svc.homologation(self.ctx["admin"], str(S_CARGA))
        _diff, errors = self.svc.save_homologation(self.ctx["admin"], IP, str(S_CARGA),
                                                   [str(AMB_PROD), str(AMB_DESENV)], screen["version"])
        self.assertEqual(errors, {GENERAL_FIELD: scr_mod.MSG_HOMOLOG_INACTIVE})

    def test_homologacao_inativa_pode_sair_e_nao_volta(self):
        # CR-003 D9: inativo ja homologado pode ser removido; nunca readicionado.
        self.catalog.homologation_save(S_CARGA, [AMB_PROD, AMB_DESENV], actor="teste")
        screen = self.svc.homologation(self.ctx["admin"], str(S_CARGA))
        dev = [a for a in screen["environments"] if a["name"] == "DESENV"][0]
        self.assertTrue(dev["checked"] and dev["inactive"])
        diff, _ = self.svc.save_homologation(self.ctx["admin"], IP, str(S_CARGA),
                                              [str(AMB_PROD), str(AMB_HML), str(AMB_DESENV)], screen["version"])
        self.assertEqual(diff, "+HOMOLOGACAO")
        self.assertEqual(self.catalog.homologation_get(S_CARGA), [AMB_PROD, AMB_HML, AMB_DESENV])
        screen = self.svc.homologation(self.ctx["admin"], str(S_CARGA))
        diff, _ = self.svc.save_homologation(self.ctx["admin"], IP, str(S_CARGA), [str(AMB_PROD), str(AMB_HML)],
                                              screen["version"])
        self.assertEqual(diff, "-DESENV")
        self.assertEqual(self.catalog.homologation_get(S_CARGA), [AMB_PROD, AMB_HML])
        screen = self.svc.homologation(self.ctx["admin"], str(S_CARGA))
        _d, errors = self.svc.save_homologation(self.ctx["admin"], IP, str(S_CARGA),
                                                [str(AMB_PROD), str(AMB_HML), str(AMB_DESENV)], screen["version"])
        self.assertIn(GENERAL_FIELD, errors)

    def test_conflito_e_ids_invalidos(self):
        screen = self.svc.homologation(self.ctx["admin"], str(S_CARGA))
        self.svc.save_homologation(self.ctx["admin"], IP, str(S_CARGA), [str(AMB_PROD)], screen["version"])
        _d, errors = self.svc.save_homologation(self.ctx["admin"], IP, str(S_CARGA), [], screen["version"])
        self.assertEqual(errors, {GENERAL_FIELD: admin_crud.MSG_CONFLICT})
        screen = self.svc.homologation(self.ctx["admin"], str(S_CARGA))
        for ids in (["x"], ["999"]):
            _d, errors = self.svc.save_homologation(self.ctx["admin"], IP, str(S_CARGA), ids, screen["version"])
            self.assertEqual(errors, {GENERAL_FIELD: scr_mod.MSG_HOMOLOG_INVALID})


@_SKIP_ROOT
class TestLinks(_Base):

    def test_sub_sigiloso_mantido_e_revalidado_e_pode_ser_removido(self):
        # CR-003 P6 (README §6.5).
        screen, items = self._links_json(S_CARGA)
        self.catalog.parameters_update(6, {"validation_regex": "^x$"}, actor="teste")  # documento_cliente: o sub gravado deixa de valer
        _d, errors = self.svc.save_parameters(self.ctx["admin"], IP, str(S_CARGA), json.dumps(items), screen["version"])
        self.assertEqual(errors, {"vinculo_6": scr_mod.MSG_SENSITIVE_INVALID})
        for item in items:
            if item["parameter_id"] == 6:
                item["keep_secret"] = False  # "Remover valor"
        _d, errors = self.svc.save_parameters(self.ctx["admin"], IP, str(S_CARGA), json.dumps(items), screen["version"])
        self.assertEqual(errors, {})
        sub = [v for v in self.catalog.script_params_get(S_CARGA) if v["parameter_id"] == 6][0]["default_value_override"]
        self.assertIsNone(sub)

    def test_detalhe_dos_vinculos_passa_pelo_masking(self):
        from sss.core import masking
        masking.MASKER.register("SEGREDO-DE-INFRA-9")
        screen, items = self._links_json(S_CARGA)
        for item in items:
            if item["parameter_id"] == 1:
                item["default_value_override"] = None
        items.append({"parameter_id": 10, "required": False, "default_value_override": "SEGREDO-DE-INFRA-9"})
        _d, errors = self.svc.save_parameters(self.ctx["admin"], IP, str(S_CARGA), json.dumps(items), screen["version"])
        self.assertEqual(errors, {})
        self.assertNotIn("SEGREDO-DE-INFRA-9", self._audits("UPDATE")[0]["detail"])

    def test_versao_dos_vinculos_nao_deriva_do_sub_sensivel(self):
        # CR-003 P1: o sub sensivel entra na versao pelo marcador, nunca pelo valor.
        v1 = self.svc.parameters(self.ctx["admin"], str(S_CARGA))["version"]
        link = self.catalog.script_params_get(S_CARGA)
        read = [dict((k, v[k]) for k in ("parameter_id", "sort_order", "required", "default_value_override")) for v in link]
        for v in read:
            if v["default_value_override"] == "00011122233":
                v["default_value_override"] = "outro-segredo-456"
        self.catalog.script_params_save(S_CARGA, read, actor="teste")
        screen = self.svc.parameters(self.ctx["admin"], str(S_CARGA))
        self.assertEqual(screen["version"], v1)
        self.assertNotEqual(screen["version"], scr_mod._hash(scr_mod._read_back(self.catalog.script_params_get(S_CARGA))))
        self.assertNotIn("outro-segredo-456", repr(screen))

    def test_renumeracao_e_reordenacao(self):
        screen, items = self._links_json(S_CARGA)
        items.reverse()
        desc, errors = self.svc.save_parameters(self.ctx["admin"], IP, str(S_CARGA), json.dumps(items), screen["version"])
        self.assertEqual(errors, {})
        link = self.catalog.script_params_get(S_CARGA)
        self.assertEqual([v["sort_order"] for v in link], [1, 2, 3, 4, 5])
        self.assertEqual(link[0]["code"], "documento_cliente")
        # Sub sigiloso preservado ("manter") e mascarado na auditoria.
        self.assertEqual(link[0]["default_value_override"], "00011122233")
        detail = self._audits("UPDATE")[0]["detail"]
        self.assertNotIn("00011122233", detail)
        self.assertIn("documento_cliente=****", detail)
        self.assertNotIn("00011122233", repr(self.svc.parameters(self.ctx["admin"], str(S_CARGA))))

    def test_vinculo_duplicado_inexistente_e_json_invalido(self):
        screen, items = self._links_json(S_CARGA)
        for body in (json.dumps(items + [items[0]]), json.dumps(items + [{"parameter_id": 999}]), "{", '{"a": 1}'):
            _d, errors = self.svc.save_parameters(self.ctx["admin"], IP, str(S_CARGA), body, screen["version"])
            self.assertIn(GENERAL_FIELD, errors, body[:30])

    def test_nomeado_com_parametro_sem_flag(self):
        pid = self.catalog.parameters_insert({"code": "sem_flag", "label": "Sem flag", "component_type": "TEXT"}, actor="teste")["id"]
        screen, items = self._links_json(S_CARGA)
        _d, errors = self.svc.save_parameters(self.ctx["admin"], IP, str(S_CARGA),
                                               json.dumps(items + [{"parameter_id": pid}]), screen["version"])
        self.assertIn("sem_flag", errors[GENERAL_FIELD])
        with self.assertRaises(RepoViolation):
            self.catalog.script_params_save(S_CARGA, [{"parameter_id": pid, "sort_order": 1, "required": "N"}], actor="teste")

    def test_nenhum_com_vinculo(self):
        screen = self.svc.parameters(self.ctx["admin"], str(S_CLEANUP))
        _d, errors = self.svc.save_parameters(self.ctx["admin"], IP, str(S_CLEANUP),
                                               json.dumps([{"parameter_id": 1}]), screen["version"])
        self.assertEqual(errors, {GENERAL_FIELD: scr_mod.MSG_LINK_NONE})
        # Parametro sensivel sem flag e aceito em script NONE e NAMED.
        sens_id = self.catalog.parameters_insert(
            {"code": "tok_api", "label": "Token", "component_type": "TEXT", "sensitive": "Y"},
            actor="teste",
        )["id"]
        desc, errors = self.svc.save_parameters(
            self.ctx["admin"], IP, str(S_CLEANUP),
            json.dumps([{"parameter_id": sens_id}]), screen["version"],
        )
        self.assertEqual(errors, {})
        self.assertEqual(desc, "tok_api")
        r = self.svc.preview(self.ctx["admin"], str(S_CLEANUP))
        self.assertEqual(
            r["argv"],
            [self.catalog.scripts_get(S_CLEANUP)["interpreter"], self.catalog.scripts_get(S_CLEANUP)["path_file"]],
        )

    def test_nomeado_aceita_sensivel_sem_flag(self):
        sens_id = self.catalog.parameters_insert(
            {"code": "tok_nomeado", "label": "Token", "component_type": "TEXT", "sensitive": "Y"},
            actor="teste",
        )["id"]
        screen, items = self._links_json(S_CARGA)
        _d, errors = self.svc.save_parameters(
            self.ctx["admin"], IP, str(S_CARGA),
            json.dumps(items + [{"parameter_id": sens_id}]), screen["version"],
        )
        self.assertEqual(errors, {})

    def test_valor_padrao_sub_validado_e_inativo_rejeitado(self):
        screen, items = self._links_json(S_CARGA)
        items[0]["default_value_override"] = "31/12/2026"  # data_ref e DATE
        _d, errors = self.svc.save_parameters(self.ctx["admin"], IP, str(S_CARGA), json.dumps(items), screen["version"])
        self.assertIn("vinculo_1", errors)
        pid = self.catalog.parameters_insert({"code": "inativo_x", "label": "X", "component_type": "TEXT",
                                                "param_flag": "--x", "active": "N"}, actor="teste")["id"]
        screen, items = self._links_json(S_CARGA)
        _d, errors = self.svc.save_parameters(self.ctx["admin"], IP, str(S_CARGA),
                                               json.dumps(items + [{"parameter_id": pid}]), screen["version"])
        self.assertIn("inativo", errors[GENERAL_FIELD])

    def test_conflito_de_vinculos(self):
        screen, items = self._links_json(S_CARGA)
        self.svc.save_parameters(self.ctx["admin"], IP, str(S_CARGA), json.dumps(items[:-1]), screen["version"])
        _d, errors = self.svc.save_parameters(self.ctx["admin"], IP, str(S_CARGA), json.dumps(items), screen["version"])
        self.assertEqual(errors, {GENERAL_FIELD: admin_crud.MSG_CONFLICT})


@_SKIP_ROOT
class TestPreview(_Base):

    def test_previa_do_seed_gera_argv_esperado_e_mascara_sensivel(self):
        r = self.svc.preview(self.ctx["admin"], str(S_CARGA))
        real = "carga_diaria.py"  # CR-023: relativo, como foi cadastrado
        self.assertEqual((r["errors"], r["warning"]), ({}, None))
        self.assertEqual(r["argv"], ["python3", real, "--data-ref", "2026-10-14", "-n", "5000",
                                     "--modo", "REAL", "--verbose"])

    def test_previa_no_cadastro_mostra_o_caminho_e_reflete_edicao(self):
        # CR-005 R-f: no cadastro (MANAGE_SCRIPTS) o caminho aparece inteiro, porque e o que o usuario cadastra.
        _screen, items = self._links_json(S_CARGA)
        r = self.svc.preview(self.ctx["gestor"], str(S_CARGA), json.dumps(items[:1]))
        self.assertEqual(r["argv"], ["python3", "carga_diaria.py", "--data-ref", "2026-10-14"])

    def test_acesso_negado_e_nao_encontrado(self):
        for call in (lambda c: self.svc.list(c, {}, 1, 20), lambda c: self.svc.homologation(c, "1"),
                        lambda c: self.svc.parameters(c, "1"), lambda c: self.svc.preview(c, "1")):
            with self.assertRaises(AccessDenied):
                call(self.ctx["op.prod"])
        with self.assertRaises(RepoNotFound):
            self.svc.form(self.ctx["admin"], "999")

    def test_lista_com_homologados_e_parametros(self):
        page = self.svc.list(self.ctx["admin"], {"interpreter": "python3"}, 1, 20)
        load = [s for s in page["items"] if s["name"] == "carga_diaria"][0]
        self.assertEqual(load["param_count"], 5)
        self.assertIn("PRODUCAO", load["homologated_environments"])
        self.assertTrue(all(s["interpreter"] == "python3" for s in page["items"]))
        self.assertEqual(scr_mod.normalize_filters({"interpreter": "/bin/ls", "active": "Y"}), {"active": "Y"})
        self.assertEqual(scr_mod.normalize_filters({"interpreter": "POWERSHELL"}), {})


class TestQueuedWarning(_Base):
    """CR-018a: trocar o arquivo ou o interpretador avisa sobre os tickets na fila criados antes."""

    def setUp(self):
        super(TestQueuedWarning, self).setUp()
        self.tickets = repo_factory.get("tickets")
        self.svc = AdminScriptsService(self.catalog, repo_factory.get("schedules"), self.log,
                                       lambda: NOW, tickets=self.tickets)
        self.pending = self.tickets.create({"script_id": 1, "environment": "HOMOLOGACAO", "requested_by": "admin",
                                            "status": "PENDING", "priority": 2, "submitted_params": "{}"})

    def test_trocar_o_arquivo_avisa_os_tickets_na_fila(self):
        _id, errors, warning = self._edit(1, path_file=self._p("sub/interno.sh"))
        self.assertEqual(errors, {})
        self.assertIn(u"#%d" % self.pending, warning)
        self.assertIn(u"vão ser recusados na hora de rodar", warning)

    def test_vinculos_salvos_avisam_as_regras_que_vao_pausar(self):
        class _Rules(object):
            asked = []

            def active_rules(self, ids):
                self.asked.append(sorted(ids))
                return [{"id": 7, "name": "R7"}, {"id": 8, "name": "R8"}]

            def rules_at_risk(self, ids):
                return [{"id": 7, "name": "R7", "reason": u"Parâmetros inválidos"}]
        svc = AdminScriptsService(self.catalog, repo_factory.get("schedules"), self.log, lambda: NOW,
                                  rules=_Rules())
        text = svc.rules_warning(self.ctx["admin"], "1")
        self.assertIn(u"1 de 2 regra(s)", text)
        self.assertEqual(_Rules.asked, [[1]])
        self.assertIsNone(self.svc.rules_warning(self.ctx["admin"], "1"))

    def test_outra_mudanca_nao_avisa(self):
        _id, errors, warning = self._edit(1, description=u"Outra descrição")
        self.assertEqual((errors, warning), ({}, None))


class TestNoHashAndLink(_Base):
    """CR-011: o cadastro nao calcula nem registra hash do arquivo, e o caminho pode ter link simbolico."""

    def test_inclusao_e_edicao_nao_registram_hash(self):
        sid, errors, _a = self._insert(path_file=self._p("novo.py"), sha256_informado="0" * 64,
                                       registrar_conteudo_atual="1")
        self.assertEqual(errors, {})
        self.assertIsNone(self.catalog.scripts_get(sid).get("sha256_homologado"))
        self.assertEqual(self._edit(sid, description="nova", registrar_conteudo_atual="1")[1], {})
        self.assertIsNone(self.catalog.scripts_get(sid).get("sha256_homologado"))
        self.assertNotIn("sha256_homologado", self.svc.form(self.ctx["admin"], str(sid)))
        for aud in self._audits("CREATE") + self._audits("UPDATE"):
            self.assertNotIn("sha256", aud["detail"])

    def test_caminho_com_link_simbolico_e_aceito(self):
        os.chmod(self.base, 0o755)
        link = self._p("atalho.py")
        os.symlink(self._p("novo.py"), link)
        os.chmod(self.base, 0o555)
        sid, errors, warning = self._insert(path_file=link)
        self.assertEqual((errors, warning), ({}, None))
        self.assertEqual(self.catalog.scripts_get(sid)["path_file"], link, "fica o caminho cadastrado")

    def test_link_para_pasta_do_sistema_e_recusado(self):
        os.chmod(self.base, 0o755)
        link = self._p("atalho_sistema.py")
        os.symlink("/etc/hostname", link)
        os.chmod(self.base, 0o555)
        _sid, errors, _a = self._insert(path_file=link)
        self.assertEqual(errors, {"path_file": scr_mod.PATH_MESSAGES[path_guard.Code.SYSTEM_DIR]})


@_SKIP_ROOT
class TestScriptProfiles(_Base):

    def test_form_exibe_selecao_de_perfis(self):
        f = self.svc.form(self.ctx["admin"], str(S_CARGA))
        self.assertIn("profiles_selection", f)
        self.assertTrue(len(f["profiles_selection"]) > 0)
        checked = [p["name"] for p in f["profiles_selection"] if p["checked"]]
        self.assertTrue(len(checked) > 0)

    def test_associacao_e_desassociacao_de_perfis_ao_salvar(self):
        rbac = repo_factory.get("rbac")
        f = self.svc.form(self.ctx["admin"], str(S_CARGA))
        data = dict((c, "" if f[c] is None else str(f[c])) for c in scr_mod.EDITABLE_FIELDS)
        data["version"] = f["version"]

        # Associa apenas perfil 1 e 2
        sid, errors, _w = self.svc.save(self.ctx["admin"], IP, str(S_CARGA), data,
                                         profile_ids=["1", "2"])
        self.assertEqual(errors, {})
        linked = rbac.script_profiles_get(S_CARGA)
        self.assertEqual(linked, [1, 2])

        # Desassocia perfil 2 e associa perfil 3
        f = self.svc.form(self.ctx["admin"], str(S_CARGA))
        data["version"] = f["version"]
        sid, errors, _w = self.svc.save(self.ctx["admin"], IP, str(S_CARGA), data,
                                         profile_ids=["1", "3"])
        self.assertEqual(errors, {})
        linked = rbac.script_profiles_get(S_CARGA)
        self.assertEqual(linked, [1, 3])

        # Confere auditoria com diff de perfis
        audits = self._audits("UPDATE")
        prof_audits = [a for a in audits if "perfis:" in a["detail"]]
        self.assertTrue(len(prof_audits) > 0)

    def test_form_exibe_selecao_de_ambientes(self):
        f = self.svc.form(self.ctx["admin"], str(S_CARGA))
        self.assertIn("environments_selection", f)
        self.assertTrue(len(f["environments_selection"]) > 0)
        checked = [a["name"] for a in f["environments_selection"] if a["checked"]]
        self.assertTrue(len(checked) > 0)

    def test_associacao_e_desassociacao_de_ambientes_ao_salvar(self):
        f = self.svc.form(self.ctx["admin"], str(S_CARGA))
        data = dict((c, "" if f[c] is None else str(f[c])) for c in scr_mod.EDITABLE_FIELDS)
        data["version"] = f["version"]

        # Associa apenas AMB_PROD
        sid, errors, _w = self.svc.save(self.ctx["admin"], IP, str(S_CARGA), data,
                                         environment_ids=[str(AMB_PROD)])
        self.assertEqual(errors, {})
        linked = self.catalog.homologation_get(S_CARGA)
        self.assertEqual(linked, [AMB_PROD])

        # Desassocia AMB_PROD e associa AMB_HML
        f = self.svc.form(self.ctx["admin"], str(S_CARGA))
        data["version"] = f["version"]
        sid, errors, _w = self.svc.save(self.ctx["admin"], IP, str(S_CARGA), data,
                                         environment_ids=[str(AMB_HML)])
        self.assertEqual(errors, {})
        linked = self.catalog.homologation_get(S_CARGA)
        self.assertEqual(linked, [AMB_HML])

        # Confere auditoria com diff de homologacao
        audits = self._audits("UPDATE")
        env_audits = [a for a in audits if "homologação:" in a["detail"]]
        self.assertTrue(len(env_audits) > 0)


@_SKIP_ROOT
class TestScriptParametersInForm(_Base):

    def test_form_exibe_selecao_de_parametros(self):
        f = self.svc.form(self.ctx["admin"], str(S_CARGA))
        self.assertIn("parameters_links", f)
        self.assertIn("parameters_available", f)
        self.assertIn("parameters_version", f)
        self.assertTrue(len(f["parameters_available"]) > 0)

    def test_associacao_e_desassociacao_de_parametros_ao_salvar(self):
        import json
        f = self.svc.form(self.ctx["admin"], str(S_CARGA))
        data = dict((c, "" if f[c] is None else str(f[c])) for c in scr_mod.EDITABLE_FIELDS)
        data["version"] = f["version"]

        # Vincula 1 parametro
        p_id = f["parameters_available"][0]["id"]
        links_data = [{"parameter_id": p_id, "required": True, "default_value_override": ""}]
        sid, errors, _w = self.svc.save(self.ctx["admin"], IP, str(S_CARGA), data,
                                         links_json=json.dumps(links_data),
                                         parameters_version=f["parameters_version"])
        self.assertEqual(errors, {})
        current = self.catalog.script_params_get(S_CARGA)
        self.assertEqual(len(current), 1)
        self.assertEqual(current[0]["parameter_id"], p_id)
        self.assertEqual(current[0]["required"], "Y")

        # Limpa parametros (passando lista vazia)
        f = self.svc.form(self.ctx["admin"], str(S_CARGA))
        data["version"] = f["version"]
        sid, errors, _w = self.svc.save(self.ctx["admin"], IP, str(S_CARGA), data,
                                         links_json="[]",
                                         parameters_version=f["parameters_version"])
        self.assertEqual(errors, {})
        current = self.catalog.script_params_get(S_CARGA)
        self.assertEqual(len(current), 0)

    def test_salvar_script_conflito_versao_parametros(self):
        f = self.svc.form(self.ctx["admin"], str(S_CARGA))
        data = dict((c, "" if f[c] is None else str(f[c])) for c in scr_mod.EDITABLE_FIELDS)
        data["version"] = f["version"]

        sid, errors, _w = self.svc.save(self.ctx["admin"], IP, str(S_CARGA), data,
                                         links_json="[]",
                                         parameters_version="versao_invalida_conflito")
        self.assertIn(admin_crud.GENERAL_FIELD, errors)
        self.assertEqual(errors[admin_crud.GENERAL_FIELD], admin_crud.MSG_CONFLICT)


@_SKIP_ROOT
class TestScriptUploadDirDecoupled(_Base):
    """Confirma que scripts nao criam, bloqueiam nem sincronizam diretorios de Upload."""

    def setUp(self):
        super(TestScriptUploadDirDecoupled, self).setUp()
        self.shared_base = os.path.realpath(tempfile.mkdtemp(prefix="sss_scr_upl_"))
        self.addCleanup(shutil.rmtree, self.shared_base, True)
        self.upload_dirs = repo_factory.get("upload_dirs")
        self.svc = AdminScriptsService(
            self.catalog,
            repo_factory.get("schedules"),
            self.log,
            lambda: NOW,
            rbac=repo_factory.get("rbac"),
        )

    def test_sem_helper_automatico_de_codigo_upload(self):
        self.assertFalse(hasattr(scr_mod, "script_upload_code"))
        self.assertFalse(hasattr(scr_mod, "UPLOAD_DIR_PREFIX"))

    def test_cadastro_nao_cria_upload_dir_nem_bloqueia_colisao(self):
        long_name = "processamento_fiscal_mensal_notas_eletronicas.py"
        expected_code = "SSS_ENTRADA_PROCESSAMENTO_FISCAL_MENSAL_NOTAS_ELETRONICAS"
        sid, errors, warning = self._insert(name=long_name, path_file="operacional/" + long_name)
        self.assertEqual(errors, {})
        self.assertIsNotNone(sid)
        self.assertIsNone(warning)
        self.assertIsNone(self.upload_dirs.get_by_code(expected_code))
        self.assertEqual(os.listdir(self.shared_base), [])

        # Outro nome com mesmo stem (sem .py) nao sofre bloqueio de colisao de Upload
        sid2, errs2, _w2 = self._insert(
            name="processamento_fiscal_mensal_notas_eletronicas",
            path_file="operacional/outro.py",
        )
        self.assertEqual(errs2, {})
        self.assertIsNotNone(sid2)

        # Diretorio manual pre-existente com codigo SSS_ENTRADA_* nao bloqueia cadastro
        manual_dir = os.path.join(self.shared_base, "manual")
        os.mkdir(manual_dir, 0o750)
        self.upload_dirs.insert({
            "code": "SSS_ENTRADA_JA_EXISTE",
            "name": "Manual",
            "path": manual_dir,
            "allow_upload": "Y",
            "allow_download": "Y",
            "allow_delete": "N",
            "active": "Y",
        }, actor="admin")
        sid3, errs3, _w3 = self._insert(name="ja_existe.sh", path_file="operacional/ja.sh")
        self.assertEqual(errs3, {})
        self.assertIsNotNone(sid3)
        self.assertEqual(self.upload_dirs.get_by_code("SSS_ENTRADA_JA_EXISTE")["active"], "Y")

        # Arquivo regular em shared_base nao bloqueia o cadastro do script
        colisao_arq = os.path.join(self.shared_base, "sss_entrada_colisao_disco")
        with open(colisao_arq, "w") as handle:
            handle.write("nao sou pasta\n")
        sid4, errs4, _w4 = self._insert(name="colisao_disco.py", path_file="operacional/c.py")
        self.assertEqual(errs4, {})
        self.assertIsNotNone(sid4)

    def test_alteracao_renomeacao_e_toggle_nao_alteram_upload_dirs(self):
        manual_dir = os.path.join(self.shared_base, "carga_manual")
        os.mkdir(manual_dir, 0o750)
        self.upload_dirs.insert({
            "code": "SSS_ENTRADA_CARGA_DIARIA",
            "name": "Manual Carga",
            "path": manual_dir,
            "allow_upload": "Y",
            "allow_download": "Y",
            "allow_delete": "N",
            "active": "Y",
        }, actor="admin")

        _sid, errors, _w = self._edit(S_CARGA, description="Descricao atualizada")
        self.assertEqual(errors, {})
        self.assertEqual(self.upload_dirs.get_by_code("SSS_ENTRADA_CARGA_DIARIA")["active"], "Y")

        # Desativar e reativar script mantem diretorio de Upload inalterado
        ver = self.svc.form(self.ctx["admin"], str(S_CARGA))["version"]
        self.svc.toggle_active(self.ctx["admin"], IP, str(S_CARGA), ver)
        self.assertEqual(self.upload_dirs.get_by_code("SSS_ENTRADA_CARGA_DIARIA")["active"], "Y")

        ver2 = self.svc.form(self.ctx["admin"], str(S_CARGA))["version"]
        self.svc.toggle_active(self.ctx["admin"], IP, str(S_CARGA), ver2)
        self.assertEqual(self.upload_dirs.get_by_code("SSS_ENTRADA_CARGA_DIARIA")["active"], "Y")

        # Renomear script nao desativa o anterior nem cria novo diretorio de Upload
        _sid2, errors_ren, _w2 = self._edit(S_CARGA, name="carga_diaria_v2.py")
        self.assertEqual(errors_ren, {})
        self.assertEqual(self.upload_dirs.get_by_code("SSS_ENTRADA_CARGA_DIARIA")["active"], "Y")
        self.assertIsNone(self.upload_dirs.get_by_code("SSS_ENTRADA_CARGA_DIARIA_V2"))


@_SKIP_ROOT
class TestScriptInputDir(_Base):
    """Cobre criacao idempotente de <input_base_dir>/script_<id>/ sem tocar em upload_dirs."""

    def setUp(self):
        super(TestScriptInputDir, self).setUp()
        self.input_base = os.path.realpath(tempfile.mkdtemp(prefix="sss_scr_in_"))
        self.addCleanup(shutil.rmtree, self.input_base, True)
        self.upload_dirs = repo_factory.get("upload_dirs")
        self.svc = AdminScriptsService(
            self.catalog,
            repo_factory.get("schedules"),
            self.log,
            lambda: NOW,
            tickets=repo_factory.get("tickets"),
            rbac=repo_factory.get("rbac"),
            input_base_dir=self.input_base,
        )

    def test_form_retorna_dados_de_diretorio_na_edicao_e_none_na_inclusao(self):
        f_new = self.svc.form(self.ctx["admin"])
        self.assertIsNone(f_new["id"])
        self.assertIsNone(f_new["input_dir_name"])
        self.assertIsNone(f_new["input_dir_path"])

        f_edit = self.svc.form(self.ctx["admin"], str(S_CARGA))
        self.assertEqual(f_edit["id"], S_CARGA)
        self.assertEqual(f_edit["input_dir_name"], "script_%d" % S_CARGA)
        self.assertEqual(
            f_edit["input_dir_path"],
            os.path.join(self.input_base, "script_%d" % S_CARGA),
        )

    def test_inclusao_e_edicao_criam_script_id_idempotente_sem_upload_dirs(self):
        before_total = self.upload_dirs.list(page=1, size=50)["total"]
        sid, errors, warning = self._insert(
            name="entrada_exclusiva.py",
            path_file="operacional/entrada_exclusiva.py",
        )
        self.assertEqual(errors, {})
        self.assertIsNone(warning)
        self.assertIsNotNone(sid)
        expected_dir = os.path.join(self.input_base, "script_%d" % sid)
        self.assertTrue(os.path.isdir(expected_dir))
        self.assertEqual(stat.S_IMODE(os.stat(expected_dir).st_mode), 0o750)
        self.assertEqual(self.upload_dirs.list(page=1, size=50)["total"], before_total)

        # Script pre-existente sem pasta ganha script_<id> ao editar (e 2a edicao e idempotente).
        pre_dir = os.path.join(self.input_base, "script_%d" % S_CARGA)
        self.assertFalse(os.path.exists(pre_dir))
        _sid2, errs2, warn2 = self._edit(S_CARGA, description="Editado com pasta de entrada")
        self.assertEqual(errs2, {})
        self.assertIsNone(warn2)
        self.assertTrue(os.path.isdir(pre_dir))
        _sid3, errs3, warn3 = self._edit(S_CARGA, description="Segunda edicao")
        self.assertEqual(errs3, {})
        self.assertIsNone(warn3)
        self.assertTrue(os.path.isdir(pre_dir))
        self.assertEqual(self.upload_dirs.list(page=1, size=50)["total"], before_total)

    def test_falha_no_disco_gera_aviso_sem_derrubar_commit(self):
        from unittest import mock  # pylint: disable=import-outside-toplevel
        from sss.platform import input_area  # pylint: disable=import-outside-toplevel

        with mock.patch.object(
            input_area, "ensure_script_input_dir", side_effect=OSError(13, "Permission denied")
        ):
            sid, errors, warning = self._insert(
                name="falha_disco_ok.py",
                path_file="operacional/falha_disco_ok.py",
            )
        self.assertEqual(errors, {})
        self.assertIsNotNone(sid)
        self.assertEqual(self.catalog.scripts_get(sid)["name"], "falha_disco_ok.py")
        self.assertIsNotNone(warning)
        self.assertIn("script_%d" % sid, warning)
        self.assertNotIn("Permission denied", warning)

        # Na edicao com erro de disco e ticket PENDING na fila, preserva os dois avisos.
        self.catalog.homologation_save(sid, [1], actor="teste")
        repo_factory.get("tickets").create({
            "script_id": sid, "environment": "HOMOLOGACAO", "status": "PENDING",
            "requested_by": "admin", "priority": 2, "submitted_params": "{}",
        })
        with mock.patch.object(
            input_area,
            "ensure_script_input_dir",
            side_effect=input_area.InputAreaError("symlink proibido"),
        ):
            _sid2, errs2, warn2 = self._edit(sid, path_file="operacional/falha_disco_ok_v2.py")
        self.assertEqual(errs2, {})
        self.assertIsNotNone(warn2)
        self.assertIn("ticket(s) na fila", warn2)
        self.assertIn("script_%d" % sid, warn2)
        self.assertNotIn("symlink proibido", warn2)


if __name__ == "__main__":
    unittest.main()
