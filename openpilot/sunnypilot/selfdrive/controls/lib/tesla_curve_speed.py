import math

import numpy as np

from openpilot.common.constants import ACCELERATION_DUE_TO_GRAVITY
from openpilot.common.realtime import DT_MDL

# Adapted from 83066/openpilot CurveSpeed (XL-devtest261212-20.8bt-tl-sl).
# Keep the source's conservative lateral-acceleration threshold and bounded offset.
MAX_LAT_ACCEL = 2.8
MAX_ACCEL_OFFSET = 0.5
MAX_OFFSET_JERK = 0.5
LOOKAHEAD_TIME = 6.0


class TeslaCurveSpeedController:
  """Adds a small, jerk-limited longitudinal offset for an upcoming tight curve.

  The model's yaw-rate and velocity provide predicted lateral acceleration.
  The offset is released at the same bounded jerk when the curve clears.
  This is a soft acceleration candidate; MPC/E2E/FCW braking still wins.
  """

  def __init__(self, dt: float = DT_MDL):
    self.dt = dt
    self.accel_offset = 0.0

  def reset(self):
    self.accel_offset = 0.0

  def update(self, model, roll: float) -> float:
    target = 0.0
    try:
      roll = float(roll)
      if math.isfinite(roll):
        times = model.position.t
        speeds = model.velocity.x
        yaw_rates = model.orientationRate.z
        for t, v, yaw_rate in zip(times, speeds, yaw_rates, strict=False):
          t, v, yaw_rate = float(t), float(v), float(yaw_rate)
          if not all(math.isfinite(x) for x in (t, v, yaw_rate)):
            continue
          if 0.0 <= t < LOOKAHEAD_TIME:
            # Same sign convention and gravity compensation as the source implementation.
            lat_accel = v * yaw_rate - ACCELERATION_DUE_TO_GRAVITY * roll
            if abs(lat_accel) >= MAX_LAT_ACCEL:
              target = -MAX_ACCEL_OFFSET
              break
    except (AttributeError, TypeError, ValueError, OverflowError):
      target = 0.0

    max_step = MAX_OFFSET_JERK * max(float(self.dt), 0.0)
    self.accel_offset = float(np.clip(target,
                                      self.accel_offset - max_step,
                                      self.accel_offset + max_step))
    return self.accel_offset
