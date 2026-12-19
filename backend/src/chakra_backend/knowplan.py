"""Who checks the data before knowledge is made from it, planned in the company's knowledge project in Yojana (Riddhi).

No one person answers for all of it. Each store has owners (roles), each menu item has its own, and each owner gets an epic of their own with a story for what they must check: read the data, say what
their app or menu needs that is not there, correct it (`knowledge file-edit` / `file-save`), mark it checked. The CEO answers only for what nobody else does. The stories are added to the project the
CEO's knowledge setup made; one that is already there is left as it is, so planning twice adds nothing.

`check-plan {company}`: an epic per owner role of the company's stores, a story per store they answer for.
`menu-plan {company, menu: products|publishing|operations|reviews}`: the same for a Dhi menu: operations per division (its product owner), products and publishing per product (its owner)."""

from __future__ import annotations

from . import dhi, knowdata, knowflow, records, stores, studio, studioprojects
from .errors import ChakraError

CEO = "Virtual CEO"
MENUS = ("products", "publishing", "operations", "reviews")


class _Plan:
    """The company's knowledge project, with epics and stories added once."""

    def __init__(self, ctx, req: dict, company: str) -> None:
        stores._writer(req)  # the project's planners are people signed in: the work items are theirs
        self.s, self.cfg = studio.studio_ctx(ctx), knowflow._config(ctx, company)
        self.base = knowflow._base(req) | {"projectId": self.cfg["project_id"]}
        self.p = studioprojects._p(self.s, self.base, manager=True)
        self.epics: dict[str, str] = {}
        self.stories = 0

    def epic(self, title: str, goal: str) -> str:
        title = title[:80]
        if title not in self.epics:
            found = next((e for e in self.p.rows("Epics") if e["title"] == title), None)
            self.epics[title] = found["id"] if found else studioprojects.epic_save(studioprojects._sctx(self.s), self.base | {"milestoneId": self.cfg["milestone_id"], "title": title, "goal": goal})["epic"]["id"]
        return self.epics[title]

    def story(self, epic: str, title: str, text: str) -> None:
        title = title[:80]
        if not any(i["title"] == title and i.get("epic_id") == epic for i in self.p.rows("Items")):
            studioprojects.item_save(studioprojects._sctx(self.s), self.base | {"title": title, "description": text[:600], "epicId": epic})
            self.stories += 1


CHECK = ("Read it. Say what your app or menu needs that is not here, and what is wrong. Correct it or add to it (knowledge file-edit, file-save), and mark each document checked when it is right. "
         "Knowledge is made from it only after you have done this.")


def check_plan(ctx, req: dict) -> dict:
    """`{company}`: an epic for each owner role of the company's stores, with a story for each store they answer for."""
    company = records.text(req, "company", required=True)
    plan = _Plan(ctx, req, company)
    for folder in stores.store_dirs(ctx, company):
        d = knowdata._define(folder)
        if d["archived"]:
            continue
        data = knowdata._docs(folder / "data")
        waiting = [x for x in data if not x["checked"]]
        listing = "; ".join(x["title"] for x in waiting[:12]) + (f"; and {len(waiting) - 12} more" if len(waiting) > 12 else "")
        for role in d["owners"] or [CEO]:
            epic = plan.epic(f"{role}: check our data", f"{role} reads the data of the stores they answer for and says what is missing before knowledge is made from it.")
            plan.story(epic, f"Check {d['title']}", f"Store {d['title']}: {len(data)} data documents, {len(waiting)} not yet checked ({listing or 'none'}). {CHECK}")
    return {"stories": plan.stories, "epics": len(plan.epics)}


def _owner(s, app: str, division: dict) -> str:
    """The role of a division's product owner (the employee of level `owner` in it)."""
    roles = {r["id"]: r["name"] for r in studio._rows(s, "role_templates")}
    e = next((e for e in studio._rows(s, "virtual_employees", division_id=division["id"]) if e["level"] == "owner" and e["status"] == "active"), None)
    return roles.get(e["role_template_id"], "") if e else ""


def menu_plan(ctx, req: dict) -> dict:
    """`{company, menu}`: for products and publishing, a story for each product under its owner's epic (the CEO's if it has none), asking whether all its apps are there, which are available, what is ready
    for publishing and what is missing; for operations, each Dhi division's product owner gets an epic and a story for each workflow of the division; for reviews, the CEO checks what waits."""
    company, menu = records.text(req, "company", required=True), str(req.get("menu") or "")
    if menu not in MENUS:
        raise ChakraError("validation_failed", f"menu is one of {', '.join(MENUS)}")
    plan = _Plan(ctx, req, company)
    s = plan.s
    if menu == "operations":
        flows = studio._rows(s, "workflows", app="dhi")
        for div in (d for d in studio._rows(s, "divisions", app="dhi") if d["status"] != "retired"):
            owner, unit = _owner(s, "dhi", div) or CEO, stores.unit_of("dhi", div["name"])
            epic = plan.epic(f"{owner}: {div['name']}"[:80], f"{owner} answers for the knowledge of {div['name']}'s workflows: what the division does, step by step, and who does it.")
            for w in (w for w in flows if w["section"] == unit and w["status"] != "retired"):
                plan.story(epic, f"Check workflow: {w['name']}", f"Workflow {w['name']} of {div['name']}. Find in the Dhi data which of its steps are done by whom, and which tasks are theirs. "
                                                                   f"Say what the team needs to know that is not in the data, then {CHECK[0].lower()}{CHECK[1:]}")
    elif menu == "reviews":
        epic = plan.epic(f"{CEO}: reviews", "The CEO answers for what waits for review: what came back, what was decided and why.")
        plan.story(epic, "Check what waits for review", f"Read the review data: what came back, what was decided, and why. {CHECK}")
    else:
        reports = {r["name"]: r for r in dhi.rows(ctx, "products")}
        for row in (r for r in dhi.rows(ctx, "portfolio") if r.get("company") == company):
            owner = (reports.get(row["product"]) or {}).get("owner") or CEO
            epic = plan.epic(f"{owner}: {menu}", f"{owner} answers for the {menu} knowledge of the products they own.")
            ask = ("Are all the apps the product needs there? Which of them are available? What is ready for publishing, and what is not? What is missing?" if menu == "products"
                   else "Is the product ready to publish? Which apps and parts are available, what holds it back, and what must be there first?")
            plan.story(epic, f"Check {row['product']}", f"Product {row['product']} ({row.get('domain', '')}, readiness {row.get('readiness') or 'unknown'}). {ask} {CHECK}")
    return {"stories": plan.stories, "epics": len(plan.epics)}


COMMANDS = {("knowledge", "check-plan"): check_plan, ("knowledge", "menu-plan"): menu_plan}
