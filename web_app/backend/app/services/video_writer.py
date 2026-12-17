"""MP4 output for camera recordings."""
from __future__ import annotations

import ctypes
from pathlib import Path

import cv2


def _ascii_path(path: Path) -> str:
    """Path through the 8.3 folder name when needed.

    Media Foundation output fails on folders such as a Windows user name with accents.
    """
    folder = str(path.parent)
    if folder.isascii():
        return str(path)
    buffer = ctypes.create_unicode_buffer(1024)
    if ctypes.windll.kernel32.GetShortPathNameW(folder, buffer, len(buffer)):
        folder = buffer.value
    return str(Path(folder) / path.name)


def open_mp4_writer(path: Path, fps: float, width: int, height: int):
    """Open an H.264 MP4 writer, or MPEG-4 Part 2 where Windows has no H.264 encoder.

    OpenCV's Media Foundation backend uses the encoder built into Windows at about
    one bit per pixel. Its files also play in the app's own video preview, which
    cannot decode MPEG-4 Part 2.
    """
    for backend, codec, target in ((cv2.CAP_MSMF, "H264", _ascii_path(path)), (cv2.CAP_FFMPEG, "mp4v", str(path))):
        writer = cv2.VideoWriter(target, backend, cv2.VideoWriter_fourcc(*codec), fps, (width, height))
        if writer.isOpened():
            return writer
        writer.release()
    raise RuntimeError("could not open an MP4 video writer")
