import base64
import json
import os
import shutil
import unittest
from unittest.mock import patch

from deck_maker import generator, rag
from deck_maker.exceptions import AppError
from deck_maker.rag.bm25 import BM25, tokenise
from deck_maker.rag.chunker import Chunk, chunk_pages, split_text
from deck_maker.rag.extract import clean_page_text, extract_pages, split_pages
from deck_maker.rag.retriever import DocumentIndex
from deck_maker.server import decode_source_pdf
from tests.test_generator import frames_for, is_planner

PAGES = [
    (1, "Photosynthesis converts light energy into chemical energy stored in glucose inside chloroplasts."),
    (2, "The light-dependent reactions occur in the thylakoid membranes and produce ATP and NADPH."),
    (3, "The Calvin cycle fixes carbon dioxide in the stroma using ATP and NADPH from the light reactions."),
    (4, "Cellular respiration in mitochondria releases energy from glucose, producing carbon dioxide and water."),
]


def make_pdf(pages: list[str]) -> bytes:
    """Build a minimal valid text PDF with one line of Helvetica text per page."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text in pages:
        stream = f"BT /F1 11 Tf 40 700 Td ({text}) Tj ET".encode()
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream.decode()}\nendstream")
        content = len(objects)
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {content} 0 R "
            "/Resources << /Font << /F1 3 0 R >> >> >>"
        )
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def keyword_embed(texts, task):
    """Deterministic fake embeddings: one dimension per keyword."""
    keywords = ["light", "calvin", "carbon", "mitochondria", "glucose"]
    vectors = []
    for text in texts:
        lower = text.lower()
        vector = [float(lower.count(k)) for k in keywords] + [0.01]
        norm = sum(v * v for v in vector) ** 0.5
        vectors.append([v / norm for v in vector])
    return vectors


def make_index(embed=keyword_embed):
    chunks = chunk_pages(PAGES)
    vectors = embed([c.text for c in chunks], "RETRIEVAL_DOCUMENT") if embed else None
    return DocumentIndex(chunks, vectors, embed_fn=embed)


class ExtractTests(unittest.TestCase):
    def test_clean_and_split_pages(self):
        self.assertEqual(clean_page_text("infor-\nmation   is\n\n\n\nhere "), "information is\n\nhere")
        self.assertEqual(split_pages("one\fTwo\f \f"), [(1, "one"), (2, "Two")])

    def test_rejects_non_pdf(self):
        with self.assertRaises(AppError):
            extract_pages(b"not a pdf")

    @unittest.skipUnless(shutil.which("pdftotext"), "Poppler pdftotext not installed")
    def test_extracts_text_per_page(self):
        pdf = make_pdf([text for _, text in PAGES] * 2)
        pages = extract_pages(pdf)
        self.assertEqual([n for n, _ in pages], list(range(1, 9)))
        self.assertIn("Calvin cycle", pages[2][1])

    @unittest.skipUnless(shutil.which("pdftotext"), "Poppler pdftotext not installed")
    def test_rejects_textless_pdf(self):
        with self.assertRaises(AppError) as ctx:
            extract_pages(make_pdf(["x"]))
        self.assertEqual(ctx.exception.status, 422)


class ChunkerTests(unittest.TestCase):
    def test_chunks_respect_size_and_overlap(self):
        text = " ".join(f"Sentence number {i} explains a detail." for i in range(200))
        chunks = split_text(text, size=300, overlap=60)
        self.assertGreater(len(chunks), 5)
        self.assertTrue(all(len(c) <= 300 for c in chunks))
        self.assertTrue(chunks[0][-20:].split()[-1] in chunks[1][:80])  # overlap carries words forward

    def test_page_aware_ids(self):
        long_page = "Paragraph text here. " * 150
        chunks = chunk_pages([(3, long_page), (4, "short"), (5, "A real sentence that is long enough to keep.")])
        self.assertTrue(all(c.page == 3 for c in chunks[:-1]))
        self.assertEqual(chunks[0].chunk_id, "p3_c0")
        self.assertEqual(chunks[1].chunk_id, "p3_c1")
        self.assertEqual(chunks[-1].chunk_id, "p5_c0")  # the 'short' fragment is dropped


class BM25Tests(unittest.TestCase):
    def test_ranks_relevant_document_first(self):
        bm25 = BM25([text for _, text in PAGES])
        scores = bm25.scores("Where does the Calvin cycle happen?")
        self.assertEqual(max(range(4), key=scores.__getitem__), 2)
        self.assertEqual(bm25.scores("quantum chromodynamics"), [0.0] * 4)
        self.assertNotIn("the", tokenise("The cycle"))


class RetrieverTests(unittest.TestCase):
    def test_hybrid_search(self):
        index = make_index()
        self.assertEqual(index.search("calvin cycle stroma", k=1)[0].page, 3)
        self.assertEqual(index.page_count, 4)

    def test_bm25_only_when_embeddings_unavailable(self):
        index = make_index(embed=lambda texts, task: None)
        self.assertIsNone(index.vectors)
        self.assertEqual(index.search("mitochondria respiration", k=1)[0].page, 4)
        self.assertEqual(index.search("zebra", k=3), [])

    def test_gather_is_diverse_and_in_document_order(self):
        index = make_index()
        chunks = index.gather(["calvin cycle", "mitochondria"], limit=3, per_query=3)
        pages = [c.page for c in chunks]
        self.assertEqual(pages, sorted(pages))
        self.assertIn(3, pages)
        self.assertIn(4, pages)

    def test_build_index_caches_by_content(self):
        pdf = b"%PDF-fake"
        with patch("deck_maker.rag.extract_pages", return_value=PAGES) as extract, \
                patch("deck_maker.rag.embed_texts", side_effect=keyword_embed):
            first = rag.build_index(pdf)
            second = rag.build_index(pdf)
        self.assertIs(first, second)
        extract.assert_called_once()
        rag._cache.clear()


class GroundingTests(unittest.TestCase):
    def test_page_label(self):
        self.assertEqual(rag.page_label([3, 4, 5, 9, 4]), "pp. 3–5, 9")
        self.assertEqual(rag.page_label([7]), "p. 7")
        self.assertEqual(rag.page_label([]), "")

    def test_verify_citations_drops_invented_ids(self):
        self.assertEqual(rag.verify_citations(["p1_c0", "p9_c9", "chunk: p2_c0", "p1_c0"], ["p1_c0", "p2_c0"]),
                         ["p1_c0", "p2_c0"])
        self.assertEqual(rag.verify_citations("p1_c0", ["p1_c0"]), [])

    def test_format_context(self):
        text = rag.format_context([Chunk("p2_c0", 2, "Hello")])
        self.assertEqual(text, '[chunk: p2_c0] (page 2)\n"Hello"')


def grounded_plan(count, covered=True):
    slides = [
        {"title": f"Topic {i}", "layout": "concept", "key_points": ["calvin cycle carbon"], "detail": "",
         "image": "", "sources": ["p3_c0", "p99_c1"]}
        for i in range(count)
    ]
    slides[-1].update(title="Key Takeaways", layout="summary")
    return json.dumps({"title": "Photosynthesis", "subtitle": "", "audience": "", "objective": "",
                       "refined_brief": "", "covered": covered, "slides": slides})


class GroundedGenerationTests(unittest.TestCase):
    def run_generation(self, plan, count=4):
        calls = []

        def fake(system, user, **kwargs):
            calls.append((system, user, kwargs))
            return plan if is_planner(system) else frames_for(user)

        with patch.object(generator, "call_gemini", side_effect=lambda s, u, **k: fake(s, u, **k)):
            latex = generator.generate_latex("Photosynthesis", count, index=make_index(), source_name="bio_notes.pdf")
        return latex, calls

    def test_deck_is_grounded_and_cites_pages(self):
        latex, calls = self.run_generation(grounded_plan(3))
        plan_system, plan_user, _ = calls[0]
        self.assertIn("SOURCE DOCUMENT MODE", plan_system)
        self.assertIn("[chunk: p3_c0] (page 3)", plan_user)
        writer_system, writer_user, _ = calls[1]
        self.assertIn("SOURCE DOCUMENT MODE", writer_system)
        self.assertIn("SOURCE EXCERPTS", writer_user)
        self.assertIn("Calvin cycle", writer_user)
        self.assertEqual(latex.count("Source: p. 3"), 2)  # content slides; the summary has no footer
        self.assertIn(r"\institute[]{Based on: bio\_notes.pdf}", latex)
        self.assertEqual(generator.count_frames(latex), 5)  # plus the References slide
        self.assertIn("{References}", latex)
        self.assertIn("bio\\_notes.pdf", latex.split("{References}")[1])

    def test_topic_not_in_document(self):
        with self.assertRaises(AppError) as ctx:
            self.run_generation(grounded_plan(3, covered=False))
        self.assertEqual(ctx.exception.status, 422)
        self.assertEqual(ctx.exception.code, "off_topic")

    def test_off_topic_allowed_uses_general_knowledge(self):
        calls = []

        def fake(system, user, **kwargs):
            calls.append(system)
            if not is_planner(system):
                return frames_for(user)
            grounded = "SOURCE DOCUMENT MODE" in system
            plan = json.loads(grounded_plan(3, covered=not grounded))
            plan["references"] = ["Campbell, Biology (Pearson)"]
            return json.dumps(plan)

        with patch.object(generator, "call_gemini", side_effect=lambda s, u, **k: fake(s, u, **k)):
            deck = generator.generate_deck("Photosynthesis", 4, index=make_index(), source_name="bio_notes.pdf",
                                           allow_off_topic=True)
        planners = [system for system in calls if is_planner(system)]
        self.assertEqual(len(planners), 2)  # the grounded plan said "not covered", then a general one
        self.assertNotIn("SOURCE DOCUMENT MODE", planners[1])
        self.assertIn("general knowledge", deck.warning)
        self.assertEqual(deck.content["titlePage"]["basedOn"], "")
        self.assertEqual(deck.content["slides"][-1]["title"], "References")
        self.assertNotIn("bio\\_notes", deck.latex)

    def test_no_matching_passages(self):
        index = make_index(embed=lambda texts, task: None)
        index.chunks = index.chunks * 30  # force retrieval instead of whole-document context
        with patch.object(generator, "call_gemini") as gemini:
            with self.assertRaises(AppError) as ctx:
                generator.generate_latex("Zebra migration", 4, index=index)
        gemini.assert_not_called()
        self.assertEqual(ctx.exception.status, 422)
        self.assertEqual(ctx.exception.code, "off_topic")

    def test_invented_sources_are_dropped(self):
        context = make_index().chunks
        plan = generator.plan_deck("x", 3, lambda *a, **k: grounded_plan(3), context)
        self.assertEqual(plan["slides"][0]["sources"], ["p3_c0"])

    def test_ungrounded_plan_has_no_sources(self):
        plan = generator.plan_deck("x", 3, lambda *a, **k: grounded_plan(3))
        self.assertEqual(plan["slides"][0]["sources"], [])

    def test_footer_insertion(self):
        frame = r"\begin{frame}{A}Body\end{frame}"
        self.assertEqual(generator.add_source_footer(frame, ""), frame)
        result = generator.add_source_footer(frame, "pp. 3–5")
        self.assertTrue(result.endswith(r"Source: pp. 3--5}" + "\n" + r"\end{frame}"))


class ServerSourceTests(unittest.TestCase):
    def test_decode_source_pdf(self):
        self.assertEqual(decode_source_pdf({}), (None, ""))
        data, name = decode_source_pdf({"sourcePdf": base64.b64encode(b"%PDF-1.4").decode(), "sourceName": " a.pdf "})
        self.assertEqual((data, name), (b"%PDF-1.4", "a.pdf"))
        for bad in ({"sourcePdf": 5}, {"sourcePdf": "***"}):
            with self.assertRaises(AppError):
                decode_source_pdf(bad)


if __name__ == "__main__":
    unittest.main()


# --------------------------------------------------------------------------- figures

from deck_maker.image_search import fetch_slide_images  # noqa: E402
from deck_maker.rag import figures as figs  # noqa: E402


def make_image_pdf(pages):
    """PDF whose pages each have text and draw named images; the same name reuses one image object.

    `pages` is a list of (text, [(name, width, height), ...])."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    image_ids = {}
    for _, images in pages:
        for name, w, h in images:
            if name not in image_ids:
                import zlib
                data = zlib.compress(b"\x40\x90\x50" * (w * h))
                objects.append((f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceRGB "
                                f"/BitsPerComponent 8 /Filter /FlateDecode /Length {len(data)} >>", data))
                image_ids[name] = len(objects)
    kids = []
    for text, images in pages:
        lines = [f"BT /F1 11 Tf 40 {760 - 14 * i} Td ({line}) Tj ET" for i, line in enumerate(text.split("\n"))]
        lines += [f"q 100 0 0 100 40 {500 - 120 * i} cm /{name} Do Q" for i, (name, _, _) in enumerate(images)]
        stream = "\n".join(lines).encode()
        objects.append((f"<< /Length {len(stream)} >>", stream))
        content = len(objects)
        xobjects = " ".join(f"/{name} {image_ids[name]} 0 R" for name, _, _ in images)
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {content} 0 R "
                       f"/Resources << /Font << /F1 3 0 R >> /XObject << {xobjects} >> >> >>")
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        if isinstance(body, tuple):
            out += f"{number} 0 obj\n{body[0]}\nstream\n".encode() + body[1] + b"\nendstream\nendobj\n"
        else:
            out += f"{number} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


