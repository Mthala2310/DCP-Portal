import asyncio
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.cache import cache
from core.config import get_settings
from core.database import database, initialize_database
from core.security import SESSION_COOKIE_NAME, decode_session_token
from main import app
from services import account_store
from services.account_migration import import_accounts


class SQLiteAccounts(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = patch.object(get_settings(), "SQLITE_PATH", Path(temp.name) / "accounts.db")
        path.start()
        self.addCleanup(path.stop)
        offline = patch.object(get_settings(), "GAS_URL", "")
        offline.start()
        self.addCleanup(offline.stop)
        self.addCleanup(cache.invalidate)
        initialize_database()
        self.client = TestClient(app, follow_redirects=False)
        self.addCleanup(self.client.close)

    def login(self, username, password):
        return self.client.post("/login", data={"username": username, "password": password})

    def test_import_and_first_login_upgrade(self):
        rows = [{"user_id": "USR-OLD", "username": "oldadmin", "nama_lengkap": "Admin",
                 "role": "Admin", "status": "Active", "last_login": "2026-12-01"}]
        with patch("services.account_migration._call_gas", return_value={"ok": True, "users": rows}) as gas:
            self.assertEqual(asyncio.run(import_accounts()), 1)
            self.assertEqual(asyncio.run(import_accounts()), 0)
            gas.assert_awaited_once()
        self.assertEqual(account_store.find_account("oldadmin")["legacy_gas"], 1)
        with patch("services.workspace_service._call_gas", return_value={"ok": False}):
            self.assertEqual(self.login("oldadmin", "wrong").status_code, 401)
        old_login = {"ok": True, "user": {"user_id": "USR-OLD", "username": "oldadmin", "role": "Viewer"}}
        with patch("services.workspace_service._call_gas", return_value=old_login) as gas:
            self.assertEqual(self.login("oldadmin", "existing-password").status_code, 303)
            gas.assert_awaited_once()
        token = self.client.cookies.get(SESSION_COOKIE_NAME)
        self.assertEqual(decode_session_token(token)["role"], "Admin")
        stored = account_store.find_account("oldadmin")
        self.assertEqual(stored["legacy_gas"], 0)
        self.assertTrue(stored["password_hash"].startswith("scrypt$"))
        self.assertEqual(self.client.post("/logout").status_code, 303)
        self.assertIsNone(decode_session_token(token))
        with patch("services.workspace_service._call_gas", side_effect=AssertionError("unexpected GAS auth")):
            self.assertEqual(self.login("oldadmin", "existing-password").status_code, 303)
            self.assertEqual(self.client.get("/workspace/settings/users").status_code, 200)

    def test_user_management_and_revocation(self):
        admin_id = account_store.create_account("system", "admin", "admin-test-password", "Admin", "Admin", "Active")
        self.assertEqual(self.login("admin", "admin-test-password").status_code, 303)
        admin_token = self.client.cookies.get(SESSION_COOKIE_NAME)
        base = "/workspace/settings/users"
        payload = {"username": "viewer", "password": "viewer-test-password", "nama_lengkap": "Viewer",
                   "role": "Viewer", "status": "Active"}
        self.assertEqual(self.client.post(base + "/create", data=payload).status_code, 200)
        self.assertEqual(self.client.post(base + "/create", data=payload).status_code, 400)
        account = account_store.find_account("viewer")
        self.assertNotIn("password_hash", account_store.list_accounts()[1])
        self.assertEqual(self.login("viewer", "viewer-test-password").status_code, 303)
        viewer_token = self.client.cookies.get(SESSION_COOKIE_NAME)
        self.assertEqual(self.client.get(base).status_code, 403)
        self.client.cookies.clear()
        self.client.cookies.set(SESSION_COOKIE_NAME, admin_token, domain="testserver.local", path="/")
        self.assertEqual(self.client.post(base + "/update", data={
            "user_id": account["user_id"], "status": "Inactive"
        }).status_code, 200)
        self.assertIsNone(decode_session_token(viewer_token))
        self.assertEqual(self.login("viewer", "viewer-test-password").status_code, 401)
        self.assertEqual(self.client.post(base + "/update", data={
            "user_id": account["user_id"], "status": "Active", "password": "new-test-password"
        }).status_code, 200)
        self.assertEqual(self.login("viewer", "viewer-test-password").status_code, 401)
        self.assertEqual(self.login("viewer", "new-test-password").status_code, 303)
        viewer_token = self.client.cookies.get(SESSION_COOKIE_NAME)
        self.client.cookies.clear()
        self.client.cookies.set(SESSION_COOKIE_NAME, admin_token, domain="testserver.local", path="/")
        self.assertEqual(self.client.post(base + "/delete", data={"user_id": admin_id}).status_code, 400)
        self.assertEqual(self.client.post(base + "/delete", data={"user_id": account["user_id"]}).status_code, 200)
        self.assertIsNone(decode_session_token(viewer_token))
        self.assertIsNone(account_store.find_account("viewer"))
        self.assertIn("DELETE_USER", self.client.get("/workspace/settings/audit-log").text)
        self.assertTrue(self.client.get(base + "/export.xlsx").content.startswith(b"PK"))
        self.assertTrue(self.client.get("/workspace/settings/audit-log/export.xlsx").content.startswith(b"PK"))

    def test_audit_import_is_idempotent(self):
        row = dict(log_id="LOG-1", timestamp="2026-12-21", username="tester",
                   action="SYNC_EXCEL", target_sheet="ALL", record_id="1", summary_change="Synced")
        self.assertEqual(account_store.import_audit_logs([row]), 1)
        self.assertEqual(account_store.import_audit_logs([row]), 0)
        self.assertEqual(account_store.list_audit_logs()[0]["log_id"], "LOG-1")
