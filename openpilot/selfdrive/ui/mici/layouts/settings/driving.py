from openpilot.cereal import log
from opendbc.sunnypilot.car.tesla.values import TeslaFlagsSP

from openpilot.system.ui.widgets.scroller import NavScroller
from openpilot.selfdrive.ui.mici.widgets.button import BigParamControl, BigMultiParamToggle
from openpilot.system.ui.lib.application import gui_app
from openpilot.selfdrive.ui.mici.layouts.settings.initial_cruise_speed import InitialCruiseSpeedButton
from openpilot.selfdrive.ui.layouts.settings.common import restart_needed_callback
from openpilot.selfdrive.ui.ui_state import ui_state

PERSONALITY_TO_INT = log.LongitudinalPersonality.schema.enumerants


class DrivingLayoutMici(NavScroller):
  def __init__(self):
    super().__init__()

    self._personality_toggle = BigMultiParamToggle("跟车距离", "LongitudinalPersonality", ["激进", "标准", "舒适"],
                                                   description="推荐使用标准模式。\n" +
                                                               "激进：跟车更近，加减速更果断。\n" +
                                                               "舒适：留出更大安全车距。\n" +
                                                               "支持方向盘车距按键实时切换。")
    self._initial_cruise_speed = InitialCruiseSpeedButton()
    self._initial_cruise_speed.set_visible(lambda: ui_state.CP is not None and ui_state.has_longitudinal_control and not ui_state.CP.pcmCruise)
    ldw_toggle = BigParamControl("车道偏离预警", "IsLdwEnabled",
                                 description="车速高于 50 km/h 且未打转向灯偏离车道线时发出提醒。")
    always_on_dm_toggle = BigParamControl("全时驾驶员监控", "AlwaysOnDM", description="未开启辅助驾驶时也保持驾驶员监控。")
    enable_openpilot = BigParamControl("启用 sunnypilot", "OpenpilotEnabledToggle", toggle_callback=restart_needed_callback,
                                       description="开启以使用 sunnypilot 辅助驾驶。\n关闭后恢复车辆原厂辅助驾驶。")

    # Tesla-only controls are placed in the existing Mici「驾驶」page.
    # Keep the same Params keys used by the SunnyPilot Tesla settings.
    self._tesla_traffic_signal_toggle = BigParamControl(
      "Tesla 红绿灯控制（测试）", "TeslaTrafficSignalControlEnabled",
      description="启用 Tesla 红绿灯识别：确认红灯时停车，在确认绿灯且路径安全时恢复行驶。\n"
                  "此功能仍处于测试阶段，请先在封闭、可控环境中验证。"
    )
    self._tesla_coop_steering_toggle = BigParamControl(
      "Tesla 协同转向", "TeslaCoopSteering",
      description="允许驾驶员在 openpilot 接管期间对方向盘施加有限的转向输入。\n"
                  "低速或弯道中可能出现转向振荡；如出现异常，请关闭此功能。"
    )
    self._tesla_mads_screen_button = BigMultiParamToggle(
      "Tesla 屏幕手势激活 MADS", "TeslaMadsScreenButton",
      ["关闭", "三指", "四指", "五指"],
      description="通过在中控屏上使用多指按压切换 MADS。\n"
                  "选择更高的手指数可降低误触发概率。"
    )

    self._scroller.add_widgets([
      self._personality_toggle,
      self._initial_cruise_speed,
      always_on_dm_toggle,
      ldw_toggle,
      enable_openpilot,
      self._tesla_traffic_signal_toggle,
      self._tesla_coop_steering_toggle,
      self._tesla_mads_screen_button,
    ])

    # Refreshable parameter controls. Tesla controls are hidden on non-Tesla cars.
    self._refresh_toggles = (
      ("IsLdwEnabled", ldw_toggle),
      ("AlwaysOnDM", always_on_dm_toggle),
      ("OpenpilotEnabledToggle", enable_openpilot),
      ("TeslaTrafficSignalControlEnabled", self._tesla_traffic_signal_toggle),
      ("TeslaCoopSteering", self._tesla_coop_steering_toggle),
    )

    enable_openpilot.set_enabled(lambda: not ui_state.engaged)
    always_on_dm_toggle.set_enabled(not ui_state.params.get_bool("AlwaysOnDMLock"))

    if ui_state.params.get_bool("ShowDebugInfo"):
      gui_app.set_show_touches(True)
      gui_app.set_show_fps(True)

    ui_state.add_engaged_transition_callback(self._update_toggles)
    self._update_tesla_controls()

  def _is_tesla(self) -> bool:
    return ui_state.CP is not None and ui_state.CP.brand.lower() == "tesla"

  def _update_tesla_controls(self):
    is_tesla = self._is_tesla()
    has_vehicle_bus = (
      is_tesla and ui_state.CP_SP is not None and
      bool(ui_state.CP_SP.flags & TeslaFlagsSP.HAS_VEHICLE_BUS)
    )

    self._tesla_traffic_signal_toggle.set_visible(is_tesla)
    self._tesla_coop_steering_toggle.set_visible(is_tesla)
    self._tesla_mads_screen_button.set_visible(has_vehicle_bus)

    # Match the existing Tesla settings behavior: these options are editable offroad only.
    can_change = ui_state.is_offroad()
    self._tesla_traffic_signal_toggle.set_enabled(can_change)
    self._tesla_coop_steering_toggle.set_enabled(can_change)
    self._tesla_mads_screen_button.set_enabled(can_change)

  def _update_state(self):
    super()._update_state()

    if ui_state.sm.updated["selfdriveState"]:
      personality = PERSONALITY_TO_INT[ui_state.sm["selfdriveState"].personality]
      if personality != ui_state.personality and ui_state.started:
        self._personality_toggle.set_value(self._personality_toggle._options[personality])
      ui_state.personality = personality

    self._update_tesla_controls()

  def show_event(self):
    super().show_event()
    self._update_toggles()

  def _update_toggles(self):
    ui_state.update_params()
    self._initial_cruise_speed.refresh()

    if ui_state.CP is not None:
      self._personality_toggle.set_visible(ui_state.has_longitudinal_control)

    # Refresh toggles from Params to mirror changes made outside this page.
    for key, item in self._refresh_toggles:
      item.set_checked(ui_state.params.get_bool(key))

    # TeslaMadsScreenButton is an integer selector (Off / 3 / 4 / 5 fingers).
    self._tesla_mads_screen_button._load_value()
    self._update_tesla_controls()
