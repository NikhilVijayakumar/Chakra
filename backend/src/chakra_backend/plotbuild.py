"""The project stores fill themselves (spec `plot-knowledge-ui`): after a stage's implementation, after a QA round, after an audit round, the stage's outputs are read and `plotstores.build` makes one
new global version. A failure is written to `projects/<id>/plot/store-errors.json` and never stops the work. Only projects with plot settings are built."""
from __future__ import annotations

import time

from . import plotsettings, plotstores, records, studio, studioprojects, vfs

SKIP = ("qa_check", "qa_review", "qa_signoff", "audit", "audit_report", "consult", "consult_up", "plan", "plan_final", "plan_approval", "fix", "correction", "verification")


def collect(ctx, p, stage_id: str) -> list[dict]:
    """The finished outputs of the writing tasks of a stage, as `{stage, text}`. A task writes stage output when its step has an output template: a plan, a QA review and an audit have none, so they are not read as entries."""
    names = {s["id"]: s["name"] for s in studio._rows(ctx, "stages")}
    docs = []
    for t in sorted([*p.rows("Archive"), *p.rows("Backlog")], key=lambda t: t["id"]):
        if t.get("stage") != stage_id or t.get("kind", "") in SKIP or t["status"] != "done" or not t.get("output_ref") or t.get("runtimes") == "deterministic" or not t.get("output_template"):  # a code step's report is not stage output
            continue
        me = {"projectId": p.id, "actorId": t["assignee_id"]}
        try:
            text = studioprojects.artifact_read(ctx, me | {"path": t["output_ref"]})["content"]
        except Exception:  # an output that cannot be read now is left out of this version
            continue
        doc = {"stage": names.get(stage_id, stage_id), "text": text, "step": (str(t.get("title") or "").rsplit(":", 1)[-1].split() or [""])[-1].lower()}  # "Chapters: hook" is the `hook` step
        doc |= {"artifact": t["output_ref"], "taskId": t["id"], "template": t["output_template"]}  # the ledger names the file a section came from, so a patch can find it
        docs.append(doc)
    return docs


def refresh(ctx, p, stage_id: str, phase: str) -> dict | None:
    """A new version of the stores from one stage's outputs. Returns the build summary, `{error}`, or None when the project is not an agile plot project or the stage has no output yet."""
    if not plotsettings.get(ctx, p.id):
        return None
    name = next((s["name"] for s in studio._rows(ctx, "stages") if s["id"] == stage_id), stage_id or "Project")
    try:
        docs = collect(ctx, p, stage_id)
        if not docs:
            return None
        return plotstores.build(ctx, {"projectId": p.id, "stage": name, "phase": phase, "documents": docs, "actor": "plotbuild"})
    except Exception as e:
        path = f"projects/{p.id}/plot/store-errors.json"
        vfs.write_json(ctx, path, [*vfs.read_json(ctx, path, []), {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "stage": name, "phase": phase, "error": str(e)[:500]}])
        return {"error": str(e)[:500]}


def refresh_cmd(ctx, req: dict) -> dict:
    """`{projectId, stage?, phase?}`: build now. Without `stage`, every stage that has output is built in order, each as phase `implementation`."""
    p = studioprojects._p(ctx, req, manager=True, write=False)
    if not plotsettings.get(ctx, p.id):
        return {"built": [], "skipped": "this project does not use the agile plot workflow"}
    stages = [str(req["stage"])] if req.get("stage") else list(dict.fromkeys(t["stage"] for t in [*p.rows("Archive"), *p.rows("Backlog")] if t.get("stage")))
    phase = str(req.get("phase") or "implementation")
    return {"built": [{"stage": s, "result": refresh(ctx, p, s, phase)} for s in stages]}


def errors(ctx, req: dict) -> dict:
    return {"errors": vfs.read_json(ctx, f"projects/{records.text(req, 'projectId', required=True)}/plot/store-errors.json", [])}


COMMANDS = {("studio", "plot-store-refresh"): refresh_cmd, ("studio", "plot-store-errors"): errors}
