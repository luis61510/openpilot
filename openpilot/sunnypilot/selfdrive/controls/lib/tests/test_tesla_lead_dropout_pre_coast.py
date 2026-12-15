from openpilot.common.test import OpenpilotTestCase
from openpilot.sunnypilot.selfdrive.controls.lib.tesla_lead_dropout_pre_coast import (
  DROPOUT_A_CMD,
  DROPOUT_JERK,
  TeslaLeadDropoutPreCoastController,
)


class FakeParams:
  def __init__(self, enabled=True):
    self.enabled = enabled

  def get_bool(self, key):
    assert key == "TeslaLeadDropoutPreCoast"
    return self.enabled


class TestTeslaLeadDropoutPreCoast(OpenpilotTestCase):
  def setup_method(self):
    self.params = FakeParams()
    self.controller = TeslaLeadDropoutPreCoastController(params=self.params)
    self.controller._refresh_config = lambda: None

  def update(self, **overrides):
    args = {
      "v_ego": 20.0,
      "engaged": True,
      "gas_pressed": False,
      "lead_status": True,
      "d_rel": 24.0,
      "v_rel": -2.5,
      "e2e_a": -0.4,
      "lead_prob": 0.5,
      "dt": 0.05,
    }
    args.update(overrides)
    return self.controller.update(**args)

  def test_confirmed_approaching_lead_sets_recent_lock_without_braking(self):
    active, accel = self.update()
    assert not active
    assert accel == 0.0
    assert self.controller._recent_approach_timer > 0.0

  def test_dropout_requires_residual_vision_and_e2e_deceleration(self):
    self.update()
    active, accel = self.update(lead_status=False, lead_prob=0.3, e2e_a=-0.3)
    assert active
    assert -DROPOUT_JERK * 0.05 >= accel > DROPOUT_A_CMD

  def test_no_dropout_action_without_vision_probability(self):
    self.update()
    active, accel = self.update(lead_status=False, lead_prob=0.05)
    assert not active
    assert accel == 0.0

  def test_no_dropout_action_without_e2e_deceleration(self):
    self.update()
    active, accel = self.update(lead_status=False, e2e_a=-0.05)
    assert not active
    assert accel == 0.0

  def test_lead_reappearance_cancels_dropout(self):
    self.update()
    self.update(lead_status=False)
    active, accel = self.update(lead_status=True, v_rel=-0.5)
    assert not active
    assert accel == 0.0
    assert self.controller._dropout_timer == 0.0

  def test_gas_or_disengagement_resets(self):
    self.update()
    self.update(lead_status=False)
    active, accel = self.update(lead_status=False, gas_pressed=True)
    assert not active
    assert accel == 0.0
    assert self.controller._recent_approach_timer == 0.0

  def test_disabled_and_low_speed_do_not_trigger(self):
    self.params.enabled = False
    self.controller._enabled = False
    self.update()
    assert self.update(lead_status=False)[0] is False
    self.params.enabled = True
    self.controller._enabled = True
    self.controller.reset()
    self.update(v_ego=2.0)
    assert self.update(v_ego=2.0, lead_status=False)[0] is False

  def test_hold_window_expires(self):
    self.update()
    self.update(lead_status=False)
    for _ in range(62):
      active, accel = self.update(lead_status=False)
    assert not active
    assert accel == 0.0

  def test_jerk_limited_and_bounded(self):
    self.update()
    _, first = self.update(lead_status=False)
    _, second = self.update(lead_status=False)
    assert first >= -DROPOUT_JERK * 0.05
    assert DROPOUT_A_CMD <= second <= first
