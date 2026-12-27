"""Offline source-clock alignment with synthetic audio and controlled decodes."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

from studio import alignment as al


def word(text, start, end, probability=.83, **flags):
    return dict(text=text, start=start, end=end, probability=probability, **flags)


class AlignmentTests(TestCase):
    def setUp(self):
        offline = self.enterContext(patch("socket.create_connection", side_effect=AssertionError("Offline")))
        self.addCleanup(offline.assert_not_called)
        self.audio = self.enterContext(patch.object(al, "_audio", side_effect=lambda _, a, b:
                                                 np.zeros((round((b-a)*al.RATE), 2), np.float32)))
        self.decode = self.enterContext(patch.object(al, "_decode"))
        self.speech = self.enterContext(patch.object(al, "_Speech")).return_value
        self.speech.peak.side_effect = lambda a, b: .8 if a < 14.6 else .08
        self.speech.supports.return_value = True
        self.speech.attack.return_value = False
        self.speech.onset.side_effect = lambda a, b, n: b-.16
        self.speech.release.side_effect = lambda t: t
        self.stats = {}
        self.progress = Mock()

    def align(self, words, fresh, check=None, language="auto", end=14.3):
        old = deepcopy(words)
        self.decode.side_effect = [deepcopy(fresh), deepcopy(fresh if check is None else check)]
        out = al.align("local.mp4", words, [dict(start=10, end=end)], language,
                       self.progress, report=self.stats)
        self.assertEqual(old, words)
        self.progress.assert_called_with(1.)
        return out

    def test_missing_opening_stretched_word_and_phantom_after_trim(self):
        anchors = [word("this", 10.6, 10.78), word("right", 10.78, 11), word("now", 11, 11.25)]
        raw = [word("outside", 3, 4), word("saw", 10.4, 10.6), *anchors,
               word("then", 11.25, 11.9), word("again", 14.2, 14.5),
               word("we're", 14.7, 14.95), word("later", 23, 23.2)]
        heard = [word("We", 10, 10.12), word("can", 10.12, 10.3), word("solve", 10.3, 10.6),
                 *anchors, word("then", 11.25, 14.2), word("again", 14.2, 14.5)]
        for end in (14.3, 15.2):
            result = self.align(raw, heard, end=end)
            self.assertEqual([w["text"] for w in result], ["outside", *[w["text"] for w in heard], "later"])
            self.assertEqual(result[7]["start"], 14.04)
            self.assertEqual(result[8]["end"], 14.5)
            self.assertEqual((self.stats["added"], self.stats["removed"]), (3, 2))
            self.assertTrue(all(a["end"] <= b["start"] for a, b in zip(result, result[1:])))
            self.assertEqual((result[0], result[-1]), (raw[0], raw[-1]))

    def test_realign_pause_ellipses_without_replacing_spelling(self):
        raw = [word(" We", 10, 10.2), word(" wait...", 10.2, 12.1), word(" ...here.", 13.5, 14.1)]
        heard = [word("We", 10, 10.2), word("wait", 10.2, 10.5), word("Here", 10.5, 14.1)]
        result = self.align(raw, heard)
        self.assertEqual([w["text"] for w in result], ["We", "wait", "here."])
        self.assertEqual(result[1]["end"], 10.5)
        self.assertEqual(result[2]["start"], 13.94)
        self.assertEqual(self.stats["removed"], 0)

    def test_ambiguous_name_and_user_corrections_are_preserved(self):
        raw = [word("It", 10, 10.2), word("was", 10.2, 10.4), word("Asha", 10.4, 10.8),
               word("today", 11.2, 11.5, corrected=True)]
        other = [*raw[:2], word("Asher", 10.4, 10.8), word("today", 10.8, 11.3)]
        self.assertEqual(self.align(raw, other), raw)
        self.assertEqual(self.stats["review"], 1)

    def test_weak_lead_in_moves_with_the_stretched_next_word(self):
        # A voice at the very start of the context belongs to a different shot.
        self.speech.peak.side_effect = lambda a, b: .85 if a < 9.5 else .08
        self.speech.onset.side_effect = lambda a, b, n: b-.32
        raw = [word("It", 10, 10.8), word("was", 10.8, 13.45), word("raining", 13.45, 13.98)]
        broad = [word("It", 8.5, 10.8), *raw[1:]]
        out = self.align(raw, broad, check=raw)
        self.assertAlmostEqual(out[0]["start"], 12.92)
        self.assertEqual(out[0]["end"], out[1]["start"])
        self.assertEqual(out[1]["end"], out[2]["start"])

    def test_trailing_ellipsis_preserves_onset_of_an_elongated_syllable(self):
        raw = [word("that", 10, 10.45), word("was...", 10.45, 11.84), word("close", 12, 12.4)]
        out = self.align(raw, raw)
        self.assertEqual(out[1]["start"], 10.45)

    def test_disputed_low_confidence_word_is_flagged_with_a_source_time(self):
        raw = [word("What", 10, 10.2), word("about", 10.2, 10.4), word("Sam?", 10.4, 11, .16)]
        out = self.align(raw, [*raw[:2], word("Stan?", 10.4, 11)])
        self.assertEqual(out[-1]["text"], "Sam?")
        self.assertTrue(out[-1]["needs_review"])
        self.assertIn("10.40s", self.stats["warnings"][0])

    def test_do_not_drop_single_words_on_ambiguous_evidence(self):
        head = [word("we", 14, 14.2), word("heard", 14.2, 14.5)]
        for token in ("Nina", "AI", "₹500", "हाँ", "not", "don't", "can’t"):
            raw = head + [word(token, 14.7, 15)]
            self.assertEqual(self.align(raw, head), raw)
        raw = head + [word("more", 14.7, 15)]
        self.assertEqual(self.align(raw, head, check=raw), raw)
        self.speech.peak.side_effect = lambda a, b: .78
        self.assertEqual(self.align(raw, head), raw)

    def test_non_english_or_poorly_matching_decodes_do_not_replace_translation(self):
        raw = [word("My", 10, 10.2), word("plan", 10.2, 10.55)]
        self.assertEqual(self.align(raw, [], language="hi"), raw)
        self.audio.assert_not_called()
        self.assertEqual(self.align(raw, []), raw)
        self.assertEqual(self.align(raw, [word("Alag", 10, 10.4)]), raw)
        self.assertTrue(self.stats["warnings"])

    def test_model_unavailable_keeps_original_and_does_not_expose_paths(self):
        self.audio.side_effect = OSError("private-path")
        raw = [word("Keep", 11, 11.2)]
        self.assertEqual(self.align(raw, []), raw)
        self.assertNotIn("private-path", str(self.stats))
        self.assertEqual(self.stats["review"], 1)

    def test_repeated_selections_merge_and_long_context_is_bounded(self):
        cuts = [dict(start=30, end=34), dict(start=8, end=13), dict(start=8, end=13),
                dict(start=12, end=17), dict(start=30, end=66)]
        regions = list(al._regions(cuts))
        self.assertEqual(len(regions), 3)
        self.assertEqual(regions[0][:2], (8, 17))
        self.assertEqual(regions[1][3], regions[2][2])
        self.assertTrue(all(b-a < 24 for a, b, _, _ in regions))
        for end in (0, float("nan"), 60):
            with self.assertRaises(ValueError):
                list(al._regions([dict(start=0, end=end)]))


class LocalAudioTests(TestCase):
    def test_attack_at_final_syllable_does_not_squeeze_a_long_word(self):
        evidence = object.__new__(al._Speech)
        evidence.start = 0.
        evidence.voice = np.zeros(64)
        evidence.center = np.zeros(200)
        evidence.level = np.zeros(200)
        evidence.center[141:153] = 20
        self.assertGreater(1.50-evidence.onset(.1, 1.50, 8), .35)

    def test_sustained_centered_attack_after_an_earlier_effect(self):
        rng = np.random.default_rng(17)
        audio = rng.normal(0, .001, (al.RATE, 2)).astype("float32")
        for begin, stop in ((.22, .31), (.67, .82)):
            s = slice(round(begin*al.RATE), round(stop*al.RATE))
            audio[s] += rng.normal(0, .07, (len(audio[s]), 1)).astype("float32")
        with patch("faster_whisper.vad.get_vad_model", return_value=lambda _: np.zeros(32)):
            evidence = al._Speech(audio, 17.)
        self.assertAlmostEqual(evidence.onset(17.2, 17.81, 6), 17.67, delta=.05)
        self.assertEqual(evidence.peak(17.4, 17.6), 0.)
        self.assertFalse(evidence.supports(17.65, 17.82))
        evidence.voice[24] = .22
        self.assertTrue(evidence.supports(17.65, 17.82))

    def test_local_model_keeps_pauses_and_uses_source_clock(self):
        al._model.cache_clear()
        self.addCleanup(al._model.cache_clear)
        w = SimpleNamespace(word="Local", start=.3, end=.6, probability=.97)
        info = SimpleNamespace(language="en", language_probability=.95)
        with patch("faster_whisper.WhisperModel") as model:
            decode = model.return_value.transcribe
            decode.return_value = ([SimpleNamespace(words=[w])], info)
            result = al._decode(np.zeros(al.RATE), 12, None)
            self.assertTrue(model.call_args.kwargs["local_files_only"])
            self.assertFalse(decode.call_args.kwargs["vad_filter"])
            self.assertTrue(decode.call_args.kwargs["word_timestamps"])
            self.assertEqual(result[0]["start"], 12.3)
            info.language = "hi"
            self.assertEqual(al._decode(np.zeros(al.RATE), 12, None), [])
