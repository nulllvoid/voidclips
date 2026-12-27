"""Offline checks of the caption layout and hook on synthetic portrait frames."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from PIL import Image, ImageChops

from studio.render import Compositor, FPS, H, INK, W, _phrases, _timeline


def track(text):
    return [dict(text=token, start=i*.15, end=(i+1)*.15) for i, token in enumerate(text.split())]


def compose(words=(), *, duration=10, framing="auto", **options):
    cuts = _timeline([dict(start=0, end=duration, framing=framing)], duration)
    plan = dict(opening="none", hook="Why train?", takeaway="", embedded_ranges=[])
    return Compositor({**plan, **options}, cuts, words, cuts[-1].stop)


def subtitle_box(comp, t=.25, wide=False):
    """Compare with the same frame minus the subtitle, including any opening graphic."""
    raw = Image.new("RGB", (W, H), INK)
    frame = comp.body(raw, wide, t)
    with patch.object(comp, "starts", []):
        backdrop = comp.body(raw, wide, t)
    return ImageChops.difference(frame, backdrop).getbbox()


class CaptionStyleTests(TestCase):
    words = track("meaningful strength training")

    def test_available_word_counts_and_default_preserve_order(self):
        words = track("red fox " * 6)
        original = deepcopy(words)
        for limit in (3, 4, 6):
            groups = compose(words, caption_words=limit).groups
            self.assertEqual([len(g) for g in groups], [limit] * (len(words)//limit))
            self.assertEqual([item[2] for g in groups for item in g], [w["text"] for w in words])
        self.assertEqual(compose(words).groups, compose(words, caption_words=6).groups)
        self.assertEqual(words, original)

    def test_limit_counts_visible_words_and_respects_reviewed_breaks(self):
        reviewed = [
            dict(start=0, end=1, text="one two three four"),
            dict(start=1, end=1.5, text="new line", phrase_start=True),
        ]
        original = deepcopy(reviewed)
        groups = compose(track("ignore this"), subtitle_words=reviewed, caption_words=3).groups
        self.assertEqual([" ".join(w[2] for w in g) for g in groups], ["one two three", "four", "new line"])
        self.assertEqual(groups[1][0][:2], (.75, 1.0))
        self.assertEqual(reviewed, original)

    def test_number_and_unit_stay_together_when_cuts_are_reordered(self):
        cuts = _timeline([dict(start=2, end=3), dict(start=0, end=1)], 3)
        words = track("We took 3 .5 grams today")
        words.append(dict(start=2, end=2.6, text="How?"))
        groups = _phrases(cuts, words, 3)
        self.assertEqual([" ".join(w[2] for w in g) for g in groups], ["How?", "We took", "3.5 grams today"])
        self.assertEqual(groups[1][0][0], 1.0)

    def test_two_line_bands_clear_the_face_and_bottom_controls(self):
        boxes = {}
        for band in ("middle", "auto", "lower"):
            comp = compose(self.words, caption_band=band)
            left, top, right, bottom = boxes[band] = subtitle_box(comp, 0)
            self.assertGreater(bottom-top, 100)  # two lines, including the initial motion
            self.assertGreaterEqual(left, 80)
            self.assertLessEqual(right, 940)
            self.assertGreaterEqual(top, 1133)
            self.assertLessEqual(bottom, 1536)
        self.assertEqual(subtitle_box(compose(self.words), 0), boxes["auto"])
        self.assertLess(boxes["middle"][1], boxes["auto"][1])
        self.assertLess(boxes["auto"][1], boxes["lower"][1])

    def test_middle_yields_to_inserts_and_panel_faces(self):
        portrait = compose(self.words, caption_band="middle")
        self.assertEqual(subtitle_box(portrait, wide=True), subtitle_box(compose(self.words)))
        for band in ("middle", "auto", "lower"):
            panel = compose(self.words, framing="panel", caption_band=band)
            _, top, _, bottom = subtitle_box(panel)
            self.assertGreaterEqual(top, 1350)
            self.assertLessEqual(bottom, 1570)

    def test_middle_waits_for_a_phrase_break_after_the_question(self):
        words = [dict(start=0, end=2.2, text="First"), dict(start=3, end=4, text="First")]
        comp = compose(words, opening="classic", caption_band="middle", hook_seconds=1.2)
        under_question = subtitle_box(comp, .5)
        self.assertGreaterEqual(under_question[1], 1212)
        self.assertEqual(subtitle_box(comp, 1.5), under_question)
        self.assertLess(subtitle_box(comp, 3.5)[1], under_question[1])

    def test_embedded_subtitles_always_win(self):
        raw = Image.new("RGB", (W, H), "#526184")
        for band in ("middle", "auto", "lower"):
            comp = compose(self.words, caption_band=band, caption_words=3,
                           embedded_ranges=[dict(start=0, end=1)], cover_subtitles=True)
            self.assertIsNone(ImageChops.difference(raw, comp.body(raw, False, .1)).getbbox())

    def test_duration_controls_visibility_without_extending_the_edit(self):
        self.assertEqual(compose().open_time, 2.45)
        self.assertEqual(compose(hook="word " * 20).open_time, 5.1)
        raw = Image.new("RGB", (W, H), INK)
        for seconds in (1.2, 3, 5.1):
            comp = compose(opening="classic", hook_seconds=seconds)
            self.assertEqual(comp.open_time, seconds)
            self.assertEqual(comp.nframes, 10*FPS)
            self.assertIsNotNone(ImageChops.difference(raw, comp.body(raw, False, seconds-.3)).getbbox())
            self.assertIsNone(ImageChops.difference(raw, comp.body(raw, False, seconds)).getbbox())
        short = compose(duration=2, opening="ticket", hook_seconds=5.1)
        self.assertAlmostEqual(short.open_time, 1.1)
        self.assertEqual(short.nframes, 2*FPS)
        with self.assertRaises(ValueError):
            compose(duration=55, hook_seconds=1.2)

    def test_invalid_options_do_not_silently_change_the_edit(self):
        for field, values in (
            ("caption_words", [True, 3.0, "4", 5, 7]),
            ("caption_band", ["top", "bottom", None, []]),
            ("hook_seconds", [True, "3", None, 1.19, 5.11, float("nan"), float("inf")]),
        ):
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    compose(**{field: value})
