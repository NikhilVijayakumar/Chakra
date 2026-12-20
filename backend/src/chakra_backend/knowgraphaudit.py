"""The graph audit, a story of the company's knowledge project in Yojana (`knowledge.graph-audit`), so who did what and when is kept like any other work.

A model, other than the one that made the knowledge (the company's *audit* harness and model, `knowledge.flow-choose`), reads the nodes the workflow wrote, with the data they were made from and what
the deterministic analysis found, says for each whether it is ok, weak or bad, and the weak and bad ones are rewritten. It can be started at any time, for the company or for one story's nodes.

    analyse  (code)   the graph's own numbers before: orphans, broken links, nodes with no explanation or owner...
    plan     (owner)  what to look for, from that analysis
    audit    (auditor) one task for each batch of nodes: ok, weak or bad, with the fix for a weak or bad one
    fix      (code)   the fixes are written into the graph; the old text of every node stays under `overrides/`, so what was there first and what the audit changed are both kept
    verify   (owner)  reads each changed node again and says PASS or FAIL
    close    (code)   the analysis again, after; the result is kept for the Analysis tab. A node that fails verification keeps its fix and is marked failed: nothing is rolled back.

The tasks run with `knowledge.flow-run` like any knowledge story. Nothing is published. Never from the background service.
"""
from __future__ import annotations

import json
import re
import time

from . import harness, knowdata, knowflow, knowgraph, projects, records, stores, studio, studioprojects, workflows
from .errors import ChakraError

KIND = "knowgraphaudit"
MAX_NODES, BATCH = 30, 5  # nodes one audit takes; nodes in one audit task
NODE_CHARS, DATA_CHARS, AFTER_CHARS = 4_000, 8_000, 1_200
COUNTS = ("orphans", "unconnected", "brokenLinks", "emptyIndexes", "noExplanation", "wideIndexes")
GUIDE = {
    "plan": ("Read the analysis of the graph. Write the audit plan in under 300 words: what is wrong or suspect, what to check in each node (accurate to its data, complete for its title, clear, "
             "a real explanation, links that point at nodes that exist, not contradicting its parent), and what to fix first."),
    "audit": ("Audit the nodes in the brief against the DATA and the plan; use only what is given and do not fill gaps from your own knowledge. For each node say ok, weak or bad. For a weak or bad one "
              "give `fix`: only the fields to change, from title, summary, body (the whole new text), tier (short, normal or deep) and links (the whole new list of {rel, to}). Remove what the DATA does not "
              "support and say plainly what is missing instead of inventing it. An ok node has no fix. Answer with ONLY one JSON object: "
              '{"nodes":[{"id":"<id>","state":"ok|weak|bad","note":"<why>","fix":{"summary":"..."}|null}]}'),
    "verify": ("Each node in the brief was rewritten by the audit. Read its `before` and `after`, and the audit's note. Say PASS if the fix did what the note asked and says nothing that was not already "
               "in `before` or given by the note; FAIL otherwise, with the reason. Answer with ONLY one JSON object: "
               '{"nodes":[{"id":"<id>","verdict":"PASS|FAIL","note":"<why>"}],"summary":"<two sentences>"}'),
    "code": "Plain code does this step; it uses no model.",
}


def _counts(a: dict) -> dict:
    return {**{k: len(a[k]) for k in COUNTS}, "noOwner": a["noOwner"], "nodes": a["total"], "links": a["links"], "parts": a["parts"]["count"]}


def _problems(a: dict) -> dict[str, list[str]]:
    """What the analysis found, by node."""
    out: dict[str, list[str]] = {}
    add = lambda i, text: out.setdefault(str(i), []).append(text)  # noqa: E731
    for x in a["orphans"]:
        add(x["id"], f"its parent '{x['parent']}' does not exist")
    for x in a["unconnected"]:
        add(x["id"], "nothing connects to it")
    for x in a["brokenLinks"]:
        add(x["src"], f"it links ({x['rel']}) to '{x['dst']}', which does not exist")
    for x in a["emptyIndexes"]:
        add(x["id"], "it is an index with nothing under it")
    for x in a["noExplanation"]:
        add(x["id"], "its explanation (summary) is missing or too short")
    return out


