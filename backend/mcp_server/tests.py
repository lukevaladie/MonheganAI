from asgiref.sync import async_to_sync
from django.test import SimpleTestCase

from .server import server


class ToolListTests(SimpleTestCase):
    def test_tools_take_a_project_and_never_a_user(self):
        tools = {tool.name: tool for tool in async_to_sync(server.list_tools)()}
        self.assertLessEqual(
            {"create_project", "read_file", "edit_file", "save_checkpoint", "accept_proposal", "publish_version",
             "get_game_requirements"},
            set(tools),
        )
        for name, tool in tools.items():
            self.assertNotIn("user", tool.input_schema["properties"], name)
            self.assertTrue(tool.description, name)
        self.assertEqual(tools["edit_file"].input_schema["required"], ["project", "path", "old_text", "new_text"])
        self.assertTrue(tools["read_file"].annotations.read_only_hint)
        self.assertFalse(tools["write_file"].annotations.read_only_hint)
        self.assertTrue(tools["discard_changes"].annotations.destructive_hint)


class SignInFlowTests(SimpleTestCase):
    """The storage behind the browser sign-in. The protocol itself is the MCP SDK's."""

    databases = {"default"}

    def setUp(self):
        from asgiref.sync import async_to_sync as sync
        from mcp.server.auth.provider import AuthorizationParams
        from mcp.shared.auth import OAuthClientInformationFull

        from accounts.models import User

        from . import oauth
        from .models import OAuthClient, OAuthGrant

        self.addCleanup(lambda: (OAuthClient.objects.all().delete(), User.objects.all().delete()))
        self.oauth, self.sync, self.OAuthGrant = oauth, sync, OAuthGrant
        self.provider = oauth.Provider()
        self.user = User.objects.create_user("ada")
        self.client_info = OAuthClientInformationFull(client_id="agent-1", client_name="Test Agent", redirect_uris=["http://localhost:3030/cb"])
        sync(self.provider.register_client)(self.client_info)
        self.params = AuthorizationParams(
            state="s1", scopes=["games"], code_challenge="c" * 43, redirect_uri="http://localhost:3030/cb",
            redirect_uri_provided_explicitly=True,
        )

    def approve(self, allow=True):
        from urllib.parse import parse_qs, urlsplit

        consent = self.sync(self.provider.authorize)(self.client_info, self.params)
        key = parse_qs(urlsplit(consent).query)["request"][0]
        back = self.oauth.answer_request(key, self.user, allow)
        self.assertIsNone(self.oauth.answer_request(key, self.user, True))  # a request is answered once
        return parse_qs(urlsplit(back).query)

    def tokens(self):
        code = self.approve()["code"][0]
        loaded = self.sync(self.provider.load_authorization_code)(self.client_info, code)
        return loaded, self.sync(self.provider.exchange_authorization_code)(self.client_info, loaded)

    def test_approval_leads_to_tokens_for_that_person(self):
        loaded, tokens = self.tokens()
        self.assertEqual((loaded.subject, loaded.code_challenge), (str(self.user.pk), "c" * 43))
        access = self.sync(self.provider.load_access_token)(tokens.access_token)
        self.assertEqual(access.subject, str(self.user.pk))
        self.assertEqual(access.resource, self.oauth.workshop_resource())
        self.assertFalse(self.OAuthGrant.objects.filter(token_hash=tokens.access_token).exists())  # only hashes are kept

    def test_refusal_sends_an_error_back_and_issues_nothing(self):
        self.assertEqual(self.approve(allow=False)["error"], ["access_denied"])
        self.assertEqual(self.OAuthGrant.objects.count(), 0)

    async def test_token_endpoint_checks_resource_and_preserves_the_request_for_the_sdk(self):
        import json
        from urllib.parse import urlencode
        from channels.testing import HttpCommunicator
        from .server import build_app
        app = build_app()
        for resource, rejected in (("https://other.example/mcp", True), (self.oauth.workshop_resource(), False)):
            exchange = HttpCommunicator(app, "POST", "/token", body=urlencode({
                "resource": resource, "grant_type": "refresh_token", "client_id": "unregistered",
                "refresh_token": "expired",
            }).encode(), headers=[(b"host", b"localhost"), (b"content-type", b"application/x-www-form-urlencoded")])
            response = await exchange.get_response()
            self.assertIn(response["status"], (400, 401))
            self.assertEqual(json.loads(response["body"])["error"] == "invalid_target", rejected)

    def test_authorization_rejects_a_different_workshop(self):
        from mcp.server.auth.provider import AuthorizeError
        params = self.params.model_copy(update={"resource": "https://other.example/mcp"})
        with self.assertRaises(AuthorizeError):
            self.sync(self.provider.authorize)(self.client_info, params)

    def test_a_code_works_once(self):
        from mcp.server.auth.provider import TokenError

        loaded, _tokens = self.tokens()
        with self.assertRaises(TokenError):
            self.sync(self.provider.exchange_authorization_code)(self.client_info, loaded)

    def test_a_code_belongs_to_the_client_it_was_issued_to(self):
        other = self.client_info.model_copy(update={"client_id": "agent-2"})
        self.sync(self.provider.register_client)(other)
        code = self.approve()["code"][0]
        self.assertIsNone(self.sync(self.provider.load_authorization_code)(other, code))

    def test_refreshing_replaces_both_tokens(self):
        _loaded, first = self.tokens()
        refresh = self.sync(self.provider.load_refresh_token)(self.client_info, first.refresh_token)
        second = self.sync(self.provider.exchange_refresh_token)(self.client_info, refresh, ["games"])
        self.assertIsNone(self.sync(self.provider.load_access_token)(first.access_token))
        self.assertIsNone(self.sync(self.provider.load_refresh_token)(self.client_info, first.refresh_token))
        self.assertIsNotNone(self.sync(self.provider.load_access_token)(second.access_token))

    def test_disconnecting_ends_the_sign_in(self):
        _loaded, tokens = self.tokens()
        agents = self.oauth.connected_agents(self.user)
        self.assertEqual([a["name"] for a in agents], ["Test Agent"])
        self.oauth.disconnect_agent(self.user, agents[0]["id"])
        self.assertIsNone(self.sync(self.provider.load_access_token)(tokens.access_token))

    def test_personal_tokens_still_work_and_bad_tokens_do_not(self):
        from accounts.models import AccessToken

        _token, raw = AccessToken.issue(self.user, "laptop")
        self.assertEqual(self.sync(self.provider.load_access_token)(raw).subject, str(self.user.pk))
        self.assertIsNone(self.sync(self.provider.load_access_token)("mgn_nope"))
        self.assertIsNone(self.sync(self.provider.load_access_token)("nope"))
