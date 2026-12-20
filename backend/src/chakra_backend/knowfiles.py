"""Files of a knowledge store, added, edited, moved and deleted through the CLI, in the right place, by a person, an AI employee or an agent.

A document is `<store>/<area>/<file>.md`; the area is `data`, `common`, `private`, `roles/<role>` or `employees/<id>`. These operations are the one safe way to touch a file: they place it, check the
name, keep every header they do not change, say who wrote it and how (a person signed in, or a script or agent), and keep the old text under the store's `overrides/` with a line in `overrides.md`,
so any change can be traced back and undone. Nothing here makes a document readable as knowledge: outside `data` a document is written as a draft until someone other than its writer verifies it.

Operations (`knowledge file-*`): `list`, `save` (create, or replace with `replace`), `edit` (text, patches, headers), `move`, `delete`."""

from __future__ import annotations

import os
import re
import time
from contextlib import contextmanager
from pathlib import Path

from . import knowdata, records, stores, studio
from .errors import ChakraError

AREA = re.compile(r"data|common|private|roles/[a-z0-9-]+|employees/[A-Za-z0-9_-]+")
SETTABLE = ("owner", "note", "tier", "app", "suite", "color", "division", "divisionColor", "divisionShape")  # headers a caller may set; `status` and `from` are the workflow's
LIMIT = 500
LOCK_WAIT = 10  # seconds a writer waits for another writer of the same store, then fails with `busy`
LOCK_STALE = 30  # a lock this old was left by a process that died: it is taken over, so no writer holds a store for ever
BODY = 100_000  # characters of one document


@contextmanager
def _write_lock(folder: Path):
    """One writer at a time per store; reading takes no lock. The lock is a file made exclusively, so it works across processes (several apps, a script)."""
    lock = folder / ".write.lock"
    deadline = time.time() + LOCK_WAIT
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > LOCK_STALE:
                    lock.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            if time.time() > deadline:
                raise ChakraError("busy", "another app is writing this knowledge store: try again in a moment") from None
            time.sleep(0.1)
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


def _guarded(fn):
    """A write operation of a store, under the store's write lock (the store is named by `store`, or is the first part of `id`)."""
    def run(ctx, req: dict) -> dict:
        name = str(req.get("store") or str(req.get("id") or "").removeprefix("company/").split("/")[0])
        if not name:
            return fn(ctx, req)
        with _write_lock(knowdata._folder(ctx, name)):
            return fn(ctx, req)
    run.__name__, run.__doc__ = fn.__name__, fn.__doc__
    return run


def _author(req: dict) -> tuple[str, str]:
    """Who writes, and how. A person signed in to an app is `person`; anyone else (an AI employee, an agent, a script) names itself in `actor` and is `script`, or `cli` if it does not."""
    if req.get("appId") and req.get("actorId") is not None:
        return str(req["actorId"]), "person"
    return (records.text(req, "actor") if req.get("actor") else "cli"), "script"


def _head(text: str) -> tuple[list[str], str]:
    """The header lines as they are written (so none is lost) and the body."""
    found = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text, re.S)
    return (found.group(1).splitlines(), found.group(2)) if found else ([], text)


def _put(lines: list[str], key: str, value: str | None) -> list[str]:
    out = [x for x in lines if not re.match(rf"{re.escape(key)}\s*:", x)]
    return out if value is None else [*out, f"{key}: {value}"]


def _join(lines: list[str], body: str) -> str:
    return "---\n" + "\n".join(lines) + "\n---\n" + body.strip() + "\n"


def _place(ctx, doc_id: str) -> tuple[Path, str, Path]:
    """`<store>/<area>/<file>.md` to the store's folder, the area and the file."""
    parts = str(doc_id or "").removeprefix("company/").split("/")
    area = "/".join(parts[1:-1])
    if len(parts) < 3 or not AREA.fullmatch(area) or not parts[-1].endswith(".md") or parts[-1].startswith("."):
        raise ChakraError("validation_failed", "id is <store>/<area>/<file>.md, the area being data, common, private, roles/<role> or employees/<id>")
    folder = knowdata._folder(ctx, parts[0])
    return folder, area, folder / area / parts[-1]


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60] or "doc"


def _trace(folder: Path, area: str, file: Path, what: str, by: str, via: str, reason: str, keep_old: bool) -> None:
    """The old text and a line in the store's log: how a change is traced back."""
    if keep_old and file.is_file():
        (folder / "overrides").mkdir(exist_ok=True)
        (folder / "overrides" / f"{time.strftime('%Y%m%d-%H%M%S')}-{area.replace('/', '-')}-{file.name}").write_text(file.read_text(encoding="utf-8"), encoding="utf-8")
    with (folder / "overrides.md").open("a", encoding="utf-8") as f:
        f.write(f"- {time.strftime('%Y-%m-%d %H:%M')} {by} ({via}) {what} {area}/{file.name}" + (f": {reason}" if reason else "") + "\n")


