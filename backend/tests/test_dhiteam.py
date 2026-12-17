"""The task cycle: stages in order, a different employee for each judgement, and no verdict is not a pass."""
from types import SimpleNamespace

from chakra_backend import dhi, dhipeople, dhiteam, employeework, studio, studioprojects


def emp(i, level, role):
    return {"id": i, "name": i, "level": level, "role_template_id": role}


TEAM = [emp("dev", "specialist", "Developer"), emp("lead", "lead", "Python Lead"), emp("qa", "lead", "QA Lead"),
        emp("audit", "director", "Audit Lead"), emp("desk", "lead", "Desktop Lead")]


def test_cycle_goes_in_order_and_returns_work_without_a_pass(monkeypatch):
    saved: dict = {}
    answers = iter(["plan\nDIFFICULTY: low - small", "ok\nVERDICT: pass", "built", "looks fine", "built again", "VERDICT: pass", "VERDICT: pass", "LESSON: x\nVERDICT: pass"])
    task = {"id": "T1", "title": "t", "assignee_id": "dev"}
    monkeypatch.setattr(dhipeople, "_roles", lambda s: {e["role_template_id"]: {"name": e["role_template_id"]} for e in TEAM})
    monkeypatch.setattr(dhipeople, "_active", lambda s: TEAM)
    monkeypatch.setattr(studio, "studio_ctx", lambda ctx: None)
    monkeypatch.setattr(studioprojects, "task_update", lambda s, req: None)
    monkeypatch.setattr(employeework, "_save", lambda *a: "path")
    monkeypatch.setattr(dhi, "actor_of", lambda *a, **k: "person")
    monkeypatch.setattr(dhi, "next_id", lambda *a: "CYC001")
    monkeypatch.setattr(dhi, "rows", lambda ctx, kind: list(saved.values()) if kind == "cycles" else [])
    monkeypatch.setattr(dhi, "save", lambda ctx, kind, rid, row, *a: saved.setdefault(rid, {}).update(row | {"id": rid}) or saved[rid])
    monkeypatch.setattr(dhiteam, "_project", lambda *a: (SimpleNamespace(find=lambda tab, tid: task), TEAM))
    monkeypatch.setattr(dhiteam, "_say", lambda *a: (next(answers), {}))
    monkeypatch.setattr(dhiteam, "_log", lambda *a: None)
    monkeypatch.setattr(dhiteam, "meet", lambda *a, **k: {"id": "MTG001"})

    parts = dhiteam.people(None, TEAM, task)
    assert len({e["id"] for e in parts.values()}) == len(parts) == 5 and parts["doer"]["id"] == "dev"
    seen = []
    for _ in range(9):
        cycle = dhiteam.cycle_advance(None, {"projectId": "P", "taskId": "T1"})["cycle"]
        seen.append(cycle["stage"])
    # the check answered without a verdict, so the work went back to implement
    assert seen == ["plan", "approve", "implement", "check", "implement", "check", "verify", "audit", "done"]
    assert cycle["difficulty"].startswith("low") and cycle["lesson"] == "x"
