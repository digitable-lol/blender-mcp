#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Digitable
# SPDX-License-Identifier: MIT
# Run Blender's GUI on a virtual display so the MCP addon's event loop ticks.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# $BLENDER wins, then a blender on PATH, then a conventional local unpack.
BLENDER="${BLENDER:-$(command -v blender || echo "$HOME/opt/blender/blender")}"
PORT="${BLENDERMCP_PORT:-9876}"
RUNDIR="$HERE/.run"
PIDFILE="$RUNDIR/blender.pid"
LOG="$RUNDIR/blender.log"

export BLENDER_USER_SCRIPTS="$HERE/blender_scripts"
export BLENDERMCP_PORT="$PORT"

# virtio GPU has no usable 3D accel; llvmpipe gives Blender the GL 4.3+ it needs
export LIBGL_ALWAYS_SOFTWARE=1
export GALLIUM_DRIVER=llvmpipe

port_open() { (exec 3<>"/dev/tcp/127.0.0.1/$PORT") 2>/dev/null; }

pgid_alive() {
  [[ -f "$PIDFILE" ]] || return 1
  kill -0 "$(<"$PIDFILE")" 2>/dev/null
}

start() {
  if port_open; then echo "already running on port $PORT"; return 0; fi

  # Both of these fail deep inside xvfb-run with unhelpful output, so name them here.
  [[ -x "$BLENDER" ]] || { echo "no Blender at '$BLENDER' — set BLENDER=/path/to/blender" >&2; return 1; }
  command -v xvfb-run >/dev/null || { echo "xvfb-run not found — install xvfb" >&2; return 1; }

  mkdir -p "$RUNDIR"
  setsid nohup xvfb-run -a -s "-screen 0 1920x1080x24" \
    "$BLENDER" --factory-startup --python "$HERE/startup.py" \
    >"$LOG" 2>&1 &
  echo $! >"$PIDFILE"

  for _ in $(seq 1 60); do
    if port_open; then echo "up on port $PORT (pgid $(<"$PIDFILE"))"; return 0; fi
    pgid_alive || { echo "blender died, see $LOG"; tail -20 "$LOG"; return 1; }
    sleep 1
  done
  echo "timed out waiting for port $PORT, see $LOG"; tail -20 "$LOG"; return 1
}

stop() {
  if [[ -f "$PIDFILE" ]]; then
    kill -TERM -"$(<"$PIDFILE")" 2>/dev/null
    sleep 1
    kill -KILL -"$(<"$PIDFILE")" 2>/dev/null
    rm -f "$PIDFILE"
  fi
  echo "stopped"
}

case "${1:-start}" in
  start)   start ;;
  stop)    stop ;;
  restart) stop; sleep 1; start ;;
  status)
    if port_open; then echo "running on port $PORT"; else echo "not running"; fi ;;
  log)     tail -f "$LOG" ;;
  *) echo "usage: $0 {start|stop|restart|status|log}"; exit 2 ;;
esac
