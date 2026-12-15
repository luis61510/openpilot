from types import SimpleNamespace

from openpilot.common.test import OpenpilotTestCase
from openpilot.sunnypilot.selfdrive.controls.lib.tesla_visual_radar_side_avoidance import (
  OBS_AVOID_RAMP_RATE,
  OBS_MAX_CURV_BIAS,
  TeslaVisualRadarSideAvoidance,
)


def boundary(y, x=None):
  return SimpleNamespace(y=y, x=x if x is not None else [0.0] * len(y))


def model_with_clearance(left_y=-2.2, right_y=2.2):
  return SimpleNamespace(
    leadsV3=[],
    laneLines=[boundary([0.0]), boundary([left_y]), boundary([right_y]), boundary([0.0])],
    laneLineProbs=[0.0, 0.9, 0.9, 0.0],
    roadEdges=[boundary([-4.0]), boundary([4.0])],
    roadEdgeStds=[0.2, 0.2],
  )


class TestTeslaVisualRadarSideAvoidance(OpenpilotTestCase):
  def setup_method(self):
    self.controller = TeslaVisualRadarSideAvoidance()
    self.car_state = SimpleNamespace(
      vEgo=12.0,  # 43.2 km/h
      leftBlinker=False, rightBlinker=False, steeringPressed=False,
      leftBlindspot=False, rightBlindspot=False,
    )
    self.model = model_with_clearance()
    self.radar = SimpleNamespace(leadOne=SimpleNamespace(
      status=True, dRel=24.0, yRel=-1.0, vRel=-2.0,
    ))

  def update(self, **overrides):
    args = {
      "car_state": self.car_state,
      "model_v2": self.model,
      "radar_state": self.radar,
      "lat_active": True,
      "lane_change_active": False,
      "base_curvature": 0.0,
      "enabled": True,
      "dt": 0.01,
    }
    args.update(overrides)
    return self.controller.update(**args)

  def test_radar_obstacle_on_right_offsets_left(self):
    result = self.update(dt=1.0)
    assert 0.0 < result <= OBS_MAX_CURV_BIAS

  def test_radar_obstacle_on_left_offsets_right(self):
    self.radar.leadOne.yRel = 1.0
    result = self.update(dt=1.0)
    assert -OBS_MAX_CURV_BIAS <= result < 0.0

  def test_vision_lead_used_when_radar_lead_absent(self):
    self.radar.leadOne.status = False
    self.model.leadsV3 = [SimpleNamespace(prob=0.8, x=[22.0], y=[-1.1], v=[8.0])]
    result = self.update(dt=1.0)
    assert result > 0.0

  def test_no_offset_when_escape_clearance_is_insufficient(self):
    self.model = model_with_clearance(left_y=-1.30, right_y=2.2)
    assert self.update(dt=1.0) == 0.0

  def test_no_offset_when_obstacle_is_not_slow_or_not_sideways(self):
    self.radar.leadOne.vRel = 0.0
    self.radar.leadOne.yRel = -0.2
    assert self.update(dt=1.0) == 0.0

  def test_blindspot_blocks_only_the_occupied_escape_side(self):
    # Obstacle is on the right, so the planned escape is left.
    self.car_state.leftBlindspot = True
    assert self.update(dt=1.0) == 0.0
    self.controller.reset()

    # A right-side BSM does not block an escape to the clear left side.
    self.car_state.leftBlindspot = False
    self.car_state.rightBlindspot = True
    assert self.update(dt=1.0) > 0.0

    # If BSM appears on the side of an existing offset, that offset is cleared immediately.
    self.controller.reset()
    self.car_state.rightBlindspot = False
    self.update(dt=0.2)
    assert self.controller._bias > 0.0
    self.car_state.leftBlindspot = True
    assert self.update(dt=0.01) == 0.0
    assert self.controller._bias == 0.0

    # Reverse the obstacle: now the escape is right and right BSM must veto it.
    self.controller.reset()
    self.radar.leadOne.yRel = 1.0
    assert self.update(dt=1.0) == 0.0

    self.car_state.rightBlindspot = False
    self.car_state.steeringPressed = True
    assert self.update(dt=1.0) == 0.0

  def test_lane_change_and_blinker_veto_offset(self):
    assert self.update(lane_change_active=True, dt=1.0) == 0.0
    self.car_state.leftBlinker = True
    assert self.update(dt=1.0) == 0.0

  def test_speed_window_and_curve_guard(self):
    self.car_state.vEgo = 5.0
    assert self.update(dt=1.0) == 0.0
    self.car_state.vEgo = 12.0
    assert self.update(base_curvature=0.005, dt=1.0) == 0.0

  def test_bias_ramps_and_disabled_resets(self):
    first = self.update(dt=0.1)
    assert 0.0 < first <= OBS_AVOID_RAMP_RATE * 0.1
    second = self.update(dt=0.1)
    assert second > first
    assert self.update(enabled=False) == 0.0

  def test_invalid_model_resets(self):
    self.update(dt=1.0)
    assert self.update(model_v2=None) == 0.0
