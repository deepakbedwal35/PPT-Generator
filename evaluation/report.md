# Deck Maker — Evaluation Report

**Date:** 3 December 2026 · **Cases:** 41 (`evaluation/cases.json`) · **Result: 40 / 41 pass**
**Model:** gemini-3.5-flash-lite (Groq gpt-oss-120b and gemini-3.1-flash-lite as rate-limit fallbacks) · **Retrieval:** BM25 only (`RAG_DENSE=0`)

Every case runs through the app's own code: `generator.generate_deck` → web images / PDF figures / diagrams
(as `/api/latex` does) → theme → pdflatex (2 passes, no shell escape) → Poppler → PPTX.
Each case folder `results/<id>/` holds `main.tex`, `content.json`, `deck.pdf`, slide PNGs, contact sheets,
`compile.log` and `metrics.json`. Reproduce with `python3 evaluation/run_eval.py` (`--recheck` recomputes
metrics from saved output without API calls).

## 1. Summary

| | |
|---|---|
| Cases passing | **40 / 41** |
| Decks expected to build that compiled with the exact slide count | 37 / 37 |
| Invalid inputs rejected with the right 422 error | 4 / 4 (X01, X02, H01, S05) |
| Formulas that fell back to plain text (`safe_math`) | 0 of 828 inline formulas and equation blocks |
| PPTX files produced | 37 / 37 |
| LLM calls / tokens / generation time (all cases) | 129 calls · 557K prompt + 183K output tokens · 10.8 min |
| Typical deck (8–12 slides) | 3–4 calls, 7–15 K tokens, 7–23 s |

**The one failure, T06 (Hindi brief):** the model correctly writes the deck in Hindi, but pdflatex with T1
fonts cannot print Devanagari, so 98% of the letters are dropped and the slides are blank. This needs a
XeLaTeX/LuaLaTeX path with a Devanagari font (see section 5).

### By group

| Group | Cases | Pass |
|---|---|---|
| topic | 7 | 6 |
| math | 4 | 4 |
| images | 4 | 4 |
| pdf-match | 6 | 6 |
| pdf-mismatch | 2 | 2 |
| hard-pdf | 5 | 5 |
| pasted-text | 5 | 5 |
| title-page | 3 | 3 |
| slide-count | 5 | 5 |

## 2. Changes made during this evaluation round

Four cases failed in the earlier run. Each was traced to a cause and fixed or re-run:

| Case | Before | Cause | Fix | After |
|---|---|---|---|---|
| TP03 | did not compile (`There's no line here to end`) | A presenter name written only in CJK or Devanagari rendered as an empty line between `\\` breaks on the title page. | `content._title_block` leaves out names (and institute lines) that render as nothing. | ✅ compiles; Latin-accented and Greek names shown, unprintable ones left out |
| S05 | built a photosynthesis deck for "The history of the Roman Empire" | With short pasted text the model ignored the `covered: false` rule. | New `generator.off_topic` guard: if fewer than half of the brief's distinctive words occur in the material, the request is refused with 422 before any LLM call. | ✅ 422, 0 tokens |
| X01, X02 | passed (LLM refused) | — | The guard now refuses them too, instantly and without LLM calls. | ✅ 422, 0 tokens |
| P05 | 502 "invalid deck plan" (518-page PDF) | One malformed JSON answer from the model; transient. | Re-run. | ✅ 12/12 |
| T06 | marked pass | Its metrics predated the `droppedLetterRatio` check. | `--recheck` with current rules. | ❌ correctly reported as failing |

The image cases (I01–I04, N05) were re-run with the new picture pipeline (Wikimedia Commons + Openverse
search, credit lines, model-drawn TikZ diagrams). The guard was checked against all 19 source-based cases:
no valid case was refused (lowest valid coverage: S03 at 2/4 words; highest refused: X01 at 2/5).

## 3. All cases

Cost = successful LLM calls / total tokens / generation seconds. "math" = inline formulas + equation blocks.

