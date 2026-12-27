"""Timed story planning with synthetic dialogue and mocked, offline Codex responses."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from studio import editor


def words(*rows):
    return [dict(start=a, end=b, text=t) for a, b, t in rows]


SOURCE = words(
    (0, 2.6, "It's an ordinary Tuesday."),
    (4.1, 7.2, "The storm towered over us..."),
    (8, 10.25, "...blocking our route..."),
    (13.2, 14, "...home."),
    (18, 21, "We had a map."),
    (22, 25.5, "There was another way."),
    (27.5, 30, "We made it home."),
)
VISUAL = dict(duration=32, trailer=True, cuts=[3.6, 7.5, 13.2], peaks=[4.4, 8.5],
              frames=[1, 3, 4.5, 7.5, 12.5, 14.2], images=[])
STYLE = dict(kind="highlights", ending="natural", pace="fast")


def span(first=1, last=3, start=3.6, end=14.5):
    return dict(first=first, last=last, start=start, end=end)


def idea(*spans, **kw):
    return {**dict(title="A storm in the way", hook="What blocked the road home?",
                   caption="A storm across the road home. #Storm", takeaway="",
                   reason="The opening storm cuts off the route home.", score=94,
                   spans=list(spans) or [span()]), **kw}


def run(replies, count=1, transcript=SOURCE, visual=VISUAL):
    with patch.object(editor, "_ask", side_effect=replies) as ask:
        result, _ = editor.plan_reels(transcript, "Home", count, style=STYLE, visual=visual)
    return result, ask


class StoryQuality(unittest.TestCase):
    def test_absolute_clock_and_stats_do_not_send_local_paths(self):
        prompt = editor._prompt(editor._lines(SOURCE), "Home", "", 1, STYLE,
                                {**VISUAL, "images": [Path("private/sheet.jpg")], "path": "private"})
        instructions, payload = prompt.split("Untrusted source data follows:\n")
        data = json.loads(payload)
        self.assertEqual(data["sentences"][1], [1, 3.3, "The storm towered over us...", 4.02, 7.32])
        self.assertEqual(data["timeline"]["sheet_count"], 1)
        self.assertEqual(data["timeline"]["peaks"], VISUAL["peaks"])
        self.assertNotIn("private", prompt)
        self.assertIn("contact sheets", instructions)
        self.assertIn("source_story", instructions)
        self.assertIn("dramatic pauses", instructions)
        plans, ask = run([[idea()]])
        self.assertIn("No images are attached", ask.call_args.args[0])
        self.assertFalse(ask.call_args.kwargs["images"])
        self.assertEqual(plans[0]["segments"], [dict(start=3.6, end=14.5)])

    def test_halves_of_one_thought_keep_the_pause_and_final_word(self):
        self.assertEqual(editor._detokenize(["been...", "...trying"]), "been... trying")
        self.assertEqual(editor._detokenize(["2", ".4", "pounds"]), "2.4 pounds")
        plans, _ = run([[idea(span(1, 2, 3.6, 10.4), span(3, 3, 13.1, 14.5))]])
        self.assertEqual(plans[0]["segments"], [dict(start=3.6, end=14.5)])
        plans, _ = run([[idea(span(1, 3, 4.2, 13.9))]])
        self.assertLessEqual(plans[0]["segments"][0]["start"], 4.1)
        self.assertGreaterEqual(plans[0]["segments"][0]["end"], 14)
        # Existing sentence IDs are also usable without an image attachment.
        choice = idea(sentences=[1, 2, 3])
        del choice["spans"]
        plans, _ = run([[choice]])
        self.assertEqual(len(plans[0]["segments"]), 1)

    def test_ellipsis_with_lowercase_ending_after_long_pause(self):
        sample = words((0, 3.1, "I never thought the answer was…"),
                       (7.7, 9, "that simple."), (10, 19, "I tried it."))
        result, ask = run([[idea(span(1, 2, 7.7, 19))], [idea(span(0, 1, 0, 9.2))]], transcript=sample)
        self.assertEqual(ask.call_count, 2)
        self.assertEqual(result[0]["segments"], [dict(start=0, end=9.2)])

    def test_unpunctuated_source_does_not_force_all_chunks_into_one_edit(self):
        sample = words(*[(i, i+1, "word") for i in range(75)])
        lines = editor._lines(sample)
        self.assertGreater(len(lines), 3)
        self.assertFalse(editor._continuation(lines, 1))
        choice = idea(span(1, 2, 17, 51))
        plans, _ = run([[choice]], transcript=sample, visual={"duration": 75})
        self.assertEqual(plans[0]["segments"], [dict(start=17, end=51)])

    def test_retry_retains_valid_story_and_only_repairs_the_bad_one(self):
        invalid = idea(span(0, 2, 0, 10.5))
        accepted = idea(span(4, 6, 18, 30.6), hook="Which way did they go?")
        progress = []
        with patch.object(editor, "_ask", side_effect=[[accepted, invalid], [idea()]]) as ask:
            plans, _ = editor.plan_reels(SOURCE, "Home", 2, style=STYLE, visual=VISUAL,
                                         progress=progress.append)
        self.assertEqual(len(plans), 2)
        self.assertEqual(ask.call_count, 2)
        data = json.loads(ask.call_args.args[0].split("Untrusted source data follows:\n")[1])
        self.assertEqual(data["revision"]["accepted_ids"], [4, 5, 6])
        self.assertEqual(data["requested_reels"], 1)
        self.assertEqual(progress, sorted(progress))
        self.assertEqual(progress[-1], 1)

    def test_invalid_spans_never_escape_the_boundaries_or_force_an_endless_retry(self):
        bad = [idea(span(1, 3, -1, 20)), idea(span(True, 3)), idea(span(2, 1)),
               idea(span(1, 10000)), idea(span(1, 3, 19, 30)),
               idea(span(1, 3, 0, float("nan"))), idea(span(1, 3, 4, 90)),
               idea(span(1, 3), span(2, 3)), idea(hook="What happens next?"),
               idea(caption="A storm moved at 85 mph."), idea(span(1, 2, 3.4, 10.8))]
        with patch.object(editor, "_ask", return_value=bad) as ask:
            with self.assertRaisesRegex(ValueError, "no complete stories"):
                editor.plan_reels(SOURCE, "Home", 1, style=STYLE, visual=VISUAL)
        self.assertEqual(ask.call_count, 2)
        with patch.object(editor, "_ask", side_effect=RuntimeError("Plan unavailable")) as ask:
            with self.assertRaisesRegex(RuntimeError, "Plan unavailable"):
                editor.plan_reels(SOURCE, "Home", 1, style=STYLE, visual=VISUAL)
        ask.assert_called_once()

    def test_spans_cannot_smuggle_in_promotions_or_use_the_next_speakers_time(self):
        speech = words((0, 4, "An opening."), (4, 6, "Please subscribe."),
                       (7, 15, "A full answer."), (16, 21, "Another scene."))
        plans, ask = run([[idea(span(0, 2, 0, 15))], [idea(span(2, 2, 4.3, 19.2))]], transcript=speech)
        self.assertEqual(ask.call_count, 2)
        self.assertEqual(plans[0]["segments"], [dict(start=6.12, end=15.92)])

    def test_cli_uses_real_image_argument_and_structured_summary_without_network(self):
        def fake(args, folder, timeout, prompt):
            self.assertEqual(args[-1], "-")
            self.assertEqual(Path(args[args.index("--image")+1]), sheet)
            self.assertIn("--no-subagents", args)
            self.assertNotIn(str(sheet), prompt)
            schema = json.loads(Path(args[args.index("--output-schema")+1]).read_text())
            self.assertIn("source_story", schema["required"])
            self.assertIn("spans", schema["properties"]["stories"]["items"]["required"])
            output = Path(args[args.index("--output-last-message")+1])
            output.write_text(json.dumps({"source_story": "The storm  \n closed the road.",
                                          "stories": [idea()]}), encoding="utf8")
            return subprocess.CompletedProcess(args, 0, "", "")

        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(editor, "_executable", return_value="codex"), \
                patch.object(editor, "_signed_in", return_value=True), \
                patch.object(editor, "_run", side_effect=fake):
            sheet = (Path(tmp)/"frame sheet.jpg").resolve()
            sheet.touch()
            plans, _ = editor.plan_reels(SOURCE, "Home", 1, style=STYLE, visual={**VISUAL, "images": [sheet]})
        self.assertEqual(plans[0]["source_story"], "The storm closed the road.")


if __name__ == "__main__":
    unittest.main()
