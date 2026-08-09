# SPDX-FileCopyrightText: 2026 Digitable
# SPDX-License-Identifier: MIT
"""Build and validate two FormGraph modules inside Blender."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assembly.blender_runtime import (
    assembly_status,
    begin_module,
    complete_module,
    print_json,
    validate_module,
)
from assembly.manifest import save_graph

OUTPUT = Path(os.environ.get("BLENDERMCP_OUTPUT", ROOT / "output" / "formgraph-smoke")).resolve()
OUTPUT.mkdir(parents=True, exist_ok=True)
MANIFEST = OUTPUT / "form-graph.json"


def fixture() -> dict:
    return {
        "schemaVersion": 1,
        "id": "formgraph-smoke",
        "units": "m",
        "coordinateSystem": "Z_UP",
        "rootModule": "asset",
        "modules": [
            {
                "id": "asset", "kind": "assembly", "parent": None, "stage": 0,
                "generator": "composition", "dependsOn": [], "attachments": [],
                "acceptance": {"required": ["named-hierarchy"]}, "status": "planned",
                "notes": [], "artifacts": [],
            },
            {
                "id": "head", "kind": "mesh", "parent": "asset", "stage": 1,
                "generator": "uv-sphere", "dependsOn": ["asset"],
                "attachments": [{"to": "asset", "interface": "socket:neck", "mode": "socket"}],
                "acceptance": {"required": ["nonempty", "applied-scale"]}, "status": "planned",
                "notes": [], "artifacts": [],
            },
        ],
        "checkpoints": [{
            "id": "identity", "after": ["head"], "requiredViews": ["front"],
            "status": "pending", "renders": {}, "notes": [],
        }],
        "metadata": {"purpose": "Blender integration smoke test"},
    }


def main() -> None:
    save_graph(MANIFEST, fixture())

    asset_ctx = begin_module(MANIFEST, "asset")
    asset = bpy.data.objects.new("FG_asset_root", None)
    bpy.context.scene.collection.objects.link(asset)
    print_json(complete_module(asset_ctx, [asset]))
    print_json(validate_module(MANIFEST, "asset"))

    head_ctx = begin_module(MANIFEST, "head")
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=0.5, location=(0, 0, 1.5))
    head = bpy.context.object
    head.name = "FG_head"
    print_json(complete_module(head_ctx, [head]))
    print_json(validate_module(MANIFEST, "head"))
    print_json(assembly_status(MANIFEST))

    blend_path = OUTPUT / "formgraph-smoke.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    report = {
        "ok": True,
        "blend": str(blend_path),
        "manifest": str(MANIFEST),
        "objectTags": {
            obj.name: obj.get("assembly.module_id")
            for obj in bpy.data.objects
            if obj.get("assembly.module_id")
        },
    }
    (OUTPUT / "smoke-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print_json(report)


main()
