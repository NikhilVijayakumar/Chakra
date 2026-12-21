"""App-wide choice of harness and model: one for the implementation (the work), one for QA, one for audit, one for chat (`studio harness-defaults`).

An empty value means "the same as the implementation"; an empty implementation means the local model (`lmstudio`). A sprint's own settings (`delivery`) still win for that sprint, so a person can
change one sprint without changing the app. Stored with the studio in `harness-defaults.json`.
"""
from __future__ import annotations

from . import studio, vfs
from .errors import ChakraError

FILE = "harness-defaults.json"
ROLES = ("implementation", "qa", "audit", "chat")
LOCAL = "lmstudio"
EMPTY = {r: {"harness": "", "model": ""} for r in ROLES}


def get(ctx) -> dict:
    data = vfs.read_json(ctx, FILE, {})
    return {r: {"harness": str((data.get(r) or {}).get("harness", "")), "model": str((data.get(r) or {}).get("model", ""))} for r in ROLES}


def resolve(ctx, role: str) -> tuple[str, str]:
    """(harness, model) for a role: its own, else the implementation's, else the local model."""
    d = get(ctx)
    own, impl = d[role], d["implementation"]
    pick = own if own["harness"] else impl
    return (pick["harness"] or LOCAL, pick["model"])


def chat(ctx) -> str:
    return resolve(ctx, "chat")[0]


def command(ctx, req: dict) -> dict:
    """`{implementation?, qa?, audit?, chat?}` each `{harness, model}`: change; with none, read. An empty harness clears that role (it follows the implementation)."""
    from .delivery import AUTO, HARNESS_ORDER

    changing = [r for r in ROLES if r in req]
    if changing:
        studio._owner(ctx, req)  # an AI employee must not change which model works for it
        data = get(ctx)
        for r in changing:
            v = req[r] if isinstance(req[r], dict) else {}
            h = str(v.get("harness", "")).strip()
            if h and h not in HARNESS_ORDER and not (h in AUTO and r != "chat"):
                raise ChakraError("validation_failed", f"{r}: harness must be one of {', '.join(HARNESS_ORDER)}" + (f" or {', '.join(AUTO)}" if r != "chat" else ""))
            data[r] = {"harness": h, "model": str(v.get("model", "")).strip()[:120] if h else ""}
        vfs.write_json(ctx, FILE, data)
    return {"defaults": get(ctx), "effective": {r: dict(zip(("harness", "model"), resolve(ctx, r), strict=True)) for r in ROLES}, "harnesses": list(HARNESS_ORDER), "auto": list(AUTO)}


COMMANDS = {("studio", "harness-defaults"): command}
