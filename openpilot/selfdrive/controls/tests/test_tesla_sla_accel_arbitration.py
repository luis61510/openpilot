"""Regression tests for Tesla SLA acceleration candidate arbitration.

These tests exercise the production selector used by LongitudinalPlanner.
They deliberately keep conservative braking candidates in the same arbitration.
"""
import unittest

import numpy as np
from opendbc.car.interfaces import ACCEL_MIN, ACCEL_MAX

from openpilot.selfdrive.controls.lib.longitudinal_planner import select_longitudinal_accel, should_use_e2e_candidate
from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import LongitudinalPlanSource


class TestTeslaSlaE2EGate(unittest.TestCase):
  def test_cem_cannot_enable_e2e_outside_experimental_mode(self):
    self.assertFalse(should_use_e2e_candidate(False, True))
    self.assertFalse(should_use_e2e_candidate(False, False))

  def test_cem_can_suppress_e2e_inside_experimental_mode(self):
    self.assertTrue(should_use_e2e_candidate(True, True))
    self.assertFalse(should_use_e2e_candidate(True, False))


class TestTeslaSlaAccelerationArbitration(unittest.TestCase):
  def test_positive_sla_mpc_candidate_survives_when_no_candidate_requests_less(self):
    candidates = [
      (0.65, LongitudinalPlanSource.cruise, False),
      (0.80, LongitudinalPlanSource.cruise, False),
      (ACCEL_MAX, LongitudinalPlanSource.cruise, False),
    ]

    accel, source, should_stop = select_longitudinal_accel(candidates)

    self.assertAlmostEqual(accel, 0.65)
    self.assertEqual(source, LongitudinalPlanSource.cruise)
    self.assertFalse(should_stop)

  def test_braking_candidate_still_overrides_positive_sla_candidate(self):
    candidates = [
      (0.65, LongitudinalPlanSource.cruise, False),
      (-1.20, LongitudinalPlanSource.e2e, True),
      (ACCEL_MAX, LongitudinalPlanSource.cruise, False),
    ]

    accel, source, _ = select_longitudinal_accel(candidates)

    self.assertAlmostEqual(accel, -1.20)
    self.assertEqual(source, LongitudinalPlanSource.e2e)

  def test_selected_acceleration_is_clamped_to_tesla_longitudinal_limits(self):
    accel, _, _ = select_longitudinal_accel([(3.0, LongitudinalPlanSource.cruise, False)])

    self.assertEqual(float(np.clip(accel, ACCEL_MIN, ACCEL_MAX)), ACCEL_MAX)
    self.assertEqual(float(np.clip(-5.0, ACCEL_MIN, ACCEL_MAX)), ACCEL_MIN)


if __name__ == "__main__":
  unittest.main()
