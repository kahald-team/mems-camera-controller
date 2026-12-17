import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from app.services.serial_service import SerialService


class JoystickTests(unittest.TestCase):
    def service(self, reply):
        service = SerialService()
        sent = []

        def write(payload):
            sent.append(payload.decode().strip())

            def respond():
                # Mirrors the reader thread handling the firmware's @OK/@ERR line.
                with service.control.cv:
                    service._resolve_joystick(reply == '@OK')
                    service.control.cv.notify_all()
            threading.Thread(target=respond).start()

        service._serial = SimpleNamespace(is_open=True, write=write, flush=lambda: None)
        service._state.connected = True
        return service, sent

    def test_state_is_unknown_until_acknowledged(self):
        service, _ = self.service('@OK')
        self.assertIsNone(service.state().joystick_enabled)

    def test_acknowledged_command_sets_state(self):
        service, sent = self.service('@OK')
        self.assertFalse(service.set_joystick(False).joystick_enabled)
        self.assertTrue(service.set_joystick(True).joystick_enabled)
        self.assertEqual(sent, ['JOYSTICK OFF', 'JOYSTICK ON'])

    def test_rejected_command_keeps_previous_state(self):
        service, _ = self.service('@ERR REJECTED')
        with self.assertRaises(RuntimeError):
            service.set_joystick(False)
        self.assertIsNone(service.state().joystick_enabled)

    def test_disconnect_forgets_state(self):
        service, _ = self.service('@OK')
        service.set_joystick(False)
        service._mark_disconnected()
        self.assertIsNone(service.state().joystick_enabled)


class JoystickPreferenceTests(unittest.TestCase):
    def service(self, path, reply='@OK'):
        service = SerialService(joystick_path=path)
        sent = []

        def write(payload):
            sent.append(payload.decode().strip())

            def respond():
                with service.control.cv:
                    service._resolve_joystick(reply == '@OK')
                    service.control.cv.notify_all()
            threading.Thread(target=respond).start()

        service._serial = SimpleNamespace(is_open=True, write=write, flush=lambda: None)
        service._state.connected = True
        return service, sent

    def test_connect_turns_joystick_off_when_nothing_saved(self):
        with tempfile.TemporaryDirectory() as folder:
            service, sent = self.service(Path(folder) / 'joystick.json')
            service._sync_joystick()
            self.assertEqual(sent, ['JOYSTICK OFF'])
            self.assertFalse(service.state().joystick_enabled)

    def test_choice_survives_a_new_service(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'joystick.json'
            first, _ = self.service(path)
            first.set_joystick(True)
            second, sent = self.service(path)
            second._sync_joystick()
            self.assertEqual(sent, ['JOYSTICK ON'])
            self.assertTrue(second.state().joystick_enabled)

    def test_rejected_sync_leaves_state_unknown_and_connected(self):
        with tempfile.TemporaryDirectory() as folder:
            service, _ = self.service(Path(folder) / 'joystick.json', reply='@ERR REJECTED')
            service._sync_joystick()
            self.assertIsNone(service.state().joystick_enabled)
            self.assertTrue(service.state().connected)


class AxisMovingTests(unittest.TestCase):
    def sample(self, velocity, mode=1):
        return {'position': np.zeros(3), 'steps': np.zeros(3, dtype=np.int64), 'steps_per_mm': np.full(3, 25600.),
                'limits': np.array([60., 30., 25.]), 'mode': mode, 'velocity': np.array(velocity, dtype=float),
                'homed': 7}

    def test_only_the_turning_axis_is_moving(self):
        service = SerialService()
        service._apply_state_sample(self.sample([0., .5, 0.]), now=10.)
        axes = service.state().axes
        self.assertEqual([axes[a].moving for a in 'XYZ'], [False, True, False])
        self.assertTrue(all(axes[a].busy for a in 'XYZ'))

    def test_moving_holds_briefly_after_the_axis_stops(self):
        service = SerialService()
        service._apply_state_sample(self.sample([0., .5, 0.]), now=10.)
        service._apply_state_sample(self.sample([0., 0., 0.], mode=0), now=10.1)
        self.assertTrue(service.state().axes['Y'].moving)
        service._apply_state_sample(self.sample([0., 0., 0.], mode=0), now=10.5)
        self.assertFalse(service.state().axes['Y'].moving)


if __name__ == '__main__':
    unittest.main()
