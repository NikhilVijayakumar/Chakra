"""Attach project-scoped Vani production evidence to a Studio workflow."""
from __future__ import annotations

import hashlib
import json
import re
import tempfile
from pathlib import Path

from . import studio, studioprojects, vani_dialogue
from .errors import ChakraError

SOURCE = "vani-production"
KIND = "vani_evidence"
RENDER_TYPES = {
    "ambient": "music", "song": "music", "song_mix": "song_mix", "separation": "separation",
    "singing_conversion": "singing_conversion", "dialogue_assembly": "dialogue_assembly",
    "master_gain": "master_gain", "loudnorm": "loudnorm",
}
ANALYSIS_TYPES = {"asr", "alignment", "loudness_true_peak"}


def parse_input(body: str) -> dict:
    try:
        data = json.loads(body)
    except ValueError:
        data = None
    if (not isinstance(data, dict) or not {"projectId", "brief"} <= data.keys()
            or data.keys() - {"projectId", "brief", "sourceIds"}
            or not _id(data["projectId"]) or not isinstance(data["brief"], str) or not data["brief"].strip()):
        raise ChakraError("validation_failed", "Provide JSON with the Vani projectId and a nonempty production brief.")
    ids = data.get("sourceIds", [])
    if not isinstance(ids, list) or len(ids) > 100 or not all(_id(i) for i in ids):
        raise ChakraError("validation_failed", "sourceIds must contain up to 100 Vani source IDs in the expected order.")
    return data


def _id(value) -> bool:
    return isinstance(value, str) and bool(vani_dialogue.IDENTIFIER.fullmatch(value))


def _record(conn, *args) -> dict:
    return vani_dialogue._call(conn, *args)


def _asset(assets: dict, asset_id: str, digest: str | None = None) -> dict:
    asset = assets.get(asset_id, {})
    if asset.get("state") != "ok" or (digest is not None and asset["sha256"] != digest):
        raise ChakraError("validation_failed", f"Vani asset {asset_id} is missing, changed or lacks a verified digest.")
    return {"id": asset_id, "sha256": asset["sha256"], "size_bytes": asset["size_bytes"]}


def _safe(data):
    """Keep production data in Studio while omitting internal filesystem locations."""
    if isinstance(data, dict):
        return {k: _safe(v) for k, v in data.items()
                if k not in {"path", "source_path", "stored_path", "model", "executable", "tool", "conversion"}}
    if isinstance(data, list):
        return [_safe(item) for item in data]
    return data


def _render(conn, project: str, result_id: str, mode: str, assets: dict) -> tuple[dict, list[str]]:
    renders = _record(conn, "audio", "list", project)["renders"]
    if not any(item["id"] == result_id for item in renders):
        raise ChakraError("validation_failed", "Paste a Vani render ID that belongs to this project.")
    data = _record(conn, "audio", "show", project, result_id)
    render, outputs = data["render"], data["outputs"]
    settings = render.get("provenance", {}).get("settings", {})
    if render["operation"] != RENDER_TYPES[mode] or (mode == "ambient" and settings.get("lyrics")):
        raise ChakraError("validation_failed", f"Vani render {result_id} belongs to a different production operation.")
    if not outputs:
        raise ChakraError("validation_failed", "The selected Vani render has no stored audio outputs.")
    for output in outputs:
        _asset(assets, output["id"], output["sha256"])
    if mode == "dialogue_assembly":
        reviewed = {take["id"]: take["review"] for take in _record(conn, "dialogue", "list", project)["renders"]}
        for source in render["inputs"]:
            source_id = source["id"]
            _asset(assets, source_id, source["sha256"])
            if reviewed.get(source_id) != "accepted":
                raise ChakraError("validation_failed", f"Accept the source dialogue take {source_id} in Vani before handoff.")
    decisions = _record(conn, "analysis", "decision", "list", project)["decisions"]
    for output in outputs:
        choices = [d for d in decisions if d["target"] == {"kind": "derived_audio_output", "id": output["id"]}]
        output["listening_decision"] = max(choices, key=lambda d: d["sequence"])["decision"] if choices else None
    source_ids = [i.get("id") or i.get("output_id") or i.get("sample_id") for i in render["inputs"]]
    return data, [i for i in source_ids if i]


def _analysis(conn, project: str, result_id: str, assets: dict, method: str | None = None) -> dict:
    evidence = _record(conn, "analysis", "show", project, result_id)["evidence"]
    if evidence["outcome"] != "completed" or (method and evidence["method"] != method):
        raise ChakraError("validation_failed", "Choose completed evidence of the analysis method named in this task.")
    _asset(assets, evidence["source"]["id"], evidence["source"]["sha256"])
    return evidence


