"""Regression tests for OM-compatible Tesla PCM Speed Limit Assist policy."""

import math
from types import SimpleNamespace

from openpilot.cereal import custom
from openpilot.sunnypilot.selfdrive.controls.lib.speed_limit import resolve_pcm_long_required_max
from openpilot.sunnypilot.selfdrive.controls.lib.speed_limit.speed_limit_assist import SpeedLimitAssist
from openpilot.sunnypilot.selfdrive.controls.lib.speed_limit.helpers import pcm_machine_owns_sla
from opendbc.car import structs


AssistState = custom.LongitudinalPlanSP.SpeedLimit.AssistState


def test_tesla_metric_required_cruise_speed_steps():
  assert math.isclose(resolve_pcm_long_required_max(True, 54, True, brand="tesla"), 60 / 3.6)
  assert math.isclose(resolve_pcm_long_required_max(True, 130, True, brand="tesla"), 130 / 3.6)
  assert math.isclose(resolve_pcm_long_required_max(True, 0, False, brand="tesla"), 130 / 3.6)


def test_tesla_imperial_required_cruise_speed_steps():
  assert math.isclose(resolve_pcm_long_required_max(False, 52, True, brand="tesla"), 55 * 0.44704)
  assert math.isclose(resolve_pcm_long_required_max(False, 90, True, brand="tesla"), 90 * 0.44704)
  assert math.isclose(resolve_pcm_long_required_max(False, 0, False, brand="tesla"), 90 * 0.44704)


def test_non_tesla_required_cruise_speed_keeps_upstream_thresholds():
  assert math.isclose(resolve_pcm_long_required_max(True, 79, True, brand="toyota"), 33.3333)
  assert math.isclose(resolve_pcm_long_required_max(True, 80, True, brand="toyota"), 36.1111)


def test_tesla_assist_uses_om_required_cruise_speed_for_confirmation():
  sla = object.__new__(SpeedLimitAssist)
  sla.is_metric = True
  sla.v_cruise_cluster = 130 / 3.6
  sla.v_ego = 0.
  sla._speed_limit_final_last = 54 / 3.6
  sla._has_speed_limit = True
  sla.pcm_op_long = True
  sla.CP = SimpleNamespace(brand="tesla")
  sla.update_calculations(130 / 3.6)
  assert sla.target_set_speed_conv == 60


def test_pcm_driver_cruise_change_exits_and_stays_inactive():
  sla = object.__new__(SpeedLimitAssist)
  sla.long_enabled = True
  sla.enabled = True
  sla.long_engaged_timer = 0
  sla.pre_active_timer = 0
  sla.state = AssistState.active
  sla.v_cruise_cluster_conv = 81
  sla.prev_v_cruise_cluster_conv = 80
  sla._has_speed_limit = True
  sla._speed_limit = 20.
  sla.speed_limit_prev = 20.
  sla.v_offset = 0.

  sla.update_state_machine_pcm_op_long()
  assert sla.state == AssistState.inactive

  sla.prev_v_cruise_cluster_conv = sla.v_cruise_cluster_conv
  sla.update_state_machine_pcm_op_long()
  assert sla.state == AssistState.inactive

def test_tesla_pcm_assist_ownership_does_not_depend_on_wheel_capability():
  CP = structs.CarParams.new_message()
  CP.brand = "tesla"
  CP.openpilotLongitudinalControl = True
  CP.pcmCruise = True
  assert pcm_machine_owns_sla(CP, icbm_active=False)
