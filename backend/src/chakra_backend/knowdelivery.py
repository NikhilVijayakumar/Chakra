"""App-neutral knowledge planning, delivery and QA in a Riddhi/Yojana project."""
from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager
from hashlib import sha256

from . import delivery, knowdata, knowflow, knowlegacy, projects, qa, records, stores, studio, studioprojects, workflows
from .errors import ChakraError

CONFIG = "knowdelivery"
STEPS = {"planning": {"stories"}, "delivery": {"team-lead", "team-member", "sprint", "plan", "extract", "resolve", "write"}, "qa": {"qa-plan", "verify-tasks"}}
TEAM = ("team-lead", "team-member", "sprint")
WORK = ("plan", "extract", "resolve", "write")


def profile(ctx, company: str) -> dict | None:
    return next((r for r in records.rows(ctx, CONFIG) if r["id"] == company and r.get("enabled")), None)


def configure(ctx, req: dict) -> dict:
    """Bind existing Samanvaya workflow IDs to a company's knowledge project."""
    company = records.text(req, "company", required=True)
    old = profile(ctx, company)
    if req.get("enabled") is False:
        return {"config": records.save(ctx, CONFIG, company, (old or {}) | {"enabled": False}, stores._writer(req), "disable-work-dispatch")}
    cfg = knowflow._config(ctx, company)
    manager = studio.studio_ctx(ctx)
    studioprojects._p(manager, knowflow._base(req) | {"projectId": cfg["project_id"]}, manager=True)
    selected = {"enabled": True}
    for phase in STEPS:
        selected[phase] = {"workflow": records.text(req, f"{phase}Workflow", required=True),
                           "division": records.text(req, f"{phase}Division", required=True)}
        _definition(manager, phase, selected[phase])
    if req.get("migrationWorkflow"):
        selected["migration"] = {"workflow": records.text(req, "migrationWorkflow", required=True), "division": records.text(req, "migrationDivision", required=True)}
        _definition(manager, "migration", selected["migration"])
    if req.get("teamStore"):
        store = req["teamStore"]
        if not isinstance(store, dict):
            raise ChakraError("validation_failed", "teamStore must be a knowledge store definition")
        selected["teamStore"] = records.text(store, "id", required=True)
        knowdata.define(ctx, knowflow._base(req) | {"stores": [store | {"app": company, "scope": "team"}]})
    return {"config": records.save(ctx, CONFIG, company, selected, stores._writer(req), "configure-work-dispatch")}


def _definition(s, phase: str, spec: dict) -> tuple[list[dict], dict, dict]:
    wf = studio._get(s, "workflows", spec["workflow"], "workflow")
    division = studio._get(s, "divisions", spec["division"], "workflow division")
    if wf["status"] != "active" or division["status"] != "active" or wf["app"] != division["app"]:
        raise ChakraError("validation_failed", f"{phase} needs an active workflow and division from the same app")
    steps = json.loads(wf["steps"])
    seen = set()
    for step in steps:
        if not step.get("key") or step["key"] in seen or set(step.get("dependsOn", [])) - seen:
            raise ChakraError("validation_failed", f"{phase} contains a duplicate step or an out-of-order dependency")
        seen.add(step["key"])
    missing = (STEPS[phase] if phase in STEPS else {"map-legacy"}) - seen
    if missing:
        raise ChakraError("validation_failed", f"{phase} workflow needs steps: {', '.join(sorted(missing))}")
    templates = {t["id"]: t for t in studio._rows(s, "task_templates") if t["status"] == "active"}
    crew = workflows.assign_steps(steps, templates, studio.team_of(s, division))
    if phase == "migration":
        step = next(step for step in steps if step["key"] == "map-legacy")
        template = templates[step["taskTemplateId"]]
        if template["kind"] != "knowledge_migrate" or "deterministic" not in studio.runtimes_of(template["runtimes"]):
            raise ChakraError("validation_failed", "map-legacy must use the deterministic knowledge migration task")
    return steps, templates, crew


