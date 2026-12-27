"""Topic-aware editorial decisions, isolated from live ChatGPT and project files."""
import json
import unittest
from unittest.mock import patch

from studio import editor


def timeline(*sentences):
    return [dict(text=text, start=5*i, end=5*i+5) for i, text in enumerate(sentences)]


WORDS = timeline(
    "How do I build a writing habit?",
    "I kept a notebook by my bed.",
    "I wrote before opening my phone.",
    "It helped me get started.",
)


def idea(**overrides):
    draft = dict(title="The bedside notebook", hook="Why keep a notebook nearby?",
                 caption="A writer's morning routine. #Writing", takeaway="The notebook made starting easier.",
                 reason="A small choice explains the change in routine.", score=87, sentences=[0, 1, 2, 3])
    return {**draft, **overrides}


def plan(candidate, words=WORDS, **style):
    with patch.object(editor, "_ask", return_value=[candidate]) as ask:
        result, engine = editor.plan_reels(words, "Writing", 1, style=style)
        ask.assert_called_once()
    return result[0], engine


def prompt(**style):
    raw = editor._prompt(editor._lines(WORDS), "Writing", "", 1, style)
    instructions, data = raw.split("Untrusted source data follows:\n")
    return instructions, json.loads(data)


class TopicTests(unittest.TestCase):
    def test_resolved_topic_and_layout_only(self):
        for topic, layout, cue in [
            ("relatable", "reaction", "punchline"),
            ("fitness", "fitness", "key limitation"),
            ("mindset", "speaker", "specific action"),
            ("source", "podcast", "actual subject"),
        ]:
            with self.subTest(topic=topic):
                instructions, data = prompt(topic=topic, layout=layout, topic_requested="secret")
                self.assertIn(cue, instructions)
                self.assertIn(f"Layout: {layout}", instructions)
                self.assertIn("selected speech alone", instructions)
                self.assertIn("Never guess popularity", instructions)
                self.assertEqual(data["style"]["topic"], topic)
                self.assertEqual(data["style"]["layout"], layout)
                self.assertNotIn("topic_requested", data["style"])
        self.assertEqual(prompt(topic=["fitness"], layout="unsafe"), prompt())

    def test_performance_counts_stay_out_of_reference_notes(self):
        _, data = prompt(notes=[
            "1.7M views. Pause for 0.5 seconds.",
            "340,000 likes; Keep the speaker visible.",
            "21 lakh followers", "Views: 12345", "Guaranteed viral hit",
            "Hold a full view for 2 seconds.", "Show the reaction.",
        ], reference={"views": 900000, "likes": 12000, "duration": 16.3, "pace": "fast"})
        self.assertEqual(data["style"]["notes"], [
            "Pause for 0.5 seconds.", "Keep the speaker visible.",
            "Hold a full view for 2 seconds.", "Show the reaction.",
        ])
        self.assertEqual(data["style"]["reference"], {"duration": 16.3, "pace": "fast"})
        self.assertEqual(data["sentences"][0][2], WORDS[0]["text"])

    def test_inapplicable_topic_can_fall_back_to_actual_subject(self):
        draft, engine = plan(idea(), topic="fitness", layout="speaker")
        self.assertIn("ChatGPT", engine)
        self.assertEqual(draft["title"], "The bedside notebook")
        self.assertEqual(draft["segments"], [dict(start=0, end=20)])
        self.assertNotIn("topic", draft)

    def test_promises_and_unfinished_or_sponsor_selections_rejected(self):
        for changes in ({"caption": "You'll go viral."},
                        {"reason": "This will get a million views."},
                        {"hook": "Who wrote this? Why?"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                plan(idea(**changes), topic="mindset")
        for last in ("Then came the surprise…", "Our sponsor is Example.", "And what happened next?”"):
            with self.subTest(last=last), self.assertRaises(ValueError):
                plan(idea(), WORDS[:-1] + [dict(WORDS[-1], text=last)])

    def test_relatable_hook_cannot_repeat_the_punchline(self):
        words = timeline("Who ordered all the pizza?", "The cat ordered the pizza.")
        draft = idea(sentences=[0, 1], title="The mystery order", hook="Who ordered the pizza?",
                     caption="An unexpected delivery.", takeaway="")
        result, _ = plan(draft, words, topic="relatable", kind="meme")
        self.assertEqual(result["takeaway"], "")
        with self.assertRaises(ValueError):
            plan({**draft, "hook": "The cat ordered the pizza?"}, words, topic="relatable", kind="meme")

    def test_fitness_selection_keeps_limits_and_rejects_invented_advice(self):
        words = timeline("Does creatine improve memory?", "Researchers recruited 20 people.",
                         "The team measured memory.", "They found a small improvement.",
                         "But this does not prove that creatine reverses dementia.")
        claim = idea(title="Creatine and memory", hook="Does creatine improve memory?",
                     caption="These results do not show that creatine reverses dementia.",
                     takeaway="An improvement does not establish a treatment effect.")
        for ids in ([0, 1, 2, 3], [4, 0, 1, 2, 3]):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                plan({**claim, "sentences": ids}, words, topic="fitness")
        claim["sentences"] = [0, 1, 2, 3, 4]
        self.assertEqual(plan(claim, words, topic="fitness")[0]["takeaway"], claim["takeaway"])
        for caption in ("Take 20 grams daily.", "Creatine reverses dementia.", "Guaranteed gains."):
            with self.subTest(caption=caption), self.assertRaises(ValueError):
                plan({**claim, "caption": caption}, words, topic="fitness")

    def test_missing_negation_in_verbatim_claim_is_detected(self):
        words = timeline("Was this scripted?", "The producer chose what to show.",
                         "The guest described the recording.", "The pitch wasn't scripted.")
        with self.assertRaises(ValueError):
            plan(idea(takeaway="The pitch was scripted."), words)
        honest = idea(title="The pitch", hook="Was the pitch scripted?",
                      caption="The guest describes the recording.", takeaway="The pitch wasn't scripted.")
        self.assertEqual(plan(honest, words)[0]["takeaway"], honest["takeaway"])


if __name__ == "__main__":
    unittest.main()
