from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL

PARAM = "TeslaLeadBrakeAnticipation"

# Only act on a well-tracked, in-path lead with a sustained braking estimate.
LEAD_BRAKE_MIN_V_EGO = 5.5       # m/s, 19.8 km/h
LEAD_BRAKE_MIN_D_REL = 8.0       # m
LEAD_BRAKE_MAX_D_REL = 65.0      # m
LEAD_BRAKE_MIN_PROB = 0.65
LEAD_BRAKE_TRIGGER_A = -0.8     # m/s^2, filtered radar lead acceleration
LEAD_BRAKE_RELEASE_A = -0.35    # m/s^2, hysteresis threshold
LEAD_BRAKE_MIN_V_REL = 0.3      # m/s; do not pre-brake if lead is clearly pulling away
LEAD_BRAKE_CONFIRM_S = 0.15
LEAD_BRAKE_RELEASE_S = 0.25
LEAD_BRAKE_MAX_HOLD_S = 2.5
LEAD_BRAKE_A_MIN = -0.85
LEAD_BRAKE_A_MAX = -0.25
LEAD_BRAKE_JERK = 1.2          # m/s^3


class TeslaLeadBrakeAnticipationController:
  """Adds a brief, gentle pre-brake for a reliably tracked lead that is braking.

  Radar/MPC already predicts lead acceleration. This controller is only an early,
  bounded candidate: normal MPC, E2E, FCW and force-decel requests retain priority
  whenever they request stronger braking. It never commands a stop.
  """

  def __init__(self, params=None, dt: float = DT_MDL):
    self.params = params or Params()
    self.dt = dt
    self._cfg_cnt = 0
    self._enabled = self.params.get_bool(PARAM)
    self._confirm_s = 0.0
    self._release_s = 0.0
    self._active_timer = 0.0
    self._trigger_latched = False
    self._a_cmd = 0.0

  def _refresh_config(self):
    if self._cfg_cnt % 20 == 0:
      self._enabled = self.params.get_bool(PARAM)
    self._cfg_cnt += 1

  def reset(self):
    self._confirm_s = 0.0
    self._release_s = 0.0
    self._active_timer = 0.0
    self._trigger_latched = False
    self._a_cmd = 0.0

  @staticmethod
  def _target_accel(a_lead: float, d_rel: float) -> float:
    severity = min(1.0, max(0.0, (-a_lead - 0.6) / 1.8))
    distance_factor = min(1.0, max(0.0, (LEAD_BRAKE_MAX_D_REL - d_rel) /
                                      (LEAD_BRAKE_MAX_D_REL - LEAD_BRAKE_MIN_D_REL)))
    magnitude = (0.25 + 0.45 * severity) * (0.6 + 0.4 * distance_factor)
    return max(LEAD_BRAKE_A_MIN, min(LEAD_BRAKE_A_MAX, -magnitude))

  def update(self, *, v_ego: float, engaged: bool, sensors_valid: bool,
             gas_pressed: bool, lead_present: bool, d_rel: float, v_rel: float,
             a_lead: float, lead_prob: float, stock_fcw: bool = False,
             force_decel: bool = False, dt: float = DT_MDL) -> tuple[bool, float]:
    self._refresh_config()
    dt = max(float(dt), 0.0)

    if (not self._enabled or not engaged or not sensors_valid or gas_pressed
        or stock_fcw or force_decel or v_ego < LEAD_BRAKE_MIN_V_EGO
        or not lead_present or not (LEAD_BRAKE_MIN_D_REL <= d_rel <= LEAD_BRAKE_MAX_D_REL)
        or lead_prob < LEAD_BRAKE_MIN_PROB):
      self.reset()
      return False, 0.0

    braking_lead = a_lead <= LEAD_BRAKE_TRIGGER_A and v_rel <= LEAD_BRAKE_MIN_V_REL
    release_signal = a_lead > LEAD_BRAKE_RELEASE_A or v_rel > 0.8

    if self._active_timer > 0.0:
      self._active_timer = max(0.0, self._active_timer - dt)
      if release_signal:
        self._release_s += dt
      else:
        self._release_s = 0.0
      if self._release_s >= LEAD_BRAKE_RELEASE_S:
        self._active_timer = 0.0
        self._trigger_latched = False
        self._confirm_s = 0.0
    elif self._trigger_latched:
      # Do not repeatedly retrigger on one continuous braking event after the
      # bounded assistance window expires. Rearm only after the lead releases.
      if release_signal:
        self._release_s += dt
        if self._release_s >= LEAD_BRAKE_RELEASE_S:
          self._trigger_latched = False
          self._confirm_s = 0.0
      else:
        self._release_s = 0.0
    else:
      if braking_lead:
        self._confirm_s += dt
        if self._confirm_s >= LEAD_BRAKE_CONFIRM_S:
          self._active_timer = LEAD_BRAKE_MAX_HOLD_S
          self._trigger_latched = True
          self._release_s = 0.0
          self._confirm_s = 0.0
      else:
        self._confirm_s = 0.0

    if self._active_timer > 0.0:
      # During the short release debounce, hold the current command rather than
      # recomputing a brake target from a lead estimate that has already eased.
      if not release_signal:
        target = self._target_accel(a_lead, d_rel)
        step = LEAD_BRAKE_JERK * dt
        if target < self._a_cmd:
          self._a_cmd = max(target, self._a_cmd - step)
        else:
          self._a_cmd = min(target, self._a_cmd + step)
      return True, self._a_cmd

    # Smoothly release the added pre-braking; MPC can independently keep braking.
    if self._a_cmd < 0.0:
      self._a_cmd = min(0.0, self._a_cmd + LEAD_BRAKE_JERK * dt)
      if self._a_cmd < -1e-3:
        return True, self._a_cmd

    self.reset()
    return False, 0.0
