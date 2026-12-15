import unittest

from openpilot.sunnypilot.selfdrive.controls.lib.tesla_lead_brake_anticipation import (
  LEAD_BRAKE_A_MAX, LEAD_BRAKE_A_MIN, LEAD_BRAKE_CONFIRM_S, LEAD_BRAKE_JERK,
  TeslaLeadBrakeAnticipationController,
)


class FakeParams:
  def __init__(self, enabled=True):
    self.enabled = enabled

  def get_bool(self, key):
    assert key == "TeslaLeadBrakeAnticipation"
    return self.enabled


class TestTeslaLeadBrakeAnticipationController(unittest.TestCase):
  def setUp(self):
    self.params = FakeParams()
    self.controller = TeslaLeadBrakeAnticipationController(self.params)
    self.controller._refresh_config = lambda: None

  def update(self, **kwargs):
    values = dict(v_ego=20.0, engaged=True, sensors_valid=True, gas_pressed=False,
                  lead_present=True, d_rel=35.0, v_rel=-0.5, a_lead=-1.5,
                  lead_prob=0.9, stock_fcw=False, force_decel=False, dt=0.05)
    values.update(kwargs)
    return self.controller.update(**values)

  def confirm(self):
    for _ in range(round(LEAD_BRAKE_CONFIRM_S / 0.05) + 1):
      result = self.update()
    return result

  def test_disabled_by_default(self):
    self.params.enabled = False
    self.controller._enabled = False
    self.assertEqual(self.update(), (False, 0.0))

  def test_requires_sustained_reliable_lead_braking(self):
    self.assertEqual(self.update(a_lead=-0.5), (False, 0.0))
    self.assertEqual(self.update(lead_prob=0.3), (False, 0.0))
    active, accel = self.confirm()
    self.assertTrue(active)
    self.assertLess(accel, 0.0)
    self.assertGreaterEqual(accel, LEAD_BRAKE_A_MIN)
    self.assertLessEqual(accel, LEAD_BRAKE_A_MAX)

  def test_jerk_is_limited(self):
    self.confirm()
    previous = self.controller._a_cmd
    active, accel = self.update()
    self.assertTrue(active)
    self.assertLessEqual(abs(accel - previous), LEAD_BRAKE_JERK * 0.05 + 1e-6)

  def test_no_prebrake_when_lead_is_clearly_pulling_away(self):
    active, accel = self.update(v_rel=1.0)
    self.assertFalse(active)
    self.assertEqual(accel, 0.0)

  def test_low_speed_or_invalid_range_does_not_trigger(self):
    self.assertEqual(self.update(v_ego=4.0), (False, 0.0))
    self.assertEqual(self.update(d_rel=5.0), (False, 0.0))
    self.assertEqual(self.update(d_rel=70.0), (False, 0.0))

  def test_driver_override_invalid_sensors_fcw_and_force_decel_reset(self):
    self.confirm()
    for override in ({"gas_pressed": True}, {"sensors_valid": False},
                     {"stock_fcw": True}, {"force_decel": True}, {"engaged": False}):
      active, accel = self.update(**override)
      self.assertFalse(active)
      self.assertEqual(accel, 0.0)

  def test_release_uses_jerk_limited_unwind(self):
    self.confirm()
    previous = self.controller._a_cmd
    active, accel = self.update(a_lead=-0.2)
    self.assertTrue(active)
    self.assertEqual(accel, previous)  # release debounce holds, not deepens, the brake
    for _ in range(5):
      active, accel = self.update(a_lead=-0.2)
    self.assertGreaterEqual(accel, previous)
    self.assertLessEqual(accel - previous, LEAD_BRAKE_JERK * 0.05 + 1e-6)

  def test_no_lead_immediately_cancels(self):
    self.confirm()
    self.assertEqual(self.update(lead_present=False), (False, 0.0))


if __name__ == "__main__":
  unittest.main()
