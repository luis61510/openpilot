from __future__ import annotations

from dataclasses import dataclass

import pyray as rl

from openpilot.common.constants import CV

from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.selfdrive.ui.onroad.hud_renderer import UI_CONFIG
from openpilot.sunnypilot.selfdrive.traffic_control.controller import TrafficControlPhase
from openpilot.system.ui.lib.application import gui_app, FontWeight
from openpilot.system.ui.widgets import Widget


RED = rl.Color(255, 72, 72, 255)
AMBER = rl.Color(255, 190, 50, 255)
GREEN = rl.Color(53, 220, 118, 255)
LAMP_OFF = rl.Color(65, 69, 76, 220)
BORDER = rl.Color(255, 255, 255, 38)
TRAFFIC_CARD_WIDTH = 128.0
TRAFFIC_CARD_HEIGHT = 256.0
TRAFFIC_CARD_TOP_OFFSET = 47.0
TRAFFIC_LIGHT_HOUSING_WIDTH = 104.0
TRAFFIC_LIGHT_HOUSING_HEIGHT = 232.0
TRAFFIC_LIGHT_RADIUS = 20.0
CONTROL_OUTLINE = rl.Color(64, 156, 255, 255)


def traffic_card_rect(rect: rl.Rectangle, compact: bool = False) -> rl.Rectangle:
  if compact:
    # Anchor the lamp at the very top-left edge of the compact HUD.
    # Keep the 40px lamp size and leave the longitudinal indicator untouched.
    return rl.Rectangle(rect.x + 8, rect.y + 8, 40, 40)
  return rl.Rectangle(
    rect.x + 46.0,
    rect.y + UI_CONFIG.header_height + TRAFFIC_CARD_TOP_OFFSET,
    TRAFFIC_CARD_WIDTH,
    TRAFFIC_CARD_HEIGHT,
  )


def draw_up_arrow(center: rl.Vector2, radius: float, color: rl.Color) -> None:
  """Draw a compact upward arrow using three filled triangles."""
  head_tip = rl.Vector2(center.x, center.y - radius * 1.25)
  head_left = rl.Vector2(center.x - radius * 1.02, center.y - radius * 0.15)
  head_right = rl.Vector2(center.x + radius * 1.02, center.y - radius * 0.15)
  shaft_left_top = rl.Vector2(center.x - radius * 0.30, center.y - radius * 0.15)
  shaft_right_top = rl.Vector2(center.x + radius * 0.30, center.y - radius * 0.15)
  shaft_left_bottom = rl.Vector2(center.x - radius * 0.30, center.y + radius * 1.25)
  shaft_right_bottom = rl.Vector2(center.x + radius * 0.30, center.y + radius * 1.25)

  rl.draw_triangle(head_tip, head_left, head_right, color)
  rl.draw_triangle(shaft_left_top, shaft_left_bottom, shaft_right_bottom, color)
  rl.draw_triangle(shaft_left_top, shaft_right_bottom, shaft_right_top, color)



def draw_down_arrow(center: rl.Vector2, radius: float, color: rl.Color) -> None:
  """Draw a compact downward arrow matching the upward-arrow geometry."""
  head_tip = rl.Vector2(center.x, center.y + radius * 1.25)
  head_left = rl.Vector2(center.x - radius * 1.02, center.y + radius * 0.15)
  head_right = rl.Vector2(center.x + radius * 1.02, center.y + radius * 0.15)
  shaft_left_top = rl.Vector2(center.x - radius * 0.30, center.y - radius * 1.25)
  shaft_right_top = rl.Vector2(center.x + radius * 0.30, center.y - radius * 1.25)
  shaft_left_bottom = rl.Vector2(center.x - radius * 0.30, center.y + radius * 0.15)
  shaft_right_bottom = rl.Vector2(center.x + radius * 0.30, center.y + radius * 0.15)

  # Keep the same triangle winding as draw_up_arrow so the arrowhead is not culled.
  rl.draw_triangle(head_tip, head_right, head_left, color)
  rl.draw_triangle(shaft_left_top, shaft_left_bottom, shaft_right_bottom, color)
  rl.draw_triangle(shaft_left_top, shaft_right_bottom, shaft_right_top, color)

def traffic_control_highlighted(state: TrafficSignalDisplayState) -> bool:
  # Blue means control is applied in the current plan.
  return bool(state.visible and state.control_active and not state.driver_override_active
              and state.phase not in (int(TrafficControlPhase.off), int(TrafficControlPhase.passed)))


