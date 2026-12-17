import { type DirectoryHandle, isCanceled, type SaveFileHandle, type SaveFilePickerWindow, writeBlobToDirectory, writeBlobToFile } from "./files";
import { ScriptCapture } from "./ScriptCapture";
import { SnackbarStack, useSnackbar } from "./Snackbar";
import { WindowControls } from "./WindowControls";
import { desktop, openWebsite, setDesktopActivity, recordStartupPhase } from "./desktop";
import {
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  Bookmark,
  Camera,
  ChevronDown,
  CircleStop,
  Copy,
  Crosshair,
  Gamepad2,
  HelpCircle,
  Home,
  Info,
  Microscope,
  Move,
  Plug,
  RefreshCw,
  Save,
  Send,
  Settings,
  Square,
  Trash2,
} from "lucide-react";
import { type InputHTMLAttributes, type PointerEvent as ReactPointerEvent, type ReactNode, type WheelEvent as ReactWheelEvent, useEffect, useRef, useState } from "react";
import commandReference from "../../../docs/SERIAL_PROTOCOL.md?raw";
import { CollapsibleSection, Dialog, Notice, SectionHeading, Segmented, SelectField, SerialLog, SettingRow, StatusChip, StatusMenu, Switch } from "./ui";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Kbd } from "@/components/ui/kbd";
import { Progress } from "@/components/ui/progress";
import { api, cameraStreamUrl, eventsUrl } from "./api";
import type {
  AxisName,
  CameraRecordingStatus,
  CameraResolution,
  CaptureSettings,
  FirmwareEvent,
  JogMode,
  ManualMotionPreset,
  SerialPortInfo,
  SavedPositionStatus,
  SystemState,
  ZStackCaptureMode,
  ZStackSpacingMode
} from "./types";

const AXES: AxisName[] = ["X", "Y", "Z"];
const MICROSTEPS = [1, 2, 4, 8, 16, 32, 64, 128, 256];
const JOG_MM_PRESETS = [0.001, 0.01, 0.1, 1];
const JOG_HOLD_DELAY_MS = 350;
const REPEAT_HOLD_INTERVAL_MS = 160;
const WHEEL_JOG_THRESHOLD = 200;
const WHEEL_JOG_THROTTLE_MS = 200;
const MM_DISPLAY_DECIMALS = 5;
const Z_POSITION_TOLERANCE_MM = 0.00005;
const Z_STACK_MAX_IMAGES = 10000;
const CONTINUOUS_CAPTURE_MIN_INTERVAL_MS = 500;
const CONTINUOUS_CAPTURE_INTERVAL_OVERHEAD_MS = 80;
const CONTINUOUS_CAPTURE_INTERVAL_SAFETY_FACTOR = 1.35;
const MIN_Z_FEEDRATE_MM_PER_MIN = 0.001;
// The backend pings every 2 s, so this much silence means the event stream stalled.
const EVENT_STREAM_STALL_MS = 6000;

type LogLine = {
  id: number;
  text: string;
  tone: "tx" | "info" | "warn" | "error" | "pc";
};

type Page = "manual" | "settings";

type InterfaceMode = "manual" | "other";

const APP_INFO = {
  name: "MEMS Camera Controller",
  version: "1.0.1",
  maintainer: "Kahald Team",
  website: "kahald.com",
  tagline: "Microscope Stage and Camera Control",
  rights: "All rights reserved",
  lab: "Kahald Team"
};

const PAGES: Array<{ id: Page; label: string; icon: ReactNode }> = [
  { id: "manual", label: "Manual Control", icon: <Move size={16} /> },
  { id: "settings", label: "Settings", icon: <Settings size={16} /> }
];

type AxisConfig = {
  feedrate: number;
  microsteps: number;
  motorSteps: number;
  leadMm: number;
  limitMm: number;
};

type ActiveJog = {
  axis: AxisName;
  direction: -1 | 1;
  continuous: boolean;
  repeating: boolean;
};

type UsNumberInputProps = Omit<InputHTMLAttributes<HTMLInputElement>, "onChange" | "type" | "value"> & {
  integer?: boolean;
  /** Show exactly this many decimals and reject longer input. */
  decimals?: number;
  onValueChange: (value: number) => void;
  value: number;
};

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

const defaultAxisConfig: Record<AxisName, AxisConfig> = {
  X: { feedrate: 50, microsteps: 256, motorSteps: 200, leadMm: 2, limitMm: 60 },
  Y: { feedrate: 50, microsteps: 256, motorSteps: 200, leadMm: 2, limitMm: 30 },
  Z: { feedrate: 50, microsteps: 256, motorSteps: 200, leadMm: 2, limitMm: 25 }
};

const emptyState: SystemState = {
  connected: false,
  port: null,
  baudrate: 115200,
  feedrate_mm_per_min: 50,
  camera_running: false,
  axes: {
    X: { axis: "X", position_mm: 0, raw_steps: 0, feedrate_mm_per_min: 50, motor_full_steps_per_rev: 200, lead_mm_per_rev: 2, microsteps: 256, mm_per_step: 0.0000390625, steps_per_mm: 25600, max_travel_mm: 60, busy: false, last_event: "idle" },
    Y: { axis: "Y", position_mm: 0, raw_steps: 0, feedrate_mm_per_min: 50, motor_full_steps_per_rev: 200, lead_mm_per_rev: 2, microsteps: 256, mm_per_step: 0.0000390625, steps_per_mm: 25600, max_travel_mm: 30, busy: false, last_event: "idle" },
    Z: { axis: "Z", position_mm: 0, raw_steps: 0, feedrate_mm_per_min: 50, motor_full_steps_per_rev: 200, lead_mm_per_rev: 2, microsteps: 256, mm_per_step: 0.0000390625, steps_per_mm: 25600, max_travel_mm: 25, busy: false, last_event: "idle" }
  }
};

const emptyMoveToDirty: Record<AxisName, boolean> = {
  X: false,
  Y: false,
  Z: false
};

const emptyCameraRecordingStatus: CameraRecordingStatus = {
  running: false,
  filename: null,
  path: null,
  url: null,
  fps: null,
  frame_count: 0,
  elapsed_sec: 0,
  error: null
};

function configFromState(state: SystemState): Record<AxisName, AxisConfig> {
  return {
    X: {
      feedrate: state.axes.X.feedrate_mm_per_min,
      microsteps: state.axes.X.microsteps,
      motorSteps: state.axes.X.motor_full_steps_per_rev,
      leadMm: state.axes.X.lead_mm_per_rev,
      limitMm: state.axes.X.max_travel_mm
    },
    Y: {
      feedrate: state.axes.Y.feedrate_mm_per_min,
      microsteps: state.axes.Y.microsteps,
      motorSteps: state.axes.Y.motor_full_steps_per_rev,
      leadMm: state.axes.Y.lead_mm_per_rev,
      limitMm: state.axes.Y.max_travel_mm
    },
    Z: {
      feedrate: state.axes.Z.feedrate_mm_per_min,
      microsteps: state.axes.Z.microsteps,
      motorSteps: state.axes.Z.motor_full_steps_per_rev,
      leadMm: state.axes.Z.lead_mm_per_rev,
      limitMm: state.axes.Z.max_travel_mm
    }
  };
}

function formatNumber(value: number, decimals?: number): string {
  if (!Number.isFinite(value)) return "";
  return decimals === undefined ? String(value) : value.toFixed(decimals);
}

function formatMm(value: number): string {
  return value.toFixed(MM_DISPLAY_DECIMALS);
}

function formatFeedrate(value: number): string {
  return value.toFixed(5).replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "");
}

function cameraCaptureFileName(zPositionMm: number): string {
  const timestamp = new Date().toISOString().replace(/[:.]/g, "-").replace("T", "_").slice(0, 23);
  const zLabel = formatMm(zPositionMm).replace("-", "neg").replace(".", "p");
  return `mems_z_${zLabel}mm_${timestamp}.png`;
}

function cameraRecordingFileName(): string {
  const timestamp = new Date().toISOString().replace(/[:.]/g, "-").replace("T", "_").slice(0, 19);
  return `camera_${timestamp}.mp4`;
}

function zStackFileName(index: number, zPositionMm: number): string {
  const sequence = String(index).padStart(4, "0");
  return `img_${sequence}_z${formatMm(zPositionMm)}.png`;
}

function roundMm(value: number): number {
  return Number(formatMm(value));
}

function buildZStackPositions(zMin: number, zMax: number, spacingMode: ZStackSpacingMode, stepMm: number, imageCount: number): number[] {
  if (spacingMode === "count") {
    if (imageCount <= 1) return [roundMm(zMax)];
    const interval = (zMax - zMin) / (imageCount - 1);
    return Array.from({ length: imageCount }, (_, index) => roundMm(zMax - interval * index));
  }

  const positions: number[] = [];
  for (let z = zMax; z > zMin + Z_POSITION_TOLERANCE_MM / 2; z -= stepMm) {
    positions.push(roundMm(z));
    if (positions.length > Z_STACK_MAX_IMAGES) break;
  }
  const roundedMin = roundMm(zMin);
  if (positions.length === 0 || Math.abs(positions[positions.length - 1] - roundedMin) > Z_POSITION_TOLERANCE_MM / 2) {
    positions.push(roundedMin);
  }
  return positions;
}

function validateZStackSettings(
  zMin: number,
  zMax: number,
  spacingMode: ZStackSpacingMode,
  stepMm: number,
  imageCount: number,
  maxTravelMm: number
): string | null {
  if (![zMin, zMax, stepMm, imageCount].every(Number.isFinite)) return "Z Stack settings are invalid";
  if (zMin < 0 || zMax < 0) return "Z min and Z max must be zero or greater";
  if (zMin >= zMax) return "Z max must be greater than Z min";
  if (maxTravelMm > 0 && zMax > maxTravelMm) return `Z max must be within ${formatMm(maxTravelMm)} mm`;
  if (spacingMode === "step" && stepMm <= 0) return "Step distance must be greater than zero";
  if (spacingMode === "count" && (!Number.isInteger(imageCount) || imageCount < 2)) return "Image count must be at least 2";

  const positions = buildZStackPositions(zMin, zMax, spacingMode, stepMm, imageCount);
  if (positions.length > Z_STACK_MAX_IMAGES) return `Z Stack is limited to ${Z_STACK_MAX_IMAGES} images`;
  return null;
}

function continuousCaptureIntervalMs(measuredCaptureMs: number): number {
  return Math.max(
    CONTINUOUS_CAPTURE_MIN_INTERVAL_MS,
    measuredCaptureMs * CONTINUOUS_CAPTURE_INTERVAL_SAFETY_FACTOR + CONTINUOUS_CAPTURE_INTERVAL_OVERHEAD_MS
  );
}

