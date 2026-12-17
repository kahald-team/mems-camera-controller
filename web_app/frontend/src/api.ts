import type { AxisName, CameraRecordingStatus, CameraResolution, CaptureSettings, ManualMotionPreset, SerialPortInfo, SystemState } from "./types";

import type { SavedPositionStatus } from './types';

import { isTauri } from "@tauri-apps/api/core";

export let API_BASE = import.meta.env.VITE_API_BASE ?? "";

let resolveReady: () => void;
const ready = isTauri() ? new Promise<void>(resolve => { resolveReady = resolve; }) : Promise.resolve();
export const waitForBackend = () => ready;
export function setApiBase(base: string) { API_BASE = base; resolveReady?.(); }

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  await waitForBackend();
  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {})
    },
    ...init
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || response.statusText);
  }
  return response.json() as Promise<T>;
}

async function requestBlob(path: string, accept: string): Promise<Blob> {
  await waitForBackend();
  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      Accept: accept
    }
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || response.statusText);
  }
  return response.blob();
}

export const api = {
  ports: () => request<{ ports: SerialPortInfo[] }>("/api/ports"),
  state: () => request<SystemState>("/api/state"),
  savedPosition: () => request<SavedPositionStatus>('/api/saved-position'),
  saveCurrentPosition: () => request<SavedPositionStatus>('/api/saved-position', { method: 'POST' }),
  moveToSavedPosition: () => request<{ command: string }>('/api/saved-position/move', { method: 'POST' }),
  joystick: (enabled: boolean) => request<SystemState>("/api/joystick", { method: "POST", body: JSON.stringify({ enabled }) }),
  manualMotionPreset: () => request<ManualMotionPreset>("/api/manual-motion/preset"),
  updateManualMotionPreset: (preset: Partial<ManualMotionPreset>) => request<ManualMotionPreset>("/api/manual-motion/preset", {
    method: "POST",
    body: JSON.stringify(preset)
  }),
  captureSettings: () => request<CaptureSettings>("/api/capture/settings"),
  updateCaptureSettings: (settings: Partial<CaptureSettings>) => request<CaptureSettings>("/api/capture/settings", {
    method: "POST",
    body: JSON.stringify(settings)
  }),
  clearSerialMonitor: () => request<{ status: string }>("/api/events/serial-monitor/clear", { method: "POST" }),
  connect: (port: string) => request<SystemState>("/api/serial/connect", {
    method: "POST",
    body: JSON.stringify({ port })
  }),
  disconnect: () => request<SystemState>("/api/serial/disconnect", { method: "POST" }),
  send: (command: string) => request<{ command: string }>("/api/commands/send", {
    method: "POST",
    body: JSON.stringify({ command })
  }),
  /** Starts one capture-script command; waitStep tells when its motion has finished. */
  startStep: (command: string) => request<{ command: string }>("/api/commands/step", {
    method: "POST",
    body: JSON.stringify({ command })
  }),
  waitStep: () => request<{ done: boolean; position: Record<AxisName, number> | null }>("/api/commands/step/wait", { method: "POST" }),
  help: () => request<{ command: string }>("/api/commands/help", { method: "POST" }),
  speed: (axes: string, feedrate_mm_per_min: number) => request<{ command: string }>("/api/commands/speed", {
    method: "POST",
    body: JSON.stringify({ axes, feedrate_mm_per_min })
  }),
  home: (axes: string) => request<{ command: string }>("/api/commands/home", {
    method: "POST",
    body: JSON.stringify({ axes })
  }),
  stop: (axes: string) => request<{ command: string }>("/api/commands/stop", {
    method: "POST",
    body: JSON.stringify({ axes })
  }),
  pos: (axes: string) => request<{ command: string }>("/api/commands/pos", {
    method: "POST",
    body: JSON.stringify({ axes })
  }),
  status: (axes: string) => request<{ command: string }>("/api/commands/status", {
    method: "POST",
    body: JSON.stringify({ axes })
  }),
  micro: (axes: string, microsteps: number) => request<{ command: string }>("/api/commands/micro", {
    method: "POST",
    body: JSON.stringify({ axes, microsteps })
  }),
  motor: (axes: string, full_steps: number) => request<{ command: string }>("/api/commands/motor", {
    method: "POST",
    body: JSON.stringify({ axes, full_steps })
  }),
  lead: (axes: string, lead_mm: number) => request<{ command: string }>("/api/commands/lead", {
    method: "POST",
    body: JSON.stringify({ axes, lead_mm })
  }),
  limit: (axes: string, max_travel_mm: number) => request<{ command: string }>("/api/commands/limit", {
    method: "POST",
    body: JSON.stringify({ axes, max_travel_mm })
  }),
  run: (axis_steps: Partial<Record<AxisName, number>>) => request<{ command: string }>("/api/commands/run", {
    method: "POST",
    body: JSON.stringify({ axis_steps })
  }),
  jog: (axes: string, direction: -1 | 0 | 1) => request<{ command: string }>("/api/commands/jog", {
    method: "POST",
    body: JSON.stringify({ axes, direction })
  }),
  move: (axis_mm: Partial<Record<AxisName, number>>) => request<{ command: string }>("/api/commands/move", {
    method: "POST",
    body: JSON.stringify({ axis_mm })
  }),
  moveto: (axis_mm: Partial<Record<AxisName, number>>) => request<{ command: string }>("/api/commands/moveto", {
    method: "POST",
    body: JSON.stringify({ axis_mm })
  }),
  cameraStart: () => request<{ running: boolean }>("/api/camera/start", { method: "POST" }),
  cameraStop: () => request<{ running: boolean }>("/api/camera/stop", { method: "POST" }),
  cameraStatus: () => request<{ resolutions: CameraResolution[] }>("/api/camera/status"),
  cameraPngFrame: () => requestBlob("/api/camera/frame.png", "image/png"),
  cameraRecordingStatus: () => request<CameraRecordingStatus>("/api/camera/recording"),
  cameraRecordingStart: () => request<CameraRecordingStatus>("/api/camera/recording/start", { method: "POST" }),
  cameraRecordingStop: () => request<CameraRecordingStatus>("/api/camera/recording/stop", { method: "POST" }),
  cameraRecordingFile: (url: string) => requestBlob(url, "video/mp4"),
};

export function eventsUrl(): string {
  if (API_BASE) {
    const url = new URL(`${API_BASE}/api/events`);
    return url.toString();
  }
  return "/api/events";
}

export function cameraStreamUrl(): string {
  return `${API_BASE}/api/camera/stream`;
}