@dataclass(frozen=True)
class TrafficSignalDisplayState:
  visible: bool = False
  has_signal: bool = False
  control_active: bool = False
  driver_override_active: bool = False
  light_state: int = 0
  phase: int = int(TrafficControlPhase.off)
  flashing: bool = False

  @classmethod
  def from_raw_observation(cls, target, *, valid: bool = True) -> TrafficSignalDisplayState:
    """Display fresh Tesla traffic-light recognition without requesting control."""
    if not valid or not bool(target.available):
      return cls()
    light = int(target.lightState)
    distance = float(target.distance)
    has_signal = bool(
      int(target.quality) > 0
      and 0.0 <= distance <= 200.0
      and light in (1, 2, 3)
    )
    return cls(
      visible=has_signal,
      has_signal=has_signal,
      control_active=False,
      driver_override_active=False,
      light_state=light,
      phase=int(TrafficControlPhase.off),
      flashing=False,
    )

  @classmethod
  def from_plan(cls, target, *, valid: bool = True) -> TrafficSignalDisplayState:
    if not valid:
      return cls()
    phase = int(target.phase)
    mode = int(target.mode)
    light = int(target.lightState)
    raw_distance = float(target.rawDistance)
    # Explicit DBC OFF (4) has no ordinary RED/GREEN quality. Only a confirmed
    # flash STOP may animate it as the dark half of a flashing-green signal.
    confirmed_off_flash = phase == int(TrafficControlPhase.flashingGreenStop) and light == 4
    has_signal = bool(
      (int(target.quality) > 0 or confirmed_off_flash)
      and 0.0 <= raw_distance <= 200.0
      and (0 <= light <= 3 or confirmed_off_flash)
      and phase != int(TrafficControlPhase.passed)
    )
    return cls(
      visible=mode == 4,
      has_signal=has_signal,
      control_active=bool(target.applied),
      driver_override_active=bool(target.driverOverrideActive),
      light_state=light,
      phase=phase,
      flashing=has_signal and phase == int(TrafficControlPhase.flashingGreenStop),
    )


_latest_traffic_display_state = TrafficSignalDisplayState()
_latest_traffic_display_frame = 0


def write_traffic_ui_debug(target, sm) -> None:
  plan_available = bool(
    sm.seen["longitudinalPlanSP"]
    and sm.alive["longitudinalPlanSP"]
    and sm.valid["longitudinalPlanSP"]
  )
  target.trafficPlanAvailable = plan_available
  if plan_available:
    plan = sm["longitudinalPlanSP"].teslaTrafficControl
    target.trafficPlanMonoTime = int(sm.logMonoTime["longitudinalPlanSP"])
    target.trafficPlanLightState = int(plan.lightState)
    target.trafficPlanPhase = int(plan.phase)
  target.trafficDisplayFrame = _latest_traffic_display_frame
  target.trafficDisplayedVisible = _latest_traffic_display_state.visible
  target.trafficDisplayedHasSignal = _latest_traffic_display_state.has_signal
  target.trafficDisplayedLightState = _latest_traffic_display_state.light_state
  target.trafficDisplayedPhase = _latest_traffic_display_state.phase
  target.trafficDisplayedControlActive = _latest_traffic_display_state.control_active