@contextmanager
def _lock(ctx, project: str):
    directory = studio.studio_root(ctx) / "temp" / "knowledge"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (sha256(project.encode()).hexdigest() + ".lock")
    with path.open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ChakraError("busy", "another knowledge workflow is using this Yojana project") from exc
        yield


class Dispatch:
    def __init__(self, ctx, req: dict, cfg: dict, row: dict):
        self.ctx, self.req, self.cfg, self.row = ctx, req, cfg, row
        self.s = studio.studio_ctx(ctx)
        self.base = knowflow._base(req) | {"projectId": cfg["project_id"]}
        self.p = studioprojects._p(self.s, self.base, manager=True)
        self.actor = stores._writer(req)

    def save(self, **changes):
        self.row = records.save(self.ctx, knowflow.RUN, self.row["id"], self.row | changes, self.actor, "knowledge-dispatch")
        return self.row

    def story(self, key: str, title: str, description: str, acceptance: str = "", *, lead: dict) -> str:
        title = f"[{self.row['id']} {key}] {title}"[:80]
        found = next((r for r in self.p.rows("Items") if r["title"] == title and r["epic_id"] == self.row["epic"]), None)
        if found and found.get("lead_id") == lead["id"]:
            return found["id"]
        role = studio._get(self.s, "role_templates", lead["role_template_id"], "story lead role")
        knowflow._join(self.s, self.p.id, lead, role["name"])
        record = {"title": title, "epicId": self.row["epic"], "description": description[:600], "acceptance": acceptance[:600], "leadId": lead["id"]}
        if found:
            record["itemId"] = found["id"]
        return studioprojects.item_save(studioprojects._sctx(self.s), self.base | record)["item"]["id"]

    def tasks(self, phase: str, story: str, context: str, *, select: tuple = (), after: tuple = (), key_prefix: str = "") -> dict:
        steps, templates, crew = _definition(self.s, phase, self.row["profile"][phase])
        roles = {r["id"]: r["name"] for r in studio._rows(self.s, "role_templates")}
        existing = {t.get("workflow_step_key"): t["id"] for t in knowflow._tasks(self.s, self.p.id) if t.get("item_id") == story}
        ids = {}
        for step in steps:
            key = step["key"]
            if select and key not in select:
                continue
            step_key = f"knowledge:{phase}:{key_prefix}{key}"
            if step_key in existing:
                ids[key] = existing[step_key]
                continue
            employee, template = crew[key], templates[step["taskTemplateId"]]
            knowflow._join(self.s, self.p.id, employee, roles[employee["role_template_id"]])
            deps = [ids[k] for k in step["dependsOn"] if k in ids]
            record = {"item_id": story, "assignee_id": employee["id"], "workflow_step_key": step_key,
                      "depends_on": list(dict.fromkeys([*after, *deps])), "inputs": f"{template['input_spec']}\n\n{context}"}
            ids[key] = studioprojects.task_add(self.s, self.base | {"fromTemplateId": template["id"], "record": record | workflows.overrides(step)})["task"]["id"]
        studioprojects._via(projects.task_plan)(self.s, self.base | {"sprintId": self.cfg["sprint_id"], "taskIds": list(ids.values())})
        return ids

    def migration(self, lead: dict, legacy: list[dict]) -> tuple[str, str]:
        configured = self.row["profile"].get("migration")
        if configured:
            _, _, crew = _definition(self.s, "migration", configured)
            lead = crew["map-legacy"]
        context = "Preserve original Yojana artifacts and link existing live nodes. Copy a completed writer's recognizable graph output by exact artifact revision. Keep partial work as source history."
        story = self.story("M", f"Map legacy: {self.row['title']}", context, lead=lead)
        if configured:
            tid = self.tasks("migration", story, context, select=("map-legacy",))["map-legacy"]
        else:
            role = studio._get(self.s, "role_templates", lead["role_template_id"], "migration role")
            template = knowflow._template(self.s, self.base, role["app"], role["name"], "Knowledge: map legacy output", context,
                                          kind="knowledge_migrate", runtimes=["deterministic"])
            existing = next((t for t in knowflow._tasks(self.s, self.p.id) if t.get("item_id") == story and t.get("workflow_step_key") == "knowledge:migration:map-legacy"), None)
            if existing:
                tid = existing["id"]
            else:
                task = {"item_id": story, "assignee_id": lead["id"], "workflow_step_key": "knowledge:migration:map-legacy",
                        "inputs": f"Legacy Yojana stories: {', '.join(row['storyId'] for row in legacy)}"}
                tid = studioprojects.task_add(self.s, self.base | {"fromTemplateId": template, "record": task})["task"]["id"]
            studioprojects._via(projects.task_plan)(self.s, self.base | {"sprintId": self.cfg["sprint_id"], "taskIds": [tid]})
        return story, tid

    def sprint(self, ids: list[str]) -> bool:
        if not ids:
            return True
        out = delivery.sprint_run(self.s, self.base | {"sprintId": self.cfg["sprint_id"], "taskIds": ids, "max": 1,
                                                      "stopOnFailure": True, **self.runtime()})
        if out["failed"] or out["waiting"] or out["stoppedBy"]:
            reason = next(iter(out["failed"] or out["waiting"]), out["stoppedBy"])
            self.save(status="stopped", note=reason[:300])
            return False
        current = {t["id"]: t for t in knowflow._tasks(self.s, self.p.id)}
        done = all(current.get(t, {}).get("status") == "done" for t in ids)
        if not done and not out["ran"]:
            self.save(status="stopped", note="no assigned task is ready; inspect the dependencies and blockers in Yojana")
        return done

    def runtime(self) -> dict:
        return {"streamModel": True, **{k: self.req[k] for k in ("baseUrl",) if k in self.req}}

    def result(self, task_id: str, field: str):
        task = studioprojects._own_task(self.p, task_id)
        try:
            value = json.loads(knowflow._answer(self.s, self.base, self.p.id, task))[field]
        except (TypeError, KeyError, ValueError) as exc:
            raise ChakraError("validation_failed", f"task {task_id} must produce a JSON '{field}' array") from exc
        if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
            raise ChakraError("validation_failed", f"task {task_id} must produce a JSON '{field}' array of records")
        return value

    def assign(self):
        source = self.row["planningTasks"]["stories"]
        proposed = self.result(source, "stories")
        if not proposed:
            self.save(status="stopped", note=f"planning task {source} did not propose delivery work")
            return
        steps, templates, crew = _definition(self.s, "delivery", self.row["profile"]["delivery"])
        allowed = [{"step": step["key"], "template_id": step["taskTemplateId"], "assignee_id": crew[step["key"]]["id"], "title": templates[step["taskTemplateId"]]["title"]}
                   for step in steps if step["key"] in WORK]
        seen, children = set(), []
        for item in proposed:
            key = str(item.get("key") or "").strip()
            title = str(item.get("title") or "").strip()
            if not key or not title or key in seen:
                raise ChakraError("validation_failed", "planned stories need distinct keys and nonempty titles")
            seen.add(key)
            acceptance = "\n".join(str(x) for x in item["acceptance"]) if isinstance(item.get("acceptance"), list) else ""
            scope = str(item.get("scope") or "")[:2500]
            description = f"Planning story {self.row['planningStory']}, planning task {source}. {scope}"
            child = self.story(f"D{len(children) + 1}", title, description, acceptance, lead=crew["team-lead"])
            short = f"Delivery story {child}: {title}\n{description}\nAcceptance criteria:\n{acceptance}\nAllowed delivery work: {json.dumps(allowed)}"
            discussion = self.tasks("delivery", child, short, select=TEAM, after=(source,))
            children.append({"key": key, "story": child, "title": title[:100], "scope": scope, "acceptance": acceptance, "discussion": discussion})
        self.save(phase="team", stories=children, note="delivery stories assigned for team discussion")

    def materialize(self):
        steps, templates, crew = _definition(self.s, "delivery", self.row["profile"]["delivery"])
        slots = {step["taskTemplateId"]: step["key"] for step in steps if step["key"] in WORK}
        skill_ids = {slot: studio._split(templates[tid]["skill_ids"]) for tid, slot in slots.items()}
        _, _, qa_crew = _definition(self.s, "qa", self.row["profile"]["qa"])
        reviewer = qa_crew["verify-tasks"]
        roles = {r["id"]: r["name"] for r in studio._rows(self.s, "role_templates")}
        knowflow._join(self.s, self.p.id, reviewer, roles[reviewer["role_template_id"]])
        children = []
        for child in self.row["stories"]:
            breakdown = self.result(child["discussion"]["sprint"], "tasks")
            if not breakdown:
                raise ChakraError("validation_failed", f"story {child['story']} needs a team task breakdown before it can run")
            workplan = {}
            for task in breakdown:
                slot = slots.get(task.get("template_id"))
                if slot is None or task.get("assignee_id") != crew[slot]["id"]:
                    raise ChakraError("validation_failed", f"story {child['story']} proposed a task outside the registered delivery team or templates")
                notes = "\n".join(str(value) for value in task.get("inputs", []) if value) if isinstance(task.get("inputs"), list) else ""
                prior = workplan.get(slot, "")
                workplan[slot] = f"{prior}\nScrum task {task.get('key', '')}: {task.get('title', '')}\n{notes}"[:1800]
            focus = "\n".join(filter(None, (self.row["request"].get("focus", ""), child["scope"], child["acceptance"])))[:7000]
            made = knowflow.start(self.ctx, self.row["request"] | knowflow._base(self.req) | {"title": child["title"], "focus": focus}, assigned={
                "key": f"{self.row['id']}:{child['key']}", "dispatch": self.row["id"], "story": child["story"],
                "division": self.row["profile"]["delivery"]["division"], "lead": crew["plan"]["id"], "maker": crew["write"]["id"],
                "reviewer": reviewer["id"], "before": [child["discussion"]["sprint"]], "workplan": workplan,
                "crew": {key: crew[key]["id"] for key in WORK}, "skills": skill_ids,
            })["run"]
            children.append(child | {"runId": made["id"], "deliveryTasks": made["tasks"]})
        self.save(phase="delivery", stories=children, note="delivery tasks assigned")

    def qa_plan(self):
        children = []
        _, _, crew = _definition(self.s, "qa", self.row["profile"]["qa"])
        for i, child in enumerate(self.row["stories"], 1):
            originals = [studioprojects._own_task(self.p, tid) for tid in child["deliveryTasks"].values()]
            refs = []
            for task in originals:
                if not task.get("output_ref"):
                    continue
                artifact = studioprojects.artifact_read(self.s, self.base | {"path": task["output_ref"]}, include_version=True)
                refs.append({"taskId": task["id"], "path": artifact["path"], "version": artifact["version"]})
            story = self.story(f"Q{i}", f"QA: {child['title']}", f"Verify delivered artifacts from Yojana story {child['story']}.", child["acceptance"], lead=crew["qa-plan"])
            context = f"Delivery story {child['story']}. Acceptance criteria: {child['acceptance']}\nArtifacts to check: {json.dumps(refs)}"
            plan = self.tasks("qa", story, context, select=("qa-plan",), after=(child["deliveryTasks"]["graph"],))
            children.append(child | {"qaStory": story, "qaPlan": plan["qa-plan"], "artifacts": refs})
        self.save(phase="qa-plan", stories=children, graphLive=True, note="graph is live; linked QA stories are planned")

    def qa_tasks(self):
        children = []
        for child in self.row["stories"]:
            self.result(child["qaPlan"], "tasks")
            tasks = {}
            for ref in child["artifacts"]:
                target = ref["taskId"]
                context = f"Verify task {target} of delivery story {child['story']} using artifact {ref['path']} revision {ref['version']}. " \
                          f"Story acceptance: {child['acceptance']}. Return one finding with target_id {target} and a pass, fail or blocked verdict."
                made = self.tasks("qa", child["qaStory"], context, select=("verify-tasks",), after=(child["qaPlan"], target), key_prefix=f"{target}:")
                tasks[target] = made["verify-tasks"]
            children.append(child | {"qaTasks": tasks})
        self.save(phase="qa", stories=children, note="graph is live; independent QA tasks are assigned")

    def finish(self):
        results = []
        for child in self.row["stories"]:
            for ref in child["artifacts"]:
                tid = ref["taskId"]
                check = child["qaTasks"][tid]
                findings = self.result(check, "findings")
                finding = next((x for x in findings if x.get("target_id") == tid), {})
                verdict = str(finding.get("verdict") or "").strip().lower()
                latest = studioprojects.artifact_read(self.s, self.base | {"path": ref["path"]}, include_version=True)["version"]
                state = "stale" if latest != ref["version"] else {"pass": "passed", "passed": "passed", "fail": "failed", "failed": "failed"}.get(verdict, "blocked")
                result = ref | {"verificationTask": check, "status": state, "finding": finding}
                if state in ("passed", "failed"):
                    _review(self.s, self.p, self.base, result)
                results.append(result)
        issues = sum(x["status"] != "passed" for x in results)
        self.save(phase="complete", status="live", graphLive=True, qaResults=results,
                  note=f"graph is live; QA checked {len(results)} artifacts with {issues} requiring follow-up")


