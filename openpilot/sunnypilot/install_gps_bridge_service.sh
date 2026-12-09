#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
BOOT_SRC="$REPO_DIR/openpilot/sunnypilot/gps-bridge-boot.sh"
RUN_SRC="$REPO_DIR/openpilot/sunnypilot/gps-bridge-run.sh"
BOOT_DST="/data/gps-bridge-boot.sh"
RUN_DST="/data/gps-bridge-run.sh"
CONTINUE="/data/continue.sh"
BACKUP="/data/continue.sh.pre-gps-bridge"
MARKER="# GPS_BRIDGE_BOOT_HOOK"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Please run with sudo: sudo bash $0" >&2
  exit 1
fi

if [[ ! -d /data || ! -w /data ]]; then
  echo "/data is not mounted writable" >&2
  exit 1
fi
for file in "$BOOT_SRC" "$RUN_SRC"; do
  [[ -f "$file" ]] || { echo "Missing source: $file" >&2; exit 1; }
done
[[ -f "$CONTINUE" ]] || { echo "Missing boot entry: $CONTINUE" >&2; exit 1; }

install -o comma -g comma -m 0755 "$BOOT_SRC" "$BOOT_DST"
install -o comma -g comma -m 0755 "$RUN_SRC" "$RUN_DST"

if grep -qF "$MARKER" "$CONTINUE"; then
  if [[ ! -f "$BACKUP" ]]; then
    echo "GPS Bridge hook exists but its backup is missing; refusing to continue." >&2
    exit 1
  fi
  echo "GPS Bridge boot hook already exists; leaving continue.sh unchanged."
else
  if [[ "$(head -n 1 "$CONTINUE")" != "#!/usr/bin/env bash" ]]; then
    echo "Unexpected continue.sh format; refusing to patch it." >&2
    exit 1
  fi

  if [[ -e "$BACKUP" ]]; then
    if ! cmp -s "$CONTINUE" "$BACKUP"; then
      echo "Backup exists and continue.sh differs; inspect both files before retrying:" >&2
      echo "  $CONTINUE" >&2
      echo "  $BACKUP" >&2
      exit 1
    fi
  else
    cp -p "$CONTINUE" "$BACKUP"
  fi

  TMP="$CONTINUE.gps-bridge-tmp.$$"
  {
    IFS= read -r first_line
    printf '%s\n' "$first_line"
    cat <<'HOOK'
# GPS_BRIDGE_BOOT_HOOK
if [[ -x /data/gps-bridge-boot.sh ]]; then
  /data/gps-bridge-boot.sh || true
fi
HOOK
    cat
  } < "$CONTINUE" > "$TMP"
  chown --reference="$CONTINUE" "$TMP"
  chmod --reference="$CONTINUE" "$TMP"
  mv -f "$TMP" "$CONTINUE"
fi

echo "GPS Bridge boot integration installed."
echo "Original boot script backup: $BACKUP"
echo "Restarting the transient GPS stack service to apply the updated runtime..."
systemctl stop gps-bridge.service >/dev/null 2>&1 || true
systemctl reset-failed gps-bridge.service >/dev/null 2>&1 || true
"$BOOT_DST"
echo
echo "Check: systemctl status gps-bridge.service"
echo "Logs:  journalctl -u gps-bridge.service -f"
