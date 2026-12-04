"""Step-by-step log of one deck generation, written as a Markdown file.

Every generation (topic -> plan -> written slides -> diagrams -> images -> final deck) records
what went into each step and what came out: the exact prompts sent to the model, which provider
and model answered, the raw answers, the parsed plan and the final slide content and LaTeX.
The file is saved under TRACE_DIR (default: output/traces) and also returned to the browser.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import json
import logging
import os
from pathlib import Path
import re
import threading
import time

from deck_maker.config import ROOT

DEFAULT_TRACE_DIR = ROOT / "output" / "traces"


def trace_dir() -> Path | None:
    """Folder traces are saved in; TRACE_DIR=off (or 0, none) turns saving off."""
    configured = os.getenv("TRACE_DIR", "").strip()
    if configured.lower() in ("off", "0", "none", "false"):
        return None
    return Path(configured) if configured else DEFAULT_TRACE_DIR


def _fence(text: str, lang: str = "") -> str:
    """A fenced code block that cannot be closed early by backticks inside the text."""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    ticks = "`" * max(3, longest + 1)
    return f"{ticks}{lang}\n{text.rstrip()}\n{ticks}"


def _pretty_json(text: str) -> tuple[str, str]:
    """The answer re-indented when it is JSON, with the language tag to show it under."""
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        return json.dumps(json.loads(cleaned), indent=2, ensure_ascii=False), "json"
    except (json.JSONDecodeError, ValueError):
        return text, ""


@dataclass
class _Call:
    step: tuple  # sort key: (step number, sub-order)
    label: str
    system: str
    user: str
    json_output: bool
    started: float
    seconds: float = 0.0
    provider: str = ""
    model: str = ""
    response: str = ""
    error: str = ""


@dataclass
class Trace:
    """Collects the steps of one generation. Safe to use from the parallel writer threads."""

    topic: str = ""
    started: datetime = field(default_factory=datetime.now)
    _clock: float = field(default_factory=time.monotonic)
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _calls: list[_Call] = field(default_factory=list)
    _notes: list[tuple[tuple, str, str]] = field(default_factory=list)  # (step, heading, markdown)
    status: str = "running"
    warning: str = ""
    path: Path | None = None

    # ------------------------------------------------------------------ recording

    def note(self, step: tuple, heading: str, markdown: str) -> None:
        with self._lock:
            self._notes.append((step, heading, markdown))

    def begin_call(self, step: tuple, label: str, system: str, user: str, json_output: bool) -> _Call:
        call = _Call(step, label, system, user, json_output, time.monotonic())
        with self._lock:
            self._calls.append(call)
        return call

    @staticmethod
    def end_call(call: _Call, response: str = "", error: str = "", provider: str = "", model: str = "") -> None:
        call.seconds = time.monotonic() - call.started
        call.response, call.error, call.provider, call.model = response, error, provider, model

    # ------------------------------------------------------------------ output

    def render(self) -> str:
        with self._lock:
            calls = list(self._calls)
            notes = list(self._notes)
        elapsed = time.monotonic() - self._clock
        used = sorted({f"{c.provider} / {c.model}" for c in calls if c.model})
        lines = [
            f"# Deck generation log: {self.topic.splitlines()[0][:100] if self.topic else 'untitled'}",
            "",
            f"- **Started:** {self.started:%Y-%m-%d %H:%M:%S}",
            f"- **Duration:** {elapsed:.1f} s",
            f"- **Status:** {self.status}",
            f"- **LLM calls:** {len(calls)} ({sum(1 for c in calls if c.error)} failed)",
            f"- **Models used:** {', '.join(used) or 'none'}",
        ]
        if self.warning:
            lines.append(f"- **Warning:** {self.warning}")
        lines.append("")

        # Notes and calls are merged by step, so parallel batches come out in slide order.
        items: list[tuple[tuple, int, object]] = [(step, i, (heading, md)) for i, (step, heading, md) in enumerate(notes)]
        items += [(c.step, len(notes) + i, c) for i, c in enumerate(calls)]
        for _step, _order, item in sorted(items, key=lambda entry: (entry[0], entry[1])):
            if isinstance(item, _Call):
                lines += self._render_call(item)
            else:
                heading, markdown = item
                lines += [heading if heading.startswith("#") else f"## {heading}", "", markdown.rstrip(), ""]
        return "\n".join(lines).rstrip() + "\n"

    @staticmethod
    def _render_call(call: _Call) -> list[str]:
        who = f"{call.provider} / {call.model}" if call.model else "no model answered"
        state = f"FAILED: {call.error}" if call.error else "ok"
        lines = [
            f"### LLM call: {call.label}",
            "",
            f"- **Model:** {who}",
            f"- **Time:** {call.seconds:.1f} s",
            f"- **Result:** {state}",
            "",
            "<details><summary>System prompt</summary>",
            "",
            _fence(call.system),
            "",
            "</details>",
            "",
            "**Prompt sent to the model:**",
            "",
            _fence(call.user),
            "",
        ]
        if call.response:
            body, lang = _pretty_json(call.response) if call.json_output else (call.response, "")
            lines += ["**What the model returned:**", "", _fence(body, lang), ""]
        return lines

    def save(self) -> Path | None:
        """Write the log to TRACE_DIR; returns the path, or None when saving is off or fails."""
        folder = trace_dir()
        if folder is None:
            return None
        slug = re.sub(r"[^a-z0-9]+", "-", self.topic.lower())[:50].strip("-") or "deck"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"{self.started:%Y%m%d-%H%M%S}-{slug}.md"
            path.write_text(self.render(), encoding="utf-8")
        except OSError as error:
            logging.getLogger("deck.trace").warning("Could not save the generation log: %s", error)
            return None
        self.path = path
        return path