| ID | Group | What it tests | Source | Expected | Got | Cost | Notes | Verdict |
|---|---|---|---|---|---|---|---|---|
| T01 | topic | Short topic; title page explicitly empty | none | deck | 8/8 pages | 3 / 6.7K / 6.8s | math 6, fallback 0 | ✅ pass |
| T02 | topic | Detailed multi-line brief | none | deck | 10/10 pages | 3 / 8.4K / 13.0s | math 5, fallback 0 | ✅ pass |
| T03 | topic | Very broad topic | none | deck | 12/12 pages | 4 / 9.9K / 9.4s | math 2, fallback 0; shrunk 1 | ✅ pass |
| T04 | topic | Niche topic | none | deck | 8/8 pages | 3 / 7.5K / 8.8s | math 3, fallback 0 | ✅ pass |
| T05 | topic | Non-English brief (Latin script, accents) | none | deck | 8/8 pages | 3 / 8.1K / 9.3s | math 7, fallback 0 | ✅ pass |
| T06 | topic | Non-English brief in Devanagari (pdflatex cannot print it) | none | deck | 6/6 pages | 2 / 5.3K / 14.4s | 98% letters unprintable | ❌ fail |
| T07 | topic | Special characters & % # $ ~ | none | deck | 6/6 pages | 2 / 4.8K / 12.9s | math 3, fallback 0 | ✅ pass |
| M01 | math | Integrals, sums, cases | none | deck | 10/10 pages | 3 / 8.8K / 8.6s | math 33, fallback 0 | ✅ pass |
| M02 | math | Vector calculus, multi-line formulas | none | deck | 10/10 pages | 3 / 8.6K / 8.5s | math 27, fallback 0 | ✅ pass |
| M03 | math | Matrices (pmatrix/bmatrix) | none | deck | 12/12 pages | 4 / 11.2K / 10.1s | math 47, fallback 0 | ✅ pass |
| M04 | math | Statistics formulas, cases | none | deck | 10/10 pages | 4 / 10.9K / 22.1s | math 35, fallback 0 | ✅ pass |
| I01 | images | Visual topic, web images | none | deck | 10/10 pages | 3 / 8.2K / 21.7s | img 7/7; math 26, fallback 0 | ✅ pass |
| I02 | images | Visual topic, web images | none | deck | 10/10 pages | 5 / 11.0K / 22.8s | img 6/7 (2 diagrams); math 1, fallback 0 | ✅ pass |
| I03 | images | Figure-heavy synthetic PDF (6 raster figures with captions) | pdf | deck | 8/8 pages | 3 / 15.7K / 10.1s | img 5/5; math 19, fallback 0 | ✅ pass |
| I04 | images | Real Wikipedia PDF with many photos | pdf | deck | 10/10 pages | 3 / 34.3K / 11.9s | img 6/6; math 17, fallback 0; shrunk 1 | ✅ pass |
| P01 | pdf-match | Textbook chapter (Grinstead & Snell ch. 11, 28 pages) | pdf | deck | 12/12 pages | 4 / 45.8K / 17.0s | math 75, fallback 0 | ✅ pass |
| P02 | pdf-match | arXiv research paper | pdf | deck | 10/10 pages | 3 / 31.5K / 9.7s | math 37, fallback 0 | ✅ pass |
| P03 | pdf-match | Lecture notes (arXiv 1509.09169, 166 pages) | pdf | deck | 8/8 pages | 3 / 31.0K / 16.1s | math 32, fallback 0 | ✅ pass |
| P04 | pdf-match | 2-page PDF | pdf | deck | 5/5 pages | 2 / 12.7K / 6.5s | math 1, fallback 0 | ✅ pass |
| P05 | pdf-match | Long PDF (518 pages) | pdf | deck | 12/12 pages | 4 / 43.4K / 13.2s | math 81, fallback 0 | ✅ pass |
| P06 | pdf-match | Wikipedia article PDF | pdf | deck | 10/10 pages | 3 / 31.0K / 9.3s | math 8, fallback 0 | ✅ pass |
| X01 | pdf-mismatch | Topic absent from a short PDF | pdf | error 422 | error 422 | – | The source material does not mention this topic. Check the topic or us | ✅ pass |
| X02 | pdf-mismatch | Topic absent from a long PDF (retrieval must still return something) | pdf | error 422 | error 422 | – | The source material does not mention this topic. Check the topic or us | ✅ pass |
| H01 | hard-pdf | Scanned / image-only PDF | pdf | error 422 | error 422 | – | The PDF has almost no selectable text (it may be scanned images). Use  | ✅ pass |
| H02 | hard-pdf | Synthetic two-column paper | pdf | deck | 8/8 pages | 3 / 16.6K / 9.3s |  | ✅ pass |
| H03 | hard-pdf | Table-heavy PDF | pdf | deck | 8/8 pages | 3 / 13.6K / 7.8s | math 9, fallback 0 | ✅ pass |
| H04 | hard-pdf | Math-heavy PDF (pdftotext mangles formulas) | pdf | deck | 10/10 pages | 3 / 22.1K / 9.1s | math 43, fallback 0 | ✅ pass |
| H05 | hard-pdf | Real two-column arXiv paper with tables | pdf | deck | 10/10 pages | 3 / 35.2K / 9.2s | math 26, fallback 0 | ✅ pass |
| S01 | pasted-text | Short note (420 chars), minimum slide count | text | deck | 3/3 pages | 2 / 3.6K / 3.9s | math 1, fallback 0 | ✅ pass |
| S02 | pasted-text | Medium text (9K chars) | text | deck | 8/8 pages | 3 / 18.2K / 8.2s | math 13, fallback 0; shrunk 1 | ✅ pass |
| S03 | pasted-text | Very long text (264K chars, goes through retrieval) | text | deck | 10/10 pages | 3 / 41.8K / 10.9s | math 58, fallback 0 | ✅ pass |
| S04 | pasted-text | Formula-heavy text with Unicode math | text | deck | 8/8 pages | 3 / 14.0K / 19.9s | math 42, fallback 0 | ✅ pass |
| S05 | pasted-text | Topic not in the pasted text | text | error 422 | error 422 | – | The source material does not mention this topic. Check the topic or us | ✅ pass |
| TP01 | title-page | Every title-page field filled, title and subtitle overridden | none | deck | 8/8 pages | 3 / 7.6K / 8.9s | math 18, fallback 0 | ✅ pass |
| TP02 | title-page | Five presenters with roll numbers | none | deck | 8/8 pages | 3 / 7.3K / 8.4s | math 9, fallback 0; shrunk 1 | ✅ pass |
| TP03 | title-page | Non-English names: Latin accents (printable), CJK, Greek, Devanagari (not printable by pdflatex) | none | deck | 6/6 pages | 2 / 5.1K / 8.1s | math 1, fallback 0; shrunk 1 | ✅ pass |
| N01 | slide-count | Minimum slide count | none | deck | 3/3 pages | 2 / 3.4K / 4.6s | math 5, fallback 0 | ✅ pass |
| N02 | slide-count | Large deck (30) | none | deck | 30/30 pages | 7 / 24.2K / 153.6s | math 50, fallback 0; shrunk 3 | ✅ pass |
| N03 | slide-count | Large deck (40) | none | deck | 40/40 pages | 10 / 44.6K / 74.5s | math 11, fallback 0 | ✅ pass |
| N04 | slide-count | Large deck from a 15-page source (thin material) | pdf | deck | 30/30 pages | 8 / 84.9K / 27.2s | math 77, fallback 0; shrunk 1 | ✅ pass |
| N05 | slide-count | Typical size, real PDF figures plus web fallback | pdf | deck | 12/12 pages | 4 / 43.3K / 23.1s | img 9/9; shrunk 5 | ✅ pass |

