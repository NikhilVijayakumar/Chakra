"""An order never publishes, and waits only on what comes before it."""
from chakra_backend import orders


def test_publishing_and_advertising_are_refused():
    for name in ("W6 Publish and verify", "W7 Campaign", "W11 Paid advertising (only when a budget exists)", "W10 Promotion without paid ads"):
        assert orders.NEVER.search(name), name
    for name in ("W4 Release plan", "W5 Asset kit per channel", "P1 Comic from the approved script"):
        assert not orders.NEVER.search(name), name


def test_an_item_starts_only_after_what_it_waits_for():
    order = {"items": [{"status": "needs_you", "after": []}, {"status": "waiting", "after": [0]}]}
    assert not orders._ready(order, order["items"][1])
    order["items"][0]["status"] = "done"
    assert orders._ready(order, order["items"][1])


def test_a_sign_off_is_never_answered_by_itself():
    assert not orders._answered(None, {"status": "running", "waiting": []})
