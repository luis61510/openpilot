#!/usr/bin/env python3
import math
import numpy as np

import openpilot.cereal.messaging as messaging
from opendbc.car.interfaces import ACCEL_MIN, ACCEL_MAX
from openpilot.common.constants import CV
from openpilot.common.filter_simple import FirstOrderFilter
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.modeld.constants import ModelConstants
from openpilot.selfdrive.controls.lib.longcontrol import LongCtrlState
from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import LongitudinalMpc, LongitudinalPlanSource
from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import T_IDXS as T_IDXS_MPC
from openpilot.selfdrive.controls.lib.drive_helpers import CONTROL_N, get_accel_from_plan, should_stop
from openpilot.selfdrive.car.cruise import V_CRUISE_MAX, V_CRUISE_UNSET
from openpilot.common.swaglog import cloudlog

from openpilot.sunnypilot.selfdrive.controls.lib.longitudinal_planner import LongitudinalPlannerSP
from openpilot.sunnypilot.selfdrive.controls.lib.tesla_cutin_pre_decel import TeslaCutInPreDecelController
from openpilot.sunnypilot.selfdrive.controls.lib.tesla_lead_dropout_pre_coast import TeslaLeadDropoutPreCoastController
from openpilot.sunnypilot.selfdrive.controls.lib.tesla_auto_personality import TeslaAutoPersonalityController
from openpilot.sunnypilot.selfdrive.controls.lib.tesla_stock_fcw_assist import TeslaStockFcwAssistController
from openpilot.sunnypilot.selfdrive.controls.lib.tesla_lead_pullaway_launch import TeslaLeadPullawayLaunchController
from openpilot.sunnypilot.selfdrive.controls.lib.tesla_lead_brake_anticipation import TeslaLeadBrakeAnticipationController
from openpilot.sunnypilot.selfdrive.controls.lib.tesla_curve_speed import TeslaCurveSpeedController

A_CRUISE_MAX_VALS = [1.6, 1.2, 0.8, 0.6]
A_CRUISE_MAX_BP = [0., 10.0, 25., 40.]
J_CRUISE_VALS = [1.6, 1.2, 0.8, 0.6]
A_CRUISE_MIN = -1.2
CONTROL_N_T_IDX = ModelConstants.T_IDXS[:CONTROL_N]
ALLOW_THROTTLE_THRESHOLD = 0.4
MIN_ALLOW_THROTTLE_SPEED = 2.5

# Lookup table for turns
_A_TOTAL_MAX_V = [1.7, 3.2]
_A_TOTAL_MAX_BP = [20., 40.]

def get_max_accel(v_ego):
  return np.interp(v_ego, A_CRUISE_MAX_BP, A_CRUISE_MAX_VALS)

def get_coast_accel(pitch):
  return np.sin(pitch) * -5.65 - 0.3  # fitted from data using xx/projects/allow_throttle/compute_coast_accel.py

def get_cruise_accel(e2e, v_cruise, v_ego, a_cruise_prev, angle_steers, CP, dt, accel_coast, allow_throttle):
  max_accel = ACCEL_MAX if e2e else get_max_accel(v_ego)

  if not e2e:
    a_total_max = np.interp(v_ego, _A_TOTAL_MAX_BP, _A_TOTAL_MAX_V)
    a_y = v_ego ** 2 * angle_steers * CV.DEG_TO_RAD / (CP.steerRatio * CP.wheelbase)
    a_x_allowed = math.sqrt(max(a_total_max ** 2 - a_y ** 2, 0.))
    max_accel = min(max_accel, a_x_allowed)
    if not allow_throttle:
      clipped_accel_coast = max(accel_coast, ACCEL_MIN)
      coast_limit = np.interp(v_ego, [MIN_ALLOW_THROTTLE_SPEED, MIN_ALLOW_THROTTLE_SPEED*2], [max_accel, clipped_accel_coast])
      max_accel = min(max_accel, coast_limit)

  target_accel = np.clip(v_cruise - v_ego, A_CRUISE_MIN, max_accel)
  j_cruise = np.interp(v_ego, A_CRUISE_MAX_BP, J_CRUISE_VALS)
  target_accel = float(np.clip(target_accel, a_cruise_prev - j_cruise * dt, a_cruise_prev + j_cruise * dt))

  return target_accel


