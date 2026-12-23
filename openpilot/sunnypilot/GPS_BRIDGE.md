# C4 Standalone GPS Bridge for Android

This feature starts the C4's onboard u-blox GNSS receiver without starting
openpilot. It reuses the existing C4 driver/parser and forwards valid fixes as
NMEA 0183 GGA/RMC sentences over TCP port 10110.

## Data path

```text
C4 boot
  -> independent gps-bridge.service
     -> pigeond: powers/configures u-blox and reads /dev/ttyHS0
     -> ubloxd: parses UBX and publishes gpsLocationExternal
     -> gps_bridge.py: serves NMEA GGA/RMC on 0.0.0.0:10110
  -> Android GNSS Master TCP client
  -> Android mock location
  -> Baidu Maps
```

The service does not depend on the openpilot manager lifecycle. A temporary
`/tmp/gps-standalone.active` marker tells the onroad manager not to launch a
second `pigeond`/`ubloxd` pair while the independent stack owns the u-blox
UART. If the standalone service is stopped, the marker is removed and normal
manager-owned GPS startup remains available on a later OP start.

## Safety and scope

- Reuses the existing `pigeond` and `ubloxd` implementations; does not
  implement a second hardware driver.
- The standalone service does not write OP Params. The existing
  `pigeond` code may read AssistNow/DongleId settings for optional aiding data.
- The manager's existing `UbloxAvailable` bookkeeping is left intact when OP
  owns GPS; while the standalone service marker is present, that GPS-specific
  Params write is skipped.
- Does not publish CAN messages, access CAN, or modify vehicle controls.
- Does not change AGNOS, kernel, tinygrad, model selection, or driving logic.
- Uses WGS84 coordinates; it does not convert to BD-09.
- The TCP stream is unencrypted. Use only on a trusted in-car LAN.

## Automatic startup on C4

The installer uses writable `/data` and does not write to the read-only
`/etc/systemd/system` filesystem.

From the repository root on C4:

```bash
cd /data/openpilot
sudo bash openpilot/sunnypilot/install_gps_bridge_service.sh
```

The installer:
1. Copies the boot helper and runtime wrapper to `/data`.
2. Backs up `/data/continue.sh` as
   `/data/continue.sh.pre-gps-bridge`.
3. Adds an idempotent hook to `/data/continue.sh`.
4. Restarts the transient systemd service to apply the current GPS stack.

On every boot, `continue.sh` invokes the helper, which creates
`gps-bridge.service` through `systemd-run`. The service runs as user
`comma`, independently of OP. It starts the UBX parser before the receiver,
then starts the NMEA TCP bridge. It restarts the complete stack if a component
exits unexpectedly.

The runtime uses `/usr/local/venv/bin/python` and
`PYTHONPATH=/data/openpilot`. It waits up to 180 seconds for the cereal/msgq
imports, listens on all interfaces at TCP port `10110`, and forwards valid
fixes at up to 1 Hz.

Check service status and logs:

```bash
systemctl status gps-bridge.service --no-pager
journalctl -u gps-bridge.service -f
ss -lntp | grep 10110
```

## Android GNSS Master

Configure the Android app as a TCP client:
- Host: the C4 current Wi-Fi/LAN IPv4 address (do not assume a fixed address; check the active interface on C4 or the router DHCP client list)
- Port: `10110`
- Protocol: TCP client

Set GNSS Master as the Android mock-location app in Developer options and
enable mock location in GNSS Master. Test while parked. Successful TCP/NMEA
reception does not guarantee every map application will accept mock locations.

## Validation

The first C4 test must be performed with OP stopped:
1. Install/update the service.
2. Confirm `pigeond`, `ubloxd`, and `gps_bridge.py` are running.
3. Confirm TCP port `10110` is listening.
4. Check for valid `gpsLocationExternal` fixes and NMEA output.
5. Only after the offroad test passes, start OP and confirm there is still only
   one `pigeond` and one `ubloxd` process.

This code change has not yet been validated on the user's physical C4. Do not
assume GPS lock is immediate; initial satellite acquisition may take time,
especially indoors.

## Disable / rollback

```bash
cd /data/openpilot
sudo bash openpilot/sunnypilot/uninstall_gps_bridge_service.sh
```

This stops the transient service, restores `/data/continue.sh` from its
backup, and removes the helper scripts from `/data`. The backup is retained
at `/data/continue.sh.pre-gps-bridge`. The Git source remains in the branch.
