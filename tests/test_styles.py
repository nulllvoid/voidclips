"""Style preferences in isolated workspaces, without media analysis, network or account access."""

from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from studio import editor, projects as db, reference, source, style_links, styles

if __package__:
    from .test_projects import Workspace
else:
    from test_projects import Workspace


METRICS = dict(duration=22.5, cuts=14, median_shot=1.3, pace="fast",
               caption_band="middle", caption_coverage=.67, orientation="portrait")
URL = "https://www.instagram.com/reel/Example1/"


class FormatTests(TestCase):
    def test_transcript_evidence_and_title_fallback(self):
        for kind, text in [
            ("meme", "The joke was hilarious. Everyone was laughing at that punchline."),
            ("podcast", "You mentioned your experience. Tell me how did you start?"),
            ("explainer", "Researchers measure results from an experiment with data."),
            ("story", "Years ago, one day it started. Suddenly, the next day everything changed."),
            ("highlights", "The crowd cheers. Match point, final lap, replay!"),
        ]:
            with self.subTest(kind=kind):
                self.assertEqual(styles.classify([{"text": text}], "A guest's highlights"), kind)
        self.assertEqual(styles.classify([], "Comedy roast"), "meme")
        self.assertEqual(styles.classify([], "", "A guest interview"), "podcast")
        self.assertEqual(styles.classify([{"text": "She scores!"}]), "highlights")
        self.assertEqual(styles.classify([{"text": "You went? Really? Why?"}]), "podcast")
        self.assertEqual(styles.classify([], "Nothing specific"), "explainer")

    def test_defaults_and_fresh_plan_application(self):
        for kind, pace, opening, ending, density in [
            ("meme", "fast", "none", "natural", 3),
            ("podcast", "balanced", "classic", "natural", 4),
            ("story", "balanced", "classic", "natural", 4),
            ("explainer", "relaxed", "classic", "takeaway", 6),
            ("highlights", "fast", "none", "natural", 3),
        ]:
            with self.subTest(kind=kind):
                profile = styles.profile(kind, [])
                self.assertEqual([profile[k] for k in ("pace", "opening", "ending", "caption_words")],
                                 [pace, opening, ending, density])
                self.assertEqual(profile["example_count"], 0)
                plan = {"credit": "Host", "takeaway": "Conclusion.", "caption": "Post text."}
                styles.apply(plan, profile)
                self.assertEqual(plan["opening"], opening)
                self.assertEqual(plan["caption_words"], density)
                self.assertEqual(plan["takeaway"], "Conclusion." if ending == "takeaway" else "")
                self.assertEqual(plan["credit"], "" if kind in ("meme", "highlights") else "Host")
                self.assertEqual(plan["caption"], "Post text.")


