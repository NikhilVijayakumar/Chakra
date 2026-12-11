"""Benchmarking a plot, on request: other models judge it, and the models that wrote plots are ranked per genre.

A judge is one harness and model. It scores each finished output of the plot against the same rubric, one output per call so the app can show
progress and stop. Three rules keep the ranking fair:

- the writer is ranked on what it generated first; the text after QA and audit fixes is scored apart (`afterScore`);
- a model's score of its own plot is shown but not counted;
- judging again replaces that judge's score, so no judge counts twice.

A plot's score is the mean of the counted judges that scored every output. The record is `projects/<id>/benchmark.json`.
"""
from __future__ import annotations

import hashlib
import json
import re
import tempfile
from pathlib import Path

from . import delivery, harness, lmstudio, modellist, qa, studio, studioprojects, vfs
from .errors import ChakraError

JUDGES = (lmstudio.RUNTIME, *harness.HARNESSES)
RUBRIC = (("follows the task", 20, "Is everything asked for there?"),
          ("follows the plan", 25, "Does it carry out the plan and earlier work it was given, without contradicting them?"),
          ("originality", 20, "Is it free of the predictable choice?"),
          ("genre", 20, "Is the pressure of this genre ({genre}) present and earned?"),
          ("quality", 15, "Is it precise and well made?"))
FIX = re.compile(r"^(audit fix|verified correction|qa rework)", re.I)  # the reason a version saved by a fix carries
MAX_TEXT = 20000


def _file(p) -> str:
    return f"projects/{p.id}/benchmark.json"


def _genre(ctx, p) -> str:
    div = studio._get(ctx, "divisions", p.row["division_id"], "division")
    return studio._get(ctx, "genre_packs", div["genre_pack_id"], "genre pack")["name"]


def _outputs(ctx, p) -> list[dict]:
    """The finished writing of the plot (not plans, checks or fixes), each with the version first generated and the latest one."""
    tasks = {t["id"]: t for t in [*p.rows("Archive"), *p.rows("Backlog")]}
    out = []
    for t in sorted(tasks.values(), key=lambda t: int(re.sub(r"\D", "", t["id"]) or 0)):
        if t.get("kind") or t["status"] != "done" or not t.get("output_ref"):
            continue
        rows = ctx.db.execute("SELECT version, body, reason FROM artifact_versions WHERE project_id=? AND path=?", (p.id, t["output_ref"])).fetchall()
        rows = sorted(rows, key=lambda r: int(r["version"]))
        if not rows:
            continue
        fixed = next((i for i, r in enumerate(rows) if FIX.match(r["reason"] or "")), len(rows))
        out.append({"task": t, "first": rows[max(0, fixed - 1)], "last": rows[-1]})
    return out


def _writer(p, outputs: list[dict]) -> dict:
    """Who generated the plot: the harness and model of the first finished run of most outputs."""
    first: dict = {}
    for w in p.rows("WorkLog"):
        if w["outcome"] == "success":
            first.setdefault(w["task_id"], (w["runtime"], w["model"]))
    made = [first[o["task"]["id"]] for o in outputs if o["task"]["id"] in first]
    if not made:
        return {"harness": "", "model": "", "mixed": False}
    top = max(sorted(set(made)), key=made.count)
    return {"harness": top[0], "model": top[1], "mixed": len(set(made)) > 1}


