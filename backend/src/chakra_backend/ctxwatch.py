"""Keep a local model's conversation inside its context window without losing the task's instructions.

A local run sends `[system, user]` and, when an answer fails its checks or is cut off, adds the whole earlier answer and a correction, again and again. The window fills, the server drops the oldest
part, and that part is the instructions. This module measures the window and, before it is passed, replaces the conversation with the instructions **kept word for word** plus a memory of the work so far:
what the earlier answer covered (its outline), what was wrong, and the last part it wrote. A cut-off answer is not redone from the start: the model is asked to continue after its last words and the two
parts are joined. The memory is saved as `checkpoint.md` beside the task's output so the work can be picked up after a stop.

Nothing here calls a model, so the summary is the same every time. Used only for the local runtime (`lmstudio.run_task`).
"""
from __future__ import annotations

import re

CHARS_PER_TOKEN = 3
RATIO = 0.7  # of the window: the prompt so far plus the room kept for the next answer
TAIL = 1_500  # characters of the last part of an answer that the continuation starts from
MEMORY_MAX = 3_000
HEAD = re.compile(r"^\s{0,3}(#{1,6}\s+.+|\*\*[^*]{3,60}\*\*\s*)$", re.M)


def tokens(text: str) -> int:
    return len(text) // CHARS_PER_TOKEN + 1


def used(chat: list[dict], usage: dict | None = None) -> int:
    """Tokens of the conversation: the server's count of the last reply when it gave one, else an estimate."""
    sent = int((usage or {}).get("prompt") or 0) + int((usage or {}).get("completion") or 0)
    return max(sent, sum(tokens(m["content"]) for m in chat))


def near(chat: list[dict], window: int, reserve: int, usage: dict | None = None) -> bool:
    """True when the next round would go past `RATIO` of the window (the room kept for the answer counts as used)."""
    return used(chat, usage) + reserve > int(window * RATIO)


def outline(answer: str) -> str:
    heads = list(dict.fromkeys(h.strip(" #*") for h in HEAD.findall(answer)))
    if not heads:
        keys = re.findall(r'(?m)^\s{0,4}"([A-Za-z_][\w ]{0,40})"\s*:', answer)
        heads = list(dict.fromkeys(keys))
    return "; ".join(heads[:25]) or "no headings"


def memory(answer: str, findings: list[str], n: int, cut: bool) -> str:
    """What the next round needs to know of the earlier one. The task's instructions are not in it: they stay in the conversation untouched."""
    lines = [f"Memory of your attempt {n} (the task and the rules above still apply in full):",
             f"- It was {len(answer):,} characters" + (" and it was cut off by the length limit." if cut else "."),
             f"- What it covered: {outline(answer)}."]
    if findings:
        lines.append("- Problems found: " + " | ".join(f[:200] for f in findings)[:900])
    if answer.strip():
        lines.append("- The last part you wrote:\n<<<\n" + answer[-TAIL:] + "\n>>>")
    return "\n".join(lines)[:MEMORY_MAX + TAIL]


def next_chat(chat: list[dict], answer: str, findings: list[str], n: int, cut: bool, structured: bool, window: int, reserve: int, usage: dict | None = None) -> tuple[list[dict], str, str]:
    """`(conversation, memory text, carry)` for the next attempt. `carry` is the part of the answer to join in front of the reply when the model is asked to continue; empty otherwise.
    The old way (add the answer and a correction) is kept while the window is not near and the answer was not cut; otherwise the instructions plus a memory replace it."""
    base = chat[:2]  # system and the task: never changed
    correction = "Your answer has these problems:\n- " + "\n- ".join(findings)[:800] + "\nAnswer again in the same output format, fixing them." if findings else ""
    if not cut and not near([*chat, {"role": "assistant", "content": answer}], window, reserve, usage):
        return [*chat, {"role": "assistant", "content": answer}, {"role": "user", "content": correction}], "", ""
    mem = memory(answer, findings, n, cut)
    if cut and not structured:
        ask = (mem + "\n\nContinue your answer from exactly where it stopped. Write only what comes after the last words above: do not repeat anything, do not start again, and finish it. "
               "Keep to the same format.")
        return [*base, {"role": "user", "content": ask}], mem, answer
    ask = mem + "\n\n" + (correction or "Answer again in the same output format.") + (" Be shorter: the earlier answer was cut off." if cut else "")
    return [*base, {"role": "user", "content": ask}], mem, ""


def join(carry: str, reply: str) -> str:
    """The carried part and its continuation as one answer; words the model repeated at the seam are taken out once."""
    if not carry:
        return reply
    tail, head = carry[-200:], reply.lstrip("\n")
    for k in range(min(len(tail), len(head), 200), 9, -1):
        if tail.endswith(head[:k]):
            head = head[k:]
            break
    return carry + head
