"""The knowledge map: a header is read, a view is deep only in its own work, and a store never leads outside its folder."""
import pytest

from chakra_backend import stores
from chakra_backend.errors import ChakraError


def test_header_and_depth():
    head, body = stores.front_matter('---\ntitle: "Music"\ntopics: [score, vocals]\n---\n\nText')
    assert head == {"title": "Music", "topics": ["score", "vocals"]} and body.strip() == "Text"
    dev = {"layer": "implementer", "subjects": {"Dhi"}}
    ceo = {"layer": "ceo", "subjects": set()}
    assert stores.depth(dev, "company/software/Dhi/workflows/Plan/step") == "full"
    assert stores.depth(dev, "company/software/Vani") == "title"
    assert stores.depth(ceo, "company/software/Vani/functionality") == "full"
    assert stores.depth(ceo, "company/software/Vani/workflows/Mix/step") == "title"
    assert stores.depth(None, "company/operations/Finance") == "full"


def test_folder_store_stays_in_its_folder(tmp_path):
    (tmp_path / "kit").mkdir()
    (tmp_path / "kit" / "a.md").write_text("---\ntitle: A\n---\nbody", encoding="utf-8")
    (tmp_path / "secret.md").write_text("no", encoding="utf-8")
    store = {"folder": str(tmp_path / "kit"), "name": "Kit"}
    assert stores._folder(None, store, ["a.md"])["title"] == "A"
    with pytest.raises(ChakraError):
        stores._folder(None, store, ["..", "secret.md"])


def test_gap_thread_is_not_a_chat_to_answer():
    from chakra_backend import services

    rows = [{"id": "CHT1", "to_id": "gap:company/vision#vision", "who": "person"}, {"id": "CHT2", "to_id": "VE1", "who": "person"}]
    original, services.dhi.rows = services.dhi.rows, lambda *_a: rows
    try:
        assert services._waiting_replies(None) == ["VE1"]
    finally:
        services.dhi.rows = original


def test_shared_kinds_live_with_the_studio_not_dhi():
    from chakra_backend import records

    assert {"notes", "products", "profile", "sheets", "meetings", "stores", "talk"} <= set(records.SHARED)
    assert not {"recommendations", "chat", "orders", "trust"} & set(records.SHARED)


def test_the_knowledge_engine_does_not_lean_on_dhi():
    import ast
    from pathlib import Path

    for name in ("records", "agents", "orgmap", "rolesheets", "stores", "gaps"):
        tree = ast.parse((Path(stores.__file__).parent / f"{name}.py").read_text(encoding="utf-8"))
        used = [a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.level for a in n.names] + \
               [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module]
        assert not [u for u in used if u.startswith("dhi")], name


def test_a_role_is_found_through_the_neutral_module(monkeypatch):
    from chakra_backend import agents, studio

    rows = {"virtual_employees": [{"id": "VE1", "status": "active", "role_template_id": "R1"}], "role_templates": [{"id": "R1", "name": "Virtual CEO"}]}
    monkeypatch.setattr(studio, "_rows", lambda _s, kind, **_w: rows[kind])
    assert agents.ceo(None)["id"] == "VE1"


def test_an_app_draft_is_hidden_from_employees_until_confirmed(monkeypatch, tmp_path):
    from chakra_backend import records, studio

    folder = tmp_path / "knowledge" / "apps" / "naradasutra"
    folder.mkdir(parents=True)
    (folder / "rules.md").write_text("---\ntitle: Rules\nstatus: draft\n---\n\nText\n", encoding="utf-8")
    monkeypatch.setattr(studio, "studio_root", lambda _ctx: tmp_path)
    monkeypatch.setattr(studio, "studio_ctx", lambda ctx: ctx)
    monkeypatch.setattr(records, "rows", lambda *_a: [])
    monkeypatch.setattr(stores._Map, "ops", property(lambda _m: {"software": [{"name": "NaradaSutra"}]}))

    class Ctx:
        pass

    m = stores._Map(Ctx(), Ctx())
    under = "company/software/NaradaSutra"
    store = stores._stores(m, under)[0]
    view = {"subjects": set(), "layer": "implementer"}
    assert stores._folder(m, store, [], view)["children"] == []
    assert stores._folder(m, store, [])["children"][0]["state"] == "waiting"
    stores.confirm(Ctx(), {"appId": "A", "actorId": "P", "id": f"{under}/@{store['id']}/rules.md"})
    assert stores._folder(m, store, ["rules.md"], view)["title"] == "Rules"
    assert "status" not in (folder / "rules.md").read_text(encoding="utf-8")
