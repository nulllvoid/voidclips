"""Exercise approval and loopback routes in a temporary workspace with no workers."""

from contextlib import closing
from copy import deepcopy
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import patch

from studio import projects as db, server, handoff, shots


class Workspace(TestCase):
    def setUp(self):
        self.enterContext(patch.object(db.instagram, "USERNAME", "example_creator"))
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.multiple(
            db, ROOT=root, JOBS=root / "projects", INBOX=root / "inbox", DATA=root,
            EXPORTS=root / "exports", ARCHIVE=[], active={},
        ))
        self.enterContext(patch.object(server, "ROOT", root))
        self.enqueue = self.enterContext(patch.object(db, "enqueue"))
        self.enterContext(patch.object(db.instagram, "status", return_value={"configured": True}))
        self.enterContext(patch.object(db.instagram, "publish", side_effect=AssertionError("Live post attempted")))
        self.enterContext(patch.object(server.editor, "chatgpt_ready", return_value=False))
        db.startup()
        self.pid, self.rid = db.uid(), db.uid()
        folder = db.JOBS / self.pid
        folder.mkdir()
        self.video = folder / f"{self.rid}-1.mp4"
        self.video.write_bytes(b"0123456789")
        self.video.with_suffix(".jpg").write_bytes(b"poster")
        self.plan = dict(title="A short story", hook="What happened?",
                         takeaway="The pilot succeeded.", caption="The results. #science",
                         credit="Source", framing="auto", accent="#C4FD4E",
                         segments=[{"start": 1, "end": 29}])
        self.url = f"/media/{self.pid}/{self.video.name}"
        self.record = dict(id=self.rid, state="review", rev=1, plan=self.plan, video=self.url,
                           poster=self.url[:-4] + ".jpg", digest=db.digest(self.video))
        self.project = dict(id=self.pid, time=1, kind="local", duration=90, state="ready",
                            reels=[self.record])
        db.save(self.project)

    def draft(self):
        return db.load(self.pid)["reels"][0]

    def act(self, op, rev=1, **kwargs):
        db.action(dict(id=self.pid, rid=self.rid, op=op, rev=rev, **kwargs))


