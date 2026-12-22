"""What the owner handed over, read by code first.

The owner may give a pitch, a pitch with a core idea, or those with a plot summary. `analyse` splits the text by its headings and labels and finds, for each part the first two
stages (Pitch, Core idea) produce, whether the text has it. Nothing is rewritten or guessed: the part's text is the owner's own, kept as written (`handover_text`). The Plot Section Head
then tags how much detail there is (plotflow.intake_round) and QA and the audit fix what the two stages lack. Chapters, scenes or events in detail mean a finished plot: that is the Import
flow, not this one.
"""
from __future__ import annotations

import re

HEAD = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
LABEL = re.compile(r"^\s*(?:[-*]\s+)?\**([A-Za-z][A-Za-z '\-/]{1,40}?)\**\s*[:\-–]\s*\**\s*(\S.*)?$")
# stage -> part (the title of the part in the work step) -> words that name it in a heading or a label
PARTS: dict[str, dict[str, tuple[str, ...]]] = {
    "Pitch": {"Write the logline": ("logline", "tagline", "one-line", "one line", "pitch"), "Write three logline variants": ("variant", "alternative")},
    "Core idea": {"Write the premise of a story": ("premise", "protagonist", "goal", "obstacle", "antagonist", "central conflict", "core idea"),
                  "Find the holes in a premise": ("hole", "weakness", "unanswered", "open question"),
                  "Build the stakes ladder": ("stakes", "personal", "relational", "external", "growth"),
                  "Say what the protagonist loses if they fail": ("loses", "loss", "cost of failure", "if they fail", "price")},
}
SUMMARY = ("synopsis", "plot summary", "summary", "outline", "treatment", "three act", "3 act", "act i", "act 1", "act one")
DETAIL = ("chapter", "scene", "sequence", "beat", "event")   # a heading of these: the plot is already broken down
MIN_DETAIL = 3        # headings of that kind that make the material a finished plot
MIN_WORDS = 40


def _segments(text: str) -> list[dict]:
    """Pieces of the text: a heading or a `Label:` line starts one. Each has its label, its level (headings 1-6, labels 7) and the lines under it, kept as written."""
    out: list[dict] = [{"label": "", "level": 0, "lines": []}]
    for line in text.splitlines():
        h = HEAD.match(line)
        m = None if h else LABEL.match(line)
        if h:
            out.append({"label": h[2].strip().strip("*_ "), "level": len(h[1]), "lines": [line]})
        elif m and len(line.split(":")[0].split()) <= 5:
            out.append({"label": m[1].strip(), "level": 7, "lines": [line]})
        else:
            out[-1]["lines"].append(line)
    return [s for s in out if "".join(s["lines"]).strip()]


def _hit(label: str, words: tuple[str, ...]) -> bool:
    low = label.lower()
    return any(w in low for w in words)


def analyse(text: str) -> dict:
    """`{words, sections, stages: {stage: {parts: {part: bool}, covered, total}}, summary, detail, finished}`: what the text holds, found by its headings and labels alone."""
    segs = _segments(text)
    stages = {}
    for stage, parts in PARTS.items():
        found = {part: any(_hit(s["label"], words) for s in segs if s["label"]) for part, words in parts.items()}
        stages[stage] = {"parts": found, "covered": sum(found.values()), "total": len(found)}
    detail = sum(1 for s in segs if s["level"] <= 6 and _hit(s["label"], DETAIL))
    return {"words": len(text.split()), "sections": [{"label": s["label"], "level": s["level"], "words": len(" ".join(s["lines"]).split())} for s in segs if s["label"]],
            "stages": stages, "summary": any(_hit(s["label"], SUMMARY) for s in segs if s["label"]), "detail": detail, "finished": detail >= MIN_DETAIL}


def handover_text(text: str, stage: str) -> str:
    """The owner's own text for each part of a stage, under the part's title (the form the work step writes), or empty when the text has none of them. A part's text is the pieces
    that name it, whole; the same piece is never given to two parts."""
    segs = _segments(text)
    used: set[int] = set()
    blocks = []
    for part, words in PARTS.get(stage, {}).items():
        mine = [i for i, s in enumerate(segs) if s["label"] and i not in used and _hit(s["label"], words)]
        if mine:
            used.update(mine)
            blocks.append(f"## {part}\n" + "\n".join("\n".join(segs[i]["lines"]).strip() for i in mine))
    return "\n\n".join(blocks)
