"""Copy KathaSutra's comic direction into the studio, so a run never reads that repository: per genre and Comics stage the craft standards, brief fields and
direction documents (briefs.direction_file); the genre rules; its stage rubrics for the QA tasks; its comic analyses as skills of the auditors. Run again after KathaSutra changes.

  python scripts/comics_direction_import.py <KathaSutra folder>      (after comics_studio_seed.py)
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from chakra_backend import briefs, studio, vfs  # noqa: E402
from chakra_backend.cli import default_context  # noqa: E402
from chakra_backend.studio import studio_ctx  # noqa: E402

S1, S2, S3, S4, S5, S6 = "Plot intake", "Visual identity", "Scenes and beats", "Pages and panels", "Shot script", "Lettering"
STAGES = (S1, S2, S3, S4, S5, S6)
FOLDER = {"Action-crime thriller": "action-crime-thriller", "Psychological thriller": "psychological-thriller"}  # KathaSutra has no folder for the romantic genres
# stage -> brief fields
FIELDS = {
    S1: ["audience_market", "readership", "genre_treatment", "subgenres", "genre_note", "setting_country", "setting_region", "content_policy", "hard_limits"],
    S2: ["visual_identity", "casting_default", "men", "women", "setting_rule", "design_direction", "creative_direction", "visual_design_guideline", "color_palette", "themes", "setting_design", "hard_limits"],
    S3: ["action_rule", "dialogue_rule", "themes", "page_rhythm", "content_policy", "hard_limits"],
    S4: ["visual_design_guideline", "panel_preferences", "page_rhythm", "action_rule"],
    S5: ["visual_identity", "casting_default", "visual_design_guideline", "color_palette", "setting_design", "vfx", "panel_preferences", "action_rule", "hard_limits"],
    S6: ["dialogue_rule", "lettering_style", "sfx", "page_rhythm", "content_policy"],
}
# numbered direction document of a genre -> the stages that use it (documents of another genre without a number go to every stage)
DOCS = {1: [S2], 2: [S2, S5, S6], 3: [S2], 4: [S2], 5: [S2], 6: [S5], 7: [S4, S5], 8: [S6], 9: [S3, S4], 11: [S2], 12: [S5], 13: [S3, S5], 14: [S3, S5],
        15: [S3, S5], 16: [S2, S5], 17: [S5], 18: [S2], 19: [S5], 20: [S3, S4], 21: [S5], 22: [S5], 23: [S1]}
BENCHMARK_DOC = 24  # quality analysis and weights: for the checkers, every stage
RUBRICS = {S3: "comic_scenes", S4: "comic_pages", S5: "comic_script", S6: "comic_script"}
ANALYSES = {"comic_continuity": "Comics Continuity Auditor", "comic_fidelity": "Comics Fidelity Auditor", "comic_pacing": "Comics Pacing Auditor",
            "comic_visual_variety": "Comics Variety Auditor", "comic_lettering_balance": "Comics Lettering Auditor"}


def load(path: Path) -> dict:
    return yaml.safe_load(path.read_text("utf-8")) or {}


def rubric_text(d: dict) -> str:
    out = [f"## Rubric: {d['title']}", d.get("goal", "")]
    for c in d.get("criteria", []):
        out.append(f"- {c['name']}" + (f" (weight {c['weight']}{', critical' if c.get('critical') else ''})" if c.get("weight") else "") + f": {c.get('judge') or c.get('asks', '')}"
                   + (f" Strong: {c['strong']} Weak: {c['weak']}" if c.get("strong") else ""))
    if d.get("level"):
        out.append(f"{d['level']['name']}: {d['level']['asks']} " + " ".join(f"{k} = {v}." for k, v in d["level"]["anchors"].items()))
    return "\n".join(x for x in out if x)


def main() -> int:
    if len(sys.argv) != 2 or not (Path(sys.argv[1]) / "data" / "kit").is_dir():
        raise SystemExit("usage: python scripts/comics_direction_import.py <KathaSutra folder>")
    kit = Path(sys.argv[1]) / "data" / "kit"
    craft = "\n\n".join(p.read_text("utf-8").strip() for p in sorted([*(kit / "direction/documents/comic").glob("*.md"), *(kit / "knowledge/craft/comic").glob("*.md")]))
    base = load(kit / "direction/base_brief.yaml").get("fixed", {})
    ctx = studio_ctx(default_context())
    try:
        for pack in studio._rows(ctx, "genre_packs"):  # the genre rules every section's brief carries
            if pack["name"] in FOLDER:
                vfs.write(ctx, briefs.genre_rules_file(ctx, pack["id"]), (kit / "genres" / FOLDER[pack["name"]] / "rules.md").read_text("utf-8"))
        print("  ported skills with text:", briefs.import_assets(ctx, "kathasutra", Path(sys.argv[1]))["skills"])
        for pack in studio._rows(ctx, "genre_packs"):
            if not any(d["genre_pack_id"] == pack["id"] and d["status"] == "active" and " Comics - " in d["name"] for d in studio._rows(ctx, "divisions")):
                continue
            fields, rules, docs = dict(base), [], {}
            if pack["name"] in FOLDER:
                genre = kit / "genres" / FOLDER[pack["name"]] / "direction"
                brief = load(genre / "brief.yaml")
                fields |= brief["defaults"].get("shared", {}) | brief["defaults"].get("comic", {})
                rules = brief.get("rules", [])
                for p in sorted((genre / "documents/comic").glob("*.md")):
                    n = int(p.name[:2]) if p.name[:2].isdigit() else 0
                    docs[(n, p.name)] = p.read_text("utf-8").strip()
            else:  # the base brief is written for the crime thriller: its violence policy is not this genre's
                fields.pop("content_policy", None)
            for stage in STAGES:
                parts = [f"# Comic direction: {stage}", craft]
                if rules and stage in (S1, S3):
                    parts.append("\n".join(f"- {r}" for r in rules))
                parts.append("\n".join(f"- {k.replace('_', ' ')}: {str(fields[k]).strip()}" for k in FIELDS[stage] if str(fields.get(k, "")).strip()))
                parts += [text for (n, _), text in docs.items() if (not n and "review" not in _) or stage in DOCS.get(n, [])]
                qa = [rubric_text(load(kit / "evaluations" / f"{RUBRICS[stage]}.yaml"))] if stage in RUBRICS else []
                qa += [text for (n, name), text in docs.items() if n == BENCHMARK_DOC or (not n and "review" in name)]
                path = briefs.direction_file(ctx, pack["id"], "Comics", stage)
                vfs.write(ctx, path, "\n\n".join(x for x in parts if x))
                vfs.write(ctx, path[:-3] + ".qa.md", "\n\n".join(qa))
                print(f"  {pack['name']} / {stage}: {len(vfs.read(ctx, path)):,} chars, checkers +{len(vfs.read(ctx, path[:-3] + '.qa.md')):,}")

        roles = {r["name"]: r for r in studio._rows(ctx, "role_templates") if r["app"] == "kathasutra" and r["status"] == "active"}
        have = {s["name"]: s["id"] for s in studio._rows(ctx, "skills")}
        for key, role_name in ANALYSES.items():
            d = load(kit / "analysis" / f"{key}.yaml")
            name = f"Comic analysis: {d['title']}"
            sid = have.get(name) or studio.skill_add(ctx, {"name": name, "description": d["title"], "text": rubric_text(d)})["skill"]["id"]
            vfs.write(ctx, briefs.skill_file(ctx, sid), f"{d['role']}\n\n{rubric_text(d)}")
            role = roles[role_name]
            studio._save(ctx, "role_templates", role | {"skill_ids": studio._join(list(dict.fromkeys([*studio._split(role["skill_ids"]), sid])))})
            print(f"  skill -> {role_name}")
        ctx.db.commit()
    finally:
        ctx.db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
