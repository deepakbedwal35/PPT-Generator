# T04 — Tardigrade cryptobiosis (niche topic, 8 slides, academic)

**Pages:** 8 / 8 ✔ · compiles ✔ · 3 calls, ~7.5K tokens, gemini-3.5-flash-lite · 8.8 s

**Space use:** Well filled (about 65–80%) and nothing was shrunk. The serif academic theme reads well. On slide 6 the text paragraph after the table sits directly on the bottom rule with no gap.

## Per page
1. **Title:** "Mastering Cryptobiosis: The Extreme Survival Mechanisms of Tardigrades", which wraps to 2 lines. The subtitle repeats "in Tardigrades".
2. **Overview:** a numbered list with real figures (about 95% water loss, metabolism below 0.01%).
3. **Tun formation:** a good mechanistic sequence plus a definition box.
4. **Trehalose paradigm:** correct, including the key nuance that many tardigrades lack much trehalose ("evolutionary paradox").
5. **TDPs:** correct (disordered when hydrated, vitrify when dry). "TDP knockout experiments" should be "RNAi knockdown", a minor inaccuracy.
6. **Comparison table:** good content, but justified narrow columns produce "pro-teins", "scaf-folding" and "enzy-matic" plus stretched spacing ("Direct   transcription   and"). The paragraph after the table has no spacing.
7. **Dsup:** accurate. The 40% reduction in X-ray damage matches Hashimoto et al. 2016.
8. **Takeaways:** solid. The alert box in this theme has a red title on a light-red bar, which is weak contrast.

## Score: 8/10
It handles a niche brief with real specificity and follows each named sub-topic. Table typography and minor wording are the only real issues.

## Feedback / improvements
- `render_block` (table): add `\medskip` after `\end{tabular}`. Use ragged-right columns and avoid hyphenation in cells.
- themes.json (academic): give `block title alerted` a solid background with white text for contrast.
- Planner: avoid repeating the title's key noun in the subtitle.
