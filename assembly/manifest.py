# SPDX-FileCopyrightText: 2026 Digitable
# SPDX-License-Identifier: MIT
"""Pure-Python FormGraph validation and state transitions."""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
MODULE_STATUSES = {"planned", "building", "built", "validated", "rejected"}
CHECKPOINT_STATUSES = {"pending", "pass", "fail"}
ATTACHMENT_MODES = {"parent", "rigid-skin", "deform", "constraint", "socket", "surface"}
TRANSITIONS = {
    "planned": {"building"},
    "building": {"built", "rejected"},
    "built": {"validated", "rejected", "building"},
    "validated": {"rejected"},
    "rejected": {"building"},
}


class FormGraphError(ValueError):
    """Raised when a FormGraph is invalid or cannot advance safely."""


def load_graph(path: str | Path) -> dict[str, Any]:
    manifest_path = Path(path).expanduser().resolve()
    try:
        graph = json.loads(manifest_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise FormGraphError(f"manifest not found: {manifest_path}") from exc
    except json.JSONDecodeError as exc:
        raise FormGraphError(f"invalid JSON at line {exc.lineno}: {exc.msg}") from exc
    if not isinstance(graph, dict):
        raise FormGraphError("manifest root must be an object")
    return graph


def save_graph(path: str | Path, graph: dict[str, Any]) -> None:
    manifest_path = Path(path).expanduser().resolve()
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(graph, indent=2, ensure_ascii=False) + "\n"
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=manifest_path.parent, delete=False
    ) as handle:
        handle.write(payload)
        temporary = Path(handle.name)
    os.replace(temporary, manifest_path)


def _ids(items: Any, label: str, errors: list[str]) -> list[str]:
    if not isinstance(items, list):
        errors.append(f"{label} must be an array")
        return []
    result: list[str] = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"{label}[{index}] must be an object")
            continue
        item_id = item.get("id")
        if not isinstance(item_id, str) or not ID_PATTERN.fullmatch(item_id):
            errors.append(f"{label}[{index}].id is invalid: {item_id!r}")
        else:
            result.append(item_id)
    duplicates = sorted(item for item, count in Counter(result).items() if count > 1)
    if duplicates:
        errors.append(f"duplicate {label} ids: {', '.join(duplicates)}")
    return result


def _cycle_errors(edges: dict[str, set[str]]) -> list[str]:
    errors: list[str] = []
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node: str, trail: list[str]) -> None:
        if node in visiting:
            start = trail.index(node) if node in trail else 0
            errors.append("dependency cycle: " + " -> ".join(trail[start:] + [node]))
            return
        if node in visited:
            return
        visiting.add(node)
        for dependency in sorted(edges.get(node, set())):
            visit(dependency, trail + [node])
        visiting.remove(node)
        visited.add(node)

    for node in sorted(edges):
        visit(node, [])
    return list(dict.fromkeys(errors))