def _data_of(ctx, runs: dict, source: str, seen: set[str]) -> str:
    """The data a story's knowledge was made from, once per story."""
    sid = source.removeprefix("story:")
    run = runs.get(sid)
    if not run or sid in seen:
        return ""
    seen.add(sid)
    try:
        docs = knowdata._docs(knowdata._folder(ctx, run["store"]) / "data")
    except ChakraError:
        return ""
    text = "".join(f"\n### {d['title']}\n{d['body']}\n" for d in docs)
    return f"\nDATA of story {sid} ({run['title']}):{text[:DATA_CHARS]}" + ("\n(data cut)" if len(text) > DATA_CHARS else "")


def _material(ctx, folder, db, ids: list[str], problems: dict, runs: dict) -> str:
    """What the auditor reads for a batch: each node whole, its parent and links, what the analysis found, and the data of its story."""
    text, seen, sources = "", set(), []
    for id_ in ids:
        g = knowgraph._parse(folder / f"{id_}.md")
        up = db.execute("SELECT title, summary FROM node WHERE id=?", (g["parent"],)).fetchone()
        near = [f"{rel}>{dst}: {(db.execute('SELECT title FROM node WHERE id=?', (dst,)).fetchone() or ['(missing)'])[0]}" for rel, dst in g["links"]]
        text += (f"\n=== NODE {id_} ===\ntitle: {g['title']}\nkind: {g['kind']}  tier: {g['tier']}  owner: {g['owner'] or '(none)'}\nparent: {g['parent']}"
                 f"{' - ' + up['title'] + ': ' + up['summary'] if up else ''}\nlinks: {'; '.join(near) or '(none)'}\nsummary: {g['summary']}\nfound by the analysis: "
                 f"{'; '.join(problems.get(id_, [])) or 'nothing'}\nbody:\n{g['body'][:NODE_CHARS]}\n")
        sources.append(g["sources"])
    return "".join(_data_of(ctx, runs, x, seen) for x in dict.fromkeys(sources)) + "\n\nNODES:" + text


