from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from openpilot.selfdrive.ui.mici.onroad import hud_renderer as hr


class _FakeFilter:
  def __init__(self, x=1.0):
    self.x = x

  def update(self, val):
    self.x = float(val)
    return self.x


class TestHudRendererSetSpeed(unittest.TestCase):
  def _make_hud(self):
    hud = object.__new__(hr.HudRenderer)
    hud.is_cruise_set = True
    hud.set_speed = 80.0
    hud._set_speed_changed_time = 10.0
    hud._set_speed_alpha = 0.0
    hud._set_speed_alpha_filter = _FakeFilter(1.0)
    hud._font_display = "display"
    hud._font_semi_bold = "semi_bold"
    return hud

  def _run_draw(self, raylib_major: int):
    hud = self._make_hud()
    fake_rl = SimpleNamespace(
      RAYLIB_VERSION_MAJOR=raylib_major,
      BLANK="BLANK",
      Vector2=lambda x, y: ("vec2", x, y),
      Color=lambda r, g, b, a: ("color", r, g, b, a),
      get_time=lambda: 10.5,
      draw_circle_gradient=Mock(),
      draw_text_ex=Mock(),
    )
    rect = SimpleNamespace(x=92.0, y=0.0, width=444.0, height=240.0)
    fake_status_fade = SimpleNamespace(weight=lambda *_: 0.0)
    with patch.object(hr, "rl", fake_rl), \
         patch.object(hr, "status_fade", fake_status_fade), \
         patch.object(hr, "ui_state", SimpleNamespace(is_metric=True)), \
         patch.object(hr, "tr", lambda s: "最大" if s == "MAX" else s):
      hud._draw_set_speed(rect)
    return fake_rl

  def test_draw_set_speed_raylib5_uses_int_center(self):
    fake_rl = self._run_draw(raylib_major=5)
    fake_rl.draw_circle_gradient.assert_called_once_with(
      173, 81, 81, ("color", 0, 0, 0, 127), "BLANK"
    )
    self.assertEqual(fake_rl.draw_text_ex.call_count, 2)

  def test_draw_set_speed_raylib6_uses_vector2_center(self):
    fake_rl = self._run_draw(raylib_major=6)
    fake_rl.draw_circle_gradient.assert_called_once_with(
      ("vec2", 173.0, 81.0), 81, ("color", 0, 0, 0, 127), "BLANK"
    )
    self.assertEqual(fake_rl.draw_text_ex.call_count, 2)


class TestHudRendererStepNotice(unittest.TestCase):
  def _make_hud(self):
    hud = object.__new__(hr.HudRenderer)
    hud._wheel_notice_poll = 0.0
    hud._wheel_notice_ns = 0
    hud._wheel_notice_kind = ""
    hud._wheel_notice_direction = 0
    hud._wheel_notice_status = ""
    hud._wheel_notice_set_kph = None
    hud._wheel_notice_until = 0.0
    hud._road_speed_status = {}
    hud._font_medium = "medium"
    hud._font_semi_bold = "semi_bold"
    return hud

  def test_update_tracks_auto_step_and_confirmation(self):
    hud = self._make_hud()
    status = {"step_ns": 101, "step_direction": 1, "step_kph": 51, "step_state": "pending"}
    fake_rl = SimpleNamespace(get_time=lambda: 10.0)
    with patch.object(hr, "rl", fake_rl), patch.object(hr.road, "status", return_value=status), \
         patch.object(hr.time, "monotonic_ns", return_value=1000):
      hud._update_wheel_notice()
    self.assertEqual((hud._wheel_notice_kind, hud._wheel_notice_direction), ("auto", 1))
    self.assertEqual((hud._wheel_notice_status, hud._wheel_notice_set_kph), ("pending", 51))

    fake_rl.get_time = lambda: 10.1
    with patch.object(hr, "rl", fake_rl), \
         patch.object(hr.road, "status", return_value=status | {"step_state": "confirmed"}), \
         patch.object(hr.time, "monotonic_ns", return_value=1100):
      hud._update_wheel_notice()
    self.assertEqual(hud._wheel_notice_status, "confirmed")
    self.assertEqual(hud._wheel_notice_set_kph, 51)

  def test_draw_step_notice_shows_direction_value_and_feedback(self):
    hud = self._make_hud()
    hud._wheel_notice_kind = "auto"
    hud._wheel_notice_direction = -1
    hud._wheel_notice_status = "confirmed"
    hud._wheel_notice_set_kph = 49
    hud._wheel_notice_until = 20.0
    fake_rl = SimpleNamespace(
      get_time=lambda: 10.0,
      Vector2=lambda x, y: ("vec2", x, y),
      Color=lambda r, g, b, a: ("color", r, g, b, a),
      draw_rectangle=Mock(),
      draw_text_ex=Mock(),
    )
    rect = SimpleNamespace(x=72.0, y=0.0, width=464.0, height=240.0)
    sm = SimpleNamespace(alive={"chestnutGpuState": False}, valid={}, seen={})
    with patch.object(hr, "rl", fake_rl), patch.object(hr, "ui_state", SimpleNamespace(sm=sm)):
      hud._draw_wheel_notice(rect)
    fake_rl.draw_rectangle.assert_called_once()
    texts = [call.args[1] for call in fake_rl.draw_text_ex.call_args_list]
    self.assertIn("自动 −1 km/h  49", texts)
    self.assertIn("已确认", texts)


if __name__ == "__main__":
  unittest.main()
