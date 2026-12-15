import unittest

from openpilot.sunnypilot.selfdrive.controls.lib.tesla_stock_fcw_assist import (
  FCW_A_CMD, FCW_HOLD_S, FCW_JERK, FCW_MIN_V_EGO, TeslaStockFcwAssistController,
)


class FakeParams:
  def __init__(self, enabled=True):
    self.enabled = enabled

  def get_bool(self, key):
    return self.enabled


class TestTeslaStockFcwAssistController(unittest.TestCase):
  def setUp(self):
    self.params = FakeParams()
    self.controller = TeslaStockFcwAssistController(self.params)

  def update(self, *, speed=10.0, engaged=True, gas=False, fcw=False, dt=0.05):
    return self.controller.update(speed, engaged, gas, fcw, dt)

  def test_stock_fcw_starts_braking_with_jerk_limit(self):
    active, accel = self.update(fcw=True)
    self.assertTrue(active)
    self.assertAlmostEqual(accel, -FCW_JERK * 0.05)

  def test_braking_is_capped_at_target(self):
    for _ in range(100):
      active, accel = self.update(fcw=True)
    self.assertTrue(active)
    self.assertEqual(accel, FCW_A_CMD)

  def test_warning_holds_for_oem_window(self):
    self.update(fcw=True)
    self.update(fcw=False, dt=FCW_HOLD_S - 0.05)
    self.assertGreater(self.controller._hold_timer, 0.0)

  def test_release_is_jerk_limited(self):
    for _ in range(30):
      self.update(fcw=True)
    before = self.controller._a_cmd
    self.update(fcw=False, dt=FCW_HOLD_S)
    self.assertAlmostEqual(self.controller._a_cmd, before)
    self.update(fcw=False, dt=0.05)
    self.assertGreater(self.controller._a_cmd, before)
    self.assertLessEqual(self.controller._a_cmd - before, FCW_JERK * 0.05 + 1e-6)

  def test_gas_override_resets_assist(self):
    self.update(fcw=True)
    self.assertEqual(self.update(gas=True), (False, 0.0))
    self.assertEqual(self.controller._a_cmd, 0.0)

  def test_disengaged_or_disabled_resets_assist(self):
    self.update(fcw=True)
    self.assertEqual(self.update(engaged=False), (False, 0.0))
    self.params.enabled = False
    self.assertEqual(self.update(fcw=True), (False, 0.0))

  def test_low_speed_does_not_apply_assist(self):
    self.assertEqual(self.update(speed=FCW_MIN_V_EGO - 0.1, fcw=True), (False, 0.0))


if __name__ == "__main__":
  unittest.main()
