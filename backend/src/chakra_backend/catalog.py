"""Products and their publishing, as Samanvaya holds them: master data every app reads through the CLI, so an app shows what is decided for it without asking Dhi.

`product list|get` the products of a company (name, domain, the apps that make it, the products it needs, readiness, remaining hours, whether it is published or switched off);
`product report-list` the reports written about them; `release list|get` the publishing calendar (the date a product is due, estimated and actual, its status).
Reading needs nobody to be signed in. Writing (`product save|delete`, `release save|delete`, `product report-save`) takes `{id?, record}` like Dhi's registers and has the same rule: a person must be signed in
to approve, publish or switch something. Dhi's own screens and advisors read and write the same rows (the CEO decides what is published and when; the app then reads the decision from here).
"""
from __future__ import annotations

from . import dhi
from .errors import ChakraError

KIND = {"product": "portfolio", "release": "releases", "report": "products"}


def _split(row: dict) -> dict:
    return row | {k: [x for x in str(row.get(k) or "").split(",") if x] for k in ("apps", "needs") if k in row}


def _read(ctx, kind: str, req: dict, key: str) -> list[dict]:
    want = {k: str(req[k]) for k in ("company", key, "status", "domain", "hidden") if req.get(k) not in (None, "")}
    return [r for r in dhi.rows(ctx, kind) if all(str(r.get(k, "")).lower() == v.lower() for k, v in want.items())]


def product_list(ctx, req: dict) -> dict:
    """`{company?, product?, status?, domain?}`: the products, newest id last."""
    return {"products": [_split(r) for r in _read(ctx, "portfolio", req, "product")]}


def product_get(ctx, req: dict) -> dict:
    """`{id}` or `{product, company?}`: one product."""
    rows = [r for r in dhi.rows(ctx, "portfolio") if (req.get("id") and r["id"] == req["id"]) or (not req.get("id") and str(r.get("product", "")).lower() == str(req.get("product") or "").lower()
                                                                                                  and (not req.get("company") or r.get("company") == req["company"]))]
    if not rows:
        raise ChakraError("not_found", "no such product")
    return {"product": _split(rows[0])}


def report_list(ctx, req: dict) -> dict:
    """`{company?, name?, status?}`: the reports written about products."""
    return {"reports": _read(ctx, "products", req, "name")}


def release_list(ctx, req: dict) -> dict:
    """`{company?, product?, status?, hidden?}`: the publishing calendar."""
    return {"releases": _read(ctx, "releases", req, "product")}


def release_get(ctx, req: dict) -> dict:
    return {"release": dhi.get(ctx, "releases", str(req.get("id") or ""))}


def _write(kind: str):
    def save(ctx, req: dict) -> dict:
        return dhi.record_save(ctx, req | {"kind": kind})

    def delete(ctx, req: dict) -> dict:
        return dhi.record_delete(ctx, req | {"kind": kind})

    return save, delete


product_save, product_delete = _write("portfolio")
release_save, release_delete = _write("releases")
report_save, _ = _write("products")

COMMANDS = {("product", "list"): product_list, ("product", "get"): product_get, ("product", "save"): product_save, ("product", "delete"): product_delete,
            ("product", "report-list"): report_list, ("product", "report-save"): report_save,
            ("release", "list"): release_list, ("release", "get"): release_get, ("release", "save"): release_save, ("release", "delete"): release_delete}