class TrafficControlRenderer(Widget):
  """Single-lamp traffic signal driven by the already-published final plan."""

  def __init__(self, *, compact: bool = False) -> None:
    super().__init__()
    self.compact = compact
    self.state = TrafficSignalDisplayState()
    self._speed_font = gui_app.font(FontWeight.BOLD)

  def update(self) -> None:
    global _latest_traffic_display_frame, _latest_traffic_display_state
    sm = ui_state.sm
    engaged = bool(sm.seen["selfdriveState"] and sm.alive["selfdriveState"] and
                    sm.valid["selfdriveState"] and sm["selfdriveState"].enabled)

    if self.compact and not engaged:
      # Mici remains a recognition-only display while OP is disengaged.
      # Read the already-published carStateSP observation; never enable
      # traffic-control actions or read CAN directly from the UI.
      raw_valid = bool(sm.seen["carStateSP"] and sm.alive["carStateSP"] and
                       sm.valid["carStateSP"])
      self.state = TrafficSignalDisplayState.from_raw_observation(
        sm["carStateSP"].teslaTrafficControl,
        valid=raw_valid,
      )
    elif not sm.alive["longitudinalPlanSP"] or not sm.valid["longitudinalPlanSP"]:
      self.state = TrafficSignalDisplayState()
    else:
      # While OP is engaged, preserve the existing final-plan display logic.
      self.state = TrafficSignalDisplayState.from_plan(
        sm["longitudinalPlanSP"].teslaTrafficControl,
        valid=bool(sm.valid["longitudinalPlanSP"]),
      )
    _latest_traffic_display_state = self.state
    _latest_traffic_display_frame = gui_app.frame

  def _render_cruise_speed_sign(self, icon: rl.Rectangle) -> None:
    """Draw Tesla's current cruise set speed as a European-style limit sign."""
    if not self.compact:
      return

    sm = ui_state.sm
    car_state_valid = bool(
      sm.seen["carState"] and sm.alive["carState"] and sm.valid["carState"]
    )
    if not car_state_valid:
      return

    cruise = sm["carState"].cruiseState
    cruise_speed = float(cruise.speedCluster)
    if not bool(cruise.enabled) or cruise_speed <= 0.0:
      return

    speed_conversion = CV.MS_TO_KPH if ui_state.is_metric else CV.MS_TO_MPH
    speed_text = str(round(cruise_speed * speed_conversion))

    # Enlarge the sign and its white center so the red border stays clear
    # of the digits, including wider three-digit speed values.
    sign_diameter = 72.0
    # Place the speed sign directly below the compact traffic lamp,
    # centered on the lamp rather than beside it.
    sign_center = rl.Vector2(icon.x + icon.width / 2,
                             icon.y + icon.height + 8.0 + sign_diameter / 2)
    rl.draw_circle_v(sign_center, sign_diameter / 2, rl.Color(235, 0, 0, 255))
    rl.draw_circle_v(sign_center, sign_diameter * 0.40, rl.Color(250, 250, 250, 255))

    font_size = 37.0 if len(speed_text) <= 2 else 30.0
    text_size = rl.measure_text_ex(self._speed_font, speed_text, font_size, 0)
    text_position = rl.Vector2(
      sign_center.x - text_size.x / 2,
      sign_center.y - text_size.y / 2,
    )
    rl.draw_text_ex(self._speed_font, speed_text, text_position, font_size, 0, rl.Color(12, 12, 12, 255))

  def _render(self, rect: rl.Rectangle) -> None:
    icon = traffic_card_rect(rect, self.compact)
    if not self.state.visible:
      # The cruise-speed sign is independent of traffic-light recognition.
      self._render_cruise_speed_sign(icon)
      return
    scale = icon.width / TRAFFIC_CARD_WIDTH
    # Main HUD traffic indicator: one circular lamp instead of a vertical
    # three-lamp traffic-light housing.
    if self.compact:
      # Keep the 40px circular housing at the upper-left position returned above.
      housing = rl.Rectangle(icon.x, icon.y, 40, 40)
      radius = 16.0
      outline_width = 1.5
    else:
      housing = rl.Rectangle(icon.x + 32, icon.y + 20, 64, 64)
      radius = 19.0
      outline_width = 2.0
    highlighted = traffic_control_highlighted(self.state)
    if highlighted:
      rl.draw_rectangle_rounded(icon, 0.6, 24, rl.Color(CONTROL_OUTLINE.r, CONTROL_OUTLINE.g, CONTROL_OUTLINE.b, 38))
    rl.draw_rectangle_rounded(housing, 0.6, 24, rl.Color(12, 15, 19, 210))
    rl.draw_rectangle_rounded_lines_ex(housing, 0.6, 24, outline_width,
                                       CONTROL_OUTLINE if highlighted else BORDER)

    # One physical-style lamp replaces the former vertical red/amber/green stack.
    # The lamp keeps the same final-plan source and light-state mapping.
    lamp_color = {
      1: RED,
      3: AMBER,
      2: GREEN,
    }.get(self.state.light_state)
    if self.state.flashing and self.state.light_state in (2, 4):
      # DBC OFF (4) is the dark half of a confirmed flashing-green stop phase.
      lamp_on = int(gui_app.frame / max(1, gui_app.target_fps // 2)) % 2 == 0
      lamp_color = GREEN if lamp_on else None

    center = rl.Vector2(housing.x + housing.width / 2, housing.y + housing.height / 2)
    active = self.state.has_signal and lamp_color is not None
    green_arrow = self.state.light_state == 2 or (
      self.state.flashing and self.state.light_state == 4
    )
    if green_arrow:
      arrow_color = lamp_color if active else LAMP_OFF
      if active:
        glow = rl.Color(arrow_color.r, arrow_color.g, arrow_color.b, 42)
        draw_up_arrow(center, radius + (2.0 if self.compact else 7.0), glow)
      draw_up_arrow(center, radius, arrow_color)
    elif self.state.light_state == 1:
      # Red uses a downward arrow, mirrored from the existing green arrow.
      arrow_color = lamp_color if active else LAMP_OFF
      if active:
        glow = rl.Color(arrow_color.r, arrow_color.g, arrow_color.b, 42)
        draw_down_arrow(center, radius + (2.0 if self.compact else 7.0), glow)
      draw_down_arrow(center, radius, arrow_color)
    elif active:
      rl.draw_circle_v(center, radius + (2.0 if self.compact else 7.0),
                       rl.Color(lamp_color.r, lamp_color.g, lamp_color.b, 42))
      rl.draw_circle_v(center, radius, lamp_color)
    else:
      rl.draw_circle_v(center, radius, LAMP_OFF)

    # Read-only cruise speed sign; sourced from Tesla's vehicle-reported set speed.
    self._render_cruise_speed_sign(icon)
