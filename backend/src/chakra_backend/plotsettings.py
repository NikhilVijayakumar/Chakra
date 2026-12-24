"""Settings of a plot project that runs the agile workflow (specs `plot-studio-agile-workflow`): the rubric, the thresholds, the raters and the limits.

They are data of the project (`projects/<id>/plot-settings.json`), made from the recommended defaults when the project starts, and the owner may change them later. A change gets
the next `version`; ratings and flags record the version they used, so an earlier one is never rewritten.

`AGILE_GENRES` names the genres that use this workflow so far (the Psychological thriller first); another genre is added here when its division is ready.
"""
from __future__ import annotations

from . import vfs

AGILE_GENRES = ("Psychological thriller", "Action-crime thriller", "Romantic drama", "Romantic thriller")
FILE = "projects/{id}/plot-settings.json"

DEFAULTS = {
    "version": 1,
    "scale": [1, 5],
    "rubric": {
        "emotion": {"1": "Flat or absent; the reader feels nothing", "3": "Present but generic, or not earned by what came before",
                    "5": "Specific, earned, moves the reader, and changes across the story"},
        "pacing": {"1": "Drags or rushes with no purpose", "3": "Mostly steady with some slack or hurry", "5": "Every scene earns its place; rhythm varies; release follows build"},
        "suspense": {"1": "No open question", "3": "An open question, but low stakes or predictable", "5": "A clear question, rising stakes, fair delay and a payoff"},
    },
    "thresholds": {"ratingDrop": 0.5, "majorRatingDrop": 1.0, "ratersDisagree": 2, "minRaters": 3, "countDrop": 1, "majorCountDrop": 3, "flatStretch": 6},
    # role names of the raters; `always` rate every stage, `perStage` are added for the stage (its lead is resolved from the stage)
    "raters": {"always": ["Plot Section Head", "Plot Product Owner"], "perStage": ["stage lead", "Narada creative lead", "Narada marketing leads", "QA Lead", "Audit Lead"]},
    "limits": {"qaRounds": 2, "auditRounds": 1},
    "brainstorm": False,  # the Pitch stage makes the idea; True adds the scored brainstorm of the whole team before the first stage
    "topicsOff": [],  # content topics this plot does not use (violence, sexual, ...): rules tagged with one are not given to any step
    "topicsOn": {},  # by stage name, the topics of `topicsOff` that this stage uses all the same: {"Events": ["violence"]}
    "ideaTags": [],  # what this story is (`pov=close`, `pressure=memory`, ...): rules tagged with one of these are given too
    "skipSteps": [],  # workflow steps this plot does not run
    "carryLeftovers": True,  # after the last round the open gaps go into the stage output and the work goes on
    "auditPerStage": True,
    "qa": True,  # the quality checks of the stages (decision 61): a project turns them off in Settings. The default is on (a default Claude chose, for the owner to confirm)
    "audit": True,  # the final audit of the events (decision 61), the same
    "semanticStages": ["Plot structure", "Events"],  # v2: where a model reads the candidate against the graph (and craft knowledge) at the checkpoint; its findings never decide a gate alone
    "semanticCompare": "graph",  # graph, common or both
}


def uses_agile(genre: str) -> bool:
    return genre in AGILE_GENRES


def ensure(ctx, project_id: str) -> dict:
    """The project's settings; made from the defaults the first time."""
    path = FILE.format(id=project_id)
    got = vfs.read_json(ctx, path, None)
    if got:
        return got
    from . import plottemplates

    made = {**DEFAULTS, "templateVersions": plottemplates.newest(ctx)}  # the project keeps the template versions of its start (decisions 72, 73, 75)
    vfs.write_json(ctx, path, made)
    return dict(made)


def off_topics(cfg: dict, stage: str) -> list[str]:
    """The content topics this stage leaves out."""
    return [t for t in cfg.get("topicsOff") or [] if t not in (cfg.get("topicsOn") or {}).get(stage, [])]


def get(ctx, project_id: str) -> dict | None:
    """The settings, or None when the project does not run the agile workflow."""
    return vfs.read_json(ctx, FILE.format(id=project_id), None) or None


def update(ctx, project_id: str, changes: dict) -> dict:
    """Change settings (any top-level key; `thresholds`, `limits` and `raters` are merged). The version goes up by one."""
    now = get(ctx, project_id) or dict(DEFAULTS)
    new = {**now, "version": int(now["version"]) + 1}
    for key, value in changes.items():
        if key == "version":
            continue
        new[key] = {**now.get(key, {}), **value} if isinstance(value, dict) and isinstance(now.get(key), dict) else value
    vfs.write_json(ctx, FILE.format(id=project_id), new)
    return new


LEFTOVERS = "projects/{id}/plot-leftovers.json"


def add_leftovers(ctx, project_id: str, stage: str, source: str, round_: int, problems: list) -> None:
    """Gaps still open after the last round of QA or audit: kept with the project, written into the stage's output, shown to the product owner at sign-off."""
    rows = vfs.read_json(ctx, LEFTOVERS.format(id=project_id), [])
    rows.append({"stage": stage, "source": source, "round": round_, "problems": problems})
    vfs.write_json(ctx, LEFTOVERS.format(id=project_id), rows)


def leftovers(ctx, project_id: str) -> list:
    return vfs.read_json(ctx, LEFTOVERS.format(id=project_id), [])
