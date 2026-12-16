# -*- coding: utf-8 -*-
"""RBAC e validacao dos parametros CSV."""
from tests.support import _testenv  # noqa: F401

import logging
import unittest
from unittest import mock

from sss.core import security
from sss.persistence import repo_factory
from sss.services import admin_crud, admin_param_records_service


def _ctx(*features):
    return {"login": "admin", "active_user": True, "active_profile": True,
            "is_admin": False, "features": frozenset(features)}


class TestAdminParamRecordsService(unittest.TestCase):

    def setUp(self):
        patcher = mock.patch.object(security, "ITERATIONS", 1000)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.dict("os.environ", {repo_factory.ENV_DEV_PASSWORD: "senha-teste-123"})
        patcher.start()
        self.addCleanup(patcher.stop)
        repo_factory.configure({"app": {"data_backend": "FAKE"}})
        repo_factory.reset_singletons()
        self.addCleanup(repo_factory.configure, None)
        self.addCleanup(repo_factory.reset_singletons)
        repo = repo_factory.get("param_records")
        repo_factory._fake_store.param_records.clear()
        self.service = admin_param_records_service.AdminParamRecordsService(
            repo, logging.getLogger("test_param_records")
        )

    def test_view_and_manage_are_separate(self):
        viewer = _ctx("VIEW_PARAM_RECORDS")
        self.assertEqual(self.service.list(viewer, {}, 1, 20)["total"], 0)
        with self.assertRaises(admin_crud.AccessDenied):
            self.service.save(viewer, "127.0.0.1", {"group_code": "A"})
        with self.assertRaises(admin_crud.AccessDenied):
            self.service.list(_ctx("MANAGE_PARAMETERS"), {}, 1, 20)

    def test_forbidden_characters_rejected_in_all_text_fields(self):
        manager = _ctx("MANAGE_PARAM_RECORDS")
        for field in ("group_code", "description") + admin_param_records_service.VAL_FIELDS:
            for char in ("|", "\r", "\n", "\x00", "\x7f"):
                raw = {"group_code": "A", field: "value" + char}
                saved, errors = self.service.save(manager, "127.0.0.1", raw)
                self.assertIsNone(saved, (field, char))
                self.assertIn(field, errors)
        self.assertEqual(self.service.list(manager, {}, 1, 20)["total"], 0)

    def test_create_toggle_delete(self):
        manager = _ctx("MANAGE_PARAM_RECORDS")
        saved, errors = self.service.save(manager, "127.0.0.1", {"group_code": "A"})
        self.assertEqual(errors, {})
        record_id = saved["id"]
        changed = self.service.toggle_active(manager, "127.0.0.1", record_id)
        self.assertEqual(changed["active"], "N")
        self.service.delete(manager, "127.0.0.1", record_id)
        self.assertEqual(self.service.list(manager, {}, 1, 20)["total"], 0)

    def test_edit_reports_concurrent_change(self):
        manager = _ctx("MANAGE_PARAM_RECORDS")
        saved, errors = self.service.save(manager, "127.0.0.1", {"group_code": "A"})
        self.assertEqual(errors, {})
        record_id = saved["id"]
        form = self.service.form(manager, record_id)
        repo = self.service._repo
        update = repo.update

        def concurrent_update(uid, data, **kwargs):
            update(uid, {"val_01": "externo"}, actor="admin")
            return update(uid, data, **kwargs)

        with mock.patch.object(repo, "update", side_effect=concurrent_update):
            result, errors = self.service.save(
                manager, "127.0.0.1", {"group_code": "A", "active": "Y",
                                       "version": form["version"], "val_01": "local"},
                record_id,
            )
        self.assertIsNone(result)
        self.assertIn(admin_crud.GENERAL_FIELD, errors)
        self.assertEqual(repo.get(record_id)["val_01"], "externo")