class StyleWorkspace(Workspace):
    def setUp(self):
        super().setUp()
        self.enterContext(patch("socket.socket", side_effect=AssertionError("Network access")))
        self.enterContext(patch.object(source, "command", side_effect=AssertionError("External command")))
        self.enterContext(patch.object(editor, "_ask", side_effect=AssertionError("Live planning")))
        self.analyze = self.enterContext(patch.object(reference, "analyze", return_value=deepcopy(METRICS)))
        self.link = self.enterContext(patch.object(style_links, "from_link",
                                                   return_value=(deepcopy(METRICS), "public")))

    def example(self, code="Example1", **kw):
        payload = dict(op="reference", kind="story", url=f"https://instagram.com/reel/{code}/")
        result = styles.action({**payload, **kw})
        return result["entries"][0]

    def feedback(self, **kw):
        payload = dict(op="feedback", kind="story", id=self.pid, rid=self.rid, rev=1)
        return styles.action({**payload, **kw})

    def test_preset_memory_is_per_type_and_explicit_reference_takes_priority(self):
        chosen = self.example(note="Keep the pause.", settings={"opening": "ticket"})
        self.assertFalse(chosen["remember"])
        self.example("Story2", remember=True, note="Wait for the reveal.",
                     settings={"pace": "relaxed", "opening": "none"})
        self.example("Podcast1", remember=True, kind="podcast", note="Keep both voices.")
        profiles = db.snapshot()["styles"]["profiles"]
        self.assertEqual(profiles["story"]["notes"], ["Wait for the reveal."])
        self.assertEqual(profiles["story"]["pace"], "relaxed")
        self.assertEqual(profiles["podcast"]["notes"], ["Keep both voices."])
        self.assertEqual(profiles["meme"]["example_count"], 0)
        request = styles.request(dict(style_kind="auto", style_reference=chosen["id"]))
        self.assertEqual(request["kind"], "story")
        resolved = styles.resolve({"style_request": request}, [])
        self.assertEqual(resolved["notes"], ["Wait for the reveal.", "Keep the pause."])
        self.assertEqual(resolved["opening"], "ticket")
        self.assertEqual(resolved["pace"], "fast")
        self.assertEqual(resolved["reference"], METRICS)
        request["use_preferences"] = False
        self.assertEqual(styles.resolve({"style_request": request}, [])["notes"], ["Keep the pause."])
        request["reference"] = ""
        self.assertEqual(styles.resolve({"style_request": request}, []), styles.profile("story", []))

    def test_remember_disable_and_forget_are_reversible_without_duplicate_weight(self):
        item = self.example(note="Keep the pause.")
        key = item["id"]
        data = styles.action(dict(op="remember", entry=key, remember=True))
        self.assertEqual(data["profiles"]["story"]["example_count"], 1)
        self.assertEqual(styles.profile("story", data["entries"], key)["example_count"], 1)
        data = styles.action(dict(op="remember", entry=key, remember=False))
        self.assertFalse(data["entries"][0]["remember"])
        self.assertEqual(data["profiles"]["story"]["example_count"], 0)
        self.assertEqual(styles.action(dict(op="forget", entry=key))["entries"], [])
        with self.assertRaises(ValueError):
            styles.request({"style_reference": key})

    def test_forgotten_reference_can_be_cleared_on_resume(self):
        key = self.example()["id"]
        pid = db.create(dict(kind="youtube", url="https://youtu.be/abcdefghijk",
                             authorized=True, style_reference=key, use_preferences=False))
        styles.action(dict(op="forget", entry=key))
        project = db.load(pid)
        with self.assertRaises(ValueError):
            styles.resolve(project, [])
        project.update(state="error", error="Missing reference")
        db.save(project)
        self.enqueue.reset_mock()
        with self.assertRaises(ValueError):
            db.action(dict(op="resume", id=pid, style_reference=key))
        self.enqueue.assert_not_called()
        db.action(dict(op="resume", id=pid, style_reference=""))
        self.enqueue.assert_called_once_with(pid, db.process)
        resumed = db.load(pid)
        self.assertEqual(resumed["state"], "working")
        self.assertEqual(resumed["style_request"], dict(kind="story", reference="", use_preferences=False))
        self.assertEqual(styles.resolve(resumed, []), styles.profile("story", []))

    def test_library_cap_and_latest_four_notes(self):
        with patch.object(styles, "MAX_ENTRIES", 5):
            for i in range(5):
                self.example(f"Clip{i}", remember=True, note=f"Note {i}")
            before = styles.snapshot()
            self.assertEqual(before["profiles"]["story"]["notes"], [f"Note {i}" for i in range(1, 5)])
            with self.assertRaisesRegex(ValueError, "full"):
                self.example("Another")
            self.assertEqual(styles.snapshot(), before)
            self.example("Clip2", remember=True, note="Updated")
            self.assertEqual(styles.snapshot()["profiles"]["story"]["notes"][-1], "Updated")

    def test_keep_feedback_merges_measured_and_explicit_preferences(self):
        self.plan.update(opening="ticket", caption_words=4, caption_band="lower", takeaway="")
        self.project["style"] = {"kind": "podcast"}
        db.save(self.project)
        report = self.feedback(op="inspect")
        self.analyze.assert_called_once_with(self.video)
        self.assertEqual(report["kind"], "podcast")
        self.assertEqual(report["metrics"], METRICS)
        self.assertEqual(report["settings"], dict(opening="ticket", ending="natural",
                                                  caption_words=4, caption_band="lower"))
        self.assertEqual(styles.snapshot()["entries"], [])
        saved = self.feedback(kind="podcast", settings={"pace": "relaxed", "caption_words": 6})
        item = saved["entries"][0]
        self.assertEqual(item["origin"], "edit")
        self.assertTrue(item["remember"])
        self.assertEqual(item["settings"], dict(opening="ticket", ending="natural", caption_band="lower",
                                                 pace="relaxed", caption_words=6))
        self.assertEqual(saved["profiles"]["podcast"]["reference"], METRICS)
        self.assertEqual(saved["profiles"]["podcast"]["pace"], "relaxed")

    def test_negative_feedback_only_keeps_requested_changes(self):
        positive = self.feedback()["entries"][0]
        self.assertEqual(positive["settings"]["pace"], "fast")
        changed = self.feedback(match=False, settings={"opening": "none"}, note="  Avoid   spoilers. ")
        self.assertEqual(len(changed["entries"]), 1)
        item = changed["entries"][0]
        self.assertNotEqual(positive["id"], item["id"])
        self.assertEqual(item["settings"], {"opening": "none"})
        self.assertEqual(item["note"], "Avoid spoilers.")
        profile = changed["profiles"]["story"]
        self.assertEqual(profile["opening"], "none")
        self.assertEqual(profile["pace"], "balanced")
        self.assertIsNone(profile["reference"])
        with self.assertRaises(ValueError):
            self.feedback(match=False)
        self.assertEqual(styles.snapshot(), changed)

    def test_inspection_and_feedback_do_not_change_review_approval_or_published_files(self):
        for state in ("review", "approved", "published"):
            with self.subTest(state=state):
                self.record["state"] = state
                if state == "approved":
                    self.record.update(approved=100, export="reviewed")
                if state == "published":
                    self.record.update(permalink=URL)
                db.save(self.project)
                before = {p: p.read_bytes() for p in db.JOBS.rglob("*") if p.is_file()}
                self.feedback(op="inspect")
                self.feedback(note="Keep the pace.")
                self.assertEqual({p: p.read_bytes() for p in db.JOBS.rglob("*") if p.is_file()}, before)
                self.assertEqual(list(db.EXPORTS.iterdir()), [])
        self.enqueue.assert_not_called()
        db.instagram.publish.assert_not_called()
        self.link.assert_not_called()

    def test_inspect_uses_only_selected_speech_and_refuses_stale_or_tampered_drafts(self):
        db.write(self.video.parent/"words.json", [
            dict(start=4, text="Punchline, joke, comedy, laugh."),
            dict(start=33, text="Interview guest. Tell me about your experience. Did you? Do you?"),
        ])
        self.assertEqual(self.feedback(op="inspect")["kind"], "meme")
        self.analyze.reset_mock()
        for bad in ({"rev": 2}, {"rev": True}, {"rid": db.uid()}):
            with self.assertRaises(ValueError):
                self.feedback(**bad)
        self.video.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.feedback()
        self.analyze.assert_not_called()
        self.assertEqual(styles.snapshot()["entries"], [])

    def test_reference_upload_requires_authorization_and_never_retains_media(self):
        path = db.INBOX/db.uid()
        path.write_bytes(b"example")
        for invalid in ("yes", False, 1):
            with self.assertRaises(ValueError):
                self.example(url="", file=path.name, authorized=invalid)
        self.analyze.assert_not_called()
        item = self.example(url="", file=path.name, authorized=True, settings={"pace": "balanced"})
        self.assertEqual(item["origin"], "upload")
        self.assertEqual(item["settings"], {"pace": "balanced", "caption_band": "middle"})
        self.analyze.assert_called_once_with(path)
        self.assertFalse(path.exists())
        self.link.assert_not_called()
        path.write_bytes(b"unreadable")
        self.analyze.side_effect = ValueError("Bad video")
        with self.assertRaisesRegex(ValueError, "Bad video"):
            self.example(url="", file=path.name, authorized=True)
        self.assertFalse(path.exists())

    def test_blocked_link_needs_notes_or_explicit_preferences_and_preserves_prior_success(self):
        first = self.example(remember=True)
        self.link.side_effect = ValueError("upstream error")
        with self.assertRaises(ValueError):
            self.example()
        self.assertEqual(styles.snapshot()["entries"], [first])
        item = self.example("Private2", remember=True)
        self.assertFalse(item["usable"])
        self.assertFalse(item["remember"])
        self.assertEqual(item["warning"], style_links.BLOCKED)
        with self.assertRaises(ValueError):
            styles.request({"style_reference": item["id"]})
        updated = self.example("Private2", note="Use a slow opening.", remember=True)
        self.assertTrue(updated["usable"])
        self.assertIsNone(updated["metrics"])
        self.assertEqual(len(styles.snapshot()["entries"]), 2)

    def test_invalid_requests_do_not_analyze_or_persist(self):
        for payload in ({"style_kind": "unrecognized"}, {"style_reference": "../item"},
                        {"use_preferences": "false"}, {"style_reference": db.uid()}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                styles.request(payload)
        for payload in ({"kind": []}, {"kind": "auto"}, {"note": "x"*421}, {"name": 42},
                        {"match": "no"}, {"remember": 0}, {"url": "https://example.test"},
                        {"settings": "fast"}, {"settings": {"caption_words": 3.0}},
                        {"settings": {"caption_band": "upper"}}, {"settings": {"pace": "instant"}},
                        {"settings": {"publish": True}}, {"op": "publish"}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.example(**payload)
        self.link.assert_not_called()
        self.analyze.assert_not_called()
        self.assertEqual(styles.snapshot()["entries"], [])

    def test_new_project_passes_style_to_planner_and_persists_only_render_settings(self):
        item = self.example(kind="meme", note="End on a reaction.", settings={"caption_words": 4})
        pid = db.create(dict(kind="youtube", url="https://youtu.be/abcdefghijk", authorized=True,
                             style_reference=item["id"], credit="Host", use_preferences=False))
        folder = db.JOBS/pid
        project = db.load(pid)
        project["duration"] = 90
        db.save(project)
        (folder/"source.mp4").write_bytes(b"normalized fixture")
        db.write(folder/"words.json", [dict(start=0, end=9, text="The evidence suggests a different topic.")])
        with patch.object(editor, "chatgpt_ready", return_value=True), \
             patch.object(editor, "plan_reels", return_value=([deepcopy(self.plan)], "Test")) as planner, \
             patch.object(db, "encode", side_effect=lambda p, r, *args: r.update(state="review")):
            db.process(pid, lambda *args: None)
        selected = planner.call_args.kwargs["style"]
        self.assertEqual(selected["kind"], "meme")
        self.assertEqual(selected["notes"], ["End on a reaction."])
        self.assertEqual(selected["reference"], METRICS)
        saved = db.load(pid)
        self.assertNotIn("notes", saved["style"])
        self.assertNotIn("reference", saved["style"])
        reel = saved["reels"][0]
        self.assertEqual(reel["state"], "review")
        self.assertEqual(reel["plan"]["caption_words"], 4)
        self.assertEqual(reel["plan"]["takeaway"], "")
        self.assertEqual(reel["plan"]["credit"], "")
        self.assertIn("Host", reel["plan"]["caption"])
        db.instagram.publish.assert_not_called()
