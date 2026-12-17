from __future__ import annotations
from app.runtime_paths import data_path

from datetime import datetime
import queue
import sys
import threading
import time
from pathlib import Path
from typing import Iterator, get_args

import numpy as np

try:
    import cv2
except ImportError:  # pragma: no cover - handled at runtime.
    cv2 = None

from app.models import OutputWidth
from app.services.events import event_hub
from app.services.focus_overlay import draw_focus_overlay
from app.services.serial_service import serial_service
from app.services.shared_settings_service import capture_settings_service
from app.services.video_writer import open_mp4_writer


BACKEND_ROOT = Path(__file__).resolve().parents[3]
RECORDINGS_DIR = data_path("recordings", Path(__file__).resolve().parents[2] / "recordings")
START_FRAME_TIMEOUT_SEC = 4.0
START_FRAME_POLL_SEC = 0.12
START_RETRY_COUNT = 2
# The video header needs a frame rate up front, so recording first measures the camera.
RECORDING_FPS_PROBE_SEC = 1.0
# Frames waiting for the encoder. Full-size frames are 15 MB each, so the limit is in bytes.
RECORDING_QUEUE_BYTES = 400 * 1024 * 1024
# At most this much is held back while the frame rate is measured.
RECORDING_PROBE_BYTES = RECORDING_QUEUE_BYTES // 2
RECORDING_FINISH_TIMEOUT_SEC = 9.0
# Reported until a camera has delivered its first frame.
DEFAULT_NATIVE_SIZE = (2592, 1944)
# The live view stays at this size to keep it fast.
PREVIEW_WIDTH = 864
# Used only when there is no real camera (mock mode), which has no frame counter.
FALLBACK_RECORDING_FPS = 12.0
NEW_FRAME_POLL_SEC = 0.004
# Live MJPEG pacing per viewer; the shared overlay JPEG is re-encoded at most this often.
LIVE_STREAM_INTERVAL_SEC = 0.08
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

try:
    from camera_module.legacy import export_image, export_image_2, get_camera_instance, startcamera, stop_camera
except Exception as exc:  # pragma: no cover - hardware dependent.
    export_image = None
    export_image_2 = None
    get_camera_instance = None
    startcamera = None
    stop_camera = None
    camera_import_error: Exception | None = exc
else:
    camera_import_error = None


def _scaled_size(size: tuple[int, int], output_width: int) -> tuple[int, int]:
    """Output size for a (width, height) source: never enlarged, same shape."""
    width, height = size
    if output_width <= 0 or output_width >= width:
        return width, height
    # H.264 needs even dimensions.
    return output_width, round(height * output_width / width / 2) * 2


