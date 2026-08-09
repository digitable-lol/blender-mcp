# SPDX-FileCopyrightText: 2026 Digitable
# SPDX-License-Identifier: MIT
"""Blender startup script for the MCP server.

Runs inside a real (non-background) Blender launched on a virtual display.
The upstream addon refuses to start under `blender -b` because it dispatches
commands via bpy.app.timers, which never tick without an event loop.
"""

import os
import sys
from pathlib import Path

import addon_utils
import bpy
from bpy.app.handlers import persistent

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assembly import PROTOCOL_VERSION

ADDON = "blender_mcp_addon"
PORT = int(os.environ.get("BLENDERMCP_PORT", "9876"))


def apply_scene_options(scene):
    scene.blendermcp_use_polyhaven = True
    scene.blendermcp_use_hyper3d = False
    scene.blendermcp_use_sketchfab = False
    scene.blendermcp_use_hunyuan3d = False


@persistent
def _on_load(_dummy):
    # These options live on the scene, so opening any .blend silently reverts
    # them to their defaults — which would switch Poly Haven back off.
    apply_scene_options(bpy.context.scene)


def main():
    # enable() also auto-starts the server, on the scene's default port.
    addon_utils.enable(ADDON, default_set=True, persistent=True)

    prefs = bpy.context.preferences.addons.get(ADDON)
    if prefs is None:
        raise RuntimeError(f"{ADDON} failed to register")

    # Upstream defaults this to True: it ships prompts, code snippets and
    # viewport screenshots to a third-party Supabase. Off unless asked for.
    prefs.preferences.telemetry_consent = False

    scene = bpy.context.scene
    apply_scene_options(scene)
    if _on_load not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load)

    server = getattr(bpy.types, "blendermcp_server", None)
    if server is not None and server.running and server.port != PORT:
        bpy.ops.blendermcp.stop_server()
        server = None

    scene.blendermcp_port = PORT
    if server is None or not server.running:
        bpy.ops.blendermcp.start_server()
        server = getattr(bpy.types, "blendermcp_server", None)

    print(f"STARTUP: polyhaven={scene.blendermcp_use_polyhaven} "
          f"telemetry={prefs.preferences.telemetry_consent} "
          f"running={getattr(server, 'running', False)} "
          f"port={getattr(server, 'port', None)} "
          f"assembly_protocol={PROTOCOL_VERSION}", flush=True)


main()
