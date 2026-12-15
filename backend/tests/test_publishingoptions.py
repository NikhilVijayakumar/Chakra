import json

import pytest

from chakra_backend import proposal, publishingoptions as po
from chakra_backend.errors import ChakraError

OPT = {"id": "comics-thriller-tapas-episodes", "channel": "tapas", "format": "episodes", "role": "primary", "why": "w", "cost": {}, "rules": {}, "reach": {}, "alternatives": [], "evidence": {}}


def test_propose_posts_one_proposal_with_the_directors_view(monkeypatch):
    seen = {}
    monkeypatch.setattr(po, "_call", lambda ctx, *a, req: seen.update(call=(a, req)) or {"options": [OPT]})
    monkeypatch.setattr(proposal, "post", lambda ctx, aspect, title, body: seen.update(post=(aspect, title, json.loads(body))) or {"proposalId": "p:T1"})
    out = po.propose(None, {"product": "comics", "genre": "thriller", "recommendations": {OPT["id"]: {"take": True, "reason": "audience"}}})
    assert out == {"proposalId": "p:T1"} and seen["call"][0] == ("option", "propose")
    aspect, title, body = seen["post"]
    assert aspect == "Commercial and Publishing" and title == "Publishing options: thriller comics"
    assert body["options"][0]["director"] == {"take": True, "reason": "audience"}
    with pytest.raises(ChakraError):
        po.propose(None, {"product": "comics"})


def test_decide_needs_a_reason_per_option_and_tells_naradasutra_who_decided(monkeypatch):
    sent, closed = {}, []
    task = {"title": proposal.OPTIONS_TITLE + "thriller comics", "description": json.dumps({"options": [OPT]})}
    monkeypatch.setattr(proposal, "_decide", lambda ctx, req, verdict: ("s", "c", "u1", "p", task))
    monkeypatch.setattr(proposal, "_close", lambda s, p, t, note, event: closed.append((note, event)))
    monkeypatch.setattr(po, "_call", lambda ctx, *a, req: sent.update(req=req) or {"decided": []})
    base = {"proposalId": "p:T1", "actorId": "u1"}
    for bad in ([], [{"id": OPT["id"], "decision": "approved", "reason": ""}], [{"id": "other", "decision": "approved", "reason": "x"}], [{"id": OPT["id"], "decision": "maybe", "reason": "x"}]):
        with pytest.raises(ChakraError):
            po.decide(None, base | {"decisions": bad})
    po.decide(None, base | {"decisions": [{"id": OPT["id"], "decision": "rejected", "reason": "too small"}]})
    assert sent["req"]["decisions"][0]["by"] == "u1" and closed == [("Decided by u1: 0 approved, 1 rejected.", "rejected")]
