"""NaradaSutra's studio: sections Direction, Publishing and Audience, their AI employees (one division per genre) and the workflows W1-W9 of
planning/openspec/changes/naradasutra-publishing-workflows/design.md. Steps marked HUMAN are done by a person: no model publishes, spends or accepts terms.
Safe to run again.   python scripts/narada_studio_seed.py
"""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import briefs, studio, vfs, workflows  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402

APP, SOURCE, NAME = "naradasutra", "narada-publishing", "Naradasutra"
DIRECTORS = (("Production Head", "Coordinate delivery across all products with their section heads and confirm each final product is ready to hand over."),)
# task titles that may search the web when run on claude or codex
WEB = {"Research audience and comparable works", "Collect each channel's current rules", "Choose the support services", "Research the protagonist the audience wants", "Research the antagonist and the crime or pressure", "Research action, tone and endings", "Research looks, period and setting", "Research the target audience and where it lives"}
GENRES = ("Action-crime thriller", "Psychological thriller", "Romantic drama", "Romantic thriller")
HUMAN, QA = True, "Quality assurance"
DROPPED = ("D1", "D4", "W1")  # plan and creative-direction creation is not a workflow: that data is already set (W1 became R1, research only)
OFF = ("W11",)  # defined, switched off until a budget exists (paid advertising)
OWNER_NOTE = ("No person takes part in this workflow: you decide, as the owner of this work, from the evidence and the QA verdict, and give the reason. Where the step is an action outside the studio "
              "(publishing, creating an account, spending money), record the decision and the instruction for whoever does it; never say it was done. ")


def owner_text(text: str) -> str:
    return re.sub(r"\b[Aa] person\b", lambda m: "the owner" if m[0][0] == "a" else "The owner", text)


def owner_step(st: tuple) -> tuple:
    """A step a person decided or did (the approval stage, or marked human) is decided by the owner role it names, an AI employee, with the reason. The flag stays: it keeps the step
    after the stage's sign-off and out of the QA specialists' checks."""
    if st[1] != "Approval" and not any(x is True for x in st[5:]):
        return st
    return (st[0], st[1], st[2], OWNER_NOTE + owner_text(st[3]), *st[4:])


