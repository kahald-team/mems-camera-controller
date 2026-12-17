import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

from app.models import CaptureSettingsRequest
from app.services import camera_service as camera_module
from app.services.camera_service import CameraService
from app.services.shared_settings_service import CaptureSettingsService

NATIVE = np.random.default_rng(0).integers(0, 256, (1944, 2592, 3), dtype=np.uint8)


class OutputResolutionTests(unittest.TestCase):
    def setUp(self):
        self.settings = CaptureSettingsService()
        for patch in (mock.patch.object(camera_module, "capture_settings_service", self.settings),
                      mock.patch.object(camera_module, "export_image_2", lambda: NATIVE.copy()),
                      mock.patch.object(camera_module, "get_camera_instance", lambda: None),
                      mock.patch.object(camera_module, "event_hub")):
            patch.start()
            self.addCleanup(patch.stop)
        self.service = CameraService()
        self.service._running = True

    def select(self, width):
        self.settings.update(CaptureSettingsRequest(output_width=width))

    def test_default_png_keeps_every_sensor_pixel(self):
        png = cv2.imdecode(np.frombuffer(self.service.png_frame(), np.uint8), cv2.IMREAD_UNCHANGED)
        self.assertTrue(np.array_equal(png, NATIVE))

    def test_png_follows_selected_resolution(self):
        for width, height in ((1920, 1440), (1296, 972), (864, 648)):
            self.select(width)
            png = cv2.imdecode(np.frombuffer(self.service.png_frame(), np.uint8), cv2.IMREAD_UNCHANGED)
            self.assertEqual(png.shape, (height, width, 3))

    def test_recording_is_mp4_at_selected_resolution(self):
        self.select(1296)
        # The accent checks the folder name Media Foundation cannot open directly.
        with tempfile.TemporaryDirectory(prefix="thử ") as folder, \
                mock.patch.object(camera_module, "RECORDINGS_DIR", Path(folder)), \
                mock.patch.object(camera_module, "RECORDING_FPS_PROBE_SEC", 0.3):
            self.service.start_recording()
            time.sleep(1.0)
            # Changing the setting must not affect a running recording.
            self.select(864)
            status = self.service.stop_recording()
            self.assertIsNone(status["error"])
            self.assertTrue(status["url"].endswith(".mp4"))
            capture = cv2.VideoCapture(status["path"])
            self.assertEqual((capture.get(cv2.CAP_PROP_FRAME_WIDTH), capture.get(cv2.CAP_PROP_FRAME_HEIGHT)), (1296, 972))
            self.assertEqual(capture.get(cv2.CAP_PROP_FRAME_COUNT), status["frame_count"])
            capture.release()

    def test_very_short_recording_reports_error_without_file(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(camera_module, "RECORDINGS_DIR", Path(folder)):
            self.service.start_recording()
            status = self.service.stop_recording()
        self.assertIsNone(status["url"])
        self.assertIn("before it received", status["error"])

    def test_smaller_camera_is_never_enlarged(self):
        self.service._native_size = (1280, 1024)
        self.assertEqual(self.service.resolutions(), [
            {"value": 0, "width": 1280, "height": 1024},
            {"value": 864, "width": 864, "height": 692},
        ])
        self.assertEqual(self.service.output_size(1920), (1280, 1024))

    def test_frame_smaller_than_known_sensor_is_not_enlarged(self):
        # The size is taken from the frame, not from the last known sensor size.
        self.service._native_size = (2592, 1944)
        frame = np.zeros((648, 864, 3), dtype=np.uint8)
        self.assertIs(self.service._scale_to_output(frame, 0), frame)
        self.assertEqual(self.service._scale_to_output(frame, 1296).shape, (648, 864, 3))
        self.assertEqual(self.service._scale_to_output(frame, 432).shape, (324, 432, 3))


class ResolutionSettingTests(unittest.TestCase):
    def test_resolution_survives_restart_and_damaged_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings" / "capture.json"
            self.assertEqual(CaptureSettingsService(path).state().output_width, 0)
            CaptureSettingsService(path).update(CaptureSettingsRequest(output_width=1296))
            self.assertEqual(CaptureSettingsService(path).state().output_width, 1296)
            for damaged in ("{", "[]", '{"output_width": 5}'):
                path.write_text(damaged, encoding="utf-8")
                self.assertEqual(CaptureSettingsService(path).state().output_width, 0)


if __name__ == "__main__":
    unittest.main()
