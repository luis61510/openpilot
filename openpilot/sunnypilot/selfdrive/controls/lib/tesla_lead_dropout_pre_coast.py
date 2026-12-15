from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL

PARAM = "TeslaLeadDropoutPreCoast"

DROPOUT_RECENT_LOCK_S = 2.5
DROPOUT_MAX_D_REL = 55.0
DROPOUT_MAX_V_REL = -2.0
DROPOUT_MIN_PROB = 0.15
DROPOUT_MAX_E2E_A = -0.15
DROPOUT_HOLD_S = 1.5
DROPOUT_A_CMD = -1.0
DROPOUT_JERK = 1.8
DROPOUT_MIN_V_EGO = 3.0


class TeslaLeadDropoutPreCoastController:
  """Briefly pre-coast on a radar lead dropout, corroborated by vision and E2E deceleration."""

  def __init__(self, params=None, dt: float = DT_MDL):
    self.params = params or Params()
    self.dt = dt
    self._cfg_cnt = 0
    self._enabled = self.params.get_bool(PARAM)
    self._recent_approach_timer = 0.0
    self._dropout_timer = 0.0
    self._a_cmd = 0.0

  def _refresh_config(self):
    if self._cfg_cnt % 20 == 0:
      self._enabled = self.params.get_bool(PARAM)
    self._cfg_cnt += 1

  def reset(self):
    self._recent_approach_timer = 0.0
    self._dropout_timer = 0.0
    self._a_cmd = 0.0

  def update(
    self,
    v_ego: float,
    engaged: bool,
    gas_pressed: bool,
    lead_status: bool,
    d_rel: float,
    v_rel: float,
    e2e_a: float,
    lead_prob: float,
    dt: float = DT_MDL,
  ) -> tuple[bool, float]:
    self._refresh_config()
    dt = max(float(dt), 0.0)

    if not engaged or gas_pressed or not self._enabled or v_ego < DROPOUT_MIN_V_EGO:
      self.reset()
      return False, 0.0

    # Keep a short memory only of a confirmed, meaningfully approaching radar lead.
    if lead_status and 0.5 < d_rel < DROPOUT_MAX_D_REL and v_rel <= DROPOUT_MAX_V_REL:
      self._recent_approach_timer = DROPOUT_RECENT_LOCK_S
      self._dropout_timer = 0.0
      self._a_cmd = 0.0
      return False, 0.0

    if lead_status:
      self._dropout_timer = 0.0
      self._a_cmd = 0.0
      self._recent_approach_timer = max(0.0, self._recent_approach_timer - dt)
      return False, 0.0

    self._recent_approach_timer = max(0.0, self._recent_approach_timer - dt)

    # Start a bounded pre-coast window only when both independent signals agree.
    if (self._recent_approach_timer > 0.0
        and lead_prob >= DROPOUT_MIN_PROB and e2e_a <= DROPOUT_MAX_E2E_A):
      if self._dropout_timer <= 0.0:
        self._dropout_timer = DROPOUT_HOLD_S
    elif e2e_a > -0.05:
      self._dropout_timer = 0.0
      self._a_cmd = 0.0

    if self._dropout_timer > 0.0:
      self._dropout_timer = max(0.0, self._dropout_timer - dt)
      self._a_cmd = max(DROPOUT_A_CMD, self._a_cmd - DROPOUT_JERK * dt)
      return True, self._a_cmd

    self._a_cmd = 0.0
    return False, 0.0
