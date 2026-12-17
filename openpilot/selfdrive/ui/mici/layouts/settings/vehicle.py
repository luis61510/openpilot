from openpilot.system.ui.widgets.scroller import NavScroller
from openpilot.selfdrive.ui.mici.widgets.button import BigParamControl
from openpilot.selfdrive.ui.ui_state import ui_state


class VehicleLayoutMici(NavScroller):
  def __init__(self):
    super().__init__()

    self._traffic_signal_control = BigParamControl(
      "红绿灯启停控制",
      "TeslaTrafficSignalControlEnabled",
      description=(
        "启用 Tesla 红绿灯识别与启停控制。"
        "仅当车辆提供受支持的 Tesla 红绿灯数据时才会实际介入。"
        "确认红灯时停车，确认绿灯且行驶路径安全时恢复行驶。"
        "Beta 功能，请先在安全、可控的环境中测试。"
      ),
    )
    self._traffic_signal_control.set_enabled(lambda: ui_state.is_offroad())
    self._scroller.add_widgets([self._traffic_signal_control])

  def _update_state(self):
    super()._update_state()
    self._traffic_signal_control.refresh()
