"""Deepen seeded Vani workflows and pair each with an independent audit."""
from __future__ import annotations

import json

from chakra_backend import studio, vani_quality, workflows
from vani_studio_seed import _upsert

APP = vani_quality.APP
SOURCE = vani_quality.SOURCE
VERDICT = json.dumps({"type": "object", "required": ["verdict", "score", "summary", "problems"], "properties": {
    "verdict": {"type": "string", "enum": ["pass", "rework"]}, "score": {"type": "integer"},
    "summary": {"type": "string"}, "problems": {"type": "array", "items": {
        "type": "object", "required": ["taskId", "what", "fix"], "properties": {
            "taskId": {"type": "string"}, "what": {"type": "string"}, "fix": {"type": "string"}}}}}})
REPORT = json.dumps({"type": "object", "required": ["verdict", "score", "summary", "issues"], "properties": {
    "verdict": {"type": "string", "enum": ["pass", "fix"]}, "score": {"type": "integer"},
    "summary": {"type": "string"}, "issues": {"type": "array", "items": {"type": "object",
        "required": ["taskId", "severity", "what", "fix"], "properties": {
            "taskId": {"type": "string"}, "severity": {"type": "string", "enum": ["high", "medium", "low"]},
            "what": {"type": "string"}, "fix": {"type": "string"}}}}}})

PRACTICE = {
    "Ambient Music": ("Ambient Arrangement Specialist", "Set instrumentation, rhythmic density, duration, loop points and interaction with speech.",
                      "Check cue duration, loop evidence, required versions and potential masking from the supplied evidence."),
    "Dialogue Assembly": ("Dialogue Edit Specialist", "Create the ordered edit decision list. Specify accepted take IDs and pauses in milliseconds.",
                          "Check order, exact IDs, cue boundaries, PCM compatibility and audible edit evidence."),
    "Dialogue Production": ("Dialogue Performance Specialist", "Prepare the performance sheet by speaker. Preserve exact approved lines and pronunciation notes. Record any unsupported delivery controls.",
                            "Check line coverage, exact text, voice references, review decisions and audible evidence."),
    "Mastering & Delivery": ("Mastering Specification Specialist", "Write exact targets, measurement method, tolerance and revisioned delivery criteria.",
                             "Compare channel and format facts, gain, LUFS, true peak and evaluation outcomes where supplied."),
    "Singer Replacement": ("Vocal Direction Specialist", "Plan permissible target, cadence, pronunciation, timing and retained identity references.",
                           "Check source/target IDs and permission evidence, plus the operator's articulation and artifact findings."),
    "Song Production": ("Song Arrangement Specialist", "Draft the section sequence, lyric cues, stem order, gains, offsets and peak budget as applicable.",
                        "Check section and stem coverage, source retention, clipping measurements and audition findings."),
    "Source Separation": ("Stem Specification Specialist", "Specify exact source, required stem roles, file formats and leakage checks.",
                           "Check output roles, completeness, integrity, signal leakage evidence and retained source."),
    "Subtitle Alignment": ("Subtitle Timing Specialist", "Draft the timing and readability rubric. Include cue boundaries, reading rate and version language.",
                           "Check time base, cue consistency and accepted revision. Treat unverified offsets as evidence awaiting confirmation."),
    "Transcription": ("Transcript Quality Specialist", "Prepare a glossary, uncertainty conventions and acceptance checks for names and line coverage.",
                      "Check language, coverage and uncertain terms. Cite WER or CER only when supplied."),
    "Voice Design": ("Voice Casting Specialist", "Create a casting rubric, contrasting read directions and audition lines. Record consent and source provenance needs.",
                     "Check exact sample identity, audition decision, consent evidence and voice fit."),
}


