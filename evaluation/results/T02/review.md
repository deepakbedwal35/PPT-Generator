# T02 — Kubernetes for backend developers (detailed 4-line brief, 10 slides, teal)

**Pages:** 10 / 10 ✔ · compiles ✔ · 3 calls, ~8.4K tokens, gemini-3.5-flash-lite · 13 s

**Space use:** Comfortable. Each slide has 3–4 bullets and a box, and fills about 60–75% of the frame. Nothing overflows or was shrunk.

## Per page
1. **Title:** "Kubernetes for Backend Engineers: Moving Beyond Docker" with a fitting subtitle.
2. **Agenda:** 4 items covering the brief.
3. **Docker → K8s architecture:** good, and the reconciliation chain renders correctly with arrows.
4. **Pods:** good bullets. ❌ The "Pod Manifest Structure" box shows YAML as one run-on line with literal `\n` sequences ("apiVersion: v1\nkind: Pod\nmetadata:…").
5. **Deployments:** good. ❌ Same literal-`\n` YAML problem in the "Replica Specification" box.
6. **Services:** good. ❌ Same problem in the "ClusterIP Service Example" box.
7. **ConfigMaps/Secrets:** good. The YAML has lost its line breaks and indentation ("apiVersion: v1 kind: ConfigMap metadata: name: …"), which makes it unreadable as YAML.
8. **Health probes:** accurate and clear. The probe config is again flattened onto one line.
9. **Worked example:** the brief asked for one. The `kubectl apply … && …` command wraps acceptably, and the numbered steps are fine.
10. **Beginner mistakes:** good, practical content.

The brief's "rolling updates" item is mentioned only as "zero-downtime deployments" and in one mistake bullet. It never gets its own explanation (maxSurge/maxUnavailable, rollback).

## Score: 6/10
The prose content is strong and well targeted. However, 5 of the 9 content slides contain code that renders as garbled one-line YAML, which a developer audience will notice right away.

## Feedback / improvements
- **Add a `code` block type** (verbatim, monospace, line breaks kept). Render it with `\begin{semiverbatim}` or `\texttt` lines in a `fragile` frame, and allow it in `WRITER_INSTRUCTIONS` (`content.normalize_block`, `content.render_block`, `generator.WRITER_INSTRUCTIONS`). Until then, tell the writer not to put code in box text.
- `_text()` collapses all whitespace, so even a correct newline is lost. A code block needs `_multiline`-style normalisation.
- Planner: check that every sub-topic named in a detailed brief gets a slide (rolling updates was dropped).
