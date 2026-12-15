"""Sync with Google Sheets. Writable contents: push local edits, then pull and merge. Others: replace from the sheet."""
from __future__ import annotations

import time

from . import db as dbm, localmode
from . import quarantine, validate
from .errors import ChakraError


def _norm(h: str) -> str:
    return h.strip().lower().replace("_", "").replace(" ", "")


def _index(header: list[str], columns: list[str]) -> list[int]:
    h = [_norm(x) for x in header]
    missing = [c for c in columns if _norm(c) not in h]
    if missing:
        raise ChakraError("sheets_unavailable", f"missing sheet columns: {', '.join(missing)}")
    return [h.index(_norm(c)) for c in columns]


def _int(v) -> int:
    try:
        return int(float(str(v).strip()))
    except ValueError:
        return 0


def _cell(r: list[str], i: int) -> str:
    return r[i].strip() if i < len(r) else ""


def _order(registry, ids: list[str]) -> list[str]:
    """Parents before children, so relations can be checked against freshly pulled rows."""
    out: list[str] = []

    def visit(cid: str) -> None:
        if cid in out or cid not in ids:
            return
        for _, target in registry.contents[cid].relations:
            visit(target)
        out.append(cid)

    for cid in ids:
        visit(cid)
    return out


def _replace(ctx, sid: str, content) -> int:
    """Read-only contents: the cache is the sheet."""
    rows = ctx.sheets.read(sid, content.tab)
    if not rows:
        raise ChakraError("sheets_unavailable", f"tab '{content.tab}' is empty")
    idx = _index(rows[0], content.columns)
    data, seen = [], set()
    for r in rows[1:]:
        rec = {c: _cell(r, i) for c, i in zip(content.columns, idx)}
        k = dbm.key_of(content, rec)
        if not all(rec[x] for x in content.key) or k in seen:
            continue
        seen.add(k)
        data.append(rec)
    with ctx.db:  # all-or-nothing: a failed pull never leaves a half-replaced table
        ctx.db.execute(f"DELETE FROM c_{content.id}")
        ctx.db.executemany(
            f"INSERT INTO c_{content.id} ({', '.join(content.columns)}) VALUES ({', '.join('?' * len(content.columns))})",
            [[d[c] for c in content.columns] for d in data],
        )
    return len(data)


AI_ONLY_APPS = ("vyasa",)  # Software Solution's studio is all virtual employees: only human data goes to the sheet


_OWNER_OF = {"role_template_id": "role_templates", "division_id": "divisions"}  # rows with no app of their own follow their parent's


def _ai_only(ctx, content, row) -> bool:
    if "app" in content.columns:
        return str(row["app"]).lower() in AI_ONLY_APPS
    for col, parent in _OWNER_OF.items():
        if col in content.columns and row[col]:
            got = ctx.db.execute(f"SELECT app FROM c_{parent} WHERE id=?", (row[col],)).fetchone()
            return bool(got) and str(got[0]).lower() in AI_ONLY_APPS
    return False


def _push(ctx, sid: str, content) -> int:
    """Send dirty rows to the sheet; clear a dirty flag only for rows that were actually sent."""
    dirty = ctx.db.execute(f"SELECT * FROM c_{content.id} WHERE is_dirty=1").fetchall()
    kept = [d for d in dirty if _ai_only(ctx, content, d)]  # never sent, never pending
    if kept:
        ctx.db.executemany(f"UPDATE c_{content.id} SET is_dirty=0 WHERE {dbm.kwhere(content)}", [dbm.kvals(content, d) for d in kept])
        dirty = [d for d in dirty if not _ai_only(ctx, content, d)]
        ctx.db.commit()
    if content.id in localmode.PROJECT_CONTENTS:  # a project that is not enabled for Google keeps its master rows here
        dirty = [d for d in dirty if localmode.may_push(ctx, d[localmode.PROJECT_CONTENTS[content.id]])]
    if not dirty:
        return 0
    rows = ctx.sheets.read(sid, content.tab)
    if not rows:
        raise ChakraError("sheets_unavailable", f"tab '{content.tab}' is empty")
    header = rows[0]
    cidx = dict(zip([*content.columns, "sync"], _index(header, [*content.columns, "sync"])))
    sheet_key = lambda r: "\x1f".join(_cell(r, cidx[k]) for k in content.key)  # noqa: E731
    at = {sheet_key(r): (i, _int(_cell(r, cidx["sync"]))) for i, r in enumerate(rows) if i and all(_cell(r, cidx[k]) for k in content.key)}

    def build(d, base: list[str]) -> list[str]:
        out = (base + [""] * len(header))[: max(len(header), len(base))]
        for c in content.columns:
            out[cidx[c]] = str(d[c] or "")
        out[cidx["sync"]] = str(d["sync"] or "")
        return out

    updates, appends, removes, cleared = {}, [], [], []
    for d in dirty:
        found = at.get(dbm.key_of(content, d))
        if d["is_deleted"]:
            if found:
                removes.append(found[0])
            cleared.append(dbm.kvals(content, d))
        elif found and d["sync"] and d["sync"] <= found[1]:
            continue  # the sheet row is not older: the pull decides
        elif found:
            updates[found[0]] = build(d, rows[found[0]])
            cleared.append(dbm.kvals(content, d))
        else:
            appends.append(build(d, []))
            cleared.append(dbm.kvals(content, d))
    ctx.sheets.update_rows(sid, content.tab, updates)
    ctx.sheets.append_rows(sid, content.tab, appends)
    ctx.sheets.delete_rows(sid, content.tab, removes)
    ctx.db.executemany(f"UPDATE c_{content.id} SET is_dirty=0 WHERE {dbm.kwhere(content)}", cleared)
    ctx.db.commit()
    return len(cleared)


