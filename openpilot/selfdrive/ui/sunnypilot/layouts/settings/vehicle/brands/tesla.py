"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
from opendbc.sunnypilot.car.tesla.values import TeslaFlagsSP
from openpilot.selfdrive.ui.sunnypilot.layouts.settings.vehicle.brands.base import BrandSettings
from openpilot.selfdrive.ui.sunnypilot.layouts.settings.vehicle.brands.tesla_control import TeslaControlSettingsAdapter
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.selfdrive.ui.sunnypilot.tesla_settings import CHOICES, TITLES, option_kwargs
from openpilot.system.ui.lib.multilang import tr, trf
from openpilot.system.ui.sunnypilot.widgets.list_view import multiple_button_item_sp, toggle_item_sp, option_item_sp

COOP_STEERING_MIN_KMH = 23
OEM_STEERING_MIN_KMH = 48
KM_TO_MILE = 0.621371


class TeslaSettings(BrandSettings):
  def __init__(self):
    super().__init__()
    self.control_profile = TeslaControlSettingsAdapter()
    self.coop_steering_toggle = toggle_item_sp(tr(TITLES["TeslaCoopSteering"]), "", param="TeslaCoopSteering")
    self.mads_screen_button = multiple_button_item_sp(
      title=lambda: tr(TITLES["TeslaMadsScreenButton"]),
      description="",
      buttons=[lambda label=label: tr(label) for label, _ in CHOICES["TeslaMadsScreenButton"]],
      param="TeslaMadsScreenButton",
      inline=False,
    )
    self.blindspot_ambient_toggle = toggle_item_sp(
      tr(TITLES["TeslaBlindspotAmbientEnabled"]),
      tr("检测到盲区时，对应侧常亮红色。按车机深浅色模式自动切换昼夜亮度，缺失时参考近光灯状态。"), param="TeslaBlindspotAmbientEnabled")
    self.highway_blindspot_toggle = toggle_item_sp(
      tr(TITLES["TeslaHighwayBlindspotAvoidance"]),
      tr("Above 60 km/h, apply a small in-lane steering bias away from a single-side Tesla blindspot warning. Disabled by default; suppressed during lane changes, turn signals, driver steering, both-side warnings, and tighter curves."),
      param="TeslaHighwayBlindspotAvoidance")
    self.visual_radar_side_avoidance_toggle = toggle_item_sp(
      tr(TITLES["TeslaVisualRadarSideAvoidance"]),
      tr("Use radar and vision leads with lane-line and road-edge clearance to make a small in-lane offset around a slow or encroaching roadside obstacle. 20–80 km/h only; disabled by default; suppressed during lane changes, turn signals, driver steering, either blindspot warning, tight curves, or insufficient clearance. Does not use P4 sensors."),
      param="TeslaVisualRadarSideAvoidance")
    self.cutin_pre_decel_toggle = toggle_item_sp(
      tr(TITLES["TeslaCutInPreDecel"]),
      tr("On Tesla vehicles, add a short, gentle pre-deceleration when a new close lead cuts into the lane (4–32 m, approaching faster than 1.2 m/s). Limited to 1.5 s and about -0.5 to -1.2 m/s² with jerk limiting. The normal longitudinal MPC can still request stronger braking. Disabled by default."),
      param="TeslaCutInPreDecel")
    self.lead_dropout_pre_coast_toggle = toggle_item_sp(
      tr(TITLES["TeslaLeadDropoutPreCoast"]),
      tr("On Tesla vehicles, briefly add gentle pre-coasting when a recently tracked approaching lead disappears from radar, only when the vision lead probability remains at least 0.15 and the end-to-end model also requests deceleration. Limited to 1.5 s and -1.0 m/s² with jerk limiting. Disabled by default."),
      param="TeslaLeadDropoutPreCoast")
    self.auto_personality_toggle = toggle_item_sp(
      tr(TITLES["TeslaAutoDrivingPersonality"]),
      tr("Automatically adjusts longitudinal following personality with vehicle speed: standard in city and medium-speed driving, relaxed at highway speeds. Uses hysteresis to avoid frequent switching. At low speed, aggressive is retained only when the driver's selected personality is aggressive. Disabled by default."),
      param="TeslaAutoDrivingPersonality")
    self.auto_lane_change_smoothing_toggle = toggle_item_sp(
      tr(TITLES["TeslaAutoLaneChangeSmoothing"]),
      tr("Automatically smooth Tesla lane changes at highway speeds (enter at 75 km/h, exit below 65 km/h). City driving keeps stock response. The speed tier is held during a maneuver; curvature-rate limiting tapers out after the lane change. Disabled by default."),
      param="TeslaAutoLaneChangeSmoothing")
    self.stock_fcw_assist_toggle = toggle_item_sp(
      tr(TITLES["TeslaStockFcwAssist"]),
      tr("Use Tesla's OEM forward-collision-warning signal to request a brief, jerk-limited pre-brake while openpilot longitudinal control is active. Holds for up to 0.8 s, ramps toward -2.4 m/s² at 3.0 m/s³, and releases smoothly. Stronger MPC braking is never limited. Disabled by default; this is an assist, not a replacement for Tesla AEB."),
      param="TeslaStockFcwAssist")
    self.lead_pullaway_launch_toggle = toggle_item_sp(
      tr(TITLES["TeslaLeadPullawayLaunchAssist"]),
      tr("In stop-and-go traffic below 12.6 km/h, gently assist when a valid radar lead is clearly pulling away. Requires positive MPC acceleration, no E2E stop/emergency braking, no driver throttle, and valid radar/model data. Uses a conservative 0.55–1.40 m/s² ramp with jerk limiting, capped below 20 km/h and 6 seconds. This C4 version does not include the optional P4 ultrasonic obstacle guard. Disabled by default."),
      param="TeslaLeadPullawayLaunchAssist")
    self.lead_brake_anticipation_toggle = toggle_item_sp(
      tr(TITLES["TeslaLeadBrakeAnticipation"]),
      tr("On Tesla vehicles, add a brief, gentle pre-brake when a reliable radar lead is braking (8–65 m, lead probability ≥0.65, filtered lead acceleration ≤−0.8 m/s² for 0.15 s). Limited to about −0.25 to −0.85 m/s² with jerk limiting and a 2.5 s maximum window. Stronger MPC, E2E, FCW, and force-decel braking remain in control. Disabled by default."),
      param="TeslaLeadBrakeAnticipation")
    self.blindspot_ambient_day_brightness = option_item_sp(
      param="TeslaBlindspotAmbientDayBrightness", title=lambda: tr(TITLES["TeslaBlindspotAmbientDayBrightness"]),
      description=tr("白天使用的百分比亮度，0–100%。"), **option_kwargs("TeslaBlindspotAmbientDayBrightness"), inline=True)
    self.blindspot_ambient_brightness = option_item_sp(
      param="TeslaBlindspotAmbientBrightness", title=lambda: tr(TITLES["TeslaBlindspotAmbientBrightness"]),
      description=tr("夜间使用的百分比亮度，0–100%。"), **option_kwargs("TeslaBlindspotAmbientBrightness"), inline=True)
    self.items = [self.control_profile.radar_backend, self.coop_steering_toggle,
                  self.mads_screen_button, self.control_profile.traffic_control_mode,
                  self.control_profile.traffic_stop_reference,
                  self.control_profile.traffic_control_max_speed,
                  self.control_profile.settings_button, self.highway_blindspot_toggle,
                  self.visual_radar_side_avoidance_toggle, self.cutin_pre_decel_toggle,
                  self.lead_dropout_pre_coast_toggle, self.auto_personality_toggle, self.auto_lane_change_smoothing_toggle, self.stock_fcw_assist_toggle, self.lead_pullaway_launch_toggle, self.lead_brake_anticipation_toggle, self.blindspot_ambient_toggle,
                  self.blindspot_ambient_day_brightness, self.blindspot_ambient_brightness]

  def update_settings(self):
    is_metric = ui_state.is_metric
    unit = "km/h" if is_metric else "mph"

    display_value_coop = COOP_STEERING_MIN_KMH if is_metric else round(COOP_STEERING_MIN_KMH * KM_TO_MILE)
    display_value_oem = OEM_STEERING_MIN_KMH if is_metric else round(OEM_STEERING_MIN_KMH * KM_TO_MILE)

    coop_steering_disabled_msg = tr("Enable \"Always Offroad\" in Device panel, or turn vehicle off to toggle.")
    coop_steering_warning = trf(
      "Warning: May experience steering oscillations below {speed} {unit} during turns, recommend disabling this feature if you experience these.",
      speed=display_value_oem, unit=unit,
    )
    coop_steering_desc = (
      f"<b>{coop_steering_warning}</b><br><br>" +
      f"{tr('Allows the driver to provide limited steering input while openpilot is engaged.')}<br>" +
      f"{trf('Only works above {speed} {unit}.', speed=display_value_coop, unit=unit)}"
    )

    if not ui_state.is_offroad():
      coop_steering_desc = f"<b>{coop_steering_disabled_msg}</b><br><br>{coop_steering_desc}"

    self.coop_steering_toggle.set_description(coop_steering_desc)
    self.coop_steering_toggle.action_item.set_enabled(ui_state.is_offroad())

    self.control_profile.update_settings()
    self.highway_blindspot_toggle.action_item.set_enabled(ui_state.is_offroad())
    self.visual_radar_side_avoidance_toggle.action_item.set_enabled(ui_state.is_offroad())
    self.cutin_pre_decel_toggle.action_item.set_enabled(ui_state.is_offroad())
    self.lead_dropout_pre_coast_toggle.action_item.set_enabled(ui_state.is_offroad())
    self.auto_personality_toggle.action_item.set_enabled(ui_state.is_offroad())
    self.auto_lane_change_smoothing_toggle.action_item.set_enabled(ui_state.is_offroad())
    self.stock_fcw_assist_toggle.action_item.set_enabled(ui_state.is_offroad())
    self.lead_pullaway_launch_toggle.action_item.set_enabled(ui_state.is_offroad())
    self.lead_brake_anticipation_toggle.action_item.set_enabled(ui_state.is_offroad())
    self.blindspot_ambient_brightness.action_item.set_enabled(ui_state.params.get_bool("TeslaBlindspotAmbientEnabled"))
    self.blindspot_ambient_day_brightness.action_item.set_enabled(ui_state.params.get_bool("TeslaBlindspotAmbientEnabled"))

    has_vehicle_bus = ui_state.CP_SP is not None and bool(ui_state.CP_SP.flags & TeslaFlagsSP.HAS_VEHICLE_BUS)
    self.mads_screen_button.set_visible(has_vehicle_bus)

    mads_screen_button_desc = (
      f"{tr('Use a multi-finger press on the infotainment screen to toggle MADS.')} " +
      f"{tr('This allows the use of full MADS functionality when enabled.')}<br><br>" +
      f"{tr('Selecting a higher finger count may reduce accidental activations.')}<br><br>" +
      f"<b>{tr('Note: Setting this to Off will reset your MADS settings to default.')}</b>"
    )
    if not ui_state.is_offroad():
      mads_screen_button_disabled_msg = tr("Enable \"Always Offroad\" in Device panel, or turn vehicle off to change.")
      mads_screen_button_desc = f"<b>{mads_screen_button_disabled_msg}</b><br><br>{mads_screen_button_desc}"
    self.mads_screen_button.set_description(mads_screen_button_desc)
    self.mads_screen_button.action_item.set_enabled(ui_state.is_offroad())
