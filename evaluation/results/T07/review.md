# T07 — Special characters: "R&D budgeting… 50% rule, C# vs C++, $5 per user, ~10%, #1 mistakes" (6 slides, classic)

**Pages:** 6 / 6 ✔ · compiles ✔ · 2 calls, ~4.8K tokens, gemini-3.5-flash-lite · 12.9 s

**Special characters:** all survive. "R&D" appears in the title, footer and body, along with "C#", "C++" and "$5/month" (inside math), and nothing breaks compilation ✔. The model sidestepped `%` by writing "50 percent" and "ten percent".

**Space use:** Good, at about 65–75%. Nothing was shrunk and nothing overflows.

## Per page
1. **Title:** "R&D Budgeting & Financial Modeling for Boutique Software Studios". It is long but fits.
2. **50% rule:** an alert box gives the formula "R&D Spend = Total OpEx × 0.50" as though it were an established rule. The brief named a "50% rule", but there is no standard rule like this; the model invented a definition rather than qualifying it.
3. **C# vs C++ table:** reasonable comparison. The justified columns show the familiar hyphenation ("uni-fied", "man-agement", "middle-ware").
4. **$5 SaaS:** the ARPU fraction renders well. The bullets are generic ("Requiring massive user adoption volumes…").
5. **Contingency:** a formula box plus a numbered list. Reasonable, although "release funds only in the final quarter" is presented as a rule.
6. **Takeaways:** fine, but it restates the slides rather than adding insight.

The brief's "#1 mistakes" item was never addressed as its own slide.

## Score: 7/10
The escaping is robust, which is what this case tests. The content is plausible but generic, and the model turns the user's loose phrasing into authoritative-sounding "rules".

## Feedback / improvements
- Planner prompt: when the brief names a rule or figure that is not a widely established fact, describe it as a heuristic or the user's assumption ("a common rule of thumb…") instead of a formula.
- Planner: make sure each enumerated item in the brief maps to a slide. "#1 mistakes" was dropped, just as "rolling updates" was in T02.
