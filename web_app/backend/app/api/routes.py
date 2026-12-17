from __future__ import annotations

from collections.abc import AsyncIterator
import json

from fastapi import APIRouter, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, Response, StreamingResponse

from app.models import (
    AxesRequest,
    CaptureSettingsRequest,
    CommandRequest,
    ConnectRequest,
    JogRequest,
    LeadRequest,
    LimitRequest,
    ManualMotionPresetRequest,
    MicrostepRequest,
    MotorRequest,
    MoveRequest,
    MoveToRequest,
    RunRequest,
    SpeedRequest,
)
from app.services.camera_service import camera_service
from app.services.command_builder import build_axis_value_command, build_speed_command, normalize_axes, validate_microsteps
from app.services.events import event_hub
from app.services.manual_motion_preset_service import manual_motion_preset_service
from app.services.serial_service import serial_service
from app.services.shared_settings_service import capture_settings_service


router = APIRouter(prefix="/api")


def _mjpeg_response(frames) -> StreamingResponse:
    # Without no-store, Chromium reuses a finished stream for the same URL and shows
    # its last frame as a still image instead of opening a new stream.
    return StreamingResponse(frames, media_type="multipart/x-mixed-replace; boundary=frame",
                             headers={"Cache-Control": "no-store"})


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ports")
def ports() -> dict[str, object]:
    return {"ports": serial_service.list_ports()}


@router.get("/state")
def state():
    return serial_service.state()


@router.get('/saved-position')
def saved_position():
    return serial_service.saved_position_status()


