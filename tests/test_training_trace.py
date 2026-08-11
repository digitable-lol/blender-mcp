# SPDX-FileCopyrightText: 2026 Digitable
# SPDX-License-Identifier: MIT
"""Behavior tests for accepted/rejected Blender training traces."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from assembly.training_trace import (
    TrainingTraceError,
    append_event,
    finalize_trace,
    load_trace,
    new_trace,
    save_trace,
    trace_validation_errors,
)


class TrainingTraceTests(unittest.TestCase):
    def test_records_and_round_trips_an_accepted_trace(self):
        trace = new_trace("forge-v2-001", "forge-v2", "Build a Forge guardian")
        append_event(
            trace,
            "decomposition",
            "compile-formgraph",
            module_id="forge",
            metrics={"modules": 49},
        )
        append_event(
            trace,
            "visual-qa",
            "inspect-turntable",
            module_id="staff-crown",
            verdict="accepted",
            artifacts=["renders/forge-turntable.webp"],
        )
        finalize_trace(trace, "accepted", metrics={"triangles": 228127})
        self.assertEqual(trace_validation_errors(trace, final=True), [])
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "trace.json"
            save_trace(path, trace, final=True)
            self.assertEqual(load_trace(path), trace)

    def test_rejected_event_needs_machine_readable_defect_codes(self):
        trace = new_trace("forge-v2-002", "forge-v2", "Build a Forge guardian")
        event = append_event(
            trace,
            "visual-qa",
            "inspect-silhouette",
            module_id="legs",
            verdict="rejected",
            defect_codes=["deformation.knee-collapse"],
        )
        self.assertEqual(event["defectCodes"], ["deformation.knee-collapse"])

    def test_final_trace_cannot_remain_pending(self):
        trace = new_trace("forge-v2-003", "forge-v2", "Build a Forge guardian")
        with self.assertRaises(TrainingTraceError):
            save_trace("unused.json", trace, final=True)


if __name__ == "__main__":
    unittest.main()
