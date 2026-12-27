"""Offline checks for the ClipStudio excerpt labeler."""
import unittest

from studio.cliptitle import headline


class ClipTitleTests(unittest.TestCase):
    def test_repeated_topic_beats_intro_and_filename(self):
        speech = ("Okay, I can explain it. The emergency fund protects your family. "
                  "Without an emergency fund, unexpected expenses can lead to debt.")
        self.assertEqual(headline(speech, "Personal Finance 2026"), "Emergency Fund")

    def test_balanced_topics_follow_speech_order(self):
        self.assertEqual(headline("So, um, yeah. We added automated tests and cut deployment failures.", ""),
                         "Automated Tests & Deployment Failures")
        speech = "Mujhe aaj batana hai ki protein intake aur calorie deficit ka weight loss mein kya kaam hai."
        self.assertEqual(headline(speech, ""), "Protein Intake & Calorie Deficit")

    def test_title_and_focus_are_hints_only(self):
        speech = "We discuss emergency funds and credit cards."
        self.assertEqual(headline(speech, "Credit cards explained"), "Credit Cards")
        self.assertEqual(headline(speech, "Credit cards", "99 secrets of emergency funds"), "Emergency Funds")
        self.assertEqual(headline("We discuss a 2.5% interest rate.", "100% returns"), "2.5% Interest Rate")
        self.assertEqual(headline("We use the iPhone SDK.", ""), "iPhone SDK")

    def test_denials_never_become_positive_claims(self):
        for negation in ("did not", "didn't", "didn’t", "never"):
            speech = f"The pilot study {negation} prove weight loss."
            self.assertEqual(headline(speech, "Weight loss", "Prove weight loss"), "Pilot Study")
        self.assertEqual(headline("No evidence for that.", "Evidence"), "")
        self.assertEqual(headline("Zaroori nahi hai.", ""), "")

    def test_avoid_whole_lines_and_clickbait(self):
        for speech in ("", "Okay, yeah.", "Machine learning!", "You won't believe what happens next.",
                       "Watch till the end. @channel #trending https://example.org/123"):
            self.assertEqual(headline(speech, "Big claim", "Misleading claim"), "")

    def test_labels_fit_without_splitting_words(self):
        for speech in ("We use automated flight controls and satellite navigation systems.",
                       "We need clean air and an environmentally sustainable neighbourhood.",
                       "We discuss " + "x" * 64 + " and solar energy."):
            label = headline(speech, "")
            self.assertTrue(label)
            self.assertLessEqual(len(label), 48)
            self.assertLessEqual(len(label.split()), 6)
            self.assertFalse(set(label.lower().split()) - set(speech.lower().rstrip(".").split()) - {"&"})
