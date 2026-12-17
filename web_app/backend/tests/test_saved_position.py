import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from app.services.saved_position import SavedPositionStore
from app.services.serial_service import SerialService


class TestSavedPosition(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / 'data' / 'position.json'
        self.service = SerialService(self.path)
        self.service._serial = SimpleNamespace(is_open=True, write=Mock(), flush=Mock())
        self.service._state.connected = True
        self.service.control.latest = dict(
            steps=[0, 12800, 25600], steps_per_mm=[25600.] * 3,
            limits=[60., 30., 25.], mode=0, homed=7, fault=0, received=time.monotonic(),
        )

    def test_save_survives_restart_and_restore_includes_zero(self):
        saved = self.service.save_current_position()['position']
        self.assertEqual(saved['axis_mm'], dict(X=0., Y=.5, Z=1.))
        self.assertEqual(SavedPositionStore(self.path).saved.axis_mm, saved['axis_mm'])
        self.assertEqual(SerialService(self.path).saved_position_status()['position'], saved)
        self.service.control.latest['steps'] = [0, 0, 0]  # homing must not replace bookmark
        self.service.move_to_saved_position()
        self.service._serial.write.assert_called_once_with(b'MOVETO X 0.0 Y 0.5 Z 1.0\n')
        self.assertEqual(SavedPositionStore(self.path).saved.axis_mm, saved['axis_mm'])

    def test_unready_stage_never_saves_or_moves(self):
        self.service.save_current_position()
        for field, value in [('homed', 3), ('mode', 1), ('mode', 3), ('fault', 1),
                             ('received', time.monotonic() - 1)]:
            original = self.service.control.latest[field]
            self.service.control.latest[field] = value
            with self.subTest(field=field, value=value):
                for action in [self.service.save_current_position, self.service.move_to_saved_position]:
                    with self.assertRaises(RuntimeError):
                        action()
            self.service.control.latest[field] = original
        self.service._serial.write.assert_not_called()

    def test_auto_and_queued_motion_blocked(self):
        self.service.control.owner = object()
        with self.assertRaises(RuntimeError):
            self.service.save_current_position()
        self.service.control.owner = None
        self.service._state.axes['X'].busy = True
        with self.assertRaises(RuntimeError):
            self.service.save_current_position()

    def test_changed_scale_or_limit_rejected_before_tx(self):
        self.service.save_current_position()
        self.service.control.latest['steps_per_mm'][0] = 12800.
        with self.assertRaisesRegex(RuntimeError, 'configuration changed'):
            self.service.move_to_saved_position()
        self.service.control.latest['steps_per_mm'][0] = 25600.
        self.service.control.latest['limits'][2] = .9
        with self.assertRaisesRegex(RuntimeError, 'outside'):
            self.service.move_to_saved_position()
        self.service._serial.write.assert_not_called()

    def test_missing_and_corrupt_file(self):
        with self.assertRaisesRegex(RuntimeError, 'No saved position'):
            self.service.move_to_saved_position()
        self.path.parent.mkdir()
        self.path.write_text('{broken', encoding='utf-8')
        store = SavedPositionStore(self.path)
        self.assertIsNone(store.saved)
        self.assertIsNotNone(store.error)
        self.service.saved_position = store
        self.service.save_current_position()
        self.assertIsNone(store.error)

    def test_invalid_coordinates_are_not_loaded(self):
        import json
        self.path.parent.mkdir()
        for coordinates in [dict(X=float('nan'), Y=0., Z=0.), dict(X=-1., Y=0., Z=0.), dict(X=1.)]:
            with self.subTest(coordinates=coordinates):
                self.path.write_text(json.dumps(dict(version=1, axis_mm=coordinates,
                    steps_per_mm=dict(X=25600., Y=25600., Z=25600.), saved_at='2026-10-13T00:00:00Z')))
                self.assertIsNone(SavedPositionStore(self.path).saved)

    def test_failed_write_preserves_previous_bookmark(self):
        self.service.save_current_position()
        previous = self.service.saved_position.saved
        self.service.control.latest['steps'][0] = 25600
        from unittest.mock import patch
        with patch.object(Path, 'replace', side_effect=OSError('disk error')):
            with self.assertRaises(OSError):
                self.service.save_current_position()
        self.assertEqual(self.service.saved_position.saved, previous)
        self.assertEqual(SavedPositionStore(self.path).saved, previous)


if __name__ == '__main__':
    unittest.main()
