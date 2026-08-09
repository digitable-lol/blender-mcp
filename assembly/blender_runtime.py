# SPDX-FileCopyrightText: 2026 Digitable
# SPDX-License-Identifier: MIT
"""Blender-side runtime for progressive FormGraph assembly."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

try:
    import bpy
except ModuleNotFoundError:  # Enables manifest tests outside Blender.
    bpy = None

from .manifest import (
    FormGraphError,
    load_graph,
    modules_by_id,
    ready_ids,
    record_checkpoint,
    save_graph,
    transition_module,
)


@dataclass(frozen=True)
class ModuleContext:
    """The manifest and Blender collection claimed by one build transaction."""

    manifest_path: Path
    graph_id: str
    module_id: str
    collection_name: str
    starting_object_names: tuple[str, ...]


def _require_bpy() -> None:
    if bpy is None:
        raise RuntimeError("assembly.blender_runtime must run inside Blender")


def _collection_names(module_id: str, graph_id: str) -> tuple[str, str]:
    return f"ASM::{graph_id}", f"MOD::{module_id}"


def _module_collection(graph_id: str, module_id: str):
    _require_bpy()
    root_name, module_name = _collection_names(module_id, graph_id)
    root = bpy.data.collections.get(root_name)
    if root is None:
        root = bpy.data.collections.new(root_name)
        bpy.context.scene.collection.children.link(root)
    collection = bpy.data.collections.get(module_name)
    if collection is None:
        collection = bpy.data.collections.new(module_name)
    if collection.name not in {item.name for item in root.children}:
        root.children.link(collection)
    collection["assembly.graph_id"] = graph_id
    collection["assembly.module_id"] = module_id
    return collection


def _objects_for_module(module_id: str) -> list[Any]:
    _require_bpy()
    return [
        obj for obj in bpy.data.objects
        if obj.get("assembly.module_id") == module_id
    ]


def _remove_module_objects(module_id: str) -> None:
    for obj in _objects_for_module(module_id):
        bpy.data.objects.remove(obj, do_unlink=True)


def begin_module(
    manifest_path: str | Path,
    module_id: str,
    *,
    rebuild: bool = False,
) -> ModuleContext:
    """Claim one dependency-ready module without touching unrelated geometry."""

    _require_bpy()
    path = Path(manifest_path).expanduser().resolve()
    graph = load_graph(path)
    modules = modules_by_id(graph)
    if module_id not in modules:
        raise FormGraphError(f"unknown module: {module_id}")
    module = modules[module_id]
    if rebuild:
        if module["status"] == "validated":
            transition_module(graph, module_id, "rejected", note="explicit rebuild requested")
        if module["status"] in {"built", "rejected"}:
            transition_module(graph, module_id, "building")
        elif module["status"] == "planned":
            transition_module(graph, module_id, "building")
        _remove_module_objects(module_id)
    elif module["status"] in {"planned", "rejected", "built"}:
        transition_module(graph, module_id, "building")
    elif module["status"] == "validated":
        raise FormGraphError(f"module is already validated: {module_id}; pass rebuild=True")

    if module["status"] != "building":
        raise FormGraphError(f"module is not buildable: {module_id} ({module['status']})")
    collection = _module_collection(graph["id"], module_id)
    bpy.context.scene["assembly.manifest"] = str(path)
    bpy.context.scene["assembly.graph_id"] = graph["id"]
    save_graph(path, graph)
    return ModuleContext(
        manifest_path=path,
        graph_id=graph["id"],
        module_id=module_id,
        collection_name=collection.name,
        starting_object_names=tuple(sorted(obj.name for obj in bpy.data.objects)),
    )


def register_object(
    obj: Any,
    module_id: str,
    *,
    graph_id: str | None = None,
    kind: str | None = None,
    attachment: str | None = None,
) -> Any:
    """Tag an object and place it in the module's isolated collection."""

    _require_bpy()
    if obj is None or not hasattr(obj, "name"):
        raise FormGraphError("register_object requires a Blender object")
    graph_id = graph_id or bpy.context.scene.get("assembly.graph_id")
    if not graph_id:
        raise FormGraphError("graph_id is unknown; call begin_module first")
    collection = _module_collection(str(graph_id), module_id)
    if obj.name not in collection.objects:
        collection.objects.link(obj)
    for owner in list(obj.users_collection):
        if owner != collection and owner.name.startswith("MOD::"):
            owner.objects.unlink(obj)
    obj["assembly.graph_id"] = str(graph_id)
    obj["assembly.module_id"] = module_id
    if kind:
        obj["assembly.kind"] = kind
    if attachment:
        obj["assembly.attachment"] = attachment
    return obj


def _finite(values: Iterable[float]) -> bool:
    return all(math.isfinite(float(value)) for value in values)


def _geometry_metrics(objects: list[Any]) -> dict[str, int]:
    vertices = polygons = triangles = 0
    meshes = 0
    for obj in objects:
        if obj.type != "MESH" or obj.data is None:
            continue
        meshes += 1
        vertices += len(obj.data.vertices)
        polygons += len(obj.data.polygons)
        triangles += sum(max(0, len(poly.vertices) - 2) for poly in obj.data.polygons)
    return {
        "objects": len(objects),
        "meshes": meshes,
        "vertices": vertices,
        "polygons": polygons,
        "triangles": triangles,
    }


