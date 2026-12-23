"""The repair call of a stage's output (OpenSpec `plot-v2-only-workflow`, decision 77).

Before a stage's graph is built, code lists what is wrong with its output against the stage template (`plotgraph.problems`) and knows which task wrote each part. Each failing store is repaired by its
lead, with a model call and not with code: the lead gets the exact problems, its own text for the parts that failed, and the names the other stores hold so the fix fits them. The lead answers with the
corrected entries only; code puts them into the stored output, and the check runs again.

A store's lead is the person who made the plan its writers work from (the Character Lead for the character, psychology and relationship stores); a store with no plan is led by its own writer. A lead may end
its answer with `## Ask <store>` to say what it needs from another store; that store's lead is then called once, the same way. Rounds are limited to `ROUNDS`; what is still wrong after them stops the stage.
"""
from __future__ import annotations

import re

from . import planning, plotgraph, plottemplates, studioprojects

ROUNDS = 1
SYSTEM = ("You are {who}, {role}. You lead the {store} part of the story's knowledge, and you correct your own part when code finds problems in it. "
          "Answer only with the corrected entries in the layout asked for, no other text.")


# ---- who leads a store
def _tasks(p) -> dict[str, dict]:
    return {t["id"]: t for t in [*p.rows("Archive"), *p.rows("Backlog")]}


def lead_task(tasks: dict[str, dict], t: dict) -> dict:
    """The plan task a writer worked from (a model step with no output template, found through what the writer waits for); the writer's own task when it has no plan."""
    seen, todo = set(), [t]
    while todo:
        cur = todo.pop(0)
        for dep in str(cur.get("depends_on") or "").split(";"):
            d = tasks.get(dep)
            if not d or dep in seen:
                continue
            seen.add(dep)
            if d.get("runtimes") == "deterministic":
                continue
            if d.get("output_template"):
                todo.append(d)
            else:
                return d
    return t


def _label(d: dict) -> str:
    """The store of a document by its template name: "Plot: Bible, location" is the `Bible, location` store."""
    return str(d.get("template") or d["stage"]).removeprefix("Plot: ")


# ---- the text of an output as sections and entries
def _split(text: str) -> list[dict]:
    """`[{title, lines, entries: [{title, lines}]}]`: the lines before the first `##` belong to a section with no title. `###` opens an entry; deeper headings stay inside it."""
    secs = [{"title": "", "lines": [], "entries": []}]
    for line in text.replace("\r\n", "\n").split("\n"):
        h2, h3 = re.match(r"^##\s+(.+?)\s*$", line), re.match(r"^###\s+(.+?)\s*$", line)
        if h2 and not line.startswith("###"):
            secs.append({"title": h2[1], "lines": [line], "entries": []})
        elif h3 and not line.startswith("####"):
            secs[-1]["entries"].append({"title": h3[1], "lines": [line]})
        elif secs[-1]["entries"]:
            secs[-1]["entries"][-1]["lines"].append(line)
        else:
            secs[-1]["lines"].append(line)
    return secs


def _join(secs: list[dict]) -> str:
    out = []
    for s in secs:
        out += s["lines"]
        for e in s["entries"]:
            out += e["lines"]
    return "\n".join(out).strip() + "\n"


