# SPDX-FileCopyrightText: 2026 Digitable
# SPDX-License-Identifier: MIT
"""Behavior tests for MorphGraph paths and hybrid descriptors."""

from __future__ import annotations

import unittest

from assembly.morphgraph import (
    MorphGraphError,
    approved_transition_path,
    hybrid_validation_errors,
    morph_validation_errors,
    resolve_hybrid_descriptor,
)


def morph_fixture() -> dict:
    forms = []
    for form in ("forge", "sentinel", "archivist"):
        forms.append({
            "id": form,
            "rigProfile": "canonical-rig-v2",
            "sockets": ["head", "evidence-seal", "tool-grip"],
            "modules": ["body", "mantle", "quantum-gaze"],
        })
    return {
        "schemaVersion": 1,
        "id": "digitmorf-v2",
        "forms": forms,
        "transitions": [
            {
                "id": "forge-to-sentinel", "from": "forge", "to": "sentinel",
                "operator": "module-socket-recompose", "status": "approved",
                "requiredSockets": ["head", "evidence-seal"],
                "correspondence": {"body": "body", "mantle": "mantle"},
            },
            {
                "id": "sentinel-to-archivist", "from": "sentinel", "to": "archivist",
                "operator": "evidence-seal-collapse", "status": "approved",
                "requiredSockets": ["evidence-seal"],
                "correspondence": {"body": "body"},
            },
        ],
    }


class MorphGraphTests(unittest.TestCase):
    def test_finds_shortest_approved_path(self):
        graph = morph_fixture()
        self.assertEqual(morph_validation_errors(graph), [])
        self.assertEqual(
            approved_transition_path(graph, "forge", "archivist"),
            ["forge-to-sentinel", "sentinel-to-archivist"],
        )

    def test_disabled_edge_is_not_routable(self):
        graph = morph_fixture()
        graph["transitions"][1]["status"] = "disabled"
        with self.assertRaises(MorphGraphError):
            approved_transition_path(graph, "forge", "archivist")

    def test_resolves_weighted_hybrid_deterministically(self):
        descriptor = {
            "schemaVersion": 1,
            "id": "forge-sentinel-65-35",
            "rigProfile": "canonical-rig-v2",
            "components": [
                {"form": "sentinel", "weight": 0.35},
                {"form": "forge", "weight": 0.65},
            ],
            "activeSockets": ["tool-grip", "head", "head"],
            "modulePolicy": {"body": "weighted-field"},
        }
        resolved = resolve_hybrid_descriptor(descriptor, allowed_forms={"forge", "sentinel"})
        self.assertEqual(resolved["dominantForm"], "forge")
        self.assertEqual(resolved["activeSockets"], ["head", "tool-grip"])

    def test_rejects_unbalanced_hybrid(self):
        descriptor = {
            "schemaVersion": 1,
            "id": "bad-hybrid",
            "rigProfile": "canonical-rig-v2",
            "components": [
                {"form": "forge", "weight": 0.8},
                {"form": "sentinel", "weight": 0.3},
            ],
            "activeSockets": [],
            "modulePolicy": {"body": "weighted-field"},
        }
        self.assertTrue(any("sum" in error for error in hybrid_validation_errors(descriptor)))

    def test_transition_requires_real_modules_and_common_sockets(self):
        graph = morph_fixture()
        graph["transitions"][0]["requiredSockets"].append("wing-l")
        graph["transitions"][0]["correspondence"]["invented"] = "missing"
        errors = morph_validation_errors(graph)
        self.assertTrue(any("misses sockets" in error for error in errors))
        self.assertTrue(any("source modules are missing" in error for error in errors))
        self.assertTrue(any("target modules are missing" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
