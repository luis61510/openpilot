from openpilot.common.test import OpenpilotTestCase
from openpilot.sunnypilot.selfdrive.controls.lib.tesla_highway_blindspot import (
  SIDE_AVOID_CURV_BIAS,
  TeslaHighwayBlindspotAvoidance,
)


class TestTeslaHighwayBlindspotAvoidance(OpenpilotTestCase):
  def setup_method(self):
    self.controller = TeslaHighwayBlindspotAvoidance()
    self.kwargs = {
      "v_ego": 25.0,  # 90 km/h
      "left_blindspot": False,
      "right_blindspot": False,
      "left_blinker": False,
      "right_blinker": False,
      "steering_pressed": False,
      "lane_change_active": False,
      "lat_active": True,
      "base_curvature": 0.0,
      "enabled": True,
      "dt": 0.01,
    }

  def update(self, **overrides):
    return self.controller.update(**(self.kwargs | overrides))

  def test_left_blindspot_nudges_right(self):
    result = self.update(left_blindspot=True, dt=1.0)
    assert result == -SIDE_AVOID_CURV_BIAS

  def test_right_blindspot_nudges_left(self):
    result = self.update(right_blindspot=True, dt=1.0)
    assert result == SIDE_AVOID_CURV_BIAS

  def test_no_offset_below_highway_threshold(self):
    result = self.update(v_ego=16.0, left_blindspot=True, dt=1.0)  # 57.6 km/h
    assert result == 0.0

  def test_no_offset_when_both_blindspots_active(self):
    result = self.update(left_blindspot=True, right_blindspot=True, dt=1.0)
    assert result == 0.0

  def test_no_offset_during_lane_change_or_driver_input(self):
    assert self.update(left_blindspot=True, lane_change_active=True, dt=1.0) == 0.0
    self.controller.reset()
    assert self.update(right_blindspot=True, steering_pressed=True, dt=1.0) == 0.0

  def test_no_offset_with_blinker_or_tight_curve(self):
    assert self.update(left_blindspot=True, left_blinker=True, dt=1.0) == 0.0
    self.controller.reset()
    assert self.update(right_blindspot=True, base_curvature=0.005, dt=1.0) == 0.0

  def test_bias_ramps_in_and_out(self):
    first = self.update(left_blindspot=True, dt=0.1)
    assert -SIDE_AVOID_CURV_BIAS < first < 0.0
    second = self.update(left_blindspot=True, dt=0.1)
    assert second < first
    released = self.update(dt=0.1)
    assert second < released < 0.0

  def test_disabled_or_inactive_resets_immediately(self):
    self.update(right_blindspot=True, dt=1.0)
    assert self.update(right_blindspot=True, enabled=False, dt=0.01) == 0.0
    self.update(left_blindspot=True, dt=1.0)
    assert self.update(left_blindspot=True, lat_active=False, dt=0.01) == 0.0
