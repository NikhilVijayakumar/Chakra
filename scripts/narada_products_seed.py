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
from narada_flows import AFTER  # noqa: E402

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
            (comps, "Market research", f"Find comparable {product} works and their results", f"{RESEARCH} {LEDGER} Recent comparables, how each did, what was different about the ones that worked. The genre's audience is already researched (R1, A1): read it, do not repeat it.", "Comparables in the ledger."),
            (revenue, "Market research", f"Work out prices, fees, formats and rights for a {product}", f"{RESEARCH} {LEDGER} Typical price, platform fee, payout rules for an Indian account and a low, middle and high income range with the assumption behind each; then each format (what it takes to make, how long, how it earns, the cheapest way to test demand) and, per format and platform, the AI disclosure and ban rules, rights and licence limits from the official page.", "Money, format and rights findings in the ledger."),
            (verifier, "Market research", "Verify every source and challenge the findings", f"{RESEARCH} {VERIFY} Then: {CHALLENGE}", "The ledger with a verdict on every claim, weak claims, contrary evidence, gaps, and what would change the conclusion."),
            (lead, "Market research", "Review and conclude", "Reconcile the findings with the verification and the challenge. Drop or label what failed. Rank the formats and platforms, give the cheap test for the top two, and state how sure we are and why.", "Ranked formats and platforms, the cheap test, confidence, open gaps."),
            go("Decide whether to develop")]),
        (f"M{n}2", t, "generate", f"{t}: product definition and creative direction check", "The approved research and the chosen format.", [
            (planner, "Product definition", "Compare the locked creative direction with the research", "The creative team has set the direction: read it, do not write or change it and do not propose story, hook or character choices. Put each locked choice next to the ledger: matches, partly matches or conflicts, with the source and date. List the conflicts and what each costs; the creative team and the owner decide. Add what the research says about marketing this product (the angle that worked for comparables), marked evidence or hypothesis.", "Comparison table, conflicts with cost, marketing evidence."),
            (f"{t} Product Lead", "Product definition", "Define the product and its areas of work", "Choose the variant and the scope (length, size, number of parts) that the research supports and the studio can make; say what it costs in time and tools and the cheapest test. Then: deliverables, each area of work with who does it, tools, order, risks and marketing moments during development.", "Product definition with variant, scope and cost."),
            (critic, "Product definition", "Check the definition against the research", "Which choices have no evidence behind them, which contradict the research, and what is missing for the team to start. Every choice must point to a verified ledger row or be marked a hypothesis; send back what does not.", "Pass, or the list to fix."),
            go("Approve the definition")]),
        (f"M{n}3", t, "audit", f"{t}: platform requirements and guidelines", "The chosen format and the platforms to consider (empty: all that fit).", [
            (platform, "Platform rules", "List platforms with requirements, guidelines and APIs", f"{RESEARCH} {LEDGER} Per platform: files and limits, content and AI rules, exclusivity, fees and payout, review time, from its official page; and whether an app can create a draft, publish or schedule and read analytics (access approval, quota and cost; else manual or CSV).", "One entry per platform, with an API table."),
            (rights, "Platform rules", "Check each platform against rights and AI rules, and compare what each pays", f"{RESEARCH} {LEDGER} Which platforms allow this product as made, with its AI use and rights (allowed, conditional or blocked); and per platform: fees, payout threshold, payout route to India and a realistic first-year income.", "Rules and money per platform."),
            (verifier, "Platform rules", "Verify every source and challenge the platform entries", f"{RESEARCH} {VERIFY} Then: {CHALLENGE}", "The entries with a verdict on every claim, weak entries, rules that may have changed, gaps."),
            (planner, "Platform rules", "Write the marketing tips per platform", "What works on each for this product; label tips without evidence as hypotheses.", "Tips per platform."),
            go("Approve the platform entries")]),
    ]


SHARED = "Product"  # the one team that researches every product at once, per genre


