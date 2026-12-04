"""Picture features: Openverse search, credit lines, and model-drawn TikZ diagrams."""

import io
import json
import unittest
from unittest.mock import patch

from deck_maker import diagram, image_search
from deck_maker.content import normalize_content, render_deck
from deck_maker.exceptions import AppError


def _response(data: dict):
    return io.BytesIO(json.dumps(data).encode())


def _commons_page(index, title, categories="", description=""):
    return {"index": index, "title": f"File:{title}", "imageinfo": [{
        "thumburl": f"https://x/{index}", "mime": "image/jpeg",
        "extmetadata": {"Categories": {"value": categories}, "ImageDescription": {"value": description}},
    }]}


class CommonsRankingTests(unittest.TestCase):
    def search(self, pages, query):
        data = {"query": {"pages": {str(p["index"]): p for p in pages}}}
        with patch.object(image_search.urllib.request, "urlopen", return_value=_response(data)):
            return [f.url for f in image_search.wikimedia_results(query)]

    def test_stamps_and_street_photos_lose_to_real_pictures(self):
        found = self.search([
            _commons_page(1, "Stamp of Albania - 1966 - Colnect 346925 - X ray machine.jpg",
                          "1966 stamps of Albania|Medical X-ray equipment"),
            _commons_page(2, "Mobile scanner - geograph.org.uk - 5542083.jpg",
                          "Images from Geograph Britain and Ireland|Medical X-ray equipment"),
            _commons_page(3, "Pohl Omniskop.jpg", "Medical X-ray machine"),
            _commons_page(4, "Medical X-ray machine in a clinic.jpg", "Radiology"),
        ], "medical x ray machine")
        self.assertEqual(found, ["https://x/4", "https://x/3", "https://x/2"])  # the stamp is dropped

    def test_featured_pictures_rank_higher(self):
        found = self.search([
            _commons_page(1, "Leaf.jpg", "Photosynthesis"),
            _commons_page(2, "Leaf2.jpg", "Photosynthesis|Featured pictures on Wikimedia Commons"),
        ], "photosynthesis")
        self.assertEqual(found, ["https://x/2", "https://x/1"])


class OpenverseTests(unittest.TestCase):
    def test_results_are_filtered_and_credited(self):
        items = {"results": [
            {"title": "Calvin cycle", "tags": [{"name": "photosynthesis"}], "thumbnail": "https://x/1",
             "creator": "A. Gathman", "license": "by-sa", "license_version": "2.0", "source": "flickr"},
            {"title": "Photosynthesis", "thumbnail": "https://x/2", "source": "wikimedia", "license": "by"},
            {"title": "Photosynthesis nude", "thumbnail": "https://x/3", "license": "by"},
            {"title": "Beach sunset", "thumbnail": "https://x/4", "license": "cc0"},
            {"title": "Photosynthesis in leaves", "thumbnail": "https://x/5", "license": "cc0", "creator": "B"},
        ]}
        with patch.object(image_search.urllib.request, "urlopen", return_value=_response(items)):
            found = image_search.openverse_results("photosynthesis")
        # The subject in the title ranks above a match through tags only.
        self.assertEqual([f.url for f in found], ["https://x/5", "https://x/1"])
        self.assertEqual(found[1].credit, "A. Gathman, CC BY-SA 2.0, Flickr")
        self.assertEqual(found[0].credit, "B, CC0")

    def test_network_errors_give_no_results(self):
        with patch.object(image_search.urllib.request, "urlopen", side_effect=TimeoutError):
            self.assertEqual(image_search.openverse_results("photosynthesis"), [])

    def test_only_png_and_jpeg_files_are_accepted(self):
        self.assertEqual(image_search._image_ext(b"\x89PNG\r\n\x1a\nrest"), "png")
        self.assertEqual(image_search._image_ext(b"\xff\xd8\xffrest"), "jpg")
        self.assertIsNone(image_search._image_ext(b"<svg"))


