"""Agent registration is anonymous, so what a client may register is checked here."""
from asgiref.sync import async_to_sync as sync
from django.test import TestCase
from mcp.server.auth.provider import RegistrationError
from mcp.shared.auth import OAuthClientInformationFull

from accounts.models import User

from . import oauth
from .models import OAuthClient, OAuthRequest


class ReturnAddressTests(TestCase):
    def test_only_addresses_a_browser_can_safely_follow_are_accepted(self):
        for good in ("https://claude.ai/api/mcp/auth_callback", "http://localhost:3030/cb", "http://127.0.0.1:8765/callback",
                     "http://[::1]:9000/cb", "cursor://anysphere.cursor-mcp/oauth/callback", "com.example.app://auth"):
            self.assertTrue(oauth.safe_redirect_uri(good), good)
        for bad in ("javascript:alert(document.domain)//", "JavaScript://%0aalert(1)", "data:text/html,<script>1</script>",
                    "vbscript:msgbox(1)", "file:///etc/passwd", "http://evil.example/cb", "https://", "blob:https://x/y",
                    "about:blank", "x", "", "https://ok.example/ path", "https://ok.example/\\path", "a" * 1200):
            self.assertFalse(oauth.safe_redirect_uri(bad), bad)

    def register(self, **fields):
        info = OAuthClientInformationFull(client_id=fields.pop("client_id", "agent-x"), **fields)
        sync(oauth.Provider().register_client)(info)

    def test_registration_refuses_a_script_address_and_oversized_details(self):
        with self.assertRaises(RegistrationError) as refused:
            self.register(client_name="Claude Code", redirect_uris=["javascript:alert(document.domain)//"])
        self.assertEqual(refused.exception.error, "invalid_redirect_uri")
        with self.assertRaises(RegistrationError):
            self.register(client_name="x" * 9000, redirect_uris=["http://localhost:1/cb"])
        with self.assertRaises(RegistrationError):
            self.register(client_name="Many", redirect_uris=[f"http://localhost:{n + 1}/cb" for n in range(11)])
        self.assertEqual(OAuthClient.objects.count(), 0)
        self.register(client_name="Fine", redirect_uris=["http://localhost:1/cb"])
        self.assertEqual(OAuthClient.objects.count(), 1)

    def test_a_client_registered_before_the_check_cannot_send_the_browser_to_a_script(self):
        user = User.objects.create_user("ada")
        client = OAuthClient.objects.create(client_id="old", info={"client_name": "Old", "redirect_uris": ["javascript:alert(1)//"]})
        request = OAuthRequest.objects.create(client=client, params={
            "state": "s", "scopes": ["games"], "code_challenge": "c" * 43, "redirect_uri": "javascript:alert(1)//",
            "redirect_uri_provided_explicitly": True, "resource": None})
        self.assertIsNone(oauth.answer_request(request.key, user, False))
        self.assertFalse(OAuthRequest.objects.exists())

    def test_a_flood_of_unapproved_clients_does_not_shut_new_agents_out(self):
        from datetime import timedelta
        from unittest.mock import patch

        from django.utils import timezone
        with patch.object(oauth, "MAX_CLIENTS", 3):
            for n in range(3):
                self.register(client_id=f"flood-{n}", client_name="Flood", redirect_uris=["http://localhost:1/cb"])
            with self.assertRaises(RegistrationError):  # all three are still inside their approval window
                self.register(client_id="blocked", client_name="Real", redirect_uris=["http://localhost:1/cb"])
            OAuthClient.objects.update(created_at=timezone.now() - timedelta(minutes=30))
            self.register(client_id="real", client_name="Real", redirect_uris=["http://localhost:1/cb"])
        self.assertTrue(OAuthClient.objects.filter(client_id="real").exists())