class LongitudinalPlanner(LongitudinalPlannerSP):
  def __init__(self, CP, CP_SP, init_v=0.0, init_a=0.0, dt=DT_MDL):
    self.CP = CP
    self.mpc = LongitudinalMpc(dt=dt)
    LongitudinalPlannerSP.__init__(self, self.CP, CP_SP, self.mpc)
    self.fcw = False
    self.dt = dt
    self.allow_throttle = True
    self.is_tesla = getattr(CP, "brand", getattr(CP, "carName", "")) == "tesla"
    self.cutin_pre_decel = TeslaCutInPreDecelController()
    self.lead_dropout_pre_coast = TeslaLeadDropoutPreCoastController()
    self.auto_personality = TeslaAutoPersonalityController()
    self.stock_fcw_assist = TeslaStockFcwAssistController()
    self.lead_pullaway_launch = TeslaLeadPullawayLaunchController()
    self.lead_brake_anticipation = TeslaLeadBrakeAnticipationController()
    self.curve_speed = TeslaCurveSpeedController(dt)


    self.v_desired_filter = FirstOrderFilter(init_v, 2.0, self.dt)
    self.a_cruise = init_a
    self.output_a_target = init_a
    self.output_should_stop = False

    self.v_desired_trajectory = np.zeros(CONTROL_N)
    self.a_desired_trajectory = np.zeros(CONTROL_N)
    self.j_desired_trajectory = np.zeros(CONTROL_N)

  def update(self, sm):
    LongitudinalPlannerSP.update(self, sm)

    if len(sm['carControl'].orientationNED) == 3:
      accel_coast = get_coast_accel(sm['carControl'].orientationNED[1])
    else:
      accel_coast = ACCEL_MAX

    v_ego = sm['carState'].vEgo
    personality = self.auto_personality.update(
      v_ego=v_ego,
      user_personality=sm['selfdriveState'].personality,
      is_tesla=self.is_tesla,
    )
    v_cruise_kph = min(sm['carState'].vCruise, V_CRUISE_MAX)
    v_cruise = v_cruise_kph * CV.KPH_TO_MS
    if sm['controlsState'].forceDecel:
      v_cruise = 0.0

    long_control_off = sm['controlsState'].longControlState == LongCtrlState.off

    # Reset current state when not engaged, or user is controlling the speed
    reset_state = long_control_off if self.CP.openpilotLongitudinalControl else not sm['selfdriveState'].enabled
    # PCM cruise speed may be updated a few cycles later, check if initialized
    v_cruise_initialized = sm['carState'].vCruise != V_CRUISE_UNSET
    reset_state = reset_state or not v_cruise_initialized

    throttle_probs = sm['modelV2'].meta.disengagePredictions.gasPressProbs
    throttle_prob = throttle_probs[1] if len(throttle_probs) > 1 else 1.0
    self.allow_throttle = throttle_prob > ALLOW_THROTTLE_THRESHOLD or v_ego <= MIN_ALLOW_THROTTLE_SPEED

    steer_angle_without_offset = sm['carState'].steeringAngleDeg - sm['vehicleParameters'].angleOffsetDeg

    if reset_state:
      self.v_desired_filter.x = v_ego
      self.output_a_target = np.clip(sm['carState'].aEgo, ACCEL_MIN, ACCEL_MAX)
      self.a_cruise = self.output_a_target
      self.curve_speed.reset()

    # Prevent divergence, smooth in current v_ego
    self.v_desired_filter.x = max(0.0, self.v_desired_filter.update(v_ego))

    # No change cost when user is controlling the speed, or when standstill
    prev_accel_constraint = not (reset_state or sm['carState'].standstill)

    # Get new v_cruise and a_target from Smart Cruise Control and Speed Limit Assist
    v_cruise, self.output_a_target = LongitudinalPlannerSP.update_targets(self, sm, self.v_desired_filter.x, self.output_a_target, v_cruise)

    self.mpc.set_weights(prev_accel_constraint, personality=personality)
    self.mpc.set_cur_state(self.v_desired_filter.x, self.output_a_target)
    self.mpc.update(sm['radarState'], personality=personality)

    self.v_desired_trajectory = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC, self.mpc.v_solution)
    self.a_desired_trajectory = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC, self.mpc.a_solution)
    self.j_desired_trajectory = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC[:-1], self.mpc.j_solution)

    # TODO counter is only needed because radar is glitchy, remove once radar is gone
    self.fcw = self.mpc.crash_cnt > 2 and not sm['carState'].standstill
    if self.fcw:
      cloudlog.info("FCW triggered")

    # Save starting point for next iteration
    a_prev = self.output_a_target

    action_t =  self.CP.longitudinalActuatorDelay + DT_MDL
    output_a_target_mpc = get_accel_from_plan(self.v_desired_trajectory, self.a_desired_trajectory, CONTROL_N_T_IDX,
                                              action_t=action_t)
    output_should_stop_mpc = should_stop(v_ego, output_a_target_mpc)
    output_a_target_e2e = sm['modelV2'].action.desiredAcceleration
    output_should_stop_e2e = sm['modelV2'].action.shouldStop

    is_e2e = self.is_e2e(sm)

    self.a_cruise = get_cruise_accel(is_e2e, v_cruise, v_ego,
                                     self.a_cruise, steer_angle_without_offset, self.CP, self.dt,
                                     accel_coast, self.allow_throttle)
    cruise_should_stop = should_stop(v_ego, self.a_cruise)

    candidates = [(output_a_target_mpc, self.mpc.source, output_should_stop_mpc),
                  (self.a_cruise, LongitudinalPlanSource.cruise, cruise_should_stop)]

    # Tesla-only curve-speed assist: use the model's predicted yaw rate and speed.
    # It contributes a bounded soft candidate in both E2E and cruise operation;
    # lower MPC/E2E/FCW acceleration requests remain dominant in min arbitration.
    if self.is_tesla and bool(sm['selfdriveState'].enabled) and not long_control_off:
      _orientation = sm['carControl'].orientationNED
      _roll = float(_orientation[0]) if len(_orientation) == 3 else 0.0
      _curve_offset = self.curve_speed.update(sm['modelV2'], _roll)
      if _curve_offset < -1e-3:
        candidates.append((self.a_cruise + _curve_offset, LongitudinalPlanSource.cruise, False))
    else:
      self.curve_speed.reset()

    # Tesla-only short pre-deceleration on a newly detected close cut-in.
    _lead_one = sm['radarState'].leadOne
    _cutin_on, _a_cutin = self.cutin_pre_decel.update(
      v_ego=v_ego,
      engaged=bool(sm['selfdriveState'].enabled) and self.is_tesla,
      gas_pressed=bool(sm['carState'].gasPressed),
      lead_status=bool(_lead_one.present),
      d_rel=float(_lead_one.dRel),
      v_rel=float(_lead_one.vRel),
      dt=self.dt,
    )
    if _cutin_on:
      candidates.append((_a_cutin, LongitudinalPlanSource.cruise, False))

    # Tesla-only brief pre-coast when a recently tracked approaching lead temporarily drops out.
    _leads_v3 = sm['modelV2'].leadsV3
    _lead_prob = float(_leads_v3[0].prob) if len(_leads_v3) > 0 else 0.0
    _dropout_on, _a_dropout = self.lead_dropout_pre_coast.update(
      v_ego=v_ego,
      engaged=bool(sm['selfdriveState'].enabled) and self.is_tesla,
      gas_pressed=bool(sm['carState'].gasPressed),
      lead_status=bool(_lead_one.present),
      d_rel=float(_lead_one.dRel),
      v_rel=float(_lead_one.vRel),
      e2e_a=float(sm['modelV2'].action.desiredAcceleration),
      lead_prob=_lead_prob,
      dt=self.dt,
    )
    if _dropout_on:
      candidates.append((_a_dropout, LongitudinalPlanSource.cruise, False))

    # Tesla-only early pre-braking from a sustained, reliable radar lead deceleration estimate.
    # This is a soft candidate only; the minimum-acceleration arbitration below preserves stronger MPC/E2E/FCW braking.
    _brake_on, _a_lead_brake = self.lead_brake_anticipation.update(
      v_ego=v_ego,
      engaged=bool(sm['selfdriveState'].enabled) and self.is_tesla and not long_control_off,
      sensors_valid=sm.all_checks(['radarState']) and bool(sm['carState'].canValid),
      gas_pressed=bool(sm['carState'].gasPressed),
      lead_present=bool(_lead_one.present),
      d_rel=float(_lead_one.dRel),
      v_rel=float(_lead_one.vRel),
      a_lead=float(_lead_one.aLeadK),
      lead_prob=float(_lead_one.modelProb),
      stock_fcw=bool(sm['carState'].stockFcw),
      force_decel=bool(sm['controlsState'].forceDecel),
      dt=self.dt,
    )
    if _brake_on:
      candidates.append((_a_lead_brake, LongitudinalPlanSource.cruise, False))

    # Tesla OEM forward-collision warning assistance is independent of cut-in and dropout toggles.
    _fcw_on, _a_fcw = self.stock_fcw_assist.update(
      v_ego=v_ego,
      engaged=bool(sm['selfdriveState'].enabled) and self.is_tesla and not long_control_off and bool(sm['carState'].canValid),
      gas_pressed=bool(sm['carState'].gasPressed),
      stock_fcw=bool(sm['carState'].stockFcw),
      dt=self.dt,
    )
    if _fcw_on:
      candidates.append((_a_fcw, LongitudinalPlanSource.cruise, False))
    # Low-speed Tesla lead pull-away assist only lifts the E2E acceleration floor.
    # MPC/cruise remain independent candidates and can still request lower acceleration/braking.
    if is_e2e:
      _lead_launch = sm['radarState'].leadOne
      _launch_on, _a_launch = self.lead_pullaway_launch.update(
        v_ego=v_ego,
        engaged=bool(sm['selfdriveState'].enabled) and self.is_tesla and not long_control_off,
        sensors_valid=sm.all_checks(['radarState', 'modelV2']),
        gas_pressed=bool(sm['carState'].gasPressed),
        red_light_blocking=bool(output_should_stop_e2e),
        lead_present=bool(_lead_launch.present),
        d_rel=float(_lead_launch.dRel),
        v_lead=float(_lead_launch.vLead),
        v_rel=float(_lead_launch.vRel),
        mpc_a=float(output_a_target_mpc),
        mpc_should_stop=bool(output_should_stop_mpc),
        e2e_a=float(output_a_target_e2e),
        e2e_should_stop=bool(output_should_stop_e2e),
        stock_fcw=bool(sm['carState'].stockFcw),
        force_decel=bool(sm['controlsState'].forceDecel),
        dt=self.dt,
      )
      if _launch_on:
        output_a_target_e2e = max(output_a_target_e2e, _a_launch)
      candidates.append((output_a_target_e2e, LongitudinalPlanSource.e2e, output_should_stop_e2e))
    else:
      self.lead_pullaway_launch.reset()

    output_a_target, self.mpc.source, _ = min(candidates, key=lambda c: c[0])
    self.output_should_stop = any(should_stop for _, _, should_stop in candidates)
    self.output_a_target = np.clip(output_a_target, ACCEL_MIN, ACCEL_MAX)

    self.v_desired_filter.x = self.v_desired_filter.x + self.dt * (self.output_a_target + a_prev) / 2.0

  def publish(self, sm, pm):
    plan_send = messaging.new_message('longitudinalPlan')

    plan_send.valid = sm.all_checks()

    longitudinalPlan = plan_send.longitudinalPlan
    longitudinalPlan.modelMonoTime = sm.logMonoTime['modelV2']
    longitudinalPlan.processingDelay = (plan_send.logMonoTime / 1e9) - sm.logMonoTime['modelV2']
    longitudinalPlan.solverExecutionTime = self.mpc.solve_time

    longitudinalPlan.speeds = self.v_desired_trajectory.tolist()
    longitudinalPlan.accels = self.a_desired_trajectory.tolist()
    longitudinalPlan.jerks = self.j_desired_trajectory.tolist()

    longitudinalPlan.hasLead = sm['radarState'].leadOne.present
    longitudinalPlan.longitudinalPlanSource = self.mpc.source
    longitudinalPlan.fcw = self.fcw

    longitudinalPlan.aTarget = float(self.output_a_target)
    longitudinalPlan.shouldStop = bool(self.output_should_stop)
    longitudinalPlan.allowBrake = True
    longitudinalPlan.allowThrottle = bool(self.allow_throttle)

    pm.send('longitudinalPlan', plan_send)

    self.publish_longitudinal_plan_sp(sm, pm)
