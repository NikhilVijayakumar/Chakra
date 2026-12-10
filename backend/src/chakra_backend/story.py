"""The story: what the plot hands over, frozen, and building another format from it one part at a time.

`story-handover` takes the story record(s) a plot project wrote (tasks from the template "Write the story record") and keeps them for good: there is no
command that changes a story. A format project is then started with `project-start {storyId}`, which runs only the setup stages, and `part-add` builds one
event or chapter at a time inside it. Nothing is pasted: each task is given its slice of the story, and earlier work reaches it through dependencies.
"""
from __future__ import annotations

import json

from . import audit, planning, projects, qa, studio, studioprojects, vfs
from .errors import ChakraError

RECORD_TASK = "Write the story record"
WORLD = "world"  # the part that is the game world beyond the story
# section -> the stages done once per story; every other stage of its workflow is done again for each part
SETUP = {"Comics": ("Plot intake", "Visual identity"), "Film": ("Plot intake", "Treatment"), "Novel": ("Plot intake", "Voice and viewpoint"),
         "Audio": ("Plot intake", "Voices", "Soundscape"), "Game": ("Plot intake", "Canon path", "Branch points")}
LISTS = ("cast", "places", "motifs")


def _path(app: str, sid: str) -> str:
    return f"stories/{app}/{sid}.json"


def _load(ctx, app: str, sid) -> dict:
    s = vfs.read_json(ctx, _path(app, str(sid)))
    if not s:
        raise ChakraError("not_found", f"no story '{sid}'")
    return s


def _stories(ctx, app: str) -> list[dict]:
    rows = ctx.db.execute("SELECT body FROM docs WHERE path LIKE ? AND is_deleted=0 ORDER BY path", (f"stories/{app}/%",)).fetchall()
    return [json.loads(r[0]) for r in rows]


def _app(ctx, division_id: str) -> str:
    return studio._get(ctx, "divisions", division_id, "division")["app"]


def handover(ctx, req: dict) -> dict:
    """Freeze the story of a plot project: `{projectId, name?}`."""
    studio._owner(ctx, req)
    p = studioprojects._p(ctx, req, manager=True)
    app = _app(ctx, p.row["division_id"])
    if any(s["projectId"] == p.id for s in _stories(ctx, app)):
        raise ChakraError("validation_failed", "this plot is already handed over; a handed-over story is never changed")
    makers = {t["id"] for t in studio._rows(ctx, "task_templates") if t["title"] == RECORD_TASK}
    tasks = [t for t in sorted(audit._tasks(p).values(), key=lambda t: t["id"]) if t.get("task_template_id") in makers]
    if not tasks or any(t["status"] != "done" or not t.get("output_ref") for t in tasks):
        raise ChakraError("validation_failed", f"the project needs its '{RECORD_TASK}' task done")
    base = audit._base(req, p)
    chapters, extra = [], {k: [] for k in LISTS}
    for t in tasks:  # a large story may be recorded by several tasks: their chapters are joined
        rec = qa._json_of(studioprojects.artifact_read(ctx, base | {"path": t["output_ref"]})["content"])
        chapters += [c for c in rec.get("chapters", []) if isinstance(c, dict)]
        for k in LISTS:
            extra[k] += rec.get(k, [])
    ids = [c.get("id") for c in chapters] + [e.get("id") for c in chapters for e in c.get("events", [])]
    if not chapters or not all(c.get("events") for c in chapters) or not all(ids) or len(ids) != len(set(ids)):
        raise ChakraError("validation_failed", "the story record needs chapters with events, each with its own id")
    sid = f"STY{len(_stories(ctx, app)) + 1:03d}"
    story = {"id": sid, "name": studio._t(req, "name", limit=80) or p.row["name"], "app": app, "projectId": p.id, "divisionId": p.row["division_id"],
             "at": qa._now(), "chapters": chapters, **extra}
    vfs.write_json(ctx, _path(app, sid), story)
    return {"storyId": sid, "chapters": len(chapters), "events": sum(len(c["events"]) for c in chapters)}


