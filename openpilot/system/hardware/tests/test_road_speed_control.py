import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from openpilot.selfdrive.car.tesla_road_speed import RoadSpeed
from openpilot.system.hardware import road_speed_control as road


class Inputs(dict):
  def all_checks(self, services):
    return all(self.valid[s] for s in services)

  def update(self, timeout):
    pass


class TestRoadControl(unittest.TestCase):
  def setUp(self):
    self.now = 10**10
    self.cfg = dict(road.DEFAULTS, enabled=True, sync=True, mode=2, source=0, maximum=80, style=2)
    self.cs = NS(vEgo=14., canValid=True, brakePressed=False, gasPressed=False, cruiseState=NS(enabled=True))
    self.cc = NS(enabled=True, longActive=True, cruiseControl=NS(cancel=False), actuators=NS(accel=0.))
    self.sm = Inputs(carControl=self.cc, gpsLocation=NS(hasFix=False, horizontalAccuracy=0.), liveMapDataSP=NS())
    self.sm["pandaStates"] = [NS(safetyModel="tesla", safetyParam=1, teslaWheelConfigured=True, safetyTxBlocked=0,
                                 teslaCapabilitiesKnown=True, teslaLongConfigured=True, powerSaveEnabled=False,
                                 faultStatus="none", hardfaultReset=False, nmiReset=False,
                                 controlsAllowedLongitudinal=True, safetyRxChecksInvalid=False, heartbeatLost=False)]
    self.sm["longitudinalPlanSP"] = NS(roadSpeedCeilingKph=130., aTarget=0., vTarget=50./3.6)
    self.sm.valid = dict.fromkeys(self.sm, True)
    self.ctrl = RoadSpeed.__new__(RoadSpeed)
    self.ctrl.has_bus = True
    self.ctrl.maps, self.ctrl.gps, self.ctrl.sync = self.sm, "gpsLocation", True
    self.ctrl.next_map = self.ctrl.last_tx = 0
    self.ctrl.reset()

  def tick(self, limit=80, speed=50, tick=0, lateral=False, control=True, confirm=None, stock=None):
    self.now += 100_000_000
    self.sm.logMonoTime = dict.fromkeys(self.sm, self.now)
    if getattr(self, "follow_planner", True):
      self.sm["longitudinalPlanSP"].vTarget = speed / 3.6
    self.cs.vCruise = self.cs.vCruiseCluster = speed
    self.cs.cruiseState.speed = speed / 3.6
    self.ctrl.settings = self.cfg, {"ns": self.now, "token": confirm}, self.now
    frames = [(646, bytes([0, 32, speed if stock is None else stock, 1, 0, 0, 0, 0]), 0), (923, bytes([0, limit//5, 0, 0, 0, 0, 0, 0]), 2),
              (962, bytes([0x29, 0x55, 0, tick, 0, 0, 0, 0x80]), 1)]
    sends = [(0x2B9, bytes([0, 64, 0, 0, 0, 0, 0, 0]), 0)] if control else []
    with patch("time.monotonic_ns", return_value=self.now):
      cap = self.ctrl.update([(self.now, frames)], self.cs, self.sm, lateral)
      self.ctrl.append_tick(sends, self.cs, self.cc)
    return cap, [d[3] for a, d, b in sends if a == 962 and b == 1]

  def test_real_switch_pack_off_encoding_is_neutral(self):
    neutral = bytes([0x29, 0x55, 0, 0, 0, 0, 0, 0x80])
    self.assertTrue(road.neutral_switch_pack(neutral))
    self.assertTrue(road.neutral_switch_pack(bytes([1, 0, 0, 0, 0, 0, 0, 0])))  # SNA fields
    self.assertFalse(road.neutral_switch_pack(bytes([0x29, 0x56, 0, 0, 0, 0, 0, 0x80])))  # one switch ON
    self.assertFalse(road.neutral_switch_pack(bytes([0x29, 0x57, 0, 0, 0, 0, 0, 0x80])))  # switch FAULT
    self.assertFalse(road.neutral_switch_pack(bytes([0x29, 0x55, 0, 0, 1, 0, 0, 0x80])))  # window press
    can = road.TeslaCAN()
    frame = NS(src=1, address=0x3c2, dat=neutral)
    can.observe(NS(can=(frame,), valid=True, logMonoTime=self.now))
    self.assertEqual(can.template, neutral)
    active = NS(src=1, address=0x3c2, dat=bytes([0x29, 0x56, 0, 0, 0, 0, 0, 0x80]))
    self.now += 100_000_000
    can.observe(NS(can=(active,), valid=True, logMonoTime=self.now))
    self.assertIsNone(can.template)

  def test_status_without_chassis_speed(self):
    self.tick()
    with (patch.object(road, "config", return_value=self.cfg),
          patch.object(road, "write") as write):
      for i in range(12):
        with patch("time.monotonic_ns", return_value=self.now + i * 100_000_000):
          self.ctrl.refresh()
      self.assertEqual(write.call_count, 12)
      self.assertTrue(all("p4" not in call.args[1] for call in write.call_args_list))

  def test_feedback_and_timeout(self):
    for _ in range(10):
      self.assertEqual(self.tick(100), (50, []))
    self.assertEqual(self.tick(100), (80, [1]))
    for _ in range(4):
      self.assertEqual(self.tick(100, 51), (80, []))
    self.assertEqual(self.tick(100, 51), (80, [1]))
    for _ in range(18):
      self.assertEqual(self.tick(100, 51)[1], [])
    self.assertTrue(self.ctrl.sync_fault)
    self.assertEqual(self.ctrl.row["state"], "blocked")
    self.assertEqual(self.ctrl.cap, 51.)  # first step acknowledged, second timed out

  def test_auto_sync_steps_and_recomputes_on_road_limit_changes(self):
    self.cfg.update(source=3, offset=10, maximum=130, mode=2, sync=True)
    speed = 50
    queued = 0
    steps = []
    # Limit + offset: 50+10=60, 70+10=80, 40+10=50. Every transition must
    # use single +1/-1 wheel steps, including the matching own-wheel echo.
    for limit, expected in ((50, 60), (70, 80), (40, 50)):
      for _ in range(800):
        tick = 63 if queued < 0 else queued
        if queued:
          speed += queued
          queued = 0
        cap, ticks = self.tick(limit, speed, tick)
        if ticks:
          self.assertIn(ticks, ([1], [63]))
          queued = 1 if ticks == [1] else -1
          steps.append(queued)
        if cap == expected and speed == expected and self.ctrl.pending is None:
          break
      else:
        self.fail(f"did not reach {limit}+10={expected} from {speed}")
      self.assertFalse(self.ctrl.policy.manual)
      self.assertFalse(self.ctrl.sync_fault)
      self.assertIsNone(self.ctrl.pending)
    self.assertEqual(steps.count(1), 30)
    self.assertEqual(steps.count(-1), 30)

  def test_auto_sync_applies_offset_above_default_road_ceiling(self):
    self.cfg.update(source=3, offset=10, maximum=120, mode=2, sync=True)
    speed = 120
    queued = 0
    steps = []
    for _ in range(800):
      tick = 63 if queued < 0 else queued
      if queued:
        speed += queued
        queued = 0
      cap, ticks = self.tick(120, speed, tick)
      if ticks:
        self.assertIn(ticks, ([1], [63]))
        queued = 1 if ticks == [1] else -1
        steps.append(queued)
      if cap == 130 and speed == 130 and self.ctrl.pending is None:
        break
    else:
      self.fail(f"did not raise a 120 km/h road with +10 offset to 130 (at {speed})")
    self.assertEqual(130., cap)
    self.assertEqual(steps.count(1), 10)
    self.assertFalse(self.ctrl.policy.manual)
    self.assertFalse(self.ctrl.sync_fault)

  def test_auto_gate_needs_feedback_for_new_road_target(self):
    self.cfg.update(source=3, offset=10, maximum=120, mode=2, sync=True)

    def drive(limit, speed, target):
      queued = 0
      for _ in range(1200):
        tick = 63 if queued < 0 else queued
        if queued:
          speed += queued
          queued = 0
        cap, ticks = self.tick(limit, speed, tick)
        if ticks:
          self.assertIn(ticks, ([1], [63]))
          queued = 1 if ticks == [1] else -1
        if cap == target and speed == target and self.ctrl.pending is None:
          return speed
      self.fail(f"did not reach {target} from {speed}")

    # OP engage: first step is sent without the planner following, then the
    # acknowledgement enables the planner for the same target.
    speed = 120
    queued = 0
    first_engage = None
    for _ in range(1200):
      tick = 63 if queued < 0 else queued
      if queued:
        speed += queued
        queued = 0
      cap, ticks = self.tick(120, speed, tick)
      if ticks:
        if first_engage is None:
          first_engage = self.ctrl.automatic_setting
        queued = 1 if ticks == [1] else -1
      if cap == 130 and speed == 130 and self.ctrl.pending is None:
        break
    else:
      self.fail("OP engage did not reach 130")
    self.assertIsNotNone(first_engage)
    self.assertFalse(first_engage)

    drive(100, 130, 110)
    # A higher road target must not reuse the old target's feedback until a
    # wheel step for 130 is actually acknowledged.
    speed = 110
    queued = 0
    first_up = None
    for _ in range(1200):
      tick = 63 if queued < 0 else queued
      if queued:
        speed += queued
        queued = 0
      cap, ticks = self.tick(120, speed, tick)
      if ticks and first_up is None:
        first_up = self.ctrl.automatic_setting
      if ticks:
        queued = 1 if ticks == [1] else -1
      if cap == 130 and speed == 130 and self.ctrl.pending is None:
        break
    else:
      self.fail("road limit increase did not reach 130")
    self.assertIsNotNone(first_up)
    self.assertFalse(first_up)

  def test_auto_sync_starts_below_30_and_follows_low_limits(self):
    self.cfg.update(source=3, offset=0, maximum=130, mode=2, sync=True)
    speed = 28
    queued = 0
    steps = []
    # 28 -> 20 then 20 -> 30. The old 30 km/h setpoint floor blocked both
    # directions; the only lower bound should be the valid 5 km/h limit floor.
    for limit, expected in ((20, 20), (30, 30)):
      for _ in range(800):
        tick = 63 if queued < 0 else queued
        if queued:
          speed += queued
          queued = 0
        cap, ticks = self.tick(limit, speed, tick)
        if ticks:
          self.assertIn(ticks, ([1], [63]))
          queued = 1 if ticks == [1] else -1
          steps.append(queued)
        if cap == expected and speed == expected and self.ctrl.pending is None:
          break
      else:
        self.fail(f"did not reach {expected} from {speed}")
      self.assertFalse(self.ctrl.policy.manual)
      self.assertFalse(self.ctrl.sync_fault)
    self.assertEqual(steps.count(-1), 8)
    self.assertEqual(steps.count(1), 10)

  def test_auto_step_status_is_published_for_hud(self):
    self.cfg.update(source=3, offset=0, maximum=130, mode=2, sync=True)
    for _ in range(20):
      cap, ticks = self.tick(40, 28)
      if ticks:
        self.assertEqual(ticks, [1])
        break
    else:
      self.fail("did not send the first upward step below 30 km/h")
    self.assertEqual(self.ctrl.step_state, "pending")
    self.assertEqual(self.ctrl.step_kph, 29)
    self.assertFalse(self.ctrl.automatic_setting)
    self.tick(40, 29, tick=1)
    row = self.ctrl.row
    self.assertEqual(row["step_direction"], 1)
    self.assertEqual(row["step_kph"], 29)
    self.assertEqual(row["step_state"], "confirmed")
    self.assertGreater(row["step_ns"], 0)
    self.assertTrue(self.ctrl.automatic_setting)

  def test_maximum_caps_base_limit_before_offset(self):
    self.cfg.update(source=3, offset=10, maximum=55)
    for _ in range(15):
      cap, _ = self.tick(70, 40)
    # A 70 km/h sign is capped at the 55 km/h road-limit ceiling, then the
    # requested +10 offset is applied, yielding 65 rather than 55.
    self.assertEqual(cap, 65.)
    self.assertEqual(self.ctrl.row["effective_limit"], 65)
    self.assertEqual(self.ctrl.row["target"], 65)
    self.assertEqual(self.ctrl.row["limit"], 70)
    self.assertEqual(self.ctrl.row["offset"], 10)

  def test_timeout_and_late_feedback_preserve_lower_caps(self):
    for i in range(20):
      cap, ticks = self.tick(40, 80)
      self.assertEqual(ticks, [63] if i == 5 else [])
    self.assertTrue(self.ctrl.sync_fault)
    # Auto is disabled, but the driver's new stock setpoint still mirrors to C4.
    self.assertEqual(self.tick(40, 79), (79., []))
    for _ in range(8):
      cap, ticks = self.tick(30, 79)
      self.assertFalse(ticks)
    self.assertEqual(cap, 30.)
    for _ in range(15):
      self.assertEqual(self.tick(70, 79), (30., []))
    self.assertEqual(self.tick(70, 78, 63), (78., []))
    self.assertEqual(self.ctrl.row["state"], "manual")
    self.cc.enabled = False
    self.tick()
    self.assertFalse(self.ctrl.sync_fault)

  def test_wrong_direction_feedback_stops_auto_but_mirrors_stock(self):
    for _ in range(6):
      self.tick(40, 80)
    self.assertEqual(self.tick(40, 81), (81., []))
    self.assertTrue(self.ctrl.sync_fault)

  def test_down_and_manual(self):
    self.cfg["mode"] = 1
    for _ in range(5):
      self.tick(40)
    self.assertEqual(self.tick(40), (40, [63]))
    self.assertEqual(self.tick(40, 51, 1), (51, []))
    self.assertEqual(self.ctrl.row["state"], "manual")

  def test_confirm(self):
    self.cfg["mode"] = 3
    for _ in range(15):
      self.assertEqual(self.tick(confirm="old"), (50, []))
    self.assertEqual(self.tick(confirm=self.ctrl.row["token"]), (80, [1]))

  def test_guards(self):
    for guard in ("lateral", "gas", "brake", "cancel", "sync", "inactive", "stock", "stale", "decel"):
      with self.subTest(guard=guard):
        self.ctrl.reset()
        self.cs.gasPressed, self.cs.brakePressed = guard == "gas", guard == "brake"
        self.cc.cruiseControl.cancel = guard == "cancel"
        self.cc.longActive = guard != "inactive"
        self.cc.actuators.accel = -1 if guard == "decel" else 0
        self.sm.valid["carControl"] = guard != "stale"
        self.cfg["sync"] = guard != "sync"
        for _ in range(20):
          self.assertFalse(self.tick(lateral=guard == "lateral", control=guard != "stock")[1])

  def test_no_panda_no_wheel_still_limits(self):
    ps = self.sm["pandaStates"][0]
    for state in ("bus", "firmware", "offline", "locked"):
      with self.subTest(state=state):
        self.ctrl.reset()
        self.ctrl.has_bus = state != "bus"
        ps.teslaWheelConfigured = state != "firmware"
        self.sm.valid["pandaStates"] = state != "offline"
        ps.controlsAllowedLongitudinal = state != "locked"
        for _ in range(12):
          cap, ticks = self.tick(40, 80)
          self.assertFalse(ticks)
        self.assertEqual(cap, 40)
        self.assertEqual(self.ctrl.row["sync_state"], state)

  def test_up_requires_fresh_planner_and_panda(self):
    for ceiling in (40., float("nan"), 130.):
      self.sm["longitudinalPlanSP"].roadSpeedCeilingKph = ceiling
      self.sm.valid["longitudinalPlanSP"] = ceiling != 130.
      for _ in range(15):
        self.assertFalse(self.tick()[1])
      self.assertEqual(self.ctrl.row["sync_state"], "limited")
    self.sm.valid["longitudinalPlanSP"] = True
    self.assertEqual(self.tick()[1], [1])
    self.tick()
    self.assertEqual(self.ctrl.row["sync_state"], "pending")
    self.sm["pandaStates"][0].safetyTxBlocked += 1
    self.assertEqual(self.tick(), (50., []))
    self.assertEqual(self.ctrl.row["sync_state"], "fault")

  def test_short_notice(self):
    row = {"preview_ready": True, "effective_limit": 30, "state": "ahead", "source": "ahead", "conflict": False, "ahead": 30, "target": 30, "speed_kph": 130., "distance": 450.}
    self.assertTrue(road.short_notice(row, True, self.cfg))
    for change in ({"distance": 900.}, {"conflict": True}, {"preview_ready": False}, {"speed_kph": 30.}):
      self.assertFalse(road.short_notice(row | change, True, self.cfg))
    msg = dict(row, ns=self.now, warning=True)
    self.assertEqual(road.warning_limit(msg, self.now), 30)
    self.assertIsNone(road.warning_limit(msg, self.now + 400_000_001))

  def test_p4_disconnect_and_reconnect_do_not_change_control(self):
    def replay(connected):
      ctrl = TestRoadControl()
      ctrl.setUp()
      ctrl.ctrl.settings = ctrl.cfg, {}, ctrl.now
      seen, trace = [], []
      with (patch.object(road, "config", return_value=ctrl.cfg), patch.object(road, "write") as write,
            patch.object(road, "read") as read):
        for i in range(60):
          sample = {"ns": ctrl.now, "map_kph": 120} if connected and (i < 10 or i >= 35) else {}
          read.return_value = sample
          with patch("time.monotonic_ns", return_value=ctrl.now):
            ctrl.ctrl.refresh()
          if write.called:
            seen.append("p4" in write.call_args.args[1])
          cap, ticks = ctrl.tick(40 if i < 25 else 80, speed=50 if i <= 5 else 49)
          trace.append((cap, ticks, ctrl.ctrl.row["sync_state"]))
      return trace, seen

    without, absent = replay(False)
    reconnect, seen = replay(True)
    self.assertFalse(any(absent))
    self.assertTrue(seen and not any(seen))
    self.assertEqual(without, reconnect)
    self.assertEqual(without[5][:2], (40, [63]))

  def test_panda_firmware_matrix(self):
    for field, value, state in (("teslaCapabilitiesKnown", False, "unknown"), ("teslaLongConfigured", False, "no_long"),
                                ("safetyParam", 0, "mode"), ("safetyModel", "noOutput", "mode"),
                                ("faultStatus", "faultTemp", "locked"), ("powerSaveEnabled", True, "locked"),
                                ("nmiReset", True, "locked"), ("hardfaultReset", True, "locked")):
      with self.subTest(field=field), patch.object(self.sm["pandaStates"][0], field, value):
        self.ctrl.reset()
        for _ in range(15):
          self.assertFalse(self.tick()[1])
        self.assertEqual(self.ctrl.row["sync_state"], state)

  def test_losing_capability_with_pending_tick_blocks_retry(self):
    for _ in range(11):
      self.tick()
    self.assertIsNotNone(self.ctrl.pending)
    self.sm["pandaStates"][0].teslaCapabilitiesKnown = False
    self.tick()
    self.sm["pandaStates"][0].teslaCapabilitiesKnown = True
    for _ in range(15):
      self.assertFalse(self.tick()[1])
    self.assertTrue(self.ctrl.sync_fault)

  def test_hold_across_temporary_inhibits(self):
    self.tick()
    self.tick(speed=51, tick=1)
    for latch in ("brake", "lateral", "standby", "cancel", "lost"):
      self.cs.brakePressed = latch == "brake"
      self.cc.longActive = latch != "standby"
      self.cc.cruiseControl.cancel = latch == "cancel"
      self.tick(limit=0 if latch == "lost" else 80, speed=51, lateral=latch == "lateral")
      self.assertTrue(self.ctrl.policy.manual)
    for _ in range(20):
      self.assertEqual(self.tick(speed=51), (51., []))
    self.assertEqual(self.ctrl.row["state"], "manual")

  def test_split_feedback_recovers_without_retry(self):
    for _ in range(11):
      self.tick()
    for _ in range(3):
      self.assertFalse(self.tick(speed=51, stock=50)[1])
      self.assertEqual(self.ctrl.feedback_status, "partial")
    self.assertFalse(self.tick(speed=51)[1])
    self.assertEqual(self.ctrl.feedback_status, "recovered")
    self.assertFalse(self.ctrl.sync_fault or self.ctrl.policy.manual)

  def test_split_feedback_timeout_never_retransmits(self):
    for _ in range(11):
      self.tick()
    for _ in range(15):
      self.assertFalse(self.tick(speed=51, stock=50)[1])
    self.assertEqual(self.ctrl.feedback_status, "timeout")
    for _ in range(30):
      self.assertFalse(self.tick(speed=51)[1])
    self.assertTrue(self.ctrl.sync_fault)

  def test_engage_sync_waits_for_braking_to_end(self):
    self.cfg = dict(road.DEFAULTS, enabled=True, offset=5)
    self.ctrl.reset()
    self.cc.actuators.accel = -0.1
    for _ in range(11):
      self.assertFalse(self.tick(limit=80, speed=50)[1])
    self.cc.actuators.accel = 0.
    self.assertEqual(self.tick(limit=80, speed=50), (85, [1]))

  def test_no_persistent_sla_override(self):
    from unittest.mock import MagicMock
    params = MagicMock()
    with patch("openpilot.cereal.messaging.SubMaster"), patch.object(road, "config", return_value=self.cfg), \
         patch("openpilot.selfdrive.controls.lib.tesla_custom_config.set_level") as set_level:
      for mode in (0, 1, 2, 3):
        params.get.return_value = mode
        RoadSpeed(NS(flags=0), params)
    set_level.assert_not_called()
    params.put.assert_not_called()

  def test_manual_increase_without_p4_follows_car(self):
    self.cfg.update(source=3, maximum=130, offset=10)
    for _ in range(20):
      self.tick(40, 50)
    for speed in range(55, 91, 5):
      self.assertEqual(self.tick(40, speed, 1), (speed, []))
    self.assertTrue(self.ctrl.policy.manual)

  def test_manual_increase_unknown_panda_without_p4_follows_car(self):
    self.cfg.update(source=3, maximum=130, offset=10)
    self.sm['pandaStates'][0].teslaCapabilitiesKnown = False
    for i in range(40):
      self.tick(40, 50)
    for i in range(40):
      self.assertEqual(self.tick(40, 90, int(i == 0)), (90., []))
