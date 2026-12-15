from types import SimpleNamespace

from openpilot.common.realtime import DT_MDL
from openpilot.common.test import OpenpilotTestCase

from openpilot.sunnypilot.selfdrive.controls.lib.tesla_curve_speed import (
  LOOKAHEAD_TIME, MAX_ACCEL_OFFSET, MAX_LAT_ACCEL, MAX_OFFSET_JERK,
  TeslaCurveSpeedController,
)


def model_with_curve(lat_accel: float, t: float = 2.0):
  # roll=0, so v*yaw_rate equals the predicted lateral acceleration.
  return SimpleNamespace(
    position=SimpleNamespace(t=[t]),
    velocity=SimpleNamespace(x=[10.0]),
    orientationRate=SimpleNamespace(z=[lat_accel / 10.0]),
  )


class TestTeslaCurveSpeedController(OpenpilotTestCase):
  def test_curve_engages_with_jerk_limit(self):
    controller = TeslaCurveSpeedController()
    offset = controller.update(model_with_curve(MAX_LAT_ACCEL + 0.2), 0.0)
    self.assertAlmostEqual(offset, -MAX_OFFSET_JERK * DT_MDL, places=6)

  def test_curve_offset_is_bounded(self):
    controller = TeslaCurveSpeedController()
    for _ in range(100):
      offset = controller.update(model_with_curve(MAX_LAT_ACCEL + 1.0), 0.0)
    self.assertAlmostEqual(offset, -MAX_ACCEL_OFFSET, places=6)

  def test_offset_releases_smoothly_after_curve(self):
    controller = TeslaCurveSpeedController()
    for _ in range(100):
      controller.update(model_with_curve(MAX_LAT_ACCEL + 1.0), 0.0)
    before = controller.accel_offset
    after = controller.update(model_with_curve(0.0), 0.0)
    self.assertGreater(after, before)
    self.assertAlmostEqual(after - before, MAX_OFFSET_JERK * DT_MDL, places=6)

  def test_curve_outside_lookahead_does_not_trigger(self):
    controller = TeslaCurveSpeedController()
    offset = controller.update(model_with_curve(MAX_LAT_ACCEL + 1.0, LOOKAHEAD_TIME), 0.0)
    self.assertEqual(offset, 0.0)

  def test_reset_clears_offset(self):
    controller = TeslaCurveSpeedController()
    for _ in range(10):
      controller.update(model_with_curve(MAX_LAT_ACCEL + 1.0), 0.0)
    controller.reset()
    self.assertEqual(controller.accel_offset, 0.0)

  def test_invalid_model_releases_to_zero(self):
    controller = TeslaCurveSpeedController()
    controller.update(model_with_curve(MAX_LAT_ACCEL + 1.0), 0.0)
    offset = controller.update(SimpleNamespace(), 0.0)
    self.assertGreater(offset, -MAX_ACCEL_OFFSET)