def _merge(ctx, sid: str, content) -> int:
    rows = ctx.sheets.read(sid, content.tab)
    if not rows:
        raise ChakraError("sheets_unavailable", f"tab '{content.tab}' is empty")
    cols = [*content.columns, "sync"]
    idx = _index(rows[0], cols)
    seen_ids: set[str] = set()
    for r in rows[1:]:
        rec = {c: _cell(r, i) for c, i in zip(cols, idx)}
        rid = dbm.key_of(content, rec) if all(rec[k] for k in content.key) else ""
        problem = validate.check(ctx.db, ctx.registry, content, rec)
        if rid in seen_ids and not problem:
            continue  # first row with an id wins
        if rid:
            seen_ids.add(rid)
        if problem:
            quarantine.record(ctx, content.id, rid or None, problem[0], problem[1], rec)
            continue
        local = ctx.db.execute(f"SELECT * FROM c_{content.id} WHERE {dbm.kwhere(content)}", dbm.kvals(content, rec)).fetchone()
        sheet_sync = _int(rec["sync"])
        vals = [rec[c] for c in content.columns] + [sheet_sync, 0, 0]
        if not local:
            pass
        elif not (local["is_deleted"] and local["is_dirty"]) and sheet_sync > (local["sync"] or 0):
            if local["is_dirty"] and not local["is_deleted"]:
                quarantine.record(ctx, content.id, rid, "conflict", "both the local row and the sheet changed", rec,
                                  {c: local[c] for c in content.columns} | {"sync": local["sync"]})
        else:
            continue
        ctx.db.execute(f"INSERT OR REPLACE INTO c_{content.id} ({', '.join([*cols, 'is_dirty', 'is_deleted'])}) VALUES ({', '.join('?' * (len(cols) + 2))})", vals)
    for row in ctx.db.execute(f"SELECT * FROM c_{content.id} WHERE is_deleted=0 AND is_dirty=0").fetchall():
        if dbm.key_of(content, row) not in seen_ids and not _ai_only(ctx, content, row):
            ctx.db.execute(f"UPDATE c_{content.id} SET is_deleted=1 WHERE {dbm.kwhere(content)}", dbm.kvals(content, row))
    ctx.db.commit()
    return ctx.db.execute(f"SELECT COUNT(*) FROM c_{content.id} WHERE is_deleted=0").fetchone()[0]


def fresh(ctx, content_ids, max_age) -> bool:
    """Every named content (or attendance year) synced without error within max_age seconds."""
    if not isinstance(max_age, (int, float)) or isinstance(max_age, bool) or max_age <= 0:
        return False
    meta = {r["content"]: r for r in ctx.db.execute("SELECT * FROM sync_meta")}
    return all(c in meta and meta[c]["synced_at"] and not meta[c]["error"] and ctx.now() - meta[c]["synced_at"] < max_age for c in content_ids)


def _sid(ctx, content) -> str:
    """The spreadsheet a content lives in: a local workbook, or the Google master spreadsheet."""
    if content.store == "local":
        return "local:" + content.workbook
    sid = ctx.settings.get("spreadsheet_id")
    if not sid:
        raise ChakraError("config_missing", "spreadsheet_id is not set")
    return sid