def complete_module(ctx: ModuleContext, objects: Iterable[Any]) -> dict[str, Any]:
    """Commit a module build and record named Blender artifacts plus metrics."""

    _require_bpy()
    unique = {obj.name: obj for obj in objects if obj is not None}
    if not unique:
        raise FormGraphError(f"module produced no objects: {ctx.module_id}")
    for obj in unique.values():
        register_object(obj, ctx.module_id, graph_id=ctx.graph_id)
    graph = load_graph(ctx.manifest_path)
    artifacts = sorted(unique)
    metrics = _geometry_metrics(list(unique.values()))
    module = transition_module(
        graph,
        ctx.module_id,
        "built",
        note="Blender build completed: " + json.dumps(metrics, sort_keys=True),
        artifacts=artifacts,
    )
    module["metrics"] = metrics
    save_graph(ctx.manifest_path, graph)
    return {
        "ok": True,
        "graph": ctx.graph_id,
        "module": ctx.module_id,
        "status": "built",
        "artifacts": artifacts,
        "metrics": metrics,
    }


def validate_module(manifest_path: str | Path, module_id: str) -> dict[str, Any]:
    """Run structural Blender checks and advance a built module to validated."""

    _require_bpy()
    path = Path(manifest_path).expanduser().resolve()
    graph = load_graph(path)
    modules = modules_by_id(graph)
    if module_id not in modules:
        raise FormGraphError(f"unknown module: {module_id}")
    module = modules[module_id]
    if module["status"] == "validated":
        return {"ok": True, "module": module_id, "status": "validated", "errors": [], "warnings": []}
    if module["status"] != "built":
        raise FormGraphError(f"module must be built before validation: {module_id}")

    objects = _objects_for_module(module_id)
    errors: list[str] = []
    warnings: list[str] = []
    if not objects:
        errors.append("no tagged Blender objects")
    for obj in objects:
        if not _finite((*obj.location, *obj.rotation_euler, *obj.scale, *obj.dimensions)):
            errors.append(f"{obj.name}: non-finite transform or dimensions")
        if any(abs(float(dimension)) < 1e-7 for dimension in obj.dimensions):
            warnings.append(f"{obj.name}: one or more dimensions are near zero")
        if "applied-scale" in module.get("acceptance", {}).get("required", []):
            if any(abs(float(value) - 1.0) > 1e-4 for value in obj.scale):
                errors.append(f"{obj.name}: scale is not applied")
        if obj.type == "MESH" and (obj.data is None or not obj.data.vertices or not obj.data.polygons):
            errors.append(f"{obj.name}: empty mesh")

    if errors:
        transition_module(graph, module_id, "rejected", note="; ".join(errors))
        status = "rejected"
    else:
        transition_module(graph, module_id, "validated")
        status = "validated"
    save_graph(path, graph)
    return {
        "ok": not errors,
        "module": module_id,
        "status": status,
        "errors": errors,
        "warnings": warnings,
        "metrics": _geometry_metrics(objects),
    }


def assembly_status(manifest_path: str | Path | None = None) -> dict[str, Any]:
    """Return compact manifest progress and actual tagged object counts."""

    _require_bpy()
    selected = manifest_path or bpy.context.scene.get("assembly.manifest")
    if not selected:
        raise FormGraphError("manifest path is required")
    graph = load_graph(selected)
    status_counts: dict[str, int] = {}
    modules: list[dict[str, Any]] = []
    for module in graph["modules"]:
        status_counts[module["status"]] = status_counts.get(module["status"], 0) + 1
        modules.append(
            {
                "id": module["id"],
                "status": module["status"],
                "objects": len(_objects_for_module(module["id"])),
            }
        )
    return {
        "graph": graph["id"],
        "manifest": str(Path(selected).expanduser().resolve()),
        "statusCounts": status_counts,
        "ready": ready_ids(graph),
        "modules": modules,
    }


def create_checkpoint(
    manifest_path: str | Path,
    checkpoint_id: str,
    renders: dict[str, str],
    *,
    status: str = "pass",
    note: str | None = None,
) -> dict[str, Any]:
    """Record render evidence after manifest and local file checks pass."""

    path = Path(manifest_path).expanduser().resolve()
    graph = load_graph(path)
    if status == "pass":
        missing_files = [name for name, render in renders.items() if not Path(render).expanduser().exists()]
        if missing_files:
            raise FormGraphError("checkpoint render files are missing: " + ", ".join(missing_files))
    checkpoint = record_checkpoint(graph, checkpoint_id, status, renders, note=note)
    save_graph(path, graph)
    return {"ok": status == "pass", "checkpoint": checkpoint_id, "status": checkpoint["status"]}


def print_json(value: Any) -> None:
    """Print a compact result that execute_blender_code can return to Digit."""

    print(json.dumps(value, ensure_ascii=False, sort_keys=True))
