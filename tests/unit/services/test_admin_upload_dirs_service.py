# -*- coding: utf-8 -*-
"""Testes unitarios de sss.services.admin_upload_dirs_service (Fase 2)."""
from tests.support import _testenv  # noqa: F401

import logging
import os
import shutil
import tempfile
import unittest
from unittest import mock

from sss.core import rbac
from sss.core import security
from sss.persistence import repo_factory
from sss.persistence.repo_errors import RepoConflict, RepoViolation
from sss.services import admin_crud
from sss.services import admin_upload_dirs_service as svc_mod


def _ctx(features=("MANAGE_UPLOAD_DIRS",), is_admin="N", login="admin"):
    return rbac.user_context({
        "user_id": 1, "login": login, "profile_id": 1,
        "active_user": "Y", "active_profile": "Y", "is_admin": is_admin,
        "perm_version": 1, "features": list(features), "environments": [], "scripts": [],
    })


class TestAdminUploadDirsService(unittest.TestCase):
    """Cobre RBAC, validacao de CODE, existencia fisica, permissoes SO e concorrencia."""

    def setUp(self) -> None:
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="sss_adm_upl_"))
        self.shared_base = os.path.join(self.root, "shared")
        os.mkdir(self.shared_base, 0o750)
        self.dir_abs = os.path.join(self.root, "externo")
        os.mkdir(self.dir_abs, 0o750)
        self.dir_rel = os.path.join(self.shared_base, "lote_fiscal")
        os.mkdir(self.dir_rel, 0o750)
        p_iter = mock.patch.object(security, "ITERATIONS", 1000)
        p_iter.start()
        self.addCleanup(p_iter.stop)
        p_env = mock.patch.dict(os.environ, {repo_factory.ENV_DEV_PASSWORD: "senha-dev-teste-123"})
        p_env.start()
        self.addCleanup(p_env.stop)
        repo_factory.configure({"app": {"data_backend": "FAKE"}})
        repo_factory.reset_singletons()
        self.addCleanup(repo_factory.reset_singletons)
        self.addCleanup(repo_factory.configure, None)
        self.repo = repo_factory.get("upload_dirs")
        self.svc = svc_mod.AdminUploadDirsService(
            self.repo, self.shared_base, logging.getLogger("test_adm_upl")
        )

    def tearDown(self) -> None:
        for base, dirs, _files in os.walk(self.root):
            for name in dirs:
                try:
                    os.chmod(os.path.join(base, name), 0o750)
                except OSError:
                    pass
        shutil.rmtree(self.root, ignore_errors=True)

    def test_rbac_bloqueia_sem_manage_upload_dirs(self) -> None:
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.list(_ctx(features=("UPLOAD_ACCESS",)), {}, 1, 20)
        with self.assertRaises(admin_crud.AccessDenied):
            self.svc.save(_ctx(features=()), "127.0.0.1", {})

    def test_validacao_code_path_inexistente_e_permissoes_so(self) -> None:
        ctx = _ctx()
        saved, errs = self.svc.save(ctx, "127.0.0.1", {
            "code": "1_ruim", "name": "", "path": os.path.join(self.root, "nao_existe"),
            "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
        })
        self.assertIsNone(saved)
        self.assertIn("code", errs)
        self.assertIn("name", errs)
        self.assertIn("path", errs)

        if os.geteuid() != 0:
            ro = os.path.join(self.root, "somente_leitura")
            os.mkdir(ro, 0o550)
            saved_ro, errs_ro = self.svc.save(ctx, "127.0.0.1", {
                "code": "PASTA_RO", "name": "Somente Leitura", "path": ro,
                "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
            })
            self.assertIsNone(saved_ro)
            self.assertIn("permissão de escrita", errs_ro["path"])

            saved_ok, errs_ok = self.svc.save(ctx, "127.0.0.1", {
                "code": "PASTA_RO", "name": "Somente Leitura", "path": ro,
                "allow_upload": "N", "allow_download": "Y", "allow_delete": "N",
            })
            self.assertIsNotNone(saved_ok)
            self.assertEqual(errs_ok, {})

    def test_resolve_path_relativo_e_absoluto_edicao_e_concorrencia(self) -> None:
        ctx = _ctx()
        saved, errs = self.svc.save(ctx, "127.0.0.1", {
            "code": "lote_rel", "name": "Lote Relativo", "path": "lote_fiscal",
            "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
        })
        self.assertEqual(errs, {})
        assert saved is not None
        self.assertEqual(saved["code"], "LOTE_REL")
        self.assertEqual(saved["path"], self.dir_rel)

        # Duplicado
        dup, dup_errs = self.svc.save(ctx, "127.0.0.1", {
            "code": "LOTE_REL", "name": "Outro", "path": self.dir_abs,
            "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
        })
        self.assertIsNone(dup)
        self.assertIn("code", dup_errs)

        # Concorrencia otimista na edicao
        form_data = self.svc.form(ctx, saved["id"])
        stale, stale_errs = self.svc.save(ctx, "127.0.0.1", {
            "code": "LOTE_REL", "name": "Atualizado", "path": self.dir_abs,
            "allow_upload": "Y", "allow_download": "Y", "allow_delete": "Y",
            "active": "Y", "version": "errada",
        }, dir_id=saved["id"])
        self.assertIsNone(stale)
        self.assertIn(admin_crud.GENERAL_FIELD, stale_errs)

        upd, upd_errs = self.svc.save(ctx, "127.0.0.1", {
            "code": "LOTE_REL", "name": "Atualizado", "path": self.dir_abs,
            "allow_upload": "Y", "allow_download": "Y", "allow_delete": "Y",
            "active": "Y", "version": form_data["version"],
        }, dir_id=saved["id"])
        self.assertEqual(upd_errs, {})
        assert upd is not None
        self.assertEqual(upd["path"], self.dir_abs)
        self.assertEqual(upd["allow_delete"], "Y")

    def test_bloqueia_caminho_restrito_e_aceita_symlink_e_code_longo(self) -> None:
        ctx = _ctx()
        bad, errs = self.svc.save(ctx, "127.0.0.1", {
            "code": "SISTEMA_ETC", "name": "Proibido", "path": "/etc",
            "allow_upload": "N", "allow_download": "Y", "allow_delete": "N",
        })
        self.assertIsNone(bad)
        self.assertIn("restrito", errs.get("path", ""))

        link_ok = os.path.join(self.shared_base, "atalho_valido")
        os.symlink(self.dir_abs, link_ok)
        long_code = "SSS_ENTRADA_PROCESSAMENTO_MENSAL_NOTAS_FISCAIS_ESTADUAIS"
        saved, errs_ok = self.svc.save(ctx, "127.0.0.1", {
            "code": long_code, "name": "Via Symlink", "path": "atalho_valido",
            "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
        })
        self.assertEqual(errs_ok, {})
        assert saved is not None
        self.assertEqual(saved["code"], long_code)
        self.assertEqual(saved["path"], link_ok)

    def test_confirmacao_e_criacao_automatica_de_diretorio_inexistente(self) -> None:
        ctx = _ctx()
        nova_pasta = os.path.join(self.shared_base, "nova_remessa", "2026")
        self.assertFalse(os.path.exists(nova_pasta))

        # 1a tentativa sem confirmacao: nao cria pasta nem grava no banco; pede confirmacao
        saved1, errs1 = self.svc.save(ctx, "127.0.0.1", {
            "code": "REMESSA_NOVA", "name": "Remessa Nova", "path": "nova_remessa/2026",
            "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
        })
        self.assertIsNone(saved1)
        self.assertEqual(errs1, {svc_mod.CONFIRM_CREATE_FIELD: nova_pasta})
        self.assertFalse(os.path.exists(nova_pasta))
        self.assertIsNone(self.repo.get_by_code("REMESSA_NOVA"))

        # Alterou o path depois do aviso (confirm_path divergente): pede nova confirmacao
        outra_pasta = os.path.join(self.shared_base, "outra_remessa")
        saved_diff, errs_diff = self.svc.save(ctx, "127.0.0.1", {
            "code": "REMESSA_NOVA", "name": "Remessa Nova", "path": "outra_remessa",
            "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
            "confirm_create": "Y", "confirm_path": nova_pasta,
        })
        self.assertIsNone(saved_diff)
        self.assertEqual(errs_diff, {svc_mod.CONFIRM_CREATE_FIELD: outra_pasta})
        self.assertFalse(os.path.exists(outra_pasta))

        # 2a tentativa confirmada com o mesmo caminho: cria a pasta em disco e grava no banco
        saved2, errs2 = self.svc.save(ctx, "127.0.0.1", {
            "code": "REMESSA_NOVA", "name": "Remessa Nova", "path": "nova_remessa/2026",
            "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
            "confirm_create": "Y", "confirm_path": nova_pasta,
        })
        self.assertEqual(errs2, {})
        assert saved2 is not None
        self.assertTrue(saved2.get("dir_created"))
        self.assertTrue(os.path.isdir(nova_pasta))
        self.assertEqual(saved2["path"], nova_pasta)

        # Caminho proibido inexistente nunca oferece criacao
        bad_sys, errs_sys = self.svc.save(ctx, "127.0.0.1", {
            "code": "SYS_NOVO", "name": "Proibido", "path": "/etc/pasta_proibida_sss",
            "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
        })
        self.assertIsNone(bad_sys)
        self.assertNotIn(svc_mod.CONFIRM_CREATE_FIELD, errs_sys)
        self.assertIn("restrito", errs_sys.get("path", ""))

        # Codigo duplicado nunca cria pasta orfa no disco
        orfa = os.path.join(self.shared_base, "pasta_orfa_dup")
        bad_dup, errs_dup = self.svc.save(ctx, "127.0.0.1", {
            "code": "REMESSA_NOVA", "name": "Dup", "path": "pasta_orfa_dup",
            "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
            "confirm_create": "Y", "confirm_path": orfa,
        })
        self.assertIsNone(bad_dup)
        self.assertIn("code", errs_dup)
        self.assertFalse(os.path.exists(orfa))

        # Se o banco recusar na ultima etapa (ex.: race de UK), desfaz a pasta criada no disco
        rollback_dir = os.path.join(self.shared_base, "rollback_pai", "sub_r")
        with mock.patch.object(
            self.repo, "insert", side_effect=RepoViolation("dup", constraint="uk_tbsss_upl_code")
        ):
            bad_race, errs_race = self.svc.save(ctx, "127.0.0.1", {
                "code": "RACE_DUP", "name": "Race", "path": "rollback_pai/sub_r",
                "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
                "confirm_create": "Y", "confirm_path": rollback_dir,
            })
        self.assertIsNone(bad_race)
        self.assertIn("code", errs_race)
        self.assertFalse(os.path.exists(os.path.join(self.shared_base, "rollback_pai")))

    def test_edicao_confere_versao_no_repositorio_e_desfaz_pasta_no_conflito(self) -> None:
        ctx = _ctx()
        saved, errs = self.svc.save(ctx, "127.0.0.1", {
            "code": "LOTE_RACE", "name": "Lote Race", "path": self.dir_abs,
            "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
        })
        self.assertEqual(errs, {})
        assert saved is not None

        # O servico passa ao repositorio os 7 campos editaveis lidos (expected=).
        form_data = self.svc.form(ctx, saved["id"])
        real_update = self.repo.update
        with mock.patch.object(self.repo, "update", wraps=real_update) as spy:
            ok, ok_errs = self.svc.save(ctx, "127.0.0.1", {
                "code": "LOTE_RACE", "name": "Lote Race v2", "path": self.dir_abs,
                "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
                "active": "Y", "version": form_data["version"],
            }, dir_id=saved["id"])
        self.assertEqual(ok_errs, {})
        assert ok is not None
        expected = spy.call_args[1]["expected"]
        self.assertEqual(set(expected), set(svc_mod.EDITABLE_FIELDS))
        self.assertEqual(expected["name"], "Lote Race")

        # Corrida: outro administrador grava entre a conferencia do servico e a trava do repo.
        form_data = self.svc.form(ctx, saved["id"])
        nova_pasta = os.path.join(self.shared_base, "race_pai", "race_sub")

        def outra_operacao_antes(dir_id, data, audit=None, actor=None, expected=None):
            real_update(dir_id, {"name": "Gravado por outro"}, actor="op.prod")
            return real_update(dir_id, data, audit=audit, actor=actor, expected=expected)

        with mock.patch.object(self.repo, "update", side_effect=outra_operacao_antes):
            stale, stale_errs = self.svc.save(ctx, "127.0.0.1", {
                "code": "LOTE_RACE", "name": "Lote Race v3", "path": "race_pai/race_sub",
                "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
                "active": "Y", "version": form_data["version"],
                "confirm_create": "Y", "confirm_path": nova_pasta,
            }, dir_id=saved["id"])
        self.assertIsNone(stale)
        self.assertEqual(stale_errs, {admin_crud.GENERAL_FIELD: svc_mod._ui.message("conflict")})
        self.assertEqual(self.repo.get(saved["id"])["name"], "Gravado por outro")
        self.assertFalse(os.path.exists(os.path.join(self.shared_base, "race_pai")))

        # Conflito vindo do repositorio tambem e tratado quando o servico nao cria pasta.
        form_data = self.svc.form(ctx, saved["id"])
        with mock.patch.object(self.repo, "update", side_effect=RepoConflict("alterado")):
            stale2, stale2_errs = self.svc.save(ctx, "127.0.0.1", {
                "code": "LOTE_RACE", "name": "Lote Race v4", "path": self.dir_abs,
                "allow_upload": "Y", "allow_download": "Y", "allow_delete": "N",
                "active": "Y", "version": form_data["version"],
            }, dir_id=saved["id"])
        self.assertIsNone(stale2)
        self.assertIn(admin_crud.GENERAL_FIELD, stale2_errs)


if __name__ == "__main__":
    unittest.main()
