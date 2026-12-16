"""Dhi's virtual leadership in the shared studio: roles, tasks, one division per section and its workflows. Edit them afterwards in Samanvaya.

Needs the app 'Dhi' active in the sheet's App tab (synced). Safe to run again: a role, task or workflow that exists is left as you edited it.

  python scripts/dhi_studio_seed.py
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import studio, workflows  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402
from chakra_backend.errors import ChakraError  # noqa: E402

APP, PACK = "dhi", "Company management"
LIMIT = " Advise only: never spend, file, sign, apply or approve."
# directors shared by every division: (role, reports to a level?, responsibility)
CEO = ("Virtual CEO", "", "Company direction, priorities and business outcomes; consolidate the directors' views.")
REVIEWER = ("Independent Reviewer", "director", "Check a colleague's evidence and assumptions; say what is unsupported or missing.")

# section -> (lead role, its responsibility, [(specialist role, responsibility)])
DIVISIONS = {
    "Strategy": ("Strategy Director", "Business planning, product portfolio, market opportunities and growth.", [
        ("Market Opportunity Analyst", "Market opportunities, product readiness and remaining effort.")]),
    "Commercial": ("Commercial Director", "Publishing strategy, marketing and monetization.", [
        ("Marketing Analyst", "Marketing performance and plans."), ("Audience Analyst", "Audience analytics and feedback.")]),
    "Operations": ("Operations Director", "Human coordination, delivery and releases.", [
        ("Capacity Planner", "Human availability, AI execution capacity and commitments."), ("Delivery Coordinator", "Progress, blockers and release risks.")]),
    "Technology": ("Technology & R&D Director", "Technology evaluation, research priorities, infrastructure and production improvements.", [
        ("Technology Evaluator", "Feasibility and cost of new technology.")]),
    "Finance": ("Finance Lead", "Financial planning and consolidated recommendations.", [
        ("Financial Analyst", "Revenue, expenditure, profitability and cash flow."), ("Budget Planner", "Monthly budgets and resource allocation."),
        ("Cost Analyst", "AI tokens, GPU use, subscriptions and production cost per product."), ("Tax Research Analyst", "Tax obligations, filings and deadlines."),
        ("Financial Forecast Analyst", "Revenue scenarios, break-even and financial risk.")]),
    "Legal": ("Legal Research Lead", "Consolidate legal research and identify risks.", [
        ("Regulatory Analyst", "Government regulations and obligations from official authorities."), ("Compliance Coordinator", "Compliance calendar and reminders."),
        ("Software Licensing Analyst", "Software and dependency licences."), ("AI Model Licensing Analyst", "Models, LoRAs, datasets and output restrictions."),
        ("Intellectual Property Analyst", "Copyright, trademarks and commercial usage rights."), ("Publishing Compliance Analyst", "Distribution platform and content policies."),
        ("Contract Analyst", "Preliminary contract review.")]),
    "Funding": ("Funding Research Lead", "Prioritize funding opportunities; verify they are open and whether the company is eligible.", [
        ("Government Scheme Analyst", "Grants, subsidies and incentives."), ("Startup Funding Analyst", "Incubators, accelerators and seed funding."),
        ("Loan Analyst", "Loans, interest, repayment and eligibility."), ("Opportunity Scout", "Competitions and partnerships."),
        ("Application Assistant", "Draft proposals and application documents.")]),
}

# workflow -> (section, specialists who research, then the lead consolidates, then the CEO when named, then the reviewer)
WORKFLOWS = {
    "Monthly company plan": ("Strategy", ["Market Opportunity Analyst"], True),
    "Commercial review": ("Commercial", ["Marketing Analyst", "Audience Analyst"], False),
    "Delivery and release forecast": ("Operations", ["Capacity Planner", "Delivery Coordinator"], False),
    "Technology and R&D review": ("Technology", ["Technology Evaluator"], False),
    "Financial review": ("Finance", ["Financial Analyst", "Budget Planner", "Cost Analyst", "Tax Research Analyst", "Financial Forecast Analyst"], False),
    "Compliance review": ("Legal", ["Regulatory Analyst", "Compliance Coordinator", "Intellectual Property Analyst", "Publishing Compliance Analyst", "Contract Analyst"], False),
    "Licensing assessment": ("Legal", ["Software Licensing Analyst", "AI Model Licensing Analyst"], False),
    "Funding discovery": ("Funding", ["Government Scheme Analyst", "Startup Funding Analyst", "Loan Analyst", "Opportunity Scout", "Application Assistant"], False),
}


# Additional advisory definitions from the Dhi workflow guide. Each brief names the evidence the director or owning app must supply.
ROLLOUT = {
    "Product and genre selection": ("Strategy", "Market Opportunity Analyst", "generate", "W-P2",
        "Compare unbuilt product and genre pairs using NaradaSutra audience research or Vyasa repository evidence, approved upstream work, cost and human review capacity. Rank options and state which evidence would change the ranking."),
    "Division development plan": ("Operations", "Capacity Planner", "generate", "W-D1",
        "Use the selected division, its workflow, approved upstream artifacts and named human availability. Propose milestones, owners, estimates, review checkpoints and a dependency chain. Identify missing approvals and capacity shortfalls."),
    "Upstream acceptance check": ("Operations", "Delivery Coordinator", "other", "W-D2",
        "Use the given project IDs, dependency graph and artifact reviews. List blocked downstream steps with the precise missing upstream version or decision. Distinguish completion from acceptance and state which dependencies remain unverified."),
    "Daily progress and blocker check": ("Operations", "Delivery Coordinator", "other", "W-O1",
        "List overdue commitments, blocked work and work waiting on human review using the project tracking evidence. Give each intervention a responsible person and its related project or task ID."),
    "External work evidence review": ("Technology", "Technology Evaluator", "other", "W-X1",
        "For external work records supplied by the director, map each entry to a tracked project or division. Identify what was accepted or remains outside, the time and tool evidence, and what is missing for a comparison."),
    "Division progress report": ("Operations", "Delivery Coordinator", "other", "W-V1",
        "Summarize accepted outputs, pending reviews, blockers and outside work for the given division. Cite project, task or artifact references and report task counts alongside accepted deliverables."),
    "Release readiness review": ("Commercial", "Marketing Analyst", "generate", "W-R1",
        "Review a division's accepted release candidate, NaradaSutra release plan and publishing checklist, channel assets, budget approval, and licence evidence. Identify open holds and the publication decision still needed."),
    "Release retrospective": ("Commercial", "Audience Analyst", "generate", "W-R2",
        "Use the NaradaSutra retrospective, launch dates, actual costs, hours, audience outcomes and commercial results. Compare the plan with actuals, label missing measurements and propose follow-up owners."),
    "AI employee performance review": ("Technology", "Technology Evaluator", "generate", "W-H1",
        "Use the supplied HR report, accepted outputs, audit results, costs, feedback and human time for the named employee. Give evidence and sample sizes for each finding and propose one testable improvement."),
}


def seed(ctx) -> None:
    """`ctx` is a studio context (`studio.studio_ctx`)."""
    if APP not in studio.known_apps(ctx):
        raise ChakraError("validation_failed", "add the app 'Dhi' to the sheet's App tab and sync first")
    pack = next((p for p in studio._rows(ctx, "genre_packs") if p["name"] == PACK), None) or studio._simple_add("genre_packs")(
        ctx, {"name": PACK, "description": "How the company is advised: evidence, assumptions, alternatives, risks."})["genre_pack"]
    roles = {r["name"]: r for r in studio._rows(ctx, "role_templates") if r["app"] == APP and r["status"] == "active"}
    tasks = {(t["role_template_id"], t["title"]): t["id"] for t in studio._rows(ctx, "task_templates")}

    def role(name, level, section, resp, reports=""):
        if name not in roles:
            roles[name] = studio._simple_add("role_templates")(ctx, {"name": name, "app": APP, "section": section, "department": section, "level": level, "reportsToLevel": reports,
                                                                     "responsibility": resp + LIMIT, "goalTemplate": resp, "source": "dhi"})["role_template"]
        return roles[name]

    def task(name, title, objective, kind=""):
        key = (roles[name]["id"], title)
        if key not in tasks:
            tasks[key] = studio._simple_add("task_templates")(ctx, {"roleTemplateId": key[0], "title": title, "objective": objective, "kind": kind, "source": "dhi",
                                                                    "inputSpec": "The question and the company data this section may read.", "outputSchema": "Findings with evidence.",
                                                                    "acceptance": "Every claim names its evidence; unknown is said to be unknown."})["task_template"]["id"]
        return tasks[key]

    shared = [role(CEO[0], "director", "Executive", CEO[2]), role(REVIEWER[0], "director", "Executive", REVIEWER[2], REVIEWER[1])]
    studio.app_team_create(ctx, {"app": APP, "roleTemplateIds": [r["id"] for r in shared]})
    divisions = {d["name"]: d for d in studio._rows(ctx, "divisions") if d["app"] == APP and d["status"] == "active"}
    for section, (lead, resp, specialists) in DIVISIONS.items():
        ids = [role(lead, "owner", section, resp)["id"], *(role(n, "lead", section, r)["id"] for n, r in specialists)]
        name = f"Dhi {section}"
        if name in divisions:
            studio.division_grow(ctx, {"divisionId": divisions[name]["id"]})
        else:
            studio.division_create(ctx, {"name": name, "app": APP, "genrePackId": pack["id"], "roleTemplateIds": ids})

    existing = {w["name"] for w in studio._rows(ctx, "workflows") if w["app"] == APP}
    for name, (section, specialists, ceo) in WORKFLOWS.items():
        if name in existing:
            continue
        lead = DIVISIONS[section][0]
        steps = [{"key": f"s{i}", "taskTemplateId": task(n, f"Research: {n}", roles[n]["goal_template"]), "dependsOn": []} for i, n in enumerate(specialists)]
        steps.append({"key": "lead", "taskTemplateId": task(lead, "Consolidate and recommend", "Merge the findings into one recommendation with evidence, assumptions, alternatives and risks."),
                      "dependsOn": [s["key"] for s in steps]})
        if ceo:
            steps.append({"key": "ceo", "taskTemplateId": task(CEO[0], "Executive recommendation", "Weigh the recommendation against company direction and capacity."), "dependsOn": ["lead"]})
        steps.append({"key": "review", "taskTemplateId": task(REVIEWER[0], "Independent review", REVIEWER[2], "review"), "dependsOn": [steps[-1]["key"]]})
        workflows.workflow_add(ctx, {"name": name, "app": APP, "section": section, "steps": steps, "inputSpec": "The question to answer.", "description": f"{section} advice for the directors."})
    for name, (section, specialist, kind, code, objective) in ROLLOUT.items():
        if name in existing:
            continue
        lead = DIVISIONS[section][0]
        gather = task(specialist, f"Gather evidence for {name.lower()}", objective)
        result = task(lead, f"Prepare the {name.lower()}", objective + " Cite evidence, state unknowns and identify the director decision required.")
        review = task(REVIEWER[0], "Independent review", REVIEWER[2], "review")
        steps = [{"key": "s0", "taskTemplateId": gather, "dependsOn": [], "template": "Dhi evidence notes"},
                 {"key": "lead", "taskTemplateId": result, "dependsOn": ["s0"]},
                 {"key": "review", "taskTemplateId": review, "dependsOn": ["lead"]}]
        workflows.workflow_add(ctx, {"name": name, "app": APP, "section": section, "kind": kind, "steps": steps,
                                     "inputSpec": "Provide the company, target IDs and current evidence referenced in the brief.",
                                     "description": f"{code}. {objective}"})
    ctx.db.commit()


def main() -> int:
    ctx = studio.studio_ctx(default_context())
    root = studio.studio_root(ctx)
    ctx.db.commit()
    shutil.copy2(root / "riddhi.sqlite", root / "riddhi.sqlite.before-dhi.bak")
    seed(ctx)
    print("Dhi people:", sum(e["app"] == APP and e["status"] == "active" for e in studio._rows(ctx, "virtual_employees")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