LIST_OUTPUT = """\
page   num  type   width height color comp bpc  enc interp  object ID x-ppi y-ppi size ratio
--------------------------------------------------------------------------------------------
   1     0 image     300   300  rgb     3   8  image  no         1  0   381   381 1002B 0.4%
   1     1 image      40    40  rgb     3   8  image  no         2  0   203   203   45B 0.9%
   2     2 image     300   300  rgb     3   8  image  no         1  0   381   381 1002B 0.4%
   2     3 image     400   300  rgb     3   8  image  no         9  0   127   127 1008B 0.3%
   2     4 smask     400   300  gray    1   8  image  no        10  0   127   127 1008B 0.3%
   3     5 image     300   300  rgb     3   8  image  no         1  0   381   381 1002B 0.4%
   3     6 image    2000   100  rgb     3   8  image  no        11  0   127   127 1008B 0.3%
"""


class FigureTests(unittest.TestCase):
    def test_parse_and_select(self):
        entries = figs.parse_list(LIST_OUTPUT)
        self.assertEqual(len(entries), 7)
        chosen = figs.select_figures(entries)
        # logo on 3 pages, tiny icon, soft mask and 20:1 banner are all skipped
        self.assertEqual([(e.page, e.num) for e in chosen], [(2, 3)])

    def test_captions(self):
        found = figs.captions_by_page([(4, "Text\nFigure 2.1: Cell wall layers\nmore\nFig. 3 - Membrane"), (5, "none")])
        self.assertEqual(found, {4: ["Figure 2.1: Cell wall layers", "Fig. 3 - Membrane"]})

    @unittest.skipUnless(shutil.which("pdfimages") and shutil.which("pdftotext"), "Poppler not installed")
    def test_extracts_real_figures(self):
        logo = ("Logo", 300, 300)
        pdf = make_image_pdf([
            ("Chloroplasts hold thylakoid membranes where light reactions run, said page one.", [logo, ("Icon", 40, 40)]),
            ("The Calvin cycle runs in the stroma of the chloroplast.\nFigure 1: Structure of a chloroplast",
             [logo, ("Chloro", 400, 300)]),
            ("Summary page text about photosynthesis and how it works overall.", [logo, ("Calvin", 350, 250)]),
        ])
        index = make_index()
        index.pdf, index.pages = pdf, extract_pages(pdf)
        found = index.figures()
        self.assertEqual([(f.figure_id, f.page, f.width) for f in found], [("fig1", 2, 400), ("fig2", 3, 350)])
        self.assertEqual(found[0].caption, "Figure 1: Structure of a chloroplast")
        self.assertEqual(found[1].caption, "")
        self.assertTrue(found[0].data.startswith(b"\x89PNG"))
        self.assertIs(index.figures(), found)  # extracted once

    def test_no_pdf_means_no_figures(self):
        self.assertEqual(make_index().figures(), [])


