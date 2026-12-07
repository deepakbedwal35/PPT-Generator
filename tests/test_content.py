import json
from pathlib import Path
import shutil
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

from deck_maker import content, generator
from deck_maker.compiler import compile_latex
from deck_maker.exceptions import AppError
from deck_maker.server import Handler, ThreadingHTTPServer, clear_missing_images, decode_source_text
from tests.test_generator import frames_for, is_planner

SAMPLE = Path(__file__).resolve().parent.parent / "frontend" / "public" / "sample-deck.json"


def deck(*slides, **extra):
    return {"title": "Deck", "slides": list(slides) or [{"title": "One", "blocks": [{"type": "text", "text": "x"}]}], **extra}


class NormalizeTests(unittest.TestCase):
    def test_full_shape_and_defaults(self):
        result = content.normalize_content(deck())
        self.assertEqual(result["subtitle"], "")
        self.assertEqual(set(result["titlePage"]), set(content.TITLE_FIELDS))
        self.assertEqual(result["slides"][0], {"title": "One", "blocks": [{"type": "text", "text": "x"}], "image": None, "source": ""})

    def test_rejects_unusable_input(self):
        for bad in (None, [], {"title": "x"}, {"title": "x", "slides": []}, {"title": "", "slides": [{}]},
                    {"title": "x", "slides": [{}] * 100}):
            with self.assertRaises(AppError):
                content.normalize_content(bad)

    def test_blocks_are_cleaned(self):
        slide = content.normalize_slide({"title": "  A\n title ", "blocks": [
            {"type": "bullets", "items": ["plain string", {"text": "", "children": []}, {"text": "t", "children": "nope"}]},
            {"type": "box", "style": "weird", "text": "body"},
            {"type": "table", "header": ["a"], "rows": [["1", "2", "3", "4", "5", "6", "7"], [], "bad"]},
            {"type": "equation", "latex": "$$x^2$$"},
            {"type": "script", "text": "x"},
            "not a block",
        ], "image": {"name": "../../etc/passwd", "query": "x"}})
        self.assertEqual(slide["title"], "A title")
        bullets, box, table, equation = slide["blocks"]
        self.assertEqual(bullets["items"], [{"text": "plain string", "children": []}, {"text": "t", "children": []}])
        self.assertEqual(box["style"], "definition")
        self.assertEqual(len(table["header"]), 5)
        self.assertEqual(table["rows"], [["1", "2", "3", "4", "5"]])
        self.assertEqual(equation["latex"], "x^2")
        self.assertIsNone(slide["image"])

    def test_limits(self):
        slide = content.normalize_slide({"title": "t" * 500, "blocks": [{"type": "text", "text": "x"}] * 20})
        self.assertEqual(len(slide["title"]), content.LIMITS["title"])
        self.assertEqual(len(slide["blocks"]), content.LIMITS["blocks"])

    def test_presenters_keep_lines(self):
        result = content.normalize_content(deck(titlePage={"presenters": " Ana  (1)\n\n B \n", "date": 5}))
        self.assertEqual(result["titlePage"]["presenters"], "Ana (1)\nB")
        self.assertEqual(result["titlePage"]["date"], "5")


