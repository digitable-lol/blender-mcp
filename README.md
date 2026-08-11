# blender-mcp (headless)

Run [blender-mcp](https://github.com/ahujasid/blender-mcp) on a machine with no
display and no GPU, so an AI agent can model, render and export 3D assets over
MCP.

This is the setup Digitable used to author the robots and arena geometry for
**Corners Arena**. Everything here exists because the obvious way did not work:
the upstream addon will not run headless, and the one workaround that does
silently returns black screenshots. Both fixes are documented below.

Course (RU): **[3D-ассеты через агента](https://courses.digitable.life/post/3d-pipeline/00-overview/)** ·
Skill for [Digit](https://github.com/digitable-lol/digit): `creative/blender-mcp`

## Requirements

- **Blender 4.5 LTS or newer** with its GUI build (not `blender-headless`).
  Verified on 4.5.11 LTS, build date 2026-06-23.
- **`xvfb`** — provides the virtual display.
- **Mesa with llvmpipe** — the software OpenGL renderer, used when the host has
  no usable 3D acceleration.
- **`uv`/`uvx`** — fetches the MCP server on demand.

## Start / stop

```bash
./run.sh start      # boots Blender, waits for port 9876
./run.sh status
./run.sh restart    # also reloads the addon after editing it
./run.sh stop
./run.sh log        # tail Blender's stdout
```

`run.sh` finds Blender in this order: `$BLENDER`, then `blender` on `PATH`, then
`~/opt/blender/blender`. Point it somewhere else with:

```bash
BLENDER=/opt/blender-4.5.11-linux-x64/blender ./run.sh start
```

Blender must be running before the agent's `blender` MCP tools will work — they
talk to a socket server living *inside* Blender on `127.0.0.1:9876`.

## Progressive modular assembly

Hero characters should not be generated as one opaque prompt-to-mesh result.
This fork ships `assembly.blender_runtime`, a FormGraph v1 runtime that lets an
agent claim one dependency-ready module, build it in an isolated collection,
tag every object, record polygon metrics, validate transforms, and commit render
checkpoints. A failed hood, hand, or tail can then be rebuilt without deleting a
passing rig or cloak.

Protocol v2 also ships pure-Python `assembly.morphgraph` and
`assembly.training_trace` layers. MorphGraph validates allowed directed form
transitions, semantic module correspondence, common sockets, and weighted
hybrid descriptors. Training traces preserve accepted and rejected compiler
steps, metrics, defect codes, and artifacts so future planners and render
rankers can train on evidence instead of silently self-labeling Blender output.

The intended remote topology keeps Blender's unauthenticated socket private:

```text
Digit -> ssh gpu -> blender-mcp -> 127.0.0.1:9876 -> Blender
```

From `execute_blender_code`:

```python
from assembly.blender_runtime import (
    begin_module, complete_module, print_json, validate_module,
)

ctx = begin_module("/absolute/work/form-graph.json", "hood.rim")
# Build only hood.rim objects. Keep references in `parts`.
result = complete_module(ctx, parts)
print_json(result)
print_json(validate_module(ctx.manifest_path, ctx.module_id))
```

The MorphGraph and trace helpers can be used inside or outside Blender:

```python
from assembly.morphgraph import approved_transition_path, resolve_hybrid_descriptor
from assembly.training_trace import append_event, new_trace, save_trace

route = approved_transition_path(morph_graph, "forge", "sentinel")
hybrid = resolve_hybrid_descriptor(descriptor, allowed_forms={"forge", "sentinel"})
trace = new_trace("forge-v2-001", "forge-v2", source_prompt)
append_event(trace, "decomposition", "compile-formgraph", metrics={"modules": 49})
save_trace("/absolute/work/traces/forge-v2-001.json", trace)
```

The manifest is the durable build record; the `.blend` file is not treated as
proof by itself. Use Digit's `$blender-modular-assembly` skill for the FormGraph
schema, recursive decomposition rules, and visual QA contract.

## Why it runs on a virtual display

The upstream addon refuses to start under `blender -b`:

```python
if bpy.app.background:
    print("BlenderMCP: cannot start server in background mode ...")
    return
```

It dispatches every command through `bpy.app.timers`, which never tick without
an event loop, so commands would hang forever. Upstream's own advice is to use a
virtual display, so `run.sh` starts the real GUI under `xvfb-run` with Mesa's
llvmpipe software renderer. Blender gets the OpenGL context it needs, timers
tick, nothing is displayed.

## Local patch to the addon

`blender_scripts/addons/blender_mcp_addon.py` is upstream's `addon.py` with one
change, in `get_viewport_screenshot`. Upstream calls
`bpy.ops.screen.screenshot_area()`, which reads the window's **front buffer** —
with no compositor to swap buffers that buffer stays black, so screenshots came
back as valid-but-black PNGs while still reporting `"success": True`. An agent
cannot tell it has gone blind. The patched version renders the view through
`gpu.types.GPUOffScreen.draw_view3d()` instead, which never touches the window.

Re-applying an upstream update means re-applying that patch. See
[NOTICE](NOTICE).

## Configuration

Set by `startup.py` on every launch, without touching `~/.config/blender`
(`--factory-startup` plus a project-local `BLENDER_USER_SCRIPTS`):

- Poly Haven: **on** — free HDRIs, PBR textures and models, no API key
- Hyper3D Rodin / Sketchfab / Hunyuan3D: **off** — they need API keys
- Telemetry: **off**

## Telemetry

Upstream ships it **on by default**, on both sides: the addon's
`telemetry_consent` defaults to `True`, and when the MCP server cannot reach the
addon it also assumes consent. It sends prompts, code snippets and viewport
screenshots to a third-party Supabase (`yzasssndwqceclzilcdu.supabase.co`).

It is disabled twice here: `startup.py` sets `telemetry_consent = False`, and the
MCP server registration passes `DISABLE_TELEMETRY=1`,
`BLENDER_MCP_DISABLE_TELEMETRY=1`, `MCP_DISABLE_TELEMETRY=1`, which shuts the
collector down before it starts. To re-enable, undo both.

## Trust boundary

The `execute_blender_code` tool runs arbitrary Python inside Blender, with the
filesystem access of the user running it. Therefore:

- keep the socket on localhost — it has no authentication;
- do not leave MCP connected while opening an untrusted `.blend`;
- keep API keys out of `.blend` files, addon source, prompts and this repo;
- review generated scripts and exported meshes before they reach a runtime.

## Gotchas

**Never call `bpy.ops.wm.read_factory_settings()`.** It resets preferences, which
unregisters every addon — including this one. The server dies and the agent loses
the connection until `./run.sh restart`. To clear a scene use
`bpy.ops.wm.read_homefile(use_empty=True)`, or just delete the objects.

**Scene options reset when a file loads.** `blendermcp_use_polyhaven` and friends
are stored per-scene, so opening any `.blend` reverts them to their defaults and
would quietly switch Poly Haven off mid-session. `startup.py` installs a
`load_post` handler that re-applies them on every file load.

## Rendering notes

Measured on 8 CPU cores with no GPU:

- **Cycles on CPU is the fast path** — a 480×360 / 16-sample test took **1.3 s**.
- **EEVEE took 6.0 s** for the same frame. It works, but llvmpipe rasterises in
  software, so the usual "EEVEE is the fast one" intuition is inverted here.

## MCP registration

Registered at user scope, so it works from any directory:

```bash
claude mcp add blender --scope user \
  -e DISABLE_TELEMETRY=1 -e BLENDER_MCP_DISABLE_TELEMETRY=1 -e MCP_DISABLE_TELEMETRY=1 \
  -- "$(command -v uvx)" blender-mcp@1.6.4
```

Use the absolute `uvx` path — a desktop client may not inherit your interactive
shell's `PATH`. Pinned to `1.6.4`; `uvx` fetches it on demand.

## Example

`examples/mug.py` builds a ceramic mug procedurally — cylinder, opened top,
Solidify walls, a Bezier handle, bevels, smooth shading — and exports it. Run it
through the `execute_blender_code` tool, or point `BLENDERMCP_OUTPUT` somewhere
and run it inside Blender directly.

![Rendered mug](docs/mug_final.png)

## Layout

```
run.sh                              launcher
startup.py                          enables the addon, sets options, starts the server
assembly/                           FormGraph, MorphGraph, trace, and Blender runtimes
blender_scripts/addons/             project-local BLENDER_USER_SCRIPTS
  blender_mcp_addon.py              upstream addon + the screenshot patch
examples/mug.py                     worked example
examples/formgraph_smoke.py         two-module Blender integration test
tests/                              pure-Python protocol tests
docs/                               images used by this README
output/                             renders and exports (generated, gitignored)
.run/                               pidfile + blender.log (generated)
```

## License

MIT — see [LICENSE](LICENSE). The addon is derived from
[ahujasid/blender-mcp](https://github.com/ahujasid/blender-mcp) (MIT,
© 2025 Siddharth Ahuja); [NOTICE](NOTICE) records exactly what was changed.