def _info(folder: Path, area: str, file: Path) -> dict:
    head, body = stores.front_matter(file.read_text(encoding="utf-8", errors="replace"))
    return {"id": f"{folder.name}/{area}/{file.name}", "area": area, "file": file.name, "title": head.get("title") or file.stem, "status": head.get("status") or "confirmed", "by": head.get("by", ""),
            "via": head.get("via", ""), "updated": head.get("updated", ""), "checked": head.get("checked", ""), "owner": head.get("owner", ""), "chars": len(body)}


def file_list(ctx, req: dict) -> dict:
    """`{store, area?, find?, limit?}`: the documents of a store (or of one area), with who wrote each and whether an owner has checked it."""
    stores._reader(req)
    folder = knowdata._folder(ctx, str(req.get("store") or ""))
    area = str(req.get("area") or "")
    if area and not AREA.fullmatch(area):
        raise ChakraError("validation_failed", "no such area")
    roots = [area] if area else ["data", "common", "private"]
    if not area:
        for sub in ("roles", "employees"):
            if (folder / sub).is_dir():
                roots += [f"{sub}/{p.name}" for p in sorted((folder / sub).iterdir()) if p.is_dir()]
    find = str(req.get("find") or "").lower()
    out = [_info(folder, a, f) for a in roots for f in sorted((folder / a).glob("*.md")) if (folder / a).is_dir()]
    out = [x for x in out if find in x["title"].lower() or find in x["file"].lower()]
    limit = min(int(req.get("limit") or LIMIT), 5000)
    return {"store": folder.name, "total": len(out), "files": out[:limit]}


@_guarded
def file_save(ctx, req: dict) -> dict:
    """`{store, area?, title, text, replace?, owner?, from?: [data titles], set?: {header: value}}`: put a document in its place (the area is `data` unless given). An existing document of that title
    is an error unless `replace` is set. Outside `data` it is written as a draft."""
    by, via = _author(req)
    folder = knowdata._folder(ctx, str(req.get("store") or ""))
    area = str(req.get("area") or "data")
    if not AREA.fullmatch(area):
        raise ChakraError("validation_failed", "area is data, common, private, roles/<role> or employees/<id>")
    title, text = records.text(req, "title", required=True)[:200], studio._t(req, "text", required=True, limit=BODY)
    file = folder / area / f"{_slug(title)}.md"
    existed = file.is_file()
    if existed and not req.get("replace"):
        raise ChakraError("conflict", f"{area}/{file.name} is already there; edit it, or save with replace")
    lines = [f"title: {title}"]
    if area != "data":
        lines.append("status: draft")
    sources = [str(x) for x in req.get("from") or [] if str(x).strip()]
    if sources:
        lines.append(f"from: [{', '.join(sources)}]")
    for k, v in (req.get("set") or {}).items():
        if k in SETTABLE and str(v).strip():
            lines = _put(lines, k, str(v).strip())
    if req.get("owner"):
        lines = _put(lines, "owner", records.text(req, "owner"))
    lines += [f"by: {by}", f"via: {via}", f"updated: {time.strftime('%Y-%m-%d %H:%M')}"]
    file.parent.mkdir(parents=True, exist_ok=True)
    _trace(folder, area, file, "replaced" if existed else "created", by, via, records.text(req, "reason") if req.get("reason") else "", existed)
    file.write_text(_join(lines, text), encoding="utf-8")
    return {"id": f"{folder.name}/{area}/{file.name}", "replaced": existed}


@_guarded
def file_edit(ctx, req: dict) -> dict:
    """`{id, text?, patch?: [{find, replace}], set?: {header: value|null}, checked?: bool, reason?}`: change a document and nothing else. `text` replaces the body; `patch` changes text found exactly once;
    `set` writes or (with null) removes a header (`owner`, `note`, `app`, `suite`, `color`, `division`, `divisionColor`, `divisionShape`); `checked` marks that its owner has read it and found it right.
    Every other header stays. The old text is kept and the change logged."""
    by, via = _author(req)
    folder, area, file = _place(ctx, req.get("id"))
    if not file.is_file():
        raise ChakraError("not_found", "no such document")
    lines, body = _head(file.read_text(encoding="utf-8"))
    if "text" in req:
        body = studio._t(req, "text", required=True, limit=BODY)
    for p in req.get("patch") or []:
        find, to = str(p.get("find") or ""), str(p.get("replace") or "")
        if not find or body.count(find) != 1:
            raise ChakraError("validation_failed", f"the text to change must be found exactly once: {find[:40]}")
        body = body.replace(find, to)
    for k, v in (req.get("set") or {}).items():
        if k not in SETTABLE:
            raise ChakraError("validation_failed", f"{k} cannot be set; the headers that can are {', '.join(SETTABLE)}")
        lines = _put(lines, k, None if v is None else str(v).replace("\n", " ").strip())
    if "checked" in req:
        lines = _put(lines, "checked", f"{by} {time.strftime('%Y-%m-%d %H:%M')}" if req["checked"] else None)
    elif "text" in req or req.get("patch"):
        lines = _put(lines, "checked", None)  # edited since anyone checked it
    lines = _put(_put(_put(lines, "by", by), "via", via), "updated", time.strftime("%Y-%m-%d %H:%M"))
    _trace(folder, area, file, "edited", by, via, records.text(req, "reason") if req.get("reason") else "", True)
    file.write_text(_join(lines, body), encoding="utf-8")
    return {"id": f"{folder.name}/{area}/{file.name}", **_info(folder, area, file)}


