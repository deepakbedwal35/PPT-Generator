# M03 — Eigenvalues and eigenvectors (matrices, 12 slides, minimal)

**Pages:** 12 / 12 ✔ · compiles ✔ · 4 calls, ~11.2K tokens, gemini-3.5-flash-lite · 10.1 s
**Math:** the automatic `$…$` fallback count is 0, **but 3 formulas are shown as raw LaTeX** because the model wrote them without `$` delimiters. This failure mode is invisible to `safe_math`, and the `\textbackslash{}` count in main.tex is what catches it.

**Space use:** Good, at about 55–75%. The minimal theme is clean. The pmatrix/bmatrix rendering on slides 7–8 works ✔.

## Per page
1. **Title:** a long 2-line title plus a 2-line subtitle. A little heavy.
2. **Agenda:** 6 items that mirror the brief.
3. **Foundations:** good bullets. ❌ The box shows raw source: "A\mathbf{v} = \lambda \mathbf{v}, where A is an n-by-n matrix, \mathbf{v} is…".
4. **Characteristic polynomial:** correct bullets. ❌ The box shows "\det(A - \lambda I) = 0" as raw text.
5. **Null space:** good procedure.
6. **Diagonalization:** correct. ❌ The box shows "A = P D P^{-1}" as raw text.
7. **3×3 example step 1:** the matrix [[2,1,1],[1,2,1],[1,1,2]] typesets nicely, and the eigenvalues 4, 1, 1 are correct. ❌ "(lambda − 4)" is missing its backslash and renders as italic l·a·m·b·d·a.
8. **Step 2:** the eigenvectors (1,1,1), (−1,1,0) and (−1,0,1) are correct, and the P matrix and diag(4,1,1) render well.
9. **Spectral theorem:** ❌ $\mathbf{Q}\mathbf{\Lambda}\mathbf{Q}^T$ renders as "Q˜Q^T … and ˜ is real diagonal". `\mathbf{\Lambda}` with T1 fonts picks the tilde glyph. The content is otherwise correct.
10. **PageRank:** correct (Perron–Frobenius, damping factor).
11. **PCA:** the covariance form is correct, but it does not mention centring the data, which C = (1/n) XᵀX assumes.
12. **Takeaways:** good. "det" is set as italic letters ($det(...)$).

## Score: 6/10
The mathematical content and the worked example are excellent and correct. However, 5 slides contain visibly broken notation (raw LaTeX, a missing backslash, and Λ rendered as ˜), which a math audience will notice right away.

## Feedback / improvements
- **`content._inline_plain`:** when plain text (outside `$`) contains LaTeX commands such as `\lambda`, `\mathbf{..}`, `\det` or `^{..}`, find the maximal formula-like span and, if `safe_math` accepts it, render it as math. At minimum, record a warning.
- **`content.safe_math`:** rewrite `\mathbf{\<Greek>}` to `\boldsymbol{\<Greek>}`, which needs `amsbsy` (already loaded with amsmath). Otherwise upper-case Greek in `\mathbf` prints the wrong glyph under T1.
- Writer prompt: "every formula, even inside a box or table, must be wrapped in $…$". Also mention `\det` and `\lambda` explicitly. Consider a repair pass where `normalize_slide` wraps bare `\cmd` sequences.
