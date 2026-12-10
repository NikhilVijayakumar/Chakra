"""NaradaSutra's product teams: a head per product (Film, Game, Novel, Comics, Audio), one division per genre, and three workflows each:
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
             (f"{title} Creative Planner", "specialist", "Definition", f"Say what a {product} of this genre includes and leaves out, and how it is marketed.")])


def flows(n: int, product: str) -> list[tuple]:
    t = product.title()
    owner, analyst, platform, planner = (f"{t} {x}" for x in ("Market Owner", "Trend Analyst", "Platform Specialist", "Creative Planner"))

    def go(title: str) -> tuple:
        return (owner, "Go or no-go", title, "A person decides: go, change or stop, with the reason.", "Decision.", HUMAN)

    return [
        (f"M{n}1", t, "generate", f"{t}: market research before development", "The idea or pitch, the genre, any variant already preferred and the owner's limits (money, time, tools).", [
            (analyst, "Market research", f"Research audience and trends per {product} variant", f"{RESEARCH} For each variant worth considering: audience, where they are, current trend, comparables with how they did, price and effort.", "Findings per variant with sources and gaps."),
            (analyst, "Market research", f"Find what to include and avoid in {product}", f"{RESEARCH} From reviews and comparables: what this genre's audience wants, rejects and is tired of.", "Include and avoid lists with evidence."),
            (planner, "Product definition", "Recommend variants for this idea", "Rank at most three variants: fit, effort, risk, how it earns, what would prove demand cheaply.", "Ranked variants and a cheap test."),
            go("Decide whether to develop")]),
        (f"M{n}2", t, "generate", f"{t}: product definition and creative direction", "The approved research and the chosen variant.", [
            (planner, "Product definition", "Write the creative direction", "Audience, promise, hook, tone, what to include, what to leave out, content warnings, and the marketing angle.", "Direction with do and don't."),
            (f"{t} Product Lead", "Product definition", "Define the product and its areas of work", "Length or scope, deliverables, each area of work with who does it, tools, order, risks and marketing moments during development.", "Product definition."),
            go("Approve the definition")]),
        (f"M{n}3", t, "audit", f"{t}: platform requirements and guidelines", "The chosen variant and the platforms to consider (empty: all that fit).", [
            (platform, "Platform rules", "List platforms with requirements and guidelines", f"{RESEARCH} Per platform: files and limits, content and AI rules, exclusivity, fees and payout, review time, from its official page.", "One entry per platform."),
            (platform, "Platform rules", "Check publishing and analytics APIs", f"{RESEARCH} Per platform: can an app create a draft, publish or schedule, and read analytics; access approval, quota and cost; else manual or CSV.", "API table."),
            (planner, "Platform rules", "Write the marketing tips per platform", "What works on each for this genre and variant; label tips without evidence as hypotheses.", "Tips per platform."),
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
            f"Variants: {', '.join(p['variants'])}\nAreas of work: {', '.join(p['areas'])}\n\n{RESEARCH}\n" + ("\n## Channels\n" + CHANNELS + "\n" if stage == "Platform rules" else ""))


studio_seed.direction = direction
# the research and platform steps search the web
studio_seed.WEB = {step[2] for f in studio_seed.FLOWS for step in f[5] if step[1] in ("Market research", "Platform rules") and "source" in step[3]}

if __name__ == "__main__":
    raise SystemExit(studio_seed.main())
