import unittest
from unittest.mock import Mock, patch
from app.services.serial_service import SerialService


class SerialReaderTests(unittest.TestCase):
    def test_live_serial_data_does_not_enumerate_windows_ports(self):
        service = SerialService()
        service._alive = True
        def read():
            service._alive = False
            return b'@ACK 1 2\n'
        service._serial = Mock(readline=read)
        service.control.consume = Mock(return_value=True)
        service._publish_with_state = Mock()
        service._port_available = Mock()
        with patch('app.services.serial_service.time.monotonic', side_effect=[10.,12.]):
            service._read_loop()
        service._port_available.assert_not_called()
        service.control.consume.assert_called_once_with('@ACK 1 2', received=12.)


if __name__ == '__main__':
    unittest.main()
