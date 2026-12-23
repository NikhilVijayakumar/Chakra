"""The registries of plot-template-engine E26 (task 6.10): the relation names, the state types and the participation modes a template may name.

The global list is `SEED` below. A project's own additions sit in `registry.json` in its graph folder, written only by `approve` (an approved name stays the project's until the owner moves it
into `SEED`, E26). A name outside both is listed by `unknown(g, folder)` for the graph checks; it does not stop a build.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import networkx as nx

from . import plotgraph, records
from .errors import ChakraError

SEED = {
    "relations": {"LEADS_TO": "leads to the next", "SUPPORTS": "gives strength to", "CHALLENGES": "puts under pressure", "REALIZES": "carries out", "INFLUENCES": "shapes", "REVEALS": "makes known", "CHANGES": "changes",
                  "CORROBORATES": "backs up with an independent source", "DEPENDS_ON": "cannot happen or be understood without",
                  "LIVES_AT": "lives at", "WORKS_AT": "works at", "OWNS_PLACE": "owns", "CONTROLS": "controls access to", "VISITS": "goes to now and then", "PRESENT_AT": "is there, in person"},
    "state types": {"location": "where the entity is", "knowledge": "what the entity knows", "belief": "what the entity believes", "condition": "the physical or mental condition", "status": "the standing or role",
                    "possession": "what the entity holds", "relationship": "how two entities stand to each other", "access": "what the entity may enter or use"},
    "participation modes": {"physical": "in person, in the place of the event", "remote": "takes an active part from another place", "indirect": "meaningfully involved or affected without actively taking part"},
}


def norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")


def _file(folder: Path) -> Path:
    return folder / "registry.json"


def _own(folder: Path) -> dict:
    f = _file(folder)
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}


def known(folder: Path | None, registry: str) -> dict[str, str]:
    """Every name of a registry, global and the project's own, by normalised name."""
    out = {norm(k): v for k, v in SEED.get(registry, {}).items()}
    if registry == "relations":
        out.update({norm(k): v for k, v in plotgraph.RELATIONS.items()})
    if folder:
        out.update({norm(k): v for k, v in _own(folder).get(registry, {}).items()})
    return out


def unknown(g: nx.MultiDiGraph, folder: Path | None = None) -> list[dict]:
    """Names the graph uses that no registry has: a link's relation, a participant's mode, a state change's type."""
    rel, modes, types = known(folder, "relations"), known(folder, "participation modes"), known(folder, "state types")
    out = []
    for s, d, e in g.edges(data=True):
        if (e.get("qualifiers") or {}).get("link") and norm(e["rel"]) not in rel:
            out.append({"registry": "relations", "name": e["rel"], "node": s})
    for n, a in g.nodes(data=True):
        f = {k.lower(): (v or "").strip() for k, v in (a.get("fields") or {}).items()}
        if a["kind"] == "participant" and f.get("mode") and norm(f["mode"]) not in modes:
            out.append({"registry": "participation modes", "name": f["mode"], "node": n})
        if a["kind"] == "transition" and f.get("state type") and norm(f["state type"]) not in types:
            out.append({"registry": "state types", "name": f["state type"], "node": n})
    return out


def approve_unknown(folder: Path, g: nx.MultiDiGraph) -> list[dict]:
    """The names still unknown after the lead's turn are the project's own from now on (E26): written to its list, not to the global one. Returns what was approved."""
    done = []
    for u in unknown(g, folder):
        own = _own(folder)
        own.setdefault(u["registry"], {})[u["name"].upper() if u["registry"] == "relations" else u["name"].lower()] = "approved by the lead's call"
        _file(folder).write_text(json.dumps(own, indent=1, sort_keys=True), encoding="utf-8")
        done.append(u)
    return done


def list_cmd(ctx, req: dict) -> dict:
    folder = plotgraph._folder(ctx, req)
    return {name: [{"name": k, "meaning": v, "own": norm(k) in {norm(x) for x in _own(folder).get(name, {})}} for k, v in known(folder, name).items()] for name in SEED}


def approve_cmd(ctx, req: dict) -> dict:
    """Add one name to a project's own list (the owner's approval of a name the checks listed as unknown). It does not touch the global list."""
    folder = plotgraph._folder(ctx, req)
    registry, name = records.text(req, "registry", required=True), records.text(req, "name", required=True)
    if registry not in SEED:
        raise ChakraError("validation_failed", f"the registries are: {', '.join(SEED)}")
    if not re.fullmatch(r"[A-Za-z][A-Za-z _-]{1,40}", name):
        raise ChakraError("validation_failed", "a name is words, letters only, up to 40")
    own = _own(folder)
    own.setdefault(registry, {})[name.upper() if registry == "relations" else name.lower()] = str(req.get("meaning") or "").strip()
    _file(folder).write_text(json.dumps(own, indent=1, sort_keys=True), encoding="utf-8")
    return {"approved": name, "registry": registry}


def calendar_cmd(ctx, req: dict) -> dict:
    """Read, or with `day1` set, the optional calendar date of Day 1 (E27)."""
    from . import plottime

    folder = plotgraph._folder(ctx, req)
    return plottime.set_anchor(folder, str(req["day1"]).strip()) if "day1" in req else plottime.anchor(folder)


COMMANDS = {("studio", "plot-registry"): list_cmd, ("studio", "plot-registry-approve"): approve_cmd, ("studio", "plot2-calendar"): calendar_cmd}
