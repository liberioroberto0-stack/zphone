from __future__ import annotations

import hashlib
import io
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from zphone.engine_bridge import PhoneController, VIDEO_PREVIEW, VIDEO_REMOTE
from zphone.models import (
    CallRecord,
    ChatMessage,
    Contact,
    ENC_NONE,
    ENC_ZRTP,
    SipAccount,
    TRANSPORT_TLS,
    format_duration,
    normalize_sip_uri,
)
from zphone.storage import Storage
from zphone.updater import RELEASES_PAGE, ReleaseInfo, download_release_asset


class TestModels(unittest.TestCase):
    def test_normalize_sip_uri(self) -> None:
        self.assertEqual(normalize_sip_uri("101", "pbx.example.com"), "sip:101@pbx.example.com")
        self.assertEqual(normalize_sip_uri("alice@Example.COM"), "sip:alice@example.com")
        self.assertEqual(
            normalize_sip_uri('"Alice" <sips:alice@Example.COM;transport=tls>'),
            "sip:alice@example.com",
        )
        self.assertEqual(format_duration(65), "01:05")
        self.assertEqual(format_duration(3661), "01:01:01")


class TestStorage(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"
        self.storage = Storage(self.db_path)

    def tearDown(self) -> None:
        self.storage.close()
        self.tmp.cleanup()

    def test_accounts_crud(self) -> None:
        a1 = self.storage.save_account(
            SipAccount(
                display_name="Work",
                username="100",
                password="secret",
                domain="sip.work.local",
                port=5061,
                transport=TRANSPORT_TLS,
                encryption=ENC_ZRTP,
            )
        )
        self.assertTrue(a1.id > 0)
        self.assertTrue(a1.is_default)

        a2 = self.storage.save_account(
            SipAccount(
                display_name="Home",
                username="200",
                domain="sip.home.local",
            )
        )
        self.assertFalse(a2.is_default)
        self.storage.set_default_account(a2.id)
        self.assertEqual(self.storage.get_default_account().id, a2.id)

        self.storage.delete_account(a2.id)
        self.assertEqual(len(self.storage.list_accounts()), 1)
        self.assertEqual(self.storage.get_default_account().id, a1.id)

    def test_contacts_and_name_resolution(self) -> None:
        c = self.storage.save_contact(
            Contact(name="Алиса", sip_uri="alice@example.com", phone="101", favorite=True)
        )
        self.assertEqual(c.sip_uri, "sip:alice@example.com")
        self.assertEqual(self.storage.resolve_name("sip:alice@example.com"), "Алиса")
        self.assertEqual(len(self.storage.list_contacts(query="Алис", favorites_only=True)), 1)

    def test_call_history_and_filters(self) -> None:
        self.storage.add_call_record(
            CallRecord(
                direction="incoming",
                remote_uri="sip:bob@example.com",
                status="missed",
                has_video=False,
            )
        )
        self.storage.add_call_record(
            CallRecord(
                direction="outgoing",
                remote_uri="sip:alice@example.com",
                status="answered",
                duration_sec=120,
                has_video=True,
                encryption="ZRTP",
                zrtp_verified=True,
            )
        )
        self.assertEqual(len(self.storage.list_call_history("all")), 2)
        self.assertEqual(len(self.storage.list_call_history("missed")), 1)
        self.assertEqual(len(self.storage.list_call_history("video")), 1)

    def test_messages_and_unread_counts(self) -> None:
        self.storage.add_message(
            ChatMessage(
                peer_uri="sip:alice@example.com",
                direction="in",
                body="Привет!",
                timestamp=int(time.time()),
                is_read=False,
            )
        )
        self.assertEqual(self.storage.total_unread_messages(), 1)
        convs = self.storage.list_conversations()
        self.assertEqual(len(convs), 1)
        self.assertEqual(convs[0].unread_count, 1)

        self.storage.mark_conversation_read("sip:alice@example.com")
        self.assertEqual(self.storage.total_unread_messages(), 0)

    def test_conversations_are_scoped_to_the_sip_account(self) -> None:
        peer = "sip:alice@example.com"
        for account_id in (1, 2):
            self.storage.add_message(ChatMessage(account_id=account_id, peer_uri=peer, body=str(account_id)))
        self.assertEqual({c.account_id: c.unread_count for c in self.storage.list_conversations()}, {1: 1, 2: 1})
        self.storage.mark_conversation_read(peer, account_id=1)
        self.assertFalse(self.storage.get_messages(peer, account_id=2)[0].is_read)
        self.storage.delete_conversation(peer, account_id=1)
        self.assertEqual(self.storage.get_messages(peer, account_id=1), [])
        self.assertEqual([msg.body for msg in self.storage.get_messages(peer, account_id=2)], ["2"])


class TestControllerDemoFlow(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.storage = Storage(Path(self.tmp.name) / "ctrl.db")
        self.ctrl = PhoneController(self.storage, force_demo=True)
        self.ctrl.start()

    def tearDown(self) -> None:
        self.ctrl.stop()
        self.storage.close()
        self.tmp.cleanup()

    def test_incoming_video_zrtp_call_and_history(self) -> None:
        cid = self.ctrl.engine.simulate_incoming_call(
            uri="sip:bob@demo.local", name="Bob", with_video=True
        )
        self.assertIn(cid, self.ctrl.active_calls)
        self.assertEqual(self.ctrl.active_calls[cid].state, "incoming")

        self.ctrl.accept_call(cid, with_video=True)
        call = self.ctrl.active_calls[cid]
        self.assertEqual(call.state, "streams_running")
        self.assertEqual(call.encryption_mode, "ZRTP")
        self.assertTrue(bool(call.sas_token))
        self.assertFalse(call.sas_verified)

        # Verify ZRTP SAS
        self.ctrl.set_zrtp_verified(cid, True)
        self.assertTrue(self.ctrl.active_calls[cid].sas_verified)

        # Hold & resume
        self.ctrl.toggle_hold(cid)
        self.assertTrue(self.ctrl.active_calls[cid].is_paused)
        self.ctrl.toggle_hold(cid)
        self.assertFalse(self.ctrl.active_calls[cid].is_paused)

        # Poll video frames (both remote & local preview)
        rem = self.ctrl.engine.poll_video_frame(VIDEO_REMOTE)
        prev = self.ctrl.engine.poll_video_frame(VIDEO_PREVIEW)
        self.assertIsNotNone(rem)
        self.assertIsNotNone(prev)
        self.assertEqual(len(rem[0]), rem[1] * rem[2] * 3)

        # Record & hangup -> must log into SQLite history with ZRTP verified
        self.assertTrue(self.ctrl.toggle_recording(cid))
        self.ctrl.hangup_call(cid)
        self.assertNotIn(cid, self.ctrl.active_calls)

        hist = self.ctrl.storage.list_call_history()
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0].status, "answered")
        self.assertEqual(hist[0].encryption, "ZRTP")
        self.assertTrue(hist[0].zrtp_verified)
        self.assertTrue(hist[0].has_video)

    def test_sip_message_storage(self) -> None:
        msg = self.ctrl.send_sip_message("sip:alice@demo.local", "Hello via SIP MESSAGE")
        self.assertIsNotNone(msg)
        thread = self.ctrl.storage.get_messages("sip:alice@demo.local")
        self.assertEqual(len(thread), 1)
        self.assertEqual(thread[0].body, "Hello via SIP MESSAGE")

    def test_direct_dial_uses_per_call_media_policy(self) -> None:
        acc = self.storage.save_account(SipAccount(username="alice", domain="pbx.example.com", encryption=ENC_NONE))
        self.storage.set_setting("mandatory_encryption", "1")
        with patch.object(self.ctrl.engine, "call", return_value=7) as invite, patch.object(
            self.ctrl.engine, "set_media_encryption"
        ) as change_core_policy:
            self.ctrl.make_call("192.0.2.10:5060")
            invite.assert_called_once_with(0, "sip:192.0.2.10:5060", False, ENC_ZRTP, True)
            self.ctrl.make_call('"Bob" <sips:bob@pbx.example.com;transport=tls>')
            invite.assert_called_with(acc.id, "sips:bob@pbx.example.com;transport=tls", False, ENC_ZRTP, True)
            change_core_policy.assert_not_called()

    def test_failed_recording_does_not_update_call(self) -> None:
        call_id = self.ctrl.engine.simulate_incoming_call("sip:peer@demo.local", "Peer")
        with patch.object(self.ctrl.engine, "start_recording", return_value=-1):
            self.assertFalse(self.ctrl.toggle_recording(call_id))
        self.assertEqual(self.ctrl.active_calls[call_id].recording_path, "")

    def test_codec_selection_and_persistence(self) -> None:
        audio_codecs = self.ctrl.get_codecs(is_video=False)
        video_codecs = self.ctrl.get_codecs(is_video=True)
        self.assertTrue(len(audio_codecs) > 0)
        self.assertTrue(len(video_codecs) > 0)

        target = audio_codecs[0]
        orig = target.enabled
        self.ctrl.set_codec_enabled(target, not orig)
        updated = [c for c in self.ctrl.get_codecs(is_video=False) if c.key == target.key][0]
        self.assertEqual(updated.enabled, not orig)

        # Verify persistence across controller restart
        ctrl2 = PhoneController(self.storage, force_demo=True)
        ctrl2.start()
        reloaded = [c for c in ctrl2.get_codecs(is_video=False) if c.key == target.key][0]
        self.assertEqual(reloaded.enabled, not orig)
        ctrl2.stop()

    def test_ui_modules_importable(self) -> None:
        import zphone.app
        import zphone.notifications
        import zphone.tray
        import zphone.ui.call_view
        import zphone.ui.chat_view
        import zphone.ui.contacts_view
        import zphone.ui.dialer_view
        import zphone.ui.history_view
        import zphone.ui.main_window
        import zphone.ui.settings_dialog

        self.assertTrue(hasattr(zphone.app, "ZPhoneApplication"))


class TestUpdater(unittest.TestCase):
    def test_verify_release_digest(self) -> None:
        payload = b"test artifact"
        digest = hashlib.sha256(payload).hexdigest()
        info = ReleaseInfo(
            True, "v2.0.0", "Update", asset_url=RELEASES_PAGE + "/download/v2.0.0/zphone.deb",
            asset_name="zphone.deb", asset_size=len(payload), asset_sha256=digest,
        )
        with tempfile.TemporaryDirectory() as temp, patch(
            "zphone.updater.tempfile.mkdtemp", return_value=str(Path(temp) / "download")
        ):
            out_dir = Path(temp) / "download"
            out_dir.mkdir()
            with patch("zphone.updater.urllib.request.urlopen", return_value=io.BytesIO(payload)):
                self.assertEqual(Path(download_release_asset(info)).read_bytes(), payload)
            with patch("zphone.updater.urllib.request.urlopen", return_value=io.BytesIO(b"x" * len(payload))):
                with self.assertRaises(RuntimeError):
                    download_release_asset(info)
            self.assertFalse(out_dir.exists())


if __name__ == "__main__":
    unittest.main()
