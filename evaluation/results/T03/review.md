# T03 — "History of the world" (very broad topic, 12 slides, crimson)

**Pages:** 12 / 12 ✔ · compiles ✔ · 4 calls, ~9.9K tokens, gemini-3.5-flash-lite · 9.4 s

**Space use:** Most slides are filled to about 70% and are well balanced. Slide 12 (takeaways) overflowed by 26 pt: it got `\small` and was then shrunk to about 0.89, so its text is noticeably smaller than on the other slides.

## Per page
1. **Title:** "A Brief History of Human Civilization". The planner turned a vague prompt into a sensible scope ✔.
2. **Agenda:** a lead sentence and 4 items. A good chronological framing.
3–6. **Neolithic → river valleys → classical empires → post-classical:** each opens with a definition box, then 4 accurate bullets. With the crimson theme the box titles are blue and have no title bar, so they clash with the red theme. "10,000 BCE" is written as math `$10,000\,\text{BCE}$` and renders as "10, 000 BCE", with a math-mode space after the comma.
7. **Age of Discovery:** dense but accurate. It covers the Columbian Exchange and the slave trade.
8. **Scientific Revolution:** good.
9. **Industrial Revolution:** good.
10. **Imperialism/WWI:** good. The em-dashes render correctly.
11. **Cold War:** good. "MAD" was put in `$MAD$` and renders as italic math letters M·A·D.
12. **Takeaways:** generic ("Technological acceleration has continuously compressed time and space…"), and because it was shrunk it is the hardest slide to read.

The footer's short title is cut to "A Brief History of Human": `short_title` keeps the first 5 words, so it truncates in the middle of a phrase.

## Score: 7/10
A remarkably coherent arc for an impossible scope, with accurate facts and good density. It loses points for the generic summary, the shrunk last slide, the truncated footer title and a few typography glitches.

## Feedback / improvements
- `content.short_title`: when the title is too long, drop whole trailing words with an ellipsis, or ask the planner for a short title (≤ 4 words). Never cut to the first 5 words.
- Writer prompt: don't put plain numbers or acronyms in `$…$`. In `safe_math` or `_inline_plain`, detect math that is only digits and commas, or only capital letters, and render it as text, or use `{,}` for thousands separators.
- Takeaways slides are the ones most often shrunk. Cap them at 4 bullets with no children when an alert box is present (`WRITER_INSTRUCTIONS` summary layout).
- Theme: the crimson (CambridgeUS) block titles inherit a blue structure colour. Set `block title` colours in that theme's entry in themes.json.
