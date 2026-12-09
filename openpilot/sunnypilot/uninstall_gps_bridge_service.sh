#!/usr/bin/env bash
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Please run with sudo: sudo bash $0" >&2
  exit 1
fi

CONTINUE="/data/continue.sh"
BACKUP="/data/continue.sh.pre-gps-bridge"
MARKER="# GPS_BRIDGE_BOOT_HOOK"

systemctl stop gps-bridge.service >/dev/null 2>&1 || true
systemctl reset-failed gps-bridge.service >/dev/null 2>&1 || true

if [[ -f "$CONTINUE" ]] && grep -qF "$MARKER" "$CONTINUE"; then
  if [[ ! -f "$BACKUP" ]]; then
    echo "Cannot safely restore continue.sh: backup is missing." >&2
    exit 1
  fi
  cp -p "$BACKUP" "$CONTINUE"
  echo "Restored /data/continue.sh from $BACKUP"
fi

rm -f /data/gps-bridge-boot.sh /data/gps-bridge-run.sh
echo "GPS Bridge auto-start removed. Source files in /data/openpilot remain."
echo "The continue.sh backup is retained at $BACKUP for manual recovery."
