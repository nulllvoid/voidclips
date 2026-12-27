"""The comparison is local and uses only user-reported 24-hour observations."""
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

if __package__:
    from .test_projects import Workspace
else:
    from test_projects import Workspace

from studio import outcomes, projects as db


class OutcomesTests(Workspace):
    now = 1_800_000_000
    day = 24 * 3600
    link = "https://www.instagram.com/example_creator/reel/NEW-42/"
    archive = ("archive-fixture", "An earlier Reel", 32.5, "OLD_12")

    def setUp(self):
        super().setUp()
        self.file = db.DATA / "outcomes.json"
        self.enterContext(patch.object(outcomes, "time", Mock(time=lambda: self.now)))
        network = self.enterContext(patch("socket.create_connection", side_effect=AssertionError("Offline only")))
        self.addCleanup(network.assert_not_called)
        self.addCleanup(db.instagram.publish.assert_not_called)
        self.addCleanup(self.enqueue.assert_not_called)

    def publish_fixture(self, **changes):
        self.record.update(state="published", permalink=self.link, published_at=self.now - self.day,
                           delivery=dict(account="example_creator"), method="meta", media_id="200")
        self.record.update(changes)
        db.save(self.project)

    def save(self, **changes):
        data = dict(id=self.rid, op="save", age_hours=24, views=1200)
        return outcomes.action({**data, **changes})

    def test_rendered_labels_are_kept_separate_from_entered_metrics(self):
        info = dict(opening='ticket', hook='The first question', framing=['Stack', 'Fit'], language='roman')
        info["revision"]=3
        self.publish_fixture(render_info=info,rev=5)
        row = self.save(render_info={"language": "en"})["rows"][0]
        self.assertEqual(row["render_info"], info)
        self.assertEqual(row["revision"], 3)

    def test_only_published_non_practice_rows_are_eligible(self):
        for state in ("review", "approved", "posting", "queued", "uncertain", "failed"):
            self.publish_fixture(state=state)
            self.assertEqual(outcomes.snapshot(), {"rows": []})
            with self.assertRaises(ValueError):
                self.save()
        self.project["kind"] = "practice"
        self.publish_fixture()
        self.assertEqual(outcomes.snapshot(), {"rows": []})
        self.assertFalse(self.file.exists())

    def test_rejects_unrelated_accounts_and_external_or_missing_links(self):
        self.publish_fixture()
        for change in (dict(delivery={"account": "other"}), dict(approval={"account": "other"}),
                       dict(permalink="https://instagram.com/other/reel/NEW-42/"),
                       dict(permalink="https://instagram.com.example/reel/NEW-42/"),
                       dict(permalink="", media_id=""), dict(permalink="", method="manual")):
            with self.subTest(change=change):
                db.save(dict(self.project, reels=[{**self.record, **change}]))
                self.assertFalse(outcomes.snapshot()["rows"])
                with self.assertRaises(ValueError):
                    self.save()
        self.assertFalse(self.file.exists())

    def test_archive_stem_is_stable_without_files_or_duplicate_project_rows(self):
        db.ARCHIVE.append(self.archive)
        self.publish_fixture(permalink="https://instagram.com/p/OLD_12")
        expected = dict(id="archive-fixture", title="An earlier Reel", topic="unclassified",
                        layout="unclassified", published_at=None, metrics=None,
                        permalink="https://www.instagram.com/example_creator/reel/OLD_12/")
        self.assertEqual(outcomes.snapshot(), {"rows": [expected]})
        with self.assertRaises(ValueError):
            self.save()
        self.save(id="archive-fixture", topic="fitness", layout="speaker")
        self.assertEqual(outcomes.snapshot()["rows"][0]["metrics"]["views"], 1200)

    def test_project_style_is_a_fallback_and_never_supplies_outcomes(self):
        self.project.update(kind="youtube", style=dict(topic="mindset", layout="podcast",
                                                      metrics=dict(views=999), notes=["private"]))
        self.plan.update(topic="relatable", layout="unsupported")
        self.publish_fixture()
        self.assertEqual(outcomes.snapshot(), {"rows": [
            dict(id=self.rid, title=self.plan["title"], topic="relatable", layout="podcast",
                 permalink=self.link, published_at=self.now - self.day, metrics=None)
        ]})
        self.plan["layout"] = "reaction"
        db.save(self.project)
        self.assertEqual(outcomes.snapshot()["rows"][0]["layout"], "reaction")
        self.assertFalse(self.file.exists())

    def test_manual_link_timestamp_is_not_the_publication_time(self):
        self.act("approve", rights=True)
        self.act("link", url=self.link)
        self.assertTrue(self.draft()["published_at"])
        row = self.save(retention=41.7, shares=30, saves=12)["rows"][0]
        self.assertIsNone(row["published_at"])
        self.assertEqual(row["metrics"], dict(views=1200, retention=41.7, shares=30, saves=12))

    def test_confirmed_post_preserves_results_when_the_link_arrives(self):
        self.publish_fixture(permalink="")
        self.assertEqual(self.save()["rows"][0]["permalink"], "")
        self.publish_fixture()
        row = outcomes.snapshot()["rows"][0]
        self.assertEqual((row["id"], row["permalink"], row["metrics"]["views"]), (self.rid, self.link, 1200))

    def test_known_publication_must_reach_24_hours_before_entry(self):
        self.publish_fixture(published_at=self.now - self.day + 1)
        with self.assertRaisesRegex(ValueError, "24 hours"):
            self.save()
        self.assertFalse(self.file.exists())
        self.publish_fixture(published_at=self.now - self.day)
        self.save()
        # Older posts can still receive the observation taken at 24 hours.
        self.now += 2 * self.day
        self.assertEqual(self.save(views=42)["rows"][0]["metrics"]["views"], 42)
        with self.assertRaises(ValueError):
            self.save(age_hours=72)

    def test_only_explicit_24_hour_observations_can_enter_the_comparison(self):
        self.publish_fixture()
        with self.assertRaises(ValueError):
            outcomes.action(dict(op="save", id=self.rid, views=500))
        for age in (None, "24", True, 0, 6, 23.99, 24.01, 48, float("nan")):
            with self.subTest(age=age), self.assertRaises(ValueError):
                self.save(age_hours=age)
        self.assertFalse(self.file.exists())
        db.write(self.file, {self.rid: dict(metrics=dict(age_hours=4, views=120))})
        self.assertIsNone(outcomes.snapshot()["rows"][0]["metrics"])
        self.save()
        self.assertEqual(db.read(self.file)[self.rid]["metrics"]["age_hours"], 24)

    def test_unknown_values_do_not_turn_into_measured_zero(self):
        self.publish_fixture()
        row = self.save(views=0, retention=0, shares=0, saves=0)["rows"][0]
        self.assertEqual(row["metrics"], dict(views=0, retention=0.0, shares=0, saves=0))
        row = self.save(views=1, retention=None, shares="")["rows"][0]
        self.assertEqual(row["metrics"], dict(views=1, retention=None, shares=None, saves=None))
        row = self.save(retention=100)["rows"][0]
        self.assertIs(type(row["metrics"]["retention"]), float)

    def test_corrections_preserve_labels_without_mutating_published_projects(self):
        self.publish_fixture()
        original = db.load(self.pid)
        self.save(topic="source", layout="standard")
        updated = self.save(views=15, topic="fitness", retention=55)["rows"][0]
        self.assertEqual((updated["topic"], updated["layout"]), ("fitness", "standard"))
        self.assertEqual(updated["metrics"]["views"], 15)
        removed = outcomes.action(dict(op="remove", id=self.rid))["rows"][0]
        self.assertEqual(removed, {**updated, "metrics": None})
        self.assertEqual(outcomes.snapshot()["rows"], [removed])
        self.assertEqual(db.load(self.pid), original)
        self.assertFalse((db.DATA / "published").exists())

    def test_invalid_values_do_not_overwrite_existing_data(self):
        self.publish_fixture()
        self.save()
        before = self.file.read_bytes()
        for key, invalid in (
            ("views", [None, -1, True, "", "10", 3.1, 2**53]),
            ("shares", [False, -1, 2.3, "4"]),
            ("saves", [True, -3, "five"]),
            ("retention", [True, -0.1, 100.1, "3%", float("nan"), float("inf")]),
            ("topic", ["reaction", "bogus", None]),
            ("layout", ["mindset", ["speaker"]]),
            ("id", [None, [], "../project", "missing"]),
            ("op", ["publish", "approve", "post", None]),
        ):
            for value in invalid:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    self.save(**{key: value})
        self.assertEqual(self.file.read_bytes(), before)

    def test_concurrent_corrections_keep_both_posts_and_remove_only_one(self):
        db.ARCHIVE.append(self.archive)
        self.publish_fixture()
        with ThreadPoolExecutor(max_workers=2) as workers:
            first = workers.submit(self.save, views=500)
            second = workers.submit(self.save, id=self.archive[0], views=200)
            first.result()
            second.result()
        rows = outcomes.snapshot()["rows"]
        self.assertEqual([row["metrics"]["views"] for row in rows], [500, 200])
        updated = outcomes.action(dict(op="remove", id=self.rid))["rows"]
        self.assertIsNone(updated[0]["metrics"])
        self.assertEqual(updated[1], rows[1])

    def test_interrupted_replace_preserves_prior_observations(self):
        self.publish_fixture()
        before = self.save()
        with patch.object(db.os, "replace", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.save(views=99)
        self.assertEqual(outcomes.snapshot(), before)
        self.assertFalse(list(db.DATA.glob("outcomes.*.tmp")))