def run(ctx, req: dict) -> dict:
    """Sync the Google contents (all, or the one named). Studio contents are synced by `run_local`."""
    if localmode.login_off():  # there is no sheet
        return {"results": [], "pushed": 0, "pendingLeft": 0, "quarantined": 0, "skipped": True}
    target = req.get("target", "all")
    if target == "all" and dbm.dirty_count(ctx.db, ctx.registry) == 0 and fresh(ctx, ctx.registry.google(), req.get("maxAgeSeconds")):
        # an automatic sync (an app opening) when the cache is already fresh and nothing waits to be pushed: do nothing, quickly
        return {"results": [], "pushed": 0, "pendingLeft": 0, "quarantined": quarantine.pending_count(ctx.db), "skipped": True}
    ids = list(ctx.registry.google()) if target == "all" else [ctx.registry.get(target).id]
    return _sync(ctx, ids)


def run_local(ctx, req: dict) -> dict:
    """Sync the studio's local contents with their workbooks; never touches Google."""
    return _sync(ctx, list(ctx.registry.local()), local=True)


def _sync(ctx, ids: list[str], *, local: bool = False) -> dict:
    for cid in ids:
        _sid(ctx, ctx.registry.contents[cid])  # fail before any work when a needed setting is missing
    results, total = [], 0
    for cid in _order(ctx.registry, ids):
        c = ctx.registry.contents[cid]
        sid = _sid(ctx, c)
        pushed = 0
        try:
            if c.ensure:
                ctx.sheets.ensure_tab(sid, c.tab, [*c.columns, "sync"])
            if c.writable:
                pushed = _push(ctx, sid, c)
                total += pushed
                n = _merge(ctx, sid, c)
            else:
                n = _replace(ctx, sid, c)
            ctx.db.execute("INSERT OR REPLACE INTO sync_meta VALUES (?,?,?,NULL)", (cid, ctx.now(), n))
            results.append({"target": cid, "rows": n, "ok": True, "pushed": pushed})
        except ChakraError as e:
            ctx.db.execute(
                "INSERT INTO sync_meta (content, error) VALUES (?,?) ON CONFLICT(content) DO UPDATE SET error=excluded.error",
                (cid, e.message),
            )
            results.append({"target": cid, "rows": 0, "ok": False, "pushed": pushed, "message": e.message})
        ctx.db.commit()
    return {"results": results, "pushed": total, "pendingLeft": dbm.dirty_count(ctx.db, ctx.registry, local=local),
            "quarantined": quarantine.pending_count(ctx.db)}


def clear(ctx, req: dict) -> dict:
    """Drop the local copy of every sheet content (and unpushed edits); the next sync rebuilds it from the sheet."""
    discarded = dbm.dirty_count(ctx.db, ctx.registry)
    for c in ctx.registry.google().values():  # the studio's local contents are not a copy of a sheet
        ctx.db.execute(f"DELETE FROM c_{c.id}")
    for t in ("sync_meta", "attendance", "quarantine"):
        ctx.db.execute(f"DELETE FROM {t}")
    # company project rows are a copy of their sheets; a studio project's unpushed rows are not, so they stay
    ctx.db.execute("DELETE FROM project_rows WHERE project_id NOT IN (SELECT id FROM c_studio_projects)")
    ctx.db.commit()
    return {"cleared": True, "discarded": discarded}


def status(ctx, req: dict) -> dict:
    meta = {r["content"]: r for r in ctx.db.execute("SELECT * FROM sync_meta")}
    contents = []
    for cid, c in ctx.registry.google().items():
        m = meta.get(cid)
        ok = bool(m and m["synced_at"] and not m["error"])
        contents.append({"id": cid, "synced": ok, "rowCount": m["row_count"] if m and m["row_count"] is not None else 0,
                         "lastSyncAt": m["synced_at"] if m else None, "error": m["error"] if m else None,
                         "dirty": ctx.db.execute(f"SELECT COUNT(*) FROM c_{c.id} WHERE is_dirty=1").fetchone()[0]})
    times = [c["lastSyncAt"] for c in contents if c["lastSyncAt"]]
    return {"synced": all(c["synced"] for c in contents), "lastSyncAt": max(times) if times else None, "contents": contents,
            "pending": dbm.dirty_count(ctx.db, ctx.registry), "quarantined": quarantine.pending_count(ctx.db)}