def _sha(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def _mean(xs: list) -> float | None:
    return round(sum(xs) / len(xs), 1) if xs else None


def _summary(ctx, p) -> dict:
    outputs = _outputs(ctx, p)
    writer = _writer(p, outputs)
    judges = []
    for key, j in vfs.read_json(ctx, _file(p), {}).items():
        done = [(o, got) for o in outputs if (got := j["outputs"].get(o["task"]["id"])) and got["hash"] == _sha(o["first"]["body"])]
        after = [got.get("after", got) if _sha(o["last"]["body"]) != got["hash"] else got for o, got in done]
        judges.append({"key": key, "harness": j["harness"], "model": j["model"], "at": j["at"], "done": len(done), "total": len(outputs),
                       "complete": bool(outputs) and len(done) == len(outputs), "self": bool(writer["model"]) and j["model"].lower() == writer["model"].lower(),
                       "score": _mean([got["score"] for _, got in done]), "afterScore": _mean([a["score"] for a in after])})
    counted = [j for j in judges if j["complete"] and not j["self"]]
    return {"writer": writer, "outputs": outputs, "judges": judges, "score": _mean([j["score"] for j in counted]), "afterScore": _mean([j["afterScore"] for j in counted])}


def plot(ctx, req: dict) -> dict:
    """`{projectId}`: the plot's writer, its judges, its score, and what each judge said about each output."""
    studioprojects._actor(ctx, req)
    p = studioprojects._p(ctx, req, write=False)
    s = _summary(ctx, p)
    record = vfs.read_json(ctx, _file(p), {})
    stages = {x["id"]: x["name"] for x in studio._rows(ctx, "stages")}
    outputs = [{"taskId": (t := o["task"])["id"], "title": t["title"], "stage": stages.get(t.get("stage", ""), ""), "changed": o["first"]["body"] != o["last"]["body"],
                "judgements": [{"judge": key} | j["outputs"][t["id"]] for key, j in record.items() if t["id"] in j["outputs"]]} for o in s["outputs"]]
    return {"genre": _genre(ctx, p), "writer": s["writer"], "judges": s["judges"], "score": s["score"], "afterScore": s["afterScore"], "outputs": outputs}


def _ask(ctx, runtime: str, model: str, prompt: str, work: str) -> tuple[str, str]:
    """(answer, the model that gave it)."""
    if runtime == lmstudio.RUNTIME:
        base = str(ctx.settings.get("lmstudio_url") or lmstudio.DEFAULT_URL).rstrip("/")
        model = modellist.local_model(base, model or str(ctx.settings.get("lmstudio_model") or ""))
        if not model:
            raise ChakraError("validation_failed", f"no model: the local server at {base} is not answering")
        reply = lmstudio._post(f"{base}/chat/completions", {"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0}, float(ctx.settings.get("lmstudio_timeout") or 900))
        return ((reply.get("choices") or [{}])[0].get("message") or {}).get("content") or "", reply.get("model") or model
    res = harness.execute(runtime, prompt, model, Path(tempfile.gettempdir()) / "chakra-harness" / work, 900)
    return res["answer"], res["model"] or model or runtime


def _score(answer: str) -> tuple[float, dict, list[str]]:
    found = re.search(r"\{.*\}", answer, re.S)
    try:
        data = json.loads(found.group(0)) if found else {}
        marks = {name: min(10.0, max(0.0, float(data["scores"][name]))) for name, _, _ in RUBRIC}
    except (ValueError, KeyError, TypeError) as e:
        raise ChakraError("runtime_error", "the judge did not answer with a score for every criterion") from e
    defects = [str(x)[:500] for x in data.get("defects", []) if x][:12] if isinstance(data.get("defects"), list) else []
    return round(sum(marks[name] * weight for name, weight, _ in RUBRIC) / 10, 1), marks, defects


def judge(ctx, req: dict) -> dict:
    """`{projectId, taskId, harness, model?}`: one judge scores one output: as first generated, and as it is now when fixes changed it."""
    studio._owner(ctx, req)
    p = studioprojects._p(ctx, req, manager=True, write=False)
    runtime = studio._one_of(studio._t(req, "harness", required=True), JUDGES, "harness")
    wanted = studio._t(req, "model", limit=120) or modellist.terminal_model(runtime)
    item = next((o for o in _outputs(ctx, p) if o["task"]["id"] == req.get("taskId")), None)
    if not item:
        raise ChakraError("validation_failed", "that task has no finished writing to judge")
    task, genre = item["task"], _genre(ctx, p)
    run = qa._latest_run(ctx, p, task["id"]) or {}
    asked = run.get("user") or f"{task['title']}\n{task.get('objective', '')}\n{task.get('inputs', '')}"

    def one(text: str) -> tuple[str, dict]:
        prompt = "\n\n".join([
            "You are a judge. Score one anonymous piece of work. 5 is competent but predictable; 9 or more is exceptional. Judge only what is written. Use no tools.",
            f"# What the writer was given and asked\n{asked[:MAX_TEXT]}",
            f"# The answer\n{text[:MAX_TEXT]}",
            "# Criteria (0-10 each)\n" + "\n".join(f"- {n}: {q.format(genre=genre)}" for n, _, q in RUBRIC),
            '# Reply with JSON only\n{"scores": {' + ", ".join(f'"{n}": 0' for n, _, _ in RUBRIC) + '}, "defects": ["what is wrong -> one fix"]}'])
        answer, used = _ask(ctx, runtime, wanted, prompt, f"{p.id}-{task['id']}-judge")
        score, marks, defects = _score(answer)
        return used, {"score": score, "marks": marks, "defects": defects}

    used, got = one(item["first"]["body"])
    got["hash"] = _sha(item["first"]["body"])
    if item["last"]["body"] != item["first"]["body"]:
        got["after"] = one(item["last"]["body"])[1]
    record = vfs.read_json(ctx, _file(p), {})
    key = f"{runtime}|{wanted}"
    entry = record.setdefault(key, {"harness": runtime, "model": used, "outputs": {}})
    entry |= {"model": used, "at": qa._now()}
    entry["outputs"][task["id"]] = got
    vfs.write_json(ctx, _file(p), record)
    return {"taskId": task["id"], "judge": key, "model": used, "score": got["score"]}


def improve(ctx, req: dict) -> dict:
    """`{projectId, taskId, judge}`: send what a judge found wrong in an output back to its writer, as a correction that "Run all" does and verifies."""
    studio._owner(ctx, req)
    p = studioprojects._p(ctx, req, manager=True)
    task = studioprojects._own_task(p, req.get("taskId"))
    entry = vfs.read_json(ctx, _file(p), {}).get(str(req.get("judge")), {})
    got = entry.get("outputs", {}).get(task["id"])
    got = (got or {}).get("after", got)
    if not got or not got["defects"]:
        raise ChakraError("validation_failed", "that judge found nothing to correct in this output")
    base = {k: req[k] for k in ("appId", "actorId") if k in req}
    note = qa.feedback_add(ctx, base | {"employeeId": task["assignee_id"], "projectId": p.id, "taskId": task["id"], "source": "audit", "category": "quality",
                                       "author": f"benchmark judge {entry['harness']} {entry['model']}"[:200], "text": "\n".join(f"- {d}" for d in got["defects"])[:2000]})["feedback"]
    return delivery.feedback_correct(ctx, base | {"projectId": p.id, "feedbackId": note["id"]})


def leaderboard(ctx, req: dict) -> dict:
    """`{}`: per genre, the writers (harness and model) by the mean score of their benchmarked plots, with the number of plots."""
    genres: dict = {}
    base = {k: req[k] for k in ("appId", "actorId") if k in req}
    for row in studioprojects.project_list(ctx, base)["projects"]:
        p = studioprojects._p(ctx, base | {"projectId": row["id"]}, write=False)
        if not vfs.read_json(ctx, _file(p), {}):
            continue
        s = _summary(ctx, p)
        if s["score"] is None:
            continue
        w = s["writer"]
        genres.setdefault(_genre(ctx, p), {}).setdefault((w["harness"], w["model"]), []).append(
            {"projectId": p.id, "name": row["name"], "score": s["score"], "afterScore": s["afterScore"], "mixed": w["mixed"],
             "judges": sum(j["complete"] and not j["self"] for j in s["judges"])})
    out = []
    for genre, writers in sorted(genres.items()):
        ranked = sorted(({"harness": h, "model": m, "plots": len(items), "score": _mean([i["score"] for i in items]), "afterScore": _mean([i["afterScore"] for i in items]), "items": items}
                         for (h, m), items in writers.items()), key=lambda r: (-r["score"], -r["plots"]))
        out.append({"genre": genre, "writers": [{"rank": n} | r for n, r in enumerate(ranked, 1)]})
    return {"genres": out}


COMMANDS = {("studio", "benchmark-plot"): plot, ("studio", "benchmark-judge"): judge, ("studio", "benchmark-improve"): improve, ("studio", "benchmark-leaderboard"): leaderboard}
