import json

from test_studio import make, st  # noqa: F401 -- the same studio fixture

from chakra_backend import employeework, projects, studio, studioprojects
from chakra_backend.errors import ChakraError


def test_employees_create_only_what_their_role_and_the_minutes_allow(st):  # noqa: F811
    d = make(st)["data"]
    ctx = lambda: studio.studio_ctx(st.ctx())  # noqa: E731
    by = {e["level"]: e["id"] for e in d["employees"]}
    s = ctx()
    role = next(e["role_template_id"] for e in studio._rows(s, "virtual_employees") if e["id"] == by["owner"])
    s.db.execute("UPDATE c_role_templates SET name='Plot Product Owner' WHERE id=?", (role,))
    s.db.commit()

    def work(verb, who, **kw):
        return employeework.run(ctx(), {"verb": verb, "as": by[who], **kw})

    def refused(verb, who, **kw):
        try:
            work(verb, who, **kw)
        except ChakraError as e:
            return e.code
        raise AssertionError(f"{verb} by {who} was allowed")

    assert refused("project-create", "specialist", name="Guidelines") == "forbidden"
    pid = work("project-create", "owner", name="Guidelines")["projectId"]
    goal = work("task-create", "owner", project=pid, title="Goal", objective="Agree it")["taskId"]
    assert refused("task-create", "lead", project=pid, title="x", objective="y") == "validation_failed"  # no minutes, no tasks
    milestone = work("milestone-create", "owner", project=pid, name="M", goal="G")["milestoneId"]
    assert refused("epic-create", "owner", project=pid, milestone=milestone, title="E", goal="G", minutes=goal) == "validation_failed"
    work("minutes", "lead", project=pid, task=goal, attendees="all", points="p", decisions="d")
    epic = work("epic-create", "owner", project=pid, milestone=milestone, title="E", goal="G", minutes=goal)["epicId"]
    story = work("story-create", "owner", project=pid, epic=epic, title="S", description="D", acceptance="A", assignee=by["lead"], minutes=goal)
    task = work("task-create", "lead", project=pid, title="T", objective="O", item=story["storyId"], minutes=goal, assignee=by["specialist"])["taskId"]
    assert refused("plan", "lead", project=pid, task=task, text="x") == "forbidden"
    work("plan", "specialist", project=pid, task=task, text="steps")
    assert refused("verify", "specialist", project=pid, task=task, verdict="pass", notes="n") == "forbidden"  # never your own work
    assert work("verify", "lead", project=pid, task=task, verdict="pass", notes="checked")["verdict"] == "pass"
    said = json.dumps(work("log", "owner", project=pid))
    assert "created story" in said and "recorded the minutes" in said and "verified: pass" in said

    answer = 'Agreed.\n```work\n{"verb": "task-create", "title": "From the answer", "objective": "o", "as": "%s"}\n{"verb": "plan", "task": "$1", "text": "x"}\n```\n' % by["specialist"]
    refused_lines = employeework.act(ctx(), by["owner"], pid, goal, answer)  # written by the owner: a name in the text changes nothing
    assert len(refused_lines) == 1 and "assignee" in refused_lines[0]  # the owner may create, not plan another's task
    made = [t for t in projects._rows(studioprojects._sctx(ctx()), pid, "Backlog") if t["title"] == "From the answer"]
    assert made and made[0]["created_by"] == by["owner"] and made[0]["sprint_id"]