def shared_flow() -> tuple:
    """M1: one market research for all products of a genre. Each step covers every product (a section per product), so the sources are read once and the products are compared side by side."""
    t, every = SHARED, ", ".join(PRODUCTS)
    owner, lead, comps, revenue, verifier = (f"{t} {x}" for x in ("Market Owner", "Research Lead", "Comparables Analyst", "Revenue Analyst", "Source Verifier"))
    LEDGER = "Every claim is one row: claim, source address, date read, and 'evidence', 'owner constraint' or 'hypothesis'."
    ALL = f"Cover every product in this order, one section each: {every}. Share what is common to several products once and say which products it holds for."
    return ("M1", SHARED, "generate", "Product market research (all products)",
            f"The genre and the owner's limits (money, time, tools). One pass for all products ({every}); the genre's audience is already researched (R1, A1): read it, do not repeat it.", [
        (lead, "Market research", "Scope the research", f"For each product ({every}) list the decisions this research must support, the questions, the evidence that will count, what we already hold (read it first, with dates) and what is missing.", "Questions, evidence standard, existing research and gaps."),
        (comps, "Market research", "Find comparable works and their results", f"{RESEARCH} {LEDGER} {ALL} Recent comparables, how each did, what was different about the ones that worked.", "Comparables in the ledger, a section per product."),
        (revenue, "Market research", "Work out prices, fees, formats and rights", f"{RESEARCH} {LEDGER} {ALL} Typical price, platform fee, payout rules for an Indian account and a low, middle and high income range with the assumption behind each; each format (what it takes to make, how long, how it earns, the cheapest way to test demand); and per format and platform the AI disclosure and ban rules, rights and licence limits from the official page.", "Money, format and rights findings in the ledger, a section per product."),
        (verifier, "Market research", "Verify every source and challenge the findings", f"{RESEARCH} Open every source address in the earlier steps. For each claim say supported, partly supported, not supported or source unreachable, and quote the line that decides it; mark what you cannot confirm unverified and do not repair it. Then attack the findings: which claims rest on one source, on press or on memory; what points the other way; what is missing; what would change the conclusion.", "The ledger with a verdict on every claim, weak claims, gaps."),
        (lead, "Market research", "Review and conclude", f"Reconcile the findings with the verification and challenge. Drop or label what failed. For each product ({every}) rank its formats and platforms, give the cheap test for the top two, and state how sure we are and why. Name what the products share.", "Per product: ranked formats and platforms, the cheap test, confidence, open gaps."),
        (owner, "Go or no-go", "Decide which products to develop", "A person decides, per product: go, change or stop, with the reason.", "Decision per product.", HUMAN)])


studio_seed.APP, studio_seed.SOURCE, studio_seed.NAME = "naradasutra", "narada-products", "Naradasutra"
studio_seed.SKILL = ("Research before building", "Rules for every Naradasutra product team.", RESEARCH + " You recommend; a person decides, spends and publishes.")
studio_seed.SECTIONS = {SHARED: section("product"), **{p.title(): section(p) for p in PRODUCTS}}
studio_seed.FLOWS = [shared_flow()] + [f for n, p in enumerate(PRODUCTS, 1) for f in flows(n, p)]
# ponytail: M?1 (per-product market research) stays defined but OFF: only the project research (product_research_seed.py) reuses its steps, because a project can use only roles of its own product's team. The genre page runs M1 once for all products.
MARKET_OFF = tuple(f"M{n}1" for n in range(1, len(PRODUCTS) + 1))
studio_seed.OFF = (*studio_seed.OFF, *MARKET_OFF)
AFTER.update({"M1": ["R3"], **{f"M{n}{k}": [f"M{n}2" if k == 3 else "M1"] + (["W2"] if k == 3 else []) for n in range(1, len(PRODUCTS) + 1) for k in (2, 3)}})


def direction(sec: str, stage: str, genre: str) -> str:
    hook, do, dont = GENRE_DIRECTION[genre]
    if sec == SHARED:
        return f"# {sec}: {stage} - {genre}\n\nStarting hypotheses, to confirm by research.\nHook: {hook}\nDo: {do}\nDon't: {dont}\n{DOS}\n\nProducts: {', '.join(PRODUCTS)}\n\n{RESEARCH}\n"
    p = PRODUCTS[sec.lower()]
    return (f"# {sec}: {stage} - {genre}\n\nStarting hypotheses, to confirm by research.\nHook: {hook}\nDo: {do}\nDon't: {dont}\n{DOS}\n\n"
            f"Variants: {', '.join(p['variants'])}\nAreas of work: {', '.join(p['areas'])}\n" + (f"Owner's starting preferences (confirm or challenge by research): {'; '.join(p['preferences'])}\n" if p.get("preferences") else "") + f"\n{RESEARCH}\n" + ("\n## Channels\n" + CHANNELS + "\n" if stage == "Platform rules" else ""))


studio_seed.direction = direction
# the research and platform steps search the web
studio_seed.WEB = {step[2] for f in studio_seed.FLOWS for step in f[5] if step[1] in ("Market research", "Platform rules") and "source" in step[3]}

if __name__ == "__main__":
    raise SystemExit(studio_seed.main())