class ApprovalTests(Workspace):
    def test_edit_opening_and_reaction_without_end_card(self):
        plan=dict(self.plan,opening='ticket',credit='',takeaway='',
                  segments=[dict(start=1,end=27),dict(start=27,end=29,framing='panel')])
        for bad in [dict(plan,opening='missing'),dict(plan,segments=[dict(start=1,end=27,framing='invalid')])]:
            with self.assertRaises(ValueError):
                self.act('edit',plan=bad)
        self.act('edit',plan=plan)
        self.assertEqual(self.draft()['plan'],plan)
        self.assertEqual(self.draft()['state'],'rendering')

    def test_browser_handoff_matches_current_version_and_files(self):
        self.act("approve", rights=True)
        name = self.draft()["export"]
        folder = handoff.verify(name)
        caption = folder / "Caption.txt"
        caption.write_text("Unapproved text", "utf8")
        with self.assertRaises(ValueError):
            handoff.verify(name)
        caption.write_text(self.plan["caption"], "utf8")
        self.act("revoke")
        with self.assertRaises(ValueError):
            handoff.verify(name)

    def test_browser_handoff_refuses_previous_post(self):
        self.act("approve", rights=True)
        name = self.draft()["export"]
        second = deepcopy(self.project)
        second["id"] = db.uid()
        second["reels"][0]["state"] = "published"
        (db.JOBS / second["id"]).mkdir()
        db.save(second)
        with self.assertRaisesRegex(ValueError, "prior attempt"):
            handoff.verify(name)

    def test_approve_exports_exact_reviewed_files_without_posting(self):
        for rights in (None, "true", 1, False):
            with self.subTest(rights=rights), self.assertRaises(ValueError):
                self.act("approve", rights=rights)
        self.assertEqual(list(db.EXPORTS.iterdir()), [])
        self.act("approve", rights=True)
        draft = self.draft()
        self.assertEqual(draft["state"], "approved")
        folder = db.EXPORTS / draft["export"]
        self.assertEqual((folder / "Reel.mp4").read_bytes(), self.video.read_bytes())
        self.assertEqual((folder / "Cover.jpg").read_bytes(), b"poster")
        self.assertEqual((folder / "Caption.txt").read_text("utf8"), self.plan["caption"])
        self.enqueue.assert_not_called()

    def test_tampered_mp4_blocks_approval_and_changed_upload(self):
        self.video.write_bytes(b"modified")
        with self.assertRaises(ValueError):
            self.act("approve", rights=True)
        self.assertEqual(self.draft()["state"], "review")
        self.assertEqual(list(db.EXPORTS.iterdir()), [])
        self.video.write_bytes(b"0123456789")
        self.act("approve", rights=True)
        self.video.write_bytes(b"changed after approval")
        with self.assertRaises(db.instagram.PublishError):
            db.upload(self.pid, None, self.rid, "")
        db.instagram.publish.assert_not_called()

    def test_caption_edit_invalidates_approval_and_rejects_stale_revision(self):
        self.act("approve", rights=True)
        self.act("edit", plan={**self.plan, "caption": "New caption"})
        edited = self.draft()
        self.assertEqual((edited["state"], edited["rev"], edited["video"]), ("review", 2, self.url))
        self.assertNotIn("approved", edited)
        self.assertNotIn("export", edited)
        self.assertEqual(edited["plan"]["caption"], "New caption")
        with self.assertRaises(ValueError):
            self.act("approve", rights=True)
        with self.assertRaises(ValueError):
            self.act("publish", rev=2, target="example_creator")
        self.act("approve", rev=2, rights=True)
        self.assertEqual(len(list(db.EXPORTS.iterdir())), 2)
        self.enqueue.assert_not_called()

    def test_visual_edit_requires_new_render_and_review(self):
        self.act("approve", rights=True)
        self.act("edit", plan={**self.plan, "hook": "Did the pilot work?"})
        edited = self.draft()
        self.assertEqual((edited["state"], edited["rev"]), ("rendering", 2))
        self.assertNotIn("video", edited)
        self.assertNotIn("poster", edited)
        self.assertNotIn("approved", edited)
        self.assertNotIn("export", edited)
        self.enqueue.assert_called_once_with(self.pid, db.redo, self.rid)
        with self.assertRaises(ValueError):
            self.act("approve", rev=2, rights=True)

    def test_revoke_cancels_permission(self):
        self.act("approve", rights=True)
        self.act("revoke")
        self.assertEqual((self.draft()["state"], self.draft()["rev"]), ("review", 2))
        self.assertNotIn("approved", self.draft())
        self.assertNotIn("export", self.draft())
        for rev in (1, 2):
            with self.assertRaises(ValueError):
                self.act("publish", rev=rev, target="example_creator")
        self.enqueue.assert_not_called()

    def test_practice_only_uses_local_inputs(self):
        video = db.DATA / "practice.mp4"
        soundtrack = video.with_suffix(".m4a")
        pid = db.create(dict(kind="practice", count=1))
        self.assertEqual(db.load(pid)["url"], "")
        with patch.object(server.editor, "chatgpt_ready", return_value=True), \
                patch.object(db.source, "normalize", side_effect=ValueError("stop before render")) as normalize:
            with self.assertRaisesRegex(ValueError, "practice.mp4"):
                db.process(pid, lambda *_: None)
            normalize.assert_not_called()
            video.write_bytes(b"practice")
            for audio in (None, soundtrack):
                if audio:
                    audio.write_bytes(b"example")
                with self.assertRaisesRegex(ValueError, "stop before render"):
                    db.process(pid, lambda *_: None)
                self.assertEqual(normalize.call_args.args[:2], (video, audio))

    def test_practice_can_neither_export_nor_publish(self):
        self.project["kind"] = "practice"
        db.save(self.project)
        with self.assertRaises(ValueError):
            self.act("approve", rights=True)
        self.assertEqual(list(db.EXPORTS.iterdir()), [])
        self.record["state"] = "approved"
        db.save(self.project)
        with self.assertRaises(ValueError):
            self.act("publish", target="example_creator")
        self.enqueue.assert_not_called()

    def test_publish_requires_approval_destination_and_configuration(self):
        with self.assertRaises(ValueError):
            self.act("publish", target="example_creator")
        self.act("approve", rights=True)
        with self.assertRaises(ValueError):
            self.act("publish", target="other")
        db.instagram.status.return_value = {"configured": False}
        with self.assertRaises(ValueError):
            self.act("publish", target="example_creator")
        self.enqueue.assert_not_called()
        self.assertEqual(self.draft()["state"], "approved")

    def test_published_manual_link_is_final(self):
        self.act("approve", rights=True)
        for url in ("https://instagram.com.example/reel/a/", "https://instagram.com/other/reel/a/"):
            with self.assertRaises(ValueError):
                self.act("link", url=url)
        url = "https://www.instagram.com/example_creator/reel/ABC123/"
        self.act("link", url=url)
        self.assertEqual(self.draft()["permalink"], url)
        for op in ("revoke", "edit", "approve", "publish"):
            with self.assertRaises(ValueError):
                self.act(op, rights=True, plan=self.plan, target="example_creator")
        self.enqueue.assert_not_called()

    def test_restart_never_retries_interrupted_publication(self):
        self.record.update(state="posting", container="123")
        db.save(self.project)
        db.startup()
        self.assertEqual(self.draft()["state"], "uncertain")
        self.assertEqual(self.draft()["container"], "123")
        with self.assertRaises(ValueError):
            self.act("publish", target="example_creator")
        self.enqueue.assert_not_called()

    def test_invalid_edits_never_mutate_reviewed_draft(self):
        original = deepcopy(self.record)
        for change in ({"caption": "x" * 2201}, {"framing": "upside-down"}, {"accent": "invalid"},
                       {"segments": []}, {"segments": [{"start": 37, "end": 91}]},
                       {"segments": [{"start": 0, "end": 30}, {"start": 50, "end": 75}]},
                       {"segments": [{"start": "nan", "end": 12}]}):
            with self.subTest(keys=list(change)), self.assertRaises(ValueError):
                self.act("edit", plan={**self.plan, **change})
        self.assertEqual(self.draft(), original)
        self.enqueue.assert_not_called()

    def test_youtube_requires_explicit_source_authorization(self):
        for ans in (False, None, "yes", 1):
            with self.assertRaises(ValueError):
                db.create(dict(kind="youtube", url="https://youtu.be/abcdefghijk", authorized=ans))
        self.enqueue.assert_not_called()


