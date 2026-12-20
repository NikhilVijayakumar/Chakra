"""Audit and fix one report with any model (local or cloud): find the issues, fix only those, look again, at most two rounds.

Before the model looks, code checks the report against the sources kept for its topic (`sources.check`), and those findings go to the model as facts. Each round is
stamped in the audit trail with who did it and when. The fix may change only what the issues name: a fix that loses a heading or shrinks the report a lot is thrown
away and the issue stays open. Only the latest text is kept after the audit. What the model cannot fix goes under "Open points" in the report, for a person.
"""
from __future__ import annotations

import re
import time

from . import audittrail, researchsteps, sourcemap, sources, studioprojects
from .errors import ChakraError

ROUNDS = 2
AUDIT = """You audit a research report written by another model. Find real problems only; do not rewrite anything.
Look for: claims with no numbered source, citations that do not support the claim, numbers or quotes that look invented, contradictions inside the report, missing or thin
sections of its template, text where the writer talks about itself or says it cannot browse, and statements that need a source and have none.
The CODE CHECKS are facts found by a program; every error among them is an issue. Do not invent issues to look thorough: if the report is sound, return an empty list.
Answer with JSON only: {"issues":[{"where":"heading or line","kind":"unsourced|unsupported|invented|contradiction|missing|talk|other","severity":"high|medium|low","problem":"one sentence","fix":"what to do"}]}"""
FIX = """You fix a research report. Change ONLY what the numbered ISSUES name; leave every other word, heading, table and citation exactly as it is.
You may not invent a source or a fact. If an issue needs a source you do not have, remove or soften the claim, or leave it open.
Answer in exactly this form:
FIXED: the issue numbers you fixed, separated by commas (or none)
OPEN: the issue numbers you could not fix (or none)
---REPORT---
the complete corrected report in Markdown, ending with a "## Open points" section that lists each open issue in one line (leave the section out if none are open)"""


def _ask(ctx, cfg: dict, user: str, system: str) -> tuple[str, int]:
    """One model call, tried again once when the server says it failed (a local server may be loading or swapping a model)."""
    try:
        return sourcemap._ask(ctx, cfg, user, system)
    except ChakraError as e:
        if "answered 5" not in e.message:
            raise
        time.sleep(8)
        return sourcemap._ask(ctx, cfg, user, system)


def _issues(answer: str) -> list[dict]:
    data = sourcemap._json(answer)
    if data is None:
        raise ChakraError("runtime_error", "the auditing model did not answer with JSON")
    return [i for i in data.get("issues") or [] if isinstance(i, dict) and str(i.get("problem") or "").strip()]


def _numbers(line: str) -> list[int]:
    return [int(n) for n in re.findall(r"\d+", line)]


def _heads(text: str) -> list[str]:
    return [re.sub(r"\s+", " ", m[1]).strip().lower() for m in re.finditer(r"(?m)^#{1,6}\s+(.+?)\s*$", text) if not re.match(r"open points", m[1], re.I)]


def _parse_fix(answer: str, before: str, count: int) -> tuple[str, list[int], list[int]] | str:
    """(new text, fixed numbers, open numbers) or the reason this fix is not accepted."""
    head, sep, body = answer.partition("---REPORT---")
    if not sep or not body.strip():
        return "the model did not return the corrected report"
    body = body.strip("\n") + "\n"
    fixed = next((_numbers(x) for x in head.splitlines() if x.upper().startswith("FIXED")), [])
    left = next((_numbers(x) for x in head.splitlines() if x.upper().startswith("OPEN")), [])
    lost = [h for h in _heads(before) if h not in _heads(body)]
    if lost:
        return f"the fix dropped sections: {', '.join(lost[:3])}"
    if len(body) < 0.6 * len(before):
        return "the fix shrank the report by more than 40%"
    return body, [n for n in fixed if 1 <= n <= count], [n for n in left if 1 <= n <= count]