def _review(s, p, base: dict, result: dict):
    tid, check = result["taskId"], result["verificationTask"]
    marker = f"Knowledge QA task {check} on {tid}. "
    text = str(result["finding"].get("finding") or "")[:1700]
    reviewer = studioprojects._own_task(p, check)["assignee_id"]
    if not any(r["notes"].startswith(marker) for r in p.rows("Reviews")):
        studioprojects.review_add(s, base | {"actorId": reviewer, "taskId": tid, "artifactPath": result["path"], "version": result["version"],
                                            "notes": marker + text, "verdict": "approved" if result["status"] == "passed" else "rejected"})
    if result["status"] == "failed":
        old = next((r for r in studio._rows(s, "feedback") if r["project_id"] == p.id and r["task_id"] == tid and r["run_id"] == check), None)
        if old:
            result["feedbackId"] = old["id"]
            return
        delivered = studioprojects._own_task(p, tid)
        feedback = qa.feedback_add(s, base | {"employeeId": delivered["assignee_id"], "taskTemplateId": delivered["task_template_id"],
                                              "taskId": tid, "runId": check, "source": "qa", "author": reviewer, "text": marker + text,
                                              "expected": str(result["finding"].get("correction") or "")[:1900]})["feedback"]
        result["feedbackId"] = feedback["id"]


