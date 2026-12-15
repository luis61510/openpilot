"""Tesla highway blindspot lateral offset controller.

Applies a small, rate-limited in-lane curvature bias away from a single
occupied adjacent blindspot. This is intentionally narrower than the OPC4
side-avoidance controller: no forward-obstacle, road-edge, or P4 inputs.
"""

from openpilot.common.constants import CV


SIDE_AVOID_MIN_V_KPH = 60.0
SIDE_AVOID_MAX_BASE_CURV = 0.004
SIDE_AVOID_CURV_BIAS = 0.00045
SIDE_AVOID_RAMP_RATE = 0.00045


class TeslaHighwayBlindspotAvoidance:
  def __init__(self):
    self._bias = 0.0

  def reset(self):
    self._bias = 0.0

  @property
  def has_bias(self) -> bool:
    return abs(self._bias) > 1e-9

  def update(
    self,
    v_ego: float,
    left_blindspot: bool,
    right_blindspot: bool,
    left_blinker: bool,
    right_blinker: bool,
    steering_pressed: bool,
    lane_change_active: bool,
    lat_active: bool,
    base_curvature: float,
    enabled: bool,
    dt: float,
  ) -> float:
    if not enabled or not lat_active:
      self.reset()
      return base_curvature

    v_kph = v_ego * CV.MS_TO_KPH
    one_side_only = left_blindspot != right_blindspot
    eligible = (
      v_kph >= SIDE_AVOID_MIN_V_KPH
      and one_side_only
      and not left_blinker
      and not right_blinker
      and not steering_pressed
      and not lane_change_active
      and abs(base_curvature) < SIDE_AVOID_MAX_BASE_CURV
    )

    target_bias = 0.0
    if eligible:
      # Positive curvature steers left; negative curvature steers right.
      # A left-side warning therefore nudges right, and vice versa.
      target_bias = -SIDE_AVOID_CURV_BIAS if left_blindspot else SIDE_AVOID_CURV_BIAS

    max_step = SIDE_AVOID_RAMP_RATE * max(dt, 0.0)
    if target_bias > self._bias:
      self._bias = min(target_bias, self._bias + max_step)
    elif target_bias < self._bias:
      self._bias = max(target_bias, self._bias - max_step)

    return base_curvature + self._bias
