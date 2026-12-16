"""Dhi's `Product proposal review` workflow (app `dhi`). Edit it afterwards in Samanvaya. Safe to run again.

  python scripts/dhi_proposal_seed.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import dhiproposal, studio, workflows  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402

# (key, role, title, objective, depends on, runtimes)
STEPS = [
    ("operations", "Delivery Coordinator", "Proposal: questions from Operations", "List the questions and concerns Operations has about need, delivery and risk.", [], ""),
    ("ceo", "Virtual CEO", "Proposal: questions from the CEO", "List the questions about business value, direction and priority.", [], ""),
    ("product", "Delivery Coordinator", "Proposal: the product owner answers", "As the product's owner, answer the product questions. Say plainly what is not known.", ["operations", "ceo"], ""),
    ("technical", "Delivery Coordinator", "Proposal: the architect answers", "As the product's architect, answer the technical questions. Say plainly what is not known.", ["operations", "ceo"], ""),
    ("capacity", "Capacity Planner", "Proposal: effort, cost and timing", "Estimate effort, token cost and timing, and what it would delay. Say what cannot be estimated.", ["product", "technical"], ""),
    ("recommend", "Virtual CEO", "Proposal: pass to the directors or dismiss", "Weigh the discussion. The first word of your answer is PASS or DISMISS. Then give the "
     "summary, the benefit, the cost, the risks and the open points.", ["product", "technical", "capacity"], ""),
    ("directors", "Operations Director", "Directors decide the proposal", "Any one director approves or declines the proposal.", ["recommend"], "human"),
]

# Vyasa's own workflow before it: the product owner drafts, the team reviews, and the owner says whether Dhi gets it
VYASA_STEPS = [
    ("draft", "General Product Owner", dhiproposal.DRAFT, "Draft the proposal.", [], ""),
    ("business", "Business Analyst", "Proposal: need and value", "Review the need and the value.", ["draft"], ""),
    ("design", "Design Lead", "Proposal: design review", "Review the design.", ["draft"], ""),
    ("technical", "Software Architect", "Proposal: technical review", "Review the technical side.", ["draft"], ""),
    ("decision", "General Product Owner", dhiproposal.SHARES, "The first word of your answer is SHARE (send it to Dhi) or DROP. Then say why.",
     ["business", "design", "technical"], ""),
]


def _add(ctx, app: str, name: str, section: str, steps: list, description: str) -> int:
    if any(w["app"] == app and w["name"] == name for w in studio._rows(ctx, "workflows")):
        return 0
    roles = {r["name"]: r["id"] for r in studio._rows(ctx, "role_templates") if r["app"] == app and r["status"] == "active"}
    if app not in studio.known_apps(ctx) or any(role not in roles for _, role, *_ in steps):
        return 0  # that studio is not set up on this machine
    built = []
    for key, role, title, objective, after, runtimes in steps:
        record = {"roleTemplateId": roles[role], "title": title, "objective": objective, "source": app,
                  "inputSpec": "The proposal and the earlier answers.", "outputSchema": "Plain text.", "acceptance": "Nothing is claimed that the proposal or the answers do not support."}
        if runtimes:
            record["runtimes"] = runtimes
        built.append({"key": key, "taskTemplateId": studio._simple_add("task_templates")(ctx, record)["task_template"]["id"], "dependsOn": after})
    workflows.workflow_add(ctx, {"name": name, "app": app, "section": section, "steps": built, "kind": "generate", "inputSpec": "The proposal.", "description": description})
    ctx.db.commit()
    return 1


def seed(ctx) -> dict:
    added = _add(ctx, "dhi", dhiproposal.WORKFLOW, "Operations", STEPS, "Question a product's proposal and put it to the directors.")
    added += _add(ctx, "vyasa", "Feature proposal", "Engineering", VYASA_STEPS, "Draft and review a feature proposal; the product owner shares it with Dhi.")
    return {"added": added}


if __name__ == "__main__":
    print(seed(studio.studio_ctx(default_context())))
