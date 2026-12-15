from openpilot.cereal import log
from openpilot.common.test import OpenpilotTestCase
from openpilot.sunnypilot.selfdrive.controls.lib.tesla_auto_personality import (
  CITY_ENTER_KPH,
  CITY_EXIT_KPH,
  HIGHWAY_ENTER_KPH,
  HIGHWAY_EXIT_KPH,
  TeslaAutoPersonalityController,
)


class FakeParams:
  def __init__(self, enabled=True):
    self.enabled = enabled

  def get_bool(self, key):
    assert key == "TeslaAutoDrivingPersonality"
    return self.enabled


class TestTeslaAutoPersonalityController(OpenpilotTestCase):
  def setup_method(self):
    self.params = FakeParams()
    self.controller = TeslaAutoPersonalityController(params=self.params)
    self.controller._refresh_config = lambda: None

  def update(self, speed_kph, user=None, is_tesla=True):
    if user is None:
      user = log.LongitudinalPersonality.standard
    return self.controller.update(speed_kph / 3.6, user, is_tesla)

  def test_disabled_preserves_driver_personality(self):
    self.params.enabled = False
    self.controller._enabled = False
    assert self.update(30, log.LongitudinalPersonality.aggressive) == log.LongitudinalPersonality.aggressive

  def test_non_tesla_preserves_driver_personality(self):
    assert self.update(100, log.LongitudinalPersonality.standard, is_tesla=False) == log.LongitudinalPersonality.standard

  def test_city_uses_standard_unless_driver_selected_aggressive(self):
    assert self.update(30) == log.LongitudinalPersonality.standard
    assert self.update(30, log.LongitudinalPersonality.aggressive) == log.LongitudinalPersonality.aggressive

  def test_highway_uses_relaxed(self):
    assert self.update(HIGHWAY_ENTER_KPH + 1) == log.LongitudinalPersonality.relaxed

  def test_medium_speed_uses_standard(self):
    assert self.update((CITY_EXIT_KPH + HIGHWAY_EXIT_KPH) / 2) == log.LongitudinalPersonality.standard

  def test_city_hysteresis(self):
    self.update(CITY_ENTER_KPH - 1)
    assert self.controller._tier == 0
    self.update(CITY_EXIT_KPH - 1)
    assert self.controller._tier == 0
    self.update(CITY_EXIT_KPH + 1)
    assert self.controller._tier == 1

  def test_highway_hysteresis(self):
    self.update(HIGHWAY_ENTER_KPH + 1)
    assert self.controller._tier == 2
    self.update(HIGHWAY_EXIT_KPH + 1)
    assert self.controller._tier == 2
    self.update(HIGHWAY_EXIT_KPH - 1)
    assert self.controller._tier == 1

  def test_reenable_starts_from_medium_tier(self):
    self.update(30)
    self.params.enabled = False
    self.controller._enabled = False
    self.update(30)
    self.params.enabled = True
    self.controller._enabled = True
    self.update(30)
    assert self.controller._tier == 0
