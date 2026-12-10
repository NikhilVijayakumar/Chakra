"""The standard part of a team's plan, written by code, and the few questions its lead still answers.

Who does what, in what order, what comes out and when it is accepted are already in the workflow and its task templates, so
no model is asked to write them. The lead answers only what depends on this input (`SLOTS_SCHEMA`); the two are joined into
one plan document that the check and the work read. A small model does better with a small question.
"""
from __future__ import annotations

import json
import re

from . import studio, studioprojects, vfs

_TEXT = {"type": "string"}
_LIST = {"type": "array", "items": _TEXT}
_RISK = {"type": "object", "additionalProperties": False, "required": ["task", "risk", "do"], "properties": {"task": _TEXT, "risk": _TEXT, "do": _TEXT}}
SLOTS = {"this_input_is_about": _TEXT, "must_keep": _LIST, "missing_or_assumed": _LIST, "risks": {"type": "array", "items": _RISK}, "change_to_standard_plan": _TEXT}
SLOTS_SCHEMA = json.dumps({"type": "object", "additionalProperties": False, "required": list(SLOTS), "properties": SLOTS})

OBJECTIVE = """The standard plan for your team's part is under "Standard plan". It is decided: do not rewrite or repeat it. Answer only what depends on this input:
- this_input_is_about: two or three sentences.
- must_keep: the facts and requirements from the input that the work must not change or lose.
- missing_or_assumed: what the input does not say, and what you assume instead. Empty if nothing.
- risks: where a task of this plan could go wrong with this input, and what to do about it. At most 5.
- change_to_standard_plan: what to do differently this time and why, or "none"."""
CHECK = ("The standard plan is decided; check only the lead's answers against the input: is something that must be kept missing or wrong, is an assumption "
         "unfounded, is an obvious risk not named? `approve` if the work can start; otherwise `revise`, saying exactly what to change.")


def is_fill(task: dict) -> bool:
    return task.get("output_schema") == SLOTS_SCHEMA


def _file(p, task: dict) -> str:
    return f"projects/{p.id}/frames/{re.sub(r'[^A-Za-z0-9]+', '-', task['plan_for']).strip('-')}.md"


def _cut(text: object, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def build(ctx, stage: dict, department: str, steps: list[tuple[dict, dict]], guidance: str, limit: int) -> str:
    """`steps`: (task as the workflow gives it, who does it), in order. Long texts are shortened to stay within `limit`."""
    roles = {r["id"]: r["name"] for r in studio._rows(ctx, "role_templates")}
    each = max(80, (limit - len(guidance) - 600) // max(1, len(steps)) // 3)
    out = [f"## Objective\n{department} · {stage.get('name') or 'plan'}. {stage.get('description') or ''}".rstrip()]
    if stage.get("output"):
        out.append(f"The stage hands over: {stage['output']}")
    out.append("## Who does what, in order\n" + "\n".join(
        f"{n}. {t['title']} — {e['name']} ({roles.get(e['role_template_id'], '')}): {_cut(t.get('objective'), each)}" for n, (t, e) in enumerate(steps, 1)))
    out.append("## Deliverables\n" + "\n".join(f"- {t['title']}: {_cut(t.get('output_schema') or 'text', each)}" for t, _ in steps))
    accepted = list(dict.fromkeys(_cut(t.get("acceptance"), each) for t, _ in steps if t.get("acceptance")))
    if accepted:
        out.append("## Accepted when\n" + "\n".join(f"- {a}" for a in accepted))
    reviewers = list(dict.fromkeys(roles[t["reviewer_role_id"]] for t, _ in steps if t.get("reviewer_role_id") in roles))
    out.append("## How it is verified\nEach output is checked against its format" + (f"; reviewed by {', '.join(reviewers)}." if reviewers else "."))
    if guidance:
        out.append(f"## Standing guidance\n{guidance}")
    return "\n\n".join(out)


def keep(ctx, p, task: dict, frame: str) -> None:
    vfs.write(ctx, _file(p, task), frame + "\n")


def render(frame: str, answers: dict) -> str:
    def points(value) -> str:
        return "\n".join(f"- {x}" for x in value) if isinstance(value, list) and value else "- none"

    risks = [f"{r.get('task', '')}: {r.get('risk', '')} → {r.get('do', '')}" for r in answers.get("risks") or [] if isinstance(r, dict)]
    return "\n\n".join([
        "# Plan", f"## What this input is about\n{answers.get('this_input_is_about', '')}", f"## Must keep\n{points(answers.get('must_keep'))}",
        f"## Missing or assumed\n{points(answers.get('missing_or_assumed'))}", f"## Risks\n{points(risks)}",
        f"## Change to the standard plan\n{answers.get('change_to_standard_plan') or 'none'}", frame.strip()]) + "\n"


def on_done(ctx, p, task: dict, answer: str, me: dict) -> None:
    """A lead's answers are joined with the standard plan; that document is the task's output from here on."""
    if not is_fill(task):
        return
    try:
        answers = json.loads(re.sub(r"\A\s*```(?:json)?\s*|\s*```\s*\Z", "", answer.strip()))
        text = render(vfs.read(ctx, _file(p, task)) or "", answers)
    except (ValueError, AttributeError):
        return  # unreadable: the answer stays as the output and the check sees it as it is
    path = f"{task['id']}/plan.md"
    studioprojects.artifact_save(ctx, me | {"taskId": task["id"], "path": path, "content": text, "reason": "the standard plan with the lead's answers"})
    p.put("Backlog", p.find("Backlog", task["id"]) | {"output_ref": path})
