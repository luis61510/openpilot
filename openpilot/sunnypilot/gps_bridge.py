#!/usr/bin/env python3
"""
Read-only C4 GPS bridge for Android external-GNSS clients.

Subscribes to gpsLocationExternal and serves NMEA 0183 GGA/RMC sentences
over TCP. This is intentionally standalone: it is not registered with the
manager and does not write Params, publish cereal messages, or touch CAN.

Run from the openpilot repository root:
  python3 openpilot/sunnypilot/gps_bridge.py --port 10110
"""

import argparse
import datetime
import math
import socketserver
import threading
import time

import openpilot.cereal.messaging as messaging


class LatestFix:
  def __init__(self):
    self._lock = threading.Lock()
    self._sequence = 0
    self._payload = b""

  def publish(self, payload: bytes) -> None:
    with self._lock:
      self._sequence += 1
      self._payload = payload

  def snapshot(self) -> tuple[int, bytes]:
    with self._lock:
      return self._sequence, self._payload


LATEST_FIX = LatestFix()


def nmea_sentence(payload: str) -> str:
  checksum = 0
  for char in payload:
    checksum ^= ord(char)
  return f"${payload}*{checksum:02X}\r\n"


def nmea_coordinate(value: float, degree_width: int) -> tuple[str, str]:
  if not math.isfinite(value):
    raise ValueError("non-finite coordinate")
  absolute = abs(value)
  degrees = int(absolute)
  minutes = (absolute - degrees) * 60.0
  hemisphere = ("N" if value >= 0 else "S") if degree_width == 2 else ("E" if value >= 0 else "W")
  return f"{degrees:0{degree_width}d}{minutes:07.4f}", hemisphere


def make_nmea(gps) -> bytes | None:
  """Convert one cereal GpsLocationData message into GGA and RMC."""
  if not gps.hasFix:
    return None

  latitude = float(gps.latitude)
  longitude = float(gps.longitude)
  if not (math.isfinite(latitude) and math.isfinite(longitude)):
    return None
  if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
    return None

  timestamp_ms = int(gps.unixTimestampMillis)
  if timestamp_ms > 0:
    utc = datetime.datetime.fromtimestamp(timestamp_ms / 1000.0, tz=datetime.timezone.utc)
  else:
    utc = datetime.datetime.now(datetime.timezone.utc)

  time_field = utc.strftime("%H%M%S") + f".{utc.microsecond // 10000:02d}"
  date_field = utc.strftime("%d%m%y")
  lat_field, lat_hemi = nmea_coordinate(latitude, 2)
  lon_field, lon_hemi = nmea_coordinate(longitude, 3)

  satellites = max(0, min(99, int(gps.satelliteCount)))
  altitude = float(gps.altitude)
  if not math.isfinite(altitude):
    altitude = 0.0

  speed_mps = float(gps.speed)
  if not math.isfinite(speed_mps) or speed_mps < 0:
    speed_mps = 0.0
  speed_knots = speed_mps * 1.943844492

  course = float(gps.bearingDeg)
  if not math.isfinite(course):
    course = 0.0
  course %= 360.0

  gga = nmea_sentence(
    f"GPGGA,{time_field},{lat_field},{lat_hemi},{lon_field},{lon_hemi},"
    f"1,{satellites:02d},99.9,{altitude:.1f},M,,M,,"
  )
  rmc = nmea_sentence(
    f"GPRMC,{time_field},A,{lat_field},{lat_hemi},{lon_field},{lon_hemi},"
    f"{speed_knots:.2f},{course:.2f},{date_field},,,A"
  )
  return (gga + rmc).encode("ascii")


class NmeaTCPHandler(socketserver.BaseRequestHandler):
  def handle(self):
    self.request.settimeout(5.0)
    last_sequence = 0
    last_sent = 0.0
    interval = 1.0 / self.server.output_rate

    while True:
      sequence, payload = LATEST_FIX.snapshot()
      now = time.monotonic()
      if sequence and sequence != last_sequence and now - last_sent >= interval:
        try:
          self.request.sendall(payload)
        except OSError:
          # A disconnected Android client must not leave a stale handler/socket.
          return
        last_sequence = sequence
        last_sent = now
      time.sleep(0.05)


class NmeaTCPServer(socketserver.ThreadingTCPServer):
  allow_reuse_address = True
  daemon_threads = True
  block_on_close = False

  def __init__(self, address, handler, output_rate):
    self.output_rate = output_rate
    super().__init__(address, handler)


def main():
  parser = argparse.ArgumentParser(description="Read-only C4 GPS to NMEA TCP bridge")
  parser.add_argument("--bind", default="0.0.0.0", help="Listen address (default: all interfaces)")
  parser.add_argument("--port", type=int, default=10110, help="TCP port (default: 10110)")
  parser.add_argument("--rate", type=float, default=1.0, help="Maximum output rate per client in Hz (default: 1)")
  args = parser.parse_args()

  if not 1 <= args.port <= 65535:
    parser.error("--port must be between 1 and 65535")
  if not 0.2 <= args.rate <= 10.0:
    parser.error("--rate must be between 0.2 and 10 Hz")

  server = NmeaTCPServer((args.bind, args.port), NmeaTCPHandler, args.rate)
  server_thread = threading.Thread(target=server.serve_forever, name="gps-bridge-tcp", daemon=True)
  server_thread.start()
  print(f"GPS bridge listening on {args.bind}:{args.port}, output rate <= {args.rate:g} Hz")
  print("Waiting for valid gpsLocationExternal fixes; Ctrl+C to stop.")

  try:
    gps_sock = messaging.sub_sock("gpsLocationExternal")
    while True:
      message = messaging.recv_sock(gps_sock, wait=True)
      if message is None:
        continue
      payload = make_nmea(message.gpsLocationExternal)
      if payload is not None:
        LATEST_FIX.publish(payload)
  except KeyboardInterrupt:
    print("\nStopping GPS bridge.")
  finally:
    server.shutdown()
    server.server_close()


if __name__ == "__main__":
  main()
