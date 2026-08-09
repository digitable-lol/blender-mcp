# SPDX-FileCopyrightText: 2026 Digitable
# SPDX-License-Identifier: MIT
"""Tests for the FormGraph protocol used by the Blender runtime."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from assembly.manifest import (
    FormGraphError,
    load_graph,
    ready_ids,
    record_checkpoint,
    save_graph,
    transition_module,
    validation_errors,
)


def graph_fixture() -> dict:
    return {
        "schemaVersion": 1,
        "id": "test-asset",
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
                "generator": "panels", "dependsOn": ["asset"],
                "attachments": [{"to": "asset", "interface": "socket:neck", "mode": "socket"}],
                "acceptance": {"required": ["nonempty"]}, "status": "planned",
                "notes": [], "artifacts": [],
            },
        ],
        "checkpoints": [{
            "id": "identity", "after": ["head"], "requiredViews": ["front"],
            "status": "pending", "renders": {}, "notes": [],
        }],
        "metadata": {},
    }


class ManifestTests(unittest.TestCase):
    def test_valid_fixture_and_dependency_order(self):
        graph = graph_fixture()
        self.assertEqual(validation_errors(graph), [])
        self.assertEqual(ready_ids(graph), ["asset"])
        transition_module(graph, "asset", "building")
        transition_module(graph, "asset", "built")
        self.assertEqual(ready_ids(graph), ["head"])

    def test_rejects_cycles(self):
        graph = graph_fixture()
        graph["modules"][0]["dependsOn"] = ["head"]
        self.assertTrue(any("cycle" in error for error in validation_errors(graph)))

    def test_checkpoint_requires_validated_modules_and_views(self):
        graph = graph_fixture()
        with self.assertRaises(FormGraphError):
            record_checkpoint(graph, "identity", "pass", {"front": "/tmp/front.png"})
        transition_module(graph, "asset", "building")
        transition_module(graph, "asset", "built")
        transition_module(graph, "asset", "validated")
        transition_module(graph, "head", "building")
        transition_module(graph, "head", "built")
        transition_module(graph, "head", "validated")
        with self.assertRaises(FormGraphError):
            record_checkpoint(graph, "identity", "pass", {})
        record_checkpoint(graph, "identity", "pass", {"front": "/tmp/front.png"})
        self.assertEqual(graph["checkpoints"][0]["status"], "pass")

    def test_atomic_round_trip(self):
        graph = graph_fixture()
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "nested" / "form-graph.json"
            save_graph(path, graph)
            self.assertEqual(load_graph(path), graph)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["id"], "test-asset")


if __name__ == "__main__":
    unittest.main()
