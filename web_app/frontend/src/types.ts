export type AxisName = "X" | "Y" | "Z";

export interface AxisState {
  axis: AxisName;
  position_mm: number;
  raw_steps: number;
  feedrate_mm_per_min: number;
  motor_full_steps_per_rev: number;
  lead_mm_per_rev: number;
  microsteps: number;
  mm_per_step: number;
  steps_per_mm: number;
  max_travel_mm: number;
  /** Stage-wide: true while any axis runs a manual move, homing or Auto. */
  busy: boolean;
  /** This axis itself is turning (nonzero firmware velocity). */
  moving?: boolean;
  /** Firmware rejects motion on an axis until it has been homed. */
  homed?: boolean;
  last_event: string;
}

export interface SystemState {
  connected: boolean;
  port: string | null;
  baudrate: number;
  feedrate_mm_per_min: number;
  axes: Record<AxisName, AxisState>;
  camera_running: boolean;
  /** null until a JOYSTICK command is acknowledged; the firmware does not report it. */
  joystick_enabled?: boolean | null;
  position_bookmark_ready?: boolean;
}

export interface SavedPositionStatus {
  position: {
    version: number;
    axis_mm: Record<AxisName, number>;
    steps_per_mm: Record<AxisName, number>;
    saved_at: string;
  } | null;
  error: string | null;
}

export interface SerialPortInfo {
  device: string;
  description: string;
}

export interface CameraRecordingStatus {
  running: boolean;
  filename: string | null;
  path: string | null;
  url: string | null;
  /** Camera frame rate measured at the start of the recording; null until measured. */
  fps: number | null;
  frame_count: number;
  /** Camera frames the recorder missed because it fell behind. */
  dropped_frames?: number;
  elapsed_sec: number;
  error: string | null;
}

export type JogMode = "MOVE" | "RUN";

export interface ManualMotionPreset {
  jog_mode: JogMode;
  jog_mm: number;
  jog_steps: number;
  continuous_jog_enabled: boolean;
}

export type ZStackCaptureMode = "stop" | "continuous";
export type ZStackSpacingMode = "step" | "count";

export interface CaptureSettings {
  z_stack_min: number;
  z_stack_max: number;
  z_stack_capture_mode: ZStackCaptureMode;
  z_stack_spacing_mode: ZStackSpacingMode;
  z_stack_step_mm: number;
  z_stack_image_count: number;
  /** Width of saved images and videos in pixels; 0 keeps the full sensor size. */
  output_width: number;
}

export interface CameraResolution {
  value: number;
  width: number;
  height: number;
}

export interface FirmwareEvent {
  type: string;
  position?: SavedPositionStatus['position'];
  error?: string | null;
  raw?: string;
  parsed?: boolean;
  level?: string;
  scope?: string;
  axis?: AxisName;
  event?: string;
  fields?: Record<string, string | number>;
  command?: string;
  connected?: boolean;
  running?: boolean;
  port?: string | null;
  state?: SystemState;
  recording?: CameraRecordingStatus;
  preset?: ManualMotionPreset;
  settings?: CaptureSettings;
  message?: string;
  server_ts?: string;
}