class InlineTests(unittest.TestCase):
    def test_escaping_bold_and_math(self):
        self.assertEqual(content.inline("R&D 50% #1 a_b"), r"R\&D 50\% \#1 a\_b")
        self.assertEqual(content.inline("**Key** term"), r"\textbf{Key} term")
        self.assertEqual(content.inline("energy $E = mc^2$"), "energy $E = mc^2$")
        self.assertEqual(content.inline("costs \\$5"), r"costs \$5")
        self.assertEqual(content.inline("a lone $ sign"), r"a lone \$ sign")
        self.assertEqual(content.inline("**unclosed bold"), "**unclosed bold")

    def test_unsafe_or_broken_math_is_shown_as_text(self):
        for math in (r"$\input{/etc/passwd}$", r"$\write18{rm}$", r"$\frac{1}{2$", r"$\def\x{1}$", r"$\begin{document}$",
                     r"$^^5cinput{/etc/passwd}$", r"$\endinput$", r"$\immediate\write18{ls}$"):
            rendered = content.inline(math)
            # Escaped as visible text: starts with a literal \$ and contains no live math.
            self.assertTrue(rendered.startswith("\\$") and rendered.endswith("\\$"), (math, rendered))

    def test_math_allowlist(self):
        for math in (r"\SI{5}{N}", r"\degree", r"a & b", r"x^2^3", r"x_", r"\left(x", r"a \\ b", r"\bm{x}",
                     r"\begin{split}a\end{split}", r"\text{50%}"):
            self.assertIsNone(content.safe_math(math), math)
        for math in (r"\begin{pmatrix}1&2\\3&4\end{pmatrix}", r"f(x)=\begin{cases}1 & x>0\\0 & x\le 0\end{cases}",
                     r"\int_0^\infty e^{-x^2}\,dx=\frac{\sqrt{\pi}}{2}", r"\left(\frac{a}{b}\right)^2", r"x^{2}_{i}",
                     r"\nabla \cdot \mathbf{E} = \frac{\rho}{\varepsilon_0}", r"\mathbb{R}^n", r"50\%"):
            self.assertIsNotNone(content.safe_math(math), math)

    def test_unicode(self):
        self.assertEqual(content.inline("a → b ≤ c"), r"a $\rightarrow$ b $\leq$ c")
        self.assertEqual(content.inline("α and Ω"), r"$\alpha$ and $\Omega$")
        self.assertEqual(content.inline("H₂O x²"), "H$_{2}$O x²")
        self.assertEqual(content.inline("“q” – … €"), r"``q'' -- \ldots{} \texteuro{}")
        self.assertEqual(content.inline("café 漢字😀"), "café ")
        self.assertEqual(content.inline("$α → β$"), r"$\alpha \rightarrow \beta$")

    def test_math_text_groups_reject_live_math_but_allow_escaped_text(self):
        for formula in (r"\text{kg\,m^{2}}", r"\text{cache_size}", r"\textrm{m^2}",
                        r"\textbf{\alpha}", r"\text{outer \textit{x_2}}", "\\text{m\u00b2}"):
            with self.subTest(formula=formula):
                self.assertIsNone(content.safe_math(formula))
                rendered = content.inline(f"${formula}$")
                self.assertTrue(rendered.startswith(r"\$") and rendered.endswith(r"\$"))
        for formula in (r"\text{kg\,m}^{2}", r"K_{\text{rot}}", r"\text{cache\_size}",
                        r"\text{50\%}", r"\text{outer \textbf{label}}", r"\text{rad/s}^{2}"):
            with self.subTest(formula=formula):
                self.assertEqual(content.safe_math(formula), formula)


class RenderTests(unittest.TestCase):
    def test_render_blocks(self):
        slide = content.normalize_slide({"title": "T", "blocks": [
            {"type": "numbered", "items": [{"text": "one", "children": ["sub"]}]},
            {"type": "box", "style": "alert", "text": "careful"},
            {"type": "table", "header": ["A", "B"], "rows": [["1", "2"]]},
            {"type": "equation", "latex": "x^2"},
        ], "source": "pp. 3–5"})
        frame = content.render_slide(slide)
        for part in (r"\begin{enumerate}", r"\item one", r"    \item sub", r"\begin{alertblock}{Key point}",
                     r"p{0.450\textwidth}p{0.450\textwidth}", r"\textbf{A} & \textbf{B} \\", r"1 & 2 \\",
                     r"\[ x^2 \]", "Source: pp. 3--5", r"\begin{frame}[t,shrink=1]{T}"):
            self.assertIn(part, frame)

    def test_image_slide_uses_two_columns_with_hint(self):
        slide = content.normalize_slide({"title": "T", "blocks": [{"type": "text", "text": "x"}],
                                         "image": {"name": "img4", "query": "wind turbine; farm"}})
        frame = content.render_slide(slide)
        self.assertIn(r"\column{0.6\textwidth}", frame)
        self.assertIn("% image: wind turbine farm", frame)
        self.assertIn("keepaspectratio]{img4}", frame)

    def test_title_page(self):
        latex = content.render_deck(content.normalize_content(deck(
            title="Big Topic: Details", subtitle="Sub",
            titlePage={"presenters": "Ana (21CS1)\nBo", "course": "CS101", "guide": "Dr. X",
                       "department": "CSE", "institution": "Uni", "date": "1 May", "basedOn": "a_b.pdf"})))
        self.assertIn(r"\title[Big Topic]{Big Topic: Details}", latex)
        self.assertIn(r"\author[Ana (21CS1) et al.]{Ana (21CS1) \\ Bo}", latex)
        self.assertIn(r"\institute[]{CS101 \\ Guide: Dr. X \\ CSE, Uni \\ Based on: a\_b.pdf}", latex)
        self.assertIn(r"\date{1 May}", latex)

    @unittest.skipUnless(shutil.which("pdflatex"), "pdflatex not installed")
    def test_example_and_hostile_decks_compile(self):
        sample = json.loads(SAMPLE.read_text())
        hostile = deck({"title": "Math $E=mc^2$ and **bold**", "blocks": [
            {"type": "bullets", "items": [{"text": r"unsafe $\input{/etc/passwd}$", "children": [r"broken $\frac{1}{2$"]}]},
            {"type": "equation", "latex": r"\int_0^\infty e^{-x}\,dx = 1"},
            {"type": "equation", "latex": r"\end{frame}"},
            {"type": "box", "style": "example", "text": "H₂O → x² θ “q” € ₹ ✓ 漢字"},
            {"type": "table", "header": ["A & B"], "rows": [["%", "#", "_"]]},
        ], "image": {"name": "img2", "query": "q"}, "source": "pp. 1–2"},
            title="R&D 100% $5 #1 ~ ^ {x}", titlePage={"presenters": "O'Neil_1\nZoë"})
        for name, data in (("example", sample), ("hostile", hostile)):
            with self.subTest(name):
                pdf = compile_latex(content.render_deck(content.normalize_content(data)))
                self.assertTrue(pdf.startswith(b"%PDF"))

    @unittest.skipUnless(shutil.which("pdflatex"), "pdflatex not installed")
    def test_flywheel_math_text_regression_compiles(self):
        data = deck({"title": "Dynamic Example: Flywheel Acceleration", "blocks": [
            {"type": "bullets", "items": [
                {"text": r"Original: $I=\tfrac12 mr^{2}=4\,\text{kg\,m^{2}}$"},
                {"text": r"Corrected: $I=\tfrac12 mr^{2}=4\,\text{kg\,m}^{2}$"},
                {"text": r"Acceleration: $\alpha=50\,\text{rad/s}^{2}$"},
            ]},
            {"type": "equation", "latex": r"I=4\,\text{kg\,m^{2}}"},
            {"type": "equation", "latex": r"\text{cache_size}"},
        ]})
        pdf = compile_latex(content.render_deck(content.normalize_content(data)))
        self.assertTrue(pdf.startswith(b"%PDF"))