class CreditTests(unittest.TestCase):
    def deck(self, image):
        return normalize_content({"title": "T", "slides": [{"title": "S", "blocks": [{"type": "text", "text": "x"}], "image": image}]})

    def test_credit_is_kept_and_printed_under_the_picture(self):
        content = self.deck({"name": "img2", "query": "leaf", "credit": "A & B, CC BY 4.0"})
        self.assertEqual(content["slides"][0]["image"]["credit"], "A & B, CC BY 4.0")
        self.assertIn(r"{\fontsize{5}{6}\selectfont\color{gray} A \& B, CC BY 4.0\par}", render_deck(content))

    def test_no_credit_line_without_a_credit(self):
        content = self.deck({"name": "img2", "query": "leaf"})
        self.assertEqual(content["slides"][0]["image"]["credit"], "")
        self.assertNotIn(r"\selectfont\color{gray}", render_deck(content))


class TikzCheckTests(unittest.TestCase):
    good = (
        "\\begin{tikzpicture}[box/.style={draw, rounded corners}]\n"
        "\\node[box] (a) {Light\\\\ energy};\n\\node[box, right=of a] (b) {$C_6H_{12}O_6$};\n"
        "\\foreach \\x/\\y in {a/b} \\draw[-{Stealth}] (\\x) -- (\\y);\n\\end{tikzpicture}"
    )

    def test_drawing_commands_pass(self):
        diagram.check_tikz(self.good)

    def test_file_and_definition_commands_are_rejected(self):
        for bad in (r"\input{/etc/passwd}", r"\def\a{b}", r"\csname x\endcsname", r"\immediate\write18{ls}",
                    r"\draw plot file {data.txt};", r"\node {^^5cinput};", r"\node {\x};",
                    r"\begin{verbatim}x\end{verbatim}"):
            with self.subTest(bad=bad), self.assertRaises(diagram.DiagramError):
                diagram.check_tikz("\\begin{tikzpicture}" + bad + "\\end{tikzpicture}")

    def test_extract_drops_text_and_comments(self):
        code = diagram.extract_tikz("Here:\n```latex\n\\begin{tikzpicture}\n\\node {A}; % \\input{x}\n\\end{tikzpicture}\n```")
        self.assertEqual(code, "\\begin{tikzpicture}\n\\node {A};\n\\end{tikzpicture}")
        with self.assertRaises(diagram.DiagramError):
            diagram.extract_tikz("no diagram here")

    def test_retry_gets_the_error_then_gives_up(self):
        prompts = []

        def call(system, user, **kwargs):
            prompts.append(user)
            return "\\begin{tikzpicture}\\input{x}\\end{tikzpicture}"

        with self.assertRaises(AppError) as raised:
            diagram.generate_diagram("A cycle", "Slide title: Cycle", "Biology", call)
        self.assertEqual(len(prompts), 2)
        self.assertIn("\\input", prompts[1])
        self.assertIn("could not be drawn", raised.exception.message)

    def test_good_diagram_is_compiled_to_png(self):
        with patch.object(diagram, "_compile", return_value=b"%PDF-") as compile_, \
             patch.object(diagram, "pdf_to_png", return_value=b"png") as to_png:
            png, code = diagram.generate_diagram("Two boxes", "", "Deck", lambda s, u, **k: self.good)
        self.assertEqual((png, code), (b"png", self.good))
        compile_.assert_called_once()
        to_png.assert_called_once_with(b"%PDF-")

    def test_slide_summary_lists_the_slide_text(self):
        text = diagram.slide_summary({"title": "Steps", "blocks": [{"type": "bullets", "items": [{"text": "Mix **water**", "children": []}]}]})
        self.assertIn("Slide title: Steps", text)
        self.assertIn("water", text)


if __name__ == "__main__":
    unittest.main()


class GuardTests(unittest.TestCase):
    def test_off_topic_brief_is_detected(self):
        from deck_maker import rag
        from deck_maker.generator import off_topic
        index = rag.build_text_index("Photosynthesis turns light into chemical energy. The Calvin cycle fixes carbon. " * 20,
                                     embed_fn=lambda texts, kind: None)
        self.assertTrue(off_topic("The history of the Roman Empire", index))
        self.assertFalse(off_topic("Photosynthesis and the Calvin cycle", index))
        self.assertFalse(off_topic("Make slides from these notes", index))

    def test_unprintable_presenter_is_left_out(self):
        content = normalize_content({"title": "T", "titlePage": {"presenters": "Ana\n王小明\nBo"},
                                     "slides": [{"title": "S", "blocks": [{"type": "text", "text": "x"}]}]})
        self.assertIn(r"\author[Ana et al.]{Ana \\ Bo}", render_deck(content))
