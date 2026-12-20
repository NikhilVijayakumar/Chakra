"""Source spans and bounded model windows for tracked knowledge work."""
from __future__ import annotations

import json
import re
from hashlib import sha256

from .errors import ChakraError

CHUNK_TOKENS = 8_000
CHARS_PER_TOKEN = 3  # the shared brief estimate, used when the runtime has no tokenizer
CHUNK_CHARS = CHUNK_TOKENS * CHARS_PER_TOKEN
WINDOW = re.compile(r"(?m)^\[Knowledge window ([A-Za-z0-9_-]+) (\d+)\]$")
HEADING = re.compile(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$")


def _sections(body: str):
    headings, start, offset, fence = [], 0, 0, ""
    for line in body.splitlines(keepends=True):
        marker = FENCE.match(line)
        heading = None if fence or marker else HEADING.match(line)
        if heading:
            if offset > start:
                yield start, offset, " / ".join(title for _, title in headings)
            level = len(heading[1])
            headings = [(depth, title) for depth, title in headings if depth < level]
            headings.append((level, heading[2].strip()))
            start = offset
        if marker:
            token = marker[1]
            if not fence:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence) and not line[marker.end():].strip():
                fence = ""
        offset += len(line)
    if offset > start:
        yield start, offset, " / ".join(title for _, title in headings)


def _pieces(body: str, start: int, stop: int, limit: int):
    while stop - start > limit:
        end = start + limit
        preferred = start + limit // 2
        for separator in ("\n\n", "\n", " "):
            boundary = body.rfind(separator, preferred, end)
            if boundary >= 0:
                end = boundary + len(separator)
                break
        yield start, end
        start = end
    if start < stop:
        yield start, stop


def _table_header(body: str, start: int, offset: int) -> str:
    if offset <= start or body[offset - 1] != "\n":
        return ""
    line_end = body.find("\n", offset)
    current = body[offset:line_end] if line_end >= 0 else body[offset:]
    if "|" not in current:
        return ""
    prior = body[start:offset].splitlines()
    for index in range(len(prior) - 1, 0, -1):
        line = prior[index]
        if "|" not in line:
            break
        if TABLE_RULE.fullmatch(line):
            return f"\nTable heading for continuation:\n{prior[index - 1]}\n{line}"[:420]
    return ""


def prepare(data: list[dict], store: str, limit: int = CHUNK_CHARS) -> tuple[list[dict], dict]:
    chunks: list[dict] = []
    spans: dict[str, dict] = {}
    for doc in data:
        body = doc["body"]
        source = doc.get("source") or f"{store}/data/{doc.get('file', '')}"
        revision = sha256(body.encode("utf-8")).hexdigest()
        for start, stop, path in _sections(body):
            title = doc["title"][:140]
            heading = f"\nHeading path: {path[:260]}" if path else ""
            for a, b in _pieces(body, start, stop, limit - len(title) - len(heading) - 468):
                ref = f"S{len(spans) + 1}"
                prefix = f"## {title}{heading}{_table_header(body, start, a)}\n[Source {ref}]\n"
                text = prefix + body[a:b]
                if not chunks or len(chunks[-1]["text"]) + len(text) + 2 > limit:
                    chunks.append({"text": "", "first": source, "last": source})
                piece = chunks[-1]
                piece["last"] = source
                piece["text"] += ("\n\n" if piece["text"] else "") + text
                spans[ref] = {"source": source, "title": title, "revision": revision, "offset": a, "size": b - a, "piece": len(chunks)}
    return chunks, spans


def artifact_path(story: str) -> str:
    return f"knowledge/{story}/source-windows.json"


def manifest(ctx, project: str, story: str):
    row = ctx.db.execute("SELECT body FROM artifact_versions WHERE project_id=? AND path=? AND version=1",
                         (project, artifact_path(story))).fetchone()
    return json.loads(row[0]) if row else None


def load(ctx, project: str, story: str) -> list[dict]:
    row = manifest(ctx, project, story)
    if not row:
        raise ChakraError("not_found", f"source window snapshot for story {story} is missing")
    return row["chunks"] if isinstance(row, dict) else row


def window(chunks: list[dict], index: int, available: int | None) -> tuple[str, bool]:
    if not 0 <= index < len(chunks):
        raise ChakraError("validation_failed", "source window index is outside its snapshot")
    current = chunks[index]
    before_chunk = chunks[index - 1] if index else None
    after_chunk = chunks[index + 1] if index + 1 < len(chunks) else None
    previous = before_chunk["text"] if before_chunk and before_chunk["first"] == before_chunk["last"] == current["first"] else ""
    following = after_chunk["text"] if after_chunk and after_chunk["first"] == after_chunk["last"] == current["last"] else ""
    labels = ("\n\nPREVIOUS SOURCE CONTEXT\n", "\n\nCURRENT SOURCE CHUNK\n", "\n\nNEXT SOURCE CONTEXT\n")
    text = labels[1] + current["text"]
    if available is None:
        return ((labels[0] + before_chunk["text"] if before_chunk else "") + text
                + (labels[2] + after_chunk["text"] if after_chunk else "")), False

    room = available - len(text) - len(labels[0]) - len(labels[2]) - 64
    if len(text) > available:
        raise ChakraError("validation_failed", "current source chunk exceeds this runtime's prompt budget; use a larger runtime or start with smaller source chunks")
    if len(previous) + len(following) <= max(0, room):
        return (labels[0] + previous if previous else "") + text + (labels[2] + following if following else ""), False
    share = max(0, room) // 2
    before = min(len(previous), max(share, room - len(following)))
    after = min(len(following), max(0, room - before))
    if before >= 160:
        excerpt = previous[-before:]
        boundary = excerpt.find("\n") if before < len(previous) else -1
        if 0 <= boundary < before // 2:
            excerpt = excerpt[boundary + 1:]
        text = labels[0] + "[Adjacent excerpt]\n" + excerpt + text
    if after >= 160:
        excerpt = following[:after]
        boundary = excerpt.rfind("\n") if after < len(following) else -1
        if boundary >= after // 2:
            excerpt = excerpt[:boundary]
        text += labels[2] + "[Adjacent excerpt]\n" + excerpt
    return text, True