def _key(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def merge(text: str, fix: str) -> tuple[str, int]:
    """The corrected entries of `fix` put into `text`: an entry with the same heading is replaced, a new one is added, one whose body is the single word `remove` is dropped. Returns the text and how
    many entries changed."""
    secs, changed = _split(text), 0
    for fs in _split(fix):
        if not fs["title"] or _key(fs["title"]) == "ask" or _key(fs["title"]).startswith("ask "):
            continue
        sec = next((s for s in secs if s["title"] and _key(s["title"]) == _key(fs["title"])), None)
        if sec is None:
            sec = {"title": fs["title"], "lines": [fs["lines"][0], ""], "entries": []}
            secs.append(sec)
        for fe in fs["entries"]:
            body = [x for x in fe["lines"][1:] if x.strip()]
            old = next((e for e in sec["entries"] if _key(e["title"]) == _key(fe["title"])), None)
            if len(body) == 1 and body[0].strip().lower().strip(".`") == "remove":
                if old:
                    sec["entries"].remove(old)
                    changed += 1
                continue
            lines = [*fe["lines"], ""]
            if old:
                old["lines"] = lines
            else:
                sec["entries"].append({"title": fe["title"], "lines": lines})
            changed += 1
    return _join(secs), changed


def _asks(reply: str) -> list[tuple[str, str]]:
    """The `## Ask <store>` parts of an answer: (store, what is needed)."""
    out = []
    for m in re.finditer(r"(?ms)^##\s+Ask\s+(.+?)\s*$(.*?)(?=^##\s|\Z)", reply):
        out.append((m[1].strip(), m[2].strip()))
    return out


def _clean(reply: str) -> str:
    """A model sometimes wraps its answer in a code fence or begins with a sentence: the answer is what starts at the first `##`."""
    reply = re.sub(r"(?m)^```[a-z]*\s*$", "", reply)
    i = re.search(r"(?m)^##\s", reply)
    return reply[i.start():] if i else ""


# ---- the call
def _problem_lines(errs: list[dict]) -> str:
    return plottemplates.correction_request([{k: e.get(k, "") for k in ("section", "entity", "field", "message")} for e in errs])


def _failing_text(d: dict, errs: list[dict]) -> str:
    """The current text of the entries that have problems; a problem of the whole section (an entry is missing) has none."""
    names = {_key(e["entity"]) for e in errs if e.get("entity")}
    out = []
    for s in _split(d["text"]):
        for e in s["entries"]:
            if any(n and n in _key(e["title"]) for n in names):
                out += [f"## {s['title']}", *e["lines"]]
    return "\n".join(out).strip() or "(nothing yet: the entries are missing)"


def _field_hints(d: dict, errs: list[dict]) -> str:
    """What each failing field must hold, in the template's own words, so the lead is not left to guess from a field's name (a field called `carries` is not what the lead may think it is)."""
    secs = {s["id"]: s for s in ((d.get("contract") or {}).get("template") or {}).get("sections", [])}
    seen, out = set(), []
    for e in errs:
        f = (secs.get(e.get("section", "")) or {}).get("fields", {}).get(e.get("field", ""))
        if f and (e["section"], e["field"]) not in seen:
            seen.add((e["section"], e["field"]))
            out.append(f"- {e['field']}: {f.get('hint', '')}")
    return "\n".join(out)


def _others(docs: list[dict], me: dict) -> str:
    lines = []
    for d in docs:
        if d is me:
            continue
        names = [e["title"] for s in _split(d["text"]) for e in s["entries"]]
        if names:
            lines.append(f"- {_label(d)}: " + "; ".join(names))
    return "\n".join(lines) or "- (nothing else yet)"


def _ask_model(ctx, task: dict, system: str, user: str, tag: str) -> str:
    from . import plotv2

    return plotv2._ask(ctx, str(task.get("runtimes") or "").split(";")[0], str(task.get("model") or ""), system, user, tag)


def _person(team: dict[str, dict], t: dict) -> tuple[str, str]:
    e = team.get(t.get("assignee_id", ""), {})
    return e.get("name") or t.get("assignee_id", "the lead"), e.get("project_role") or "the lead"


def _save(ctx, p, d: dict, text: str, who: str) -> None:
    studioprojects.artifact_save(ctx, {"projectId": p.id, "taskId": d["taskId"], "path": d["artifact"], "reason": f"repaired on the call of {who}: code found problems against the template", "content": text})
    d["text"] = text


def _store_lead_call(ctx, p, stage: str, docs: list[dict], d: dict, errs: list[dict], tasks: dict, team: dict, extra: str = "") -> tuple[str, str]:
    """One call to the lead of the store `d`. Returns the lead's name and its answer (cleaned)."""
    writer = tasks[d["taskId"]]
    lead = lead_task(tasks, writer)
    who, role = _person(team, lead)
    refs = "\n".join(f"- {k}: {v}" for k, v in (d.get("contract") or {}).get("refSyntax", {}).items())
    head = (f"Code checked the {stage} output against its template and found problems in your part, {_label(d)}.\n\n{_problem_lines(errs)}\n\nYour text for the entries that have problems:\n{_failing_text(d, errs)}"
            + (f"\n\nWhat these fields must hold:\n{_field_hints(d, errs)}" if _field_hints(d, errs) else "")
            if errs else f"Another lead needs a change in your part, {_label(d)}, of the {stage} output.\n\nYour part as it is:\n{d['text'][:6000]}")
    user = (head + "\n\n"
            f"What the other parts of {stage} hold, so your fix fits them:\n{_others(docs, d)}\n\n"
            + (f"{extra}\n\n" if extra else "") +
            "Give only the corrected entries, in the same layout as your text: `## <section>`, then `### <entry name>`, then one `field: value` line for each field. Every entry you give must have all its required fields.\n"
            "Every entry named in the problems must be corrected or dropped: do not leave it as it is, and do not add a second entry to stand in for it. Keep its `###` heading and correct the field.\n"
            "To drop an entry that should not exist, give its `###` heading and the single line `remove`.\n"
            f"A field that names another entry must be that entry's exact name from the lists above, and must match its pattern:\n{refs}\n"
            "If your fix needs another part to change, end with `## Ask <store>` and one short paragraph saying what you need there, naming the store as it is written above; do not change that part yourself.")
    reply = _ask_model(ctx, lead, SYSTEM.format(who=who, role=role, store=_label(d)), user, f"repair-{p.id}")
    return who, _clean(reply)


def repair(ctx, p, stage: str, docs: list[dict]) -> list[str]:
    """Repairs the stage's documents in place for up to `ROUNDS` rounds. Returns what was done, a line each; the documents hold the corrected text."""
    notes: list[str] = []
    by_task = {d["taskId"]: d for d in docs if d.get("taskId")}
    sections_of = {r["name"]: {s["id"] for s in r["data"]["sections"]} for r in plottemplates._plot_rows(ctx, p.id)}
    for _ in range(ROUNDS):
        errs = plotgraph.problems(docs)
        if not errs:
            break
        groups: dict[str, list[dict]] = {}
        for e in errs:
            tid = e["taskId"] or next((d["taskId"] for d in docs if d.get("taskId") and e["section"] in sections_of.get(d.get("template", ""), set())), "")
            if tid in by_task:
                groups.setdefault(tid, []).append(e)
        if not groups:
            break
        tasks, team = _tasks(p), {e["id"]: e for e in planning._team(ctx, p)}
        for tid, es in groups.items():
            d = by_task[tid]
            who, reply = _store_lead_call(ctx, p, stage, docs, d, es, tasks, team)
            text, n = merge(d["text"], reply)
            if n:
                _save(ctx, p, d, text, who)
                notes.append(f"{_label(d)}: {who} corrected {n} entries")
            else:
                notes.append(f"{_label(d)}: {who} gave no usable correction")
            for store, need in _asks(reply):  # one call to the other store's lead, from what the first asked for
                other = next((x for x in docs if x.get("taskId") and _key(store) in _key(_label(x))), None)
                if other is None or other is d:
                    continue
                who2, reply2 = _store_lead_call(ctx, p, stage, docs, other, [], tasks, team, f"{who} (lead of {_label(d)}) asks of your part:\n{need}")
                text2, n2 = merge(other["text"], reply2)
                if n2:
                    _save(ctx, p, other, text2, who2)
                    notes.append(f"{_label(other)}: {who2} corrected {n2} entries on the request of {who}")
    return notes


# ---- the graph's own checks (after the graph is built): the lead of the layer that wrote the part is called, once
def _doc_with(docs: list[dict], title: str) -> dict | None:
    k = _key(title.split("#")[0])
    return next((d for d in docs if d.get("taskId") and any(_key(e["title"]) == k for sec in _split(d["text"]) for e in sec["entries"])), None)


def graph_problems(stage: str, docs: list[dict], g, ck: dict) -> tuple[dict[str, list[dict]], dict[str, list[str]]]:
    """What the graph checks found that the lead of this stage can correct: `entries` (a problem in an entry of a document: by document) and `needs` (a gap no one entry holds, said in words: by
    document). A gap of a later layer waits for that layer's stage; an unknown name is put to the lead too (it corrects it, or leaves it and the name is approved for the project)."""
    entries: dict[str, list[dict]] = {}
    needs: dict[str, list[str]] = {}
    for x in ck.get("expansionGaps", []):
        if x["layer"] != stage:
            continue
        d = next((d for d in docs if d.get("taskId") and stage.lower() in _label(d).lower()), None)
        if d:
            needs.setdefault(d["taskId"], []).append(x["message"])
    for x in ck.get("temporal", {}).get("errors", []):
        node = g.nodes.get(x["node"])
        d = _doc_with(docs, node["title"]) if node and node["stage"] == stage else None
        if d:
            entries.setdefault(d["taskId"], []).append({"section": "", "entity": g.nodes[x["node"]]["title"].split("#")[0], "field": "", "message": x["message"]})
    for x in ck.get("unknownNames", []):
        node = g.nodes.get(x["node"])
        d = _doc_with(docs, node["title"]) if node and node["stage"] == stage else None
        if d:
            from . import plotregistry

            entries.setdefault(d["taskId"], []).append({"section": "", "entity": node["title"].split("#")[0], "field": "", "message":
                f"'{x['name']}' is not in the list of {x['registry']} ({', '.join(sorted(plotregistry.known(None, x['registry'])))}). Use one of them, or leave it as it is if the story needs a new name"})
    return entries, needs


def repair_graph(ctx, p, stage: str, docs: list[dict], g, ck: dict) -> list[str]:
    """One round of corrections for `graph_problems`. Returns what was done; the documents hold the corrected text (the caller builds the graph again when it is not empty)."""
    entries, needs = graph_problems(stage, docs, g, ck)
    if not entries and not needs:
        return []
    tasks, team = _tasks(p), {e["id"]: e for e in planning._team(ctx, p)}
    by_task = {d["taskId"]: d for d in docs if d.get("taskId")}
    notes: list[str] = []
    for tid in [*entries, *(t for t in needs if t not in entries)]:
        d = by_task[tid]
        extra = ("The graph checks found these gaps, which no single entry holds. Correct or add the entries that close them:\n" + "\n".join(f"- {m}" for m in needs.get(tid, []))) if needs.get(tid) else ""
        who, reply = _store_lead_call(ctx, p, stage, docs, d, entries.get(tid, []), tasks, team, extra)
        text, n = merge(d["text"], reply)
        if n:
            _save(ctx, p, d, text, who)
            notes.append(f"{_label(d)}: {who} corrected {n} entries after the graph checks")
        else:
            notes.append(f"{_label(d)}: {who} gave no usable correction after the graph checks")
    return notes