def run(ctx, req: dict) -> dict:
    """`{projectId, path, harness, model, store?, topic?, rounds?}`: audit and fix a report. With `store` and `topic` the code checks use the sources kept for that topic.
    Needs the whole report to fit in the model's context; a longer one is refused so nothing is silently cut."""
    p = studioprojects._p(ctx, req)
    rel = studioprojects._artifact(p, req.get("path"))
    cfg = sourcemap._config(ctx, req)
    if not req.get("harness") or not cfg["model"]:
        raise ChakraError("validation_failed", "harness and model are required: they are written into the audit trail")
    latest = audittrail._latest(ctx, p.id, rel)
    if not latest:
        raise ChakraError("not_found", f"no artifact '{rel}'")
    text = latest["body"]
    if cfg["context"] and len(text) // sourcemap.CHARS + 2 * sourcemap.OVERHEAD > cfg["context"]:
        raise ChakraError("validation_failed", f"the report is too long for this model's context ({cfg['context']} tokens): audit it with a larger model")
    started, rounds, rejected = time.monotonic(), [], ""
    kept = (req.get("store"), req.get("topic")) if req.get("store") and req.get("topic") else researchsteps.topic_for_report(ctx, p, rel)  # the sources the report was written from
    for n in range(1, int(req.get("rounds") or ROUNDS) + 1):
        facts = ""
        if kept:
            chk = sources.check(ctx, {"store": kept[0], "topic": kept[1], "text": text})
            facts = "\n".join(f"- {e['kind']} (line {e['line']}): {e['text']} {e['detail']}".strip() for e in chk["errors"][:40])
            audittrail._add(ctx, p.id, rel, "checks", "code", "deterministic", summary=f"{len(chk['errors'])} errors, {len(chk['warnings'])} warnings")
        user = f"CODE CHECKS (facts found by a program):\n{facts or '(none run, or none found)'}\n\nREPORT\n{text}"
        answer, _ = _ask(ctx, cfg, user, AUDIT)
        issues = _issues(answer)
        if not issues:
            audittrail._add(ctx, p.id, rel, "audited", cfg["harness"], cfg["model"], found=0, fixed=0, summary="no issues")
            rounds.append({"round": n, "found": 0, "fixed": 0})
            break
        listing = "\n".join(f"{i}. [{x.get('severity', '')}] {x.get('where', '')}: {x['problem']} Fix: {x.get('fix', '')}" for i, x in enumerate(issues, 1))
        reply, _ = _ask(ctx, cfg, f"ISSUES\n{listing}\n\nREPORT\n{text}", FIX)
        out = _parse_fix(reply, text, len(issues))
        if isinstance(out, str):  # nothing is changed; the issues stay open
            rejected = out
            audittrail._add(ctx, p.id, rel, "audited", cfg["harness"], cfg["model"], found=len(issues), fixed=0, summary=f"fix not accepted: {out}")
            rounds.append({"round": n, "found": len(issues), "fixed": 0, "rejected": out, "issues": issues})
            break
        text, fixed, left = out
        ctx.db.execute("INSERT INTO artifact_versions (project_id, path, version, body, reason, at, sync, is_dirty) VALUES (?,?,?,?,?,?,NULL,1)",
                       (p.id, rel, latest["version"] + n, text, f"audit and fix by {cfg['harness']} {cfg['model']} round {n}: {len(fixed)} of {len(issues)} fixed", audittrail._now()))
        ctx.db.commit()
        audittrail._add(ctx, p.id, rel, "audited", cfg["harness"], cfg["model"], found=len(issues), fixed=len(fixed), changed=True,
                        summary=f"{len(left)} left open" if left else "")
        rounds.append({"round": n, "found": len(issues), "fixed": len(fixed), "open": len(left)})
        if len(fixed) == len(issues):
            continue  # a last look to confirm
    pruned = audittrail.prune(ctx, req)["removed"]
    last = rounds[-1] if rounds else {}
    return {"path": rel, "rounds": rounds, "revision": audittrail.trail(ctx, req)["revision"], "clean": bool(last) and last.get("found") == 0, "rejected": rejected,
            "pruned": pruned, "elapsedS": round(time.monotonic() - started, 1)}


COMMANDS = {("studio", "report-audit"): run}
