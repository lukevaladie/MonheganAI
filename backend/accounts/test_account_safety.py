"""Sign-in limits and the controls a person has over their own account."""
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings

from projects.models import Membership, Project, Role
from workspace import service

from .models import AccessToken, User


class Api(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("ada", email="ada@example.com", password="correct-horse-battery")

    def post(self, path, data, client=None):
        return (client or self.client).post("/api/" + path, data, content_type="application/json")


class SignInLimitTests(Api):
    def test_a_signed_in_caller_is_limited_like_anyone_else(self):
        User.objects.create_user("eve", email="eve@example.com", password="another-long-password")
        self.assertEqual(self.post("login", {"username": "eve", "password": "another-long-password"}).status_code, 200)
        answers = [self.post("login", {"username": "ada", "password": f"guess-{n}"}).status_code for n in range(25)]
        self.assertEqual(answers.count(400), 19)  # the successful sign-in above used one of the twenty
        self.assertEqual(set(answers[19:]), {429})

    def test_guesses_from_many_addresses_are_counted_against_the_account(self):
        from . import api
        with patch.object(api, "ACCOUNT_FAILURES", (5, 3600)):
            for n in range(5):
                answer = self.client.post("/api/login", {"username": "ada", "password": "wrong"},
                                          content_type="application/json", REMOTE_ADDR=f"10.0.0.{n + 1}")
                self.assertEqual(answer.status_code, 400)
            locked = self.client.post("/api/login", {"username": "ada", "password": "correct-horse-battery"},
                                      content_type="application/json", REMOTE_ADDR="10.0.0.99")
            self.assertEqual(locked.status_code, 429)
            # Another account is unaffected.
            User.objects.create_user("eve", password="another-long-password")
            other = self.client.post("/api/login", {"username": "eve", "password": "another-long-password"},
                                     content_type="application/json", REMOTE_ADDR="10.0.0.99")
            self.assertEqual(other.status_code, 200)

    def test_the_admin_sign_in_form_is_limited(self):
        User.objects.create_superuser("root", email="root@example.com", password="a-very-long-admin-password")
        answers = [self.client.post("/admin/login/", {"username": "root", "password": f"guess-{n}"}).status_code
                   for n in range(12)]
        self.assertEqual(answers[:10], [200] * 10)  # the form again, with its error
        self.assertEqual(answers[10:], [429, 429])
        blocked = self.client.post("/admin/login/", {"username": "root", "password": "a-very-long-admin-password"})
        self.assertEqual(blocked.status_code, 429)

    @override_settings(CLIENT_ADDRESS_HEADER="cf-connecting-ip")
    def test_limits_follow_the_address_the_edge_reports(self):
        for n in range(25):
            answer = self.client.post("/api/login", {"username": "ada", "password": "wrong"},
                                      content_type="application/json", headers={"cf-connecting-ip": f"203.0.113.{n}"})
            self.assertEqual(answer.status_code, 400)  # each visitor has their own allowance


class AccountControlTests(Api):
    def test_signing_up_records_the_terms_shown_on_the_form(self):
        made = self.post("signup", {"username": "grace", "email": "grace@example.com", "password": "correct-horse-battery"})
        self.assertEqual(made.status_code, 201)
        grace = User.objects.get(username="grace")
        self.assertEqual(grace.account_terms_version, "1")
        self.assertIsNotNone(grace.account_terms_accepted_at)

    @override_settings(RESEND_API_KEY="mock-key")
    @patch("accounts.mail.urlopen")
    def test_changing_email_needs_the_password_and_pauses_publishing(self, send):
        self.user.verified_email, self.user.terms_version = "ada@example.com", "1"
        self.user.save()
        self.client.force_login(self.user)
        self.assertTrue(self.client.get("/api/me").json()["publisher_verified"])
        self.assertEqual(self.post("account/email", {"current": "wrong", "email": "new@example.com"}).status_code, 400)
        User.objects.create_user("taken", email="taken@example.com")
        self.assertEqual(self.post("account/email", {"current": "correct-horse-battery", "email": "Taken@Example.com"}).status_code, 400)
        changed = self.post("account/email", {"current": "correct-horse-battery", "email": "New@Example.com"})
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(changed.json()["user"]["email"], self.user.email)
        self.assertEqual(changed.json()["user"]["pending_email"], "new@example.com")
        self.assertFalse(changed.json()["publisher_verified"])
        send.assert_called_once()  # the previous address is told
        with patch("accounts.api.send_reset_link") as reset:
            self.post("password/reset", {"email": "new@example.com"})
            reset.assert_not_called()
            self.post("password/reset", {"email": self.user.email})
            self.assertEqual(reset.call_args.args[0], self.user.email)

    def test_closing_an_account_removes_what_identifies_its_holder(self):
        other = User.objects.create_user("bob", email="bob@example.com", password="another-long-password")
        service.create_project(self.user, "Solo", slug="solo")
        service.create_project(other, "Shared", slug="shared")
        Membership.objects.create(project=Project.objects.get(slug="shared"), user=self.user, role=Role.CONTRIBUTOR)
        AccessToken.issue(self.user, "agent")
        self.client.force_login(self.user)

        self.assertEqual(self.post("account/close", {"current": "wrong"}).status_code, 400)
        refused = self.post("account/close", {"current": "correct-horse-battery"})
        self.assertEqual(refused.status_code, 400)
        self.assertIn("Solo", refused.json()["error"])

        service.delete_project(self.user, "solo")
        closed = self.post("account/close", {"current": "correct-horse-battery"})
        self.assertEqual(closed.status_code, 200)
        self.assertIsNone(closed.json()["user"])
        self.user.refresh_from_db()
        self.assertEqual((self.user.username, self.user.email, self.user.is_active), (f"closed.{self.user.pk}", "", False))
        self.assertFalse(self.user.has_usable_password())
        self.assertFalse(self.user.access_tokens.exists())
        self.assertFalse(Membership.objects.filter(user=self.user).exists())
        self.assertTrue(Project.objects.filter(slug="shared").exists())
        # The address and the old name are free for someone else.
        again = self.post("signup", {"username": "ada", "email": "ada@example.com", "password": "correct-horse-battery"})
        self.assertEqual(again.status_code, 201)
