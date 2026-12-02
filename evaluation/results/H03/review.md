# H03 — "Comparing rechargeable battery chemistries" (table-heavy synthetic PDF, 8 slides, minimal)

**Pages:** 8 / 8 ✔ · compiles ✔ · 3 calls, ~13.6K tokens, gemini-3.5-flash-lite · 7.8 s
**Sources:** 5 of 7 content slides carry a footer (the agenda and summary have none, by design). All page numbers are in range (pp. 1–2).

**Space use:** Tables fill the width well. The source line sits directly under the table and touches the bottom rule on slides 3, 5 and 6, instead of sitting at the bottom of the slide. Slides 7 and 8 got `\small`. No overflow apart from a 7.7 pt overfull hbox on the slide 3 table.

## Per page
1. **Title:** good title and subtitle, plus "Based on: table_heavy.pdf" ✔ (the raw file name is shown, underscore included).
2. **Agenda:** a lead sentence plus 4 numbered items. Fine.
3. **Performance table:** values copied correctly, but the Sodium-ion row was dropped (the writer is limited to 5 rows). Equal-width justified columns cause "Nickel-metal hy-dride", "Lithium iron phos-phate" and a stretched header ("Specific      energy"). The caption text "Table 1 values are typical ranges…" is an awkward fragment from the source.
4. **Applications:** correct mapping. Starts with an odd fragment, "Table 2 matching of applications…".
5. **Safety:** ❌ **Factual error against the source.** Relative risk is shifted one level (source: LCO High, NMC Medium, LFP Low, LTO Very low; deck: very high, High, Medium, Very low), and LTO's onset "very high" became "variable".
6. **Cost trends:** values correct. The 3-column table wraps "Average pack price" badly.
7. **LFP vs NMC economics:** correct but repetitive. "completely contain no nickel or cobalt" is ungrammatical. Child bullets restate their parents.
8. **Takeaways:** good synthesis. The "2000 – 5000" range is typeset as a math minus.

## Score: 6/10
It looks professional and the PDF's structure is followed well. However, the altered safety ratings are a serious trust problem for a grounded deck, and the table typography is poor.

## Feedback / improvements
- Grounding: for table blocks built from a source table, give the writer the table verbatim and tell it to copy cells exactly. Consider a post-check that the numbers and ratings in table cells appear in the excerpts (`generator.write_batch`, `GROUNDED_WRITER_INSTRUCTIONS`).
- Source footer: `\vfill` has no effect inside a `shrink` frame. Place the label with an absolute-position `textpos`/footline overlay, or put it in the frame's footline (`content.add_source_footer`).
- Tables: use ragged-right columns weighted by content length. Allow 6 rows when the source table has them (`WRITER_INSTRUCTIONS` "at most 5 rows").
- Strip caption fragments like "Table N" from the text blocks of grounded slides.
