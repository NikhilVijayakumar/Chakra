"""Run the Vani dialogue workflow against the same project store as hosted Vani."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

from . import studio, studioprojects
from .errors import ChakraError

APP = "vani"
SOURCE = "vani-dialogue"
SUBMIT = "vani_dialogue_submit"
VERIFY = "vani_dialogue_verify"
KINDS = (SUBMIT, VERIFY)
PROJECT_INPUT = "Project input:\n"
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,80}")
ERROR_CODE = re.compile(r"[A-Z][A-Z0-9_]{1,79}")
ERROR_MESSAGES = {
    "DIALOGUE_INVALID": "Check line IDs, speaker names and text against the workflow input.",
    "DIALOGUE_NOT_FOUND": "Check the Vani project ID.",
    "DIALOGUE_UNRESOLVED": "Set an accepted, available default voice for every speaker in Vani.",
    "DIALOGUE_RUNTIME_UNAVAILABLE": "Configure VANI_AUDIO_CLI and VANI_TTS_MODEL for Karma.",
    "DIALOGUE_AUDIO_UNAVAILABLE": "Restore or regenerate the missing take in Vani.",
    "SUBTITLE_NOT_ACCEPTED": "Accept the exact cue revision in Vani before exporting.",
    "AUDIO_NOT_FOUND": "Paste the render ID shown in the selected Vani project.",
    "ANALYSIS_NOT_FOUND": "Check the result ID and the Vani project used to start this workflow.",
}


def _connection(ctx) -> tuple[Path, dict]:
    db = studio.company(ctx)
    row = db.execute("SELECT cli_path, bundled_cli FROM app_registry WHERE slug=?", (APP,)).fetchone()
    configured = ctx.settings.get("vani_cli") or os.environ.get("VANI_CLI")
    cli = Path(configured or (row["cli_path"] or row["bundled_cli"] if row else "") or ".")
    if not cli.is_absolute() or not cli.is_file() or cli.suffix.lower() in {".bat", ".cmd"}:
        raise ChakraError("runtime_error", "Set CHAKRA_VANI_CLI to the absolute path of the Vani executable for Karma.")
    env = os.environ.copy()
    if not env.get("VANI_DATA_DIR"):
        from . import settings

        row = db.execute("SELECT path FROM data_root WHERE id=1").fetchone()
        root = settings.data_root_env() or (row["path"] if row else "")
        if not root:
            raise ChakraError("runtime_error", "Open Vani in Karma to initialize its shared data folder.")
        env["VANI_DATA_DIR"] = str(Path(root) / "karma" / "vani")
    return cli, env


def _call(connection: tuple[Path, dict], *args: str, missing: str = "") -> dict | None:
    cli, env = connection
    try:
        result = subprocess.run([str(cli), *args], stdin=subprocess.DEVNULL, capture_output=True,
                                encoding="utf-8", errors="replace", env=env, timeout=45, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ChakraError("runtime_error", "The Vani CLI did not respond. Check the configured executable and retry.") from exc
    if result.returncode and not (args[:2] == ("assets", "check") and result.returncode == 1 and result.stdout.strip()):
        code = ""
        try:
            code = json.loads(result.stderr)["error"]["code"]
        except (ValueError, KeyError, TypeError):
            pass
        if missing and code == missing:
            return None
        label = " " + code if isinstance(code, str) and ERROR_CODE.fullmatch(code) else ""
        hint = ERROR_MESSAGES.get(code, "") if isinstance(code, str) else ""
        raise ChakraError("runtime_error", f"Vani {' '.join(args[:2])} failed.{label} {hint}".rstrip())
    try:
        data = json.loads(result.stdout)
        if isinstance(data, dict):
            return data
    except ValueError:
        pass
    raise ChakraError("runtime_error", "The Vani CLI returned an invalid response.")


def parse_input(body: str) -> tuple[str, list[dict]]:
    try:
        data = json.loads(body)
    except ValueError:
        data = None
    if not isinstance(data, dict) or set(data) != {"projectId", "segments"}:
        raise ChakraError("validation_failed", "Enter JSON with projectId and ordered segments in the project input.")
    project_id, segments = data["projectId"], data["segments"]
    if not isinstance(project_id, str) or not IDENTIFIER.fullmatch(project_id):
        raise ChakraError("validation_failed", "Enter the ID of the existing Vani project.")
    if not isinstance(segments, list) or not 1 <= len(segments) <= 100:
        raise ChakraError("validation_failed", "Provide 1 to 100 dialogue segments.")
    ids = set()
    for segment in segments:
        if (not isinstance(segment, dict) or set(segment) != {"id", "speaker", "text"}
                or not isinstance(segment["id"], str) or not IDENTIFIER.fullmatch(segment["id"])
                or segment["id"] in ids
                or not isinstance(segment["speaker"], str) or not 1 <= len(segment["speaker"].strip()) <= 120
                or len(segment["speaker"]) > 120
                or not isinstance(segment["text"], str) or not 1 <= len(segment["text"].strip()) <= 4000
                or len(segment["text"]) > 4000):
            raise ChakraError("validation_failed", "Each segment needs a unique ID, a speaker and nonblank text up to 4000 characters.")
        ids.add(segment["id"])
    return project_id, segments


def _submit(ctx, p, task) -> dict:
    project_id, segments = parse_input(task["inputs"].partition(PROJECT_INPUT)[2])
    payload = json.dumps([p.id, task["id"], project_id, segments], sort_keys=True, ensure_ascii=False)
    graph_id = f"chakra-dialogue-{hashlib.sha256(payload.encode()).hexdigest()}"
    document = {"format": "vani.dialogue-segments", "version": 1, "batch_id": graph_id,
                "segments": [s | {"delivery": {"emotion": None, "pacing": None}} for s in segments]}
    connection = _connection(ctx)
    existing = _call(connection, "jobs", "list", "--graph-id", graph_id, missing="JOB_NOT_FOUND")
    if existing is None:
        with tempfile.TemporaryDirectory(prefix="chakra-vani-") as tmp:
            path = Path(tmp) / "dialogue.json"
            path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
            submitted = _call(connection, "dialogue", "submit-segments", project_id, "--file", str(path),
                              missing="JOB_CONFLICT")
        if submitted is not None:
            jobs = submitted["jobs"]
        else:
            existing = _call(connection, "jobs", "list", "--graph-id", graph_id)
            jobs = _existing_jobs(existing, project_id, segments)
    else:
        jobs = _existing_jobs(existing, project_id, segments)
    if [job["node_id"] for job in jobs] != [s["id"] for s in segments]:
        raise ChakraError("runtime_error", "Vani returned jobs that do not match the submitted line order.")
    return {"projectId": project_id, "graphId": graph_id,
            "lines": [segment | {"jobId": job["job_id"]} for segment, job in zip(segments, jobs)],
            "next": "Dispatch the pending graph with Vani jobs run, then listen to and accept each take in Vani."}


def _existing_jobs(existing: dict, project_id: str, segments: list[dict]) -> list[dict]:
    jobs = existing["jobs"]
    if (any(job["project_id"] != project_id for job in jobs)
            or [job["node_id"] for job in jobs] != [s["id"] for s in segments]):
        raise ChakraError("runtime_error", "The existing Vani graph does not match this project and script.")
    return jobs


def _verify(ctx, p, task, req: dict) -> dict:
    dep_ids = studio._split(task["depends_on"])
    if len(dep_ids) != 1:
        raise ChakraError("validation_failed", "Take verification requires the submission receipt.")
    submission = studioprojects._own_task(p, dep_ids[0])
    if submission["kind"] != SUBMIT or submission["status"] != "done" or not submission["output_ref"]:
        raise ChakraError("validation_failed", "Complete the dialogue submission before verifying takes.")
    receipt = json.loads(studioprojects.artifact_read(ctx, req | {"path": submission["output_ref"]})["content"])
    connection = _connection(ctx)
    project_id, graph_id = receipt["projectId"], receipt["graphId"]
    jobs = {job["job_id"]: job for job in _call(connection, "jobs", "list", "--graph-id", graph_id)["jobs"]}
    renders = {render["id"]: render for render in _call(connection, "dialogue", "list", project_id)["renders"]}
    assets = {asset["id"]: asset for asset in _call(connection, "assets", "check", "--project-id", project_id)["assets"]
              if asset["kind"] == "dialogue_render"}
    takes = []
    for line in receipt["lines"]:
        job = jobs.get(line["jobId"], {})
        if job.get("project_id") != project_id or job.get("node_id") != line["id"]:
            raise ChakraError("validation_failed", f"Vani job for line {line['id']} is missing or mismatched.")
        if job["state"] != "completed" or not job.get("result_id"):
            raise ChakraError("validation_failed", f"Line {line['id']} is {job['state']} in Vani. Finish or retry its job before verifying takes.")
        render_id = job["result_id"]
        render = renders.get(render_id, {})
        if render.get("review") != "accepted":
            raise ChakraError("validation_failed", f"Review and accept the Vani take for line {line['id']} ({render_id}) before continuing.")
        if render.get("text") != line["text"] or assets.get(render_id, {}).get("state") != "ok":
            raise ChakraError("validation_failed", f"The accepted Vani take for line {line['id']} is missing, changed or mismatched.")
        takes.append(line | {"renderId": render_id, "sampleId": render["sample_id"],
                             "review": "accepted", "sha256": assets[render_id]["sha256"]})
    return {"projectId": project_id, "graphId": graph_id, "takes": takes}


def run(ctx, p, task, req: dict) -> dict:
    division = studio._get(ctx, "divisions", p.row["division_id"], "division")
    if division["app"] != APP:
        raise ChakraError("validation_failed", "Vani operations require a Vani Studio project.")
    try:
        return _submit(ctx, p, task) if task["kind"] == SUBMIT else _verify(ctx, p, task, req)
    except (KeyError, TypeError, ValueError, OSError) as exc:
        raise ChakraError("runtime_error", "Vani workflow data could not be read. Verify the CLI version and the submission receipt.") from exc
