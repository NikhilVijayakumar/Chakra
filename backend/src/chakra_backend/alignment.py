"""Do an AI employee's persona, skills and tasks agree? Checked in plain code, from the text itself; a model judges only what these cannot.

For each role: its goal and perspective (the role template and the employee written from it), its skills, and the task templates written for it
(objective, expected output, acceptance, validation). Each check below is a fixed rule; the `alignment` policy rows switch one on or off and set its
numbers, so thresholds and word lists are data. A finding names the table and row it is about, so a fix can be proposed (change.py) and approved.
The literal text "None" is how an empty field was once written: it counts as empty.
"""
from __future__ import annotations

import re
from collections import defaultdict

from . import policy, studio

STOP = set("the a an and or of to in on for with from by is are be as at it its this that these those your you their them will must not no only each any all one two three "
           "then than into out up use using used make makes made give gives given write writes written list lists keep keeps one's them they if when so do does done can may "
           "should would could have has had more most such also about over under per via what which who how why where".split())


def clean(v) -> str:
    s = str(v or "").strip()
    return "" if s.lower() in ("none", "null", "n/a") else s


def words(*texts) -> set[str]:
    """Content words, lightly stemmed so 'writes' and 'writing' meet."""
    out = set()
    for t in texts:
        for w in re.findall(r"[a-z][a-z'-]{2,}", clean(t).lower()):
            if w not in STOP:
                out.add(re.sub(r"(ing|ed|es|s)$", "", w) if len(w) > 5 else w.rstrip("s") if len(w) > 3 else w)
    return out


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


class World:
    """The studio's roles, their skills, templates and the employee written from each role, indexed once."""
    def __init__(self, sctx, app: str = ""):
        rows = lambda cid: studio._rows(sctx, cid)  # noqa: E731
        self.skills = {r["id"]: r for r in rows("skills")}
        self.roles = [r for r in rows("role_templates") if r["status"] in ("active", "") and (not app or r["app"] == app)]
        self.templates = defaultdict(list)
        for t in rows("task_templates"):
            if t["status"] in ("active", ""):
                self.templates[t["role_template_id"]].append(t)
        self.employee = {}
        for e in rows("virtual_employees"):
            self.employee.setdefault(e["role_template_id"], e)

    def persona(self, role: dict) -> str:
        e = self.employee.get(role["id"], {})
        return " ".join(clean(x) for x in (role["goal_template"], role["responsibility"], role["rubric"], e.get("goal"), e.get("backstory")))

    def skill_text(self, ids: str) -> list[dict]:
        return [self.skills[i] for i in str(ids or "").split(";") if i in self.skills]


def _f(check: str, severity: str, table: str, row: dict, name: str, message: str, evidence: str = "") -> dict:
    return {"check": check, "severity": severity, "table": table, "id": row["id"], "name": name, "message": message, "evidence": evidence[:300]}


# ---- the checks: (world, role, options) -> findings. Names are the `alignment` rows' names.
def no_validation(w, role, o):
    need = [k.lower() for k in o.get("needs", ["json"])]
    return [_f("no_validation", "medium", "task_templates", t, t["title"], f"the expected output is {need[0].upper()} but nothing checks it, so a small model's drift goes unnoticed",
               clean(t["output_schema"])[:120]) for t in w.templates[role["id"]]
            if not clean(t["validation_rules"]) and any(k in clean(t["output_schema"]).lower() for k in need)]


def no_acceptance(w, role, o):
    return [_f("no_acceptance", "low", "task_templates", t, t["title"], "no acceptance: nobody can say when the answer is good enough") for t in w.templates[role["id"]] if not clean(t["acceptance"])]


def skill_output_conflict(w, role, o):
    out = []
    for t in w.templates[role["id"]]:
        for s in w.skill_text(t["skill_ids"]):
            for pair in o.get("pairs", []):
                if any(k in (s["name"] + " " + s["description"]).lower() for k in pair["skill_says"]) and not any(k in clean(t["output_schema"]).lower() for k in pair["output_has"]):
                    out.append(_f("skill_output_conflict", "high", "task_templates", t, t["title"], f"skill '{s['name']}' says: {s['description']} The expected output does not fit that",
                                  clean(t["output_schema"])[:120]))
    return out


