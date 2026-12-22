"""Publishing options (NaradaSutra) decided by a person through Dhi.

Dhi's director sends one proposal per division (genre x product) to "Commercial and Publishing". A person with Dhi access approves or rejects each option with a reason;
the decisions go to NaradaSutra (`option decide`), which applies them: only approved options can be planned. Chakra never edits NaradaSutra files, only calls its CLI.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from . import proposal, studio
from .errors import ChakraError

APP = "naradasutra"
ASPECT = "Commercial and Publishing"


def _call(ctx, *args: str, req: dict) -> dict:
    db = studio.company(ctx)
    row = db.execute("SELECT cli_path, bundled_cli FROM app_registry WHERE slug=?", (APP,)).fetchone()
    cli = Path((ctx.settings.get("naradasutra_cli") or os.environ.get("NARADASUTRA_CLI") or (row["cli_path"] or row["bundled_cli"] if row else "")) or ".")
    if not cli.is_absolute() or not cli.is_file():
        raise ChakraError("runtime_error", "Set the NaradaSutra executable in the app registry (or CHAKRA_NARADASUTRA_CLI) so Chakra can record the decision.")
    from . import settings

    root = settings.data_root_env() or (db.execute("SELECT path FROM data_root WHERE id=1").fetchone() or {"path": ""})["path"]
    env = os.environ.copy()
    if root and not env.get("NARADASUTRA_HOME"):
        env["CHAKRA_COMMON_DATA"] = root
    try:
        out = subprocess.run([str(cli), *args], input=json.dumps(req), capture_output=True, encoding="utf-8", errors="replace", env=env, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ChakraError("runtime_error", "NaradaSutra did not respond.") from exc
    try:
        body = json.loads(out.stdout or out.stderr)
    except ValueError:
        raise ChakraError("runtime_error", "NaradaSutra returned an invalid response.") from None
    if not body.get("ok"):
        raise ChakraError("validation_failed", f"NaradaSutra: {body.get('error', {}).get('message', 'refused')}")
    return body["data"]


def propose(ctx, req: dict) -> dict:
    """`{product, genre, recommendations?}`: mark the division's candidates as proposed in NaradaSutra and post one proposal for a person.
    `recommendations` is `{optionId: {take: true|false|"defer", reason}}`, the director's view after the leads were heard."""
    product, genre = (str(req.get(k) or "").strip() for k in ("product", "genre"))
    if not product or not genre:
        raise ChakraError("validation_failed", "a proposal needs a product and a genre")
    sent = _call(ctx, "option", "propose", req={"product": product, "genre": genre, "ids": req.get("ids")})
    rec = req.get("recommendations") or {}
    body = json.dumps({"division": {"product": product, "genre": genre}, "options": [
        {k: o[k] for k in ("id", "channel", "format", "role", "why", "cost", "rules", "reach", "alternatives", "evidence")} | {"director": rec.get(o["id"], {})}
        for o in sent["options"]]}, ensure_ascii=False, indent=1)
    return proposal.post(ctx, ASPECT, f"{proposal.OPTIONS_TITLE}{genre} {product}", body)


def decide(ctx, req: dict) -> dict:
    """`{proposalId, actorId, decisions: [{id, decision: approved|rejected, reason}]}`: a person with access decides each option; NaradaSutra records and applies it."""
    sctx, cctx, actor, p, t = proposal._decide(ctx, req, "decide")
    if not t["title"].startswith(proposal.OPTIONS_TITLE):
        raise ChakraError("validation_failed", "not a publishing options proposal")
    given = req.get("decisions")
    if not isinstance(given, list) or not given:
        raise ChakraError("validation_failed", "decide at least one option")
    ids = {o["id"] for o in json.loads(t["description"])["options"]}
    for d in given:
        if not isinstance(d, dict) or d.get("id") not in ids or d.get("decision") not in ("approved", "rejected") or not str(d.get("reason") or "").strip():
            raise ChakraError("validation_failed", "every decision needs an option of this proposal, approved or rejected, and a reason")
    out = _call(ctx, "option", "decide", req={"proposal": req["proposalId"], "decisions": [{**d, "by": actor} for d in given]})
    approved = sum(d["decision"] == "approved" for d in given)
    proposal._close(sctx, p, t, f"Decided by {actor}: {approved} approved, {len(given) - approved} rejected.", "approved" if approved else "rejected")
    return out


COMMANDS = {("publishing", "options-propose"): propose, ("publishing", "options-decide"): decide}
