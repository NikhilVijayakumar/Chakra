"""`chakra ask`: a read-only, plain-text way for an AI employee (a harness that can run commands) to look things up about its project.

What it may ask is its toolset (toolsets.py), so `ask help` lists only those tools. Answers are short lines, capped. Nothing is written and no model is called.
The brief tells the employee its project and task; they default from CHAKRA_PROJECT and CHAKRA_TASK (cli.ask_main).
"""
from __future__ import annotations

import re

from . import graph, graph_analysis, handover, plotask, plotsettings, policy, studio, studioprojects, toolsets, tools
from .errors import ChakraError

CAP = 6000
OUTPUT_DEFAULT, OUTPUT_MAX = 3000, 8000


def _cut(text: str, n: int = CAP) -> str:
    return text if len(text) <= n else text[:n].rsplit("\n", 1)[0] + "\n... (cut; ask for less, or give a narrower question)"


def _help(ctx, p, task, role, rs, by) -> str:
    lines = [f"Project {p.id}" + (f", task {task['id']}" if task else "") + (f" ({role['name']})" if role else "") + ". Ask with: chakra ask <what> [words]", ""]
    lines += [f"  {n}: {by[n].get('description', n)}" for n in rs["tools"] if n in by]
    lines += ["  search <text>: find tasks and outputs of this project by name", "  output <task id> [chars]: read one earlier output (first 3000 characters by default)"]
    lines += [f"  analyse {g}: structure checks of the whole company ({g})" for g in rs["analyses"]]
    if plotsettings.get(ctx, p.id):
        from . import plotask2

        lines += plotask.help_lines(plotask2.is_v2(ctx, p))
    lines += ["  help: this list"]
    return "\n".join(lines)


def _search(sctx, p, rs, text: str) -> str:
    g = graph._g(sctx, {"projectId": p.id}, company=rs["scope"] == "company")
    found = [n for n in g.node.values() if text and text.lower() in n["label"].lower()][:25]
    return "\n".join(f"- {n['kind']} {n['id'].split('/')[-1] if n['kind'] != 'employee' else n['id']}: {n['label']} ({n['state']})" for n in found) or "nothing found"


def _output(sctx, p, task_id: str, chars: int) -> str:
    t = studioprojects._own_task(p, task_id)
    if not t.get("output_ref"):
        return f"task {task_id} ({t['title']}) has no output yet"
    text = studioprojects.artifact_read(sctx, {"projectId": p.id, "path": t["output_ref"]})["content"]
    return f"{t['title']} ({t['output_ref']}):\n" + _cut(text, min(max(chars, 200), OUTPUT_MAX))


def _analyse(sctx, p, group: str) -> str:
    out = []
    for a in graph_analysis.run(sctx, {"group": group, "projectId": p.id})["analyses"]:
        head = f"{a['name']}: " + (f"{a['matching']} of {a['groups']}" if "groups" in a else str(a.get("value", "")))
        out.append(head + "".join(f"\n  - {i.get('label') or i['id']} {i.get('note') or i['value']}" for i in a["items"][:6]))
    return "\n".join(out) or "nothing found"


def run(ctx, req: dict) -> dict:
    """`{verb, args?, projectId, taskId?}`: the answer as `{text}`."""
    sctx = handover._ctxs(ctx)[0]
    verb, args = str(req.get("verb") or "help").strip().lower(), [str(a) for a in (req.get("args") or [])]
    pid = str(req.get("projectId") or "")
    if not pid:
        raise ChakraError("validation_failed", "which project? give --project, or set CHAKRA_PROJECT")
    p = studioprojects._p(sctx, {"projectId": pid}, write=False)
    task = studioprojects._own_task(p, str(req["taskId"])) if req.get("taskId") else None
    role = None
    if task and task.get("assignee_id"):
        emp = studio._get(sctx, "virtual_employees", task["assignee_id"], "employee")
        role = studio._get(sctx, "role_templates", emp["role_template_id"], "role template")
    rs = toolsets.resolve(sctx, task, role)
    by = {r["name"]: r["data"] for r in policy.rows(studio.studio_db(sctx), "tool")}
    if verb == "tool" and args:
        verb, args = args[0].lower(), args[1:]
    if verb == "help":
        text = _help(ctx, p, task, role, rs, by)
    elif verb == "search":
        text = _search(sctx, p, rs, " ".join(args))
    elif verb == "output":
        text = _output(sctx, p, args[0] if args else "", int(args[1]) if len(args) > 1 and args[1].isdigit() else OUTPUT_DEFAULT)
    elif verb in ("analyse", "analyze"):
        group = args[0] if args else ""
        if group not in rs["analyses"]:
            raise ChakraError("forbidden", "that analysis is not part of your tools: `chakra ask help` lists what you may ask")
        text = _analyse(sctx, p, group)
    elif verb in plotask.VERBS and plotsettings.get(sctx, p.id):
        text = plotask.run(sctx, p, task, verb, args, role["name"] if role else "")
    elif verb in rs["tools"] and verb in by:
        text = tools.run(sctx, p, by[verb], task) or "nothing to report"
    else:
        raise ChakraError("not_found", f"'{verb}' is not one of your tools: `chakra ask help` lists what you may ask")
    return {"text": _cut(re.sub(r"[ \t]+\n", "\n", text))}


COMMANDS = {("ask", "run"): run}