def start(ctx, req: dict) -> dict:
    """`{company, story?}`: add the audit of the company's written knowledge (of one story's nodes, if given) to its knowledge project, with its tasks. Nothing runs until `flow-run`."""
    actor = stores._writer(req)
    company = records.text(req, "company", required=True)
    s, base = studio.studio_ctx(ctx), knowflow._base(req)
    cfg = knowflow._config(ctx, company)
    old = next((r for r in records.rows(ctx, knowflow.RUN) if r["app"] == company and r["kind"] == "audit" and r["status"] in (*knowflow.OPEN, "stopped")), None)
    if old:  # one audit at a time: run the one that is open
        return {"run": old}
    folder = knowgraph._folder(ctx, company)
    db = knowgraph.sync(folder)
    only = str(req.get("story") or "")
    ids = [r["id"] for r in db.execute("SELECT id FROM node WHERE sources LIKE ? ORDER BY level, id LIMIT ?", (f"%story:{only}%" if only else "%story:%", MAX_NODES))]
    if not ids:
        raise ChakraError("validation_failed", "no node was written by a knowledge story yet: make knowledge first")
    div = studio._get(s, "divisions", cfg["division_id"], "division")
    team = studio.team_of(s, div)
    held = {r["id"]: r["name"] for r in studio._rows(s, "role_templates")}
    owner = next((e for e in team if held.get(e["role_template_id"]) == cfg["owner"]), None)
    if not owner:
        raise ChakraError("validation_failed", f"{div['name']} has no {cfg['owner']} to own the audit")
    auditor = next((e for e in team if cfg.get("admin") and held.get(e["role_template_id"]) == cfg["admin"]), None) or next((e for e in team if e["id"] != owner["id"] and e["level"] == "lead"), None) \
        or next((e for e in team if e["id"] != owner["id"]), None) or owner
    problems = _problems(knowgraph.analysis(db))
    runs = {r["story_id"]: r for r in records.rows(ctx, knowflow.RUN) if r.get("story_id")}
    batches = [ids[i:i + BATCH] for i in range(0, len(ids), BATCH)]
    brief = (f"AUDIT of the knowledge graph of {company}: {len(ids)} nodes written by knowledge stories{f' (story {only})' if only else ''}, in {len(batches)} batches. "
             "Nothing is published; a fix rewrites a node and the old text is kept.")
    task = lambda e, key, title, kind, runtimes=None: knowflow._template(s, base, e["app"], held[e["role_template_id"]], title, GUIDE[key], kind=kind,  # noqa: E731  made once per role, then the owner's to edit
                                                                          schema="JSON" if key in ("audit", "verify") else "", runtimes=runtimes)
    audits = [{"key": f"audit:{i + 1}", "taskTemplateId": task(auditor, "audit", "Audit: check nodes", "knowledge_audit"), "dependsOn": ["plan"], "assigneeId": auditor["id"], "title": f"Audit {i + 1} of {len(batches)}"}
              for i in range(len(batches))]
    steps = [{"key": "analyse", "taskTemplateId": task(auditor, "code", "Audit: analyse the graph", "knowledge_analyse", ["deterministic"]), "dependsOn": [], "assigneeId": auditor["id"]},
             {"key": "plan", "taskTemplateId": task(owner, "plan", "Audit: plan", "knowledge_audit"), "dependsOn": ["analyse"], "assigneeId": owner["id"]}, *audits,
             {"key": "fix", "taskTemplateId": task(auditor, "code", "Audit: write the fixes", "knowledge_fix", ["deterministic"]), "dependsOn": [a["key"] for a in audits], "assigneeId": auditor["id"]},
             {"key": "verify", "taskTemplateId": task(owner, "verify", "Audit: verify the fixes", "knowledge_audit"), "dependsOn": ["fix"], "assigneeId": owner["id"]},
             {"key": "close", "taskTemplateId": task(auditor, "code", "Audit: analyse again and close", "knowledge_close", ["deterministic"]), "dependsOn": ["verify"], "assigneeId": auditor["id"]}]
    templates = {t["id"]: t for t in studio._rows(s, "task_templates")}
    doing = workflows.assign_steps(steps, templates, team)
    pbase = base | {"projectId": cfg["project_id"]}
    for e in {d["id"]: d for d in [owner, *doing.values()]}.values():
        knowflow._join(s, cfg["project_id"], e, held[e["role_template_id"]])
    epic = knowflow._epic(s, base, cfg, "Audit", f"Audit of the knowledge graph of {company}. Owner: {held[owner['role_template_id']]} ({owner['name']})")
    story = studioprojects.item_save(studioprojects._sctx(s), pbase | {"title": f"Audit: {len(ids)} nodes{f' of story {only}' if only else ''}"[:80], "description": brief[:600], "epicId": epic})["item"]["id"]

    def reads(x: dict) -> tuple[str, ...]:
        if x["key"].startswith("audit:"):
            return (brief + _material(ctx, folder, db, batches[int(x["key"][6:]) - 1], problems, runs),)
        return (brief,)

    made_ids, made = workflows._make_tasks(s, pbase, steps, templates, doing, team, {}, brief, reads, {"item_id": story}, plans_later=True)
    studioprojects._via(projects.task_plan)(s, pbase | {"sprintId": cfg["sprint_id"], "taskIds": made})
    row = {"app": company, "store": f"{stores.slug(company)}-audit", "kind": "audit", "employee": "", "title": f"Audit of {len(ids)} nodes", "story_id": story, "tasks": made_ids, "status": "ready", "note": "",
           "owners": [held[owner["role_template_id"]]], "parent": "", "nodes": ids, "scope": only, "at": time.strftime("%Y-%m-%d %H:%M"), "by": actor}
    return {"run": records.save(ctx, knowflow.RUN, records.next_id(ctx, knowflow.RUN, "KRN"), row, actor, "audit-start")}


# ---- the code steps (run by lmstudio as tasks of kinds knowledge_analyse, knowledge_fix and knowledge_close)
def _of(ctx, task: dict) -> tuple[dict, dict, dict]:
    run = next((r for r in records.rows(ctx, knowflow.RUN) if r.get("kind") == "audit" and task["id"] in (r.get("tasks") or {}).values()), None)
    if not run:
        raise ChakraError("not_found", f"task {task['id']} belongs to no audit")
    return run, knowflow._config(ctx, run["app"]), {t["id"]: t for t in knowflow._tasks(ctx, knowflow._config(ctx, run["app"])["project_id"])}


def _read(ctx, me: dict, cfg: dict, tasks: dict, run: dict, key: str) -> str:
    return knowflow._answer(ctx, {k: me[k] for k in ("appId", "actorId") if k in me}, cfg["project_id"], tasks[run["tasks"][key]])


