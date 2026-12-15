from openpilot.cereal import log
from openpilot.common.constants import CV
from openpilot.common.params import Params

PARAM = "TeslaAutoDrivingPersonality"

CITY_ENTER_KPH = 52.0
CITY_EXIT_KPH = 58.0
HIGHWAY_ENTER_KPH = 80.0
HIGHWAY_EXIT_KPH = 72.0


class TeslaAutoPersonalityController:
  """Speed-based Tesla longitudinal personality selection with hysteresis."""

  def __init__(self, params=None):
    self.params = params or Params()
    self._enabled = self.params.get_bool(PARAM)
    self._cfg_cnt = 0
    self._tier = 1  # 0=city, 1=medium, 2=highway

  def _refresh_config(self):
    if self._cfg_cnt % 20 == 0:
      self._enabled = self.params.get_bool(PARAM)
    self._cfg_cnt += 1

  def reset(self):
    self._tier = 1

  def update(self, v_ego: float, user_personality, is_tesla: bool) -> int:
    self._refresh_config()
    if not is_tesla or not self._enabled:
      self.reset()
      return user_personality

    v_kph = max(0.0, float(v_ego)) * CV.MS_TO_KPH

    if self._tier == 0:
      if v_kph >= HIGHWAY_ENTER_KPH:
        self._tier = 2
      elif v_kph >= CITY_EXIT_KPH:
        self._tier = 1
    elif self._tier == 1:
      if v_kph < CITY_ENTER_KPH:
        self._tier = 0
      elif v_kph >= HIGHWAY_ENTER_KPH:
        self._tier = 2
    else:
      if v_kph < CITY_ENTER_KPH:
        self._tier = 0
      elif v_kph < HIGHWAY_EXIT_KPH:
        self._tier = 1

    if self._tier == 2:
      return log.LongitudinalPersonality.relaxed
    if self._tier == 0 and user_personality == log.LongitudinalPersonality.aggressive:
      return log.LongitudinalPersonality.aggressive
    return log.LongitudinalPersonality.standard