@router.post('/saved-position')
def save_current_position():
    try:
        return serial_service.save_current_position()
    except (ValueError, RuntimeError, OSError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post('/saved-position/move')
def move_to_saved_position():
    try:
        return serial_service.move_to_saved_position()
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post('/joystick')
def configure_joystick(payload: dict):
    if type(payload.get('enabled')) is not bool or set(payload) != {'enabled'}:
        raise HTTPException(status_code=400, detail='Expected {"enabled": true/false}')
    try:
        return serial_service.set_joystick(payload['enabled'])
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


EVENT_KEEPALIVE_SEC = 2.0


def _sse_message(payload: dict[str, object]) -> str:
    data = json.dumps(jsonable_encoder(payload), ensure_ascii=False, separators=(",", ":"))
    return f"data: {data}\n\n"


@router.get("/events")
async def events() -> StreamingResponse:
    async def stream() -> AsyncIterator[str]:
        yield "retry: 2000\n\n"
        yield _sse_message({"type": "state", "state": serial_service.state().model_dump()})
        yield _sse_message({'type': 'saved_position', **serial_service.saved_position_status()})
        yield _sse_message({"type": "manual_motion_preset", "preset": manual_motion_preset_service.state().model_dump()})
        yield _sse_message({"type": "capture_settings", "settings": capture_settings_service.state().model_dump()})
        # A periodic ping lets the browser detect a stream that stopped delivering
        # (for example a dev proxy that kept the connection open after a restart).
        async for event in event_hub.subscribe(keepalive=EVENT_KEEPALIVE_SEC):
            yield _sse_message(event if event is not None else {"type": "ping"})

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/events/serial-monitor/clear")
async def clear_serial_monitor() -> dict[str, str]:
    await event_hub.publish_async({"type": "serial_monitor_clear"})
    return {"status": "ok"}


@router.get("/manual-motion/preset")
def manual_motion_preset():
    return manual_motion_preset_service.state()


@router.post("/manual-motion/preset")
async def update_manual_motion_preset(payload: ManualMotionPresetRequest):
    preset = manual_motion_preset_service.update(payload)
    await event_hub.publish_async({"type": "manual_motion_preset", "preset": preset.model_dump()})
    return preset


@router.get("/capture/settings")
def capture_settings():
    return capture_settings_service.state()


@router.post("/capture/settings")
async def update_capture_settings(payload: CaptureSettingsRequest):
    settings = capture_settings_service.update(payload)
    await event_hub.publish_async({"type": "capture_settings", "settings": settings.model_dump()})
    return settings


@router.post("/serial/connect")
def connect(payload: ConnectRequest):
    try:
        return serial_service.connect(payload.port)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/serial/disconnect")
def disconnect():
    return serial_service.disconnect()


@router.post("/commands/send")
def send_command(payload: CommandRequest) -> dict[str, str]:
    try:
        return {"command": serial_service.send(payload.command)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/commands/step")
def start_step(payload: CommandRequest) -> dict[str, str]:
    """Start one capture-script command."""
    try:
        return serial_service.start_step(payload.command)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/commands/step/wait")
def wait_step() -> dict[str, object]:
    try:
        return serial_service.wait_step()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/commands/help")
def help_command() -> dict[str, str]:
    return {"command": serial_service.send("HELP")}


@router.post("/commands/speed")
def set_speed(payload: SpeedRequest) -> dict[str, str]:
    try:
        axes = normalize_axes(payload.axes)
        command = build_speed_command({axis: payload.feedrate_mm_per_min for axis in axes})
        return {"command": serial_service.send(command)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/commands/home")
def home(payload: AxesRequest) -> dict[str, str]:
    try:
        axes = normalize_axes(payload.axes)
        return {"command": serial_service.send(f"HOME {axes}")}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/commands/stop")
def stop(payload: AxesRequest) -> dict[str, str]:
    try:
        axes = normalize_axes(payload.axes)
        return {"command": serial_service.send(f"STOP {axes}")}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/commands/pos")
def pos(payload: AxesRequest) -> dict[str, str]:
    try:
        axes = normalize_axes(payload.axes)
        return {"command": serial_service.send(f"POS {axes}")}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/commands/status")
def status(payload: AxesRequest) -> dict[str, str]:
    try:
        axes = normalize_axes(payload.axes)
        return {"command": serial_service.send(f"STATUS {axes}")}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/commands/micro")
def micro(payload: MicrostepRequest) -> dict[str, str]:
    try:
        axes = normalize_axes(payload.axes)
        validate_microsteps(payload.microsteps)
        return {"command": serial_service.send(f"MICRO {axes} {payload.microsteps}")}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/commands/motor")
def motor(payload: MotorRequest) -> dict[str, str]:
    try:
        axes = normalize_axes(payload.axes)
        return {"command": serial_service.send(f"MOTOR {axes} {payload.full_steps}")}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/commands/lead")
def lead(payload: LeadRequest) -> dict[str, str]:
    try:
        axes = normalize_axes(payload.axes)
        return {"command": serial_service.send(f"LEAD {axes} {payload.lead_mm:g}")}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/commands/limit")
def limit(payload: LimitRequest) -> dict[str, str]:
    try:
        axes = normalize_axes(payload.axes)
        return {"command": serial_service.send(f"LIMIT {axes} {payload.max_travel_mm:g}")}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/commands/run")
def run(payload: RunRequest) -> dict[str, str]:
    try:
        command = build_axis_value_command("RUN", {k.upper(): int(v) for k, v in payload.axis_steps.items()})
        return {"command": serial_service.send(command)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/commands/jog")
def jog(payload: JogRequest) -> dict[str, str]:
    try:
        axes = normalize_axes(payload.axes)
        direction = 1 if payload.direction > 0 else -1 if payload.direction < 0 else 0
        return {"command": serial_service.send(f"JOG {axes} {direction}")}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/commands/move")
def move(payload: MoveRequest) -> dict[str, str]:
    try:
        command = build_axis_value_command("MOVE", {k.upper(): float(v) for k, v in payload.axis_mm.items()})
        return {"command": serial_service.send(command)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/commands/moveto")
def moveto(payload: MoveToRequest) -> dict[str, str]:
    try:
        command = build_axis_value_command("MOVETO", {k.upper(): float(v) for k, v in payload.axis_mm.items()}, include_zero=True)
        return {"command": serial_service.send(command)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/camera/status")
def camera_status() -> dict[str, object]:
    return camera_service.status()


@router.post("/camera/start")
def camera_start() -> dict[str, object]:
    try:
        return camera_service.start()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/camera/stop")
def camera_stop() -> dict[str, object]:
    return camera_service.stop()


@router.get("/camera/recording")
def camera_recording_status() -> dict[str, object]:
    return camera_service.recording_status()


@router.post("/camera/recording/start")
def camera_recording_start() -> dict[str, object]:
    try:
        return camera_service.start_recording()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/camera/recording/stop")
def camera_recording_stop() -> dict[str, object]:
    return camera_service.stop_recording()


@router.get("/camera/recordings/{filename}")
def camera_recording_file(filename: str) -> FileResponse:
    try:
        file_path = camera_service.recording_file(filename)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="recording not found") from exc
    return FileResponse(file_path, media_type="video/mp4", filename=file_path.name)


@router.get("/camera/frame.png")
def camera_png_frame() -> Response:
    frame = camera_service.png_frame()
    if frame is None:
        raise HTTPException(status_code=404, detail="camera frame unavailable")
    return Response(frame, media_type="image/png")


@router.get("/camera/stream")
def camera_stream() -> StreamingResponse:
    if not camera_service.running:
        raise HTTPException(status_code=409, detail="camera is not running")
    return _mjpeg_response(camera_service.mjpeg_stream())