def validation_errors(graph: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if graph.get("schemaVersion") != SCHEMA_VERSION:
        errors.append(f"schemaVersion must be {SCHEMA_VERSION}")
    graph_id = graph.get("id")
    if not isinstance(graph_id, str) or not ID_PATTERN.fullmatch(graph_id):
        errors.append(f"id is invalid: {graph_id!r}")
    if graph.get("units") not in {"m", "cm", "mm"}:
        errors.append("units must be one of ['cm', 'm', 'mm']")
    if graph.get("coordinateSystem") not in {"Z_UP", "Y_UP"}:
        errors.append("coordinateSystem must be one of ['Y_UP', 'Z_UP']")

    modules = graph.get("modules")
    module_ids = _ids(modules, "modules", errors)
    module_set = set(module_ids)
    root = graph.get("rootModule")
    if root not in module_set:
        errors.append(f"rootModule does not exist: {root!r}")
    edges = {module_id: set() for module_id in module_ids}

    for module in modules if isinstance(modules, list) else []:
        if not isinstance(module, dict) or module.get("id") not in module_set:
            continue
        module_id = module["id"]
        if module.get("status") not in MODULE_STATUSES:
            errors.append(f"module {module_id}: invalid status {module.get('status')!r}")
        if not isinstance(module.get("stage"), int) or module["stage"] < 0:
            errors.append(f"module {module_id}: stage must be a non-negative integer")
        parent = module.get("parent")
        if module_id == root and parent is not None:
            errors.append(f"root module {module_id} must have parent null")
        elif module_id != root and parent is None:
            errors.append(f"module {module_id}: only rootModule may have parent null")
        elif parent is not None:
            if parent not in module_set:
                errors.append(f"module {module_id}: missing parent {parent!r}")
            else:
                edges[module_id].add(parent)

        dependencies = module.get("dependsOn", [])
        if not isinstance(dependencies, list) or not all(isinstance(item, str) for item in dependencies):
            errors.append(f"module {module_id}: dependsOn must be an array of ids")
            dependencies = []
        for dependency in dependencies:
            if dependency not in module_set:
                errors.append(f"module {module_id}: missing dependency {dependency!r}")
            elif dependency == module_id:
                errors.append(f"module {module_id}: cannot depend on itself")
            else:
                edges[module_id].add(dependency)

        attachments = module.get("attachments", [])
        if not isinstance(attachments, list):
            errors.append(f"module {module_id}: attachments must be an array")
            attachments = []
        for index, attachment in enumerate(attachments):
            if not isinstance(attachment, dict):
                errors.append(f"module {module_id}: attachment {index} must be an object")
                continue
            if attachment.get("to") not in module_set:
                errors.append(
                    f"module {module_id}: attachment {index} target is missing: "
                    f"{attachment.get('to')!r}"
                )
            if attachment.get("mode") not in ATTACHMENT_MODES:
                errors.append(f"module {module_id}: attachment {index} has invalid mode")
            interface = attachment.get("interface")
            if not isinstance(interface, str) or not interface.strip():
                errors.append(f"module {module_id}: attachment {index} needs an interface")
        if not isinstance(module.get("acceptance"), dict):
            errors.append(f"module {module_id}: acceptance must be an object")

    errors.extend(_cycle_errors(edges))
    checkpoints = graph.get("checkpoints")
    checkpoint_ids = _ids(checkpoints, "checkpoints", errors)
    checkpoint_set = set(checkpoint_ids)
    for checkpoint in checkpoints if isinstance(checkpoints, list) else []:
        if not isinstance(checkpoint, dict) or checkpoint.get("id") not in checkpoint_set:
            continue
        checkpoint_id = checkpoint["id"]
        if checkpoint.get("status") not in CHECKPOINT_STATUSES:
            errors.append(f"checkpoint {checkpoint_id}: invalid status")
        after = checkpoint.get("after", [])
        if not isinstance(after, list) or not after:
            errors.append(f"checkpoint {checkpoint_id}: after must contain module ids")
            after = []
        for module_id in after:
            if module_id not in module_set:
                errors.append(f"checkpoint {checkpoint_id}: missing module {module_id!r}")
        views = checkpoint.get("requiredViews", [])
        if (
            not isinstance(views, list)
            or not views
            or not all(isinstance(item, str) and item for item in views)
        ):
            errors.append(f"checkpoint {checkpoint_id}: requiredViews must contain view names")
    return list(dict.fromkeys(errors))


def require_valid(graph: dict[str, Any]) -> None:
    errors = validation_errors(graph)
    if errors:
        raise FormGraphError("; ".join(errors))


def modules_by_id(graph: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {module["id"]: module for module in graph["modules"]}


def ready_ids(graph: dict[str, Any]) -> list[str]:
    require_valid(graph)
    modules = modules_by_id(graph)
    ready = []
    for module in graph["modules"]:
        if module["status"] not in {"planned", "rejected"}:
            continue
        if all(modules[item]["status"] in {"built", "validated"} for item in module.get("dependsOn", [])):
            ready.append(module)
    return [item["id"] for item in sorted(ready, key=lambda item: (item["stage"], item["id"]))]


def transition_module(
    graph: dict[str, Any],
    module_id: str,
    status: str,
    *,
    note: str | None = None,
    artifacts: list[str] | None = None,
) -> dict[str, Any]:
    require_valid(graph)
    modules = modules_by_id(graph)
    if module_id not in modules:
        raise FormGraphError(f"unknown module: {module_id}")
    module = modules[module_id]
    previous = module["status"]
    if status not in TRANSITIONS.get(previous, set()):
        raise FormGraphError(f"invalid transition for {module_id}: {previous} -> {status}")
    if status == "building" and module_id not in ready_ids(graph):
        raise FormGraphError(f"module is not dependency-ready: {module_id}")
    if status == "rejected" and not note:
        raise FormGraphError("rejected status requires a note")
    module["status"] = status
    if note:
        module.setdefault("notes", []).append(note)
    for artifact in artifacts or []:
        if artifact not in module.setdefault("artifacts", []):
            module["artifacts"].append(artifact)
    return module


def record_checkpoint(
    graph: dict[str, Any],
    checkpoint_id: str,
    status: str,
    renders: dict[str, str],
    *,
    note: str | None = None,
) -> dict[str, Any]:
    require_valid(graph)
    checkpoints = {item["id"]: item for item in graph["checkpoints"]}
    if checkpoint_id not in checkpoints:
        raise FormGraphError(f"unknown checkpoint: {checkpoint_id}")
    if status not in {"pass", "fail"}:
        raise FormGraphError("checkpoint status must be pass or fail")
    checkpoint = checkpoints[checkpoint_id]
    modules = modules_by_id(graph)
    if status == "pass":
        incomplete = [item for item in checkpoint["after"] if modules[item]["status"] != "validated"]
        if incomplete:
            raise FormGraphError("checkpoint modules are not validated: " + ", ".join(incomplete))
        missing = [item for item in checkpoint["requiredViews"] if not renders.get(item)]
        if missing:
            raise FormGraphError("checkpoint renders are missing: " + ", ".join(missing))
    checkpoint["status"] = status
    checkpoint["renders"] = dict(sorted(renders.items()))
    if note:
        checkpoint.setdefault("notes", []).append(note)
    return checkpoint