function continuousZFeedrateMmPerMin(positions: number[], captureIntervalMs: number): number {
  if (positions.length < 2) return MIN_Z_FEEDRATE_MM_PER_MIN;
  const distanceMm = Math.abs(positions[positions.length - 1] - positions[0]);
  const travelTimeMs = captureIntervalMs * (positions.length - 1);
  if (distanceMm <= 0 || travelTimeMs <= 0) return MIN_Z_FEEDRATE_MM_PER_MIN;
  return Math.max(MIN_Z_FEEDRATE_MM_PER_MIN, distanceMm / travelTimeMs * 60_000);
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

function UsNumberInput({ integer = false, decimals, onValueChange, value, ...props }: UsNumberInputProps) {
  const [draft, setDraft] = useState(formatNumber(value, decimals));
  const [shown, setShown] = useState({ value, decimals });
  const [focused, setFocused] = useState(false);

  // Adjusted during render rather than in an effect, so a value streamed many times a
  // second cannot chain effect updates. Keep what the user is typing; only reformat when
  // the value changed elsewhere.
  if (!Object.is(shown.value, value) || shown.decimals !== decimals) {
    setShown({ value, decimals });
    if (!(focused && Number(draft) === value)) setDraft(formatNumber(value, decimals));
  }

  function updateDraft(rawValue: string) {
    const normalized = rawValue.replace(/,/g, ".");
    const fraction = decimals === undefined ? "*" : `{0,${decimals}}`;
    const valid = integer ? /^-?\d*$/.test(normalized) : new RegExp(String.raw`^-?\d*(?:\.\d` + fraction + ")?$").test(normalized);
    if (!valid) return;

    setDraft(normalized);
    const nextValue = Number(normalized);
    if (normalized !== "" && normalized !== "-" && normalized !== "." && normalized !== "-." && Number.isFinite(nextValue)) {
      onValueChange(nextValue);
    }
  }

  return (
    <Input
      {...props}
      type="text"
      inputMode={integer ? "numeric" : "decimal"}
      lang="en-US"
      value={draft}
      onFocus={() => setFocused(true)}
      onBlur={() => { setFocused(false); setDraft(formatNumber(value, decimals)); }}
      onChange={(event) => updateDraft(event.target.value)}
    />
  );
}

function eventTone(event: FirmwareEvent): LogLine["tone"] {
  if (event.type === "command_tx") return "tx";
  if (event.level === "ERROR" || event.type === "serial_error") return "error";
  if (event.level === "WARN") return "warn";
  if (event.type === "connection") return "pc";
  return "info";
}

function formatEvent(event: FirmwareEvent): string {
  if (event.raw) return event.raw;
  if (event.type === "command_tx") return `> ${event.command}`;
  if (event.type === "connection") return event.connected ? `[PC] connected ${event.port}` : "[PC] disconnected";
  if (event.type === "serial_error") return `[Serial error] ${event.message}`;
  return JSON.stringify(event);
}

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function renderInlineMarkdown(value: string): string {
  return escapeHtml(value)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
}

function markdownToHtml(markdown: string): string {
  const lines = markdown.replace(/\r\n/g, "\n").split("\n");
  const html: string[] = [];
  let paragraph: string[] = [];
  let listItems: string[] = [];
  let codeLines: string[] = [];
  let inCodeBlock = false;
  let codeLanguage = "";

  function flushParagraph() {
    if (!paragraph.length) return;
    html.push(`<p>${renderInlineMarkdown(paragraph.join(" "))}</p>`);
    paragraph = [];
  }

  function flushList() {
    if (!listItems.length) return;
    html.push(`<ul>${listItems.map((item) => `<li>${renderInlineMarkdown(item)}</li>`).join("")}</ul>`);
    listItems = [];
  }

  function flushFlow() {
    flushParagraph();
    flushList();
  }

  for (const line of lines) {
    if (line.startsWith("```")) {
      if (inCodeBlock) {
        const languageClass = codeLanguage ? ` class="language-${escapeHtml(codeLanguage)}"` : "";
        html.push(`<pre><code${languageClass}>${escapeHtml(codeLines.join("\n"))}</code></pre>`);
        codeLines = [];
        codeLanguage = "";
        inCodeBlock = false;
      } else {
        flushFlow();
        inCodeBlock = true;
        codeLanguage = line.slice(3).trim();
      }
      continue;
    }

    if (inCodeBlock) {
      codeLines.push(line);
      continue;
    }

    const trimmed = line.trim();
    if (!trimmed) {
      flushFlow();
      continue;
    }

    const heading = /^(#{1,3})\s+(.+)$/.exec(trimmed);
    if (heading) {
      flushFlow();
      const level = heading[1].length;
      html.push(`<h${level}>${renderInlineMarkdown(heading[2])}</h${level}>`);
      continue;
    }

    if (trimmed.startsWith("- ")) {
      flushParagraph();
      listItems.push(trimmed.slice(2));
      continue;
    }

    flushList();
    paragraph.push(trimmed);
  }

  if (inCodeBlock) {
    html.push(`<pre><code>${escapeHtml(codeLines.join("\n"))}</code></pre>`);
  }
  flushFlow();

  return html.join("");
}

const commandReferenceHtml = markdownToHtml(commandReference);

export function App({ backendReady = true, closing = false }: { backendReady?: boolean; closing?: boolean }) {
  const [state, setState] = useState<SystemState>(emptyState);
  const [savedPosition, setSavedPosition] = useState<SavedPositionStatus>({ position: null, error: null });
  const [ports, setPorts] = useState<SerialPortInfo[]>([]);
  const [selectedPort, setSelectedPort] = useState("");
  const [axisConfig, setAxisConfig] = useState<Record<AxisName, AxisConfig>>(defaultAxisConfig);
  const [setupAxis, setSetupAxis] = useState<AxisName | null>(null);
  const [jogMode, setJogMode] = useState<JogMode>("MOVE");
  const [continuousJogEnabled, setContinuousJogEnabled] = useState(false);
  const [jogSteps, setJogSteps] = useState(1000);
  const [jogMm, setJogMm] = useState(0.01);
  const [moveToEdits, setMoveToEdits] = useState<Record<AxisName, number>>({ X: 0, Y: 0, Z: 0 });
  const [moveToDirty, setMoveToDirty] = useState<Record<AxisName, boolean>>(emptyMoveToDirty);
  // Derived, not synced in an effect: the stage streams positions many times a second while it moves.
  const moveTo = Object.fromEntries(AXES.map((axis) => [axis, moveToDirty[axis]
    ? moveToEdits[axis]
    : state.axes[axis].position_mm])) as Record<AxisName, number>;
  const [customCommand, setCustomCommand] = useState("");
  const [commandHelpOpen, setCommandHelpOpen] = useState(false);
  const [logs, setLogs] = useState<LogLine[]>([]);
  const [streamKey, setStreamKey] = useState(0);
  const [documentVisible, setDocumentVisible] = useState(document.visibilityState === "visible");
  useEffect(() => {
    const update = () => setDocumentVisible(document.visibilityState === "visible");
    document.addEventListener("visibilitychange", update);
    return () => document.removeEventListener("visibilitychange", update);
  }, []);
  const [busy, setBusy] = useState(false);
  const [page, setPage] = useState<Page>("manual");
  const interfaceMode: InterfaceMode = page === "manual" ? "manual" : "other";
  const [aboutOpen, setAboutOpen] = useState(false);
  const [aboutCopied, setAboutCopied] = useState(false);
  const [cameraBusy, setCameraBusy] = useState(false);
  const [cameraRecording, setCameraRecording] = useState<CameraRecordingStatus>(emptyCameraRecordingStatus);
  const [cameraRecordingBusy, setCameraRecordingBusy] = useState(false);
  const { snacks, notify, dismiss } = useSnackbar();
  const [zStackBusy, setZStackBusy] = useState(false);
  const [captureBusy, setCaptureBusy] = useState(false);
  const [outputWidth, setOutputWidth] = useState(0);
  const [cameraResolutions, setCameraResolutions] = useState<CameraResolution[]>([]);
  const [captureStatus, setCaptureStatus] = useState<string | null>(null);
  const [zStackMin, setZStackMin] = useState(0);
  const [zStackMax, setZStackMax] = useState(emptyState.axes.Z.max_travel_mm);
  const [zStackCaptureMode, setZStackCaptureMode] = useState<ZStackCaptureMode>("stop");
  const [zStackSpacingMode, setZStackSpacingMode] = useState<ZStackSpacingMode>("step");
  const [zStackStepMm, setZStackStepMm] = useState(0.1);
  const [zStackImageCount, setZStackImageCount] = useState(10);
  const [zStackProgress, setZStackProgress] = useState<{ current: number; total: number } | null>(null);
  const logId = useRef(0);
  const cameraRecordingFileHandle = useRef<SaveFileHandle | null>(null);
  const cameraRecordingSaveInProgress = useRef(false);
  const cameraRecordingSaved = useRef(false);
  const jogHoldTimer = useRef<number | null>(null);
  const keyboardJogHoldTimer = useRef<number | null>(null);
  const repeatHoldInterval = useRef<number | null>(null);
  const wheelJogLastAt = useRef(0);
  const wheelJogDelta = useRef(0);
  const activePointerJog = useRef<ActiveJog | null>(null);
  const activeKeyboardJog = useRef<(ActiveJog & { key: string }) | null>(null);
  const stateRef = useRef(state);
  const setupAxisRef = useRef<AxisName | null>(null);
  const zStackCancelRequested = useRef(false);
  const scriptCanceled = useRef(false);

  const connected = state.connected;
  const zStackValidation = validateZStackSettings(
    zStackMin,
    zStackMax,
    zStackSpacingMode,
    zStackStepMm,
    zStackImageCount,
    state.axes.Z.max_travel_mm
  );
  const zStackPlannedCount = zStackValidation
    ? 0
    : buildZStackPositions(zStackMin, zStackMax, zStackSpacingMode, zStackStepMm, zStackImageCount).length;
  const axesMoving = AXES.some((axis) => state.axes[axis].busy);
  const homedAxes = Object.fromEntries(AXES.map((axis) => [axis, state.axes[axis].homed === true])) as Record<AxisName, boolean>;
  const allHomed = AXES.every((axis) => homedAxes[axis]);
  // Jog settings only matter once at least one axis can move.
  const jogSettingsLocked = !connected || !AXES.some((axis) => homedAxes[axis]);
  // Same condition as the other moves: connected, idle and every axis homed.
  const zStackLocked = !connected || busy || captureBusy || !allHomed;
  const captureBlockedReason = !connected ? "Connect the stage first"
    : !allHomed ? "Home All first"
    : !state.camera_running ? "Start the camera first"
    : captureBusy ? "Another capture is running"
    : null;
  const zStackBlockedReason = zStackBusy ? "Preparing…" : captureBlockedReason;
  const joystickEnabled = state.joystick_enabled ?? null;
  // Mirrors the firmware guard so the switch explains why it is locked.
  const joystickBlockedReason = !connected ? "Connect the stage first"
    : busy || axesMoving ? "Wait until the stage is idle"
    : null;
  useEffect(() => {
    void setDesktopActivity(captureBusy || cameraRecording.running || cameraRecordingBusy || axesMoving);
  }, [captureBusy, cameraRecording.running, cameraRecordingBusy, axesMoving]);
  useEffect(() => {
    const closing = () => { cancelCaptures(); };
    window.addEventListener("miria-closing", closing);
    return () => window.removeEventListener("miria-closing", closing);
  }, []);
  useEffect(() => {
    void recordStartupPhase("controls_mounted");
  }, []);

  function cancelCaptures() {
    zStackCancelRequested.current = true;
    scriptCanceled.current = true;
  }

  /** Also ends a running Z-stack or script, so neither starts the next move. */
  function stopAll() {
    cancelCaptures();
    void sendMotionAction(() => api.stop("ALL"));
  }

  /** Stage and application errors: kept in the log and shown on screen. */
  function reportError(error: unknown, title = "Something went wrong") {
    appendLog(`[PC error] ${errorText(error)}`, "error");
    notify({ topic: "error", tone: "error", title, detail: errorText(error) });
  }

  function appendLog(text: string, tone: LogLine["tone"] = "pc") {
    setLogs((current) => [
      ...current.slice(-199),
      {
        id: logId.current++,
        text,
        tone
      }
    ]);
  }

  function applyManualMotionPreset(preset: ManualMotionPreset) {
    setJogMode(preset.jog_mode);
    setJogMm(preset.jog_mm);
    setJogSteps(preset.jog_steps);
    setContinuousJogEnabled(preset.continuous_jog_enabled);
  }

  function publishManualMotionPreset(preset: Partial<ManualMotionPreset>) {
    api.updateManualMotionPreset(preset).catch((error) => {
      reportError(error, "Jog settings were not saved");
    });
  }

  function applyCaptureSettings(settings: CaptureSettings) {
    setZStackMin(settings.z_stack_min);
    setZStackMax(settings.z_stack_max);
    setZStackCaptureMode(settings.z_stack_capture_mode);
    setZStackSpacingMode(settings.z_stack_spacing_mode);
    setZStackStepMm(settings.z_stack_step_mm);
    setZStackImageCount(settings.z_stack_image_count);
    setOutputWidth(settings.output_width);
  }

  function updateOutputWidth(value: number) {
    setOutputWidth(value);
    publishCaptureSettings({ output_width: value });
  }

  function publishCaptureSettings(settings: Partial<CaptureSettings>) {
    api.updateCaptureSettings(settings).catch((error) => {
      reportError(error, "Capture settings were not saved");
    });
  }

  function applySystemState(next: SystemState) {
    stateRef.current = next;
    setState(next);
    const deviceConfig = configFromState(next);
    setAxisConfig((current) => {
      const editingAxis = setupAxisRef.current;
      return editingAxis ? { ...deviceConfig, [editingAxis]: current[editingAxis] } : deviceConfig;
    });
  }

  function patchSystemState(updater: (current: SystemState) => SystemState) {
    const next = updater(stateRef.current);
    stateRef.current = next;
    setState(next);
  }

  function updateFromFirmware(event: FirmwareEvent) {
    if (!event.parsed) return;
    if (!event.axis) return;
    const fields = event.fields ?? {};
    const axis = event.axis!;
    const current = stateRef.current;
    const currentAxis = current.axes[axis];
    const nextAxis = {
      ...currentAxis,
      last_event: event.event || currentAxis.last_event,
      feedrate_mm_per_min: typeof fields.feedrate_mm_per_min === "number" ? Number(fields.feedrate_mm_per_min) : currentAxis.feedrate_mm_per_min,
      motor_full_steps_per_rev: typeof fields.motor_full_steps_per_rev === "number" ? Number(fields.motor_full_steps_per_rev) : currentAxis.motor_full_steps_per_rev,
      lead_mm_per_rev: typeof fields.lead_mm_per_rev === "number" ? Number(fields.lead_mm_per_rev) : currentAxis.lead_mm_per_rev,
      microsteps: typeof fields.microsteps === "number" ? Number(fields.microsteps) : currentAxis.microsteps,
      mm_per_step: typeof fields.mm_per_step === "number" ? Number(fields.mm_per_step) : currentAxis.mm_per_step,
      steps_per_mm: typeof fields.steps_per_mm === "number" ? Number(fields.steps_per_mm) : currentAxis.steps_per_mm,
      max_travel_mm: typeof fields.max_travel_mm === "number" ? Number(fields.max_travel_mm) : currentAxis.max_travel_mm,
      position_mm: typeof fields.position_mm === "number" ? Number(fields.position_mm) : currentAxis.position_mm,
      raw_steps: typeof fields.raw_steps === "number" ? Number(fields.raw_steps) : currentAxis.raw_steps,
      busy: currentAxis.busy
    };
    if (["move_relative", "move_absolute", "run_relative", "homing_start", "motion_progress", "jog_start", "jog_decelerate"].includes(event.event || "")) {
      nextAxis.busy = true;
    }
    if (["motion_complete", "homing_complete", "stop", "move_absolute_skipped", "limit_block", "jog_complete", "jog_idle"].includes(event.event || "")) {
      nextAxis.busy = false;
    }
    const next = {
      ...current,
      axes: {
        ...current.axes,
        [axis]: nextAxis
      }
    };
    applySystemState(next);
  }

  function markZMovePending() {
    const current = stateRef.current;
    const next = {
      ...current,
      axes: {
        ...current.axes,
        Z: {
          ...current.axes.Z,
          busy: true,
          last_event: "moveto_pending"
        }
      }
    };
    stateRef.current = next;
    setState(next);
  }

  function clearZMovePending() {
    const current = stateRef.current;
    if (current.axes.Z.last_event !== "moveto_pending") return;
    const next = {
      ...current,
      axes: {
        ...current.axes,
        Z: {
          ...current.axes.Z,
          busy: false,
          last_event: "idle"
        }
      }
    };
    stateRef.current = next;
    setState(next);
  }

  function markZFeedrate(feedrate: number) {
    const current = stateRef.current;
    const next = {
      ...current,
      feedrate_mm_per_min: feedrate,
      axes: {
        ...current.axes,
        Z: {
          ...current.axes.Z,
          feedrate_mm_per_min: feedrate
        }
      }
    };
    stateRef.current = next;
    setState(next);
    setAxisConfig((currentConfig) => ({
      ...currentConfig,
      Z: {
        ...currentConfig.Z,
        feedrate
      }
    }));
  }

  async function sendZMoveTo(target: number): Promise<number> {
    const roundedTarget = roundMm(target);
    markZMovePending();
    try {
      await api.moveto({ Z: roundedTarget });
    } catch (error) {
      clearZMovePending();
      throw error;
    }
    return roundedTarget;
  }

  async function setZFeedrate(feedrate: number) {
    await api.speed("Z", feedrate);
    markZFeedrate(feedrate);
  }

  async function runAction(action: () => Promise<unknown>) {
    setBusy(true);
    try {
      await action();
    } catch (error) {
      reportError(error);
    } finally {
      setBusy(false);
    }
  }

  async function sendMotionAction(action: () => Promise<unknown>) {
    try {
      await action();
    } catch (error) {
      reportError(error);
    }
  }

  async function toggleCamera() {
    setCameraBusy(true);
    try {
      await (state.camera_running ? api.cameraStop() : api.cameraStart());
    } catch (error) {
      notify({ topic: "camera", tone: "error", title: "Camera error", detail: errorText(error) });
    } finally {
      setCameraBusy(false);
    }
  }

  async function toggleCameraRecording() {
    setCameraRecordingBusy(true);
    try {
      if (cameraRecording.running) {
        notify({ topic: "video", tone: "info", title: "Saving video…" });
        const next = await api.cameraRecordingStop();
        setCameraRecording(next);
        await saveFinishedCameraRecording(next);
      } else {
        await startCameraRecording();
      }
    } catch (error) {
      if (isCanceled(error)) return;
      reportVideoError(error);
    } finally {
      setCameraRecordingBusy(false);
    }
  }

  function reportVideoError(error: unknown) {
    notify({ topic: "video", tone: "error", title: "Video error", detail: errorText(error) });
  }

  async function startCameraRecording() {
    const pickerWindow = window as SaveFilePickerWindow;
    if (!pickerWindow.showSaveFilePicker) {
      throw new Error(`Chrome only allows choosing a save location on localhost or HTTPS. Open this app with HTTPS, or mark ${window.location.origin} as a secure origin in Chrome.`);
    }

    const handle = await pickerWindow.showSaveFilePicker({
      suggestedName: cameraRecordingFileName(),
      types: [
        {
          description: "MP4 video",
          accept: {
            "video/mp4": [".mp4"]
          }
        }
      ]
    });
    cameraRecordingFileHandle.current = handle;
    cameraRecordingSaveInProgress.current = false;
    cameraRecordingSaved.current = false;

    try {
      const next = await api.cameraRecordingStart();
      setCameraRecording(next);
      if (next.error) {
        throw new Error(next.error);
      }
      notify({ topic: "video", tone: "info", title: "Recording started", path: handle.path });
    } catch (error) {
      cameraRecordingFileHandle.current = null;
      throw error;
    }
  }

  async function saveFinishedCameraRecording(recording: CameraRecordingStatus) {
    if (recording.running || !recording.url || !cameraRecordingFileHandle.current || cameraRecordingSaved.current || cameraRecordingSaveInProgress.current) {
      if (recording.error && !cameraRecordingSaved.current && !cameraRecordingSaveInProgress.current) reportVideoError(recording.error);
      return;
    }

    cameraRecordingSaveInProgress.current = true;
    try {
      const handle = cameraRecordingFileHandle.current;
      try {
        if (handle.moveRecording && recording.filename) {
          await handle.moveRecording(recording.filename);
        } else {
          await writeBlobToFile(handle, await api.cameraRecordingFile(recording.url));
        }
      } catch (error) {
        throw new Error(`The video could not be saved there: ${errorText(error)}. It is kept in %LOCALAPPDATA%\\vn.mems.camera-controller\\recordings`);
      }
      cameraRecordingSaved.current = true;
      cameraRecordingFileHandle.current = null;
      const saved = { topic: "video", path: handle.path ?? recording.filename ?? undefined, openFolder: handle.openFolder };
      if (recording.error) {
        notify({ ...saved, tone: "error", title: "Recording stopped early", detail: `${recording.error}. The part recorded so far was saved.` });
      } else {
        notify({
          ...saved,
          tone: "success",
          title: "Video saved",
          detail: recording.dropped_frames
            ? `${recording.dropped_frames} camera frames were not recorded because the computer was too busy; a lower output resolution helps`
            : undefined
        });
      }
    } finally {
      cameraRecordingSaveInProgress.current = false;
    }
  }

  function updateZStackMin(value: number) {
    setZStackMin(value);
    publishCaptureSettings({ z_stack_min: value });
  }

  function updateZStackMax(value: number) {
    setZStackMax(value);
    publishCaptureSettings({ z_stack_max: value });
  }

  function updateZStackCaptureMode(nextMode: ZStackCaptureMode) {
    setZStackCaptureMode(nextMode);
    publishCaptureSettings({ z_stack_capture_mode: nextMode });
  }

  function updateZStackSpacingMode(nextMode: ZStackSpacingMode) {
    setZStackSpacingMode(nextMode);
    publishCaptureSettings({ z_stack_spacing_mode: nextMode });
  }

  function updateZStackStepMm(value: number) {
    setZStackStepMm(value);
    publishCaptureSettings({ z_stack_step_mm: value });
  }

  function updateZStackImageCount(value: number) {
    setZStackImageCount(value);
    publishCaptureSettings({ z_stack_image_count: value });
  }

  function downloadBlob(fileName: string, frame: Blob) {
    const objectUrl = URL.createObjectURL(frame);
    const link = document.createElement("a");
    link.href = objectUrl;
    link.download = fileName;
    link.style.display = "none";
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 5000);
  }

  async function captureCameraFrame() {
    const suggestedName = cameraCaptureFileName(state.axes.Z.position_mm);
    const pickerWindow = window as SaveFilePickerWindow;
    setCaptureBusy(true);
    try {
      if (pickerWindow.showSaveFilePicker) {
        const handle = await pickerWindow.showSaveFilePicker({
          suggestedName,
          types: [
            {
              description: "PNG image",
              accept: {
                "image/png": [".png"]
              }
            }
          ]
        });
        notify({ topic: "snapshot", tone: "info", title: "Taking snapshot…" });
        const frame = await api.cameraPngFrame();
        await writeBlobToFile(handle, frame);
        notify({ topic: "snapshot", tone: "success", title: "Snapshot saved", path: handle.path ?? suggestedName, openFolder: handle.openFolder });
      } else {
        const frame = await api.cameraPngFrame();
        downloadBlob(suggestedName, frame);
        notify({ topic: "snapshot", tone: "success", title: "Snapshot saved", path: suggestedName });
      }
    } catch (error) {
      if (isCanceled(error)) {
        return;
      }
      notify({ topic: "snapshot", tone: "error", title: "Snapshot not saved", detail: errorText(error) });
    } finally {
      setCaptureBusy(false);
    }
  }

  function zMoveTimeoutMs(target: number): number {
    const zState = stateRef.current.axes.Z;
    const feedrate = Math.max(1, zState.feedrate_mm_per_min || 1);
    const travelTimeMs = Math.abs(target - zState.position_mm) / feedrate * 60_000;
    return Math.max(15_000, travelTimeMs + 10_000);
  }

  async function waitForZPosition(target: number, timeoutMs: number) {
    const startedAt = performance.now();
    while (performance.now() - startedAt < timeoutMs) {
      if (zStackCancelRequested.current) throw new Error("Z Stack canceled");
      const zState = stateRef.current.axes.Z;
      const atTarget = Math.abs(zState.position_mm - target) <= Z_POSITION_TOLERANCE_MM;
      if (atTarget && !zState.busy) return;
      await sleep(120);
    }
    throw new Error(`Z did not reach ${formatMm(target)} mm before timeout`);
  }

  function hasZReachedOrPassed(target: number, direction: -1 | 1): boolean {
    const position = stateRef.current.axes.Z.position_mm;
    return direction < 0
      ? position <= target + Z_POSITION_TOLERANCE_MM
      : position >= target - Z_POSITION_TOLERANCE_MM;
  }

  async function waitForZMotionActive(startPosition: number, timeoutMs: number) {
    const startedAt = performance.now();
    while (performance.now() - startedAt < timeoutMs) {
      if (zStackCancelRequested.current) throw new Error("Z Stack canceled");
      const zState = stateRef.current.axes.Z;
      const moved = Math.abs(zState.position_mm - startPosition) > Z_POSITION_TOLERANCE_MM;
      if (moved || (zState.busy && zState.last_event === "move_absolute")) return;
      await sleep(30);
    }
    throw new Error("Z continuous move did not start before timeout");
  }

  async function waitForZCrossing(target: number, direction: -1 | 1, timeoutMs: number) {
    const startedAt = performance.now();
    while (performance.now() - startedAt < timeoutMs) {
      if (zStackCancelRequested.current) throw new Error("Z Stack canceled");
      const zState = stateRef.current.axes.Z;
      if (hasZReachedOrPassed(target, direction)) return;
      if (!zState.busy) throw new Error(`Z stopped before crossing ${formatMm(target)} mm`);
      await sleep(30);
    }
    throw new Error(`Z did not cross ${formatMm(target)} mm before timeout`);
  }

  async function moveZAndWait(target: number) {
    const roundedTarget = await sendZMoveTo(target);
    await waitForZPosition(roundedTarget, zMoveTimeoutMs(roundedTarget));
  }

  function stopZStackCapture() {
    zStackCancelRequested.current = true;
    setCaptureStatus("Stopping Z Stack...");
    sendMotionAction(() => api.stop("Z"));
  }

  function notifyZStackSaved(directory: DirectoryHandle, count: number) {
    notify({ topic: "z-stack", tone: "success", title: "Z-stack saved", detail: `${count} images`, path: directory.path, openFolder: directory.openFolder });
  }

  async function captureZStack() {
    const validation = validateZStackSettings(
      zStackMin,
      zStackMax,
      zStackSpacingMode,
      zStackStepMm,
      zStackImageCount,
      stateRef.current.axes.Z.max_travel_mm
    );
    if (validation) {
      setCaptureStatus(validation);
      return;
    }

    const pickerWindow = window as SaveFilePickerWindow;
    if (!pickerWindow.showDirectoryPicker) {
      setCaptureStatus("Folder picker is not available in this browser");
      return;
    }

    const positions = buildZStackPositions(zStackMin, zStackMax, zStackSpacingMode, zStackStepMm, zStackImageCount);
    zStackCancelRequested.current = false;
    setCaptureBusy(true);
    setZStackBusy(true);
    setBusy(true);
    setZStackProgress(null);
    setCaptureStatus("Select save folder");

    let continuousMoveStarted = false;
    let restoreZFeedrate: number | null = null;
    let directory: DirectoryHandle | null = null;
    let savedImages = 0;
    try {
      directory = await pickerWindow.showDirectoryPicker({ mode: "readwrite" });
      const startZ = positions[0];
      const endZ = positions[positions.length - 1];
      notify({
        topic: "z-stack",
        tone: "info",
        title: "Z-stack started",
        detail: `${positions.length} images, Z ${formatMm(startZ)} → ${formatMm(endZ)} mm`,
        path: directory.path
      });

      if (zStackCaptureMode === "stop") {
        setCaptureStatus(`Moving to Z max ${formatMm(startZ)} mm`);
        await moveZAndWait(startZ);

        for (let index = 0; index < positions.length; index++) {
          if (zStackCancelRequested.current) throw new Error("Z Stack canceled");
          const zPosition = positions[index];
          const progress = { current: index + 1, total: positions.length };
          setZStackProgress(progress);
          setCaptureStatus(`Moving Z ${formatMm(zPosition)} mm (${progress.current}/${progress.total})`);
          await moveZAndWait(zPosition);
          await sleep(150);

          setCaptureStatus(`Capturing ${progress.current}/${progress.total} at Z ${formatMm(zPosition)} mm`);
          const frame = await api.cameraPngFrame();
          await writeBlobToDirectory(directory, zStackFileName(index, zPosition), frame);
          savedImages++;
        }

        setCaptureStatus(`Z Stack saved ${positions.length} images`);
        notifyZStackSaved(directory, savedImages);
        return;
      }

      const direction: -1 | 1 = endZ < startZ ? -1 : 1;
      setCaptureStatus(`Moving to Z max ${formatMm(startZ)} mm`);
      await moveZAndWait(startZ);

      const firstProgress = { current: 1, total: positions.length };
      setZStackProgress(firstProgress);
      setCaptureStatus(`Capturing ${firstProgress.current}/${firstProgress.total} at Z ${formatMm(startZ)} mm`);
      const firstCaptureStartedAt = performance.now();
      const firstFrame = await api.cameraPngFrame();
      await writeBlobToDirectory(directory, zStackFileName(0, startZ), firstFrame);
      savedImages++;
      const measuredCaptureMs = performance.now() - firstCaptureStartedAt;
      const captureIntervalMs = continuousCaptureIntervalMs(measuredCaptureMs);
      const autoZFeedrate = continuousZFeedrateMmPerMin(positions, captureIntervalMs);
      restoreZFeedrate = stateRef.current.axes.Z.feedrate_mm_per_min;

      setCaptureStatus(`Setting Z speed ${formatFeedrate(autoZFeedrate)} mm/min for ${Math.round(captureIntervalMs)} ms capture interval`);
      await setZFeedrate(autoZFeedrate);
      appendLog(
        `[PC] z-stack continuous auto speed: ${formatFeedrate(autoZFeedrate)} mm/min, interval=${Math.round(captureIntervalMs)} ms, restore=${formatFeedrate(restoreZFeedrate)} mm/min`,
        "pc"
      );

      setCaptureStatus(`Moving Z continuously to ${formatMm(endZ)} mm`);
      await sendZMoveTo(endZ);
      continuousMoveStarted = true;
      await waitForZMotionActive(startZ, 2_500);

      for (let index = 1; index < positions.length; index++) {
        if (zStackCancelRequested.current) throw new Error("Z Stack canceled");
        const zPosition = positions[index];
        const progress = { current: index + 1, total: positions.length };
        setZStackProgress(progress);
        setCaptureStatus(`Waiting Z ${formatMm(zPosition)} mm (${progress.current}/${progress.total})`);
        await waitForZCrossing(zPosition, direction, zMoveTimeoutMs(endZ));

        const zState = stateRef.current.axes.Z;
        const actualZ = zState.position_mm;
        const finalCapture = index === positions.length - 1;
        if (!finalCapture && !zState.busy && Math.abs(actualZ - zPosition) > Z_POSITION_TOLERANCE_MM) {
          throw new Error(`Z reached ${formatMm(actualZ)} mm before capture point ${formatMm(zPosition)} mm; lower Z speed or use Stop + capture`);
        }
        setCaptureStatus(`Capturing ${progress.current}/${progress.total} while moving at Z ${formatMm(actualZ)} mm`);
        const frame = await api.cameraPngFrame();
        await writeBlobToDirectory(directory, zStackFileName(index, zPosition), frame);
        savedImages++;
      }

      await waitForZPosition(endZ, zMoveTimeoutMs(endZ));

      setCaptureStatus(`Z Stack saved ${positions.length} images`);
      notifyZStackSaved(directory, savedImages);
    } catch (error) {
      if (isCanceled(error)) {
        setCaptureStatus("Save canceled");
        if (continuousMoveStarted && stateRef.current.axes.Z.busy) {
          await sendMotionAction(() => api.stop("Z"));
        }
        return;
      }
      const message = error instanceof Error ? error.message : String(error);
      setCaptureStatus(message);
      const stopped = message === "Z Stack canceled";
      notify({
        topic: "z-stack",
        tone: stopped ? "info" : "error",
        title: stopped ? "Z-stack stopped" : "Z-stack failed",
        detail: `${stopped ? "" : `${message}. `}${savedImages} of ${positions.length} images saved.`,
        path: savedImages ? directory?.path : undefined,
        openFolder: savedImages ? directory?.openFolder : undefined
      });
      if (continuousMoveStarted && !zStackCancelRequested.current && stateRef.current.axes.Z.busy) {
        await sendMotionAction(() => api.stop("Z"));
      }
    } finally {
      if (restoreZFeedrate !== null) {
        try {
          await setZFeedrate(restoreZFeedrate);
          appendLog(`[PC] z speed restored: ${formatFeedrate(restoreZFeedrate)} mm/min`, "pc");
        } catch (error) {
          reportError(error, "Z speed was not restored");
        }
      }
      zStackCancelRequested.current = false;
      setZStackProgress(null);
      setZStackBusy(false);
      setCaptureBusy(false);
      setBusy(false);
    }
  }

  async function refreshPorts() {
    const result = await api.ports();
    setPorts(result.ports);
    if (!selectedPort && result.ports.length) setSelectedPort(result.ports[0].device);
  }

  useEffect(() => {
    stateRef.current = state;
  }, [state]);

  useEffect(() => {
    api.state().then((next) => {
      applySystemState(next);
    }).catch((error) => reportError(error));
    api.manualMotionPreset().then(applyManualMotionPreset).catch((error) => reportError(error));
    api.savedPosition().then(setSavedPosition).catch((error) => reportError(error));
    api.captureSettings().then(applyCaptureSettings).catch((error) => reportError(error));
    api.cameraRecordingStatus().then(setCameraRecording).catch((error) => reportError(error));
    refreshPorts().catch((error) => reportError(error));
  }, []);

  useEffect(() => {
    if (!backendReady || closing) return;
    let source: EventSource;
    let reconnecting = false;
    let lastMessageAt = Date.now();

    const handleOpen = () => {
      if (reconnecting) appendLog("[PC] event stream reconnected", "pc");
      reconnecting = false;
    };

    const handleMessage = (message: MessageEvent<string>) => {
      lastMessageAt = Date.now();
      const event = JSON.parse(message.data) as FirmwareEvent;
      if (event.type === "ping") return;
      if (event.type === 'saved_position') {
        setSavedPosition({ position: event.position ?? null, error: event.error ?? null });
        return;
      }
      if (event.type === "serial_monitor_clear") {
        setLogs([]);
        return;
      }
      if (event.type === "state" && event.state) {
        applySystemState(event.state);
        return;
      }
      if (event.type === "manual_motion_preset" && event.preset) {
        applyManualMotionPreset(event.preset);
        return;
      }
      if (event.type === "capture_settings" && event.settings) {
        applyCaptureSettings(event.settings as CaptureSettings);
        return;
      }
      if (event.state) {
        applySystemState(event.state);
      } else if (event.type === "connection") {
        patchSystemState((current) => ({
          ...current,
          connected: Boolean(event.connected),
          port: event.port ?? null,
          axes: event.connected
            ? current.axes
            : Object.fromEntries(AXES.map((axis) => [axis, { ...current.axes[axis], busy: false, moving: false }])) as Record<AxisName, SystemState["axes"][AxisName]>
        }));
      } else if (event.type === "serial_error") {
        patchSystemState((current) => ({
          ...current,
          connected: false,
          port: null,
          axes: Object.fromEntries(AXES.map((axis) => [axis, { ...current.axes[axis], busy: false, moving: false }])) as Record<AxisName, SystemState["axes"][AxisName]>
        }));
      }
      if (event.type === "camera_status") {
        if (!event.state) {
          patchSystemState((current) => ({ ...current, camera_running: Boolean(event.running) }));
        }
        setStreamKey((key) => key + 1);
      }
      if (event.type === "camera_recording" && event.recording) {
        setCameraRecording(event.recording);
        if (!event.recording.running) void saveFinishedCameraRecording(event.recording).catch(reportVideoError);
        return;
      }
      if (event.type === "camera_status") return;
      if (!event.state) updateFromFirmware(event);
      appendLog(formatEvent(event), eventTone(event));
      if (eventTone(event) === "error") {
        notify({ topic: "error", tone: "error", title: event.type === "serial_error" ? "Stage connection lost" : "Stage error", detail: event.message ?? event.raw });
      }
    };
    const handleError = () => {
      if (!reconnecting) appendLog("[PC] event stream reconnecting", "warn");
      reconnecting = true;
    };

    function connect() {
      source = new EventSource(eventsUrl());
      source.onopen = handleOpen;
      source.onmessage = handleMessage;
      source.onerror = handleError;
    }

    connect();
    // A proxy can keep a dead stream open without an error; replace it on silence.
    const watchdog = window.setInterval(() => {
      if (Date.now() - lastMessageAt < EVENT_STREAM_STALL_MS) return;
      source.close();
      if (!reconnecting) appendLog("[PC] event stream stalled, reconnecting", "warn");
      reconnecting = true;
      lastMessageAt = Date.now();
      connect();
    }, 2000);
    return () => {
      window.clearInterval(watchdog);
      source.close();
    };
  }, [backendReady, closing]);

  // The camera reports its sensor size once it has started.
  useEffect(() => {
    api.cameraStatus().then((status) => setCameraResolutions(status.resolutions))
      .catch((error) => reportError(error));
  }, [state.camera_running]);

  useEffect(() => {
    if (!cameraRecording.running) return;
    const interval = window.setInterval(() => {
      api.cameraRecordingStatus().then(setCameraRecording).catch(() => undefined);
    }, 1000);
    return () => window.clearInterval(interval);
  }, [cameraRecording.running]);

  function updateAxisConfig(axis: AxisName, patch: Partial<AxisConfig>) {
    setAxisConfig((current) => ({
      ...current,
      [axis]: {
        ...current[axis],
        ...patch
      }
    }));
  }

  function openAxisSetup(axis: AxisName) {
    const deviceConfig = configFromState(stateRef.current);
    setAxisConfig((current) => ({ ...current, [axis]: deviceConfig[axis] }));
    setupAxisRef.current = axis;
    setSetupAxis(axis);
  }

  function closeAxisSetup(keepDraft = false) {
    const axis = setupAxisRef.current;
    setupAxisRef.current = null;
    setSetupAxis(null);
    if (!keepDraft && axis) {
      const deviceConfig = configFromState(stateRef.current);
      setAxisConfig((current) => ({ ...current, [axis]: deviceConfig[axis] }));
    }
  }

  async function saveAxisConfig(axis: AxisName) {
    const config = axisConfig[axis];
    const previous = configFromState(stateRef.current)[axis];
    if (config.feedrate !== previous.feedrate) await api.speed(axis, config.feedrate);
    if (config.microsteps !== previous.microsteps) await api.micro(axis, config.microsteps);
    if (config.motorSteps !== previous.motorSteps) await api.motor(axis, config.motorSteps);
    if (config.leadMm !== previous.leadMm) await api.lead(axis, config.leadMm);
    if (config.limitMm !== previous.limitMm) await api.limit(axis, config.limitMm);
  }

  function jog(axis: AxisName, direction: number) {
    if (interfaceMode !== "manual") return;
    sendMotionAction(() => api.move({ [axis]: direction * Math.abs(jogMm) }));
  }

  function wheelZoomZ(event: ReactWheelEvent<HTMLDivElement>) {
    if (interfaceMode !== "manual" || !connected || busy || captureBusy || !stateRef.current.axes.Z.homed || event.deltaY === 0) return;
    event.preventDefault();
    wheelJogDelta.current += event.deltaY;
    if (Math.abs(wheelJogDelta.current) < WHEEL_JOG_THRESHOLD) return;

    const now = performance.now();
    if (now - wheelJogLastAt.current < WHEEL_JOG_THROTTLE_MS) return;
    wheelJogLastAt.current = now;
    const direction = wheelJogDelta.current < 0 ? 1 : -1;
    wheelJogDelta.current = 0;
    jog("Z", direction);
  }

  function updateMoveToAxis(axis: AxisName, value: number) {
    setMoveToDirty((current) => ({ ...current, [axis]: true }));
    setMoveToEdits((current) => ({ ...current, [axis]: value }));
  }

  function clearJogHoldTimer() {
    if (jogHoldTimer.current !== null) {
      window.clearTimeout(jogHoldTimer.current);
      jogHoldTimer.current = null;
    }
  }

  function clearKeyboardJogHoldTimer() {
    if (keyboardJogHoldTimer.current !== null) {
      window.clearTimeout(keyboardJogHoldTimer.current);
      keyboardJogHoldTimer.current = null;
    }
  }

  function clearRepeatHoldInterval() {
    if (repeatHoldInterval.current !== null) {
      window.clearInterval(repeatHoldInterval.current);
      repeatHoldInterval.current = null;
    }
  }

  function startContinuousJog(axis: AxisName, direction: -1 | 1) {
    if (interfaceMode !== "manual") return;
    sendMotionAction(() => api.jog(axis, direction));
  }

  function stopContinuousJog(axis: AxisName) {
    sendMotionAction(() => api.jog(axis, 0));
  }

  function startRepeatedPresetJog(axis: AxisName, direction: -1 | 1) {
    if (interfaceMode !== "manual") return;
    clearRepeatHoldInterval();
    jog(axis, direction);
    repeatHoldInterval.current = window.setInterval(() => {
      jog(axis, direction);
    }, REPEAT_HOLD_INTERVAL_MS);
  }


  function updateJogMm(nextMm: number) {
    setJogMm(nextMm);
    publishManualMotionPreset({ jog_mm: nextMm });
  }


  function updateContinuousJogEnabled(enabled: boolean) {
    setContinuousJogEnabled(enabled);
    publishManualMotionPreset({ continuous_jog_enabled: enabled });
    if (enabled) return;

    if (activePointerJog.current?.continuous) {
      stopContinuousJog(activePointerJog.current.axis);
    }
    if (activeKeyboardJog.current?.continuous) {
      stopContinuousJog(activeKeyboardJog.current.axis);
    }
    activePointerJog.current = null;
    activeKeyboardJog.current = null;
    clearJogHoldTimer();
    clearKeyboardJogHoldTimer();
    clearRepeatHoldInterval();
  }

  function startJogHold(axis: AxisName, direction: -1 | 1) {
    if (interfaceMode !== "manual" || !connected || busy || !stateRef.current.axes[axis].homed) return;
    clearJogHoldTimer();
    activePointerJog.current = { axis, direction, continuous: false, repeating: false };
    if (!continuousJogEnabled) {
      activePointerJog.current.repeating = true;
      startRepeatedPresetJog(axis, direction);
      return;
    }

    jogHoldTimer.current = window.setTimeout(() => {
      const active = activePointerJog.current;
      if (!active || active.axis !== axis || active.direction !== direction) return;
      active.continuous = true;
      startContinuousJog(axis, direction);
    }, JOG_HOLD_DELAY_MS);
  }

  function finishJogHold(runClickMove: boolean) {
    const active = activePointerJog.current;
    clearJogHoldTimer();
    clearRepeatHoldInterval();
    activePointerJog.current = null;
    if (!active) return;

    if (active.continuous) {
      stopContinuousJog(active.axis);
      return;
    }

    if (active.repeating) return;

    if (runClickMove) {
      jog(active.axis, active.direction);
    }
  }

  function jogHoldProps(axis: AxisName, direction: number) {
    const jogDirection = direction > 0 ? 1 : -1;
    return {
      onPointerDown: (event: ReactPointerEvent<HTMLButtonElement>) => {
        event.currentTarget.setPointerCapture(event.pointerId);
        startJogHold(axis, jogDirection);
      },
      onPointerCancel: () => finishJogHold(false),
      onPointerLeave: () => finishJogHold(false),
      onPointerUp: () => finishJogHold(true)
    };
  }

  function sendMoveTo() {
    if (interfaceMode !== "manual" || !AXES.every((axis) => stateRef.current.axes[axis].homed)) return;
    runAction(async () => {
      await api.moveto({ X: roundMm(moveTo.X), Y: roundMm(moveTo.Y), Z: roundMm(moveTo.Z) });
      setMoveToDirty({ ...emptyMoveToDirty });
    });
  }

  async function clearSerialMonitor() {
    try {
      await api.clearSerialMonitor();
    } catch (error) {
      reportError(error);
    }
  }

  function sendCustom() {
    const command = customCommand.trim();
    if (!command) return;
    runAction(async () => {
      await api.send(command);
      setCustomCommand("");
    });
  }

  useEffect(() => {
    function isTypingTarget(target: EventTarget | null) {
      if (!(target instanceof HTMLElement)) return false;
      const tagName = target.tagName.toLowerCase();
      return tagName === "input" || tagName === "select" || tagName === "textarea" || target.isContentEditable;
    }

    function keyboardJog(key: string): ActiveJog | null {
      const normalized = key.toLowerCase();
      if (key === "ArrowLeft" || normalized === "a") return { axis: "X", direction: -1, continuous: false, repeating: false };
      if (key === "ArrowRight" || normalized === "d") return { axis: "X", direction: 1, continuous: false, repeating: false };
      if (key === "ArrowUp" || normalized === "w") return { axis: "Y", direction: -1, continuous: false, repeating: false };
      if (key === "ArrowDown" || normalized === "s") return { axis: "Y", direction: 1, continuous: false, repeating: false };
      return null;
    }

    function handleKeyDown(event: KeyboardEvent) {
      const action = keyboardJog(event.key);
      if (!action || isTypingTarget(event.target)) return;
      event.preventDefault();
      if (interfaceMode !== "manual" || !connected || busy || activeKeyboardJog.current || !stateRef.current.axes[action.axis].homed) return;

      const activeKey = event.key.toLowerCase();
      activeKeyboardJog.current = { ...action, key: activeKey };
      if (continuousJogEnabled) {
        clearKeyboardJogHoldTimer();
        keyboardJogHoldTimer.current = window.setTimeout(() => {
          const active = activeKeyboardJog.current;
          if (!active || active.key !== activeKey || active.axis !== action.axis || active.direction !== action.direction) return;
          active.continuous = true;
          startContinuousJog(action.axis, action.direction);
        }, JOG_HOLD_DELAY_MS);
      } else {
        activeKeyboardJog.current.repeating = true;
        startRepeatedPresetJog(action.axis, action.direction);
      }
    }

    function handleKeyUp(event: KeyboardEvent) {
      if (!keyboardJog(event.key)) return;
      event.preventDefault();
      if (activeKeyboardJog.current?.key === event.key.toLowerCase()) {
        const active = activeKeyboardJog.current;
        clearKeyboardJogHoldTimer();
        clearRepeatHoldInterval();
        if (activeKeyboardJog.current.continuous) {
          stopContinuousJog(activeKeyboardJog.current.axis);
        } else if (!active.repeating) {
          jog(active.axis, active.direction);
        }
        activeKeyboardJog.current = null;
      }
    }

    function handleBlur() {
      clearKeyboardJogHoldTimer();
      clearRepeatHoldInterval();
      if (activeKeyboardJog.current?.continuous) {
        stopContinuousJog(activeKeyboardJog.current.axis);
      }
      activeKeyboardJog.current = null;
      finishJogHold(false);
    }

    window.addEventListener("keydown", handleKeyDown);
    window.addEventListener("keyup", handleKeyUp);
    window.addEventListener("blur", handleBlur);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      window.removeEventListener("keyup", handleKeyUp);
      window.removeEventListener("blur", handleBlur);
      clearKeyboardJogHoldTimer();
      clearRepeatHoldInterval();
      if (activeKeyboardJog.current?.continuous) {
        stopContinuousJog(activeKeyboardJog.current.axis);
      }
      activeKeyboardJog.current = null;
      finishJogHold(false);
    };
  }, [busy, connected, continuousJogEnabled, interfaceMode, jogMode, jogMm, jogSteps]);


  useEffect(() => {
    function handleEscape(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      setAboutOpen(false);
      setCommandHelpOpen(false);
      if (stateRef.current.connected) {
        stopAll();
      }
    }
    window.addEventListener("keydown", handleEscape);
    return () => window.removeEventListener("keydown", handleEscape);
  }, []);

  async function copyAboutInfo() {
    const text = [
      `${APP_INFO.name} - ${APP_INFO.tagline}`,
      `Version: ${APP_INFO.version}`,
      `Maintainer: ${APP_INFO.maintainer}`,
      `Website: https://${APP_INFO.website}`,
      `${APP_INFO.rights} - ${APP_INFO.lab}`
    ].join("\n");
    try {
      await navigator.clipboard.writeText(text);
      setAboutCopied(true);
      window.setTimeout(() => setAboutCopied(false), 1500);
    } catch (error) {
      reportError(error, "Copy failed");
    }
  }

  const recordingSeconds = Math.floor(cameraRecording.elapsed_sec);
  const recordingClock = `${String(Math.floor(recordingSeconds / 60)).padStart(2, "0")}:${String(recordingSeconds % 60).padStart(2, "0")}`;
  const customJog = !JOG_MM_PRESETS.includes(jogMm);

  function renderCamera(owner: Page, header?: ReactNode) {
    // Release the long-lived MJPEG connection in background tabs. Multiple
    // open tabs otherwise compete with commands for HTTP slots.
    const visible = page === owner && documentVisible;
    return (
      <section className="card camera-card" aria-label="Camera">
        {header}
        <div className="camera-frame" onWheel={owner === "manual" ? wheelZoomZ : undefined}>
          {visible && state.camera_running
            ? <img src={`${cameraStreamUrl()}?v=${streamKey}`} alt="Live camera stream" />
            : <div className="camera-placeholder">
                <Camera size={28} />
                <span>{state.camera_running ? "Camera paused" : "Camera stopped"}</span>
                {!state.camera_running && (
                  <Button type="button" variant="outline" disabled={cameraBusy} onClick={toggleCamera}>Start camera</Button>
                )}
              </div>}
        </div>
      </section>
    );
  }

  const outputResolution = cameraResolutions.find((item) => item.value === outputWidth) ?? cameraResolutions[0];
  function renderResolutionSelect() {
    return (
      <SelectField
        label="Resolution of saved images and videos"
        className="mr-auto"
        value={String(outputResolution?.value ?? 0)}
        disabled={captureBusy || cameraRecording.running || cameraRecordingBusy}
        onValueChange={(next) => updateOutputWidth(Number(next))}
        options={cameraResolutions.length === 0
          ? [{ value: "0", label: "—" }]
          : cameraResolutions.map((item) => ({ value: String(item.value), label: `${item.width} × ${item.height}` }))}
      />
    );
  }

  function renderCameraHeader() {
    return (
      <div className="card-toolbar camera-toolbar">
        <strong>Live camera</strong>
        {renderResolutionSelect()}
        <Button type="button" variant="outline" disabled={!state.camera_running || captureBusy} onClick={captureCameraFrame}>
          <Camera size={15} /> Snapshot
        </Button>
        <Button
          type="button"
          variant="outline"
          className={cameraRecording.running ? "recording" : ""}
          disabled={cameraRecordingBusy || (!state.camera_running && !cameraRecording.running)}
          onClick={toggleCameraRecording}
        >
          <span className={`rec-dot ${cameraRecording.running ? "on" : ""}`} aria-hidden="true" />
          {cameraRecording.running ? `Stop · ${recordingClock}` : "Record"}
        </Button>
        <Button type="button" variant="outline" disabled={cameraBusy} onClick={toggleCamera}>
          {state.camera_running ? "Stop camera" : "Start camera"}
        </Button>
      </div>
    );
  }

  function renderCommandRow() {
    return (
      <div className="command-row">
        <label className="grow">
          <span className="sr-only">Firmware command</span>
          <Input
            className="code"
            value={customCommand}
            onChange={(event) => setCustomCommand(event.target.value)}
            onKeyDown={(event) => event.key === "Enter" && sendCustom()}
            placeholder="Send a command to STM32, e.g. HOME Z"
          />
        </label>
        <Button type="button" variant="default" disabled={!connected || busy || !customCommand.trim()} onClick={sendCustom}>
          <Send size={15} /> Send
        </Button>
        <Button type="button" variant="outline" onClick={() => setCommandHelpOpen(true)}>
          <HelpCircle size={15} /> Command reference
        </Button>
      </div>
    );
  }

  function renderPositionTiles(allowHome: boolean) {
    return (
        <div className="tile-grid three">
          {AXES.map((axis) => {
            const item = state.axes[axis];
            return (
              <div key={axis} className={`card tile axis-tile ${item.moving ? "busy" : ""} ${!connected || !item.homed ? "stale" : ""}`}>
                <div className="axis-tile-head">
                  {allowHome ? <Button
                    type="button"
                    variant="ghost" size="icon-sm"
                    aria-label={`Home ${axis}`}
                    title={`Home ${axis}`}
                    disabled={!connected || busy}
                    onClick={() => runAction(() => api.home(axis))}
                  >
                    <Home size={16} />
                  </Button> : <span className="axis-position-icon" aria-hidden="true"><Home size={16} /></span>}
                  <span>{axis} axis</span>
                </div>
                <strong>{formatMm(item.position_mm)}</strong>
                <small>mm · {!connected ? "offline" : item.moving ? "moving" : !item.homed ? "not homed" : item.last_event}</small>
              </div>
            );
          })}
        </div>
    );
  }

  const manualPage = (
    <div className="manual-layout">
      <div className="camera-column">
        {renderCamera("manual", renderCameraHeader())}
        <section className="card log-card" aria-label="Serial monitor">
          <div className="card-toolbar bordered">
            <strong>Serial Monitor</strong>
            <span className="toolbar-meta mr-auto">{connected ? `${state.port} · ${state.baudrate}` : "Disconnected"}</span>
            <Button type="button" variant="outline" size="sm" onClick={clearSerialMonitor}>Clear</Button>
          </div>
          <SerialLog logs={logs} />
        </section>
      </div>

      <div className="control-column">
        <SectionHeading action={<>
          <Button type="button" variant="outline" disabled={!connected || busy} onClick={() => runAction(() => api.home("ALL"))}>
            <Home size={15} /> Home All
          </Button>
          <Button type="button" variant="outline" className="stop-all" disabled={!connected} onClick={stopAll}>
            <Square size={13} fill="currentColor" /> Stop all <Kbd>Esc</Kbd>
          </Button>
        </>}>Position</SectionHeading>
        {renderPositionTiles(true)}
        {connected && !allHomed && (
          <Notice>
            Home the stage before moving. After power-on every axis reads 0 and its jog, go-to and keyboard controls stay locked until it is homed.
          </Notice>
        )}

        <CollapsibleSection title="Jog" id="jog">
          <div className="card jog-card">
            <div className="jog-row">
              <span className="jog-label">Mode</span>
              <Segmented
                label="Jog mode"
                disabled={jogSettingsLocked}
                value={continuousJogEnabled ? "hold" : "step"}
                options={[{ value: "step", label: "Step" }, { value: "hold", label: "Hold to run" }]}
                onChange={(next) => updateContinuousJogEnabled(next === "hold")}
              />
            </div>
            <div className="jog-row">
              <span className="jog-label">Step (mm)</span>
              <Segmented
                label="Step distance (mm)"
                disabled={jogSettingsLocked}
                value={String(jogMm)}
                options={JOG_MM_PRESETS.map((value) => ({ value: String(value), label: String(value) }))}
                onChange={(next) => updateJogMm(Number(next))}
                itemClassName="chip-btn"
              />
            </div>
            <div className="jog-pads">
              <div className="xy-pad">
                <span />
                <Button type="button" variant="outline" className="pad-btn" disabled={!connected || busy || !homedAxes.Y} {...jogHoldProps("Y", -1)}><ArrowUp size={16} /> Y−</Button>
                <span />
                <Button type="button" variant="outline" className="pad-btn" disabled={!connected || busy || !homedAxes.X} {...jogHoldProps("X", -1)}><ArrowLeft size={16} /> X−</Button>
                <label className="jog-custom" title="Custom step distance">
                  <span className="sr-only">Custom step distance (mm)</span>
                  <UsNumberInput className={customJog ? "active" : ""} min={0.0001} step={0.001} value={jogMm} onValueChange={updateJogMm} disabled={jogSettingsLocked} />
                </label>
                <Button type="button" variant="outline" className="pad-btn" disabled={!connected || busy || !homedAxes.X} {...jogHoldProps("X", 1)}>X+ <ArrowRight size={16} /></Button>
                <span />
                <Button type="button" variant="outline" className="pad-btn" disabled={!connected || busy || !homedAxes.Y} {...jogHoldProps("Y", 1)}><ArrowDown size={16} /> Y+</Button>
                <span />
              </div>
              <div className="z-pad">
                <Button type="button" variant="outline" className="pad-btn" disabled={!connected || busy || !homedAxes.Z} {...jogHoldProps("Z", 1)}><ArrowUp size={16} /> Z+</Button>
                <Button type="button" variant="outline" className="pad-btn" disabled={!connected || busy || !homedAxes.Z} {...jogHoldProps("Z", -1)}><ArrowDown size={16} /> Z−</Button>
              </div>
            </div>
            <p className="muted-text center">
              {continuousJogEnabled ? "Click = one step · hold = run until released" : "Click = one step · hold = repeat steps"} · Keyboard: arrows / WASD = XY · wheel over camera = Z
            </p>
          </div>
        </CollapsibleSection>

        <CollapsibleSection title="More actions" id="more-actions" defaultOpen={false}>
          <div className="card group-card">
            <div className="setting-row flat">
              <span className="setting-icon" aria-hidden="true"><Crosshair size={18} /></span>
              <div className="setting-text"><span>Go to position</span><small>Absolute X, Y, Z in mm</small></div>
            </div>
            <div className="goto-row">
              {AXES.map((axis) => (
                <label key={axis} className="field small">
                  {axis}
                  <UsNumberInput decimals={MM_DISPLAY_DECIMALS} step={0.00001} value={moveTo[axis]} onValueChange={(value) => updateMoveToAxis(axis, value)} disabled={!connected || !allHomed} />
                </label>
              ))}
              <Button type="button" variant="default" disabled={!connected || busy || !allHomed} onClick={sendMoveTo}>Go</Button>
            </div>
          </div>
          <SettingRow
            icon={<Bookmark size={18} />}
            title="Saved position"
            description={savedPosition.position
              ? `${AXES.map((axis) => savedPosition.position!.axis_mm[axis].toFixed(4)).join(" · ")} mm · ${new Date(savedPosition.position.saved_at).toLocaleString()}`
              : "No saved position yet. Home All after power-on, then return here."}
            className="wrap"
          >
            <Button type="button" variant="outline" disabled={!state.position_bookmark_ready || busy}
              onClick={() => runAction(async () => {
                setSavedPosition(await api.saveCurrentPosition());
                notify({ topic: "position", tone: "success", title: "Position saved" });
              })}>Save current</Button>
            <Button type="button" variant="outline" disabled={!savedPosition.position || !state.position_bookmark_ready || busy}
              onClick={() => runAction(() => api.moveToSavedPosition())}>Return</Button>
          </SettingRow>
          {savedPosition.error && <p className="error-text" role="alert">{savedPosition.error}</p>}
        </CollapsibleSection>
      </div>

      <div className="control-column">
        <CollapsibleSection title="Z-stack capture" id="z-stack">
          <div className="card sub-settings">
            <div className="sub-row">
              <span>Motion</span>
              <SelectField label="Z-stack motion" value={zStackCaptureMode} disabled={zStackLocked} onValueChange={(next) => updateZStackCaptureMode(next as ZStackCaptureMode)}
                options={[{ value: "stop", label: "Stop, then capture" }, { value: "continuous", label: "Continuous" }]} />
            </div>
            <div className="sub-row">
              <span>Z range (mm)</span>
              <label className="inline-field">Min<UsNumberInput className="narrow" min={0} step={0.001} value={zStackMin} onValueChange={updateZStackMin} disabled={zStackLocked} /></label>
              <label className="inline-field">Max<UsNumberInput className="narrow" min={0} step={0.001} value={zStackMax} onValueChange={updateZStackMax} disabled={zStackLocked} /></label>
            </div>
            <div className="sub-row">
              <span>Spacing</span>
              <SelectField label="Z-stack spacing" value={zStackSpacingMode} disabled={zStackLocked} onValueChange={(next) => updateZStackSpacingMode(next as ZStackSpacingMode)}
                options={[{ value: "step", label: "Step (mm)" }, { value: "count", label: "Image count" }]} />
              {zStackSpacingMode === "step"
                ? <UsNumberInput aria-label="Z step in mm" className="narrow" min={0.001} step={0.001} value={zStackStepMm} onValueChange={updateZStackStepMm} disabled={zStackLocked} />
                : <UsNumberInput aria-label="Image count" className="narrow" integer min={2} value={zStackImageCount} onValueChange={updateZStackImageCount} disabled={zStackLocked} />}
              <span className="muted-text">{zStackValidation ? "--" : zStackPlannedCount} images</span>
            </div>
            <p className="muted-text">PNG images from Z max down to Z min. You choose the save folder when it starts.</p>
          </div>
          <div className="card setting-row wrap">
            <div className="setting-text grow">
              <span>{zStackProgress ? `Z-stack · ${zStackProgress.current} / ${zStackProgress.total} images` : zStackBlockedReason ?? "Ready to capture"}</span>
              {zStackProgress && <Progress className="my-1" value={(zStackProgress.current / Math.max(zStackProgress.total, 1)) * 100} />}
              <small>Current Z {formatMm(state.axes.Z.position_mm)} mm{captureStatus ? ` · ${captureStatus}` : ""}</small>
            </div>
            <div className="setting-control">
              {zStackBusy && <Button type="button" variant="outline" onClick={stopZStackCapture}><CircleStop size={15} /> Stop</Button>}
              <Button type="button" variant="default" disabled={zStackLocked || Boolean(zStackBlockedReason) || Boolean(zStackValidation)} onClick={captureZStack}>Start Z-stack</Button>
            </div>
          </div>
          {zStackValidation && <p className="error-text">{zStackValidation}</p>}
        </CollapsibleSection>

        <ScriptCapture
          state={state}
          homed={allHomed}
          locked={zStackLocked}
          blockedReason={captureBlockedReason}
          canceled={scriptCanceled}
          onRunningChange={(running) => { setCaptureBusy(running); setBusy(running); }}
          stopStage={stopAll}
          notify={notify}
        />
      </div>
    </div>
  );

  const settingsPage = (
    <div className="two-column">
      <div className="column">
        <SectionHeading>Connection</SectionHeading>
        <SettingRow
          icon={<Plug size={18} />}
          title={connected ? `Connected to STM32 on ${state.port}` : "Not connected"}
          description={connected ? `${state.baudrate} baud · USB CDC` : "Choose a COM port, then select Connect"}
          className="wrap"
        >
          <SelectField label="COM port" value={selectedPort} disabled={connected} onValueChange={setSelectedPort}
            options={ports.length === 0
              ? [{ value: "", label: "No COM port" }]
              : ports.map((port) => ({ value: port.device, label: `${port.device} · ${port.description}` }))} />
          <Button type="button" variant="outline" size="icon" aria-label="Rescan ports" title="Rescan ports" onClick={() => runAction(refreshPorts)}>
            <RefreshCw size={15} />
          </Button>
          {connected
            ? <Button type="button" variant="outline" disabled={busy} onClick={() => runAction(api.disconnect)}>Disconnect</Button>
            : <Button type="button" variant="default" disabled={!selectedPort || busy} onClick={() => runAction(() => api.connect(selectedPort))}>Connect</Button>}
        </SettingRow>

        <SectionHeading>Axis Configuration</SectionHeading>
        {AXES.map((axis) => {
          const item = state.axes[axis];
          const open = setupAxis === axis;
          const config = axisConfig[axis];
          return (
            <div key={axis} className="card expander">
              <button type="button" className="expander-head" aria-expanded={open} onClick={() => open ? closeAxisSetup() : openAxisSetup(axis)}>
                <span className="axis-badge">{axis}</span>
                <span className="setting-text">
                  <span>{axis} axis</span>
                  <small>{item.feedrate_mm_per_min} mm/min · {item.microsteps} microsteps · {item.motor_full_steps_per_rev} steps/rev · {item.lead_mm_per_rev} mm lead · {item.max_travel_mm} mm travel</small>
                </span>
                <ChevronDown size={16} className="chevron" />
              </button>
              {open && (
                <div className="expander-body">
                  <div className="field-row">
                    <label className="field small">Feedrate (mm/min)<UsNumberInput integer min={1} value={config.feedrate} onValueChange={(value) => updateAxisConfig(axis, { feedrate: value })} /></label>
                    <label className="field small">Microsteps
                      <SelectField value={String(config.microsteps)} onValueChange={(next) => updateAxisConfig(axis, { microsteps: Number(next) })}
                        options={MICROSTEPS.map((value) => ({ value: String(value), label: value }))} />
                    </label>
                    <label className="field small">Steps/rev<UsNumberInput integer min={1} value={config.motorSteps} onValueChange={(value) => updateAxisConfig(axis, { motorSteps: value })} /></label>
                    <label className="field small">Lead (mm/rev)<UsNumberInput min={0.001} step={0.001} value={config.leadMm} onValueChange={(value) => updateAxisConfig(axis, { leadMm: value })} /></label>
                    <label className="field small">Travel limit (mm)<UsNumberInput min={0} step={0.001} value={config.limitMm} onValueChange={(value) => updateAxisConfig(axis, { limitMm: value })} /></label>
                  </div>
                  <p className="muted-text">Changing microsteps, steps/rev or lead keeps the displayed coordinate but requires HOME before the next move.</p>
                  <div className="button-row">
                    <Button type="button" variant="outline" onClick={() => closeAxisSetup()}>Cancel</Button>
                    <Button type="button" variant="default" disabled={!connected || busy}
                      onClick={() => runAction(async () => { await saveAxisConfig(axis); closeAxisSetup(true); })}>
                      <Save size={15} /> Save
                    </Button>
                  </div>
                </div>
              )}
            </div>
          );
        })}

      </div>

      <div className="column">
        <SectionHeading action={
          <Button type="button" variant="outline" size="sm" onClick={clearSerialMonitor}><Trash2 size={14} /> Clear</Button>
        }>Command Line &amp; Serial Log</SectionHeading>
        <section className="card log-card tall" aria-label="Serial log">
          {renderCommandRow()}
          <SerialLog logs={logs} />
        </section>
      </div>
    </div>
  );

  return (
    <div className="app">
      <header className={`titlebar ${desktop ? "desktop-titlebar" : ""}`} data-tauri-drag-region>
        <Microscope className="app-mark" size={22} aria-hidden="true" />
        <span className="app-name" data-tauri-drag-region>{APP_INFO.name}</span>
        <nav className="titlebar-nav" aria-label="Navigation">
          {PAGES.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`nav-item ${page === item.id ? "selected" : ""}`}
              aria-current={page === item.id ? "page" : undefined}
              aria-label={item.label}
              title={item.label}
              onClick={() => setPage(item.id)}
            >
              {item.icon}
              <span>{item.label}</span>
            </button>
          ))}
          <button type="button" className="nav-item" aria-label="About" title="About" onClick={() => setAboutOpen(true)}>
            <Info size={16} />
            <span>About</span>
          </button>
        </nav>
        <div className="titlebar-spacer" data-tauri-drag-region />
        {desktop && !backendReady && <span className="backend-status">Connecting…</span>}
        <StatusMenu
          tone={connected ? "ok" : "off"}
          label={connected ? `Stage · ${state.port}` : "Stage · disconnected"}
          onOpenChange={(open) => {
            if (open && !connected) refreshPorts().catch((error) => reportError(error));
          }}
        >
          {(close) => (
            <>
              <div className="status-menu-head">
                <strong>STM32 stage</strong>
                <small>{connected ? `Connected on ${state.port} · ${state.baudrate} baud` : "Choose a COM port, then select Connect"}</small>
              </div>
              <div className="status-menu-row">
                <SelectField label="COM port" className="w-full" value={selectedPort} disabled={connected} onValueChange={setSelectedPort}
                  options={ports.length === 0
                    ? [{ value: "", label: "No COM port" }]
                    : ports.map((port) => ({ value: port.device, label: `${port.device} · ${port.description}` }))} />
                <Button type="button" variant="outline" size="icon" aria-label="Rescan ports" title="Rescan ports" disabled={connected} onClick={() => runAction(refreshPorts)}>
                  <RefreshCw size={15} />
                </Button>
              </div>
              {connected
                ? <Button type="button" variant="outline" disabled={busy} onClick={() => runAction(api.disconnect)}>Disconnect</Button>
                : <Button type="button" variant="default" disabled={!selectedPort || busy} onClick={() => runAction(() => api.connect(selectedPort))}>Connect</Button>}
              <Button type="button" variant="ghost" size="sm" className="self-start"
                onClick={() => { close(); setPage("settings"); }}>
                <Settings size={14} /> Stage settings
              </Button>
            </>
          )}
        </StatusMenu>
        <label
          className="chip chip-toggle"
          title={joystickBlockedReason
            ?? (joystickEnabled === null ? "State unknown: the firmware does not report it until set here" : "Physical joystick on the stage controller")}
        >
          <Gamepad2 size={14} aria-hidden="true" />
          {joystickEnabled === null ? "Joystick · ?" : `Joystick · ${joystickEnabled ? "on" : "off"}`}
          <Switch
            size="sm"
            label="Physical joystick"
            checked={joystickEnabled === true}
            disabled={Boolean(joystickBlockedReason)}
            onChange={(next) => runAction(async () => applySystemState(await api.joystick(next)))}
          />
        </label>
        <StatusChip tone={state.camera_running ? "ok" : "off"}>{state.camera_running ? "Camera · live" : "Camera · off"}</StatusChip>
        {cameraRecording.running && <StatusChip tone="rec">REC {recordingClock}</StatusChip>}
        <WindowControls />
      </header>

      <div className="app-body">
        <main className="page">
          <h1 className="sr-only">{PAGES.find((item) => item.id === page)?.label}</h1>
          <div className="page-scroll scroll">
            <div hidden={page !== "manual"} className="page-content fill">{manualPage}</div>
            <div hidden={page !== "settings"} className="page-content fill">{settingsPage}</div>
          </div>
        </main>
      </div>

      {commandHelpOpen && (
        <Dialog labelId="command-dialog-title" title="Command Reference" icon={<HelpCircle size={18} />} wide onClose={() => setCommandHelpOpen(false)}
          footer={<Button type="button" variant="default" onClick={() => setCommandHelpOpen(false)}>Close</Button>}>
          <div className="command-reference scroll" dangerouslySetInnerHTML={{ __html: commandReferenceHtml }} />
        </Dialog>
      )}

      <SnackbarStack snacks={snacks} onClose={dismiss} onOpenFailed={(error) => reportError(error, "The folder could not be opened")} />

      {aboutOpen && (
        <Dialog
          labelId="about-title"
          title={APP_INFO.name}
          icon={<Microscope size={28} />}
          onClose={() => setAboutOpen(false)}
          footer={<>
            <Button type="button" variant="outline" onClick={copyAboutInfo}><Copy size={14} /> {aboutCopied ? "Copied" : "Copy info"}</Button>
            <Button type="button" variant="default" onClick={() => setAboutOpen(false)}>Close</Button>
          </>}
        >
          <p className="muted-text">{APP_INFO.tagline}</p>
          <dl className="about-list">
            <dt>Version</dt><dd>{APP_INFO.version}</dd>
            <dt>Maintainer</dt><dd>{APP_INFO.maintainer}</dd>
            <dt>Website</dt><dd><button type="button" className="text-link" title="Open in the browser" onClick={() => void openWebsite()}>{APP_INFO.website}</button></dd>
          </dl>
          <p className="about-rights">{APP_INFO.rights} · {APP_INFO.lab}</p>
        </Dialog>
      )}
    </div>
  );
}
