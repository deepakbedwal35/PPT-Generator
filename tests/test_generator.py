import json
import os
import unittest
from unittest.mock import patch

from deck_maker import generator
from deck_maker.exceptions import AppError


def make_plan(count, image=""):
    slides = [
        {"title": f"Topic {i}", "layout": "concept", "key_points": [f"Point {i}a", f"Point {i}b"],
         "detail": "", "image": image}
        for i in range(count)
    ]
    slides[-1]["title"] = "Key Takeaways"
    return json.dumps({"title": "Deck & Things", "subtitle": "Scope 100%", "audience": "Students",
                       "objective": "Learn", "refined_brief": "Brief", "slides": slides})


def frames_for(user):
    """Answer a writer call with one frame per 'FRAME N:' spec in the prompt."""
    numbers = [line.split(":")[0].split()[1] for line in user.splitlines() if line.startswith("FRAME ")]
    return "\n".join(rf"\begin{{frame}}[t]{{Slide {n}}}\begin{{itemize}}\item \textbf{{Key}} fact {n}\end{{itemize}}\end{{frame}}"
                     for n in numbers)


class FakeGemini:
    def __init__(self, plan_responses):
        self.plan_responses = list(plan_responses)
        self.calls = []

    def __call__(self, system, user, **kwargs):
        self.calls.append((system, user, kwargs))
        if kwargs.get("json_output"):
            return self.plan_responses.pop(0)
        return frames_for(user)


class GeneratorTests(unittest.TestCase):
    def test_count_frames(self):
        tex = r"""
        \documentclass{beamer}
        \begin{document}
        % \begin{frame}{Commented}
        \begin{frame}{First}Content\end{frame}
        \begin{frame}{Second}Content\end{frame}
        \end{document}
        """
        self.assertEqual(generator.count_frames(tex), 2)

    def test_input_validation(self):
        for bad_brief in ("", "   ", None, 123, "a" * 4001):
            with self.assertRaises(AppError):
                generator.validate_request(bad_brief, 5)
        for bad_count in (2, 101, 0, "5", None, True):
            with self.assertRaises(AppError):
                generator.validate_request("Valid brief", bad_count)
        self.assertEqual(generator.validate_request("  topic ", 100), "topic")

    def test_missing_api_key(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            with self.assertRaisesRegex(AppError, "Set GEMINI_API_KEY"):
                generator.generate_latex("Valid brief", 4)

    def run_generate(self, fake, count, include_images=False):
        with patch.object(generator, "call_gemini", side_effect=lambda s, u, **k: fake(
                s, u, **{key: v for key, v in k.items() if key not in ("urlopen_fn", "sleep_fn")})):
            return generator.generate_latex("Machine learning", count, include_images=include_images)

    def test_large_deck_is_planned_and_written_in_batches(self):
        fake = FakeGemini([make_plan(39)])
        latex = self.run_generate(fake, 40)
        self.assertEqual(generator.count_frames(latex), 40)
        self.assertIn(r"\titlepage", latex)
        self.assertIn(r"\title[Deck \& Things]{Deck \& Things}", latex)
        self.assertIn(r"\subtitle{Scope 100\%}", latex)
        writer_calls = [c for c in fake.calls if not c[2].get("json_output")]
        self.assertEqual(len(writer_calls), 8)  # 39 content slides / 5 per batch
        # Frames come back in outline order.
        positions = [latex.index(f"{{Slide {n}}}") for n in range(2, 41)]
        self.assertEqual(positions, sorted(positions))

    def test_plan_too_short_is_retried(self):
        fake = FakeGemini([make_plan(3), make_plan(5)])
        latex = self.run_generate(fake, 6)
        self.assertEqual(generator.count_frames(latex), 6)
        self.assertIn("MUST have exactly 5", fake.calls[1][1])

    def test_plan_too_long_keeps_summary(self):
        fake = FakeGemini([make_plan(8)])
        latex = self.run_generate(fake, 5)
        self.assertEqual(generator.count_frames(latex), 5)
        writer_prompt = [c for c in fake.calls if not c[2].get("json_output")][0][1]
        self.assertIn("FRAME 5: Key Takeaways", writer_prompt)

    def test_plan_still_short_fails(self):
        fake = FakeGemini([make_plan(2), make_plan(2)])
        with self.assertRaisesRegex(AppError, "planned 2 slides instead of 4"):
            self.run_generate(fake, 5)

    def test_images_requested_per_frame(self):
        fake = FakeGemini([make_plan(3, image="neural network diagram")])
        self.run_generate(fake, 4, include_images=True)
        writer_system, writer_prompt, _ = [c for c in fake.calls if not c[2].get("json_output")][0]
        self.assertIn("includegraphics", writer_system)
        self.assertIn("(use img2)", writer_prompt)

    def test_fit_frame(self):
        short = r"\begin{frame}[t]{Short}\begin{itemize}\item One point\end{itemize}\end{frame}"
        self.assertEqual(generator.fit_frame(short),
                         r"\begin{frame}[t,shrink=1]{Short}\begin{itemize}\item One point\end{itemize}\end{frame}")
        dense = r"\begin{frame}{Dense}" + r"\item word word word word word word word word word word " * 14 + r"\end{frame}"
        self.assertIn(r"\begin{frame}[shrink=1]{Dense}" + "\n  \\small", generator.fit_frame(dense))
        columns = (r"\begin{frame}[t]{Cols}\small\begin{columns}[T]\column{0.6\textwidth}"
                   + "word " * 80 + r"\column{0.36\textwidth}\includegraphics{img2}\end{columns}\end{frame}")
        fitted = generator.fit_frame(columns)
        # The size moves inside every column, because Beamer resets it there.
        self.assertEqual(fitted.count(r"\small"), 2)
        self.assertIn("\\column{0.6\\textwidth}\n  \\small", fitted)

    def test_short_title(self):
        self.assertEqual(generator._short_title("Global Energy: Technologies and Policy"), "Global Energy")
        self.assertEqual(generator._short_title("One two three four five six seven"), "One two three four five")

    def test_extract_frames_and_escape(self):
        text = "```latex\nnoise \\begin{frame}{A}x\\end{frame}\n\\begin{frame}{B}y\\end{frame}\n```"
        self.assertEqual(len(generator.extract_frames(text)), 2)
        self.assertEqual(generator.latex_escape("R&D 50% $5 a_b"), r"R\&D 50\% \$5 a\_b")


if __name__ == "__main__":
    unittest.main()
