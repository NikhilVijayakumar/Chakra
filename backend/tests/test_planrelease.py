from chakra_backend import planning


class P:
    def __init__(self, rows):
        self.data = {r["id"]: r for r in rows}

    def rows(self, tab):
        return list(self.data.values())

    def put(self, tab, row):
        self.data[row["id"]] = row


def test_the_decision_from_above_releases_a_refused_plan(monkeypatch):
    monkeypatch.setattr(planning, "_tasks", lambda p: p.rows("Backlog"))
    p = P([{"id": "check", "kind": "plan_approval", "status": "blocked", "depends_on": "plan;decide"},
           {"id": "work", "kind": "", "status": "todo", "depends_on": "plan;check"}])
    planning._release(p, "decide")
    assert p.data["check"]["status"] == "done"
    assert p.data["work"]["depends_on"] == "plan;check;decide"