class PastedTextTests(unittest.TestCase):
    def test_deck_from_pasted_text(self):
        text = "\n\n".join(f"Section {i}. The Calvin cycle fixes carbon dioxide in the stroma using ATP. " * 3 for i in range(40))
        calls = []

        def fake(system, user, **kwargs):
            calls.append((system, user))
            if is_planner(system):
                return json.dumps({"title": "Calvin", "subtitle": "", "audience": "", "objective": "", "refined_brief": "",
                                   "covered": True, "slides": [
                                       {"title": f"T{i}", "layout": "concept", "key_points": ["calvin cycle"], "sources": ["t_c0", "p3_c0"]}
                                       for i in range(3)]})
            return frames_for(user)

        with patch("deck_maker.rag.embed_texts", return_value=None), \
                patch.object(generator, "call_gemini", side_effect=lambda s, u, **k: fake(s, u, **k)):
            result = generator.generate_deck("Calvin cycle", 4, source_text=text)
        self.assertIn("SOURCE DOCUMENT MODE", calls[0][0])
        self.assertIn("[chunk: t_c0] (pasted text)", calls[0][1])
        self.assertIn("(pasted text)", calls[1][1])
        self.assertEqual(result.content["titlePage"]["basedOn"], "pasted text")
        self.assertNotIn("Source:", result.latex)  # pasted text has no page numbers to cite
        self.assertEqual(generator.count_frames(result.latex), 5)  # plus the References slide

    def test_decode_source_text(self):
        self.assertIsNone(decode_source_text({}))
        self.assertIsNone(decode_source_text({"sourceText": "   "}))
        self.assertEqual(decode_source_text({"sourceText": "notes"}), "notes")
        with self.assertRaises(AppError):
            decode_source_text({"sourceText": 5})
        with self.assertRaises(AppError):
            decode_source_text({"sourceText": "x" * 1_000_001})

    def test_clear_missing_images(self):
        data = content.normalize_content(deck(
            {"title": "A", "blocks": [{"type": "text", "text": "x"}], "image": {"name": "img2", "query": "q"}},
            {"title": "B", "blocks": [{"type": "text", "text": "x"}], "image": {"name": "img3", "query": "q"}}))
        self.assertTrue(clear_missing_images(data, {"img2.jpg": b"x"}))
        self.assertEqual([s["image"] and s["image"]["name"] for s in data["slides"]], ["img2", None])
        self.assertFalse(clear_missing_images(data, {"img2.jpg": b"x"}))


class RenderEndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/api/render"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def post(self, body):
        request = urllib.request.Request(self.url, data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(request) as response:
            return json.load(response)

    def test_render_returns_latex_and_clean_content(self):
        result = self.post({"content": json.loads(SAMPLE.read_text())})
        self.assertIn(r"\begin{document}", result["latex"])
        self.assertEqual(generator.count_frames(result["latex"]), 6)
        self.assertEqual(result["content"]["title"], "Photosynthesis: From Light to Sugar")

    def test_render_rejects_bad_content(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.post({"content": {"title": "x", "slides": []}})
        self.assertEqual(ctx.exception.code, 400)


if __name__ == "__main__":
    unittest.main()
