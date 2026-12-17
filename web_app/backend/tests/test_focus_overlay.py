import unittest
from unittest.mock import patch

try:
    import cv2
    import numpy as np
except ImportError:  # pragma: no cover - depends on local test environment.
    cv2 = None
    np = None

from app.services.focus_overlay import calculate_roi_tenengrad, centered_roi_bounds, draw_focus_overlay
from app.services.camera_service import CameraService


@unittest.skipIf(cv2 is None or np is None, "opencv-python and numpy are required")
class FocusOverlayTests(unittest.TestCase):
    def test_centered_roi_uses_fifteen_percent_of_frame(self):
        for height, width in [(100, 200), (648, 864), (7, 9)]:
            frame = np.zeros((height, width, 3), dtype=np.uint8)
            left, top, right, bottom = centered_roi_bounds(frame)

            self.assertEqual(right - left, min(width, max(1, round(width * 0.15))))
            self.assertEqual(bottom - top, min(height, max(1, round(height * 0.15))))
            self.assertLessEqual(abs((left + right) - width), 1)
            self.assertLessEqual(abs((top + bottom) - height), 1)
            self.assertGreaterEqual(left, 0)
            self.assertGreaterEqual(top, 0)
            self.assertLessEqual(right, width)
            self.assertLessEqual(bottom, height)

    def test_flat_roi_has_zero_tenengrad(self):
        frame = np.full((120, 160, 3), 128, dtype=np.uint8)
        self.assertAlmostEqual(calculate_roi_tenengrad(frame), 0.0)

    def test_textured_roi_is_sharper_than_flat_roi(self):
        flat = np.zeros((120, 160, 3), dtype=np.uint8)
        textured = flat.copy()
        left, top, right, bottom = centered_roi_bounds(textured)
        midpoint = (left + right) // 2
        textured[top:bottom, midpoint:right] = 255

        self.assertGreater(calculate_roi_tenengrad(textured), calculate_roi_tenengrad(flat))

    def test_score_matches_mean_sobel_gradient_energy(self):
        frame = np.zeros((100, 200, 3), dtype=np.uint8)
        left, top, right, bottom = centered_roi_bounds(frame)
        frame[top:bottom, (left + right) // 2 : right] = 255
        gray = cv2.cvtColor(frame[top:bottom, left:right], cv2.COLOR_BGR2GRAY)
        gx = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray, cv2.CV_64F, 0, 1, ksize=3)
        expected = float(np.mean(gx * gx + gy * gy))

        self.assertAlmostEqual(calculate_roi_tenengrad(frame), expected)

    def test_draw_overlay_does_not_mutate_source_frame(self):
        frame = np.zeros((120, 160, 3), dtype=np.uint8)
        source = frame.copy()

        overlay, score = draw_focus_overlay(frame)

        self.assertTrue(np.array_equal(frame, source))
        self.assertFalse(np.array_equal(overlay, source))
        self.assertEqual(score, 0.0)

    def test_measurement_frame_is_independent_from_drawn_overlay(self):
        clean = np.zeros((120, 160, 3), dtype=np.uint8)
        decorated = clean.copy()
        left, top, right, bottom = centered_roi_bounds(decorated)
        decorated[top:bottom, left:right] = 255

        _overlay, score = draw_focus_overlay(decorated, measurement_frame=clean)

        self.assertEqual(score, 0.0)

    def test_capture_png_stays_clean_while_live_jpeg_adds_overlay(self):
        service = CameraService()
        frame = np.zeros((120, 160, 3), dtype=np.uint8)
        service.raw_frame = service.native_frame = lambda: frame.copy()

        with patch("app.services.camera_service.draw_focus_overlay", wraps=draw_focus_overlay) as draw:
            clean_png = service.png_frame()
            self.assertIsNotNone(clean_png)
            draw.assert_not_called()

            live_jpeg = service.live_jpeg_frame()
            self.assertIsNotNone(live_jpeg)
            draw.assert_called_once()


if __name__ == "__main__":
    unittest.main()