def _json(text: str) -> dict:
    found = re.search(r"\{.*\}", text, re.S)
    try:
        got = json.loads(found.group(0)) if found else {}
    except ValueError:
        got = {}
    return got if isinstance(got, dict) else {}


def _report(summary: str, checked: int, **more) -> dict:
    return {"score": 100, "failures": 0, "checked": checked, "failed": [], "summary": summary, **more}


def analyse_report(ctx, p, task: dict, me: dict) -> dict:
    run, _, _ = _of(ctx, task)
    a = knowgraph.analysis(knowgraph.sync(knowgraph._folder(ctx, run["app"])))
    c = _counts(a)
    return _report(f"{c['nodes']} nodes: {c['orphans']} orphans, {c['unconnected']} unconnected, {c['brokenLinks']} broken links, {c['noExplanation']} without explanation, {c['noOwner']} without owner",
                   c["nodes"], counts=c, problems={k: a[k][:20] for k in COUNTS})


def _fix(folder, db, id_: str, fix: dict, who: str) -> str:
    """Rewrite one node with the fields the auditor changed; place, kind, owner and sources stay. The old text goes to `overrides/`. Returns the name of that file, '' if nothing changed."""
    old = knowgraph._parse(folder / f"{id_}.md")
    title = str(fix.get("title") or old["title"])[:160]
    body = str(fix["body"]) if isinstance(fix.get("body"), str) and fix["body"].strip() else old["body"]
    tier = str(fix["tier"]) if fix.get("tier") in knowgraph.TIERS else old["tier"]
    was = [f"{r}>{d}" for r, d in old["links"]]
    links = was
    if isinstance(fix.get("links"), list):  # the whole list is replaced; a target that is not a node is dropped
        links = [f"{re.sub(r'[^a-z0-9_ -]', '', str(x.get('rel') or 'related').lower())[:30] or 'related'}>{x['to']}" for x in fix["links"]
                 if isinstance(x, dict) and knowgraph.ID.match(str(x.get("to") or "")) and db.execute("SELECT 1 FROM node WHERE id=?", (x["to"],)).fetchone()]
    summary = str(fix.get("summary") or old["summary"])
    if len(body) > knowgraph.LIMIT or (title, summary, body, tier, links) == (old["title"], old["summary"], old["body"], old["tier"], was):
        return ""
    knowgraph.put(folder, id_, title, old["kind"], old["level"], old["parent"], summary, body, links, tier, old["tags"], old["app"], old["division"], old["owner"], old["sources"], who, "audit", keep_old=True,
                  tracking=old["tracking"])
    kept = sorted((folder / "overrides").glob(f"*-{id_}.md"))
    return kept[-1].name if kept else ""


def fix_report(ctx, p, task: dict, me: dict) -> dict:
    run, cfg, tasks = _of(ctx, task)
    folder = knowgraph._folder(ctx, run["app"])
    db = knowgraph.sync(folder)
    who = studio._get(ctx, "virtual_employees", task["assignee_id"], "employee")["name"]
    judged: dict[str, dict] = {}
    for key in (k for k in run["tasks"] if k.startswith("audit:")):
        for x in _json(_read(ctx, me, cfg, tasks, run, key)).get("nodes", []):
            if isinstance(x, dict) and str(x.get("id")) in run["nodes"]:  # only the nodes this audit was given
                judged[str(x["id"])] = x
    nodes: dict[str, dict] = {}
    for id_ in run["nodes"]:
        x = judged.get(id_, {})
        state = x.get("state") if x.get("state") in ("ok", "weak", "bad") else "weak"
        was = knowgraph._parse(folder / f"{id_}.md")
        kept = _fix(folder, db, id_, x["fix"], who) if state != "ok" and isinstance(x.get("fix"), dict) else ""
        nodes[id_] = {"state": state, "note": str(x.get("note") or "not answered")[:400], "fixed": bool(kept), "override": kept, "title": was["title"]}
        if kept:
            now = knowgraph._parse(folder / f"{id_}.md")
            nodes[id_] |= {"before": (was["summary"] + "\n" + was["body"])[:AFTER_CHARS], "after": (now["summary"] + "\n" + now["body"])[:AFTER_CHARS]}
    knowgraph.sync(folder)
    fixed = sum(n["fixed"] for n in nodes.values())
    return _report(f"{len(nodes)} nodes audited: {sum(n['state'] == 'ok' for n in nodes.values())} ok, {fixed} rewritten, {len(nodes) - fixed - sum(n['state'] == 'ok' for n in nodes.values())} weak or bad with no fix",
                   len(nodes), nodes=nodes)


