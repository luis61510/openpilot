from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL

PARAM = "TeslaCutInPreDecel"

CUTIN_MIN_V_EGO = 3.0       # m/s (~11 km/h)
CUTIN_MIN_D_REL = 4.0       # m
CUTIN_MAX_D_REL = 32.0      # m
CUTIN_MAX_V_REL = -1.2      # m/s; approaching
CUTIN_D_JUMP_M = 5.0        # m sudden range reduction
CUTIN_WINDOW_S = 1.5        # short pre-deceleration window
CUTIN_A_MIN = -1.2          # m/s^2
CUTIN_A_MAX = -0.5          # m/s^2
CUTIN_JERK = 1.5            # m/s^3


class TeslaCutInPreDecelController:
  """Gentle, short pre-deceleration when a new close lead cuts into our lane.

  This is intentionally limited to the actual cut-in event. The OPC4 controller
  also contains lead-dropout pre-coast and stock Tesla FCW handling; those are
  separate migration items and are not implemented here.
  """

  def __init__(self, params=None, dt: float = DT_MDL):
    self.params = params or Params()
    self.dt = dt
    self._cfg_cnt = 0
    self._enabled = self.params.get_bool(PARAM)
    self._prev_status = False
    self._prev_d_rel = 150.0
    self._active_timer = 0.0
    self._a_cmd = 0.0

  def _refresh_config(self):
    if self._cfg_cnt % 20 == 0:
      self._enabled = self.params.get_bool(PARAM)
    self._cfg_cnt += 1

  def reset(self):
    self._active_timer = 0.0
    self._a_cmd = 0.0

  def update(
    self,
    v_ego: float,
    engaged: bool,
    gas_pressed: bool,
    lead_status: bool,
    d_rel: float,
    v_rel: float,
    dt: float = DT_MDL,
  ) -> tuple[bool, float]:
    self._refresh_config()

    if not engaged or gas_pressed:
      self._prev_status = bool(lead_status)
      self._prev_d_rel = float(d_rel) if lead_status else 150.0
      self.reset()
      return False, 0.0

    if not self._enabled or v_ego < CUTIN_MIN_V_EGO:
      self._prev_status = bool(lead_status)
      self._prev_d_rel = float(d_rel) if lead_status else 150.0
      self.reset()
      return False, 0.0

    sudden_cutin = (
      lead_status
      and CUTIN_MIN_D_REL < d_rel < CUTIN_MAX_D_REL
      and v_rel < CUTIN_MAX_V_REL
      and ((not self._prev_status) or (self._prev_d_rel - d_rel >= CUTIN_D_JUMP_M))
    )

    self._prev_status = bool(lead_status)
    self._prev_d_rel = float(d_rel) if lead_status else 150.0

    if sudden_cutin:
      self._active_timer = CUTIN_WINDOW_S

    active = (
      self._active_timer > 0.0
      and lead_status
      and d_rel < CUTIN_MAX_D_REL
      and v_rel < -0.3
    )

    if self._active_timer > 0.0:
      self._active_timer = max(0.0, self._active_timer - max(float(dt), 0.0))

    if active:
      # A more negative closing speed requests a little more pre-deceleration,
      # bounded to a gentle range; MPC remains free to request stronger braking.
      a_des = max(CUTIN_A_MIN, min(CUTIN_A_MAX, v_rel * 0.35))
      max_step = CUTIN_JERK * max(float(dt), 0.0)
      if a_des < self._a_cmd:
        self._a_cmd = max(a_des, self._a_cmd - max_step)
      else:
        self._a_cmd = min(a_des, self._a_cmd + max_step)
      return True, self._a_cmd

    self.reset()
    return False, 0.0
