import hashlib
import hmac
import json
import os
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ["TASKVOX_API_KEY"] = "test-api-key"
os.environ["TASKVOX_AGENT_ID"] = "test-luna-agent-id"
os.environ["TASKVOX_WEBHOOK_SECRET"] = "test-webhook-secret"

from app import (
    Announcement,
    AnnouncementRecipient,
    Membership,
    Team,
    User,
    app,
    db,
)


class TaskVoxIntegrationTests(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
        self.client = app.test_client()
        self.ctx = app.app_context()
        self.ctx.push()
        db.create_all()

        self.admin = User(
            username="superadmin",
            email="admin@example.com",
            password_hash="test-hash",
            status="approved",
            is_superadmin=True,
        )
        self.team = Team(name="Alpha", is_active=True)
        db.session.add_all([self.admin, self.team])
        db.session.flush()

        self.eligible_user_1 = User(
            username="alice",
            email="alice@example.com",
            password_hash="test-hash",
            status="approved",
            is_superadmin=False,
            call_consent=True,
            phone="+15550001111",
        )
        self.eligible_user_2 = User(
            username="charlie",
            email="charlie@example.com",
            password_hash="test-hash",
            status="approved",
            is_superadmin=False,
            call_consent=True,
            phone="+15550003333",
        )
        self.no_consent_user = User(
            username="bob",
            email="bob@example.com",
            password_hash="test-hash",
            status="approved",
            is_superadmin=False,
            call_consent=False,
            phone="+15550002222",
        )
        db.session.add_all([
            self.eligible_user_1,
            self.eligible_user_2,
            self.no_consent_user,
        ])
        db.session.flush()

        db.session.add_all([
            Membership(user_id=self.eligible_user_1.id, team_id=self.team.id, status="active"),
            Membership(user_id=self.eligible_user_2.id, team_id=self.team.id, status="active"),
            Membership(user_id=self.no_consent_user.id, team_id=self.team.id, status="active"),
        ])
        db.session.commit()

        with self.client.session_transaction() as sess:
            sess["_user_id"] = str(self.admin.id)
            sess["_fresh"] = True

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _sign(self, body_bytes):
        return hmac.new(
            b"test-webhook-secret",
            body_bytes,
            hashlib.sha256,
        ).hexdigest()

    @patch("app.requests.post")
    def test_documented_campaign_payload_and_idempotency(self, mock_post):
        announcement = Announcement(
            team_id=self.team.id,
            created_by=self.admin.id,
            message="Exact admin announcement.",
            status="draft",
        )
        db.session.add(announcement)
        db.session.flush()
        rec_1 = AnnouncementRecipient(
            announcement_id=announcement.id,
            user_id=self.eligible_user_1.id,
            status="pending",
        )
        rec_2 = AnnouncementRecipient(
            announcement_id=announcement.id,
            user_id=self.eligible_user_2.id,
            status="pending",
        )
        rec_no_consent = AnnouncementRecipient(
            announcement_id=announcement.id,
            user_id=self.no_consent_user.id,
            status="pending",
        )
        db.session.add_all([rec_1, rec_2, rec_no_consent])
        db.session.commit()

        mock_resp = MagicMock()
        mock_resp.status_code = 201
        mock_resp.json.return_value = {"campaignId": "camp_doc_123"}
        mock_post.return_value = mock_resp

        res = self.client.post(f"/admin/announcements/{announcement.id}/start")
        self.assertEqual(res.status_code, 302)
        mock_post.assert_called_once()

        sent_json = mock_post.call_args.kwargs["json"]
        self.assertEqual(sent_json["name"], f"Announcement #{announcement.id}")
        self.assertEqual(sent_json["agentId"], "test-luna-agent-id")
        self.assertIs(sent_json["autoStart"], True)
        self.assertEqual(len(sent_json["numbers"]), 2)
        self.assertEqual(sent_json["numbers"][0]["number"], "+15550001111")
        self.assertEqual(
            sent_json["numbers"][0]["variables"]["announcement"],
            "Exact admin announcement.",
        )

        db.session.refresh(announcement)
        db.session.refresh(rec_1)
        db.session.refresh(rec_2)
        self.assertEqual(announcement.status, "in_progress")
        self.assertEqual(announcement.provider_campaign_id, "camp_doc_123")
        self.assertEqual(rec_1.status, "initiated")
        self.assertEqual(rec_2.status, "initiated")

        # Idempotency: second start must not call TaskVox again
        res2 = self.client.post(f"/admin/announcements/{announcement.id}/start")
        self.assertEqual(res2.status_code, 302)
        self.assertEqual(mock_post.call_count, 1)

    def test_webhook_individual_matching_and_campaign_completed(self):
        announcement = Announcement(
            team_id=self.team.id,
            created_by=self.admin.id,
            message="Test message",
            status="in_progress",
            provider_campaign_id="camp_match_1",
        )
        db.session.add(announcement)
        db.session.flush()
        rec_1 = AnnouncementRecipient(
            announcement_id=announcement.id,
            user_id=self.eligible_user_1.id,
            status="initiated",
        )
        rec_2 = AnnouncementRecipient(
            announcement_id=announcement.id,
            user_id=self.eligible_user_2.id,
            status="initiated",
        )
        db.session.add_all([rec_1, rec_2])
        db.session.commit()

        # Invalid signature rejected
        bad_body = json.dumps({"event": "call.completed", "data": {"call_id": "c1"}}).encode()
        res_bad = self.client.post(
            "/taskvox/webhook",
            data=bad_body,
            headers={"X-TaskVox-Signature": "invalid"},
            content_type="application/json",
        )
        self.assertEqual(res_bad.status_code, 401)

        # Recipient 1 matched via campaign_id + to (boolean True) -> "Yes"
        body_1 = json.dumps({
            "event": "call.completed",
            "data": {
                "call_id": "call_r1",
                "campaign_id": "camp_match_1",
                "to": "+15550001111",
                "lead": {"collected_fields": {"understood": True}},
            },
        }).encode()
        res_1 = self.client.post(
            "/taskvox/webhook",
            data=body_1,
            headers={"X-TaskVox-Signature": self._sign(body_1)},
            content_type="application/json",
        )
        self.assertEqual(res_1.status_code, 200)

        # Recipient 2 matched via campaign_id + to (even with country code difference) -> No
        body_2 = json.dumps({
            "event": "call.completed",
            "data": {
                "call_id": "call_r2",
                "campaign_id": "camp_match_1",
                "to": "+915550003333",
                "lead": {"collected_fields": {"understood": "No"}},
            },
        }).encode()
        res_2 = self.client.post(
            "/taskvox/webhook",
            data=body_2,
            headers={"X-TaskVox-Signature": self._sign(body_2)},
            content_type="application/json",
        )
        self.assertEqual(res_2.status_code, 200)

        db.session.refresh(rec_1)
        db.session.refresh(rec_2)
        self.assertEqual(rec_1.provider_call_id, "call_r1")
        self.assertEqual(rec_1.status, "completed")
        self.assertEqual(rec_1.understood, "Yes")

        self.assertEqual(rec_2.provider_call_id, "call_r2")
        self.assertEqual(rec_2.status, "completed")
        self.assertEqual(rec_2.understood, "No")

        # Duplicate webhook for recipient 1 ignored safely
        res_dup = self.client.post(
            "/taskvox/webhook",
            data=body_1,
            headers={"X-TaskVox-Signature": self._sign(body_1)},
            content_type="application/json",
        )
        self.assertEqual(res_dup.status_code, 200)
        self.assertTrue(res_dup.get_json()["duplicate"])

        # campaign.completed marks announcement completed
        body_camp = json.dumps({
            "event": "campaign.completed",
            "data": {"campaign_id": "camp_match_1"},
        }).encode()
        res_camp = self.client.post(
            "/taskvox/webhook",
            data=body_camp,
            headers={"X-TaskVox-Signature": self._sign(body_camp)},
            content_type="application/json",
        )
        self.assertEqual(res_camp.status_code, 200)
        db.session.refresh(announcement)
        self.assertEqual(announcement.status, "completed")

    def test_webhook_call_failed(self):
        announcement = Announcement(
            team_id=self.team.id,
            created_by=self.admin.id,
            message="Test message",
            status="in_progress",
            provider_campaign_id="camp_fail_1",
        )
        db.session.add(announcement)
        db.session.flush()
        rec = AnnouncementRecipient(
            announcement_id=announcement.id,
            user_id=self.eligible_user_1.id,
            status="initiated",
            provider_call_id="call_fail_1",
        )
        db.session.add(rec)
        db.session.commit()

        body = json.dumps({
            "event": "call.failed",
            "data": {"call_id": "call_fail_1"},
        }).encode()
        res = self.client.post(
            "/taskvox/webhook",
            data=body,
            headers={"X-TaskVox-Signature": self._sign(body)},
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 200)
        db.session.refresh(rec)
        self.assertEqual(rec.status, "failed")
        self.assertIsNone(rec.understood)

    def test_preserves_actual_spoken_responses_and_transcript_fallback(self):
        announcement = Announcement(
            team_id=self.team.id,
            created_by=self.admin.id,
            message="Spoken response test",
            status="in_progress",
            provider_campaign_id="camp_spoken_1",
        )
        db.session.add(announcement)
        db.session.flush()

        for idx, val in enumerate(["Yes", "No", "Okay", "I understood", "Please explain again"]):
            rec = AnnouncementRecipient(
                announcement_id=announcement.id,
                user_id=self.eligible_user_1.id if idx == 0 else (
                    self.eligible_user_2.id if idx == 1 else self.no_consent_user.id
                ),
                status="initiated",
                provider_call_id=f"call_spoken_{idx}",
            )
            if idx >= 2:
                # Use distinct call_ids on a fresh recipient-less-constraint check via unique users
                continue
            db.session.add(rec)
        db.session.commit()

        # Test direct string responses via webhook
        for idx, val in enumerate(["Okay", "I understood", "Please explain again"]):
            u = User(
                username=f"spoken_{idx}",
                email=f"spoken_{idx}@example.com",
                password_hash="test-hash",
                status="approved",
                call_consent=True,
                phone=f"+1555000999{idx}",
            )
            db.session.add(u)
            db.session.flush()
            r = AnnouncementRecipient(
                announcement_id=announcement.id,
                user_id=u.id,
                status="initiated",
                provider_call_id=f"call_custom_{idx}",
            )
            db.session.add(r)
            db.session.commit()

            body = json.dumps({
                "event": "call.completed",
                "data": {
                    "call_id": f"call_custom_{idx}",
                    "lead": {"collected_fields": {"understood": val}},
                },
            }).encode()
            res = self.client.post(
                "/taskvox/webhook",
                data=body,
                headers={"X-TaskVox-Signature": self._sign(body)},
                content_type="application/json",
            )
            self.assertEqual(res.status_code, 200)
            db.session.refresh(r)
            self.assertEqual(r.understood, val)

        # Test transcript fallback when collected_fields.understood is missing
        u_tr = User(
            username="spoken_tr",
            email="spoken_tr@example.com",
            password_hash="test-hash",
            status="approved",
            call_consent=True,
            phone="+15550008888",
        )
        db.session.add(u_tr)
        db.session.flush()
        r_tr = AnnouncementRecipient(
            announcement_id=announcement.id,
            user_id=u_tr.id,
            status="initiated",
            provider_call_id="call_tr_1",
        )
        db.session.add(r_tr)
        db.session.commit()

        body_tr = json.dumps({
            "event": "call.completed",
            "data": {
                "call_id": "call_tr_1",
                "transcript": [
                    {"role": "agent", "text": "Did you understand this announcement?"},
                    {"role": "user", "text": "Please explain again"},
                ],
            },
        }).encode()
        res_tr = self.client.post(
            "/taskvox/webhook",
            data=body_tr,
            headers={"X-TaskVox-Signature": self._sign(body_tr)},
            content_type="application/json",
        )
        self.assertEqual(res_tr.status_code, 200)
        db.session.refresh(r_tr)
        self.assertEqual(r_tr.understood, "Please explain again")

    @patch("app.requests.post")
    def test_started_false_saves_campaign_id_and_retry_reuses_it(self, mock_post):
        announcement = Announcement(
            team_id=self.team.id,
            created_by=self.admin.id,
            message="TRAI window test",
            status="draft",
        )
        db.session.add(announcement)
        db.session.flush()
        rec = AnnouncementRecipient(
            announcement_id=announcement.id,
            user_id=self.eligible_user_1.id,
            status="pending",
        )
        db.session.add(rec)
        db.session.commit()

        # First attempt: campaign created (475a5b22) but started=False
        resp_1 = MagicMock()
        resp_1.status_code = 201
        resp_1.json.return_value = {
            "campaignId": "475a5b22",
            "started": False,
            "startError": "Calling is only allowed between 09:00-20:00 IST (TRAI rules).",
        }
        # Second attempt (retry): calls /campaigns/475a5b22/start
        resp_2 = MagicMock()
        resp_2.status_code = 200
        resp_2.json.return_value = {"started": True}
        mock_post.side_effect = [resp_1, resp_2]

        res_1 = self.client.post(f"/admin/announcements/{announcement.id}/start")
        self.assertEqual(res_1.status_code, 302)
        db.session.refresh(announcement)
        self.assertEqual(announcement.provider_campaign_id, "475a5b22")
        self.assertEqual(announcement.status, "draft")

        res_2 = self.client.post(f"/admin/announcements/{announcement.id}/start")
        self.assertEqual(res_2.status_code, 302)
        self.assertEqual(mock_post.call_count, 2)
        self.assertTrue(
            mock_post.call_args_list[1].args[0].endswith("/campaigns/475a5b22/start")
        )
        db.session.refresh(announcement)
        self.assertEqual(announcement.status, "in_progress")


if __name__ == "__main__":
    unittest.main()