def figure_plan(count):
    plan = json.loads(grounded_plan(count))
    plan["slides"][0]["figure"] = "fig1"
    plan["slides"][1]["figure"] = "fig1"  # reused: dropped
    plan["slides"][2]["figure"] = "fig77"  # invented: dropped
    return json.dumps(plan)


class FigureDeckTests(unittest.TestCase):
    def test_pdf_figures_are_placed_on_slides(self):
        index = make_index()
        index._figures = [rag.Figure("fig1", 4, 400, 300, "Figure 1: Chloroplast", b"\x89PNG-fake")]
        calls = []

        def fake(system, user, **kwargs):
            calls.append((system, user))
            return figure_plan(4) if is_planner(system) else frames_for(user)

        with patch.object(generator, "call_gemini", side_effect=lambda s, u, **k: fake(s, u, **k)):
            deck = generator.generate_deck("Photosynthesis", 5, include_images=True, index=index)
        self.assertIn("FIGURES FROM THE DOCUMENT", calls[0][0])
        self.assertIn("[figure: fig1] (page 4, 400x300) Figure 1: Chloroplast", calls[0][1])
        self.assertIn("image: yes (Figure 1: Chloroplast)", calls[1][1])
        self.assertEqual(deck.content["slides"][0]["image"], {"name": "img2", "query": "Figure 1: Chloroplast", "credit": ""})
        self.assertEqual(deck.images, {"img2.png": b"\x89PNG-fake"})
        self.assertIn("Source: pp. 3--4", deck.latex)  # text page 3 plus figure page 4

    def test_figures_need_images_enabled(self):
        index = make_index()
        index._figures = [rag.Figure("fig1", 4, 400, 300, "", b"x")]
        fake = lambda s, u, **k: figure_plan(3) if is_planner(s) else frames_for(u)
        with patch.object(generator, "call_gemini", side_effect=fake):
            deck = generator.generate_deck("Photosynthesis", 4, index=index)
        self.assertEqual(deck.images, {})

    def test_web_search_skips_slides_with_pdf_figures(self):
        latex = (r"\title{T}\begin{document}"
                 r"\begin{frame}{A}\includegraphics{img2}\end{frame}\begin{frame}{B}\includegraphics{img3}\end{frame}")
        with patch("deck_maker.image_search._fetch_one", side_effect=lambda n, *a: (f"img{n}.jpg", b"web", "credit")) as fetch:
            images = fetch_slide_images(latex, skip={2})
        self.assertEqual(images, {"img3.jpg": b"web"})
        self.assertEqual([c.args[0] for c in fetch.call_args_list], [3])