## 4. Findings by area

### Topic decks (T01–T07)
- The planner turns vague or very broad prompts ("History of the world") into a sensible scope; niche topics
  (tardigrade Dsup proteins) get specific, accurate content.
- Spanish brief → whole deck in Spanish with correct accents. Special characters `& % # $ ~` never break compilation.
- Issues: T02 code boxes show YAML as one line with literal `\n`; T05 shows `33\%` with a visible backslash
  (the model escaped `%` itself). Several slides use only the top 50–60% of the frame.

### Math (M01–M04, H04, S04, P01)
- 0 formulas fell back to text across all cases; matrices, cases, integrals, vector calculus typeset correctly.
- Issues the automatic check cannot see (M03): formulas written **without** `$...$` appear as raw LaTeX
  (`\det(A - \lambda I)`), `lambda` without a backslash, and `\mathbf{\Lambda}` renders a tilde under T1 fonts.
  `textbackslashInLatex` in metrics.json counts these (M03: 7).

### Images and diagrams (I01–I04, N05)
- I01 (Solar System): 7/7 slides got a relevant photo, all with credit lines (e.g. "NASA, Public domain, Wikimedia Commons").
- I02 (architecture): 2 model-drawn diagrams (arch load path, Gothic thrust path) plus 4 photos, two of them from
  Openverse (Flickr, Rawpixel). One planned picture had no relevant match, and its slide fell back to full-width text, as designed.
