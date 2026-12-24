from types import SimpleNamespace
from unittest.mock import Mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.cereal import custom
from openpilot.selfdrive.controls.lib.longcontrol import LongControl, LongCtrlState, long_control_state_trans
from opendbc.car.tesla.teslacan import TeslaCAN


class TestLongControlStateTransition(OpenpilotTestCase):

  def test_stay_stopped(self):
    CP_SP = custom.CarParamsSP.new_message()
    active = True
    current_state = LongCtrlState.stopping
    next_state = long_control_state_trans(CP_SP, active, current_state,
                             should_stop=True, brake_pressed=False, cruise_standstill=False)
    assert next_state == LongCtrlState.stopping
    next_state = long_control_state_trans(CP_SP, active, current_state,
                             should_stop=False, brake_pressed=True, cruise_standstill=False)
    assert next_state == LongCtrlState.stopping
    next_state = long_control_state_trans(CP_SP, active, current_state,
                             should_stop=False, brake_pressed=False, cruise_standstill=True)
    assert next_state == LongCtrlState.stopping
    next_state = long_control_state_trans(CP_SP, active, current_state,
                             should_stop=False, brake_pressed=False, cruise_standstill=False)
    assert next_state == LongCtrlState.pid
    active = False
    next_state = long_control_state_trans(CP_SP, active, current_state,
                             should_stop=False, brake_pressed=False, cruise_standstill=False)
    assert next_state == LongCtrlState.off

  def test_engage(self):
    CP_SP = custom.CarParamsSP.new_message()
    active = True
    current_state = LongCtrlState.off
    next_state = long_control_state_trans(CP_SP, active, current_state,
                             should_stop=True, brake_pressed=False, cruise_standstill=False)
    assert next_state == LongCtrlState.stopping
    next_state = long_control_state_trans(CP_SP, active, current_state,
                             should_stop=False, brake_pressed=True, cruise_standstill=False)
    assert next_state == LongCtrlState.stopping
    next_state = long_control_state_trans(CP_SP, active, current_state,
                             should_stop=False, brake_pressed=False, cruise_standstill=True)
    assert next_state == LongCtrlState.stopping
    next_state = long_control_state_trans(CP_SP, active, current_state,
                             should_stop=False, brake_pressed=False, cruise_standstill=False)
    assert next_state == LongCtrlState.pid


class TestLongitudinalPositiveAcceleration(OpenpilotTestCase):

  def test_long_control_passes_positive_acceleration_within_limits(self):
    controller = object.__new__(LongControl)
    controller.CP = SimpleNamespace(stopAccel=-1.0)
    controller.CP_SP = SimpleNamespace(enableGasInterceptor=False)
    controller.long_control_state = LongCtrlState.off
    controller.last_output_accel = 0.0
    controller.pid = Mock()
    controller.pid.update.return_value = 0.4
    car_state = SimpleNamespace(
      aEgo=0.0,
      vEgo=10.0,
      brakePressed=False,
      cruiseState=SimpleNamespace(standstill=False),
    )

    accel = controller.update(True, car_state, 0.4, False, (-3.48, 2.0))

    self.assertEqual(controller.long_control_state, LongCtrlState.pid)
    self.assertAlmostEqual(accel, 0.4)
    controller.pid.update.assert_called_once()

  def test_long_control_respects_positive_acceleration_limit(self):
    controller = object.__new__(LongControl)
    controller.CP = SimpleNamespace(stopAccel=-1.0)
    controller.CP_SP = SimpleNamespace(enableGasInterceptor=False)
    controller.long_control_state = LongCtrlState.off
    controller.last_output_accel = 0.0
    controller.pid = Mock()
    controller.pid.update.return_value = 3.0
    car_state = SimpleNamespace(
      aEgo=0.0,
      vEgo=10.0,
      brakePressed=False,
      cruiseState=SimpleNamespace(standstill=False),
    )

    accel = controller.update(True, car_state, 3.0, False, (-3.48, 2.0))

    self.assertAlmostEqual(accel, 2.0)


class TestTeslaLongitudinalCanCommand(OpenpilotTestCase):

  def test_positive_acceleration_is_encoded_in_das_control(self):
    class RecordingPacker:
      def make_can_msg(self, name, bus, values):
        return name, bus, values

    can = TeslaCAN(SimpleNamespace(flags=0), RecordingPacker())
    name, _bus, values = can.create_longitudinal_command(
      acc_state=4, accel=0.4, counter=3, v_ego=10.0, active=True
    )

    self.assertEqual(name, "DAS_control")
    self.assertAlmostEqual(values["DAS_accelMin"], 0.4)
    self.assertAlmostEqual(values["DAS_accelMax"], 0.4)
    self.assertAlmostEqual(values["DAS_setSpeed"], 37.44)
    self.assertEqual(values["DAS_accState"], 4)
    self.assertEqual(values["DAS_controlCounter"], 3)
