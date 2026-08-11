# SPDX-FileCopyrightText: 2026 Digitable
# SPDX-License-Identifier: MIT
"""Durable accepted/rejected traces for modular Blender authoring."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .manifest import ID_PATTERN, save_graph

TRACE_SCHEMA_VERSION = 1
TRACE_STAGES = {
    "intent",
    "decomposition",
    "blockout",
    "sculpt",
    "retopology",
    "bake",
    "material",
    "rig",
    "animation",
    "lod",
    "render",
    "visual-qa",
    "export",
}
TRACE_VERDICTS = {"pending", "accepted", "rejected"}


class TrainingTraceError(ValueError):
    """Raised when a trace cannot be used as training evidence."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _prompt_hash(prompt: str) -> str:
    return "sha256:" + hashlib.sha256(prompt.encode("utf-8")).hexdigest()


def new_trace(
    trace_id: str,
    graph_id: str,
    prompt: str,
    *,
    spec: dict[str, Any] | None = None,
    store_prompt: bool = True,
) -> dict[str, Any]:
    if not ID_PATTERN.fullmatch(trace_id) or not ID_PATTERN.fullmatch(graph_id):
        raise TrainingTraceError("trace_id and graph_id must be stable ids")
    trace: dict[str, Any] = {
        "schemaVersion": TRACE_SCHEMA_VERSION,
        "traceId": trace_id,
        "graphId": graph_id,
        "createdAt": _utc_now(),
        "sourcePromptHash": _prompt_hash(prompt),
        "spec": spec or {},
        "events": [],
        "finalVerdict": "pending",
        "metrics": {},
        "artifacts": [],
        "notes": [],
    }
    if store_prompt:
        trace["sourcePrompt"] = prompt
    return trace


def trace_validation_errors(trace: dict[str, Any], *, final: bool = False) -> list[str]:
    errors: list[str] = []
    if trace.get("schemaVersion") != TRACE_SCHEMA_VERSION:
        errors.append(f"schemaVersion must be {TRACE_SCHEMA_VERSION}")
    for key in ("traceId", "graphId"):
        value = trace.get(key)
        if not isinstance(value, str) or not ID_PATTERN.fullmatch(value):
            errors.append(f"{key} is invalid: {value!r}")
    digest = trace.get("sourcePromptHash")
    if not isinstance(digest, str) or not digest.startswith("sha256:") or len(digest) != 71:
        errors.append("sourcePromptHash must be a sha256 digest")
    if trace.get("finalVerdict") not in TRACE_VERDICTS:
        errors.append("finalVerdict is invalid")
    if final and trace.get("finalVerdict") == "pending":
        errors.append("final trace needs an accepted or rejected verdict")
    events = trace.get("events")
    if not isinstance(events, list):
        errors.append("events must be an array")
        events = []
    expected_sequence = 1
    for index, event in enumerate(events):
        if not isinstance(event, dict):
            errors.append(f"events[{index}] must be an object")
            continue
        if event.get("sequence") != expected_sequence:
            errors.append(f"events[{index}].sequence must be {expected_sequence}")
        expected_sequence += 1
        if event.get("stage") not in TRACE_STAGES:
            errors.append(f"events[{index}].stage is invalid")
        if not isinstance(event.get("action"), str) or not event["action"].strip():
            errors.append(f"events[{index}].action is required")
        if event.get("verdict") not in TRACE_VERDICTS:
            errors.append(f"events[{index}].verdict is invalid")
        defects = event.get("defectCodes", [])
        if not isinstance(defects, list) or not all(
            isinstance(item, str) and ID_PATTERN.fullmatch(item) for item in defects
        ):
            errors.append(f"events[{index}].defectCodes must contain ids")
    return list(dict.fromkeys(errors))


def append_event(
    trace: dict[str, Any],
    stage: str,
    action: str,
    *,
    module_id: str | None = None,
    parameters: dict[str, Any] | None = None,
    metrics: dict[str, Any] | None = None,
    artifacts: list[str] | None = None,
    verdict: str = "pending",
    defect_codes: list[str] | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    if stage not in TRACE_STAGES:
        raise TrainingTraceError(f"invalid stage: {stage}")
    if verdict not in TRACE_VERDICTS:
        raise TrainingTraceError(f"invalid verdict: {verdict}")
    if module_id is not None and not ID_PATTERN.fullmatch(module_id):
        raise TrainingTraceError(f"invalid module id: {module_id}")
    event: dict[str, Any] = {
        "sequence": len(trace.setdefault("events", [])) + 1,
        "timestamp": _utc_now(),
        "stage": stage,
        "action": action,
        "verdict": verdict,
        "parameters": parameters or {},
        "metrics": metrics or {},
        "artifacts": artifacts or [],
        "defectCodes": defect_codes or [],
    }
    if module_id is not None:
        event["moduleId"] = module_id
    if note:
        event["note"] = note
    trace["events"].append(event)
    errors = trace_validation_errors(trace)
    if errors:
        trace["events"].pop()
        raise TrainingTraceError("; ".join(errors))
    return event


def finalize_trace(
    trace: dict[str, Any],
    verdict: str,
    *,
    metrics: dict[str, Any] | None = None,
    artifacts: list[str] | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    if verdict not in {"accepted", "rejected"}:
        raise TrainingTraceError("final verdict must be accepted or rejected")
    trace["finalVerdict"] = verdict
    trace["metrics"] = metrics or trace.get("metrics", {})
    trace["artifacts"] = sorted(set((trace.get("artifacts") or []) + (artifacts or [])))
    if note:
        trace.setdefault("notes", []).append(note)
    errors = trace_validation_errors(trace, final=True)
    if errors:
        raise TrainingTraceError("; ".join(errors))
    return trace


def save_trace(path: str | Path, trace: dict[str, Any], *, final: bool = False) -> None:
    errors = trace_validation_errors(trace, final=final)
    if errors:
        raise TrainingTraceError("; ".join(errors))
    save_graph(path, trace)


def load_trace(path: str | Path) -> dict[str, Any]:
    trace_path = Path(path).expanduser().resolve()
    try:
        value = json.loads(trace_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TrainingTraceError(f"cannot load trace: {trace_path}") from exc
    if not isinstance(value, dict):
        raise TrainingTraceError("trace root must be an object")
    errors = trace_validation_errors(value)
    if errors:
        raise TrainingTraceError("; ".join(errors))
    return value
