import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings

from .models import User


class UserModelTests(TestCase):
    def test_custom_user_model_is_active(self):
        self.assertIs(get_user_model(), User)

    def test_create_user(self):
        user = User.objects.create_user(username="ada", password="correct horse")
        self.assertTrue(user.check_password("correct horse"))

class MailTests(TestCase):
    @override_settings(RESEND_API_KEY="test")
    @patch("accounts.mail.urlopen")
    def test_same_request_retries_share_a_key_and_changed_payloads_get_a_fresh_key(self, send):
        from .mail import send_message
        keys = []
        for body in ("one", "one", "two"):
            send_message("ops@example.org", "Inspections", body, idempotency_key="daily")
            keys.append(send.call_args.args[0].get_header("Idempotency-key"))
        self.assertTrue(keys[0])
        self.assertEqual(keys[0], keys[1])
        self.assertNotEqual(keys[1], keys[2])


class PasswordResetTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("puff", email="puff@example.com", password="old-password-safe")

    def post(self, path, data):
        return self.client.post("/api/password/reset" + path, data, content_type="application/json")

    @override_settings(RESEND_API_KEY="mock-key", PLATFORM_ORIGIN="https://arcade.example")
    @patch("accounts.mail.urlopen")
    def test_reset_email_and_single_use(self, send):
        self.assertEqual(self.post("", {"email": "nobody@example.com"}).status_code, 204)
        send.assert_not_called()
        self.assertEqual(self.post("", {"email": "PUFF@example.com"}).status_code, 204)
        self.post("", {"email": "puff@example.com"})
        send.assert_called_once()
        request = send.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.resend.com/emails")
        payload = json.loads(request.data)
        self.assertEqual(payload["to"], ["puff@example.com"])
        self.assertIn("notifications@monheganai.com", payload["from"])
        link = next(line for line in payload["text"].splitlines() if line.startswith("https://arcade.example/reset-password#"))
        uid, token = link.split("#")[1].split("/")
        body = {"uid": uid, "token": token, "password": "another-strong-password"}
        self.assertEqual(self.post("/confirm", {**body, "token": "invalid"}).status_code, 400)
        self.assertEqual(self.post("/confirm", {**body, "password": "1"}).status_code, 400)
        with override_settings(PASSWORD_RESET_TIMEOUT=-1):
            self.assertEqual(self.post("/confirm", body).status_code, 400)
        self.assertEqual(self.post("/confirm", body).status_code, 204)
        self.assertEqual(self.post("/confirm", body).status_code, 400)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(body["password"]))

    def test_admin_is_granted_only_in_trusted_shell(self):
        from django.core.management import call_command, CommandError

        with patch("accounts.management.commands.promote_admin.getpass", return_value="wrong"):
            with self.assertRaises(CommandError):
                call_command("promote_admin", "puff")
        self.client.force_login(self.user)
        self.assertEqual(self.client.get("/admin/").status_code, 302)
        with patch("accounts.management.commands.promote_admin.getpass", return_value="old-password-safe"):
            call_command("promote_admin", "puff")
        self.assertContains(self.client.get("/admin/"), "Projects")
