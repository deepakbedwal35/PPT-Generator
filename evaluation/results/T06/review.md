# T06 — Hindi brief: "भारत में जल संरक्षण…" (6 slides, dark)

**Pages:** 6 / 6 ✔ · compiles ✔ · 2 calls, ~5.3K tokens, gemini-3.5-flash-lite · 14 s
**Automatic verdict (first pass):** "pass". ❌ This was wrong: the deck is unusable. The `droppedLetterRatio` check was added to `run_eval.py` because of this case.

**What happened:** the model correctly wrote the whole deck in Hindi (content.json is good, fluent Hindi: "भारत में जल संरक्षण और प्रबंधन", recharge shafts, johads, baoris…). However, `content.latex_escape` drops every character outside Latin-1/Latin Extended-A, because pdflatex with T1 fonts cannot print Devanagari. The only log trace is `log.info("Dropped character …")`. The rendered PDF is blank: slides show only bullet dots, commas, hyphens and parentheses, plus the single English words the model added ("permeable", "(Artificial Recharge)"). The title slide shows a single comma.

## Per page
1. **Title:** blank (one comma).
2. **Agenda:** title is ":", bullets are empty.
3. A numbered list with empty items.
4. Empty bullets, "- ()", "permeable", and a box containing "(Artificial Recharge)".
5. An empty box title and empty bullets.
6. Empty bullets and an empty red alert box.

## Score: 1/10
Nothing is readable, and the user gets no warning. The app looks broken.

## Feedback / improvements (high impact)
- **Detect it and tell the user:** in `generator.generate_deck` (after `normalize_content`) or `content.render_deck`, count the letters that `latex_escape` would drop. Above a small threshold, either fail with a clear 422 ("This language's script cannot be typeset yet; write the brief in English, or choose English output") or …
- **Or support it:** switch to XeLaTeX/LuaLaTeX with `fontspec` plus a Noto font family when non-Latin scripts are present (`compiler.compile_latex` command selection plus a preamble switch in `content.render_deck`). Devanagari needs a shaping engine (XeLaTeX or LuaHBTeX).
- **Or prevent it:** add a planner instruction to write slide text in English unless the user explicitly asks for another language. This is a weaker fix, because users who write in Hindi usually want Hindi.