def story_list(ctx, req: dict) -> dict:
    """The stories a division can build from: `{divisionId}` or `{app}`. `byPart`: whether the division's section is built part by part."""
    studio._gate(ctx, req)
    div = studio._get(ctx, "divisions", req["divisionId"], "division") if req.get("divisionId") else None
    app = studio._one_of(div["app"] if div else studio._t(req, "app", required=True), studio.known_apps(ctx), "app")
    return {"byPart": bool(div) and studio.division_section(ctx, div) in SETUP, "items": [{k: s[k] for k in ("id", "name", "projectId", "at")} | {"chapters": [{"id": c["id"], "title": c.get("title", ""), "events": [e["id"] for e in c["events"]]} for c in s["chapters"]]}
                      for s in _stories(ctx, app)]}


def story_show(ctx, req: dict) -> dict:
    studio._gate(ctx, req)
    return {"story": _load(ctx, studio._one_of(studio._t(req, "app", required=True), studio.known_apps(ctx), "app"), req.get("storyId"))}


def _chapters(story: dict) -> list[dict]:
    return [{"id": c["id"], "title": c.get("title", ""), "events": [{"id": e["id"], "what": e.get("what", "")[:100]} for e in c["events"]]} for c in story["chapters"]]


def _world(ctx, div: dict) -> dict | None:
    """The game world workflow of a Game division: built once, inside a game project, after the story."""
    genre = studio._get(ctx, "genre_packs", div["genre_pack_id"], "genre pack")["name"]
    return next((w for w in studio._rows(ctx, "workflows") if w["app"] == div["app"] and w["status"] == "active" and w["name"].startswith("Game world") and w["name"].endswith(genre)
                 and studio.division_section(ctx, div) == "Game"), None)


def story_project(ctx, req: dict) -> dict:
    """What a project can do with stories: `{projectId}` -> can it hand its story over, and if it is built from one, which parts are done."""
    studio._gate(ctx, req)
    p = studioprojects._p(ctx, req, write=False)
    div = studio._get(ctx, "divisions", p.row["division_id"], "division")
    makers = {t["id"] for t in studio._rows(ctx, "task_templates") if t["title"] == RECORD_TASK}
    records = [t for t in audit._tasks(p).values() if t.get("task_template_id") in makers]
    handed = next((s["id"] for s in _stories(ctx, div["app"]) if s["projectId"] == p.id), "")
    link = vfs.read_json(ctx, f"projects/{p.id}/story.json")
    out = {"canHandover": bool(records) and not handed and all(t["status"] == "done" for t in records), "handedOver": handed, "story": None, "world": ""}
    if link:
        story = _load(ctx, div["app"], link["storyId"])
        built = [x["part"] for x in link["parts"]]
        out["story"] = {"id": story["id"], "name": story["name"], "parts": built, "chapters": _chapters(story)}
        wf = _world(ctx, div)
        out["world"] = wf["id"] if wf and WORLD not in built else ""
    return out


def _lines(items: list) -> str:
    return "\n".join("- " + (x if isinstance(x, str) else "; ".join(f"{k}: {v}" for k, v in x.items())) for x in items)


def overview(story: dict) -> str:
    """The whole story in a line per event, for the setup done once."""
    out = [f"# Story: {story['name']}"]
    for c in story["chapters"]:
        out += [f"## {c['id']} {c.get('title', '')}", *(f"- {e['id']}: {e.get('what', '')[:160]}" for e in c["events"])]
    out += [f"## {k.title()}\n{_lines(story[k])}" for k in LISTS if story.get(k)]
    return "\n".join(out)


def slice_of(story: dict, part: str) -> str:
    """One event or one chapter: its events in full, inside its chapter, with the people and places it names and how the story stood before."""
    chapter = next((c for c in story["chapters"] if c["id"] == part or any(e["id"] == part for e in c["events"])), None)
    if not chapter:
        raise ChakraError("not_found", f"the story has no chapter or event '{part}'")
    mine = [e for e in chapter["events"] if part in (chapter["id"], e["id"])]
    every = [e for c in story["chapters"] for e in c["events"]]
    before = every[: every.index(mine[0])]
    text = json.dumps(mine, ensure_ascii=False)
    out = [f"# Build only this part: {part}", f"Chapter {chapter['id']} {chapter.get('title', '')}",
           "The chapter's events (for context):", *(f"- {e['id']}: {e.get('what', '')[:160]}" for e in chapter["events"]),
           "The events to build:", _lines(mine)]
    if before:
        out += ["What changed just before:", *(f"- {e['id']}: {e.get('changes') or e.get('what', '')}"[:200] for e in before[-5:])]
    for k in ("cast", "places"):
        named = [x for x in story.get(k, []) if (x if isinstance(x, str) else str(x.get("name", ""))) in text]
        if named:
            out += [f"{k.title()} in this part:", _lines(named)]
    if story.get("motifs"):
        out += ["Motifs of the story:", _lines(story["motifs"])]
    return "\n".join(out)