@_guarded
def file_move(ctx, req: dict) -> dict:
    """`{id, to: {store?, area}, reason?}`: move a document to another area (data to common, say) or another store. Moved out of `data` it becomes a draft, so nothing becomes knowledge without being verified."""
    by, via = _author(req)
    folder, area, file = _place(ctx, req.get("id"))
    if not file.is_file():
        raise ChakraError("not_found", "no such document")
    to = req.get("to") if isinstance(req.get("to"), dict) else {}
    target_area = str(to.get("area") or area)
    if not AREA.fullmatch(target_area):
        raise ChakraError("validation_failed", "area is data, common, private, roles/<role> or employees/<id>")
    target = knowdata._folder(ctx, str(to["store"])) if to.get("store") else folder
    dest, n = target / target_area / file.name, 2
    while dest.exists():
        dest, n = target / target_area / f"{file.stem}-{n}{file.suffix}", n + 1
    lines, body = _head(file.read_text(encoding="utf-8"))
    lines = _put(lines, "status", "draft") if target_area != "data" else _put(lines, "status", None) if "status: draft" in lines and area != "data" else lines
    lines = _put(_put(_put(_put(lines, "by", by), "via", via), "updated", time.strftime("%Y-%m-%d %H:%M")), "checked", None)  # in a new place nobody has checked it
    reason = records.text(req, "reason") if req.get("reason") else ""
    _trace(folder, area, file, f"moved to {target.name}/{target_area}", by, via, reason, True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(_join(lines, body), encoding="utf-8")
    file.unlink()
    return {"id": f"{target.name}/{target_area}/{dest.name}"}


def handover(ctx, req: dict) -> dict:
    """`{company}`: the data already in the company's stores is handed over as the knowledge it starts with: each data document is copied to the store's common knowledge as a draft that remembers its
    source, owner and look. Nothing starts from scratch: the knowledge workflow, and the owners, build on top of it. A document already handed over (or already made knowledge) is left alone,
    so handing over again, or updating the data, never undoes what has been built since."""
    by, via = _author(req)
    given = kept = 0
    for folder in stores.store_dirs(ctx, records.text(req, "company", required=True)):
        for src in sorted((folder / "data").glob("*.md")):
            to = folder / "common" / src.name
            if to.exists():
                kept += 1
                continue
            lines, body = _head(src.read_text(encoding="utf-8", errors="replace"))
            lines = _put(_put(_put(_put(_put(lines, "status", "draft"), "handover", "yes"), "from", f"[{src.stem}]"), "by", by), "via", via)
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_text(_join(_put(lines, "updated", time.strftime("%Y-%m-%d %H:%M")), body), encoding="utf-8")
            given += 1
    return {"handedOver": given, "alreadyThere": kept}


def file_share(ctx, req: dict) -> dict:
    """`{id, reason?}`: an owner shares a document with everyone in the company: it is moved to the company's common store, as a draft until someone else verifies it, and remembers where it came from."""
    by, via = _author(req)
    folder, area, file = _place(ctx, req.get("id"))
    common = next((f for f in sorted(folder.parent.iterdir()) if f.is_dir() and (f / "store.md").is_file() and f.name.endswith("-common")), None)
    if not common or not file.is_file():
        raise ChakraError("not_found", "no such document, or the company has no common store")
    moved = file_move(ctx, {**req, "to": {"store": common.name, "area": "common"}})
    new_folder, new_area, new_file = _place(ctx, moved["id"])
    lines, body = _head(new_file.read_text(encoding="utf-8"))
    new_file.write_text(_join(_put(lines, "shared_from", f"{folder.name}/{area}/{file.name}"), body), encoding="utf-8")
    return moved


@_guarded
def file_delete(ctx, req: dict) -> dict:
    """`{id, reason}`: remove a document. A reason is required; the text is kept under the store's `overrides/`."""
    by, via = _author(req)
    folder, area, file = _place(ctx, req.get("id"))
    if not file.is_file():
        raise ChakraError("not_found", "no such document")
    _trace(folder, area, file, "removed", by, via, records.text(req, "reason", required=True), True)
    file.unlink()
    return {"deleted": f"{folder.name}/{area}/{file.name}"}


COMMANDS = {("knowledge", "file-list"): file_list, ("knowledge", "file-save"): file_save, ("knowledge", "file-edit"): file_edit, ("knowledge", "file-move"): file_move, ("knowledge", "file-share"): file_share, ("knowledge", "handover"): handover, ("knowledge", "file-delete"): file_delete}
