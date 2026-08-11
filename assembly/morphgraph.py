# SPDX-FileCopyrightText: 2026 Digitable
# SPDX-License-Identifier: MIT
"""Pure-Python MorphGraph and hybrid descriptor contracts."""

from __future__ import annotations

from collections import Counter, deque
from typing import Any

from .manifest import ID_PATTERN

MORPH_SCHEMA_VERSION = 1
HYBRID_SCHEMA_VERSION = 1
TRANSITION_OPERATORS = {
    "cage-deformation",
    "evidence-seal-collapse",
    "geometry-nodes-field",
    "matched-topology-shape-key",
    "module-socket-recompose",
}
TRANSITION_STATUSES = {"draft", "approved", "disabled"}


class MorphGraphError(ValueError):
    """Raised when a MorphGraph or hybrid descriptor is invalid."""


def _valid_id(value: Any) -> bool:
    return isinstance(value, str) and bool(ID_PATTERN.fullmatch(value))


def morph_validation_errors(graph: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if graph.get("schemaVersion") != MORPH_SCHEMA_VERSION:
        errors.append(f"schemaVersion must be {MORPH_SCHEMA_VERSION}")
    if not _valid_id(graph.get("id")):
        errors.append(f"id is invalid: {graph.get('id')!r}")

    forms = graph.get("forms")
    if not isinstance(forms, list) or len(forms) < 2:
        errors.append("forms must contain at least two form records")
        forms = []
    form_ids = [item.get("id") for item in forms if isinstance(item, dict)]
    duplicates = sorted(item for item, count in Counter(form_ids).items() if count > 1)
    if duplicates:
        errors.append("duplicate form ids: " + ", ".join(str(item) for item in duplicates))
    form_set = {item for item in form_ids if _valid_id(item)}
    form_map = {
        item["id"]: item
        for item in forms
        if isinstance(item, dict) and _valid_id(item.get("id"))
    }
    for index, form in enumerate(forms):
        if not isinstance(form, dict):
            errors.append(f"forms[{index}] must be an object")
            continue
        form_id = form.get("id")
        if not _valid_id(form_id):
            errors.append(f"forms[{index}].id is invalid: {form_id!r}")
        if not _valid_id(form.get("rigProfile")):
            errors.append(f"form {form_id}: rigProfile is invalid")
        sockets = form.get("sockets")
        if not isinstance(sockets, list) or not all(_valid_id(item) for item in sockets):
            errors.append(f"form {form_id}: sockets must contain ids")
        modules = form.get("modules")
        if not isinstance(modules, list) or not all(_valid_id(item) for item in modules):
            errors.append(f"form {form_id}: modules must contain ids")

    transitions = graph.get("transitions")
    if not isinstance(transitions, list):
        errors.append("transitions must be an array")
        transitions = []
    transition_ids = [item.get("id") for item in transitions if isinstance(item, dict)]
    duplicates = sorted(item for item, count in Counter(transition_ids).items() if count > 1)
    if duplicates:
        errors.append("duplicate transition ids: " + ", ".join(str(item) for item in duplicates))
    for index, transition in enumerate(transitions):
        if not isinstance(transition, dict):
            errors.append(f"transitions[{index}] must be an object")
            continue
        transition_id = transition.get("id")
        source = transition.get("from")
        target = transition.get("to")
        if not _valid_id(transition_id):
            errors.append(f"transitions[{index}].id is invalid: {transition_id!r}")
        if source not in form_set:
            errors.append(f"transition {transition_id}: missing source form {source!r}")
        if target not in form_set:
            errors.append(f"transition {transition_id}: missing target form {target!r}")
        if source == target:
            errors.append(f"transition {transition_id}: source and target must differ")
        if transition.get("operator") not in TRANSITION_OPERATORS:
            errors.append(f"transition {transition_id}: invalid operator")
        status = transition.get("status")
        if status not in TRANSITION_STATUSES:
            errors.append(f"transition {transition_id}: invalid status")
        sockets = transition.get("requiredSockets")
        if not isinstance(sockets, list) or not all(_valid_id(item) for item in sockets):
            errors.append(f"transition {transition_id}: requiredSockets must contain ids")
            sockets = []
        for form_id in (source, target):
            form = form_map.get(form_id)
            if form is not None:
                missing_sockets = sorted(set(sockets) - set(form.get("sockets", [])))
                if missing_sockets:
                    errors.append(
                        f"transition {transition_id}: form {form_id} misses sockets "
                        + ", ".join(missing_sockets)
                    )
        correspondence = transition.get("correspondence")
        if not isinstance(correspondence, dict):
            errors.append(f"transition {transition_id}: correspondence must be an object")
        elif status == "approved" and not correspondence:
            errors.append(f"transition {transition_id}: approved transition needs correspondence")
        elif not all(_valid_id(key) and _valid_id(value) for key, value in correspondence.items()):
            errors.append(f"transition {transition_id}: correspondence must map module ids")
        else:
            source_modules = set(form_map.get(source, {}).get("modules", []))
            target_modules = set(form_map.get(target, {}).get("modules", []))
            missing_source = sorted(set(correspondence) - source_modules)
            missing_target = sorted(set(correspondence.values()) - target_modules)
            if missing_source:
                errors.append(
                    f"transition {transition_id}: source modules are missing: "
                    + ", ".join(missing_source)
                )
            if missing_target:
                errors.append(
                    f"transition {transition_id}: target modules are missing: "
                    + ", ".join(missing_target)
                )
    return list(dict.fromkeys(errors))


def require_valid_morph_graph(graph: dict[str, Any]) -> None:
    errors = morph_validation_errors(graph)
    if errors:
        raise MorphGraphError("; ".join(errors))


def approved_transition_path(graph: dict[str, Any], source: str, target: str) -> list[str]:
    """Return approved transition ids forming the shortest directed path."""

    require_valid_morph_graph(graph)
    form_ids = {item["id"] for item in graph["forms"]}
    if source not in form_ids or target not in form_ids:
        raise MorphGraphError("source and target must name known forms")
    if source == target:
        return []
    edges: dict[str, list[dict[str, Any]]] = {item: [] for item in form_ids}
    for transition in graph["transitions"]:
        if transition["status"] == "approved":
            edges[transition["from"]].append(transition)
    queue = deque([(source, [])])
    visited = {source}
    while queue:
        current, path = queue.popleft()
        for transition in sorted(edges[current], key=lambda item: item["id"]):
            next_form = transition["to"]
            next_path = path + [transition["id"]]
            if next_form == target:
                return next_path
            if next_form not in visited:
                visited.add(next_form)
                queue.append((next_form, next_path))
    raise MorphGraphError(f"no approved transition path: {source} -> {target}")


def hybrid_validation_errors(
    descriptor: dict[str, Any], *, allowed_forms: set[str] | None = None
) -> list[str]:
    errors: list[str] = []
    if descriptor.get("schemaVersion") != HYBRID_SCHEMA_VERSION:
        errors.append(f"schemaVersion must be {HYBRID_SCHEMA_VERSION}")
    if not _valid_id(descriptor.get("id")):
        errors.append(f"id is invalid: {descriptor.get('id')!r}")
    if not _valid_id(descriptor.get("rigProfile")):
        errors.append("rigProfile is invalid")
    components = descriptor.get("components")
    if not isinstance(components, list) or len(components) < 2:
        errors.append("components must contain at least two weighted forms")
        components = []
    forms: list[str] = []
    total = 0.0
    for index, component in enumerate(components):
        if not isinstance(component, dict):
            errors.append(f"components[{index}] must be an object")
            continue
        form = component.get("form")
        weight = component.get("weight")
        if not _valid_id(form):
            errors.append(f"components[{index}].form is invalid")
        else:
            forms.append(form)
            if allowed_forms is not None and form not in allowed_forms:
                errors.append(f"components[{index}]: unknown form {form!r}")
        if not isinstance(weight, (int, float)) or isinstance(weight, bool) or weight <= 0:
            errors.append(f"components[{index}].weight must be positive")
        else:
            total += float(weight)
    duplicates = sorted(item for item, count in Counter(forms).items() if count > 1)
    if duplicates:
        errors.append("duplicate hybrid forms: " + ", ".join(duplicates))
    if components and abs(total - 1.0) > 1e-6:
        errors.append(f"component weights must sum to 1.0, got {total:.6f}")
    sockets = descriptor.get("activeSockets")
    if not isinstance(sockets, list) or not all(_valid_id(item) for item in sockets):
        errors.append("activeSockets must contain ids")
    policies = descriptor.get("modulePolicy")
    if not isinstance(policies, dict) or not policies:
        errors.append("modulePolicy must be a nonempty object")
    elif not all(_valid_id(key) and isinstance(value, str) and value for key, value in policies.items()):
        errors.append("modulePolicy must map module ids to policies")
    return list(dict.fromkeys(errors))


def resolve_hybrid_descriptor(
    descriptor: dict[str, Any], *, allowed_forms: set[str] | None = None
) -> dict[str, Any]:
    errors = hybrid_validation_errors(descriptor, allowed_forms=allowed_forms)
    if errors:
        raise MorphGraphError("; ".join(errors))
    components = sorted(
        descriptor["components"], key=lambda item: (-float(item["weight"]), item["form"])
    )
    return {
        "id": descriptor["id"],
        "rigProfile": descriptor["rigProfile"],
        "dominantForm": components[0]["form"],
        "components": components,
        "activeSockets": sorted(set(descriptor["activeSockets"])),
        "modulePolicy": dict(sorted(descriptor["modulePolicy"].items())),
    }
