#!/usr/bin/env bash
set -euo pipefail

UNIT="gps-bridge.service"
SYSTEMCTL="/usr/bin/systemctl"
SYSTEMD_RUN="/usr/bin/systemd-run"

if "$SYSTEMCTL" is-active --quiet "$UNIT"; then
  exit 0
fi

# Clear a previous failed transient unit before recreating it.
"$SYSTEMCTL" reset-failed "$UNIT" >/dev/null 2>&1 || true

ARGS=(
  --system
  --collect
  --no-block
  "--unit=$UNIT"
  "--description=Independent C4 GPS to Android NMEA bridge"
  --property=Type=simple
  --property=KillMode=mixed
  --property=User=comma
  --property=Group=comma
  --property=WorkingDirectory=/data/openpilot
  --property=Restart=always
  --property=RestartSec=5s
  --property=KillSignal=SIGINT
  --property=TimeoutStopSec=10s
  --property=NoNewPrivileges=true
  --property=StandardOutput=journal
  --property=StandardError=journal
  /data/gps-bridge-run.sh
)

# Publish ownership before systemd starts the process, so an early OP onroad
# transition cannot race the standalone receiver startup.
if [[ "$(id -u)" -eq 0 ]]; then
  install -o comma -g comma -m 0644 /dev/null /tmp/gps-standalone.active
else
  : > /tmp/gps-standalone.active
fi

if [[ "$(id -u)" -eq 0 ]]; then
  if ! "$SYSTEMD_RUN" "${ARGS[@]}"; then
    rm -f /tmp/gps-standalone.active
    exit 1
  fi
else
  if ! /usr/bin/sudo -n "$SYSTEMD_RUN" "${ARGS[@]}"; then
    rm -f /tmp/gps-standalone.active
    exit 1
  fi
fi
