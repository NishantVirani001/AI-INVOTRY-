import os
import sys
import unittest
import uuid
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi.testclient import TestClient
from backend.database import SessionLocal
from backend.main import app
import backend.models.core as models
from backend.services.email_service import (
    render_login_alert_email,
    render_welcome_email,
    send_login_alert_email,
    send_welcome_email,
)


class TestAuthEmailNotifications(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._ctx = TestClient(app)
        cls.client = cls._ctx.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls._ctx.__exit__(None, None, None)

    def test_01_signup_enqueues_welcome_email_background_task(self):
        test_email = f"qa_welcome_{uuid.uuid4().hex[:8]}@stockpilot.io"
        try:
            with patch("backend.routers.auth.send_welcome_email") as mock_welcome:
                resp = self.client.post(
                    "/api/auth/signup",
                    json={
                        "name": "QA Tester",
                        "email": test_email,
                        "password": "password123",
                        "role": "Manager",
                    },
                )
                self.assertEqual(resp.status_code, 201, resp.text)
                mock_welcome.assert_called_once_with("QA Tester", test_email, "Manager")
        finally:
            db = SessionLocal()
            try:
                db.query(models.User).filter(models.User.email == test_email).delete()
                db.commit()
            finally:
                db.close()

    def test_02_login_enqueues_security_alert_and_invalid_login_does_not(self):
        with patch("backend.routers.auth.send_login_alert_email") as mock_login_alert:
            # Invalid password must NOT trigger alert
            bad_resp = self.client.post(
                "/api/auth/login",
                json={"email": "admin@stockpilot.io", "password": "wrong-password"},
            )
            self.assertEqual(bad_resp.status_code, 401)
            mock_login_alert.assert_not_called()

            # Valid login MUST enqueue security alert with extracted IP & User-Agent
            ok_resp = self.client.post(
                "/api/auth/login",
                headers={
                    "X-Forwarded-For": "203.0.113.42, 10.0.0.1",
                    "User-Agent": "StockPilotTestBrowser/1.0",
                },
                json={"email": "admin@stockpilot.io", "password": "password123"},
            )
            self.assertEqual(ok_resp.status_code, 200, ok_resp.text)
            mock_login_alert.assert_called_once()
            args = mock_login_alert.call_args[0]
            self.assertEqual(args[1], "admin@stockpilot.io")
            self.assertEqual(args[2], "Admin")
            self.assertEqual(args[3], "203.0.113.42")
            self.assertEqual(args[4], "StockPilotTestBrowser/1.0")

    def test_03_console_fallback_and_smtp_failure_safety(self):
        # Missing SMTP vars -> logs safely in console fallback mode and returns True
        with patch.dict(os.environ, {"SMTP_HOST": "", "SMTP_USER": "", "SMTP_PASSWORD": ""}, clear=False):
            with self.assertLogs("stockpilot.email", level="INFO") as cm:
                ok_w = send_welcome_email("Ava", "ava@stockpilot.io", "Admin")
                ok_l = send_login_alert_email("Ava", "ava@stockpilot.io", "Admin", "127.0.0.1", "Chrome")
            self.assertTrue(ok_w)
            self.assertTrue(ok_l)
            self.assertTrue(any("EMAIL_CONSOLE_FALLBACK" in log for log in cm.output))

        # Configured SMTP -> sends via smtplib.SMTP
        smtp_env = {
            "SMTP_HOST": "smtp.test.local",
            "SMTP_PORT": "587",
            "SMTP_USER": "mailer@test.local",
            "SMTP_PASSWORD": "real-app-password",
            "EMAIL_FROM": "StockPilot <mailer@test.local>",
        }
        with patch.dict(os.environ, smtp_env, clear=False):
            with patch("backend.services.email_service.smtplib.SMTP") as mock_smtp:
                instance = MagicMock()
                mock_smtp.return_value.__enter__.return_value = instance
                sent = send_welcome_email("Marcus", "marcus@stockpilot.io", "Manager")
                self.assertTrue(sent)
                instance.starttls.assert_called_once()
                instance.login.assert_called_once_with("mailer@test.local", "real-app-password")
                instance.sendmail.assert_called_once()

            # SMTP network error must NOT raise exception
            with patch("backend.services.email_service.smtplib.SMTP", side_effect=OSError("SMTP down")):
                res = send_login_alert_email("Marcus", "marcus@stockpilot.io", "Manager", "10.0.0.5", "Firefox")
                self.assertFalse(res)

    def test_04_html_template_rendering_and_escaping(self):
        subj_w, html_w, _ = render_welcome_email("<script>alert(1)</script>", "u@test.io", "Customer")
        self.assertIn("Welcome", subj_w)
        self.assertNotIn("<script>", html_w)
        self.assertIn("&lt;script&gt;", html_w)
        self.assertIn("Customer", html_w)

        subj_l, html_l, _ = render_login_alert_email(
            "Ava", "ava@stockpilot.io", "Admin", "2026-12-02 16:45:00 UTC", "198.51.100.7", "Edge/130"
        )
        self.assertIn("Security Alert", subj_l)
        self.assertIn("198.51.100.7", html_l)
        self.assertIn("Edge/130", html_l)
        self.assertIn("Didn't initiate this sign-in?", html_l)


if __name__ == "__main__":
    unittest.main(verbosity=2)
