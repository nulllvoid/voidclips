"""Offline approval to publication, with a deterministic queue and no live HTTP."""

from copy import deepcopy
import json
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs

if __package__:
    from .test_projects import Workspace
else:
    from test_projects import Workspace

from studio import projects as db, delivery, instagram as ig


# Exercise the real worker, callbacks and publisher under Workspace's outer mocks.
_enqueue = db.enqueue
_publish = ig.publish


class Interrupted(BaseException):
    """Simulate process termination without invoking the worker's error handler."""


class DeliveryTests(Workspace):
    account = {"id": "42", "username": "example_creator"}
    upload = (account, {"data": []}, {"id": "10"}, {"success": True})
    ready = (*upload, {"status_code": "FINISHED"})
    link = "https://www.instagram.com/reel/ABC-123/"
    post = dict(id="20", username="example_creator", permalink=link)
    success = (*ready, {"id": "20"}, post)

    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(ig, "_RECEIPTS", db.DATA / "publish-receipts"))
        self.enterContext(patch.object(ig, "_config", return_value=("facebook", "42", "fake-token", "v27.0")))
        self.conn = self.enterContext(patch.object(ig, "HTTPSConnection")).return_value
        self.enterContext(patch.object(ig, "_PublicHTTPS", side_effect=AssertionError("Unexpected CDN request")))
        offline = self.enterContext(patch("socket.create_connection", side_effect=AssertionError("Network disabled")))
        self.addCleanup(offline.assert_not_called)
        self.enterContext(patch.object(ig, "time", Mock(monotonic=lambda: 0)))
        self.pending = []
        self.enterContext(patch.object(db.posts, "submit", side_effect=self.pending.append))
        self.enterContext(patch.object(db.tasks, "submit", side_effect=AssertionError("Unexpected render")))
        self.enqueue.side_effect = _enqueue
        ig.publish.side_effect = _publish
        self.digest = self.record["digest"]
        self.target = dict(target=ig.USERNAME, digest=self.digest)
        self.journal = db.DATA / "published" / f"{self.digest}.json"
        self.export = db.EXPORTS / delivery.name(self.project, self.record)

    def approve(self, **changes):
        request = dict(self.target, rights=True, publish=True)
        self.act("approve", **{**request, **changes})

    def run_worker(self, *responses):
        """Supply only the expected Graph responses. A callable may mutate the review."""
        def replies():
            for data in responses:
                if callable(data):
                    data = data()
                if isinstance(data, BaseException):
                    raise data
                response = Mock(status=200)
                response.read.return_value = json.dumps(data).encode()
                yield response

        self.conn.getresponse.side_effect = replies()
        self.assertEqual(len(self.pending), 1)
        self.pending.pop()()
        self.assertNotIn(self.pid, db.active)
        self.assertFalse(self.pending)

    def submissions(self):
        return [c for c in self.conn.request.call_args_list if c.args[1].endswith("/media_publish")]

    def assert_stage(self, state, phase):
        r = self.draft()
        self.assertEqual((r["state"], r["delivery"]["phase"]), (state, phase), r.get("error"))
        return r

    def restart(self):
        self.pending.clear()
        db.active.clear()
        calls = self.conn.request.call_count
        db.startup()
        self.assertEqual(self.conn.request.call_count, calls)
        self.assertFalse(self.pending)

    def test_approval_runs_once_and_persists_verified_link(self):
        self.approve()
        queued = self.assert_stage("queued", "queued")
        self.assertEqual(queued["delivery"]["approved"], queued["approved"])
        self.assertEqual(queued["approval"]["digest"], self.digest)
        self.conn.request.assert_not_called()
        for op in ("approve", "publish", "edit", "revoke"):
            with self.assertRaises(ValueError):
                self.act(op, rights=True, publish=True, plan=self.plan, **self.target)
        self.enqueue.assert_called_once()
        at_submission = []

        def acknowledge():
            at_submission.append((self.draft()["delivery"]["phase"], ig.receipt_for(self.digest)))
            return {"id": "20"}

        self.run_worker(*self.ready, acknowledge, self.post)
        self.assertEqual(at_submission[0][0], "submitting")
        self.assertEqual(at_submission[0][1]["state"], "unconfirmed")
        self.assertEqual(at_submission[0][1]["container"], "10")
        r = self.assert_stage("published", "complete")
        self.assertEqual((r["media_id"], r["permalink"]), ("20", self.link))
        calls = self.conn.request.call_args_list
        self.assertEqual(parse_qs(calls[2].args[2])[b"caption"], [self.plan["caption"].encode()])
        self.assertEqual(Path(calls[3].args[2].name), self.export / "Reel.mp4")
        self.assertEqual(db.read(self.journal)["permalink"], self.link)
        self.assertNotIn("fake-token", str([r, db.read(self.journal)]))
        self.restart()
        with self.assertRaises(ValueError):
            self.act("publish", **self.target)
        self.assertEqual(len(self.submissions()), 1)

    def test_approval_alone_does_not_queue_a_post(self):
        self.approve(publish="true")
        self.assert_stage("approved", "held")
        self.restart()
        self.enqueue.assert_not_called()
        self.act("publish", **self.target)
        self.run_worker(*self.success)
        self.assert_stage("published", "complete")

    def test_recent_caption_with_different_case_or_spacing_blocks_sharing(self):
        self.approve()
        variant=self.plan["caption"].upper().replace(' ', '\r\n')
        self.run_worker(self.account, {"data":[{"id":"913","caption":variant}]})
        self.assert_stage("uncertain","uncertain")
        self.assertEqual(self.conn.request.call_count,2)
        self.assertFalse(self.submissions())

    def test_stale_worker_cannot_clear_a_newer_activity(self):
        self.approve()
        current=db.active[self.pid]={"stage":"New job","progress":0}
        self.pending.pop()()
        self.assertIs(db.active[self.pid],current)
        self.conn.request.assert_not_called()

    def test_rights_destination_revision_connection_and_mode_required_before_export(self):
        for change in ({"rights": 1}, {"rights": False}, {"target": "other"}, {"digest": None},
                       {"digest": "a" * 64}, {"rev": True}, {"rev": 2}, {"url": "https://example.com/v.mp4"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.approve(**change)
        for config in ({"configured": False}, {"configured": True, "requires_video_url": True}):
            ig.status.return_value = config
            with self.assertRaises(ValueError):
                self.approve()
        self.assertEqual(self.draft()["state"], "review")
        self.assertFalse(self.export.exists())
        self.enqueue.assert_not_called()
        self.conn.request.assert_not_called()

    def test_stale_attempt_cannot_use_a_new_approval(self):
        self.approve()
        old = self.draft()["delivery"]["id"]
        stale_worker = self.pending[0]
        self.restart()
        self.assert_stage("approved", "held")
        self.act("publish", **self.target)
        self.assertNotEqual(old, self.draft()["delivery"]["id"])
        with self.assertRaises(ig.PublishError):
            db.upload(self.pid, Mock(), self.rid, "", old)
        stale_worker()
        self.conn.request.assert_not_called()
        self.assert_stage("queued", "queued")
        self.run_worker(*self.success)
        self.assertEqual(len(self.submissions()), 1)

    def test_unavailable_worker_leaves_a_held_export(self):
        db.posts.submit.side_effect = RuntimeError("queue closed")
        with self.assertRaises(ValueError):
            self.approve()
        self.assertNotIn(self.pid, db.active)
        self.assert_stage("approved", "held")
        self.conn.request.assert_not_called()

    def test_legacy_or_modified_approval_cannot_authorize_submission(self):
        self.approve(publish=False)
        p = db.load(self.pid)
        r = p["reels"][0]
        approval = r.pop("approval")
        db.save(p)
        with self.assertRaises(ValueError):
            self.act("publish", **self.target)
        for change in (dict(account="other"), dict(rev=2), dict(caption_sha="a" * 64)):
            r["approval"] = {**approval, **change}
            db.save(p)
            with self.assertRaises(ValueError):
                self.act("publish", **self.target)
        self.enqueue.assert_not_called()

    def test_lost_configuration_before_worker_starts_stays_held(self):
        self.approve()
        ig.status.return_value = {"configured": False}
        self.run_worker()
        self.assert_stage("approved", "held")
        self.conn.request.assert_not_called()

    def test_tampering_after_queue_blocks_upload(self):
        self.approve(publish=False)
        for path in (self.video, self.export / "Reel.mp4", self.export / "Caption.txt"):
            with self.subTest(file=path.name):
                self.act("publish", **self.target)
                original = path.read_bytes()
                path.write_bytes(b"changed")
                self.run_worker()
                self.assert_stage("approved", "held")
                path.write_bytes(original)
        self.conn.request.assert_not_called()
        self.assertIsNone(ig.receipt_for(self.digest))

    def test_crlf_caption_is_exported_and_verified_byte_for_byte(self):
        caption = "First line\r\nSecond line"
        self.plan["caption"] = caption
        db.save(self.project)
        self.approve(publish=False)
        path = self.export / "Caption.txt"
        self.assertEqual(path.read_bytes(), caption.encode())
        path.write_bytes(caption.replace("\r\n", "\n").encode())
        with self.assertRaises(ValueError):
            self.act("publish", **self.target)
        self.enqueue.assert_not_called()

    def test_tampering_while_graph_processes_the_video_blocks_submission(self):
        self.approve()

        def changed():
            (self.export / "Caption.txt").write_bytes(b"different caption")
            return {"status_code": "FINISHED"}

        self.run_worker(*self.upload, changed)
        self.assertEqual(self.assert_stage("approved", "held")["container"], "10")
        self.assertFalse(self.submissions())
        self.assertIsNone(ig.receipt_for(self.digest))

    def previous_project(self):
        p = deepcopy(self.project)
        p["id"] = db.uid()
        r = p["reels"][0]
        r.update(id=db.uid(), state="published", digest="a" * 64, permalink=self.link)
        r["plan"]["caption"] = "Different caption"
        (db.JOBS / p["id"]).mkdir()
        return p, r

    def test_duplicate_media_caption_and_source_spans_across_projects(self):
        self.project["source_digest"] = "b" * 64
        db.save(self.project)
        p, r = self.previous_project()
        r.update(state="queued", digest=self.digest)
        db.save(p)
        with self.assertRaises(ValueError):
            self.approve()
        r.update(state="uncertain", digest="a" * 64)
        r["plan"]["caption"] = " the  RESULTS.  #Science "
        db.save(p)
        with self.assertRaises(ValueError):
            self.approve()
        p["source_digest"] = self.project["source_digest"]
        r.update(state="published")
        r["plan"].update(caption="Different caption", segments=[dict(start=2, end=14), dict(start=14, end=29)])
        db.save(p)
        with self.assertRaises(ValueError):
            self.approve()
        self.enqueue.assert_not_called()
        r["plan"]["segments"] = [dict(start=38, end=55)]
        db.save(p)
        self.approve(publish=False)
        with self.assertRaises(ValueError):
            self.act("link", url="https://instagram.com/example_creator/p/ABC-123")

    def test_independent_journal_blocks_reuse_after_project_removed(self):
        p, r = self.previous_project()
        r["digest"] = self.digest
        delivery.journal(p, r)
        with self.assertRaises(ValueError):
            self.approve()
        self.enqueue.assert_not_called()

    def test_archive_rejects_reuse_of_media_or_permalink(self):
        db.ARCHIVE.append(("fixture", "Fixture", 25, "ABC-123"))
        archived = db.ROOT / "Archived Reels" / "fixture.mp4"
        archived.parent.mkdir()
        archived.write_bytes(self.video.read_bytes())
        with self.assertRaises(ValueError):
            self.approve()
        archived.write_bytes(b"different footage")
        self.approve(publish=False)
        with self.assertRaises(ValueError):
            self.act("link", url=self.link)
        self.enqueue.assert_not_called()

    def test_torn_receipt_blocks_an_otherwise_new_approval(self):
        ig._RECEIPTS.mkdir()
        (ig._RECEIPTS / f"{self.digest}.json").write_bytes(b"{")
        with self.assertRaises(ValueError):
            self.approve()
        self.enqueue.assert_not_called()
        self.conn.request.assert_not_called()

    def test_graph_account_mismatch_holds_the_export_before_upload(self):
        self.approve()
        self.run_worker(dict(self.account, username="other"))
        self.assert_stage("approved", "held")
        self.assertEqual([c.args[0] for c in self.conn.request.call_args_list], ["GET"])

    def test_upload_failure_needs_an_explicit_retry(self):
        self.approve()
        self.run_worker(*self.upload[:-1], TimeoutError("fake-token"))
        r = self.assert_stage("approved", "held")
        self.assertNotIn("fake-token", r["error"])
        self.assertIsNone(ig.receipt_for(self.digest))
        self.assertFalse(self.submissions())
        self.restart()
        self.act("publish", **self.target)
        self.run_worker(*self.success)
        self.assert_stage("published", "complete")
        self.assertEqual(len(self.submissions()), 1)

    def test_unconfirmed_submission_allows_only_manual_confirmation(self):
        self.approve()
        self.run_worker(*self.ready, TimeoutError("fake-token"))
        self.assert_stage("uncertain", "uncertain")
        self.restart()
        for op in ("publish", "approve", "edit", "revoke"):
            with self.assertRaises(ValueError):
                self.act(op, rights=True, publish=True, plan=self.plan, **self.target)
        self.act("link", url=self.link)
        self.assertTrue(self.assert_stage("published", "complete")["manual"])
        self.assertEqual(db.read(self.journal)["permalink"], self.link)
        self.assertEqual(len(self.submissions()), 1)

    def test_permalink_refresh_is_read_only_and_checks_owner(self):
        self.approve()
        self.run_worker(*self.ready, {"id": "20"}, {})
        first = self.assert_stage("published", "link_pending")
        self.assertFalse(first["permalink"])
        self.restart()
        n = self.conn.request.call_count
        self.act("refresh_link")
        self.run_worker(dict(self.post, username="another"))
        self.assertFalse(self.assert_stage("published", "link_pending")["permalink"])
        self.act("refresh_link")
        self.run_worker(self.post)
        r = self.assert_stage("published", "complete")
        self.assertEqual(r["published_at"], first["published_at"])
        self.assertEqual(db.read(self.journal)["permalink"], self.link)
        self.assertEqual([c.args[0] for c in self.conn.request.call_args_list[n:]], ["GET", "GET"])
        self.assertEqual(len(self.submissions()), 1)

    def test_restart_before_submission_holds_without_retry(self):
        self.approve()
        for responses, phase in (((), "uploading"), (self.upload, "processing")):
            with self.assertRaises(Interrupted):
                self.run_worker(*responses, Interrupted())
            self.assert_stage("posting", phase)
            self.restart()
            self.assert_stage("approved", "held")
            self.assertFalse(self.submissions())
            if phase == "uploading":
                self.act("publish", **self.target)

    def test_interrupted_submission_stays_uncertain_even_before_receipt_flush(self):
        self.approve()
        with patch.object(ig, "_reserve", side_effect=Interrupted()), self.assertRaises(Interrupted):
            self.run_worker(*self.ready)
        self.assert_stage("posting", "submitting")
        self.restart()
        self.assert_stage("uncertain", "uncertain")
        self.assertFalse(self.submissions())

    def test_restart_after_acknowledgment_recovers_id_without_reposting(self):
        self.approve()
        with self.assertRaises(Interrupted):
            self.run_worker(*self.ready, {"id": "20"}, Interrupted())
        self.assert_stage("posting", "submitting")
        self.restart()
        self.assertEqual(self.assert_stage("published", "link_pending")["media_id"], "20")
        self.assertEqual(db.read(self.journal)["media_id"], "20")
        self.assertEqual(len(self.submissions()), 1)

    def test_restart_during_submission_keeps_receipt_and_blocks_another_post(self):
        self.approve()
        with self.assertRaises(Interrupted):
            self.run_worker(*self.ready, Interrupted())
        self.assertEqual(ig.receipt_for(self.digest)["state"], "unconfirmed")
        self.restart()
        self.assert_stage("uncertain", "uncertain")
        with self.assertRaises(ValueError):
            self.act("publish", **self.target)
        self.assertEqual(len(self.submissions()), 1)

    def test_restart_repairs_journal_if_interrupted_during_link_refresh(self):
        self.approve()
        self.run_worker(*self.ready, {"id": "20"}, {})
        self.act("refresh_link")
        with patch.object(delivery, "journal", side_effect=Interrupted()), self.assertRaises(Interrupted):
            self.run_worker(self.post)
        self.assertEqual(self.draft()["permalink"], self.link)
        self.assertFalse(db.read(self.journal)["permalink"])
        self.restart()
        self.assertEqual(db.read(self.journal)["permalink"], self.link)
        self.assertEqual(len(self.submissions()), 1)

    def test_receipt_from_different_container_cannot_confirm_current_attempt(self):
        self.approve()
        with self.assertRaises(Interrupted):
            self.run_worker(*self.ready, {"id": "20"}, Interrupted())
        p = db.load(self.pid)
        r = p["reels"][0]
        r["container"] = "99"
        db.save(p)
        db.publication_failure(p, r, ig.UncertainPublishError())
        self.assertEqual(r["state"], "uncertain")
        self.restart()
        self.assert_stage("uncertain", "uncertain")
        self.assertFalse(self.journal.exists())