def start(ctx, req: dict, cfg: dict, selected: dict) -> dict:
    with _lock(ctx, cfg["project_id"]):
        brief = {key: req[key] for key in ("store", "kind", "node", "parent", "title", "focus", "division", "contributors") if key in req}
        brief.setdefault("kind", "common")
        title = records.text(brief, "title", required=True)
        parent = brief.get("node") or brief.get("parent") or "company"
        old = knowlegacy.by_target(ctx, cfg["app"]).get((brief["kind"], brief["store"], parent), [])
        saved = next((r for r in reversed(records.rows(ctx, knowflow.RUN)) if r.get("dispatch") and r["app"] == cfg["app"]
                      and ((r.get("request") == brief and r["status"] != "live")
                           or (old and r.get("migrationTask") and (r["kind"], r["store"], r["parent"]) == (brief["kind"], brief["store"], parent)))), None)
        if saved and saved.get("planningTasks"):
            return {"run": saved}
        row = saved or {"id": records.next_id(ctx, knowflow.RUN, "KRN"), "dispatch": True, "phase": "planning", "status": "ready", "request": brief,
                        "app": cfg["app"], "store": brief["store"], "kind": brief["kind"], "parent": parent,
                        "title": title, "profile": {k: selected[k] for k in (*STEPS, "migration") if k in selected}, "tasks": {}, "at": time.strftime("%Y-%m-%d %H:%M")}
        d = Dispatch(ctx, req, cfg, row)
        if not row.get("epic"):
            d.save(epic=knowflow._epic(d.s, knowflow._base(req), cfg, "Knowledge delivery", "Plan, deliver and verify knowledge through assigned Yojana stories."))
        _, _, crew = _definition(d.s, "planning", selected["planning"])
        migration_id = d.row.get("migrationTask", "")
        if old and not migration_id:
            snapshot = knowlegacy.capture(d.s, d.p.id, old)
            migration_story, migration_id = d.migration(crew["stories"], snapshot)
            d.save(phase="migration", migrationStory=migration_story, migrationTask=migration_id, legacySnapshot=snapshot)
        story = d.story("P", f"Plan: {title}", f"Scope {brief['store']}. {brief.get('focus', '')}", lead=crew["stories"])
        context = f"Plan work in Yojana project {d.p.id}, epic {d.row['epic']}. The assigned team is {selected['delivery']['division']}.\nRequest: {json.dumps(brief)}"
        tasks = d.tasks("planning", story, context, after=(migration_id,) if migration_id else ())
        tracked = {"migration": migration_id, **tasks} if migration_id else tasks
        return {"run": d.save(story_id=story, planningStory=story, planningTasks=tasks, tasks=tracked,
                              note="legacy mapping assigned" if migration_id else "planning tasks assigned")}


