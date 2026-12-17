from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class AxisState(BaseModel):
    axis: str
    position_mm: float = 0.0
    raw_steps: int = 0
    feedrate_mm_per_min: float = 50.0
    motor_full_steps_per_rev: int = 200
    lead_mm_per_rev: float = 2.0
    microsteps: int = 256
    mm_per_step: float = 0.0000390625
    steps_per_mm: float = 25600.0
    max_travel_mm: float = 0.0
    # Stage-wide: true while any axis runs a manual move, homing or Auto.
    busy: bool = False
    # This axis itself is turning, from its @STATE velocity.
    moving: bool = False
    # From the firmware @STATE homed mask; motion commands are rejected until HOME.
    homed: bool = False
    last_event: str = "idle"


class SystemState(BaseModel):
    connected: bool = False
    port: str | None = None
    baudrate: int = 115200
    feedrate_mm_per_min: float = 50.0
    axes: dict[str, AxisState] = Field(default_factory=dict)
    camera_running: bool = False
    # Firmware does not report this; None until a JOYSTICK command is acknowledged.
    joystick_enabled: bool | None = None
    position_bookmark_ready: bool = False


class ConnectRequest(BaseModel):
    port: str


class CommandRequest(BaseModel):
    command: str


class AxesRequest(BaseModel):
    axes: str = "XYZ"


class SpeedRequest(BaseModel):
    axes: str = "XYZ"
    feedrate_mm_per_min: float = Field(gt=0)


class MicrostepRequest(BaseModel):
    axes: str = "XYZ"
    microsteps: int


class MotorRequest(BaseModel):
    axes: str = "XYZ"
    full_steps: int = Field(gt=0)


class LeadRequest(BaseModel):
    axes: str = "XYZ"
    lead_mm: float = Field(gt=0)


class LimitRequest(BaseModel):
    axes: str = "XYZ"
    max_travel_mm: float = Field(ge=0)


class RunRequest(BaseModel):
    axis_steps: dict[str, int]


class JogRequest(BaseModel):
    axes: str
    direction: int = Field(ge=-1, le=1)


class MoveRequest(BaseModel):
    axis_mm: dict[str, float]


class MoveToRequest(BaseModel):
    axis_mm: dict[str, float]


class ManualMotionPreset(BaseModel):
    jog_mode: Literal["MOVE", "RUN"] = "MOVE"
    jog_mm: float = Field(default=0.01, gt=0)
    jog_steps: int = Field(default=1000, gt=0)
    continuous_jog_enabled: bool = False


class ManualMotionPresetRequest(BaseModel):
    jog_mode: Literal["MOVE", "RUN"] | None = None
    jog_mm: float | None = Field(default=None, gt=0)
    jog_steps: int | None = Field(default=None, gt=0)
    continuous_jog_enabled: bool | None = None


OutputWidth = Literal[0, 1920, 1296, 864]


class CaptureSettings(BaseModel):
    z_stack_min: float = Field(default=0.0, ge=0)
    z_stack_max: float = Field(default=25.0, ge=0)
    z_stack_capture_mode: Literal["stop", "continuous"] = "stop"
    z_stack_spacing_mode: Literal["step", "count"] = "step"
    z_stack_step_mm: float = Field(default=0.1, gt=0)
    z_stack_image_count: int = Field(default=10, ge=2)
    # Width of saved images and videos in pixels; 0 keeps the full sensor size.
    output_width: OutputWidth = 0


class CaptureSettingsRequest(BaseModel):
    z_stack_min: float | None = Field(default=None, ge=0)
    z_stack_max: float | None = Field(default=None, ge=0)
    z_stack_capture_mode: Literal["stop", "continuous"] | None = None
    z_stack_spacing_mode: Literal["step", "count"] | None = None
    z_stack_step_mm: float | None = Field(default=None, gt=0)
    z_stack_image_count: int | None = Field(default=None, ge=2)
    output_width: OutputWidth | None = None
