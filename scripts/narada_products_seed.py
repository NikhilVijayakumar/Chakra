"""NaradaSutra's product teams: a head per product (Film, Game, Novel, Comics, Audio, Audiobook), one division per genre, and three workflows each:
market research BEFORE development, product definition, and platform requirements. Variants and areas of work come from NaradaSutra's kit/products.yaml.
Safe to run again.   python scripts/narada_products_seed.py <Naradasutra folder>
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

import narada_studio_seed as studio_seed  # noqa: E402  the shared team-and-workflow builder
from narada_studio_seed import CHANNELS, DOS, GENRE_DIRECTION, HUMAN  # noqa: E402

if len(sys.argv) < 2:
    raise SystemExit("usage: python scripts/narada_products_seed.py <Naradasutra folder>")
PRODUCTS = yaml.safe_load((Path(sys.argv[1]) / "backend/src/naradasutra/kit/products.yaml").read_text("utf-8"))

RESEARCH = ("Every market claim needs a source address and the date it was read. If you cannot browse, say 'from model memory, unverified' on each such claim; "
            "never present memory as a current trend. Separate evidence, owner constraints and your own hypotheses. Say what you could not find.")


def section(product: str) -> tuple:
    title = product.title()
    return (f"Keep every {product} decision of every genre researched before money or work is spent.",
            ("Market research", "Product definition", "Platform rules", "Go or no-go"),
            [(f"{title} Market Owner", "owner", "Product", f"Own one genre's {product} proposals and decide what goes to development."),
             (f"{title} Research Lead", "lead", "Research", f"Own the evidence on the {product} market."),
             (f"{title} Trend Analyst", "specialist", "Research", f"Find what is current in {product}: audience, comparables, prices and trends by variant."),
             (f"{title} Platform Specialist", "specialist", "Research", f"Find where {product} is published, with requirements, guidelines, APIs and analytics."),
             (f"{title} Product Lead", "lead", "Definition", f"Own the {product} definition: variant, scope and areas of work."),
             (f"{title} Creative Planner", "specialist", "Definition", f"Say what a {product} of this genre includes and leaves out, and how it is marketed."),
             (f"{title} Audience Analyst", "specialist", "Research", f"Find who reads, watches or plays {product}, where they are and what they pay for."),
             (f"{title} Comparables Analyst", "specialist", "Research", f"Find comparable {product} works and what happened to them."),
             (f"{title} Revenue Analyst", "specialist", "Research", f"Find prices, fees, payouts and realistic income of {product}, including payouts to India."),
             (f"{title} Format Analyst", "specialist", "Research", f"Find the formats of {product}, what each takes to make and what each earns."),
             (f"{title} Rights Analyst", "specialist", "Research", f"Find rights, AI-content and content rules that limit a {product} on each platform."),
             (f"{title} Source Verifier", "specialist", "Research", f"Re-open every source another analyst cited and say whether it supports the claim. You did not write the claims."),
             (f"{title} Critical Reviewer", "specialist", "Research", f"Challenge the findings: what is unsupported, one-sided or contradicted, and what would change the conclusion.")])


def flows(n: int, product: str) -> list[tuple]:
    t = product.title()
    owner, analyst, platform, planner = (f"{t} {x}" for x in ("Market Owner", "Trend Analyst", "Platform Specialist", "Creative Planner"))

    def go(title: str) -> tuple:
        return (owner, "Go or no-go", title, "A person decides: go, change or stop, with the reason.", "Decision.", HUMAN)

    lead, verifier, critic = f"{t} Research Lead", f"{t} Source Verifier", f"{t} Critical Reviewer"
    audience, comps, revenue, fmt, rights = (f"{t} {x}" for x in ("Audience Analyst", "Comparables Analyst", "Revenue Analyst", "Format Analyst", "Rights Analyst"))
    LEDGER = "Every claim is one row: claim, source address, date read, and 'evidence', 'owner constraint' or 'hypothesis'."
    VERIFY = ("Open every source address in the earlier steps. For each claim say supported, partly supported, not supported or source unreachable, and quote the line that decides it. "
              "A claim you cannot confirm is marked unverified; do not repair it or add claims.")
    CHALLENGE = ("Attack the findings: which claims rest on one source, on press or on memory; what evidence points the other way; what is missing for this decision; what would change the "
                 "conclusion. Say which unverified claims must not be relied on.")
    return [
        (f"M{n}1", t, "generate", f"{t}: market research before development",
         f"The {product} idea or pitch, the owner's limits (money, time, tools) and, only if wanted, a genre. Research the product and its formats and platforms in general; a genre only narrows the audience.", [
            (lead, "Market research", "Scope the research", "List the decisions this research must support, the questions, the evidence that will count, what we already hold (read it first, with dates) and what is missing.", "Questions, evidence standard, existing research and gaps."),
            (audience, "Market research", f"Research the {product} audience", f"{RESEARCH} {LEDGER} Who they are, where they are, what they read, watch or play and pay for, and what they are tired of.", "Audience findings in the ledger."),
            (comps, "Market research", f"Find comparable {product} works and their results", f"{RESEARCH} {LEDGER} Recent comparables, how each did, what was different about the ones that worked.", "Comparables in the ledger."),
            (revenue, "Market research", "Work out prices, fees and realistic income", f"{RESEARCH} {LEDGER} Typical price, platform fee, payout rules for an Indian account, and a low, middle and high income range with the assumption behind each.", "Money findings in the ledger."),
            (fmt, "Market research", f"Compare the formats of a {product}", f"{RESEARCH} {LEDGER} Each format: what it takes to make, how long, how it earns, and the cheapest way to test demand.", "Format table in the ledger."),
            (rights, "Market research", "Find the rights and AI-content limits", f"{RESEARCH} {LEDGER} Per format and platform: AI disclosure and ban rules, rights and licence limits, content rules, each from the official page.", "Rules in the ledger."),
            (verifier, "Market research", "Verify every source", f"{RESEARCH} {VERIFY}", "The ledger with a verdict on every claim."),
            (critic, "Market research", "Challenge the findings", CHALLENGE, "Weak claims, contrary evidence, gaps, and what would change the conclusion."),
            (lead, "Market research", "Review and conclude", "Reconcile the findings with the verification and the challenge. Drop or label what failed. Rank the formats and platforms, give the cheap test for the top two, and state how sure we are and why.", "Ranked formats and platforms, the cheap test, confidence, open gaps."),
            go("Decide whether to develop")]),
        (f"M{n}2", t, "generate", f"{t}: product definition and creative direction", "The approved research and the chosen format.", [
            (planner, "Product definition", "Write the creative direction", "Audience, promise, hook, tone, what to include, what to leave out, content warnings, and the marketing angle. Tie every choice to a ledger row.", "Direction with do and don't, each tied to evidence."),
            (planner, "Product definition", "Write the marketing angle", "Say how this product is introduced to its audience: the one-line angle, the first thing shown, what is held back and why. Tie it to a verified ledger row or mark it a hypothesis.", "Marketing angle."),
            (planner, "Product definition", "Say what to include and what to leave out", "List what a product of this genre must include to satisfy its audience and what to leave out, each tied to a ledger row or marked a hypothesis.", "Include and leave-out list."),
            (f"{t} Product Lead", "Product definition", "Choose the variant and the scope", "Choose the variant and the scope (length, size, number of parts) that the research supports and the studio can make. Say what it costs in time and tools and what the cheapest test is.", "Variant and scope with cost."),
            (f"{t} Product Lead", "Product definition", "Define the product and its areas of work", "Length or scope, deliverables, each area of work with who does it, tools, order, risks and marketing moments during development.", "Product definition."),
            (critic, "Product definition", "Challenge the definition against the research", "Which choices have no evidence behind them, which contradict the research, and what is missing for the team to start.", "List of unsupported or conflicting choices."),
            (lead, "Product definition", "Check the definition", "Every choice in the definition points to a verified ledger row or is marked a hypothesis. Send back what does not.", "Pass or the list to fix."),
            go("Approve the definition")]),
        (f"M{n}3", t, "audit", f"{t}: platform requirements and guidelines", "The chosen format and the platforms to consider (empty: all that fit).", [
            (platform, "Platform rules", "List platforms with requirements and guidelines", f"{RESEARCH} {LEDGER} Per platform: files and limits, content and AI rules, exclusivity, fees and payout, review time, from its official page.", "One entry per platform."),
            (platform, "Platform rules", "Check publishing and analytics APIs", f"{RESEARCH} {LEDGER} Per platform: can an app create a draft, publish or schedule, and read analytics; access approval, quota and cost; else manual or CSV.", "API table."),
            (rights, "Platform rules", "Check each platform against rights and AI rules", f"{RESEARCH} {LEDGER} Which platforms allow this product as made, with its AI use and rights, and which do not.", "Allowed, conditional or blocked, per platform."),
            (revenue, "Platform rules", "Compare what each platform pays", f"{RESEARCH} {LEDGER} Fees, payout threshold, payout route to India, and a realistic first-year income per platform.", "Money per platform."),
            (verifier, "Platform rules", "Verify every source", f"{RESEARCH} {VERIFY}", "The entries with a verdict on every claim."),
            (critic, "Platform rules", "Challenge the platform entries", CHALLENGE, "Weak entries, rules that may have changed, gaps."),
            (planner, "Platform rules", "Write the marketing tips per platform", "What works on each for this product; label tips without evidence as hypotheses.", "Tips per platform."),
            go("Approve the platform entries")]),
    ]


studio_seed.APP, studio_seed.SOURCE, studio_seed.NAME = "naradasutra", "narada-products", "Naradasutra"
studio_seed.SKILL = ("Research before building", "Rules for every Naradasutra product team.", RESEARCH + " You recommend; a person decides, spends and publishes.")
studio_seed.SECTIONS = {p.title(): section(p) for p in PRODUCTS}
studio_seed.FLOWS = [f for n, p in enumerate(PRODUCTS, 1) for f in flows(n, p)]


def direction(sec: str, stage: str, genre: str) -> str:
    hook, do, dont = GENRE_DIRECTION[genre]
    p = PRODUCTS[sec.lower()]
    return (f"# {sec}: {stage} - {genre}\n\nStarting hypotheses, to confirm by research.\nHook: {hook}\nDo: {do}\nDon't: {dont}\n{DOS}\n\n"
            f"Variants: {', '.join(p['variants'])}\nAreas of work: {', '.join(p['areas'])}\n" + (f"Owner's starting preferences (confirm or challenge by research): {'; '.join(p['preferences'])}\n" if p.get("preferences") else "") + f"\n{RESEARCH}\n" + ("\n## Channels\n" + CHANNELS + "\n" if stage == "Platform rules" else ""))


studio_seed.direction = direction
# the research and platform steps search the web
studio_seed.WEB = {step[2] for f in studio_seed.FLOWS for step in f[5] if step[1] in ("Market research", "Platform rules") and "source" in step[3]}

if __name__ == "__main__":
    raise SystemExit(studio_seed.main())
