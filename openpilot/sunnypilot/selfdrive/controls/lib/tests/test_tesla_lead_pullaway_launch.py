import unittest

from openpilot.sunnypilot.selfdrive.controls.lib.tesla_lead_pullaway_launch import (
  LAUNCH_A_MAX, LAUNCH_JERK, LAUNCH_RELEASE_JERK, LEAD_CONFIRM_S,
  TeslaLeadPullawayLaunchController,
)


class FakeParams:
  def __init__(self, enabled=True):
    self.enabled = enabled

  def get_bool(self, key):
    return self.enabled


class TestTeslaLeadPullawayLaunchController(unittest.TestCase):
  def setUp(self):
    self.params = FakeParams()
    self.controller = TeslaLeadPullawayLaunchController(self.params)

  def update(self, **kwargs):
    values = dict(v_ego=2.0, engaged=True, sensors_valid=True, gas_pressed=False,
                  red_light_blocking=False, lead_present=True, d_rel=5.0,
                  v_lead=2.0, v_rel=0.8, mpc_a=0.5, mpc_should_stop=False,
                  e2e_a=0.0, e2e_should_stop=False, dt=0.05)
    values.update(kwargs)
    return self.controller.update(**values)

  def confirm(self):
    for _ in range(round(LEAD_CONFIRM_S / 0.05) + 1):
      result = self.update()
    return result

  def test_disabled_by_default(self):
    self.params.enabled = False
    self.assertEqual(self.update(), (False, 0.0))

  def test_requires_confirmed_departing_lead(self):
    self.assertEqual(self.update(v_rel=0.1), (False, 0.0))
    active, accel = self.confirm()
    self.assertTrue(active)
    self.assertGreater(accel, 0.0)

  def test_launch_acceleration_ramps_up_without_step(self):
    active, accel = self.confirm()
    self.assertTrue(active)
    self.assertLessEqual(accel, LAUNCH_JERK * 0.05 + 1e-6)
    previous = accel
    active, accel = self.update()
    self.assertTrue(active)
    self.assertLessEqual(accel - previous, LAUNCH_JERK * 0.05 + 1e-6)
    for _ in range(100):
      active, accel = self.update()
    self.assertTrue(active)
    self.assertLessEqual(accel, LAUNCH_A_MAX)

  def test_natural_pullaway_end_releases_acceleration_smoothly(self):
    self.confirm()
    for _ in range(8):
      _, previous = self.update()
    active, accel = self.update(v_rel=0.2)
    self.assertTrue(active)
    self.assertLess(accel, previous)
    self.assertLessEqual(previous - accel, LAUNCH_RELEASE_JERK * 0.05 + 1e-6)

  def test_rearm_waits_until_pullaway_condition_ends(self):
    self.confirm()
    for _ in range(8):
      self.update()
    self.update(v_rel=0.2)
    for _ in range(100):
      active, _ = self.update(v_rel=0.2)
    self.assertFalse(active)
    self.assertEqual(self.update(v_rel=0.8), (False, 0.0))
    self.update(v_rel=0.1)
    active, accel = self.confirm()
    self.assertTrue(active)
    self.assertGreater(accel, 0.0)

  def test_red_light_or_e2e_stop_blocks_launch(self):
    self.assertEqual(self.update(red_light_blocking=True), (False, 0.0))
    self.assertEqual(self.update(e2e_should_stop=True), (False, 0.0))

  def test_mpc_stop_or_negative_accel_blocks_launch(self):
    self.assertEqual(self.update(mpc_should_stop=True), (False, 0.0))
    self.assertEqual(self.update(mpc_a=0.0), (False, 0.0))

  def test_any_e2e_braking_request_immediately_cancels_launch(self):
    self.confirm()
    self.assertEqual(self.update(e2e_a=-0.1), (False, 0.0))

  def test_gas_or_invalid_sensors_blocks_launch(self):
    self.assertEqual(self.update(gas_pressed=True), (False, 0.0))
    self.assertEqual(self.update(sensors_valid=False), (False, 0.0))

  def test_closing_gap_cancels_immediately(self):
    self.confirm()
    self.assertEqual(self.update(v_rel=-0.2), (False, 0.0))
    self.assertEqual(self.controller._a_cmd, 0.0)

  def test_fcw_and_force_decel_block_launch(self):
    self.assertEqual(self.update(stock_fcw=True), (False, 0.0))
    self.assertEqual(self.update(force_decel=True), (False, 0.0))


if __name__ == "__main__":
  unittest.main()
