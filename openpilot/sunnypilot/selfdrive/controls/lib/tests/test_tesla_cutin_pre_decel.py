from openpilot.common.test import OpenpilotTestCase
from openpilot.sunnypilot.selfdrive.controls.lib.tesla_cutin_pre_decel import (
  CUTIN_A_MAX,
  CUTIN_A_MIN,
  CUTIN_JERK,
  TeslaCutInPreDecelController,
)


class FakeParams:
  def __init__(self, enabled=True):
    self.enabled = enabled

  def get_bool(self, key):
    assert key == "TeslaCutInPreDecel"
    return self.enabled


class TestTeslaCutInPreDecel(OpenpilotTestCase):
  def setup_method(self):
    self.params = FakeParams()
    self.controller = TeslaCutInPreDecelController(params=self.params)
    self.controller._refresh_config = lambda: None

  def update(self, **overrides):
    args = {
      "v_ego": 13.0,
      "engaged": True,
      "gas_pressed": False,
      "lead_status": True,
      "d_rel": 24.0,
      "v_rel": -3.0,
      "dt": 0.05,
    }
    args.update(overrides)
    return self.controller.update(**args)

  def test_new_close_approaching_lead_triggers_pre_decel(self):
    active, accel = self.update()
    assert active
    assert -CUTIN_JERK * 0.05 <= accel < 0.0
    for _ in range(10):
      active, accel = self.update()
    assert active
    assert CUTIN_A_MIN <= accel <= CUTIN_A_MAX

  def test_range_jump_triggers_cut_in(self):
    self.update(d_rel=40.0, v_rel=-3.0)
    active, accel = self.update(d_rel=30.0, v_rel=-3.0)
    assert active
    assert accel < 0.0

  def test_existing_lead_without_sudden_cut_in_does_not_trigger(self):
    self.update(d_rel=25.0, v_rel=-0.2)
    active, accel = self.update(d_rel=24.8, v_rel=-0.4)
    assert not active
    assert accel == 0.0

  def test_too_far_too_close_or_not_closing_does_not_trigger(self):
    assert self.update(d_rel=35.0)[0] is False
    self.controller.reset()
    assert self.update(d_rel=3.0)[0] is False
    self.controller.reset()
    assert self.update(v_rel=-0.8)[0] is False

  def test_low_speed_does_not_trigger(self):
    active, accel = self.update(v_ego=2.0)
    assert not active
    assert accel == 0.0

  def test_gas_override_releases_immediately(self):
    self.update()
    active, accel = self.update(gas_pressed=True)
    assert not active
    assert accel == 0.0

  def test_disengaged_releases_immediately(self):
    self.update()
    active, accel = self.update(engaged=False)
    assert not active
    assert accel == 0.0

  def test_disabled_param_prevents_trigger(self):
    self.params.enabled = False
    self.controller._refresh_config = lambda: None
    self.controller._enabled = False
    active, accel = self.update()
    assert not active
    assert accel == 0.0

  def test_window_expires(self):
    self.update()
    for _ in range(40):
      active, accel = self.update()
    assert not active
    assert accel == 0.0
