"""Offline coverage for subtitle arbitration, retiming and per-reel overrides."""

from copy import deepcopy
from types import SimpleNamespace
import unittest

from PIL import Image, ImageDraw

from studio.captions import CaptionGuard, prepare_words


def cut(start, end, first):
    return SimpleNamespace(start=start, end=end, first=first)


def picture(color=None, top=787):
    image = Image.new("RGB", (608, 1080), "#3a6185")
    draw = ImageDraw.Draw(image)
    # Large bright regions are ordinary objects, not letter strokes.
    draw.rectangle((0, 635, 150, 686), fill="white")
    if color:
        for x in range(136, 470, 24):
            draw.rectangle((x, top, x+9, top+34), fill=color)
    return image


def small_text(wide):
    image = Image.new("RGB", (1080, 1920), "#516079")
    draw = ImageDraw.Draw(image)
    for y in ((1117, 1142) if wide else (1661, 1745)):
        for x in range(220, 850, 12):
            draw.rectangle((x, y, x+5, y+(10 if wide else 31)), fill="white")
    return image


class CollisionTests(unittest.TestCase):
    def test_fleeting_detail_is_not_a_caption_and_masks_stop_at_shot_changes(self):
        frame=small_text(True)
        guard=CaptionGuard([cut(20,22,0)],dict(style_kind="highlights",
                           _shots=[dict(start=20),dict(start=20.25)]))
        self.assertIs(frame,guard.mask_small(frame,0,True))
        self.assertIs(frame,guard.mask_small(frame,1/24,True))
        self.assertIsNot(frame,guard.mask_small(frame,2/24,True))
        self.assertIs(frame,guard.mask_small(frame,.25,True))

    def test_small_and_clipped_source_lines_yield_to_corrected_subtitles(self):
        for wide, y in ((True, 1119), (False, 1665)):
            frame = small_text(wide)
            guard = CaptionGuard()
            result = guard.mask_small(frame, .1, wide)
            self.assertEqual(result.getpixel((220, y)), (12, 16, 20))
            self.assertEqual(frame.getpixel((220, y)), (255, 255, 255))
            self.assertEqual(result.getpixel((220, 500)), frame.getpixel((220, 500)))
            self.assertFalse(guard.detect(result, .1))

    def test_preserve_reviewed_ranges_and_clear_mask_at_cut(self):
        cuts = [cut(20, 21, 0), cut(25, 26, 24)]
        guard = CaptionGuard(cuts, {"embedded_ranges": [{"start": 20, "end": 20.5}]})
        frame = small_text(True)
        self.assertIs(guard.mask_small(frame, 0, True), frame)
        self.assertIsNot(guard.mask_small(frame, .8, True), frame)
        clean = picture()
        self.assertIsNot(guard.mask_small(clean, .9, True), clean)
        self.assertIs(guard.mask_small(clean, 1, True), clean)

    def test_no_unnecessary_mask_on_plain_background_or_readable_source_captions(self):
        for frame in (picture(), picture("white")):
            guard = CaptionGuard()
            self.assertIs(guard.mask_small(frame, 0, False), frame)
            self.assertIs(guard.mask_small(frame, 0, True), frame)

    def test_detects_caption_band_on_portrait_without_treating_a_title_as_subtitles(self):
        for color in ("white", "#ffdf0e"):
            self.assertTrue(CaptionGuard().detect(picture(color), .2))
        self.assertFalse(CaptionGuard().detect(picture("white", 250), .2))
        self.assertFalse(CaptionGuard().detect(picture(), .2))

    def test_bridges_a_frame_drop_but_resets_at_cut(self):
        guard = CaptionGuard([cut(3, 4, 0), cut(25, 26, 24)])
        self.assertTrue(guard.detect(picture("white"), 0))
        self.assertTrue(guard.detect(picture(), 1/24))
        self.assertFalse(guard.detect(picture(), .16))
        self.assertTrue(guard.detect(picture("white"), 23/24))
        self.assertFalse(guard.detect(picture(), 1))

    def test_source_ranges_map_onto_reordered_cuts(self):
        guard = CaptionGuard([cut(80, 82, 0), cut(10, 14, 48)], {
            "embedded_ranges": [dict(start=81.75, end=95), dict(start=10.5, end=11)]
        })
        self.assertFalse(guard.detect(picture("white"), 0))
        self.assertTrue(guard.detect(picture(), 1.75))
        self.assertFalse(guard.detect(picture(), 2))
        self.assertTrue(guard.detect(picture(), 2.5))
        self.assertFalse(guard.detect(picture(), 3))

    def test_manual_override_and_auto(self):
        frame = picture("white")
        self.assertFalse(CaptionGuard([], {"embedded_ranges": []}).detect(frame, 0))
        self.assertTrue(CaptionGuard([], {"embedded_ranges": None}).detect(frame, 0))

    def test_manual_cover_keeps_caption_layer_available_between_source_lines(self):
        guard=CaptionGuard([], {"embedded_ranges": [], "cover_subtitles":True})
        for wide in (True,False):
            raw=picture()
            clean=guard.mask_small(raw,1,wide)
            self.assertIsNot(raw,clean)
            self.assertFalse(guard.detect(clean,1))


class TimingTests(unittest.TestCase):
    def setUp(self):
        self.words = [
            dict(text="Maturities", start=676.91, end=677.43),
            dict(text="when", start=677.43, end=677.67),
            dict(text="you", start=677.67, end=677.77),
            dict(text="realise", start=677.77, end=678.05),
        ]

    def test_phrase_split_preserves_times_and_does_not_edit_input(self):
        old = deepcopy(self.words)
        out = prepare_words(self.words, {})
        self.assertEqual(" ".join(w["text"] for w in out), "Maturity is when you realise")
        self.assertEqual(out[0]["start"], 676.91)
        self.assertEqual(out[0]["end"], out[1]["start"])
        self.assertEqual(out[1]["end"], 677.43)
        self.assertEqual(old, self.words)

    def test_preserves_non_idiom_and_reviewed_words(self):
        financial = [dict(text="bond", start=676.5, end=676.91)] + self.words
        self.assertEqual(prepare_words(financial, {}), financial)
        self.words[0]["phrase_start"] = True
        self.assertEqual(prepare_words([], {"subtitle_words": self.words}), self.words)

    def test_repairs_zero_length_words_without_extending_the_span(self):
        words = [dict(start=a, end=b, text=text) for a, b, text in [
            (1.0, 1.6, "a"), (1.6, 1.6, "few"), (1.6, 1.6, "tied"),
            (1.6, 2.3, "time"), (2.3, 2.3, "stamps."),
        ]]
        out = prepare_words(words, {})
        self.assertEqual(out[0]["start"], 1)
        self.assertEqual(out[-1]["end"], 2.3)
        self.assertTrue(all(w["end"] > w["start"] for w in out))
        for before, after in zip(out, out[1:]):
            self.assertAlmostEqual(before["end"], after["start"])

    def test_rejects_invalid_times(self):
        for value in (-1, float("nan"), 681):
            with self.assertRaises(ValueError):
                prepare_words([], {"subtitle_words": [dict(text="is", start=value, end=679)]})


if __name__ == "__main__":
    unittest.main()
