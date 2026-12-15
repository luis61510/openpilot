from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL

PARAM = "TeslaLeadPullawayLaunchAssist"

# Conservative/standard OPC4 profile, retained without the optional P4 guard.
LAUNCH_TRIGGER_MAX_V = 3.5       # m/s, about 12.6 km/h
LAUNCH_MAX_V = 20.0 / 3.6        # m/s, 20 km/h
LAUNCH_MAX_DURATION_S = 6.0
LEAD_V_MIN = 1.1                 # m/s
LEAD_V_REL_MIN = 0.40            # m/s, lead opening the gap
LEAD_D_REL_MIN = 4.2             # m
LEAD_CONFIRM_S = 0.15
LAUNCH_A_START = 0.55            # m/s^2
LAUNCH_A_MAX = 1.40              # m/s^2
LAUNCH_JERK = 1.7                # m/s^3
E2E_ABORT_ACCEL = -0.60          # emergency/model braking must always win
MPC_MIN_ACCEL = 0.10             # MPC must already request forward acceleration


class TeslaLeadPullawayLaunchController:
  """Low-speed lead pull-away assistance; it only raises the E2E acceleration floor.

  P4 ultrasonic front-obstacle blocking is intentionally not included. The controller
  instead requires a valid radar lead, a positive MPC acceleration request, and no
  E2E stop/emergency-braking request. This is not equivalent to P4 obstacle coverage.
  """

  def __init__(self, params=None, dt: float = DT_MDL):
    self.params = params or Params()
    self.dt = dt
    self._cfg_cnt = 0
    self._enabled = self.params.get_bool(PARAM)
    self._confirm_s = 0.0
    self._active = False
    self._elapsed_s = 0.0
    self._a_cmd = 0.0

  def _refresh_config(self):
    if self._cfg_cnt % 20 == 0:
      self._enabled = self.params.get_bool(PARAM)
    self._cfg_cnt += 1

  def reset(self):
    self._confirm_s = 0.0
    self._active = False
    self._elapsed_s = 0.0
    self._a_cmd = 0.0

  def update(self, *, v_ego: float, engaged: bool, sensors_valid: bool,
             gas_pressed: bool, red_light_blocking: bool, lead_present: bool,
             d_rel: float, v_lead: float, v_rel: float, mpc_a: float,
             mpc_should_stop: bool, e2e_a: float, e2e_should_stop: bool,
             stock_fcw: bool = False, force_decel: bool = False,
             dt: float = DT_MDL) -> tuple[bool, float]:
    self._refresh_config()
    dt = max(float(dt), 0.0)

    if (not self._enabled or not engaged or not sensors_valid or gas_pressed
        or red_light_blocking or force_decel or stock_fcw or not lead_present
        or mpc_should_stop or mpc_a < MPC_MIN_ACCEL
        or e2e_should_stop or e2e_a <= E2E_ABORT_ACCEL
        or v_ego < 0.0 or v_ego >= LAUNCH_MAX_V):
      self.reset()
      return False, 0.0

    if not self._active:
      if (v_ego <= LAUNCH_TRIGGER_MAX_V and v_lead >= LEAD_V_MIN
          and v_rel >= LEAD_V_REL_MIN and d_rel >= LEAD_D_REL_MIN):
        self._confirm_s += dt
        if self._confirm_s >= LEAD_CONFIRM_S:
          self._active = True
          self._elapsed_s = 0.0
          self._a_cmd = max(LAUNCH_A_START, e2e_a)
          return True, self._a_cmd
      else:
        self._confirm_s = 0.0
      return False, 0.0

    self._elapsed_s += dt
    if (self._elapsed_s >= LAUNCH_MAX_DURATION_S or v_rel < -0.15
        or d_rel < LEAD_D_REL_MIN - 0.5):
      self.reset()
      return False, 0.0

    self._a_cmd = min(LAUNCH_A_MAX, self._a_cmd + LAUNCH_JERK * dt)
    return True, self._a_cmd