def skill_unused(w, role, o):
    out, need = [], int(o.get("min", 1))
    for t in w.templates[role["id"]]:
        task = words(t["objective"], t["output_schema"], t["acceptance"], t["input_spec"])
        for s in w.skill_text(t["skill_ids"]):
            if any(k in s["name"].lower() for k in o.get("ignore", [])):  # skills about the answer's form apply to any task
                continue
            if len(words(s["name"], s["description"]) & task) < need:
                out.append(_f("skill_unused", "low", "task_templates", t, t["title"], f"skill '{s['name']}' shares nothing with this task's wording: it may not belong here or the task does not use it", s["description"]))
    return out


def persona_task_gap(w, role, o):
    persona, floor = words(w.persona(role)), float(o.get("min", 0.03))
    return [_f("persona_task_gap", "medium", "task_templates", t, t["title"], f"this task shares little with who the {role['name']} is (overlap {jaccard(persona, words(t['objective'], t['output_schema'])):.2f}): "
               "the persona may not prepare them for it", "") for t in w.templates[role["id"]] if persona and jaccard(persona, words(t["objective"], t["output_schema"])) < floor]


def compound_task(w, role, o):
    top = int(o.get("max", 3))
    return [_f("compound_task", "medium", "task_templates", t, t["title"], f"asks for {n} things in one sitting: a small model may do some and skip the rest", clean(t["objective"])[:120])
            for t in w.templates[role["id"]] if (n := len(re.findall(r"(?m)^\s*-\s+\S", clean(t["objective"])))) > top]


def duplicate_templates(w, role, o):
    out, ts, floor = [], w.templates[role["id"]], float(o.get("min", 0.8))
    for i, a in enumerate(ts):
        for b in ts[i + 1:]:
            if jaccard(words(a["objective"]), words(b["objective"])) >= floor:
                out.append(_f("duplicate_templates", "medium", "task_templates", a, a["title"], f"nearly the same as '{b['title']}': two names for one job confuse who does what"))
    return out


def name_problem(sctx, kind: str, name: str) -> str:
    """What is wrong with a role, task or skill name by the `naming` row's rules ('' when fine). The rules and their wording are data."""
    row = next((r["data"] for r in policy.rows(sctx.db, "alignment", "") if r["name"] == "naming"), {})
    rule = (row.get("rules") or {}).get(kind)
    return "" if not rule or re.fullmatch(rule["pattern"], str(name or "")) else f"{kind} name '{name}': {rule['say']}"


def naming(w, role, o):
    sctx = o["_sctx"]
    found = [_f("naming", "low", "role_templates", role, role["name"], p) for p in [name_problem(sctx, "role", role["name"])] if p]
    return found + [_f("naming", "low", "task_templates", t, t["title"], p) for t in w.templates[role["id"]] if (p := name_problem(sctx, "task", t["title"]))]


def missing_responsibility(w, role, o):
    return [_f("missing_responsibility", "low", "role_templates", role, role["name"], "no stated responsibility: the role's edges are left to the goal alone")] if not clean(role["responsibility"]) else []


def overlapping_roles(w, role, o):
    """One finding per role: how many roles of the same section and department share nearly its goal, so it is not clear what makes it different."""
    floor = float(o.get("min", 0.6))
    mine = words(role["goal_template"], role["responsibility"])
    genres = lambda r: {g for g in str(r["genres"] or "").split(";") if g}  # noqa: E731  a role kept for one genre is not in the way of another genre's
    same = [other["name"] for other in w.roles if other["id"] != role["id"] and other["app"] == role["app"] and other["section"] == role["section"]
            and other["department"] == role["department"] and not (genres(role) and genres(other) and not genres(role) & genres(other))
            and mine and jaccard(mine, words(other["goal_template"], other["responsibility"])) >= floor]
    return [_f("overlapping_roles", "low", "role_templates", role, role["name"], f"its goal is nearly the same as {len(same)} other role(s) in the same section, such as {', '.join(same[:3])}: "
               "the goal does not say what makes this role different")] if same else []


CHECKS = {f.__name__: f for f in (naming, no_validation, no_acceptance, skill_output_conflict, skill_unused, persona_task_gap, compound_task, duplicate_templates, missing_responsibility, overlapping_roles)}


def rules(sctx) -> list[tuple[str, dict]]:
    return [(r["name"], r["data"]) for r in policy.rows(sctx.db, "alignment", "") if r["data"].get("on", True) and r["name"] in CHECKS]


def run(sctx, app: str = "", role_id: str = "") -> list[dict]:
    w, found = World(sctx, app), []
    for role in (r for r in w.roles if not role_id or r["id"] == role_id):
        for name, opts in rules(sctx):
            for f in CHECKS[name](w, role, {**opts, "_sctx": sctx}):
                found.append({**f, "role": role["name"], "roleId": role["id"]})
    return found
