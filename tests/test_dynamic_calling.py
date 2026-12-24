import hashlib
import hmac
import json
import os
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["TASKVOX_API_KEY"] = "test-api-key"
os.environ["TASKVOX_AGENT_ID"] = "luna-mxxey2z7"
os.environ["TASKVOX_WEBHOOK_SECRET"] = "test-webhook-secret"

from app import (
    Conversation,
    DynamicCallRequest,
    Membership,
    Message,
    Team,
    User,
    _parse_voice_call_command,
    app,
    db,
)


class DynamicCallingTests(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
        self.client = app.test_client()
        self.ctx = app.app_context()
        self.ctx.push()
        db.create_all()

        self.team_alpha = Team(name="Team Alpha", is_active=True)
        self.team_beta = Team(name="Team Beta", is_active=True)
        db.session.add_all([self.team_alpha, self.team_beta])
        db.session.flush()

        self.admin_alpha = User(
            username="admin_alpha",
            email="admin_a@example.com",
            password_hash="h",
            status="approved",
            is_superadmin=False,
        )
        self.sri_alpha = User(
            username="Sri",
            email="sri@example.com",
            password_hash="h",
            status="approved",
            call_consent=True,
            phone="+919876543210",
        )
        self.bob_beta = User(
            username="Bob",
            email="bob@example.com",
            password_hash="h",
            status="approved",
            call_consent=True,
            phone="+919876500000",
        )
        db.session.add_all([self.admin_alpha, self.sri_alpha, self.bob_beta])
        db.session.flush()

        db.session.add_all([
            Membership(user_id=self.admin_alpha.id, team_id=self.team_alpha.id, role="admin", status="active"),
            Membership(user_id=self.sri_alpha.id, team_id=self.team_alpha.id, role="member", status="active"),
            Membership(user_id=self.bob_beta.id, team_id=self.team_beta.id, role="member", status="active"),
        ])
        self.conv = Conversation(user_id=self.admin_alpha.id, team_id=self.team_alpha.id, title="Live Session")
        db.session.add(self.conv)
        db.session.commit()

        with self.client.session_transaction() as sess:
            sess["_user_id"] = str(self.admin_alpha.id)
            sess["_fresh"] = True

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _sign(self, body):
        return hmac.new(b"test-webhook-secret", body, hashlib.sha256).hexdigest()

    def test_voice_command_parsing(self):
        m, t, q = _parse_voice_call_command("Call Sri from Team Alpha and ask how her health is.")
        self.assertEqual(m, "Sri")
        self.assertEqual(t, "Team Alpha")
        self.assertEqual(q, "how her health is.")

    def test_cross_team_call_blocked(self):
        res = self.client.post(
            "/api/dynamic-calls",
            json={"command": "Call Bob from Team Beta and ask about progress."},
        )
        self.assertEqual(res.status_code, 403)

    @patch("app.requests.post")
    def test_dynamic_call_webhook_and_chat_storage(self, mock_post):
        mock_resp = MagicMock()
        mock_resp.status_code = 201
        mock_resp.content = b'{"campaignId": "camp_dyn_1"}'
        mock_resp.json.return_value = {"campaignId": "camp_dyn_1"}
        mock_post.return_value = mock_resp

        res = self.client.post(
            "/api/dynamic-calls",
            json={
                "command": "Call Sri from Team Alpha and ask about the AI project progress.",
                "conversation_id": self.conv.id,
            },
        )
        self.assertEqual(res.status_code, 201)
        dyn_id = res.get_json()["id"]

        webhook_body = json.dumps({
            "event": "call.completed",
            "data": {
                "call_id": "call_dyn_1",
                "campaign_id": "camp_dyn_1",
                "to": "+919876543210",
                "transcript": [
                    {"role": "agent", "text": "Hi Sri, how is the AI project progress?"},
                    {"role": "user", "text": "It is 80% complete."},
                    {"role": "agent", "text": "Any blockers?"},
                    {"role": "user", "text": "None right now."},
                ],
            },
        }).encode()
        w_res = self.client.post(
            "/taskvox/webhook",
            data=webhook_body,
            headers={"X-TaskVox-Signature": self._sign(webhook_body)},
            content_type="application/json",
        )
        self.assertEqual(w_res.status_code, 200)

        poll_res = self.client.get(f"/api/dynamic-calls/{dyn_id}")
        self.assertEqual(poll_res.status_code, 200)
        data = poll_res.get_json()
        self.assertEqual(data["status"], "completed")
        self.assertEqual(data["response_summary"], "It is 80% complete.")
        self.assertIn("Any blockers?", data["follow_up_qa"])

        msg = Message.query.filter_by(conversation_id=self.conv.id).first()
        self.assertIsNotNone(msg)
        self.assertIn("Administrator's question:", msg.content)
        self.assertIn("It is 80% complete.", msg.content)

    @patch("app.requests.post")
    def test_confirmation_required_before_calling(self, mock_post):
        res = self.client.post(
            "/api/dynamic-calls",
            json={
                "member_name": "Sri",
                "team_name": "Team Alpha",
                "question": "Can you tell me the current progress of our team project?",
                "confirmed": False,
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.get_json()["requires_confirmation"])
        mock_post.assert_not_called()

    @patch("app.voice_client")
    def test_voice_token_registers_initiate_team_call_tool(self, mock_voice_client):
        mock_token = MagicMock()
        mock_token.name = "ephemeral-token-123"
        mock_voice_client.auth_tokens.create.return_value = mock_token

        res = self.client.post("/voice/token")
        self.assertEqual(res.status_code, 200)
        create_kwargs = mock_voice_client.auth_tokens.create.call_args.kwargs
        live_cfg = create_kwargs["config"].live_connect_constraints.config
        self.assertIsNotNone(live_cfg.tools)
        decl_names = [f.name for f in live_cfg.tools[0].function_declarations]
        self.assertIn("list_teams", decl_names)
        self.assertIn("list_team_members", decl_names)
        self.assertIn("lookup_member", decl_names)
        self.assertIn("list_announcements", decl_names)
        self.assertIn("list_dynamic_calls", decl_names)
        self.assertIn("initiate_team_call", decl_names)

    @patch("app.requests.post")
    def test_team_prefix_stripped_for_superadmin(self, mock_post):
        short_team = Team(name="Gamma", is_active=True)
        db.session.add(short_team)
        db.session.flush()
        super_u = User(
            username="super_u",
            email="super@example.com",
            password_hash="h",
            status="approved",
            is_superadmin=True,
        )
        hari = User(
            username="Hari",
            email="hari@example.com",
            password_hash="h",
            status="approved",
            call_consent=True,
            phone="+919876511111",
        )
        db.session.add_all([super_u, hari])
        db.session.flush()
        db.session.add(Membership(user_id=hari.id, team_id=short_team.id, role="member", status="active"))
        db.session.commit()

        with self.client.session_transaction() as sess:
            sess.clear()
            sess["_user_id"] = str(super_u.id)
            sess["_fresh"] = True

        mock_resp = MagicMock()
        mock_resp.status_code = 201
        mock_resp.content = b'{"campaignId": "camp_gamma_1"}'
        mock_resp.json.return_value = {"campaignId": "camp_gamma_1"}
        mock_post.return_value = mock_resp

        res = self.client.post(
            "/api/dynamic-calls",
            json={
                "member_name": "Hari",
                "team_name": "Team Gamma",
                "question": "Can you tell me the current progress of our team project?",
                "confirmed": True,
            },
        )
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.get_json()["team"], "Gamma")

    def test_live_db_tools_teams_members_and_lookup(self):
        # Admin Alpha can see Team Alpha, not Team Beta
        t_res = self.client.get("/api/live/teams")
        self.assertEqual(t_res.status_code, 200)
        team_names = [t["name"] for t in t_res.get_json()["teams"]]
        self.assertIn("Team Alpha", team_names)
        self.assertNotIn("Team Beta", team_names)

        # List members of Team Alpha (no phone numbers exposed)
        m_res = self.client.get("/api/live/teams/members?team=Team%20Alpha")
        self.assertEqual(m_res.status_code, 200)
        members = m_res.get_json()["members"]
        self.assertTrue(any(m["username"] == "Sri" for m in members))
        self.assertNotIn("phone", members[0])

        # Cross-team member listing blocked
        m_beta = self.client.get("/api/live/teams/members?team=Team%20Beta")
        self.assertEqual(m_beta.status_code, 403)

        # Lookup member
        l_res = self.client.get("/api/live/members/lookup?query=Sri")
        self.assertEqual(l_res.status_code, 200)
        self.assertEqual(len(l_res.get_json()["matches"]), 1)
        self.assertFalse(l_res.get_json()["ambiguous"])

        # Multi-token partial name lookup (e.g. 'Sri R' matches 'Sri')
        l_multi = self.client.get("/api/live/members/lookup?query=Sri%20R")
        self.assertEqual(l_multi.status_code, 200)
        self.assertEqual(len(l_multi.get_json()["matches"]), 1)

        # Unknown member
        u_res = self.client.get("/api/live/members/lookup?query=NonExistent")
        self.assertEqual(u_res.status_code, 200)
        self.assertEqual(len(u_res.get_json()["matches"]), 0)

    @patch("app.requests.post")
    def test_no_consent_member_cannot_be_called(self, mock_post):
        no_consent = User(
            username="NoConsent",
            email="nc@example.com",
            password_hash="h",
            status="approved",
            call_consent=False,
            phone="+919876522222",
        )
        db.session.add(no_consent)
        db.session.flush()
        db.session.add(Membership(user_id=no_consent.id, team_id=self.team_alpha.id, role="member", status="active"))
        db.session.commit()

        res = self.client.post(
            "/api/dynamic-calls",
            json={
                "member_name": "NoConsent",
                "team_name": "Team Alpha",
                "question": "Status?",
                "confirmed": True,
            },
        )
        self.assertEqual(res.status_code, 404)
        mock_post.assert_not_called()

    def test_live_announcements_and_dynamic_calls_endpoints(self):
        a_res = self.client.get("/api/live/announcements")
        self.assertEqual(a_res.status_code, 200)
        self.assertIn("announcements", a_res.get_json())

        d_res = self.client.get("/api/live/dynamic-calls")
        self.assertEqual(d_res.status_code, 200)
        self.assertIn("calls", d_res.get_json())

        # Cross-team access blocked
        x_res = self.client.get("/api/live/announcements?team=Team%20Beta")
        self.assertEqual(x_res.status_code, 403)


if __name__ == "__main__":
    unittest.main()
