# M02 — Maxwell's equations and EM waves (math-heavy topic, 10 slides, dark)

**Pages:** 10 / 10 ✔ · compiles ✔ · 3 calls, ~8.6K tokens, gemini-3.5-flash-lite · 8.5 s
**Math:** 0 formulas fell back to text ✔. Vector-calculus notation (∮, ∇·, ∇×, bold vectors, partial derivatives) all typesets correctly.

**Space use:** Slide 3 is the densest (8 bullet lines plus a box) and was given `\small`. Others sit at about 60–75%. The dark theme reads well. Most formulas sit **inline inside child bullets**, so fractions such as ∂B/∂t and ρ/ε₀ are tiny inline `\frac`s. They are hard to read when projected.

## Per page
1. **Title:** "Electrodynamics Foundations: From Maxwell to Waves". Good.
2. **Agenda:** 5 items plus a prerequisites line. Good.
3. **Integral form:** only 3 of the 4 laws get formulas; Ampère–Maxwell has prose but no equation. "Enclosed free charge density" is wrong: it's enclosed (total) charge, not a density. Crowded.
4. **To differential form:** the divergence and Stokes theorems are correct.
5. **Four differential equations:** all correct, plus a del-operator box. The core slide works.
6. **Displacement current:** the ∇·(∇×B) = 0 ≠ μ₀∇·J argument is exactly right. There is no final formula with the added term.
7. **Wave equation for E:** a correct derivation path ending at ∇²E = μ₀ε₀ ∂²E/∂t².
8. **Wave equation for B:** steps are described, but the final equation is never shown ("yield a second-order wave equation"). Child bullets such as "Applies derivative operations consistently…" are filler.
9. **Properties table:** c = 1/√(μ₀ε₀) ≈ 3×10⁸ m/s, plus polarization, E/B = c and Poynting. Correct. Justified hyphenation ("quanti-fied").
10. **Takeaways:** good, and the alert box works well in the dark theme.

## Score: 8/10
Strong, correct physics with clean typesetting. It loses points for small inline formulas where display equations belong, one missing equation, one imprecise statement and some filler child bullets.

## Feedback / improvements
- Writer prompt: "Put each key formula in an `equation` block, not inside a bullet; use inline math only for short symbols." Alternatively, in `content.render_block`, promote a child bullet that is just `Label: $formula$` to display math.
- Writer prompt: when a slide derives something, the last item must show the result formula.
- Forbid child bullets that carry no new fact (as in T01).