class CameraService:
    def frame_packet(self):
        if not self.running:
            return None
        from camera_module.legacy import export_packet
        return export_packet()

    def __init__(self) -> None:
        self._running = False
        self._lock = threading.Lock()
        self._frame_lock = threading.Lock()
        # Every live-stream viewer shares one overlay JPEG: (frame key, encoded_at, bytes).
        self._live_jpeg_lock = threading.Lock()
        self._live_jpeg: tuple[object, float, bytes] | None = None
        self._native_size = DEFAULT_NATIVE_SIZE
        self._recording = False
        self._recording_thread: threading.Thread | None = None
        self._recording_path: Path | None = None
        self._recording_started_at: float | None = None
        self._recording_stopped_at: float | None = None
        self._recording_fps: float | None = None
        self._recording_frame_count = 0
        self._recording_dropped_frames = 0
        self._recording_error: str | None = None

    @property
    def running(self) -> bool:
        with self._lock:
            return self._running

    @property
    def recording(self) -> bool:
        with self._lock:
            return self._recording

    def status(self) -> dict[str, object]:
        return {
            "running": self.running,
            "available": startcamera is not None and export_image is not None and cv2 is not None,
            "error": str(camera_import_error) if camera_import_error else None,
            "recording": self.recording_status(),
            "resolutions": self.resolutions(),
        }

    def output_size(self, output_width: int) -> tuple[int, int]:
        """Size of saved images and videos: never enlarged, same shape as the sensor."""
        return _scaled_size(self._native_size, output_width)

    def resolutions(self) -> list[dict[str, int]]:
        """Output sizes the connected camera can deliver, full size first."""
        result = []
        for value in get_args(OutputWidth):
            if value < self._native_size[0]:
                width, height = self.output_size(value)
                result.append({"value": value, "width": width, "height": height})
        return result

    def start(self) -> dict[str, object]:
        if cv2 is None:
            raise RuntimeError("opencv-python is not installed")
        if startcamera is None:
            raise RuntimeError(f"camera module unavailable: {camera_import_error}")

        last_error: str | None = None
        for attempt in range(START_RETRY_COUNT):
            if attempt > 0:
                self._stop_camera_hardware()
                time.sleep(0.3)
            ok = bool(startcamera())
            with self._lock:
                self._running = ok
            if ok and self._wait_for_first_frame():
                serial_service.set_camera_running(True)
                event_hub.publish({"type": "camera_status", "running": True, "state": serial_service.state().model_dump()})
                return self.status()
            last_error = "camera started but no frame was available"

        self._stop_camera_hardware()
        with self._lock:
            self._running = False
        serial_service.set_camera_running(False)
        event_hub.publish({"type": "camera_status", "running": False, "state": serial_service.state().model_dump()})
        raise RuntimeError(last_error or "camera could not start")

    def stop(self) -> dict[str, object]:
        if self.recording:
            self.stop_recording()
        self._stop_camera_hardware()
        with self._lock:
            self._running = False
        serial_service.set_camera_running(False)
        event_hub.publish({"type": "camera_status", "running": False, "state": serial_service.state().model_dump()})
        return self.status()

    def _stop_camera_hardware(self) -> None:
        with self._live_jpeg_lock:
            self._live_jpeg = None
        if stop_camera is None:
            return
        try:
            stop_camera()
        except Exception:
            pass

    def _wait_for_first_frame(self) -> bool:
        deadline = time.monotonic() + START_FRAME_TIMEOUT_SEC
        while time.monotonic() < deadline:
            frame = self.native_frame()
            if frame is not None:
                self._native_size = (frame.shape[1], frame.shape[0])
                return True
            time.sleep(START_FRAME_POLL_SEC)
        return False

    def native_frame(self):
        """Latest frame at sensor size."""
        if not self.running or export_image_2 is None:
            return None
        with self._frame_lock:
            return export_image_2()

    def raw_frame(self):
        """Latest frame at preview size, for the live view."""
        if not self.running or export_image is None:
            return None
        with self._frame_lock:
            frame = export_image()
        if frame is None:
            return None
        return frame.copy()

    def live_jpeg_frame(self) -> bytes | None:
        """Overlay and encode the latest frame once, however many viewers ask for it.

        The cached JPEG is reused while it still shows the newest camera frame, or
        while it is younger than one stream interval, so total encoding stays at one
        viewer's rate. The lock makes concurrent viewers wait instead of encoding twice.
        """
        with self._live_jpeg_lock:
            # perf_counter, not monotonic: Windows monotonic ticks every ~16 ms, which would
            # make a lone viewer's 80 ms poll look fresh and repeat the previous frame.
            now = time.perf_counter()
            key = self._live_frame_key()
            cached = self._live_jpeg
            if cached is not None:
                cached_key, encoded_at, jpeg = cached
                if (key is not None and key == cached_key) or now - encoded_at < LIVE_STREAM_INTERVAL_SEC:
                    return jpeg
            jpeg = self._encode_live_jpeg()
            self._live_jpeg = (key, now, jpeg) if jpeg is not None else None
            return jpeg

    def _live_frame_key(self) -> tuple[int, int] | None:
        # Mock mode has no camera instance or frame counter; age alone limits encoding then.
        camera = get_camera_instance() if get_camera_instance is not None else None
        if camera is None or not camera.is_grabbing:
            return None
        return id(camera), camera.frame_count

    def _encode_live_jpeg(self) -> bytes | None:
        frame = self.raw_frame()
        if frame is None or cv2 is None:
            return None
        overlay, _tenengrad = draw_focus_overlay(frame)
        ok, buffer = cv2.imencode(".jpg", overlay, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
        if not ok:
            return None
        return buffer.tobytes()

    def png_frame(self) -> bytes | None:
        """Latest frame as lossless PNG at the selected output resolution."""
        frame = self.native_frame()
        if frame is None or cv2 is None:
            return None
        frame = self._scale_to_output(frame, capture_settings_service.state().output_width)
        # Level 1 is much faster than higher levels and PNG is lossless at every level.
        ok, buffer = cv2.imencode(".png", frame, [int(cv2.IMWRITE_PNG_COMPRESSION), 1])
        return buffer.tobytes() if ok else None

    @staticmethod
    def _scale_to_output(frame, output_width: int):
        # Size from the frame itself, so a frame smaller than the last known
        # sensor size is never enlarged.
        size = _scaled_size((frame.shape[1], frame.shape[0]), output_width)
        if (frame.shape[1], frame.shape[0]) == size:
            return frame
        # Area averaging keeps fine detail free of aliasing when shrinking.
        return cv2.resize(frame, size, interpolation=cv2.INTER_AREA)

    def mjpeg_stream(self) -> Iterator[bytes]:
        boundary = b"--frame\r\n"
        while self.running:
            frame = self.live_jpeg_frame()
            if frame is not None:
                yield boundary
                yield b"Content-Type: image/jpeg\r\n"
                yield f"Content-Length: {len(frame)}\r\n\r\n".encode("ascii")
                yield frame
                yield b"\r\n"
            time.sleep(LIVE_STREAM_INTERVAL_SEC)

    def recording_status(self) -> dict[str, object]:
        with self._lock:
            path = self._recording_path
            elapsed = 0.0
            if self._recording_started_at is not None:
                end = self._recording_stopped_at if self._recording_stopped_at is not None else time.monotonic()
                elapsed = end - self._recording_started_at
            return {
                "running": self._recording,
                "filename": path.name if path else None,
                "path": str(path) if path else None,
                # Offered only once the file is complete.
                "url": f"/api/camera/recordings/{path.name}"
                       if path and self._recording_thread is None and path.exists() else None,
                "fps": self._recording_fps,
                "frame_count": self._recording_frame_count,
                "dropped_frames": self._recording_dropped_frames,
                "elapsed_sec": elapsed,
                "error": self._recording_error,
            }

    def start_recording(self) -> dict[str, object]:
        """Record every camera frame once, at the frame rate the camera delivers."""
        if cv2 is None:
            raise RuntimeError("opencv-python is not installed")
        if not self.running:
            raise RuntimeError("camera must be running before recording starts")

        with self._lock:
            if self._recording:
                raise RuntimeError("camera recording is already running")
            RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            self._recording_path = RECORDINGS_DIR / f"camera_{timestamp}.mp4"
            self._recording_started_at = time.monotonic()
            self._recording_stopped_at = None
            self._recording_fps = None
            self._recording_frame_count = 0
            self._recording_dropped_frames = 0
            self._recording_error = None
            self._recording = True
            self._recording_thread = threading.Thread(target=self._record_loop, daemon=True)
            self._recording_thread.start()

        status = self.recording_status()
        event_hub.publish({"type": "camera_recording", "recording": status})
        return status

    def stop_recording(self) -> dict[str, object]:
        thread: threading.Thread | None
        with self._lock:
            if not self._recording:
                thread = None
            else:
                self._recording = False
                thread = self._recording_thread
        if thread is None:
            return self.recording_status()
        if thread and thread is not threading.current_thread():
            # The encoder still has to finish the queued frames and the MP4 index.
            thread.join(timeout=RECORDING_FINISH_TIMEOUT_SEC)
        return self.recording_status()

    def recording_file(self, filename: str) -> Path:
        safe_name = Path(filename).name
        path = RECORDINGS_DIR / safe_name
        if not path.exists() or not path.is_file():
            raise FileNotFoundError(safe_name)
        return path

    def _record_loop(self) -> None:
        """Collect camera frames here while a second thread encodes them.

        The camera buffer holds only the newest frame, so a slow write must not
        delay reading the next one.
        """
        with self._lock:
            path = self._recording_path
        output_width = capture_settings_service.state().output_width
        frames: queue.Queue = queue.Queue()
        writer = threading.Thread(target=self._write_recording, args=(path, frames), daemon=True)
        writer.start()
        try:
            last_id: int | None = None
            for frame_id, received_at, frame in self._new_camera_frames():
                missed = frame_id - last_id - 1 if last_id is not None else 0
                last_id = frame_id
                frame = self._scale_to_output(self._normalize_recording_frame(frame), output_width)
                # Queue.qsize is exact here: this thread is the only producer.
                if frames.qsize() * frame.nbytes >= RECORDING_QUEUE_BYTES:
                    missed += 1
                else:
                    self._draw_recording_overlay(frame)
                    frames.put((frame_id, received_at, frame))
                if missed:
                    with self._lock:
                        self._recording_dropped_frames += missed
                if not writer.is_alive():
                    break
        except Exception as exc:
            with self._lock:
                self._recording_error = str(exc)
        finally:
            with self._lock:
                self._recording_stopped_at = time.monotonic()
            frames.put(None)
            writer.join()
            with self._lock:
                self._recording = False
                self._recording_thread = None
            event_hub.publish({"type": "camera_recording", "recording": self.recording_status()})

    def _write_recording(self, path: Path, frames: queue.Queue) -> None:
        writer = None
        probe: list[tuple[int, float, object]] = []
        try:
            while True:
                item = frames.get()
                if item is not None and writer is None:
                    # Hold the first frames until the camera rate is known.
                    probe.append(item)
                    probed = item[1] - probe[0][1] >= RECORDING_FPS_PROBE_SEC
                    if not probed and len(probe) * item[2].nbytes < RECORDING_PROBE_BYTES:
                        continue
                if writer is None:
                    if len(probe) < 2:
                        if item is not None:
                            continue
                        raise RuntimeError("the recording was stopped before it received any frames")
                    writer = self._open_recording_writer(path, probe)
                    pending, probe = probe, []
                else:
                    pending = [] if item is None else [item]
                for _, _, frame in pending:
                    writer.write(frame)
                with self._lock:
                    self._recording_frame_count += len(pending)
                if item is None:
                    return
        except Exception as exc:
            with self._lock:
                self._recording_error = str(exc)
        finally:
            if writer is not None:
                writer.release()

    def _open_recording_writer(self, path: Path, probe: list[tuple[int, float, object]]):
        fps = self._measured_fps(probe)
        height, width = probe[0][2].shape[:2]
        writer = open_mp4_writer(path, fps, width, height)
        with self._lock:
            self._recording_fps = fps
        event_hub.publish({"type": "camera_recording", "recording": self.recording_status()})
        return writer

    def _new_camera_frames(self) -> Iterator[tuple[int, float, object]]:
        """Yield (frame_id, received_at, frame) once per new camera frame while recording."""
        last_id: int | None = None
        while self.recording and self.running:
            camera = get_camera_instance() if get_camera_instance is not None else None
            if camera is None or not camera.is_grabbing:
                # Mock camera: no frame counter, so sample at a fixed rate.
                frame = self.native_frame()
                if frame is not None:
                    last_id = (last_id or 0) + 1
                    yield last_id, time.perf_counter(), frame
                time.sleep(1.0 / FALLBACK_RECORDING_FPS)
                continue
            if camera.frame_count == last_id:
                time.sleep(NEW_FRAME_POLL_SEC)
                continue
            packet = self.frame_packet()
            if packet is None or packet["frame_id"] == last_id:
                time.sleep(NEW_FRAME_POLL_SEC)
                continue
            last_id = packet["frame_id"]
            yield last_id, packet["received_at"], packet["frame"]

    @staticmethod
    def _measured_fps(probe: list[tuple[int, float, object]]) -> float:
        ids = np.array([item[0] for item in probe], dtype=float)
        times = np.array([item[1] for item in probe])
        if times[-1] <= times[0]:
            return FALLBACK_RECORDING_FPS
        # A line through every frame averages out receipt jitter.
        times -= times.mean()
        fps = float(times @ (ids - ids.mean()) / (times @ times))
        return round(min(120.0, max(1.0, fps)), 2)

    @staticmethod
    def _normalize_recording_frame(frame):
        if cv2 is None:
            return frame
        if len(frame.shape) == 2:
            return cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
        if len(frame.shape) == 3 and frame.shape[2] == 4:
            return cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
        return frame

    @staticmethod
    def _draw_recording_overlay(frame) -> None:
        if cv2 is None:
            return
        try:
            state = serial_service.state()
            x = state.axes["X"].position_mm
            y = state.axes["Y"].position_mm
            z = state.axes["Z"].position_mm
        except Exception:
            return

        lines = [
            f"X {x:.5f} mm",
            f"Y {y:.5f} mm",
            f"Z {z:.5f} mm",
        ]
        font = cv2.FONT_HERSHEY_SIMPLEX
        # The box was designed at the preview width and scales with the video.
        ratio = frame.shape[1] / PREVIEW_WIDTH
        scale = 0.58 * ratio
        thickness = max(1, round(ratio))
        padding_x = round(10 * ratio)
        padding_y = round(8 * ratio)
        line_gap = round(5 * ratio)
        margin = round(10 * ratio)
        sizes = [cv2.getTextSize(line, font, scale, thickness) for line in lines]
        max_width = max(size[0][0] for size in sizes)
        text_height = sum(size[0][1] for size in sizes) + line_gap * (len(lines) - 1)
        baseline = max(size[1] for size in sizes)
        box_width = min(frame.shape[1] - margin * 2, max_width + padding_x * 2)
        box_height = text_height + baseline + padding_y * 2
        if box_width <= 0 or box_height <= 0:
            return

        left = margin
        top = margin
        right = left + box_width
        bottom = min(frame.shape[0] - margin, top + box_height)
        if bottom <= top:
            return

        # Darken only the box: copying a full-size frame here would slow recording.
        box = frame[top:bottom, left:right]
        box[:] = cv2.convertScaleAbs(box, alpha=0.45)
        text_x = left + padding_x
        text_y = top + padding_y + sizes[0][0][1]
        for index, line in enumerate(lines):
            if index > 0:
                text_y += sizes[index - 1][0][1] + line_gap
            cv2.putText(frame, line, (text_x, text_y), font, scale, (235, 255, 248), thickness, cv2.LINE_AA)


camera_service = CameraService()
