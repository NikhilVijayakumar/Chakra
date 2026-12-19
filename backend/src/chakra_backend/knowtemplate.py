"""Templates for a store's data and knowledge. There is no universal template: the owner of each company's store defines its own, and Samanvaya keeps it (`doc_templates` in the studio).

A template belongs to a store and one kind of document: `data` (what people and apps put in), `common`, `private`, `employee` (an employee's own knowledge) or `memory`. It has sections,
each a heading with what goes under it and whether it is required, and free guidance. One template is current for a store and kind: the newest that is not retired.

- Data: the Add data form starts from the template's skeleton, and a data document saved with a template is checked for its required sections.
- Knowledge: the workflow gives the template to every step of the story, so the writer follows it and the reviewer fails a document that lacks a required section.

Changing a template does not change documents already written; make the knowledge again to follow the new one.
"""
from __future__ import annotations

import json

from . import knowdata, records, stores, studio
from .errors import ChakraError

KINDS = ("data", "common", "private", "employee", "memory")


def _sections(raw) -> list[dict]:
    """The sections as given: a list of `{heading, guidance?, required?}`, or the stored JSON. Anything else is dropped."""
    try:
        items = json.loads(raw) if isinstance(raw, str) and raw else raw
    except ValueError:
        items = []
    return [{"heading": str(x["heading"]).strip()[:80], "guidance": str(x.get("guidance") or "")[:400], "required": bool(x.get("required", True))}
            for x in items or [] if isinstance(x, dict) and str(x.get("heading") or "").strip()]


def _view(row: dict) -> dict:
    sections = _sections(row["sections"])
    return {"id": row["id"], "app": row["app"], "store": row["store"], "kind": row["kind"], "name": row["name"], "guidance": row["guidance"], "sections": sections, "skeleton": skeleton(sections, row["name"])}


def skeleton(sections: list[dict], title: str = "") -> str:
    """The template as Markdown to start a document from."""
    return "\n\n".join(f"## {x['heading']}\n<!-- {x['guidance'] or 'write here'}{'' if x['required'] else ' (optional)'} -->" for x in sections)


def current(ctx, store: str, kind: str) -> dict | None:
    """The template in force for a store and a kind, from Samanvaya."""
    rows = [r for r in studio._rows(studio.studio_ctx(ctx), "doc_templates") if r["store"] == store and r["kind"] == kind and r["status"] != "retired"]
    return _view(rows[-1]) if rows else None


def brief(t: dict | None) -> str:
    """What the story's steps are told about the template."""
    if not t:
        return ""
    need = [x["heading"] for x in t["sections"] if x["required"]]
    lines = [f"- {x['heading']}{'' if x['required'] else ' (optional)'}: {x['guidance']}" for x in t["sections"]]
    return (f"\n\nTEMPLATE \"{t['name']}\" (the owner of this store set it; follow it)\n{t['guidance']}\nSections, in this order, each a `## ` heading:\n" + "\n".join(lines)
            + (f"\nThe reviewer fails the document if any required section is missing: {', '.join(need)}." if need else ""))


def missing(t: dict | None, text: str) -> list[str]:
    """Required sections the text lacks."""
    heads = {line.lstrip("# ").strip().lower() for line in text.splitlines() if line.startswith("#")}
    return [x["heading"] for x in (t["sections"] if t else []) if x["required"] and x["heading"].lower() not in heads]


def listing(ctx, req: dict) -> dict:
    """`{app?, store?}`: the templates in force, newest per store and kind."""
    stores._reader(req)
    s = studio.studio_ctx(ctx)
    rows = [r for r in studio._rows(s, "doc_templates") if r["status"] != "retired" and (not req.get("app") or r["app"] == req["app"]) and (not req.get("store") or r["store"] == req["store"])]
    latest = {(r["store"], r["kind"]): r for r in rows}
    return {"templates": [_view(r) for r in latest.values()], "kinds": list(KINDS)}


def save(ctx, req: dict) -> dict:
    """`{store, kind, name, sections: [{heading, guidance?, required?}], guidance?}`: define or change the template for a store and a kind. Changing writes a new row, so Samanvaya keeps the earlier ones."""
    stores._writer(req)
    kind = records.text(req, "kind", required=True)
    if kind not in KINDS:
        raise ChakraError("validation_failed", f"kind is one of {', '.join(KINDS)}")
    folder = knowdata._folder(ctx, records.text(req, "store", required=True))
    define = knowdata._define(folder)
    sections = _sections(req.get("sections"))
    if not sections:
        raise ChakraError("validation_failed", "a template needs at least one section with a heading")
    s = studio.studio_ctx(ctx)
    for r in studio._rows(s, "doc_templates"):  # the old one is retired, not edited
        if r["store"] == folder.name and r["kind"] == kind and r["status"] != "retired":
            studio._save(s, "doc_templates", r | {"status": "retired"})
    made = studio._simple_add("doc_templates")(s, {"actorId": req.get("actorId"), "app": define["app"], "store": folder.name, "kind": kind, "name": records.text(req, "name")[:80] or define["title"],
                                                   "sections": json.dumps(sections), "guidance": records.text(req, "guidance")[:1000]})
    return {"template": _view(made["document_template"])}


def retire(ctx, req: dict) -> dict:
    """`{store, kind}`: stop using the store's template for that kind; documents are written freely again."""
    stores._writer(req)
    s = studio.studio_ctx(ctx)
    n = 0
    for r in studio._rows(s, "doc_templates"):
        if r["store"] == records.text(req, "store", required=True) and r["kind"] == records.text(req, "kind", required=True) and r["status"] != "retired":
            studio._save(s, "doc_templates", r | {"status": "retired"})
            n += 1
    return {"retired": n}


COMMANDS = {("knowledge", "template-list"): listing, ("knowledge", "template-save"): save, ("knowledge", "template-retire"): retire}
