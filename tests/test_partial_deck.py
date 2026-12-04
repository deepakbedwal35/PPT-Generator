import json
import re
import os
import tempfile
import unittest
from unittest.mock import patch

from deck_maker import generator
from deck_maker.exceptions import RateLimitError
from deck_maker.trace import Trace

PLAN = {
    "title": "Photosynthesis", "subtitle": "How plants make food", "audience": "students",
    "objective": "understand it", "refined_brief": "A deck.",
    "slides": [{"title": "Agenda", "layout": "agenda", "key_points": ["a"]}]
    + [{"title": f"Topic {n}", "layout": "concept", "key_points": [f"point {n}"]} for n in range(3, 11)]
    + [{"title": "Key Takeaways", "layout": "summary", "key_points": ["k"]}],
}


def fake_llm(limit_from_frame):
    """Plans 11 slides; writing batches starting at or after `limit_from_frame` hit the rate limit."""

    def call(system, user, **kwargs):
        if '"refined_brief"' in system:
            return json.dumps(PLAN)
        frames = [int(n) for n in re.findall(r"^FRAME (\d+):", user, flags=re.M)]
        if frames[0] >= limit_from_frame:
            raise RateLimitError(429, "Every AI model is rate limited or unavailable right now.")
        return json.dumps({"slides": [
            {"frame": n, "title": f"Slide {n}", "blocks": [{"type": "bullets", "items": [
                {"text": f"**Fact {n}** first sentence. Second sentence."}, {"text": "more"}]}]}
            for n in frames
        ]})

    return call


class PartialDeckTests(unittest.TestCase):
    def generate(self, limit_from_frame, trace=None):
        with patch.object(generator, "call_gemini", side_effect=lambda s, u, **k: fake_llm(limit_from_frame)(s, u, **{
                key: v for key, v in k.items() if key not in ("urlopen_fn", "sleep_fn")})):
            return generator.generate_deck("Photosynthesis", 11, trace=trace)

    def test_full_deck_when_no_limit(self):
        deck = self.generate(99)
        self.assertFalse(deck.partial)
        self.assertEqual(generator.count_frames(deck.latex), 11)

    def test_rate_limit_keeps_written_slides_and_adds_takeaways(self):
        trace = Trace(topic="Photosynthesis")
        deck = self.generate(7, trace)
        self.assertTrue(deck.partial)
        self.assertIn("rate limit", deck.warning)
        titles = [s["title"] for s in deck.content["slides"]]
        # Frames 2-6 were written, 7-11 were not; a takeaways slide closes the deck.
        self.assertEqual(titles, ["Slide 2", "Slide 3", "Slide 4", "Slide 5", "Slide 6", "Key Takeaways"])
        self.assertEqual(generator.count_frames(deck.latex), 7)
        takeaways = deck.content["slides"][-1]["blocks"][0]["items"]
        self.assertEqual(takeaways[0]["text"], "**Fact 3** first sentence.")  # agenda is not a takeaway
        agenda = [item["text"] for item in deck.content["slides"][0]["blocks"][0]["items"]]
        self.assertEqual(agenda, ["Slide 3", "Slide 4", "Slide 5", "Slide 6", "Key Takeaways"])
        log = trace.render()
        self.assertIn("partial", log)
        self.assertIn("Writing stopped early", log)
        self.assertIn("### LLM call: Writing slides 7-11", log)

    def test_nothing_written_raises(self):
        with self.assertRaises(RateLimitError):
            self.generate(2)

    def test_trace_file_saved(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"TRACE_DIR": folder}):
            self.generate(99)
            files = os.listdir(folder)
            self.assertEqual(len(files), 1)
            text = open(os.path.join(folder, files[0]), encoding="utf-8").read()
            for heading in ("## 1. Request", "## 3. Planning", "### Plan (parsed and checked)",
                            "## 4. Writing", "## 7. Final deck", "**What the model returned:**"):
                self.assertIn(heading, text)


if __name__ == "__main__":
    unittest.main()
