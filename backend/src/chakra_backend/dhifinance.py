"""What the recorded revenue, expenses and budgets say (Dhi only). Only what a person has entered: nothing is estimated from outside.

Per month: revenue, expenses, net. Budget against actual: an approved budget line (item, month, amount) against the month's expenses of the same category.
Per product: revenue, expenses, net. Runway: all recorded revenue minus all recorded expenses, in months of the recent monthly spend. It is not a bank balance.
"""
from __future__ import annotations

from collections import defaultdict

from . import dhi

RECENT = 3  # months of spend the runway is divided by
NEAR = 0.9  # a budget line at or above this share of its amount is 'near'


def _amount(r: dict) -> float:
    try:
        return float(r.get("amount") or 0)
    except ValueError:
        return 0.0


def summarise(finance: list[dict], budgets: list[dict]) -> dict:
    months: dict[str, dict] = defaultdict(lambda: {"revenue": 0.0, "expense": 0.0})
    products: dict[str, dict] = defaultdict(lambda: {"revenue": 0.0, "expense": 0.0})
    spent: dict[tuple[str, str], float] = defaultdict(float)
    for r in finance:
        if not r.get("date") or r.get("type") not in ("revenue", "expense"):
            continue
        m = r["date"][:7]
        months[m][r["type"]] += _amount(r)
        products[r.get("product") or "(none)"][r["type"]] += _amount(r)
        if r["type"] == "expense":
            spent[(m, (r.get("category") or "").strip().lower())] += _amount(r)
    rows = [{"month": m, **v, "net": round(v["revenue"] - v["expense"], 2)} for m, v in sorted(months.items())]
    lines = []
    for b in budgets:
        if b.get("status") != dhi.APPROVED or not b.get("month"):
            continue
        used, amount = spent.get((b["month"], b["item"].strip().lower()), 0.0), _amount(b)
        lines.append({"item": b["item"], "month": b["month"], "budget": amount, "spent": round(used, 2),
                      "status": "over" if used > amount else "near" if amount and used >= NEAR * amount else "ok"})
    recent = [r["expense"] for r in rows[-RECENT:]]
    net = sum(r["net"] for r in rows)
    burn = sum(recent) / len(recent) if recent else 0.0
    return {"months": rows, "budget": sorted(lines, key=lambda x: (x["month"], x["item"])),
            "products": [{"product": p, **v, "net": round(v["revenue"] - v["expense"], 2)} for p, v in sorted(products.items())],
            "net": round(net, 2), "burn": round(burn, 2), "runwayMonths": round(net / burn, 1) if burn and net > 0 else None}


def finance(ctx, req: dict) -> dict:
    actor = dhi.actor_of(ctx, req)
    company = dhi.company_of(ctx, req, actor)
    return summarise(dhi.visible(ctx, actor, "finance", company, group=True), dhi.visible(ctx, actor, "budgets", company, group=True))


COMMANDS = {("dhi", "finance"): finance}