- I03/I04: all images came from the PDF's own figures (5/5, 6/6), matched by caption.
- N05: 4 PDF figures + 5 web images. However, **5 of 12 slides needed Beamer's shrink (down to 82%)**: slides that share space
  with a picture are still too wordy.
- Weak spots: one Openverse result was a faded archival photo (I02 slide 3); long node labels in diagrams
  get hyphenated ("But-tress").

### Reference PDFs (P01–P06, H02–H05, N04)
- Every content slide from a PDF carries a "Source: pp. …" footer; **no page number out of range in any case**.
  Agenda and summary slides have none, by design.
- A 518-page book (P05), 166-page notes (P03), two-column papers (H02, H05) and table-heavy PDFs all work.
- H01 (scanned PDF) is refused with a clear message.
- Issue (H03): one factual error against the source. A risk-level table was shifted by one row.
  Grounding reduces errors but does not remove them.

### Pasted text (S01–S05)
- Works from 420 characters to 264K characters (the long one goes through retrieval). Title page shows "Based on: pasted text".

### Title page (TP01–TP03)
- All filled fields appear on slide 1, including five presenters with roll numbers; user title and subtitle override the planned ones.
- TP03: Latin-accented and Greek names print; CJK and Devanagari names cannot be printed by pdflatex and are now left out instead of breaking the build.

### Slide count and scale (N01–N05)
- Exact counts from 3 to 40 slides. A 40-slide deck takes 10 calls and about 75 s.
- N02 hit rate limits 5 times and completed by falling back to Groq and a smaller Gemini model (154 s): the fallback chain works.

## 5. Recommendations (priority order)

1. **Non-Latin scripts (T06, TP03):** add a XeLaTeX/LuaLaTeX build with `fontspec` and Noto fonts for Devanagari/CJK, used when the
   content has such characters, or at least warn the user before building.
2. **Picture slides too dense (N05):** cut the writer's budget for "image: yes" slides to about 60 words, or put the picture below a short list.
3. **Raw LaTeX in text (M03, T05):** after writing, detect `\command` or `\%` outside `$...$` and either wrap it in math or unescape it.
4. **Code blocks (T02):** add a `code` block type rendered with `verbatim`/`lstlisting` so YAML and code keep their line breaks.
5. **Fact checking against sources (H03):** for tables taken from a PDF, compare cell values against the retrieved passage.
6. **Image quality:** prefer Commons results over Openverse when both match, and skip very low-contrast images.

## 6. Notes
- The original request mentioned 36 test cases; `cases.json` holds **41**, and all 41 are reported here.
  37 of them are expected to produce a deck and 4 test rejection paths (X01, X02, H01, S05). T06 builds and compiles, but fails on unreadable text.
- Per-slide manual reviews are in `results/<id>/review.md` for H03, M01–M03 and T01–T07.
- Logs: `results/run.log` (first full run), `results/rerun.log` (re-runs above), `results/recheck.log` (final verdicts).
