from __future__ import annotations

from typing import Any

try:
    import cv2
    import numpy as np
except ImportError:  # pragma: no cover - handled at runtime.
    cv2 = None
    np = None


ROI_FRACTION = 0.15
ROI_COLOR = (86, 218, 255)


def centered_roi_bounds(frame: Any, fraction: float = ROI_FRACTION) -> tuple[int, int, int, int]:
    if frame is None or not hasattr(frame, "shape") or len(frame.shape) < 2:
        raise ValueError("frame must be a valid image")
    height, width = frame.shape[:2]
    if width < 1 or height < 1:
        raise ValueError("frame dimensions must be positive")

    roi_width = min(width, max(1, round(width * fraction)))
    roi_height = min(height, max(1, round(height * fraction)))
    left = max(0, (width - roi_width) // 2)
    top = max(0, (height - roi_height) // 2)
    right = min(width, left + roi_width)
    bottom = min(height, top + roi_height)
    return left, top, right, bottom


def calculate_roi_tenengrad(frame: Any, bounds: tuple[int, int, int, int] | None = None) -> float:
    if cv2 is None or np is None:
        raise RuntimeError("opencv-python and numpy are required for Tenengrad")
    left, top, right, bottom = bounds or centered_roi_bounds(frame)
    roi = frame[top:bottom, left:right]
    if roi.size == 0:
        return 0.0

    if len(roi.shape) == 2:
        gray = roi
    elif roi.shape[2] == 4:
        gray = cv2.cvtColor(roi, cv2.COLOR_BGRA2GRAY)
    else:
        gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)

    gradient_x = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3)
    gradient_y = cv2.Sobel(gray, cv2.CV_64F, 0, 1, ksize=3)
    return float(np.mean(gradient_x * gradient_x + gradient_y * gradient_y))


def draw_focus_overlay(
    frame: Any,
    measurement_frame: Any | None = None,
) -> tuple[Any, float]:
    if cv2 is None:
        raise RuntimeError("opencv-python is required for focus overlay")

    overlay = frame.copy()
    source = frame if measurement_frame is None else measurement_frame
    if source.shape[:2] != frame.shape[:2]:
        raise ValueError("measurement frame must match overlay frame dimensions")
    bounds = centered_roi_bounds(source)
    tenengrad = calculate_roi_tenengrad(source, bounds)
    left, top, right, bottom = bounds
    cv2.rectangle(overlay, (left, top), (max(left, right - 1), max(top, bottom - 1)), ROI_COLOR, 2)

    _draw_labels(overlay, [f"Tenengrad: {tenengrad:.1f}"])
    return overlay, tenengrad


def _draw_labels(frame: Any, labels: list[str]) -> None:
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = 0.58
    thickness = 1
    margin = 8
    padding_x = 8
    padding_y = 6
    line_gap = 5
    sizes = [cv2.getTextSize(label, font, scale, thickness) for label in labels]
    text_width = max(size[0][0] for size in sizes)
    line_heights = [size[0][1] for size in sizes]
    baseline = max(size[1] for size in sizes)
    box_width = min(frame.shape[1] - margin * 2, text_width + padding_x * 2)
    box_height = sum(line_heights) + line_gap * (len(labels) - 1) + baseline + padding_y * 2
    if box_width <= 0 or box_height <= 0:
        return

    left = margin
    top = margin
    right = left + box_width
    bottom = min(frame.shape[0] - margin, top + box_height)
    if bottom <= top:
        return

    shade = frame.copy()
    cv2.rectangle(shade, (left, top), (right, bottom), (0, 0, 0), -1)
    cv2.addWeighted(shade, 0.58, frame, 0.42, 0, frame)

    text_y = top + padding_y + line_heights[0]
    for index, label in enumerate(labels):
        if index > 0:
            text_y += line_heights[index - 1] + line_gap
        cv2.putText(
            frame,
            label,
            (left + padding_x, text_y),
            font,
            scale,
            (255, 255, 255),
            thickness,
            cv2.LINE_AA,
        )
