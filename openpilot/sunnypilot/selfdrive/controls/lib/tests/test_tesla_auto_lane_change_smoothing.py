import unittest

from openpilot.cereal import log
from openpilot.sunnypilot.selfdrive.controls.lib.tesla_auto_lane_change_smoothing import (
  HIGHWAY_JERK_FACTOR, TeslaAutoLaneChangeSmoothing, limit_curvature_rate,
)


class TestTeslaAutoLaneChangeSmoothing(unittest.TestCase):
  def setUp(self):
    self.controller = TeslaAutoLaneChangeSmoothing()

  def update(self, speed_kph, state=log.LaneChangeState.off,
             direction=log.LaneChangeDirection.left, enabled=True,
             lat_active=True, new_curvature=0.01, previous_curvature=0.0, dt=0.01):
    return self.controller.update(speed_kph / 3.6, state, direction, lat_active,
                                  enabled, new_curvature, previous_curvature, dt)

  def test_city_keeps_stock_jerk(self):
    self.assertEqual(self.update(50), 1.0)

  def test_highway_selects_smooth_factor(self):
    factor = self.update(80, log.LaneChangeState.laneChangeStarting)
    self.assertAlmostEqual(factor, HIGHWAY_JERK_FACTOR)

  def test_hysteresis(self):
    self.update(80)
    self.update(70)
    self.assertTrue(self.controller._highway)
    self.update(64)
    self.assertFalse(self.controller._highway)

  def test_speed_tier_is_held_during_maneuver(self):
    self.update(80, log.LaneChangeState.laneChangeStarting)
    self.update(50, log.LaneChangeState.laneChangeStarting)
    self.assertTrue(self.controller._highway)

  def test_release_tapers_to_stock(self):
    self.update(80, log.LaneChangeState.laneChangeStarting)
    factor = self.update(80, log.LaneChangeState.off, dt=1.0)
    self.assertGreater(factor, HIGHWAY_JERK_FACTOR)
    self.assertLess(factor, 1.0)

  def test_unwind_allows_more_jerk_than_entry(self):
    entry = self.update(80, log.LaneChangeState.laneChangeStarting)
    unwind = self.update(80, log.LaneChangeState.laneChangeFinishing,
                         new_curvature=-0.01, previous_curvature=0.0)
    self.assertGreaterEqual(unwind, entry)

  def test_disabled_resets(self):
    self.update(80, log.LaneChangeState.laneChangeStarting)
    self.assertEqual(self.update(80, enabled=False), 1.0)
    self.assertFalse(self.controller._highway)

  def test_curvature_rate_cap(self):
    limited = limit_curvature_rate(20.0, 0.0, 1.0, 0.15, dt=0.01)
    self.assertAlmostEqual(limited, 5.0 * 0.15 / 400.0 * 0.01)


if __name__ == "__main__":
  unittest.main()
