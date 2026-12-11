from chakra_backend import kickoff


def _t(i, after="", kind=""):
    return {"id": i, "depends_on": after, "kind": kind}


def test_a_task_is_never_put_in_a_sprint_before_what_it_waits_for():
    tasks = [_t("a"), _t("b"), _t("c", "a"), _t("check", "b", "qa_check"), _t("sign", "check", "qa_signoff"), _t("loose")]
    got = kickoff.placement(tasks, {"a": 1, "b": 0, "c": 0}, 2)
    assert got == {"a": 1, "b": 0, "c": 1, "check": 0, "sign": 2, "loose": 2}
