"""Speed-based Tesla lane-change smoothing."""
from openpilot.cereal import log
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.controls.lib.drive_helpers import MAX_LATERAL_JERK, MIN_SPEED

LaneChangeState = log.LaneChangeState
LaneChangeDirection = log.LaneChangeDirection
HIGHWAY_ENTER_KPH = 75.0
HIGHWAY_EXIT_KPH = 65.0
HIGHWAY_JERK_FACTOR = 0.15
RELEASE_TIME_S = 2.0
UNWIND_TAU_S = 0.2
UNWIND_JERK_MAX_FACTOR = 0.6


class TeslaAutoLaneChangeSmoothing:
  """City stays stock; highway lane changes use a reduced jerk envelope."""

  def __init__(self):
    self._highway = False
    self._release_timer = 0.0
    self._entry_sign = 0.0
    self.jerk_factor = 1.0

  def reset(self):
    self._release_timer = 0.0
    self._entry_sign = 0.0
    self.jerk_factor = 1.0

  def update(self, v_ego: float, lane_change_state, lane_change_direction,
             lat_active: bool, enabled: bool, new_curvature: float,
             previous_curvature: float, dt: float = DT_CTRL) -> float:
    if not enabled or not lat_active:
      self._highway = False
      self.reset()
      return 1.0

    in_maneuver = lane_change_state in (
      LaneChangeState.laneChangeStarting, LaneChangeState.laneChangeFinishing,
    )
    if not in_maneuver and self._release_timer <= 0.0:
      v_kph = max(0.0, v_ego) * 3.6
      if not self._highway and v_kph >= HIGHWAY_ENTER_KPH:
        self._highway = True
      elif self._highway and v_kph < HIGHWAY_EXIT_KPH:
        self._highway = False

    if in_maneuver:
      self._release_timer = RELEASE_TIME_S
      if lane_change_direction == LaneChangeDirection.left:
        self._entry_sign = 1.0
      elif lane_change_direction == LaneChangeDirection.right:
        self._entry_sign = -1.0
    else:
      self._release_timer = max(0.0, self._release_timer - max(0.0, dt))

    if not self._highway or self._release_timer <= 0.0 or self._entry_sign == 0.0:
      self.jerk_factor = 1.0
      if self._release_timer <= 0.0:
        self._entry_sign = 0.0
      return 1.0

    release = 1.0 - self._release_timer / RELEASE_TIME_S
    factor = HIGHWAY_JERK_FACTOR + (1.0 - HIGHWAY_JERK_FACTOR) * release
    lag = new_curvature - previous_curvature
    if lag * self._entry_sign < 0.0:
      speed = max(v_ego, MIN_SPEED)
      track_factor = (abs(lag) / UNWIND_TAU_S) * speed ** 2 / MAX_LATERAL_JERK
      unwind_cap = UNWIND_JERK_MAX_FACTOR + (1.0 - UNWIND_JERK_MAX_FACTOR) * release
      factor = max(factor, min(unwind_cap, track_factor))

    self.jerk_factor = min(1.0, max(0.0, factor))
    return self.jerk_factor


def limit_curvature_rate(v_ego: float, previous_curvature: float,
                         desired_curvature: float, jerk_factor: float,
                         dt: float = DT_CTRL) -> float:
  """Apply a jerk-factor cap inside the stock ISO lateral-jerk envelope."""
  if jerk_factor >= 1.0:
    return desired_curvature
  speed = max(v_ego, MIN_SPEED)
  max_step = MAX_LATERAL_JERK * max(0.0, jerk_factor) / speed ** 2 * max(0.0, dt)
  return min(previous_curvature + max_step,
             max(previous_curvature - max_step, desired_curvature))
