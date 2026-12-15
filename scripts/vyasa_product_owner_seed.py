"""Vyasa's product owners and improvement workflows, in the Software Solution studio (app `vyasa`). Edit them afterwards in Samanvaya.

Vyasa builds every internal tool and product with its virtual employees. The engineers, leads and reviewers already exist and are shared; this adds
one dedicated development Product Owner per app (plus a general one for repositories that are not a product) and the workflows that were missing.
Only app `vyasa` is touched: never the entertainment apps. Safe to run again: whatever exists is left as you edited it.

  python scripts/vyasa_product_owner_seed.py
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import studio, workflows, writes  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402
from chakra_backend.errors import ChakraError  # noqa: E402

APP, SECTION, DIVISION = "vyasa", "Engineering", "Vyasa Engineering"
PRODUCTS = ["Chakra", "Vyasa", "Arpana", "Dhi", "Kaala", "Mula", "Rita", "Samanvaya", "Smriti", "Yojana", "ChitraKathaSutra", "Dristi", "KathaSutra", "NaradaSutra", "Vani"]
GENERAL = "General"
OWNER_GOAL = ("Own the development of {product}: set its priorities with the Operations team in Dhi, hold, escalate or release work, and report what is completed, "
              "pending and tested, with the hours.")

# workflow -> (what it is for and where it runs, steps as (key, role, title, depends on))
WORKFLOWS = {
    "Design improvement": ("Improve the look, layout, accessibility and consistency of an existing interface. Environment: a branch of the repository, the design system "
                           "(Prati) and an HTML prototype in a scratch folder; no production data. Why: design drifts without a regular review.", [
        ("evidence", "Conformance Auditor", "Design improvement: evidence", []),
        ("ux", "Design Lead", "Design improvement: design review", ["evidence"]),
        ("a11y", "Accessibility Specialist", "Design improvement: accessibility", ["evidence"]),
        ("theme", "Theming and Color Specialist", "Design improvement: theming and colour", ["evidence"]),
        ("plan", "Design Lead", "Design improvement: plan", ["ux", "a11y", "theme"]),
        ("prototype", "UI Prototyper", "Design improvement: prototype of the change", ["plan"]),
        ("build", "Electron React Developer", "Design improvement: implementation", ["prototype"]),
        ("verify", "QA Tester", "Design improvement: verification", ["build"]),
        ("audit", "Audit Lead", "Design improvement: audit", ["verify"])]),
    "Prototype": ("Try an idea quickly and cheaply before it is built. Environment: a throw-away folder and branch; an HTML or script prototype, no production code or data. "
                  "Why: decide with something visible, then start product development only for what is approved.", [
        ("requirement", "Business Analyst", "Prototype: question and success measure", []),
        ("build", "UI Prototyper", "Prototype: build", ["requirement"]),
        ("review", "Design Lead", "Prototype: design review", ["build"]),
        ("feasibility", "Software Architect", "Prototype: feasibility and risks", ["build"]),
        ("decision", "Audit Lead", "Prototype: findings for the product owner", ["review", "feasibility"])]),
    "Code improvement": ("Make existing code easier to read, test and change without changing behaviour. Environment: a branch of the repository with its tests; no new features. "
                         "Why: code quality decays between features.", [
        ("evidence", "Conformance Auditor", "Code improvement: evidence", []),
        ("deps", "Dependency Analyst", "Code improvement: dependencies", ["evidence"]),
        ("structure", "Naming and Structure Specialist", "Code improvement: naming and structure", ["evidence"]),
        ("graph", "Graph Analyst", "Code improvement: code graph", ["evidence"]),
        ("plan", "Maintenance Lead", "Code improvement: plan", ["deps", "structure", "graph"]),
        ("fixpy", "Senior Python Developer", "Code improvement: Python changes", ["plan"]),
        ("fixts", "Senior TypeScript Developer", "Code improvement: TypeScript changes", ["plan"]),
        ("verify", "QA Tester", "Code improvement: verification", ["fixpy", "fixts"]),
        ("audit", "Audit Lead", "Code improvement: audit", ["verify"])]),
    "Security audit": ("Find security problems and report them; nothing is changed. Environment: read-only checkout of the repository; no secrets, no network. "
                       "Why: know the risk first; a fix is then started as Assessment: Security.", [
        ("evidence", "Conformance Auditor", "Security audit: evidence", []),
        ("cli", "CLI Security Specialist", "Security audit: CLI", ["evidence"]),
        ("agents", "Agent Security Specialist", "Security audit: agents", ["evidence"]),
        ("ui", "Frontend Security Specialist", "Security audit: frontend", ["evidence"]),
        ("report", "Security Lead", "Security audit: findings and risk", ["cli", "agents", "ui"]),
        ("audit", "Audit Lead", "Security audit: independent review", ["report"])]),
    "Framework audit": ("Check that the code uses AdharaSutra, Amsha, Astra and Prati as they are meant to be used. Environment: read-only checkout; the frameworks' own rules. "
                        "Why: the frameworks are what keeps every product consistent.", [
        ("evidence", "Conformance Auditor", "Framework audit: conformance evidence", []),
        ("adhara", "AdharaSutra Lead", "Framework audit: AdharaSutra", ["evidence"]),
        ("amsha", "Amsha Lead", "Framework audit: Amsha", ["evidence"]),
        ("astra", "Astra Lead", "Framework audit: Astra", ["evidence"]),
        ("prati", "Prati Lead", "Framework audit: Prati", ["evidence"]),
        ("report", "Software Architect", "Framework audit: consolidated findings", ["adhara", "amsha", "astra", "prati"]),
        ("audit", "Audit Lead", "Framework audit: independent review", ["report"])]),
    "Performance improvement": ("Measure and speed up what is slow or costly. Environment: a branch with benchmarks; measured on a copy of the data, before and after. "
                                "Why: change only what a measurement shows.", [
        ("evidence", "Conformance Auditor", "Performance improvement: evidence", []),
        ("cli", "CLI Performance Specialist", "Performance improvement: CLI", ["evidence"]),
        ("ui", "Frontend Performance Specialist", "Performance improvement: frontend", ["evidence"]),
        ("cost", "Benchmark and Cost Specialist", "Performance improvement: agent time and cost", ["evidence"]),
        ("plan", "Performance Lead", "Performance improvement: plan", ["cli", "ui", "cost"]),
        ("fixpy", "Senior Python Developer", "Performance improvement: Python changes", ["plan"]),
        ("fixts", "Senior TypeScript Developer", "Performance improvement: TypeScript changes", ["plan"]),
        ("verify", "QA Tester", "Performance improvement: measured result", ["fixpy", "fixts"]),
        ("audit", "Audit Lead", "Performance improvement: audit", ["verify"])]),
}


def seed(ctx) -> dict:
    """`ctx` is a studio context (`studio.studio_ctx`). Returns what was added."""
    if APP not in studio.known_apps(ctx):
        raise ChakraError("validation_failed", "add the app 'Vyasa' to the sheet's App tab and sync first")
    div = next((d for d in studio._rows(ctx, "divisions") if d["app"] == APP and d["name"] == DIVISION and d["status"] == "active"), None)
    if div is None:
        raise ChakraError("validation_failed", f"the division '{DIVISION}' does not exist")
    pack = studio._get(ctx, "genre_packs", div["genre_pack_id"], "genre pack")
    boss = next((e for e in studio._rows(ctx, "virtual_employees") if e["division_id"] == div["id"] and e["level"] == "owner" and e["section"] == SECTION), None)
    roles = {r["name"]: r for r in studio._rows(ctx, "role_templates") if r["app"] == APP and r["status"] == "active"}
    people = {(e["role_template_id"]) for e in studio._rows(ctx, "virtual_employees") if e["division_id"] == div["id"] and e["status"] == "active"}
    added = {"owners": 0, "workflows": 0}

    emp_content = ctx.registry.get("virtual_employees")
    for product in [*PRODUCTS, GENERAL]:
        name = f"{product} Product Owner"
        goal = OWNER_GOAL.format(product=product) if product != GENERAL else (
            "Own the development of repositories that are not a product (proofs of concept, experiments): decide which are worth continuing and report what is "
            "completed, pending and tested, with the hours.")
        if name not in roles:
            roles[name] = studio._simple_add("role_templates")(ctx, {
                "name": name, "app": APP, "section": "Product", "department": "Product", "level": "owner", "reportsToLevel": "",
                "responsibility": goal, "goalTemplate": goal, "source": "vyasa"})["role_template"]
        if roles[name]["id"] not in people:
            who = studio._pick_names(ctx, 1, f"{product} owner")[0]
            studio._store_no_commit(ctx, emp_content, studio._person(emp_content, writes.next_id(ctx.db, emp_content), who, div, roles[name], pack, boss["id"] if boss else ""))
            ctx.db.commit()
            added["owners"] += 1

    tasks = {(t["role_template_id"], t["title"]): t["id"] for t in studio._rows(ctx, "task_templates")}
    existing = {w["name"] for w in studio._rows(ctx, "workflows") if w["app"] == APP}
    for name, (about, steps) in WORKFLOWS.items():
        if name in existing:
            continue
        missing = sorted({role for _, role, _, _ in steps} - roles.keys())
        if missing:
            raise ChakraError("validation_failed", f"{name}: no active role {', '.join(missing)} in app {APP}")
        built = []
        for key, role, title, after in steps:
            tid = tasks.get((roles[role]["id"], title)) or studio._simple_add("task_templates")(ctx, {
                "roleTemplateId": roles[role]["id"], "title": title, "objective": title, "source": "vyasa",
                "inputSpec": "The repository, the product owner's request and the findings of the earlier steps.",
                "outputSchema": "Findings or changes with evidence: files, checks run and their results.",
                "acceptance": "Every claim names its evidence; what was not checked is said so."})["task_template"]["id"]
            tasks[(roles[role]["id"], title)] = tid
            built.append({"key": key, "taskTemplateId": tid, "dependsOn": after})
        workflows.workflow_add(ctx, {"name": name, "app": APP, "section": SECTION, "steps": built, "inputSpec": "What to look at and why.", "description": about, "kind": "audit" if "audit" in name.lower() else "generate"})
        added["workflows"] += 1
    ctx.db.commit()
    return added


def main() -> int:
    ctx = studio.studio_ctx(default_context())
    root = studio.studio_root(ctx)
    ctx.db.commit()
    shutil.copy2(root / "riddhi.sqlite", root / "riddhi.sqlite.before-vyasa-owners.bak")
    print(seed(ctx))
    for t in ("virtual_employees", "role_templates", "workflows", "divisions"):  # Vyasa's studio is AI only: nothing goes to the sheet
        ctx.db.execute(f"UPDATE c_{t} SET is_dirty=0 WHERE app=?", (APP,))
    ctx.db.execute("UPDATE c_task_templates SET is_dirty=0 WHERE role_template_id IN (SELECT id FROM c_role_templates WHERE app=?)", (APP,))
    ctx.db.commit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