def close_report(ctx, p, task: dict, me: dict) -> dict:
    run, cfg, tasks = _of(ctx, task)
    fixed = _json(_read(ctx, me, cfg, tasks, run, "fix")).get("nodes", {})
    verdict = {str(x.get("id")): x for x in _json(_read(ctx, me, cfg, tasks, run, "verify")).get("nodes", []) if isinstance(x, dict)}
    before = _json(_read(ctx, me, cfg, tasks, run, "analyse")).get("counts", {})
    folder = knowgraph._folder(ctx, run["app"])
    after = _counts(knowgraph.analysis(knowgraph.sync(folder)))
    out: dict[str, dict] = {}
    for id_, n in fixed.items():
        v = verdict.get(id_, {})
        res = ("failed" if str(v.get("verdict", "")).upper() != "PASS" else "fixed") if n["fixed"] else ("ok" if n["state"] == "ok" else n["state"])
        out[id_] = {"title": n["title"], "state": n["state"], "result": res, "note": n["note"], "override": n["override"], **({"verify": str(v.get("note") or "not answered")[:400]} if n["fixed"] else {})}
    row = {"run": run["id"], "story": run["story_id"], "company": run["app"], "project": cfg["project_id"], "at": time.strftime("%Y-%m-%d %H:%M"), "scope": run.get("scope", ""), "before": before, "after": after, "nodes": out,
           "harness": cfg.get("reviewHarness") or cfg.get("harness") or "", "model": cfg.get("reviewModel") or cfg.get("model") or ""}
    records.save(ctx, KIND, run["id"], row, "audit", "graph-audit-close")
    n = {r: sum(1 for x in out.values() if x["result"] == r) for r in ("ok", "fixed", "failed", "weak", "bad")}
    return _report(f"{len(out)} nodes: {n['ok']} ok, {n['fixed']} fixed and verified, {n['failed']} fixed but failed verification, {n['weak'] + n['bad']} left weak or bad", len(out), result=row)


CODE = {"knowledge_analyse": analyse_report, "knowledge_fix": fix_report, "knowledge_close": close_report}


# ---- what the Analysis tab shows
def status(ctx, req: dict) -> dict:
    """`{company}`: the newest finished audit (before and after, each node's result), and the audit now open, if any."""
    stores._reader(req)
    company = records.text(req, "company", required=True)
    done = sorted((r for r in records.rows(ctx, KIND) if r["company"] == company), key=lambda r: r["at"], reverse=True)
    open_ = next((r for r in records.rows(ctx, knowflow.RUN) if r["app"] == company and r["kind"] == "audit" and r["status"] in (*knowflow.OPEN, "stopped")), None)
    return {"audit": done[0] if done else None, "open": open_}


def versions(ctx, req: dict) -> dict:
    """`{company, id}`: a node as it is now and each older text kept before an audit (or a person) changed it, newest first."""
    stores._reader(req)
    folder = knowgraph._folder(ctx, records.text(req, "company", required=True))
    id_ = records.text(req, "id", required=True)
    old = [{"file": f.name, "at": f.name[:15], "text": f.read_text(encoding="utf-8", errors="replace")} for f in sorted((folder / "overrides").glob(f"*-{id_}.md"), reverse=True) if re.fullmatch(rf"\d{{8}}-\d{{6}}-{re.escape(id_)}\.md", f.name)]
    now = folder / f"{id_}.md"
    return {"now": now.read_text(encoding="utf-8", errors="replace") if now.is_file() else "", "before": old}


def audit(ctx, req: dict) -> dict:
    """`{company, story?}`: start an audit (or take the one that is open) and carry it out. It runs the tasks like `flow-run`, so the model is the company's audit harness and model."""
    if harness.background():
        raise ChakraError("forbidden", "the background service runs no model")
    return knowflow.run(ctx, req | {"runId": start(ctx, req)["run"]["id"]})


COMMANDS = {("knowledge", "graph-audit-start"): start, ("knowledge", "graph-audit"): audit, ("knowledge", "graph-audit-status"): status, ("knowledge", "graph-versions"): versions}
