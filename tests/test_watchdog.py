"""Tests for scripts/watchdog.py and /api/status rolling turn_health counter (M39)."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from aiohttp.test_utils import TestClient, TestServer

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from calls_translator import config, server  # noqa: E402
from scripts import watchdog  # noqa: E402


def _healthy_payload() -> dict:
    return {
        "limits": {"disabled": False},
        "usage": {"today_credits": 12.5, "remaining_credits": 950.0, "freeze_active": False},
        "turn_health": {"window": 50, "turns": 20, "errors": 0, "fallbacks": 1, "error_rate": 0.05},
    }


class TestWatchdog(unittest.TestCase):
    def test_healthy_payload_emits_no_alerts(self) -> None:
        self.assertEqual(watchdog.evaluate_status(_healthy_payload()), [])

    def test_remaining_and_daily_credit_thresholds(self) -> None:
        p = _healthy_payload()
        p["usage"]["remaining_credits"] = 85.0
        p["usage"]["today_credits"] = 125.0
        alerts = watchdog.evaluate_status(p, min_remaining=100.0, max_daily=120.0)
        self.assertTrue(any("remaining credits" in a for a in alerts))
        self.assertTrue(any("today credits" in a for a in alerts))

    def test_freeze_and_kill_switch_alert(self) -> None:
        p = _healthy_payload()
        p["usage"]["freeze_active"] = True
        p["limits"]["disabled"] = True
        alerts = watchdog.evaluate_status(p)
        self.assertTrue(any("freeze" in a for a in alerts))
        self.assertTrue(any("kill-switch" in a for a in alerts))

    def test_error_rate_threshold_in_last_50_turns(self) -> None:
        p_ok = _healthy_payload()
        p_ok["turn_health"] = {"window": 50, "turns": 50, "errors": 3, "fallbacks": 2, "error_rate": 0.10}
        self.assertEqual(watchdog.evaluate_status(p_ok, max_error_rate=0.10), [])

        p_bad = _healthy_payload()
        p_bad["turn_health"] = {"window": 50, "turns": 50, "errors": 4, "fallbacks": 2, "error_rate": 0.12}
        alerts = watchdog.evaluate_status(p_bad, max_error_rate=0.10)
        self.assertEqual(len(alerts), 1)
        self.assertIn("12.0%", alerts[0])

    def test_unreachable_server_alerts(self) -> None:
        alerts = watchdog.evaluate_status(None, error="URLError: refused")
        self.assertEqual(len(alerts), 1)
        self.assertIn("unreachable", alerts[0])

    def test_email_skips_cleanly_without_env_and_sends_when_configured(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(watchdog.send_alert_email("subj", "body"))

        mock_smtp = MagicMock()
        mock_ctx = MagicMock()
        mock_ctx.__enter__.return_value = mock_smtp
        env = {
            "SMTP_HOST": "smtp.example.test",
            "SMTP_PORT": "587",
            "SMTP_USER": "alert@example.test",
            "SMTP_PASSWORD": "test-only-placeholder",
            "SMTP_TO": "ops@example.test",
        }
        with patch.dict(os.environ, env, clear=True), patch("scripts.watchdog.smtplib.SMTP", return_value=mock_ctx):
            self.assertTrue(watchdog.send_alert_email("ALERT", "details"))
            mock_smtp.starttls.assert_called_once()
            mock_smtp.login.assert_called_once_with("alert@example.test", "test-only-placeholder")
            mock_smtp.send_message.assert_called_once()


class TestStatusTurnHealth(unittest.IsolatedAsyncioTestCase):
    async def test_api_status_exposes_rolling_50_turn_counter(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cfg = config.Settings(
                **{
                    **config.Settings.from_env().__dict__,
                    "sarvam_api_key": "",
                    "cache_dir": tmp / "caches",
                    "usage_path": tmp / "usage.jsonl",
                }
            )
            app = server.create_app(cfg)
            mgr = app[server.MANAGER_KEY]
            # Push 60 outcomes: first 10 errored, next 44 clean, last 6 = 3 err + 3 fallback.
            for _ in range(10):
                mgr.record_turn_outcome(True, False)
            for _ in range(44):
                mgr.record_turn_outcome(False, False)
            for _ in range(3):
                mgr.record_turn_outcome(True, False)
            for _ in range(3):
                mgr.record_turn_outcome(False, True)

            async with TestClient(TestServer(app)) as client:
                resp = await client.get("/api/status")
                self.assertEqual(resp.status, 200)
                data = await resp.json()
                th = data["turn_health"]
                self.assertEqual(th["window"], 50)
                self.assertEqual(th["turns"], 50)
                self.assertEqual(th["errors"], 3)
                self.assertEqual(th["fallbacks"], 3)
                self.assertAlmostEqual(th["error_rate"], 0.12, places=4)
                alerts = watchdog.evaluate_status(data, min_remaining=100.0, max_daily=120.0, max_error_rate=0.10)
                self.assertTrue(any("12.0%" in a for a in alerts))


if __name__ == "__main__":
    unittest.main()