def _subtitles(conn, project: str, result_id: str, revision: str, assets: dict) -> tuple[dict, list[str]]:
    cue = _record(conn, "analysis", "cue", "show", project, result_id, "--revision", revision)["cue_version"]
    _asset(assets, cue["source"]["id"], cue["source"]["sha256"])
    target = {"kind": "cue_version", "id": result_id, "revision": int(revision)}
    decisions = _record(conn, "analysis", "decision", "list", project)["decisions"]
    latest = max((d for d in decisions if d["target"] == target), key=lambda d: d["sequence"], default=None)
    if latest is None or latest["decision"] != "accepted":
        raise ChakraError("validation_failed", "Accept the exact cue revision in Vani before exporting.")
    exports = {}
    with tempfile.TemporaryDirectory(prefix="chakra-vani-subtitles-") as work:
        for format in ("srt", "vtt"):
            path = Path(work) / f"subtitles.{format}"
            _record(conn, "subtitles", "export", project, result_id, "--revision", revision,
                    "--format", format, "--output", str(path))
            data = path.read_bytes()
            exports[format] = {"text": data.decode("utf-8"), "sha256": hashlib.sha256(data).hexdigest()}
    return {"cue_version": cue, "review": "accepted", "exports": exports}, [cue["source"]["id"]]


def run(ctx, p, task: dict, req: dict, mode: str) -> dict:
    division = studio._get(ctx, "divisions", p.row["division_id"], "division")
    if division["app"] != vani_dialogue.APP:
        raise ChakraError("validation_failed", "Vani evidence requires a Vani Studio project.")
    deps = studio._split(task["depends_on"])
    if not deps:
        raise ChakraError("validation_failed", "Vani evidence requires the production brief task.")
    root = studioprojects._own_task(p, deps[0])
    inputs = parse_input(root["inputs"].partition(vani_dialogue.PROJECT_INPUT)[2])
    project = inputs["projectId"]
    raw = req.get("variables")
    supplied = raw.get("vani_result") if isinstance(raw, dict) else None
    if mode == "subtitles":
        version = re.fullmatch(r"([A-Za-z0-9_-]{1,80})@([1-9][0-9]{0,8})", supplied or "") if isinstance(supplied, str) else None
        if not version:
            raise ChakraError("validation_failed", "Enter the exact accepted cue ID and revision as id@revision.")
        result_id, revision = version.groups()
    else:
        if not _id(supplied):
            raise ChakraError("validation_failed", "Enter the Vani result ID for this evidence task.")
        result_id, revision = supplied, ""
    conn = vani_dialogue._connection(ctx)
    try:
        assets = {a["id"]: a for a in _record(conn, "assets", "check", "--project-id", project)["assets"]}
        if mode in RENDER_TYPES:
            result, sources = _render(conn, project, result_id, mode, assets)
        elif mode in ANALYSIS_TYPES:
            result = _analysis(conn, project, result_id, assets, mode)
            sources = [result["source"]["id"]]
        elif mode == "evaluation":
            result = _record(conn, "analysis", "evaluation", "show", project, result_id)["evaluation"]
            results = [_analysis(conn, project, i, assets) for i in result["evidence_ids"]]
            result["evidence_sources"] = [r["source"] for r in results]
            sources = list(dict.fromkeys(r["source"]["id"] for r in results))
        elif mode == "subtitles":
            result, sources = _subtitles(conn, project, result_id, revision, assets)
        elif mode == "voice":
            samples = _record(conn, "voice-designs", "samples", "list", project)["samples"]
            selected = next((s for s in samples if s["id"] == result_id), None)
            if not selected or selected["review"] != "accepted":
                raise ChakraError("validation_failed", "Choose an accepted voice-design sample from this Vani project.")
            result = selected | {"asset": _asset(assets, result_id)}
            sources = [selected["design_id"]]
        else:
            raise ChakraError("validation_failed", "The task has no supported Vani evidence category.")
    except (KeyError, TypeError, ValueError, OSError) as exc:
        raise ChakraError("runtime_error", "Vani returned incomplete or unreadable production evidence.") from exc
    if inputs.get("sourceIds") and inputs["sourceIds"] != sources:
        raise ChakraError("validation_failed", "The verified result does not use the listed source IDs in order.")
    return {"projectId": project, "resultId": result_id, "category": mode, "record": _safe(result)}
