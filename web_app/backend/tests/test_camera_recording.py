import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

from app.services import camera_service as camera_module
from app.services.camera_service import CameraService

CAMERA_FPS = 20.0


class FakeCamera:
    """Delivers numbered frames at a fixed rate, like the MVS grab thread."""

    is_grabbing = True

    def __init__(self):
        self.started = time.monotonic()

    @property
    def frame_count(self):
        return int((time.monotonic() - self.started) * CAMERA_FPS) + 1

    def packet(self):
        frame_id = self.frame_count
        frame = np.full((648, 864, 3), frame_id % 256, dtype=np.uint8)
        return {"frame": frame, "frame_id": frame_id,
                "received_at": self.started + (frame_id - 1) / CAMERA_FPS}


class CameraRecordingTests(unittest.TestCase):
    def test_records_each_camera_frame_at_camera_rate(self):
        camera = FakeCamera()
        service = CameraService()
        service._running = True
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(camera_module, "RECORDINGS_DIR", Path(folder)), \
                mock.patch.object(camera_module, "get_camera_instance", lambda: camera), \
                mock.patch.object(camera_module, "event_hub"), \
                mock.patch.object(CameraService, "frame_packet", lambda self: camera.packet()), \
                mock.patch.object(CameraService, "_draw_recording_overlay", staticmethod(lambda frame: None)):
            service.start_recording()
            time.sleep(2.5)
            status = service.stop_recording()
            elapsed = status["elapsed_sec"]
            time.sleep(0.2)
            self.assertEqual(service.recording_status()["elapsed_sec"], elapsed)

            self.assertAlmostEqual(status["fps"], CAMERA_FPS, delta=1.0)
            capture = cv2.VideoCapture(status["path"])
            self.assertAlmostEqual(capture.get(cv2.CAP_PROP_FPS), status["fps"], places=1)
            written = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
            capture.release()
            self.assertEqual(written, status["frame_count"])
            # Every camera frame is written once: no duplicates, none missed.
            self.assertEqual(status["dropped_frames"], 0)
            self.assertAlmostEqual(written, elapsed * CAMERA_FPS, delta=3)

    def test_recording_waits_for_running_camera(self):
        service = CameraService()
        with self.assertRaises(RuntimeError):
            service.start_recording()


if __name__ == "__main__":
    unittest.main()
