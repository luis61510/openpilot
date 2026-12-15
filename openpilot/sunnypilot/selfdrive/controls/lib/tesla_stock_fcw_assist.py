from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL

PARAM = "TeslaStockFcwAssist"

FCW_HOLD_S = 0.8
FCW_A_CMD = -2.4
FCW_JERK = 3.0
FCW_MIN_V_EGO = 2.0


class TeslaStockFcwAssistController:
  """Brief, jerk-limited longitudinal assistance while Tesla OEM FCW is active."""

  def __init__(self, params=None, dt: float = DT_MDL):
    self.params = params or Params()
    self.dt = dt
    self._cfg_cnt = 0
    self._enabled = self.params.get_bool(PARAM)
    self._hold_timer = 0.0
    self._a_cmd = 0.0

  def _refresh_config(self):
    if self._cfg_cnt % 20 == 0:
      self._enabled = self.params.get_bool(PARAM)
    self._cfg_cnt += 1

  def reset(self):
    self._hold_timer = 0.0
    self._a_cmd = 0.0

  def update(self, v_ego: float, engaged: bool, gas_pressed: bool,
             stock_fcw: bool, dt: float = DT_MDL) -> tuple[bool, float]:
    self._refresh_config()
    dt = max(float(dt), 0.0)

    if not self._enabled or not engaged or gas_pressed or v_ego < FCW_MIN_V_EGO:
      self.reset()
      return False, 0.0

    release_dt = 0.0
    if stock_fcw:
      self._hold_timer = FCW_HOLD_S
    elif self._hold_timer > 0.0:
      hold_dt = min(self._hold_timer, dt)
      self._hold_timer = max(0.0, self._hold_timer - hold_dt)
      release_dt = dt - hold_dt

    # Follow the OEM warning with a short hold, then release at the same jerk limit.
    if stock_fcw or self._hold_timer > 0.0:
      self._a_cmd = max(FCW_A_CMD, self._a_cmd - FCW_JERK * dt)
      return True, self._a_cmd

    if self._a_cmd < 0.0:
      self._a_cmd = min(0.0, self._a_cmd + FCW_JERK * (release_dt if release_dt > 0.0 else dt))
      if self._a_cmd < -1e-3:
        return True, self._a_cmd

    self.reset()
    return False, 0.0
