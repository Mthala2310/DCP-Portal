import asyncio
import unittest
from unittest.mock import patch

from core.cache import cache
from core.config import get_settings
from services.gas_client import get_public_portal, get_status_layanan_context


class PublicLiveData(unittest.TestCase):
    def setUp(self):
        cache.invalidate()
        self.addCleanup(cache.invalidate)

    def test_no_demo_without_connection(self):
        with patch.object(get_settings(), "GAS_URL", ""):
            data = asyncio.run(get_public_portal())
        self.assertEqual(data["kabar_articles"], [])
        self.assertEqual(data["maintenance_schedules"], [])
        self.assertTrue(all(not tab["items"] for tab in data["news_tabs"]))
        self.assertEqual(get_status_layanan_context(data)["summary"]["level"], "unknown")
        self.assertTrue(all(app["main_pic"] == "Belum tersedia" for app in data["applications"]))

    def test_articles_from_gas(self):
        article = {"title": "Live article fixture", "slug": "live-fixture", "category": "rilis", "body": "Published information", "date": "2026-12-20"}
        with patch.object(get_settings(), "GAS_URL", "https://example.invalid/exec"), patch.object(get_settings(), "GAS_API_KEY", "fixture"), patch("services.gas_client._call_gas", return_value={"ok": True, "kabar_articles": [article], "maintenance_schedules": []}):
            data = asyncio.run(get_public_portal())
        self.assertEqual(data["kabar_articles"][0]["href"], "/kabar/live-fixture")
        self.assertEqual(data["kabar_articles"][0]["paragraphs"], ["Published information"])
        self.assertTrue(any(tab["items"] for tab in data["news_tabs"]))