class LoopbackTests(Workspace):
    def setUp(self):
        super().setUp()
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.addCleanup(self.http.server_close)
        worker = Thread(target=self.http.serve_forever, args=(.02,), daemon=True)
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(self.http.shutdown)
        self.origin = "http://127.0.0.1:" + str(self.http.server_port)

    def request(self, method="GET", path=None, body=None, **headers):
        with closing(HTTPConnection(*self.http.server_address, timeout=3)) as conn:
            conn.request(method, path or self.url, body, headers)
            response = conn.getresponse()
            return response.status, response.headers, response.read()

    def test_framing_preview_is_local_read_only_and_preserves_cut_order(self):
        self.assertEqual(self.request(path='/framing.js')[0],200)
        folder=db.JOBS/self.pid
        media=folder/'source.mp4'
        media.write_bytes(b"preview fixture")
        before=(folder/'project.json').read_bytes()
        cuts=[dict(start=3,end=4),dict(start=1,end=3,framing='fit'),dict(start=1,end=2)]
        data=dict(id=self.pid,rid=self.rid,rev=1,segments=cuts)
        headers={'X-Studio':'1','Content-Type':'application/json','Origin':self.origin}
        def preview(**changes):
            return self.request('POST','/api/framing',json.dumps({**data,**changes}),**headers)
        sample=dict(shots=[dict(start=1,end=2,framing='fit',focus=None,split=.3542,
                               split_reason='confirmed'),
                           dict(start=2,end=4,framing='fit',focus=None,split_reason='uncertain')])
        with patch.object(shots,'refined',return_value=sample) as scan:
            self.assertEqual(self.request('POST','/api/framing',json.dumps(data))[0],403)
            for bad in [dict(rev=2),dict(id='../jobs'),dict(segments=[]),
                        dict(segments=[dict(start=1,end=70)]),dict(segments=[dict(start=2,end=1)])]:
                self.assertEqual(preview(**bad)[0],400)
            scan.assert_not_called()
            status,_,raw=preview()
            self.assertEqual(status,200,raw)
            rows=json.loads(raw)['shots']
            self.assertEqual([(s['cut'],s['start'],s['end']) for s in rows],
                             [(0,3,4),(1,1,2),(1,2,3),(2,1,2)])
            self.assertEqual(rows[0]['split_reason'],'uncertain')
            self.assertEqual(rows[1]['split'],.3542)
            self.assertEqual(rows[-1]['split_reason'],'confirmed')
            self.assertEqual(preview(segments=[dict(start=1,end=4)])[0],200)
            scan.assert_called_once_with(media,[dict(start=1,end=4)])
            media.write_bytes(b'new version of fixture')
            self.assertEqual(preview()[0],200)
            self.assertEqual(scan.call_count,2)
        self.assertEqual((folder/'project.json').read_bytes(),before)
        self.enqueue.assert_not_called()
        self.assertFalse(list(db.EXPORTS.iterdir()))

    def test_preview_refuses_stale_result_and_releases_slot_after_failure(self):
        folder=db.JOBS/self.pid
        (folder/'source.mp4').write_bytes(b"mock source")
        args=dict(id=self.pid,rid=self.rid,rev=1,segments=self.plan['segments'])
        def change_revision(*_):
            self.record['rev']=2
            db.save(self.project)
            return dict(shots=[dict(start=1,end=29,framing='fit',focus=None)])
        with patch.object(shots,'refined',side_effect=ValueError('No frames')):
            with self.assertRaisesRegex(ValueError,'No frames'):
                db.preview_framing(args)
        with patch.object(shots,'refined',side_effect=change_revision):
            with self.assertRaisesRegex(ValueError,'changed'):
                db.preview_framing(args)
        self.enqueue.assert_not_called()

    def test_media_range_and_head(self):
        status, headers, body = self.request(Range="bytes=2-4")
        self.assertEqual((status, body), (206, b"234"))
        self.assertEqual(headers["Accept-Ranges"], "bytes")
        self.assertEqual(headers["Content-Range"], "bytes 2-4/10")
        self.assertEqual(headers["Content-Length"], "3")
        self.assertEqual(headers["Content-Type"], "video/mp4")
        for span in ("bytes=8-", "bytes=8-99"):
            self.assertEqual(self.request(Range=span)[2], b"89")
        for span in ("bytes=10-", "bytes=3-1"):
            self.assertEqual(self.request(Range=span)[0], 416)
        status, headers, body = self.request("HEAD")
        self.assertEqual((status, headers["Content-Length"], body), (200, "10", b""))
        self.assertEqual(headers["Cross-Origin-Resource-Policy"], "same-origin")

    def test_timing_repair_for_rerender_preserves_original_project_and_track(self):
        path=db.JOBS/self.pid/'words.json'
        words=[dict(start=1,end=1,text='Still'),dict(start=1,end=2,text='here')]
        db.write(path,words)
        status,_,body=self.request(path='/api/transcript/'+self.pid)
        self.assertEqual(status,200)
        corrected=json.loads(body)
        self.assertEqual(corrected[0]['end'],corrected[1]['start'])
        self.assertGreater(corrected[0]['end'],1)
        self.assertTrue(corrected[0]['estimated_time'])
        self.assertEqual(db.read(path),words)
        self.assertEqual(db.load(self.pid),self.project)
        self.assertEqual(self.request(path='/api/transcript/../words.json')[0],404)

    def test_style_feedback_is_separate_from_draft_and_publish_actions(self):
        self.assertEqual(self.request(path='/styles.js')[0],200)
        headers={'X-Studio':'1','Content-Type':'application/json','Origin':self.origin}
        data=dict(op='feedback',id=self.pid,rid=self.rid,rev=1,kind='meme',match=False,
                  note='Leave the pause.',settings=dict(opening='none',caption_words=3))
        from studio import reference
        with patch.object(reference,'analyze',return_value=dict(duration=28,cuts=10,pace='fast',
                          median_shot=2.,caption_band='lower')):
            status,_,body=self.request('POST','/api/style',json.dumps(data),**headers)
        self.assertEqual(status,200)
        library=json.loads(body)
        self.assertEqual(library['profiles']['meme']['notes'],['Leave the pause.'])
        self.assertEqual(library['profiles']['podcast']['notes'],[])
        self.assertEqual(json.loads(self.request(path='/api/state')[2])['styles'],library)
        bad=json.dumps(dict(data,op='publish'))
        self.assertEqual(self.request('POST','/api/style',bad,**headers)[0],400)
        self.assertEqual(db.load(self.pid),self.project)
        self.enqueue.assert_not_called()
        self.assertFalse(list(db.EXPORTS.iterdir()))

    def test_first_day_results_have_their_own_route_and_never_dispatch_jobs(self):
        self.assertEqual(self.request(path='/results.js')[0],200)
        self.record.update(state='published',permalink='https://www.instagram.com/reel/Example/')
        db.save(self.project)
        before=(db.JOBS/self.pid/'project.json').read_bytes()
        headers={'X-Studio':'1','Content-Type':'application/json','Origin':self.origin}
        payload=dict(op='save',id=self.rid,topic='relatable',layout='reaction',views=35,
                     retention=81.5,shares=2,saves=None)
        def record(age,**kwargs):
            return self.request('POST','/api/outcomes',json.dumps(dict(payload,age_hours=age)),**kwargs)[0]
        self.assertEqual(record(24),403)
        self.assertEqual(record(2,**headers),400)
        self.assertEqual(record(24,**headers),200)
        row=json.loads(self.request(path='/api/outcomes')[2])['rows'][0]
        self.assertEqual(row['topic'],'relatable')
        self.assertEqual(row['metrics'],dict(views=35,retention=81.5,shares=2,saves=None))
        self.assertEqual((db.JOBS/self.pid/'project.json').read_bytes(),before)
        self.enqueue.assert_not_called()
        db.instagram.publish.assert_not_called()

    def test_no_project_metadata_or_arbitrary_paths(self):
        for path in (f"/media/{self.pid}/project.json", "/../studio/server.py",
                     f"/media/{self.pid}/../source.mp4", "/.studio/publish-receipts"):
            with self.subTest(path=path):
                self.assertEqual(self.request(path=path)[0], 404)
        self.assertEqual(self.request(Host="unrelated.example")[0], 403)

    def test_approval_blocks_cross_origin_and_missing_header(self):
        payload = json.dumps(dict(id=self.pid, rid=self.rid, op="approve", rights=True, rev=1))
        same = {"Origin": self.origin, "X-Studio": "1", "Content-Type": "application/json"}
        for headers in ({"Origin": self.origin}, {**same, "Origin": "https://unrelated.example"},
                        {**same, "Origin": "null"}, {**same, "Host": "unrelated.example"}):
            self.assertEqual(self.request("POST", "/api/action", payload, **headers)[0], 403)
        self.assertEqual(list(db.EXPORTS.iterdir()), [])
        status, _, raw = self.request("POST", "/api/action", payload, **same)
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(raw)["ok"])
        self.assertEqual(self.draft()["state"], "approved")
        self.enqueue.assert_not_called()
