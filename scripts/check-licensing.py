#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Digitable
# SPDX-License-Identifier: MIT
"""Licence gate for this fork of ahujasid/blender-mcp.

NOTICE draws a line through this repository: `blender_mcp_addon.py` is
upstream's file carrying one local patch, and everything else is original work
by Digitable published under the same MIT terms. That line is what the checks
below defend, from both sides:

  1. Every file of our own authorship carries an SPDX licence identifier
     naming MIT, and a Digitable copyright line. The set is *derived* —
     tracked source files minus the upstream list — so a file added later
     without a header fails here instead of silently becoming the first
     unmarked file. (The identifier is spelled out below in the code and
     deliberately not quoted here: this file is itself one of the files
     checked, and a quotation in its own opening lines would satisfy the
     check that its real header had gone missing.)

  2. The upstream file carries *no* Digitable copyright and keeps Siddharth
     Ahuja's attribution. Marking someone else's file as ours is the one error
     in this repository that a later commit cannot quietly undo, because by
     then the claim has already been published.

  3. LICENSE still names the upstream author. MIT keeps its force only while
     the copyright notice travels with the code.

  4. NOTICE still states where the code comes from and which file is upstream's,
     because 1 and 2 are only meaningful against a written split.

Usage:  python3 scripts/check-licensing.py
Exits 1 and names every file that fails.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Upstream's files, as recorded in NOTICE. Keep this list and NOTICE in step:
# adding a name here silently exempts a file from the header requirement.
UPSTREAM = {"blender_scripts/addons/blender_mcp_addon.py"}

SOURCE_SUFFIXES = {".py", ".sh", ".bash", ".mjs", ".js", ".ts"}

failures = []
passed = []


def tracked_files():
    out = subprocess.run(
        ["git", "ls-files"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout
    return [line for line in out.splitlines() if line]


def read(relative):
    return (ROOT / relative).read_text(encoding="utf-8", errors="replace")


def header_of(relative):
    """The first lines of a file — where an SPDX header is or is not.

    Deliberately not "the first 2 KB": this file's own docstring quotes
    `SPDX-License-Identifier: MIT` while explaining the rule, and a scan over
    2 KB accepted that quotation as the header. The check then passed on a
    copy of this file whose real header had been deleted. A header lives at
    the top or it is not a header.
    """
    return "\n".join(read(relative).split("\n")[:15])


files = tracked_files()
if not files:
    print("FAIL  git ls-files returned nothing — not a checkout?", file=sys.stderr)
    sys.exit(1)

# 1. Our own source files carry the header.
ours = [
    f for f in files
    if f not in UPSTREAM and Path(f).suffix in SOURCE_SUFFIXES
]

for relative in ours:
    head = header_of(relative)
    if "SPDX-License-Identifier: MIT" not in head:
        failures.append(
            f"{relative}: no `SPDX-License-Identifier: MIT` in the opening lines "
            f"(file of our own authorship — see NOTICE)"
        )
    elif "SPDX-FileCopyrightText:" not in head or "Digitable" not in head:
        failures.append(
            f"{relative}: no `SPDX-FileCopyrightText: ... Digitable` in the opening lines"
        )
    else:
        passed.append(f"{relative} carries its SPDX header")

# 2. Upstream's file is not marked as ours.
for relative in sorted(UPSTREAM):
    if not (ROOT / relative).exists():
        failures.append(f"{relative}: listed as upstream's in NOTICE but missing from the tree")
        continue
    head = header_of(relative)
    if "Digitable" in head:
        failures.append(
            f"{relative}: carries a Digitable copyright line — this is upstream's "
            f"file, and claiming it is an assertion of authorship we cannot make"
        )
    elif "Siddharth Ahuja" not in head:
        failures.append(
            f"{relative}: upstream attribution (`Siddharth Ahuja`) is gone from the header"
        )
    else:
        passed.append(f"{relative} keeps upstream's attribution and no claim of ours")

# 3. LICENSE still names the upstream author.
license_text = read("LICENSE")
if "MIT License" not in license_text:
    failures.append("LICENSE: no longer reads as the MIT licence")
elif "Siddharth Ahuja" not in license_text:
    failures.append("LICENSE: upstream copyright holder (`Siddharth Ahuja`) is gone")
else:
    passed.append("LICENSE keeps the MIT text and upstream's copyright")

# 4. NOTICE still describes the split the checks above rely on.
if not (ROOT / "NOTICE").exists():
    failures.append("NOTICE: missing — the split between upstream's code and ours is undocumented")
else:
    notice = read("NOTICE")
    for required in ("ahujasid/blender-mcp", "Siddharth Ahuja", "MIT", "blender_mcp_addon.py"):
        if required not in notice:
            failures.append(f"NOTICE: does not mention {required}")
            break
    else:
        passed.append("NOTICE records the origin and which file is upstream's")

for name in passed:
    print(f"ok    {name}")
for failure in failures:
    print(f"FAIL  {failure}", file=sys.stderr)

if failures:
    print(
        f"\n{len(failures)} licensing obligation(s) not met. See NOTICE.",
        file=sys.stderr,
    )
    sys.exit(1)

print(f"\n{len(passed)} checked, 0 failed.")
