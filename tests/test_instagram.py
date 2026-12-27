"""All Meta and hosted video interactions in these tests are mocked."""

import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, call, patch
from urllib.parse import parse_qs

from studio import instagram as ig


class InstagramTest(TestCase):
    account = {"id": "42", "username": "example_creator"}
    instagram_account = {"user_id": "42", "username": "example_creator"}
    link = "https://www.instagram.com/reel/ABC123/"
    post = {"id": "20", "username": "example_creator", "permalink": link}
    recent = {"data": [{"id": "31", "caption": "Another caption"}, {"id": "18"}]}
    ready = (account, recent, {"id": "10"}, {"success": True}, {"status_code": "FINISHED"})
    hosted = "https://cdn.example.com/file.mp4"

    def setUp(self):
        self.enterContext(patch.object(ig, "USERNAME", "example_creator"))
        self.enterContext(patch.dict(os.environ, {
            "VOIDCLIPS_IG_MODE": "facebook", "VOIDCLIPS_IG_TOKEN": "fake-token",
            "VOIDCLIPS_IG_VERSION": "v27.0", "VOIDCLIPS_IG_USER_ID": "42",
        }))
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(ig, "_RECEIPTS", self.root / "receipts"))
        self.video = self.root / "approved.mp4"
        self.video.write_bytes(b"approved mp4 bytes")
        self.digest = hashlib.sha256(self.video.read_bytes()).hexdigest()
        self.conn = self.enterContext(patch.object(ig, "HTTPSConnection")).return_value
        self.cdn = self.enterContext(patch.object(ig, "_PublicHTTPS")).return_value
        self.sleep = self.enterContext(patch.object(ig.time, "sleep"))
        self.progress, self.created = Mock(), Mock()

    def responses(self, *items):
        def response(data):
            if isinstance(data, BaseException):
                return data
            status, body = data if isinstance(data, tuple) else (200, data)
            res = Mock(status=status)
            res.read.return_value = json.dumps(body).encode()
            return res
        self.conn.getresponse.side_effect = [response(item) for item in items]

    def publish(self, **kwargs):
        return ig.publish(self.video, "My caption #science", self.progress, self.created, **kwargs)

    def submissions(self):
        return [c for c in self.conn.request.call_args_list if c.args[1].endswith("/media_publish")]

    def test_account_must_be_explicit_and_valid(self):
        for name in ("", "@other", "bad/path", "a" * 31):
            with self.subTest(name=name), patch.dict(os.environ, VOIDCLIPS_IG_USERNAME=name):
                with patch.object(ig, "USERNAME", ig._username()):
                    self.assertFalse(ig.status()["configured"])
                    with self.assertRaises(ig.PublishError):
                        self.publish()
        self.conn.request.assert_not_called()
        with patch.dict(os.environ, VOIDCLIPS_IG_USERNAME="Example_Creator"):
            self.assertEqual(ig._username(), "example_creator")

    def test_config_is_private_and_local(self):
        self.assertTrue(ig.status()["configured"])
        self.assertFalse(ig.status()["requires_video_url"])
        self.assertNotIn("fake-token", str(ig.status()))
        del os.environ["VOIDCLIPS_IG_TOKEN"]
        self.assertFalse(ig.status()["configured"])
        with self.assertRaises(ig.PublishError):
            self.publish()
        self.conn.request.assert_not_called()

    def test_wrong_account_stops_before_upload(self):
        self.responses({"id": "42", "username": "another"})
        with self.assertRaisesRegex(ig.PublishError, "does not match"):
            self.publish()
        self.assertEqual(self.conn.request.call_count, 1)
        self.created.assert_not_called()

    def test_changed_file_stops_before_network(self):
        self.video.write_bytes(b"not reviewed")
        with self.assertRaisesRegex(ig.PublishError, "changed"):
            self.publish(expected_digest=self.digest)
        self.conn.request.assert_not_called()
        self.assertIsNone(ig.receipt_for(self.digest))

    def test_duplicate_recent_caption_blocks_upload_in_both_modes(self):
        recent = {"data": [{"id": "1", "caption": "Another post"}, {"id": "2", "caption": "My caption #science"}]}
        self.responses(self.account, recent, self.instagram_account, recent)
        for mode in ("facebook", "instagram"):
            os.environ["VOIDCLIPS_IG_MODE"] = mode
            with self.assertRaises(ig.DuplicateCaptionError):
                self.publish(video_url=self.hosted if mode == "instagram" else "")
        self.assertTrue(all(c.args[0] == "GET" for c in self.conn.request.call_args_list))
        self.cdn.request.assert_not_called()
        self.created.assert_not_called()
        self.assertIsNone(ig.receipt_for(self.digest))

    def test_recent_media_unavailable_blocks_upload(self):
        for recent in ({}, {"data": {}}, {"data": ["invalid"]}, {"data": [{"id": "9", "caption": []}]}):
            self.responses(self.account, recent)
            with self.assertRaisesRegex(ig.PublishError, "recent"):
                self.publish()
        self.assertTrue(all(c.args[0] == "GET" for c in self.conn.request.call_args_list))

    def test_rechecks_recent_posts_after_a_slow_upload(self):
        self.responses(*self.ready, {"data": [{"id": "33", "caption": "My caption #science"}]})
        before = Mock()
        with patch.object(ig, "time") as clock:
            clock.monotonic.side_effect = [0, 62]
            with self.assertRaises(ig.DuplicateCaptionError):
                self.publish(before_publish=before)
        self.created.assert_called_once_with("10")
        before.assert_not_called()
        self.assertFalse(self.submissions())
        self.assertIsNone(ig.receipt_for(self.digest))

    def test_local_upload_and_receipt(self):
        self.responses(self.account, self.recent, {"id": "10", "uri": "https://untrusted.example"},
                       {"success": True}, {"status_code": "IN_PROGRESS"},
                       {"status_code": "FINISHED"}, {"id": "20"}, self.post)
        before = Mock()
        self.assertEqual(self.publish(ai_generated=True, expected_digest=self.digest, before_publish=before),
                         {"id": "20", "permalink": self.link})
        self.created.assert_called_once_with("10")
        before.assert_called_once_with()
        self.sleep.assert_called_once_with(60)
        calls = self.conn.request.call_args_list
        self.assertEqual([c.args[1] for c in calls], [
            "/v27.0/42?fields=id%2Cusername", "/v27.0/42/media?fields=id%2Ccaption&limit=25", "/v27.0/42/media",
            "/ig-api-upload/v27.0/10", "/v27.0/10?fields=status_code",
            "/v27.0/10?fields=status_code", "/v27.0/42/media_publish",
            "/v27.0/20?fields=id%2Cusername%2Cpermalink",
        ])
        self.assertEqual(parse_qs(calls[2].args[2])[b"is_ai_generated"], [b"true"])
        self.assertEqual(calls[3].args[3]["file_size"], str(self.video.stat().st_size))
        self.assertEqual(calls[3].args[3]["Authorization"], "OAuth fake-token")
        self.assertEqual(calls[6].args[2], b"creation_id=10")
        self.assertNotIn("fake-token", str([c.args[1] for c in calls]))
        receipt = next(ig._RECEIPTS.glob("*.json")).read_text()
        self.assertEqual(ig.receipt_for(self.digest), {
            "state": "published", "container": "10", "id": "20", "permalink": self.link,
        })
        self.assertNotIn("fake-token", receipt)
        self.assertNotIn("My caption", receipt)
        with self.assertRaisesRegex(ig.UncertainPublishError, "already"):
            self.publish()
        self.assertEqual(self.conn.request.call_count, 8)

    def test_hosted_upload_matches_approved_mp4(self):
        os.environ["VOIDCLIPS_IG_MODE"] = "instagram"
        self.assertTrue(ig.status()["requires_video_url"])
        self.responses(self.instagram_account, self.recent, {"id": "10"}, {"status_code": "FINISHED"},
                       {"id": "20"}, *[OSError("fake-token")] * 3)
        self.cdn.getresponse.return_value.status = 200
        self.cdn.getresponse.return_value.read.side_effect = [self.video.read_bytes(), b""]
        self.assertEqual(self.publish(video_url=self.hosted), {"id": "20", "permalink": ""})
        self.cdn.request.assert_called_once_with("GET", "/file.mp4")
        self.assertEqual(self.conn.request.call_args_list[0].args[1], "/v27.0/me?fields=user_id%2Cusername")
        params = parse_qs(self.conn.request.call_args_list[2].args[2])
        self.assertEqual(params[b"video_url"], [self.hosted.encode()])
        self.assertNotIn(b"upload_type", params)
        self.assertEqual(len(self.submissions()), 1)
        self.assertEqual(ig.receipt_for(self.digest)["id"], "20")

    def test_hosted_mismatch_and_redirect_fail_closed(self):
        os.environ["VOIDCLIPS_IG_MODE"] = "instagram"
        self.responses(self.instagram_account, self.recent, self.instagram_account, self.recent)
        self.cdn.getresponse.return_value.status = 200
        self.cdn.getresponse.return_value.read.side_effect = [b"other file", b""]
        with self.assertRaisesRegex(ig.PublishError, "differs"):
            self.publish(video_url=self.hosted)
        self.cdn.getresponse.return_value.status = 302
        with self.assertRaisesRegex(ig.PublishError, "redirect"):
            self.publish(video_url=self.hosted)
        self.assertEqual(self.conn.request.call_count, 4)
        self.created.assert_not_called()

    def test_invalid_hosted_url(self):
        for url in ("http://example.com", "https://x@y/", "https://example.com:8000/file", ""):
            with self.assertRaises(ig.PublishError):
                ig._verify_url(url, 3, hashlib.sha256(b"abc").hexdigest())
        self.cdn.request.assert_not_called()

    def test_processing_timeout_never_publishes(self):
        self.responses(self.account, self.recent, {"id": "10"}, {"success": True},
                       *[{"status_code": "IN_PROGRESS"}] * 6)
        with self.assertRaisesRegex(ig.PublishError, "pending"):
            self.publish()
        self.assertEqual(self.sleep.call_count, 5)
        self.assertFalse(self.submissions())
        self.assertIsNone(ig.receipt_for(self.digest))

    def test_lost_publish_response_blocks_repost(self):
        self.responses(*self.ready, TimeoutError("fake-token"))
        with self.assertRaisesRegex(ig.UncertainPublishError, "unconfirmed") as failed:
            self.publish()
        self.assertNotIn("fake-token", str(failed.exception))
        self.assertEqual(ig.receipt_for(self.digest), {
            "state": "unconfirmed", "container": "10", "id": "", "permalink": "",
        })
        self.video = self.video.rename(self.root / "renamed.mp4")
        with self.assertRaisesRegex(ig.UncertainPublishError, "already"):
            self.publish()
        self.assertEqual(self.conn.request.call_count, 6)
        self.sleep.assert_not_called()

    def test_retries_only_transient_reads(self):
        self.responses(TimeoutError("fake-token"), (503, {}), *self.ready, {"id": "20"}, self.post)
        self.assertEqual(self.publish()["permalink"], self.link)
        self.assertEqual(self.sleep.call_args_list, [call(1), call(3)])
        self.assertEqual([c.args[0] for c in self.conn.request.call_args_list[:3]], ["GET"] * 3)
        self.assertEqual(len(self.submissions()), 1)

    def test_rate_limit_does_not_trigger_host_retries(self):
        self.responses((429, {"error": {"is_transient": True}}))
        with self.assertRaisesRegex(ig.PublishError, "limited"):
            self.publish()
        self.sleep.assert_not_called()
        self.assertEqual(self.conn.request.call_count, 1)

    def test_create_and_upload_failures_never_retry(self):
        self.responses(self.account, self.recent, (502, {}))
        with self.assertRaises(ig.PublishError):
            self.publish()
        self.responses(self.account, self.recent, {"id": "10"}, TimeoutError("fake-token"))
        with self.assertRaises(ig.PublishError):
            self.publish()
        self.sleep.assert_not_called()
        self.assertFalse(self.submissions())
        self.assertIsNone(ig.receipt_for(self.digest))

    def test_approval_revoked_after_processing_blocks_final_post(self):
        self.responses(*self.ready)
        before = Mock(side_effect=ig.PublishError("Approval revoked"))
        with self.assertRaisesRegex(ig.PublishError, "revoked"):
            self.publish(before_publish=before)
        before.assert_called_once_with()
        self.created.assert_called_once_with("10")
        self.assertFalse(self.submissions())
        self.assertIsNone(ig.receipt_for(self.digest))

    def test_competing_attempt_reserves_first_without_duplicate_publish(self):
        self.responses(*self.ready, *self.ready, {"id": "20"}, self.post)
        # The second worker finishes while the first is performing its final check.
        with self.assertRaises(ig.UncertainPublishError):
            self.publish(before_publish=lambda: self.publish())
        self.assertEqual(ig.receipt_for(self.digest)["state"], "published")
        self.assertEqual(len(self.submissions()), 1)

    def test_unflushed_reservation_blocks_submission(self):
        self.responses(*self.ready)
        with patch.object(ig.os, "fsync", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(ig.PublishError, "No publish request"):
                self.publish()
        self.assertFalse(self.submissions())
        self.assertEqual(ig.receipt_for(self.digest)["state"], "unconfirmed")

    def test_already_published_container_never_resubmits(self):
        self.responses(*self.ready[:-1], {"status_code": "PUBLISHED"})
        with self.assertRaisesRegex(ig.UncertainPublishError, "already published"):
            self.publish()
        self.assertEqual(ig.receipt_for(self.digest)["container"], "10")
        self.assertFalse(self.submissions())

    def test_interrupt_during_submission_blocks_repost(self):
        self.responses(*self.ready, KeyboardInterrupt())
        with self.assertRaises(KeyboardInterrupt):
            self.publish()
        self.assertEqual(ig.receipt_for(self.digest)["state"], "unconfirmed")
        with self.assertRaises(ig.UncertainPublishError):
            self.publish()
        self.assertEqual(len(self.submissions()), 1)

    def test_interrupt_during_permalink_lookup_preserves_confirmed_media_id(self):
        self.responses(*self.ready, {"id": "20"}, KeyboardInterrupt())
        with self.assertRaises(KeyboardInterrupt):
            self.publish()
        record = ig.receipt_for(self.digest)
        self.assertEqual(record, dict(state="published", container="10", id="20", permalink=""))
        with self.assertRaises(ig.UncertainPublishError):
            self.publish()
        self.responses(self.post)
        self.assertEqual(ig.resolve_permalink(record["id"]), self.link)
        self.assertEqual(len(self.submissions()), 1)
        self.assertEqual(self.conn.request.call_args.args[0], "GET")

    def test_cannot_replace_marker_preserves_reservation_and_returns_success(self):
        self.responses(*self.ready, {"id": "20"}, self.post)
        with patch.object(Path, "replace", side_effect=OSError("disk full")):
            self.assertEqual(self.publish(), {"id": "20", "permalink": self.link})
        self.assertEqual(ig.receipt_for(self.digest)["state"], "unconfirmed")
        with self.assertRaises(ig.UncertainPublishError):
            self.publish()
        self.assertEqual(len(self.submissions()), 1)

    def test_corrupt_or_legacy_receipts_never_enable_repost(self):
        ig._RECEIPTS.mkdir()
        marker = ig._RECEIPTS / f"{self.digest}.json"
        old = dict(self.post, state="published", container="10")
        for data in (b"{", b"\xff", b"[]", json.dumps(dict(old, username="other")).encode(),
                     json.dumps(dict(old, id="../fake-token")).encode()):
            marker.write_bytes(data)
            self.assertEqual(ig.receipt_for(self.digest)["state"], "unconfirmed")
            with self.assertRaises(ig.UncertainPublishError):
                self.publish()
        marker.write_text(json.dumps(old))
        self.assertEqual(ig.receipt_for(self.digest), dict(state="published", container="10", id="20", permalink=""))
        with self.assertRaises(ig.PublishError):
            ig.receipt_for("../fake-token")
        self.conn.request.assert_not_called()

    def test_invalid_media_id_and_unverified_links_are_not_used(self):
        with self.assertRaises(ig.PublishError):
            ig.resolve_permalink("../fake-token")
        self.conn.request.assert_not_called()
        for change in ({"id": "99"}, {"username": "other"}, {"permalink": self.link + "?private"},
                       {"permalink": "https://instagram.com/reel/" + "a" * 65},
                       {"permalink": "https://instagram.com/other/reel/ABC123/"},
                       {"permalink": "https://instagram.com.example/reel/ABC123/"}):
            self.responses(dict(self.post, **change))
            self.assertEqual(ig.resolve_permalink("20"), "")
        self.assertTrue(all(c.args[0] == "GET" for c in self.conn.request.call_args_list))
        self.responses(*self.ready, {"id": "20"}, dict(self.post, username="another"))
        self.assertEqual(self.publish(), {"id": "20", "permalink": ""})
        self.assertEqual(ig.receipt_for(self.digest)["permalink"], "")

    def test_upstream_tokens_are_not_exposed(self):
        self.responses({"error": {"message": "secret fake-token", "code": 190}})
        with self.assertRaises(ig.PublishError) as failed:
            self.publish()
        self.assertNotIn("fake-token", str(failed.exception))


class PublicHostTest(TestCase):
    @patch("studio.instagram.socket.create_connection")
    @patch("studio.instagram.socket.getaddrinfo")
    def test_reject_nonpublic_before_connect(self, lookup, connect):
        lookup.return_value = [(2, 1, 6, "", ("127.0.0.1", 443))]
        with self.assertRaisesRegex(ig.PublishError, "publicly"):
            ig._verify_url("https://private.example.com/file.mp4", 1, "")
        connect.assert_not_called()
