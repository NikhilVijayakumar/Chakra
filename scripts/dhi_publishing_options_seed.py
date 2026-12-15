"""Dhi workflow "Publishing options decision": the director weighs one division's NaradaSutra publishing options with the leads, then a person decides each option.

Run after dhi_studio_seed.py. Safe to run again (a workflow with this name is left as you edited it). Backs up riddhi.sqlite first.
The proposal is posted by `chakra publishing options-propose` and decided with `publishing options-decide` (backend/src/chakra_backend/publishingoptions.py).

  python scripts/dhi_publishing_options_seed.py
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import studio, workflows  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402

APP, SECTION, NAME = "dhi", "Commercial", "Publishing options decision"
CEO, REVIEWER, LEAD, AUDIT = "Virtual CEO", "Independent Reviewer", "Commercial Director", "Audit Lead"
EV = "Each claim names its source and date; unknown is said to be unknown."
# (key, role, title, objective, depends on)
STEPS = [
    ("gather", "Marketing Analyst", "Gather the division's options", "Read the proposed options of this division (genre x product) from the shared evidence: channel, format, why, cost, rules, reach, alternatives, evidence date. List what is unverified or missing.", []),
    ("platform", "Marketing Analyst", "Platform cost of each option", "For each option set out the platform fee, payout route and threshold for India, price range and tools. Unknown stays unknown.", ["gather"]),
    ("fit", "Audience Analyst", "Which options reach the audience", "For each option say who it reaches in this genre and why, using the audience research. Name the alternatives that serve the same purpose and which is better for this division.", ["gather"]),
    ("sections", CEO, "Ask the other sections", "Request the sections' views of this division's options through their own Dhi workflows and read what comes back: Financial review (what the studio can carry and its own cost to make and keep each format up), Delivery and release forecast (capacity, hours per week, order, what operations must do each time), Compliance review (platform content, rating, AI-content and exclusivity rules; rights each option needs). Record any section that has not answered.", ["platform"]),
    ("owner", LEAD, "Product owner and market view", "As the commercial lead, give the product owner's and market owner's view: which options this division needs, which can wait, and what each one must prove before it is kept. Use the audience fit, the platform cost and the sections' views.", ["fit", "sections"]),
    ("challenge", REVIEWER, "Challenge the recommendation", "Attack the emerging recommendation: what rests on unverified rules or a single source, which option is picked only because it is easy, which section's concern was set aside, and what would change the choice.", ["owner"]),
    ("recommend", CEO, "Recommend per option", "Write one recommendation per option: take, reject or defer, with reasons drawn from the platform cost, audience fit, the sections' views and the challenge. Record each lead's disagreement. Then post the proposal with `chakra publishing options-propose`, giving these recommendations.", ["challenge"]),
    ("qa", AUDIT, "Check the proposal is complete", "Check that every option has a recommendation, a reason and a source, that no option was skipped, and that unverified claims are said to be unverified. Sign off or return it.", ["recommend"]),
    ("decide", LEAD, "A person decides each option", "A person with access to Dhi approves or rejects each option (a format of a platform each) and writes a reason for each. Partial approval is allowed. The decision is recorded in NaradaSutra and only approved options can be planned.", ["qa"]),
]


def seed(ctx) -> bool:
    if any(w["app"] == APP and w["name"] == NAME for w in studio._rows(ctx, "workflows")):
        return False
    roles = {r["name"]: r for r in studio._rows(ctx, "role_templates") if r["app"] == APP and r["status"] == "active"}
    tasks = {(t["role_template_id"], t["title"]): t["id"] for t in studio._rows(ctx, "task_templates")}
    steps = []
    for key, role, title, objective, deps in STEPS:
        human = key == "decide"
        k = (roles[role]["id"], title)
        if k not in tasks:
            tasks[k] = studio._simple_add("task_templates")(ctx, {
                "roleTemplateId": k[0], "title": title, "objective": objective, "kind": "qa_signoff" if key == "qa" else "review" if key == "challenge" else "", "source": "dhi",
                "runtimes": "human" if human else "", "inputSpec": "The division's options from NaradaSutra's shared evidence and the earlier steps' work.",
                "outputSchema": "The person's decision and reason for each option." if human else "Findings per option with evidence.",
                "acceptance": "Each option decided with a reason." if human else EV})["task_template"]["id"]
        steps.append({"key": key, "taskTemplateId": tasks[k], "dependsOn": deps} | ({"sheet": "general"} if human else {}))
    workflows.workflow_add(ctx, {"name": NAME, "app": APP, "section": SECTION, "steps": steps,
                                 "inputSpec": "The product and genre (the division) whose publishing options NaradaSutra has as candidates.",
                                 "description": "The director weighs one division's publishing options with the leads and operations, proposes which to take, and a person approves or rejects each."})
    ctx.db.commit()
    return True


def main() -> int:
    ctx = studio.studio_ctx(default_context())
    ctx.db.commit()
    shutil.copy2(studio.studio_root(ctx) / "riddhi.sqlite", studio.studio_root(ctx) / "riddhi.sqlite.before-dhi-publishing-options.bak")
    print("added" if seed(ctx) else "already there")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
