"""Dhi's product divisions, taken from the AI divisions that already exist, and NaradaSutra's project research workflow per product.

    python scripts/product_research_seed.py        # safe to run again: what exists is left alone

A product is a section of the creative apps (Film, Comics, Novel, Game, Audio, Audiobook); its divisions are the genres that have a team for it.
Plot is listed with them though nobody sells it, because every product is built from it; NaradaSutra's Direction team of the genre does its research.
The workflow is made of the steps NaradaSutra already has (market research, then creative direction), so no new role is needed.
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import dhi, insight, studio, workflows  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402

PRODUCTS = {insight.PLOT: "plot", "Film": "films", "Comics": "comics", "Novel": "novels", "Game": "games", "Audio": "audio", "Audiobook": "audiobooks"}


def seed_divisions(sctx) -> int:
    """One Dhi division per product and genre that NaradaSutra has a team for, in the company that holds the product."""
    base = studio.company(sctx)
    import dataclasses
    d = dataclasses.replace(sctx, db=base, cdb=None)
    packs = {g["id"]: g["name"] for g in studio._rows(sctx, "genre_packs")}
    teams = sorted({(studio.division_section(sctx, x), packs.get(x["genre_pack_id"], "")) for x in studio._rows(sctx, "divisions")
                    if x["app"] == "naradasutra" and x["status"] == "active"})
    holds = {p["product"]: p.get("company", "") for p in dhi.stored(d, "portfolio")}
    if "Audiobook" not in holds and holds.get("Audio"):  # an audiobook is made by the company that makes the novels and audio: add it to the portfolio
        dhi._put(dhi.db(d), "portfolio", dhi.next_id(d, "portfolio", "POR-"), {"product": "Audiobook", "domain": "audiobooks", "readiness": "", "remaining_hours": "", "notes": "", "status": "proposed", "company": holds["Audio"]}, "seed")
        holds["Audiobook"] = holds["Audio"]
    holds[insight.PLOT] = holds.get("Novel", "")  # plot sits with the company that makes the stories
    teams += [(insight.PLOT, genre) for section, genre in teams if section == insight.TEAM_SECTION[insight.PLOT]]
    have = {(r.get("product"), r.get("division")) for r in dhi.stored(d, "divisions")}
    made = 0
    for product, genre in teams:
        if product not in PRODUCTS or not genre or (product, genre) in have or not holds.get(product):
            continue
        dhi._put(dhi.db(d), "divisions", dhi.next_id(d, "divisions", "DIV"), {"division": genre, "product": product, "domain": PRODUCTS[product], "readiness": "", "notes": "",
                                                                             "status": "proposed", "company": holds[product]}, "seed")
        made += 1
    dhi.db(d).commit()
    return made


def seed_workflows(sctx) -> int:
    """The project research and advice workflows are built from the division workflows as they are now, and rebuilt (not skipped) when they exist, so a deeper division workflow reaches them."""
    flows = [w for w in studio._rows(sctx, "workflows") if w["app"] == "naradasutra" and w["status"] == "active"]
    made = 0

    def put(req: dict) -> None:
        nonlocal made
        old = next((w for w in flows if w["name"] == req["name"]), None)
        workflows.workflow_update(sctx, {"workflowId": old["id"]} | req) if old else workflows.workflow_add(sctx, req)
        made += 1

    def part(w: dict, prefix: str) -> list[dict]:
        return [s | {"key": prefix + s["key"], "dependsOn": [prefix + d for d in s["dependsOn"]]} for s in json.loads(w["steps"])]

    def take(w: dict, title_starts: str, key: str) -> dict:  # one step of a workflow, found by its task's title
        tpl = {t["id"]: t["title"] for t in studio._rows(sctx, "task_templates")}
        step = next(s for s in json.loads(w["steps"]) if tpl.get(s["taskTemplateId"], "").startswith(title_starts))
        return step | {"key": key, "dependsOn": []}

    for product in PRODUCTS:
        if product == insight.PLOT:
            continue
        # M?1 of a product is switched off (the genre page runs one M1 for all products) but its steps stay: a project can use only the roles of its own product's team
        market = next((w for w in studio._rows(sctx, "workflows") if w["app"] == "naradasutra" and w["section"] == product and "market research" in w["name"] and w["status"] != "retired"), None)
        creative = next((w for w in flows if w["section"] == product and "creative direction" in w["name"]), None)
        if not market or not creative:
            continue
        first, then = part(market, "m-"), part(creative, "c-")
        for s in then:
            if not s["dependsOn"]:
                s["dependsOn"] = [first[-1]["key"]]
        put({"name": f"{insight.WORKFLOW} - {product}", "app": "naradasutra", "section": product, "kind": "other", "steps": first + then,
             "inputSpec": "The core idea: story name, setting and premise.",
             "description": "Market research and creative direction for one project before it is built: the division's research workflow, run inside the project."})
        put({"name": f"{insight.ADVICE} - {product}", "app": "naradasutra", "section": product, "kind": "other",
             "steps": [take(market, "Find comparable", "market"), take(creative, "Write the creative direction", "creative")],
             "inputSpec": "The options of a brainstorming.", "description": "Marketing and creative advice before an option is chosen."})
    direction = next((w for w in flows if w["section"] == insight.TEAM_SECTION[insight.PLOT] and "audience research" in w["name"]), None)
    if direction:
        put({"name": f"{insight.WORKFLOW} - {insight.PLOT}", "app": "naradasutra", "section": direction["section"], "kind": "other", "steps": json.loads(direction["steps"]),
             "inputSpec": "The core idea, or the options of a brainstorming.", "description": "Market and creative research for the plot."})
        try:  # ponytail: R1 no longer has these two steps (it is audience research only), so the plot advice workflow is left as it is until it has a source
            advice = [take(direction, "Research who the audience is", "audience"), take(direction, "Find comparable works", "comparables")]
        except StopIteration:
            advice = []
        if advice:
            put({"name": f"{insight.ADVICE} - {insight.PLOT}", "app": "naradasutra", "section": direction["section"], "kind": "other", "steps": advice,
                 "inputSpec": "The options of a brainstorming.", "description": "Market and creative research for the plot."})
    sctx.db.commit()
    return made


def main() -> int:
    sctx = studio.studio_ctx(default_context())
    root = studio.studio_root(sctx)
    sctx.db.commit()
    for path in (root / "riddhi.sqlite", root / "dhi" / "dhi.sqlite"):
        if path.is_file():
            shutil.copy2(path, path.with_name(f"{path.name}.before-product-research-{time.strftime('%Y%m%d-%H%M%S')}.bak"))
    print("divisions added:", seed_divisions(sctx), "| workflows added:", seed_workflows(sctx))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