CODE_STEPS = {"Collect sources: ": "sources_collect", "Read sources: ": "sources_read", "Check sources: ": "sources_check"}  # plain code: see researchsteps.py in Chakra
CHECKING = ("Verifier", "Critic", "Reviewer", "Checker", "Operator")  # roles that check or are people: their steps get no QA specialist of their own
REVIEW_OUT = "JSON review: a score from 0 to 10, strengths, and a list of problems each with the taskId, what is wrong and one concrete fix."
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
    "cite": ("Cite every claim", "Every factual claim carries a numbered source so a person can confirm it is not invented.",
             "Cite each factual claim [n] and end the section with the numbered list: title, address, date read, the supporting line. A claim without a source is 'unverified', never fact. Never invent a source, quote or figure."),
    "template": ("Write by template", "Write one section of a report from its outline.",
                 "Use the outline's headings and subsections exactly. Write only the section you were given; other steps write the others. Keep what the genre changes inside the subsections."),
    "decide": ("Decide go, change or stop", "An owner's decision from the evidence and the QA verdict.",
               "Read the QA verdict and the open problems first. Decide go, change or stop and give the reason in one paragraph, naming the evidence and what you accept as a hypothesis. Send back anything unsourced. You decide; you do not research."),
}
ROLE_SKILLS = {
    "Audience Research Analyst": ["audience", "ledger", "cite", "template"], "Genre Knowledge Researcher": ["audience", "ledger", "cite", "template"], "Character Researcher": ["audience", "ledger", "cite", "template"],
    "Report Editor": ["ledger", "template"], "Content Rules Researcher": ["rights", "ledger", "cite", "template"], "Product Knowledge Researcher": ["audience", "ledger", "cite", "template"], "Knowledge Auditor": ["verify", "challenge", "ledger", "template"], "Audience Analyst": ["audience", "ledger"], "Comparables Analyst": ["audience", "ledger"], "Trend Analyst": ["audience", "ledger"],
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
ASPECT_QA = ("Review one aspect of the work", "Benchmark work against its genre", "Review continuity across outputs", "Read a QA measures report")
FORMAT_SKILLS = ("Answer in the exact format",)
LEAD_SKILLS = ("Structured review feedback", "Answer in the exact format")
LEADS: set[str] = set()  # names of the lead roles, filled in seed(); a lead reviews a stage's work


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
- Audio (background score, songs with vocals, soundtrack, ambience; own work or from a film or game): primary a music distributor to Spotify and Apple, Bandcamp; reach YouTube, Shorts; sale asset stores, licensing. Needs music and voice rights; no imitation of real artists.
- Audiobook (a novel read aloud, each its own project): primary YouTube as a video with comic art, and audiobook stores (ACX bars unauthorised AI narration); reach Instagram; support Ko-fi, Patreon, Gumroad. Needs the text rights, voice and tool rights for commercial use, and visuals that move with the story (not one image looping).
- Support, any product: Ko-fi, Buy Me a Coffee, Patreon, YouTube memberships, Kickstarter, Gumroad; India: UPI via Razorpay or Instamojo. Check payout availability."""

# section -> (head's duty, stages, roles as (name, level, department, duty))
SECTIONS = {
    "Direction": ("Keep every genre's marketing direction sourced, dated and consistent.",
                  ("Plan", "Evidence", "Direction", "Approval"),
                  [("Direction Product Owner", "owner", "Strategy", "Own one genre's marketing direction for every product."),
                   ("Creative Strategist", "lead", "Strategy", "Write the audience, promise, hook, do and don't of a genre and product."),
                   ("Audience Research Analyst", "specialist", "Strategy", "Collect dated evidence on audiences and comparable works."),
                   ("Research Lead", "lead", "Research", "Lead the genre research: keep every report to its template, every claim cited, and review each stage before QA."),
                   ("Genre Knowledge Researcher", "specialist", "Research", "Research what a genre is made of: its terms, its types of crime, pressure or relationship, its tropes and what is accurate, each cited."),
                   ("Character Researcher", "specialist", "Research", "Research what the lead, the villain, the supporting cast and the emotional shape of a genre's plot can be: traits, skills, moral complexity, scale, weapons, graphs; each cited."),
                   ("Knowledge Auditor", "specialist", "Research", "Audit the stored knowledge of a genre or product: age, sources, gaps and contradictions, and plan its renewal. You do not rewrite it."),
                   ("Product Knowledge Researcher", "specialist", "Research", "Research what a product (novel, comics, film, game, music, audiobook) is and how it is made, each claim cited."),
                   ("Content Rules Researcher", "specialist", "Research", "Research what the audience, platforms, advertising code and law do not allow, as filter lists of topics and words, each cited and dated."),
                   ("Source Verifier", "specialist", "Research", "Re-open every source a report cites and say whether it supports the claim. You did not write the reports."),
                   ("Report Editor", "specialist", "Research", "Join the sections of a report in the template's order with one source list and mark what the source check could not confirm; never rewrite a section."),
                   ("Scrum Master", "lead", "Delivery", "Run the planning of a research project with the team leads: stories, tasks and blockers."),
                   ("Project Manager", "specialist", "Delivery", "Plan the epics and stories of a research project and the order the data needs."),
                   ("Requirements Analyst", "specialist", "Delivery", "Write what each story must contain so a person can check it.")]),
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
                    ("Source Verifier", "specialist", "Planning", "Re-open every source a report cites and say whether it supports the claim. You did not write the reports."),
                    ("Report Editor", "specialist", "Planning", "Join the sections of a report in the template's order with one source list and mark what the source check could not confirm; never rewrite a section."),
                    ("Live Checker", "specialist", "Production", "After a person publishes, check each destination shows what was approved: files, copy, price, visibility, rating.")]),
    "Audience": ("Keep campaigns honest, deliverable and measured.",
                 ("Campaign", "Support", "Insights", "Approval"),
                 [("Audience Product Owner", "owner", "Community", "Own one genre's campaigns, supporters and lessons."),
                  ("Community and Support Lead", "lead", "Community", "Plan community, memberships and perks the studio can deliver."),
                  ("Campaign Planner", "specialist", "Community", "Plan campaign phases and the content calendar."),
                  ("Insights Lead", "lead", "Insights", "Own what the numbers are allowed to claim."),
                  ("Insights Analyst", "specialist", "Insights", "Compare dated metrics with the goal and state lessons as hypotheses.")]),
}

from narada_flows import AFTER, FLOWS, STANDALONE  # noqa: E402  the workflows: (id, section, kind, name, input, steps)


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
    LEADS.update(r[0] for _, (_h, _s, rs) in SECTIONS.items() for r in rs if r[1] == "lead")
    skill = next((s for s in studio._rows(ctx, "skills", name=SKILL[0])), None) or studio.skill_add(ctx, {"name": SKILL[0], "description": SKILL[1], "text": SKILL[2]})["skill"]
    extra = {k: (next((x for x in studio._rows(ctx, "skills", name=v[0])), None) or studio.skill_add(ctx, {"name": v[0], "description": v[1], "text": v[2]})["skill"])["id"] for k, v in SKILLS.items()}
    qa_ids = [x["id"] for x in studio._rows(ctx, "skills") if x["name"] in QA_SKILLS and x["status"] == "active"]
    if len(qa_ids) < len(QA_SKILLS):
        print("warning: run scripts/qa_skills_seed.py, then this script again: QA leads lack the QA skills")
    held: dict[str, list[str]] = {}

    named = {x["name"]: x["id"] for x in studio._rows(ctx, "skills") if x["status"] == "active"}
    pick = lambda *names: [named[n] for n in names if n in named]  # noqa: E731

    def skills_of(name: str) -> list[str]:
        if name.endswith("QA Lead"):
            return list(dict.fromkeys([skill["id"], *qa_ids]))
        if name.endswith(" QA"):  # an aspect QA specialist
            return list(dict.fromkeys([skill["id"], *pick(*ASPECT_QA)]))
        return list(dict.fromkeys([skill["id"], *(extra[k] for k in role_skill_keys(name)), *pick(*(LEAD_SKILLS if name in LEADS else FORMAT_SKILLS))]))

    def role(name, section, department, level, duty):
        rid = upsert("role_templates", "role_template", {
            "name": name, "app": APP, "section": section, "department": department, "level": level, "responsibility": duty,
            "goalTemplate": duty[:-1] + ("." if level == "head" else " for {genre} works."), "skillIds": skills_of(name), "source": SOURCE}, app=APP, section=section, name=name)["id"]
        held[rid] = skills_of(name)
        return rid

    def task(role_id, title, stage_id, objective, out, kind="", runtimes=(), reviews=(), inp="The project input and the earlier steps' output."):
        code = next((k for p, k in CODE_STEPS.items() if title.startswith(p)), "")  # collecting, reading and checking sources is plain code with no model of its own
        kind, runtimes = code or kind, ["deterministic"] if code else runtimes
        return upsert("task_templates", "task_template", {
            "roleTemplateId": role_id, "title": title, "stage": [stage_id], "objective": objective, "inputSpec": inp, "outputSchema": out, "acceptance": OK,
            "tools": ["web"] if title in WEB or title.startswith(("Section: ", "Verify sources: ")) else [], "kind": kind, "runtimes": list(runtimes), "reviews": list(reviews), "skillIds": held.get(role_id) or [skill["id"]], "source": SOURCE}, role_template_id=role_id, title=title)["id"]

    ids, stage_ids, qa = {}, {}, {}
    for name, duty in DIRECTORS:
        ids[name] = role(name, "App", "App", "director", duty)
    for section, (head, stages, roles) in SECTIONS.items():
        for n, name in enumerate(stages, 1):
            stage_ids[section, name] = upsert("stages", "stage", {"app": APP, "section": section, "position": n, "name": name, "description": f"{name} work of {section}.",
                                                                  "output": f"The {name.lower()} result."}, app=APP, section=section, name=name)["id"]
        ids[section, "head"] = role(f"{section} Section Head", section, section, "head", head)
        for name, level, department, duty in roles:
            ids[name] = ids[section, name] = role(name, section, department, level, duty)  # by name for the callers that have one section; by section and name where a name (Source Verifier, Report Editor) exists in several
        qa[section] = role(f"{section} QA Lead", section, QA, "lead", f"Decide whether {section.lower()} work may go on, and name who must fix what.")

    made, retire_keep, specialists = [], set(), {}
    dept_of = {r[0]: r[2] for _, (_h, _s, rs) in SECTIONS.items() for r in rs}
    for fid, section, kind, name, inp, steps in FLOWS:
        steps = [owner_step(st) for st in steps]  # no person takes part: the owner role decides what a person used to
        out_steps, gate = [], []

        def add(tid, deps):
            key = f"s{len(out_steps) + 1}"
            out_steps.append({"key": key, "taskTemplateId": tid, "dependsOn": list(deps)})
            retire_keep.add(tid)
            return key

        for stage in dict.fromkeys(st[1] for st in steps):
            group, sid = [st for st in steps if st[1] == stage], stage_ids[section, stage]
            if stage == "Approval" or all(any(x is True for x in st[5:]) for st in group):  # the owner decides, after the last stage's sign-off
                for role_name, _, title, objective, out, *extra in group:
                    gate = [add(task(ids.get((section, role_name)) or ids[role_name], title, sid, objective, out), gate)]
                continue
            makers, prev, read_key = [], list(gate), ""
            for role_name, _, title, objective, out, *extra in group:  # extra: True = a person does it; a text = the aspect (default: the role) whose QA specialist checks it
                human = any(x is True for x in extra)
                tid = task(ids.get((section, role_name)) or ids[role_name], title, sid, objective, out, runtimes=[])
                key = add(tid, prev + ([read_key] if read_key and title.startswith(("Section: ", "Assemble: ")) and read_key not in prev else []))  # the writers read the notes themselves
                if title.startswith("Read sources: "):
                    read_key = key
                makers.append((role_name, tid, key, title, human, next((x for x in extra if isinstance(x, str)), role_name)))
                prev = [key]
            # the lead of the makers' department reviews the stage's work
            leads = [r for r in SECTIONS[section][2] if r[1] == "lead"]
            lead = next((r[0] for r in leads if r[2] == dept_of[next(m[0] for m in makers if m[0] in dept_of)]), leads[0][0])
            work = [m for m in makers if not m[4]]
            review = add(task(ids[section, lead], f"Review the {stage.lower()} work ({fid})", sid,
                              f"Review the outputs of the {stage.lower()} stage of {name.lower()}: {'; '.join(m[3] for m in work) or 'the work'}. Say for each whether it does what its task asked, "
                              "what is missing, what is unsourced or unverified, and exactly what the person who made it must fix.", REVIEW_OUT, kind="", inp="The outputs of the stage."), prev)
            # each maker's aspect has its own QA specialist: plain-code measures, a genre benchmark and an in-depth review; checks and people are not reviewed again
            aspects: dict[str, list] = {}
            for m in work:
                if not m[0].endswith(CHECKING) and not m[4]:  # a decision is not checked by a QA specialist
                    aspects.setdefault(m[5], []).append(m)
            qa_keys = []
            for aspect, items in aspects.items():
                role_name = items[0][0]
                qrole = specialists.setdefault(section, {}).setdefault(aspect, role(f"{aspect} QA", section, QA, "specialist", f"Check the {aspect.lower()} work of the {role_name}: measure it, benchmark it against the genre, review it in depth, and tell who made it exactly what to fix."))
                base, names, aimed = aspect.lower(), "; ".join(i[3] for i in items), [i[1] for i in items]
                where = f"{stage}, {fid}"
                deps = [i[2] for i in items]
                what = next(r[3] for r in SECTIONS[section][2] if r[0] == role_name)
                aqa = "The outputs of the work you are aimed at, and the project memory."
                qa_keys += [
                    add(task(qrole, f"Measure the {base} outputs ({where})", sid, f"Run the deterministic checks on the outputs of: {names}. Is each whole, valid, varied, free of placeholders, not cut off, right the first time.",
                             "JSON report: one score and a list of measures for each output, with the start of the output.", "qa_check", ["deterministic"], aimed, aqa), deps),
                    add(task(qrole, f"Benchmark the {base} work against the genre ({where})", sid, f"Score the outputs of: {names}, from 0 to 10 for genre fit, originality, specificity and pressure, against the genre's rules and the "
                             f"project memory. What this work is for: {what} Name the task each problem belongs to and give one concrete fix. List strengths too.", REVIEW_OUT, "qa_review", (), aimed, aqa), deps),
                    add(task(qrole, f"Review the {base} work in depth ({where})", sid, f"Check that the outputs of: {names}, agree with each other and with the project memory: names, facts, sources, dates, plausibility. "
                             f"What this work is for: {what} List every contradiction, unsourced claim and weak point, naming the task and one concrete fix. If nothing is wrong, say so.", REVIEW_OUT, "qa_review", (), aimed, aqa), deps)]
            signed = add(task(qa[section], f"Sign off the {stage.lower()} stage ({fid})", sid, "Read the stage's measures and QA reviews and the lead's review and give a verdict, pass or rework, with a score and a list of problems "
                              "each naming the task it belongs to. Fail any claim without a source and any spoiler.", SIGNOFF, "qa_signoff", inp="The QA measures report, the benchmark and in-depth reviews and the lead's review of the stage."),
                         qa_keys + [review])
            gate = [signed]
        full = f"{fid} {name}"
        req = {"name": full, "app": APP, "section": section, "kind": kind, "steps": out_steps, "inputSpec": inp, "description": f"{name}. Each stage: the specialists, the lead's review, the QA specialist of each aspect "
               "(measure, genre benchmark, in-depth review), the QA lead's sign-off; then a person decides. A person does every step that publishes, spends, generates or approves." + (f" After: {', '.join(AFTER[fid])}." if AFTER.get(fid) else "") + (" Standalone." if fid in STANDALONE else "")}
        rows = studio._rows(ctx, "workflows", app=APP, name=full)
        old = next((w for w in rows if w["status"] == "active"), None) or next(iter(rows), None)
        if fid in OFF:
            req["status"] = "inactive"
        made.append((workflows.workflow_update(ctx, {"workflowId": old["id"]} | req) if old else workflows.workflow_add(ctx, req))["workflow"]["id"])
        print(f"  {full}: {len(out_steps)} steps")

    # a task of this seed that no workflow uses any more (an earlier whole-workflow QA task, a dropped workflow's task) is retired (kept for history)
    for x in studio._rows(ctx, "task_templates"):
        if x["status"] != "retired" and x["id"] not in retire_keep and x["source"] == SOURCE:
            studio._save(ctx, "task_templates", x | {"status": "retired"})

    # workflows that were made and are not wanted any more are switched off; QA specialists no workflow uses any more are retired with their tasks and people (kept for history)
    for w in studio._rows(ctx, "workflows", app=APP):
        if w["status"] == "active" and w["name"].split(" ", 1)[0] in DROPPED:
            workflows.workflow_update(ctx, {"workflowId": w["id"], "status": "inactive"})
        elif w["status"] == "active" and w["name"].split(" ", 1)[0] in {f[0] for f in FLOWS} and w["name"] not in {f"{f[0]} {f[3]}" for f in FLOWS}:  # a flow that was renamed: the old one is switched off
            workflows.workflow_update(ctx, {"workflowId": w["id"], "status": "inactive"})
    used = {i for d in specialists.values() for i in d.values()}
    for r in studio._rows(ctx, "role_templates", app=APP):
        if r["status"] == "active" and r["source"] == SOURCE and r["name"].endswith(" QA") and r["id"] not in used and r["department"] == QA and r["level"] == "specialist":
            for x in studio._rows(ctx, "task_templates"):
                if x["role_template_id"] == r["id"] and x["status"] != "retired":
                    studio._save(ctx, "task_templates", x | {"status": "retired"})
            for e in studio._rows(ctx, "virtual_employees"):
                if e["role_template_id"] == r["id"] and e["status"] != "retired":
                    studio._save(ctx, "virtual_employees", e | {"status": "retired"})
            studio._save(ctx, "role_templates", r | {"status": "retired"})
            print("retired:", r["name"])

    shared = [r["id"] for r in studio._rows(ctx, "role_templates", app=APP) if r["status"] == "active" and r["level"] in studio.SHARED]
    studio.app_team_create(ctx, {"app": APP, "roleTemplateIds": shared})
    divisions = {d["name"]: d["id"] for d in studio._rows(ctx, "divisions", app=APP) if d["status"] == "active"}
    for section, (_, stages, roles) in SECTIONS.items():
        for genre in GENRES:
            name = f"{NAME} {section} - {genre}"
            if name in divisions:
                studio.division_grow(ctx, {"divisionId": divisions[name]})
            else:
                divisions[name] = studio.division_create(ctx, {"name": name, "app": APP, "genrePackId": packs[genre], "roleTemplateIds": [ids[section, r[0]] for r in roles] + [qa[section]] + list(specialists.get(section, {}).values())})["divisionId"]

    for genre in GENRES:
        for section, (_, stages, _roles) in SECTIONS.items():
            for stage in stages:
                vfs.write(ctx, briefs.direction_file(ctx, packs[genre], section, stage), direction(section, stage, genre))
    # no person takes part in the studio's workflows: any step still marked human (the product and project-research workflows, the knowledge handover) is decided by its owner role
    mine = {r["id"] for r in studio._rows(ctx, "role_templates", app=APP)}
    for x in studio._rows(ctx, "task_templates"):
        if x["role_template_id"] in mine and x["status"] != "retired" and "human" in studio.runtimes_of(x.get("runtimes", "")):
            studio._save(ctx, "task_templates", x | {"runtimes": "", "objective": ("" if x["objective"].startswith(OWNER_NOTE) else OWNER_NOTE) + owner_text(x["objective"])})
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