def run(ctx, req: dict, row: dict) -> dict:
    cfg = knowflow._config(ctx, row["app"])
    with _lock(ctx, cfg["project_id"]):
        row = records.get(ctx, knowflow.RUN, row["id"])
        if row["status"] == "live":
            return {"run": row}
        d = Dispatch(ctx, req, cfg, row)
        own = knowflow._picks(ctx, req).get(cfg["app"], {})
        pick = {k: str(req.get(k) or own.get(k) or cfg.get(k) or "") for k in knowflow.HARNESS_KEYS}
        if any(pick.values()):
            delivery.sprint_limits(d.s, d.base | {"sprintId": cfg["sprint_id"], **pick})
        try:
            d.save(status="running")
            phase = row["phase"]
            if phase == "migration" and d.sprint([row["migrationTask"]]):
                migration = studioprojects._own_task(d.p, row["migrationTask"])
                result = json.loads(knowflow._answer(d.s, d.base, d.p.id, migration))
                imported = len(result["preservedNodeIds"]) + len(result["importedNodeIds"])
                d.save(phase="planning", migrationArtifact=migration["output_ref"], migratedNodes=imported, note=result["summary"])
            elif phase == "planning" and d.sprint(list(row["planningTasks"].values())):
                d.assign()
            elif phase == "team" and d.sprint([tid for child in row["stories"] for tid in child["discussion"].values()]):
                d.materialize()
            elif phase == "delivery":
                for child in row["stories"]:
                    if records.get(ctx, knowflow.RUN, child["runId"])["status"] != "live":
                        child_run = knowflow.run(ctx, req | {"runId": child["runId"]})["run"]
                        if child_run["status"] == "stopped":
                            d.save(status="stopped", note=child_run["note"])
                        elif child_run["status"] == "live":
                            d.save(note=child_run["note"])
                        return {"run": d.row}
                d.qa_plan()
            elif phase == "qa-plan" and d.sprint([child["qaPlan"] for child in row["stories"]]):
                d.qa_tasks()
            elif phase == "qa" and d.sprint([tid for child in row["stories"] for tid in child["qaTasks"].values()]):
                d.finish()
        except ChakraError as exc:
            d.save(status="stopped", note=exc.message[:300])
        return {"run": d.row}
