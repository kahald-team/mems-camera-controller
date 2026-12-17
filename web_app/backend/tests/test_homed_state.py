import unittest
from types import SimpleNamespace

from app.services.serial_service import SerialService


def state_line(homed: int) -> bytes:
    return (f"@STATE 1000 0 0 0 {homed} 25600 51200 76800 0 0 0 "
            "25600 25600 25600 60 30 25 0 0 0\n").encode()


class HomedStateTests(unittest.TestCase):
    def feed(self, service, *lines):
        pending = list(lines)

        def readline():
            if pending:
                return pending.pop(0)
            service._alive = False
            return b""

        service._serial = SimpleNamespace(is_open=True, readline=readline)
        service._state.connected = True
        service._alive = True
        service._read_loop()

    def test_homed_mask_maps_to_axes(self):
        service = SerialService()
        self.feed(service, state_line(0b101))
        axes = service.state().axes
        self.assertEqual([axes[a].homed for a in "XYZ"], [True, False, True])

    def test_fresh_boot_reports_no_axis_homed(self):
        service = SerialService()
        self.feed(service, state_line(7), state_line(0))
        self.assertFalse(any(axis.homed for axis in service.state().axes.values()))

    def test_disconnect_clears_homed(self):
        service = SerialService()
        self.feed(service, state_line(7))
        service._mark_disconnected()
        self.assertFalse(any(axis.homed for axis in service.state().axes.values()))


if __name__ == "__main__":
    unittest.main()
