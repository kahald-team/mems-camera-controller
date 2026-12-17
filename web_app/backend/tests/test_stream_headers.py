"""A finished MJPEG stream must never be reused, or the browser shows a still image."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.api import routes


class StreamHeaderTests(unittest.TestCase):
    def assert_uncached(self, response):
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertTrue(response.media_type.startswith("multipart/x-mixed-replace"))

    def test_camera_stream_is_not_cacheable(self):
        service = SimpleNamespace(running=True, mjpeg_stream=lambda: iter(()))
        with patch.object(routes, "camera_service", service):
            self.assert_uncached(routes.camera_stream())


if __name__ == "__main__":
    unittest.main()
