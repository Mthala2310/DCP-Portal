import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.cache import cache
from core.config import get_settings
from core.database import database, initialize_database
from core.security import SESSION_COOKIE_NAME, create_session_token
from main import app


class WorkspaceAccess(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        sqlite_path = patch.object(get_settings(), "SQLITE_PATH", Path(temp.name) / "test.db")
        sqlite_path.start()
        self.addCleanup(sqlite_path.stop)
        initialize_database()
        with database() as conn:
            conn.executemany(
                "INSERT INTO users (user_id,username,nama_lengkap,password_hash,role,status) VALUES (?,?,?,?,?,?)",
                [(role, role.lower(), role, "", role, "Active") for role in ("Admin", "Viewer", "PIC")],
            )
        self.client = TestClient(app, follow_redirects=False)
        self.addCleanup(self.client.close)
        offline = patch.object(get_settings(), "GAS_URL", "")
        offline.start()
        self.addCleanup(offline.stop)
        self.addCleanup(cache.invalidate)

    def login(self, role):
        token = create_session_token({"user_id": role})
        self.client.cookies.set(SESSION_COOKIE_NAME, token)

    def test_viewer_access(self):
        self.login("Viewer")
        for route in app.routes:
            path = route.path
            if not path.startswith("/workspace") or "{" in path:
                continue
            with self.subTest(path=path):
                if "POST" in route.methods:
                    if path not in ("/workspace/refresh-cache", "/workspace/sync-excel"):
                        self.assertEqual(self.client.post(path).status_code, 403)
                    continue
                response = self.client.get(path)
                if "/settings/" in path or path.endswith(("/partials/users", "/partials/audit-log")):
                    self.assertEqual(response.status_code, 403)
                elif path.endswith(".xlsx"):
                    # Offline operational data must not become an apparently valid report.
                    self.assertEqual(response.status_code, 503)
                else:
                    self.assertEqual(response.status_code, 200)
                    self.assertNotRegex(response.text, r'hx-post=|>\s*(Tambah|Edit|Hapus|Simpan|delete|edit|add)\s*<')

    @patch("services.workspace_service.post_gas_action")
    def test_sync(self, gas):
        path = "/workspace/sync-excel"
        self.assertEqual(self.client.post(path, headers={"HX-Request": "true"}).status_code, 401)
        self.login("PIC")
        self.assertEqual(self.client.post(path).status_code, 403)
        pic_nav = self.client.get("/workspace").text.split("<main ", 1)[0]
        self.assertNotIn('action="/workspace/sync-excel"', pic_nav)
        self.assertEqual(pic_nav.count('action="/workspace/refresh-cache"'), 2)
        gas.assert_not_called()
        for role in ("Viewer", "Admin"):
            self.login(role)
            for page in ("/workspace", "/workspace/daily-work/todo"):
                html = self.client.get(page).text
                nav, content = html.split("<main ", 1)
                # Desktop and mobile navigation are mutually exclusive.
                self.assertEqual(nav.count('action="/workspace/sync-excel"'), 2)
                self.assertEqual(nav.count('action="/workspace/refresh-cache"'), 2)
                self.assertEqual(nav.count('aria-label="Reload Excel"'), 2)
                self.assertEqual(nav.count('aria-label="Reload Sheet"'), 2)
                self.assertNotIn("Sync Excel", content)
                self.assertNotIn("Reload Excel", content)
                self.assertNotIn("Reload Sheet", content)
                self.assertNotIn("syncExcel(", content)
            cache.set("workspace:sample", 1)
            gas.reset_mock()
            target = "/workspace/daily-work/todo?year=2026"
            response = self.client.post("/workspace/refresh-cache", data={"next_url": target})
            self.assertEqual(response.status_code, 303)
            self.assertEqual(response.headers["location"], target)
            self.assertIsNone(cache.get("workspace:sample"))
            gas.assert_not_called()
            for skipped in (False, True):
                cache.set("workspace:sample", 1)
                cache.set("public:sample", 2)
                gas.return_value = {"ok": True, "skipped": skipped, "last_sync": "2026-12-20T01:00:00Z"}
                response = self.client.post(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["skipped"], skipped)
                self.assertEqual(gas.call_args.kwargs["actor"]["role"], role)
                self.assertIsNone(cache.get("workspace:sample"))
                self.assertEqual(cache.get("public:sample"), 2)
        gas.return_value = {"ok": False, "status": 409}
        self.assertEqual(self.client.post(path).status_code, 409)
        gas.return_value = {"ok": False}
        self.assertEqual(self.client.post(path).status_code, 502)

    @patch("services.workspace_service._call_gas")
    def test_real_empty_and_live_todo(self, gas):
        self.login("Viewer")
        path = "/workspace/daily-work/todo?year=Semua"
        with patch.object(get_settings(), "GAS_URL", "https://example.invalid/exec"), patch.object(get_settings(), "GAS_API_KEY", "fixture"):
            gas.return_value = {"ok": True, "items": [], "inProgress": []}
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("Data Google Sheets belum tersedia.", response.text)
            self.assertEqual(self.client.get("/workspace/daily-work/todo/export.xlsx?year=Semua").status_code, 200)
            cache.invalidate()
            gas.return_value = {"ok": True, "items": [{"id": "To Do::2", "category": "To Do", "tanggal": "2026-12-20", "nama_aktifitas": "Live record fixture", "status": "In Progress"}], "inProgress": []}
            response = self.client.get(path)
            self.assertIn("Live record fixture", response.text)
            self.assertNotIn("Data Google Sheets belum tersedia.", response.text)
            cache.invalidate()
            gas.return_value = {"ok": False}
            response = self.client.get(path)
            self.assertIn("Data Google Sheets belum tersedia.", response.text)
            self.assertNotIn("Live record fixture", response.text)

    @patch("services.workspace_service.post_gas_action")
    def test_failed_write_is_not_saved_locally(self, gas):
        self.login("Admin")
        path = "/workspace/daily-work/todo"
        data = {"category": "To Do", "tanggal": "2026-12-20", "nama_aktifitas": "Unconfirmed record fixture", "status": "In Progress"}
        gas.return_value = {"ok": False}
        response = self.client.post(path, data=data, headers={"HX-Request": "true"})
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("workspace-toast", response.headers.get("HX-Trigger", ""))
        self.assertNotIn("Unconfirmed record fixture", self.client.get(path).text)
        gas.return_value = {"ok": True}
        response = self.client.post(path, data=data, headers={"HX-Request": "true"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("workspace-toast", response.headers["HX-Trigger"])
        self.assertNotIn("Unconfirmed record fixture", self.client.get(path).text)
