"""NaradaSutra's studio: sections Direction, Publishing and Audience, their AI employees (one division per genre) and the workflows W1-W9 of
planning/openspec/changes/naradasutra-publishing-workflows/design.md. Steps marked HUMAN are done by a person: no model publishes, spends or accepts terms.
Safe to run again.   python scripts/narada_studio_seed.py
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import briefs, studio, vfs, workflows  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402

APP, SOURCE, NAME = "naradasutra", "narada-publishing", "Naradasutra"
DIRECTORS = (("Production Head", "Coordinate delivery across all products with their section heads and confirm each final product is ready to hand over."),)
# task titles that may search the web when run on claude or codex
WEB = {"Research audience and comparable works", "Collect each channel's current rules", "Choose the support services"}
GENRES = ("Action-crime thriller", "Psychological thriller", "Romantic drama", "Romantic thriller")
HUMAN, QA = True, "Quality assurance"
OK = "Complete, uses only the given input and sourced facts; unknowns are said to be unknown; nothing invented."
SIGNOFF = ('{"type":"object","required":["verdict","score","summary","problems"],"properties":{"verdict":{"enum":["pass","rework"]},"score":{"type":"integer","minimum":0,"maximum":100},'
           '"summary":{"type":"string"},"problems":{"type":"array","items":{"type":"object","required":["taskId","what","fix"],"properties":{"taskId":{"type":"string"},"what":{"type":"string"},"fix":{"type":"string"}}}}}}')

SKILL = ("Market honestly", "Rules every Naradasutra employee follows when writing about a work.",
         "Say who the work is for and lead with the character's problem. Never reveal the twist, culprit or ending. Never invent awards, numbers, quotes, reviews or demand. "
         "Never buy followers or reviews or reward ratings. Respect each channel's rating, AI disclosure and rights rules; a rule without a dated official source is unverified and must be labelled so. "
         "Use no music, likeness or voice without rights. You draft and recommend; a person publishes, spends and accepts terms.")

# Skills per role, on top of the shared SKILL. A role takes every entry whose key is its name or the end of its name ("Film Trend Analyst" ends with "Trend Analyst").
LEDGER_RULE = "One claim per row: claim, source address, date read, and 'evidence', 'owner constraint' or 'hypothesis'. A claim from memory is marked unverified. Say what you could not find."
SKILLS = {
    "ledger": ("Keep an evidence ledger", "Every market or channel claim carries a source, a date and a label.", LEDGER_RULE + " Never turn a hypothesis into a finding."),
    "audience": ("Research audience and comparables", "Find who the audience is and what happened to comparable works.",
                 "Say who buys, reads, watches or plays, where they are, what they pay for and what they are tired of. For each comparable work give its recent result and what was different about the ones that worked. Narrow by genre only after the product is clear. " + LEDGER_RULE),
    "money": ("Price, fees and payouts for India", "Work out prices, platform fees, payout rules and realistic income.",
              "Give the typical price, the platform fee, the payout threshold and the payout route to an Indian account, then a low, middle and high income with the assumption behind each. Say when a payout route cannot be confirmed. " + LEDGER_RULE),
    "rights": ("Rights and AI-content rules", "Find and apply the rights, AI-disclosure and content rules of a platform.",
               "Per platform and format: whether AI-generated text, art, voice, music or video must be declared or is banned, what rights and licences are needed, the rating and content rules, each from the official page with the date read. Name every destination that breaks a rule, and say plainly when a rule is unverified."),
    "platform": ("Platform rules and APIs", "Record a platform's formats, limits, money model, exclusivity and API from its own page.",
                 "Per platform: files and limits, audience, money model, AI rule, content rule, exclusivity, whether an app can draft, publish, schedule or read analytics, the access approval and quota, review time, and the page and date each came from. If there is no API, say manual or CSV. " + LEDGER_RULE),
    "verify": ("Verify the sources", "Re-open every source and say whether it supports the claim.",
               "You did not write the claims. Open each source address. Say supported, partly supported, not supported or unreachable and quote the deciding line. Mark what you cannot confirm unverified; never repair a claim or add one."),
    "challenge": ("Challenge the findings", "Attack a plan or a set of findings before a person relies on it.",
                  "Name claims that rest on one source, on press or on memory; evidence that points the other way; what is missing for the decision; what would change the conclusion; what can go wrong or slip. Say which unverified claims must not be relied on. Name what must change; do not rewrite the work."),
    "direction": ("Write marketing direction", "Turn evidence into audience, promise, hook, tone, do and don't.",
                  "Write audience, promise, hook, tone, spoiler limit, content warnings, do, don't and preferred channels. Tie every choice to a ledger row or mark it a hypothesis. Lead with the character's problem. Never reveal the twist, culprit or ending."),
    "windows": ("Plan release windows and exclusivity", "Order releases so an early one does not close a later one.",
                "Rank primary, reach and support channels with format and reason, and list the rejected ones. Order the windows: festival eligibility, KDP Select exclusivity, demo and wishlists before a game launch. Give price and dates, what you can deliver, and what happens if a window slips."),
    "assets": ("Adapt assets per channel", "Make one variant per channel instead of one asset everywhere.",
               "List the assets each channel needs with format and limits (cover, trailer, clips, captions, press kit; vertical or 16:9; EPUB or print PDF). Draft title, description, tags, caption, warnings and AI disclosure per channel. No spoilers. Check every limit."),
    "campaign": ("Plan a campaign calendar", "Phases, dated posts and community activity with a measurable aim.",
                 "Phases: announcement, teaser, launch, after, each with an aim you can measure and one call to action. A dated post per channel with the asset it needs. Ask nothing of the community that the studio cannot deliver; never reward ratings."),
    "metrics": ("Read metrics honestly", "Claim only what the given numbers show.",
                "Use only the metrics given. A missing value is unavailable, not zero. Keep platforms apart and compare equal ages (24 hours, 7 days, 30 days). Keep observation, hypothesis and recommendation separate. Never change story canon; propose notes for a person to accept."),
    "live": ("Check a live release", "Compare what is live with what was approved.",
             "Open every recorded address. Compare files, title, copy, price, visibility, rating and AI disclosure with the approval. Say matches or differs and what differs. An unsure outcome is NEEDS_REVIEW, never a blind retry."),
    "decide": ("Decide go, change or stop", "An owner's decision from the evidence and the QA verdict.",
               "Read the QA verdict and the open problems first. Decide go, change or stop and give the reason in one paragraph, naming the evidence and what you accept as a hypothesis. Send back anything unsourced. You decide; you do not research."),
}
ROLE_SKILLS = {
    "Audience Research Analyst": ["audience", "ledger"], "Audience Analyst": ["audience", "ledger"], "Comparables Analyst": ["audience", "ledger"], "Trend Analyst": ["audience", "ledger"],
    "Revenue Analyst": ["money", "ledger"], "Format Analyst": ["ledger"], "Rights Analyst": ["rights", "ledger"], "Rights and Policy Checker": ["rights"],
    "Platform Specialist": ["platform", "ledger"], "Channel Rules Researcher": ["platform", "ledger"], "Source Verifier": ["verify"], "Rules Verifier": ["verify"],
    "Critical Reviewer": ["challenge"], "Release Critic": ["challenge"], "Research Lead": ["ledger", "verify"],
    "Creative Strategist": ["direction"], "Creative Planner": ["direction"], "Product Lead": ["direction"],
    "Channel Planner": ["windows", "platform"], "Asset Lead": ["assets"], "Copy and Asset Adapter": ["assets"],
    "Campaign Planner": ["campaign"], "Community and Support Lead": ["campaign", "money"],
    "Insights Analyst": ["metrics"], "Insights Lead": ["metrics"],
    "Live Checker": ["live"], "Release Operator": ["live"],
    "Product Owner": ["decide"], "Market Owner": ["decide"], "Section Head": ["decide"],
}
QA_SKILLS = ("Sign off a stage", "Read a QA measures report")  # made by qa_skills_seed.py; a QA lead takes them when they exist


def role_skill_keys(name: str) -> list[str]:
    return list(dict.fromkeys(k for pat, ks in ROLE_SKILLS.items() if name == pat or name.endswith(" " + pat) for k in ks))


DOS = "Do: say who it is for; adapt per channel; declare AI use where asked; credit everyone; one call to action.\nDon't: spoil; post one asset unchanged everywhere; show material above the channel's rating."
GENRE_DIRECTION = {
    "Action-crime thriller": ("A choice with a cost, caught mid-motion.", "Show stakes and geography.", "Gore or weapons as the thumbnail; glorifying real crime."),
    "Psychological thriller": ("One wrong detail.", "Ask a question the audience wants to solve.", "Explaining the mind; labelling a real disorder as the villain."),
    "Romantic drama": ("The moment two people cannot say something.", "Show chemistry and the obstacle.", "Selling it as a plot summary."),
    "Romantic thriller": ("Tenderness with unease.", "State content warnings plainly.", "Presenting control or abuse as aspiration."),
}
CHANNELS = """Roles: primary (the work lives there), reach (people find it), support or direct sale. Rules change: verify on the platform's own page and record the date.
- Novel: primary KDP, Draft2Digital, Kobo, Royal Road, Wattpad, Pratilipi; reach Instagram, Threads, TikTok, Reddit, Goodreads, BookBub, newsletter; support Patreon, Ko-fi, Kickstarter, Gumroad, itch.io. KDP Select exclusivity blocks serialising.
- Comics: primary Webtoon Canvas, Tapas, GlobalComix; reach Instagram, TikTok, Reddit, X, Bluesky, Pinterest; support Patreon, Ko-fi, Kickstarter, Gumroad. Vertical strips and pages are different files.
- Short film: primary festivals (FilmFreeway), then YouTube, Vimeo; reach Reels, Shorts, TikTok, Letterboxd. Releasing online first can lose festival eligibility.
- Full film: primary festivals, aggregator, Vimeo On Demand, YouTube; support Kickstarter, Indiegogo, Patreon. Needs rights and a music cue sheet.
- Game: primary Steam, itch.io; later Google Play, Epic, GOG; reach YouTube, TikTok, Reddit, Discord, creator keys, Steam Next Fest. Demo and wishlists before launch.
- Audio (own work, or from a film or game): primary a music distributor to Spotify and Apple, Bandcamp; reach YouTube, Shorts; sale asset stores, licensing. Needs music and voice rights; no imitation of real artists.
- Support, any product: Ko-fi, Buy Me a Coffee, Patreon, YouTube memberships, Kickstarter, Gumroad; India: UPI via Razorpay or Instamojo. Check payout availability."""

# section -> (head's duty, stages, roles as (name, level, department, duty))
SECTIONS = {
    "Direction": ("Keep every genre's marketing direction sourced, dated and consistent.",
                  ("Evidence", "Direction", "Approval"),
                  [("Direction Product Owner", "owner", "Strategy", "Own one genre's marketing direction for every product."),
                   ("Creative Strategist", "lead", "Strategy", "Write the audience, promise, hook, do and don't of a genre and product."),
                   ("Audience Research Analyst", "specialist", "Strategy", "Collect dated evidence on audiences and comparable works.")]),
    "Publishing": ("Keep every release rights-clean, within platform rules and approved by a person.",
                   ("Intake", "Channels", "Release plan", "Assets", "Publish", "Approval"),
                   [("Publishing Product Owner", "owner", "Planning", "Own one genre's releases and approve them."),
                    ("Channel Planner", "lead", "Planning", "Choose channels, order release windows, set price and exclusivity."),
                    ("Channel Rules Researcher", "specialist", "Planning", "Keep each channel's formats, money model and rules current and sourced."),
                    ("Rights and Policy Checker", "specialist", "Planning", "Check rights, AI disclosure, rating and platform rules."),
                    ("Asset Lead", "lead", "Production", "Own the asset kit of a release."),
                    ("Copy and Asset Adapter", "specialist", "Production", "Adapt copy and asset briefs to each channel."),
                    ("Release Operator", "specialist", "Production", "A person who uploads, checks the result is live and records the address."),
                    ("Rules Verifier", "specialist", "Planning", "Re-open each channel rule's official page and say whether it supports the entry. You did not write the entries."),
                    ("Release Critic", "specialist", "Planning", "Challenge a plan: conflicts, unverified rules, dates, price and what can go wrong; name what must change."),
                    ("Live Checker", "specialist", "Production", "After a person publishes, check each destination shows what was approved: files, copy, price, visibility, rating.")]),
    "Audience": ("Keep campaigns honest, deliverable and measured.",
                 ("Campaign", "Support", "Insights", "Approval"),
                 [("Audience Product Owner", "owner", "Community", "Own one genre's campaigns, supporters and lessons."),
                  ("Community and Support Lead", "lead", "Community", "Plan community, memberships and perks the studio can deliver."),
                  ("Campaign Planner", "specialist", "Community", "Plan campaign phases and the content calendar."),
                  ("Insights Lead", "lead", "Insights", "Own what the numbers are allowed to claim."),
                  ("Insights Analyst", "specialist", "Insights", "Compare dated metrics with the goal and state lessons as hypotheses.")]),
}

# (id, section, kind, name, input, steps as (role, stage, title, objective, output[, human]))
FLOWS = [
    ("W1", "Direction", "generate", "Genre and product marketing direction", "The product type (novel, comics, short film, full film, game or audio) and any owner limits.", [
        ("Audience Research Analyst", "Evidence", "Check what research exists and how old it is", "List the research for this genre and product with its date; mark what is older than 180 days or missing.", "Research list with dates and gaps."),
        ("Audience Research Analyst", "Evidence", "Research audience and comparable works", "Who buys or watches, where they are, comparable works and what they did. Cite a source for every claim.", "Findings with sources, gaps and implications."),
        ("Creative Strategist", "Direction", "Write the marketing direction", "Audience, promise, hook, tone, spoiler limit, content warnings, do, don't and preferred channels. Mark each as evidence or hypothesis.", "A direction note."),
        ("Direction Product Owner", "Approval", "Approve the direction", "A person accepts the direction or sends it back.", "Approved or reasons.", HUMAN)]),
    ("W2", "Publishing", "audit", "Channel rules review", "The channels to review.", [
        ("Channel Rules Researcher", "Channels", "Collect each channel's current rules", "For each channel give formats and limits, audience, money model, AI rule, content rule, exclusivity and API or manual, each with the official page and date read. Never answer from memory: say unverified.", "One entry per channel."),
        ("Rules Verifier", "Channels", "Verify each channel rule at its source", "Open the official page for every rule. For each say supported, partly supported, not supported or unreachable, and quote the deciding line. Mark what you cannot confirm unverified.", "Entries with a verdict per rule."),
        ("Rights and Policy Checker", "Channels", "Mark rule changes and risks", "Compare with the previous entries and list changes that affect planned releases.", "Changes and affected releases."),
        ("Release Critic", "Channels", "Challenge the channel entries", "Which rules rest on one source or on memory, which may have changed, and which planned release they put at risk.", "Weak entries and the releases they affect."),
        ("Publishing Product Owner", "Approval", "Approve the channel entries", "A person checks the sources and accepts the entries.", "Approved or reasons.", HUMAN)]),
    ("W3", "Publishing", "import", "Work intake", "The finished work: title, product type, length for a film, language, source project, files, and for audio the film or game it comes from.", [
        ("Rights and Policy Checker", "Intake", "Record rating, rights and AI use", "State maturity rating, who owns text, art, music and voice, and what was AI-generated. Unknown stays unknown.", "A catalogue record."),
        ("Channel Planner", "Intake", "List the missing files and facts", "Say what is needed before this work can be planned.", "Missing list."),
        ("Publishing Product Owner", "Approval", "Confirm the catalogue record", "A person confirms rights and AI use.", "Confirmed or reasons.", HUMAN)]),
    ("W4", "Publishing", "generate", "Release plan", "The catalogue record, the approved direction and the owner's limits (budget, dates, exclusivity).", [
        ("Channel Planner", "Release plan", "Recommend channels", "Rank primary, reach and support channels with format, audience and reason; list the rejected ones and why.", "Ranked channels."),
        ("Channel Planner", "Release plan", "Order the windows, price and calendar", "Order releases so an early one does not close a later one; give price, exclusivity and dates.", "Release plan."),
        ("Release Critic", "Release plan", "Challenge the release plan", "Check the plan against the verified channel entries and the approved research: order, exclusivity, price, dates, capacity to deliver, and what happens if one window slips.", "Risks and the changes they need."),
        ("Rights and Policy Checker", "Release plan", "Check the plan against rights and rules", "Name every destination that breaks a rights, rating, AI or exclusivity rule, or rests on an unverified rule.", "Pass or problem list."),
        ("Publishing Product Owner", "Approval", "Approve the release plan", "A person approves destinations, price and dates.", "Approved or reasons.", HUMAN)]),
    ("W5", "Publishing", "generate", "Asset kit per channel", "The approved release plan.", [
        ("Asset Lead", "Assets", "List the assets each channel needs", "Cover, trailer, clips, captions, press kit with format and limits.", "Asset list."),
        ("Copy and Asset Adapter", "Assets", "Draft the copy and asset briefs per channel", "Title, description, tags, caption, warnings and AI disclosure per channel; no spoilers.", "One variant per channel."),
        ("Release Operator", "Assets", "Supply or approve the media", "A person makes or approves the media files.", "Files and their checksums or paths.", HUMAN),
        ("Rights and Policy Checker", "Assets", "Validate limits, spoilers and disclosures", "Check each variant against the channel's limits and rules.", "Pass or problem list.")]),
    ("W6", "Publishing", "other", "Publish and verify", "The approved variants and destinations.", [
        ("Rights and Policy Checker", "Publish", "Run the pre-publish check", "Approval still matches files, destinations, visibility and schedule.", "Ready list and blockers."),
        ("Release Operator", "Publish", "Publish and record the addresses", "A person publishes, then checks each destination is live. An unsure outcome is NEEDS_REVIEW, never a blind retry.", "Per destination: state, address, time.", HUMAN),
        ("Live Checker", "Publish", "Verify the live release", "Open every recorded address. Compare files, title, copy, price, visibility, rating and AI disclosure with what was approved. Say matches or differs, and what differs; a person fixes it.", "Per destination: matches or differs, and what.")]),
    ("W7", "Audience", "generate", "Campaign", "The work, its release dates and the goal.", [
        ("Campaign Planner", "Campaign", "Set the goal, audience and phases", "Announcement, teaser, launch and after, each with a measurable aim and call to action.", "Campaign outline."),
        ("Campaign Planner", "Campaign", "Write the content calendar", "Dated posts per channel with the asset each needs.", "Calendar."),
        ("Community and Support Lead", "Campaign", "Plan the community activity", "What is asked of the community and what it gets; no rewards for ratings.", "Community plan."),
        ("Audience Product Owner", "Approval", "Approve the campaign", "A person approves the calendar.", "Approved or reasons.", HUMAN)]),
    ("W8", "Audience", "generate", "Support setup", "The studio or IP and what it can deliver each month.", [
        ("Community and Support Lead", "Support", "Choose the support services", "Compare tips, membership, crowdfunding and direct sale; fees and India payouts with source and date.", "Recommendation."),
        ("Community and Support Lead", "Support", "Design tiers, perks and page copy", "Only perks the studio can really deliver.", "Tiers and page copy."),
        ("Audience Product Owner", "Approval", "Create the accounts", "A person creates accounts and accepts terms.", "Account list or reasons.", HUMAN)]),
    ("W9", "Audience", "feedback", "Release retrospective", "The published posts with their exported metrics and the campaign goal.", [
        ("Insights Analyst", "Insights", "Compare results with the goal", "Use only the given metrics; a missing value is unavailable, not zero; keep platforms apart.", "Results with source and period."),
        ("Insights Analyst", "Insights", "State lessons as hypotheses", "What to repeat, stop and test, each tied to a number.", "Lessons."),
        ("Insights Lead", "Insights", "Propose knowledge notes", "Turn supported lessons into notes for direction and story teams; never change story canon.", "Proposed notes."),
        ("Audience Product Owner", "Approval", "Activate the notes", "A person accepts the notes.", "Accepted notes.", HUMAN)]),
]


def direction(section: str, stage: str, genre: str) -> str:
    hook, do, dont = GENRE_DIRECTION[genre]
    text = f"# {section}: {stage} - {genre}\n\nHook: {hook}\nDo: {do}\nDon't: {dont}\n{DOS}\n"
    return text + ("\n## Channels\n" + CHANNELS + "\n" if section != "Direction" else "")


def seed(ctx) -> dict:
    def upsert(cid, key, req, **match):
        row = next((r for r in studio._rows(ctx, cid, **match) if r["status"] == "active"), None)
        return (studio._simple_update(cid)(ctx, {"id": row["id"]} | req) if row else studio._simple_add(cid)(ctx, req))[key]

    # instruction files are kept per genre, section and stage, not per app: two apps with the same section and stage would overwrite each other
    taken = {(s["section"], s["name"]) for s in studio._rows(ctx, "stages") if s["app"] != APP and s["status"] == "active"}
    clash = sorted((sec, st) for sec, (_, stages, _r) in SECTIONS.items() for st in stages if (sec, st) in taken)
    if clash:
        raise SystemExit(f"stage names already used by another app: {clash}")
    packs = {p["name"]: p["id"] for p in studio._rows(ctx, "genre_packs") if p["status"] == "active"}
    for g in GENRES:
        if g not in packs:
            packs[g] = studio._simple_add("genre_packs")(ctx, {"name": g, "description": f"{g} stories."})["genre_pack"]["id"]
    skill = next((s for s in studio._rows(ctx, "skills", name=SKILL[0])), None) or studio.skill_add(ctx, {"name": SKILL[0], "description": SKILL[1], "text": SKILL[2]})["skill"]
    extra = {k: (next((x for x in studio._rows(ctx, "skills", name=v[0])), None) or studio.skill_add(ctx, {"name": v[0], "description": v[1], "text": v[2]})["skill"])["id"] for k, v in SKILLS.items()}
    qa_ids = [x["id"] for x in studio._rows(ctx, "skills") if x["name"] in QA_SKILLS and x["status"] == "active"]
    if len(qa_ids) < len(QA_SKILLS):
        print("warning: run scripts/qa_skills_seed.py, then this script again: QA leads lack the QA skills")
    held: dict[str, list[str]] = {}

    def skills_of(name: str) -> list[str]:
        return list(dict.fromkeys([skill["id"], *(extra[k] for k in role_skill_keys(name)), *(qa_ids if name.endswith("QA Lead") else [])]))

    def role(name, section, department, level, duty):
        rid = upsert("role_templates", "role_template", {
            "name": name, "app": APP, "section": section, "department": department, "level": level, "responsibility": duty,
            "goalTemplate": duty[:-1] + ("." if level == "head" else " for {genre} works."), "skillIds": skills_of(name), "source": SOURCE}, app=APP, name=name)["id"]
        held[rid] = skills_of(name)
        return rid

    def task(role_id, title, stage_id, objective, out, kind="", runtimes=(), reviews=(), inp="The project input and the earlier steps' output."):
        return upsert("task_templates", "task_template", {
            "roleTemplateId": role_id, "title": title, "stage": [stage_id], "objective": objective, "inputSpec": inp, "outputSchema": out, "acceptance": OK,
            "tools": ["web"] if title in WEB else [], "kind": kind, "runtimes": list(runtimes), "reviews": list(reviews), "skillIds": held.get(role_id) or [skill["id"]], "source": SOURCE}, role_template_id=role_id, title=title)["id"]

    for name, duty in DIRECTORS:
        role(name, "App", "App", "director", duty)
    ids, stage_ids, qa = {}, {}, {}
    for section, (head, stages, roles) in SECTIONS.items():
        for n, name in enumerate(stages, 1):
            stage_ids[section, name] = upsert("stages", "stage", {"app": APP, "section": section, "position": n, "name": name, "description": f"{name} work of {section}.",
                                                                  "output": f"The {name.lower()} result."}, app=APP, section=section, name=name)["id"]
        ids[section, "head"] = role(f"{section} Section Head", section, section, "head", head)
        for name, level, department, duty in roles:
            ids[name] = role(name, section, department, level, duty)
        qa[section] = role(f"{section} QA Lead", section, QA, "lead", f"Decide whether {section.lower()} work may go on, and name who must fix what.")

    made = []
    for fid, section, kind, name, inp, steps in FLOWS:
        out_steps, work = [], []
        for role_name, stage, title, objective, out, *human in steps:
            approval = stage == "Approval"
            tid = task(ids[role_name], title, stage_ids[section, stage], objective, out, runtimes=["human"] if human else [])
            if approval:
                owner_step = (tid, title)
                continue
            out_steps.append({"key": f"s{len(out_steps) + 1}", "taskTemplateId": tid, "dependsOn": [out_steps[-1]["key"]] if out_steps else []})
            if not human:
                work.append(tid)
        # QA before a person decides: plain-code measures, then the QA lead's verdict
        last_stage = stage_ids[section, next(s[1] for s in reversed(steps) if s[1] != "Approval")]
        checks = [(task(qa[section], f"Measure the {name.lower()} outputs", last_stage, "Deterministic checks: whole, valid, no placeholders, not cut off.", "JSON measures report.",
                        "qa_check", ["deterministic"], work), "qa-measure"),
                  (task(qa[section], f"Sign off: {name.lower()}", last_stage, "Pass or rework, with a score and each problem naming its task. Fail any claim without a source and any spoiler.", SIGNOFF,
                        "qa_signoff"), "qa-signoff")]
        for tid, key in checks:
            out_steps.append({"key": key, "taskTemplateId": tid, "dependsOn": [out_steps[-1]["key"]]})
        if steps[-1][1] == "Approval":
            out_steps.append({"key": "approve", "taskTemplateId": owner_step[0], "dependsOn": ["qa-signoff"]})
        full = f"{fid} {name}"
        req = {"name": full, "app": APP, "section": section, "kind": kind, "steps": out_steps, "inputSpec": inp, "description": f"{name}. A person does every step that publishes, spends, generates or approves."}
        old = next((w for w in studio._rows(ctx, "workflows", app=APP, name=full) if w["status"] == "active"), None)
        made.append((workflows.workflow_update(ctx, {"workflowId": old["id"]} | req) if old else workflows.workflow_add(ctx, req))["workflow"]["id"])

    shared = [r["id"] for r in studio._rows(ctx, "role_templates", app=APP) if r["status"] == "active" and r["level"] in studio.SHARED]
    studio.app_team_create(ctx, {"app": APP, "roleTemplateIds": shared})
    divisions = {d["name"]: d["id"] for d in studio._rows(ctx, "divisions", app=APP) if d["status"] == "active"}
    for section, (_, stages, roles) in SECTIONS.items():
        for genre in GENRES:
            name = f"{NAME} {section} - {genre}"
            if name in divisions:
                studio.division_grow(ctx, {"divisionId": divisions[name]})
            else:
                divisions[name] = studio.division_create(ctx, {"name": name, "app": APP, "genrePackId": packs[genre], "roleTemplateIds": [ids[r[0]] for r in roles] + [qa[section]]})["divisionId"]

    for genre in GENRES:
        for section, (_, stages, _roles) in SECTIONS.items():
            for stage in stages:
                vfs.write(ctx, briefs.direction_file(ctx, packs[genre], section, stage), direction(section, stage, genre))
    ctx.db.commit()
    return {"workflows": made, "divisions": sorted(divisions), "people": sum(e["app"] == APP and e["status"] == "active" for e in studio._rows(ctx, "virtual_employees"))}


def main() -> int:
    base = default_context()
    ctx = studio.studio_ctx(base)
    try:
        ctx.db.commit()
        db = studio.studio_root(ctx) / "riddhi.sqlite"
        shutil.copy2(db, db.with_name(f"riddhi.sqlite.before-{SOURCE}.bak"))
        r = seed(ctx)
        print(f"{db}\nworkflows: {len(r['workflows'])}, divisions: {len(r['divisions'])}, people: {r['people']}")
    finally:
        ctx.db.close()
        base.db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
