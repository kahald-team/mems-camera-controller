import threading
import time
import unittest
from collections import Counter
from unittest import mock

import cv2
import numpy as np

from app.services import camera_service as camera_module
from app.services.camera_service import LIVE_STREAM_INTERVAL_SEC, CameraService

CAMERA_FPS = 30.0
STREAM_SEC = 1.5


class FakeCamera:
    """Advances its frame counter faster than the stream polls, like the real camera."""

    is_grabbing = True

    def __init__(self):
        self.started = time.monotonic()

    @property
    def frame_count(self):
        return int((time.monotonic() - self.started) * CAMERA_FPS) + 1


def run_viewers(service, camera, viewers):
    """Stream to several concurrent viewers; return encodes per frame and frames each viewer got."""
    encodes = Counter()
    real_imencode = cv2.imencode

    def counting_imencode(*args, **kwargs):
        encodes[camera.frame_count] += 1
        return real_imencode(*args, **kwargs)

    received = [0] * viewers

    def consume(index):
        stream = service.mjpeg_stream()
        for chunk in stream:
            if chunk.startswith(b"--frame"):
                received[index] += 1

    frame = np.zeros((648, 864, 3), dtype=np.uint8)
    service._running = True
    with mock.patch.object(camera_module, "get_camera_instance", lambda: camera), \
            mock.patch.object(service, "raw_frame", lambda: frame.copy()), \
            mock.patch.object(camera_module.cv2, "imencode", counting_imencode):
        threads = [threading.Thread(target=consume, args=(i,)) for i in range(viewers)]
        for thread in threads:
            thread.start()
        time.sleep(STREAM_SEC)
        service._running = False
        for thread in threads:
            thread.join(timeout=2.0)
    return encodes, received


class LiveStreamSharingTests(unittest.TestCase):
    def test_extra_viewers_do_not_add_encodes(self):
        single, single_received = run_viewers(CameraService(), FakeCamera(), 1)
        shared, shared_received = run_viewers(CameraService(), FakeCamera(), 4)

        # A lone viewer still gets a freshly encoded frame on every poll.
        self.assertGreaterEqual(sum(single.values()), single_received[0] - 1)
        # No camera frame is overlaid and encoded more than once.
        self.assertEqual(max(shared.values()), 1)
        # Four viewers cost about what one viewer costs.
        self.assertLessEqual(sum(shared.values()), sum(single.values()) + 2)
        self.assertLessEqual(sum(shared.values()), STREAM_SEC / LIVE_STREAM_INTERVAL_SEC + 2)
        # Every viewer keeps the single-viewer frame rate.
        for count in shared_received:
            self.assertAlmostEqual(count, single_received[0], delta=2)

    def test_stream_keeps_multipart_format(self):
        service = CameraService()
        service._running = True
        with mock.patch.object(service, "live_jpeg_frame", lambda: b"JPEG"):
            stream = service.mjpeg_stream()
            chunks = [next(stream) for _ in range(5)]
        self.assertEqual(chunks, [
            b"--frame\r\n",
            b"Content-Type: image/jpeg\r\n",
            b"Content-Length: 4\r\n\r\n",
            b"JPEG",
            b"\r\n",
        ])

    def test_unchanged_frame_is_not_reencoded(self):
        service = CameraService()
        camera = mock.Mock(is_grabbing=True, frame_count=7)
        frame = np.zeros((120, 160, 3), dtype=np.uint8)
        with mock.patch.object(camera_module, "get_camera_instance", lambda: camera), \
                mock.patch.object(service, "raw_frame", lambda: frame.copy()), \
                mock.patch.object(camera_module, "draw_focus_overlay",
                                  wraps=camera_module.draw_focus_overlay) as draw:
            first = service.live_jpeg_frame()
            time.sleep(LIVE_STREAM_INTERVAL_SEC * 1.5)
            self.assertIs(service.live_jpeg_frame(), first)
            camera.frame_count = 8
            second = service.live_jpeg_frame()
        self.assertIsNotNone(second)
        self.assertEqual(draw.call_count, 2)

    def test_stopping_camera_drops_cached_frame(self):
        service = CameraService()
        service._live_jpeg = (None, time.perf_counter(), b"old")
        with mock.patch.object(camera_module, "stop_camera", None), \
                mock.patch.object(camera_module, "serial_service"), \
                mock.patch.object(camera_module, "event_hub"):
            service.stop()
        self.assertIsNone(service._live_jpeg)


if __name__ == "__main__":
    unittest.main()