def deepen(ctx, catalog: dict) -> dict:
    audits = {}
    for section, entry in catalog.items():
        craft_role, craft, checks = PRACTICE[section]
        loan = {r["name"]: r for r in studio._rows(ctx, "role_templates", app=APP, section=section)}
        skill = next(r["skill_ids"] for r in loan.values() if r["skill_ids"]).split(";")[0]
        roles = {}
        for key, name, department, goal in (
            ("craft", craft_role, "Production", craft),
            ("technical", f"{section} Technical Reviewer", "Quality Assurance", checks),
            ("measure", f"{section} Quality Analyst", "Quality Assurance", "Measure completeness, formatting and integrity evidence for production checkpoints."),
            ("auditor-craft", f"{section} Craft Auditor", "Audit", "Independently check craft and fit to the production brief."),
            ("auditor-technical", f"{section} Technical Auditor", "Audit", "Independently check technical evidence, exact versions and unsupported claims."),
            ("auditor-delivery", f"{section} Delivery Auditor", "Audit", "Independently check approvals, provenance, handoff completeness and delivery readiness."),
            ("chief", f"{section} Chief Auditor", "Audit", "Consolidate independent findings into actionable repairs against production artifacts."),
            ("verifier", f"{section} Repair Verifier", "Quality Assurance", "Independently check each exact repair candidate against the audit finding and original version."),
        ):
            title = f"Vani {name}"
            roles[key] = _upsert(ctx, "role_templates", "role_template", {
                "app": APP, "section": section, "name": title, "level": "lead", "department": department,
                "goalTemplate": goal, "responsibility": goal, "rubric": checks if key != "craft" else craft,
                "skillIds": [skill], "source": SOURCE,
            }, app=APP, section=section, name=title)["id"]
        studio.division_grow(ctx, {"divisionId": entry["divisionId"]})
        stages = {}
        for position, key, name in (
            (2, "spec", "Production specification"), (3, "plan-qa", "Production readiness"),
            (6, "technical", "Technical and editorial review"), (7, "result-qa", "Result checks"),
            (10, "audit", "Independent audit"), (11, "repair", "Repair verification"),
        ):
            stages[key] = _upsert(ctx, "stages", "stage", {"app": APP, "section": section, "name": name,
                                  "position": position, "description": name, "output": name},
                                  app=APP, section=section, name=name)["id"]

        def template(role, stage, title, objective, output, kind="work", reviews=(), validation=""):
            return _upsert(ctx, "task_templates", "task_template", {
                "roleTemplateId": roles[role], "title": title, "stage": [stages[stage]], "kind": kind,
                "objective": objective, "inputSpec": "The project input and the linked task artifacts.",
                "outputSchema": output, "acceptance": "Cite exact artifact and result IDs. State gaps and the action needed.",
                "source": SOURCE, "skillIds": [skill], "reviews": list(reviews), "validationRules": validation,
                "runtimes": ["deterministic"] if kind == "qa_check" else [],
            }, role_template_id=roles[role], title=title)["id"]

        template("verifier", "repair", f"Verify the {section.lower()} repair",
                 "Read the audited output and the exact repair candidate. Check every named issue and look for regressions.",
                 VERDICT, "qa_signoff", validation=vani_quality.REPAIR_REVIEW)
        for wid in entry["workflowIds"]:
            flow = studio._get(ctx, "workflows", wid, "workflow")
            name = flow["name"]
            old = {s["key"]: s for s in json.loads(flow["steps"])}
            dialogue = "submit" in old
            for key, position in (("brief", 1), ("submit", 4), ("verify", 5), ("evidence", 5), ("signoff", 8), ("handoff", 9)):
                if key in old:
                    role_task = studio._get(ctx, "task_templates", old[key]["taskTemplateId"], "task template")
                    studio._simple_update("stages")(ctx, {"id": studio._split(role_task["stage"])[0], "position": position})
            planner = template("craft", "spec", f"Specify work for {name.lower()}",
                               craft + " Produce the concrete specification for this workflow, including exact known IDs and checks.",
                               "Markdown production specification with settings, source references and acceptance checks.")
            incoming = [] if dialogue else ["brief"]
            planqa = template("measure", "plan-qa", f"Check the production specification for {name.lower()}",
                              "Measure presence, format, completeness and available evidence for the production plan.",
                              "JSON deterministic report.", "qa_check", [planner])
            evkey = "verify" if dialogue else "evidence"
            evidence_id = old[evkey]["taskTemplateId"]
            tech = template("technical", "technical", f"Review the actual results for {name.lower()}",
                            checks + " Compare actual results against the approved inputs and flag gaps by task ID. Never claim to have listened.",
                            "Markdown verification report with measured facts, operator decisions, gaps and rework.")
            resultqa = template("measure", "result-qa", f"Measure output completeness for {name.lower()}",
                                "Check the recorded evidence and review for completeness and valid format.",
                                "JSON deterministic report.", "qa_check", [evidence_id, tech])
            def step(key, tid, *deps):
                return {"key": key, "taskTemplateId": tid, "dependsOn": list(deps)}

            steps = ([] if dialogue else [old["brief"]]) + [step("craft", planner, *incoming),
                     step("prep-qa", planqa, *incoming, "craft")]
            if dialogue:
                steps.append(old["submit"] | {"dependsOn": ["prep-qa"]})
                steps.append(old["verify"])
            else:
                steps.append(old["evidence"] | {"dependsOn": ["brief", "prep-qa"]})
            steps += [
                step("technical", tech, evkey, "craft"), step("result-qa", resultqa, evkey, "technical"),
                old["signoff"] | {"dependsOn": [evkey, "craft", "prep-qa", "technical", "result-qa"] + incoming},
                old["handoff"] | {"dependsOn": [evkey, "technical", "signoff"],
                                  "objective": "Write a draft handoff with exact Vani IDs, QA evidence, unresolved human approvals and the pending independent audit."},
            ]
            workflows.workflow_update(ctx, {"workflowId": wid, "steps": steps})

            production = {s["key"]: s["taskTemplateId"] for s in steps}
            audit_steps = []
            for key, label, goal, review in (
                ("auditor-craft", "creative fitness", "Check the intended use and section craft. Trace weaknesses to a concrete plan or evidence artifact.", ["craft", evkey, "technical"] + incoming),
                ("auditor-technical", "technical evidence", "Check measured facts, integrity, revisions and unsupported claims.", [evkey, "technical", "result-qa"]),
                ("auditor-delivery", "delivery readiness", "Check provenance, operator decisions and audience handoff. Flag missing evidence and misplaced certainty.", [evkey, "signoff", "handoff"]),
            ):
                tid = template(key, "audit", f"Audit {label} for {name.lower()}",
                               goal + " Use actual production task IDs. Direct actionable changes to the plan, technical report, handoff, or media evidence.",
                               REPORT, "audit", [production[k] for k in review])
                audit_steps.append(step(key, tid))
            chief = template("chief", "audit", f"Consolidate the audit for {name.lower()}",
                             "Compare all three reports. Merge duplicates and cite exact production tasks. Give repair instructions for every medium or high issue. "
                             "Use a pass only with no actionable issues. Name the editable work artifact or media evidence; discuss QA shortcomings through their underlying work.",
                             REPORT, "audit_report")
            audit_steps.append(step("audit-report", chief, *(s["key"] for s in audit_steps)))
            audit_name = vani_quality.AUDIT_PREFIX + name
            req = {"name": audit_name, "app": APP, "section": section, "kind": "audit", "steps": audit_steps,
                   "inputSpec": "A completed production project for this workflow.",
                   "description": "Independent craft, technical and delivery audits. Findings create a repair and separate verification before adoption."}
            existing = next(iter(studio._rows(ctx, "workflows", app=APP, section=section, name=audit_name)), None)
            record = (workflows.workflow_update(ctx, {"workflowId": existing["id"], "status": "active"} | req)
                      if existing else workflows.workflow_add(ctx, req))["workflow"]
            audits[wid] = record["id"]
    return audits