def setup_steps(ctx, wf: dict) -> list[dict]:
    """The steps of a workflow that are done once per story."""
    stages = {s["id"]: s["name"] for s in studio._rows(ctx, "stages")}
    once = SETUP.get(wf["section"], ())
    return [s for s in json.loads(wf["steps"]) if stages.get(s.get("stage")) in once]


def part_add(ctx, req: dict) -> dict:
    """Build one part of the story in a format project: `{projectId, part}`, `part` an event or chapter id."""
    studio._owner(ctx, req)
    p = studioprojects._p(ctx, req, manager=True)
    link = vfs.read_json(ctx, f"projects/{p.id}/story.json")
    if not link:
        raise ChakraError("validation_failed", "this project was not started from a story (project-start with storyId)")
    story = _load(ctx, _app(ctx, p.row["division_id"]), link["storyId"])
    part = studio._t(req, "part", required=True, limit=40)
    div = studio._get(ctx, "divisions", p.row["division_id"], "division")
    world = _world(ctx, div) if part == WORLD else None
    if part == WORLD and not world:
        raise ChakraError("validation_failed", "this division has no game world workflow")
    text = overview(story) if world else slice_of(story, part)
    tasks = audit._tasks(p)
    built = link["parts"]
    told = [x for x in built if x["part"] != WORLD]  # the story's parts
    if any(x["part"] == part for x in built):
        raise ChakraError("validation_failed", f"part '{part}' is already in this project")
    waiting = [i for ids in [link["setup"], *(x["tasks"] for x in (told if world else told[-1:]))] for i in ids if tasks.get(i, {}).get("status") != "done"]
    if waiting and not req.get("force"):
        raise ChakraError("validation_failed", f"finish the work before this part first: {', '.join(waiting[:8])} (force=true to go on)")
    wf = world or studio._get(ctx, "workflows", link["workflowId"], "workflow")
    once = set() if world else {s["key"] for s in setup_steps(ctx, wf)}
    steps = [s for s in json.loads(wf["steps"]) if s["key"] not in once]
    from . import workflows  # workflows imports this module
    templates = {t["id"]: t for t in studio._rows(ctx, "task_templates")}
    team = studio.team_of(ctx, div)
    audit._members(ctx, p, team)

    def assembled(ids: list[str]) -> list[str]:  # the collected results (bibles, final script) among these tasks
        return [i for i in ids if tasks.get(i, {}).get("title", "").startswith("Assemble")]

    first_deps = [*assembled(link["setup"]), *link["setup"][-1:], *(i for x in (told if world else told[-1:]) for i in assembled(x["tasks"])[-1:])]
    base = audit._base(req, p)
    sprint = audit._sprint(ctx, p, base, f"Part {part}")
    who = {s["key"]: next((e for e in team if e["role_template_id"] == templates[s["taskTemplateId"]]["role_template_id"]), None) for s in steps}
    lacking = next((k for k, e in who.items() if e is None), None)
    if lacking:
        raise ChakraError("validation_failed", f"step '{lacking}': the division has no active employee for it")
    waits = list(dict.fromkeys(first_deps))
    # a step with nothing before it inside this part waits for the earlier work; each team plans this part first
    ids, made = workflows._make_tasks(
        ctx, base, [s | {"title": f"{s.get('title') or templates[s['taskTemplateId']]['title']} · {part}", "dependsOn": [d for d in s["dependsOn"] if d in who]} for s in steps],
        templates, who, team, planning.workflow_settings(ctx, wf["id"]), f"Part {part}:\n{text}"[:4000],
        lambda s: (templates[s["taskTemplateId"]]["input_spec"], s.get("note", ""), text), earlier=waits)
    studioprojects._via(projects.task_plan)(ctx, base | {"sprintId": sprint, "taskIds": made})
    built.append({"part": part, "tasks": list(ids.values())})
    vfs.write_json(ctx, f"projects/{p.id}/story.json", link)
    return {"projectId": p.id, "part": part, "tasks": ids}


COMMANDS = {("studio", "story-handover"): handover, ("studio", "story-list"): story_list, ("studio", "story-show"): story_show, ("studio", "part-add"): part_add, ("studio", "story-project"): story_project}
