"""What the model found confusing in its own prompt: asked with every task, kept with the run, so agents, tasks and skills can be improved.

The notes come after the answer on a `PROMPT_NOTES:` line (or, where the answer must be one JSON object, as its `promptNotes` field) and are
cut off before the answer is checked or saved: they are never part of the work.
"""
from __future__ import annotations

import json
import re

KEYS = ("confusing", "agentProblems", "taskProblems", "missingSkills", "missingTools")
MARK = "PROMPT_NOTES:"
ASK = ('{"confusing": ["a statement in these instructions that is unclear or contradicts another, quoted, and why"], '
       '"agentProblems": ["what is wrong or missing in the role, goal or background you were given"], '
       '"taskProblems": ["what is wrong or missing in the task, its input or its output format"], '
       '"missingSkills": ["a skill or rule you needed and were not given"], '
       '"missingTools": ["a tool you needed and did not have"], '
       '"difficulty": 1 to 5, how hard this task was for you}')
ABOUT = "This is feedback to the people who wrote these instructions, not part of the work. Be specific; use empty lists when there is nothing."


def request(structured: bool) -> str:
    where = "Put it in the `promptNotes` field of your JSON answer" if structured else f"The output format above is for the work only. After it, add one more line that starts with `{MARK}` followed by JSON; that line is removed before the work is checked"
    return f"\n\n# Also report on these instructions\n{ABOUT}\n{where}, in this shape:\n{ASK}\n"


def schema(fmt: dict) -> dict:
    """The output schema with room for the notes, for a server that forces the answer into the schema."""
    notes = {"type": "object", "additionalProperties": False, "required": [*KEYS, "difficulty"],
             "properties": {**{k: {"type": "array", "items": {"type": "string"}} for k in KEYS}, "difficulty": {"type": "integer", "minimum": 1, "maximum": 5}}}
    return fmt | {"properties": {**fmt.get("properties", {}), "promptNotes": notes}, "required": [*fmt.get("required", []), "promptNotes"]}


def _clean(data) -> dict:
    if not isinstance(data, dict):
        return {}
    out = {k: [str(x)[:600] for x in data.get(k) or [] if str(x).strip()][:10] for k in KEYS if isinstance(data.get(k), list)}
    out = {k: v for k, v in out.items() if v}
    if data.get("difficulty") in (1, 2, 3, 4, 5):
        out["difficulty"] = int(data["difficulty"])
    return out


def split(answer: str, structured: bool) -> tuple[str, dict]:
    """(the answer without the notes, the notes)."""
    if structured:
        try:
            data = json.loads(answer)
        except ValueError:
            return answer, {}
        if not isinstance(data, dict) or "promptNotes" not in data:
            return answer, {}
        notes = data.pop("promptNotes")
        return json.dumps(data, ensure_ascii=False, indent=1), _clean(notes)
    at = answer.find(MARK)  # the first: the notes themselves may name the mark
    if at < 0:
        return answer, {}
    found = re.search(r"\{.*\}", answer[at:], re.S)
    try:
        notes = _clean(json.loads(found.group(0))) if found else {}
    except ValueError:
        notes = {"confusing": [answer[at + len(MARK):].strip()[:600]]}
    return re.sub(r"\n[ \t]*(\*\*|#+|```json)[ \t]*\Z", "", answer[:at].rstrip()).rstrip(), notes  # a heading or fence put around the notes goes with them
