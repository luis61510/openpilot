#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="/data/openpilot"
PYTHON="/usr/local/venv/bin/python"
BRIDGE="$REPO_DIR/openpilot/sunnypilot/gps_bridge.py"
MARKER="/tmp/gps-standalone.active"

if [[ ! -x "$PYTHON" || ! -f "$BRIDGE" ]]; then
  echo "GPS runtime or bridge source is unavailable" >&2
  exit 1
fi

cd "$REPO_DIR"
export PYTHONPATH="$REPO_DIR"
export PYTHONUNBUFFERED=1

UBLOXD_PID=""
PIGEOND_PID=""
BRIDGE_PID=""
STOP_REQUESTED=0

cleanup() {
  trap - EXIT INT TERM
  # Ask pigeond to perform its controlled GNSS shutdown before terminating it.
  if [[ -n "$PIGEOND_PID" ]] && kill -0 "$PIGEOND_PID" 2>/dev/null; then
    kill -INT "$PIGEOND_PID" 2>/dev/null || true
  fi
  for pid in "$UBLOXD_PID" "$BRIDGE_PID"; do
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      kill -TERM "$pid" 2>/dev/null || true
    fi
  done
  for pid in "$PIGEOND_PID" "$UBLOXD_PID" "$BRIDGE_PID"; do
    if [[ -n "$pid" ]]; then
      wait "$pid" 2>/dev/null || true
    fi
  done
  # Keep ownership across automatic systemd restarts; remove only on an
  # intentional stop. /tmp itself is cleared by reboot.
  if [[ "$STOP_REQUESTED" -eq 1 ]]; then
    rm -f "$MARKER"
  fi
}
trap cleanup EXIT
trap 'STOP_REQUESTED=1; exit 0' INT TERM

# The boot helper creates this marker before systemd-run returns, avoiding a
# race where OP could start its own GPS driver during service startup.
if [[ ! -e "$MARKER" ]]; then
  : > "$MARKER"
fi

# Wait for the C4 Python/cereal environment prepared by the normal boot setup.
for attempt in $(seq 1 180); do
  if "$PYTHON" -c 'from openpilot.cereal import messaging; import msgq' >/dev/null 2>&1; then
    break
  fi
  sleep 1
done
if ! "$PYTHON" -c 'from openpilot.cereal import messaging; import msgq' >/dev/null 2>&1; then
  echo "GPS stack timed out waiting for cereal/msgq imports" >&2
  exit 1
fi

# Start the subscriber/parser before the receiver begins publishing raw UBX.
"$PYTHON" -m openpilot.system.ubloxd.ubloxd &
UBLOXD_PID=$!
"$PYTHON" -m openpilot.system.ubloxd.pigeond &
PIGEOND_PID=$!
"$PYTHON" "$BRIDGE" --bind 0.0.0.0 --port 10110 --rate 1 &
BRIDGE_PID=$!

echo "Independent u-blox GPS stack started (pigeond, ubloxd, NMEA TCP :10110)."
echo "GPS ownership marker: $MARKER"

# Restart the complete stack if any component exits unexpectedly.
set +e
wait -n "$UBLOXD_PID" "$PIGEOND_PID" "$BRIDGE_PID"
status=$?
set -e
echo "A GPS stack process exited (status $status); stopping the stack for systemd restart." >&2
exit 1
