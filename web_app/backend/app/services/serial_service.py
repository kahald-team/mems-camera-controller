from __future__ import annotations

import json
import os
import threading
import time
import math
from pathlib import Path
from typing import Any

try:
    import serial
    from serial.tools import list_ports
except ImportError:  # pragma: no cover - handled at runtime.
    serial = None
    list_ports = None

from app.models import AxisState, SystemState
from app.services.events import event_hub
from app.services.firmware_log import parse_firmware_log
from app.control.stage_link import StageLink
from app.services.saved_position import SavedPositionStore
from app.services.command_builder import build_axis_value_command, normalize_axes


BAUDRATE = 115200
DEFAULT_MAX_TRAVEL_MM = {"X": 60.0, "Y": 30.0, "Z": 25.0}
PORT_PRESENCE_CHECK_INTERVAL_SEC = 1.0
# An axis stays "moving" this long after its last nonzero @STATE velocity, so ramps do not flicker.
MOVING_HOLD_SEC = 0.25
STEP_REPLY_TIMEOUT_SEC = 3.0
STEP_TELEMETRY_TIMEOUT_SEC = 3.0
# Rounding of the target in the firmware's 32-bit floats.
STEP_TARGET_TOLERANCE = 3
STEP_VERBS = {"HOME", "MOVE", "MOVETO", "RUN", "SPEED", "ACCEL"}
FIRMWARE_FAULTS = {
    2: "HOME timed out",
    3: "HOME could not release the limit switch",
    4: "a limit switch was hit",
    5: "an axis left its travel range",
}
from app.runtime_paths import settings_path, data_path
JOYSTICK_PREFERENCE_PATH = settings_path()/'joystick.json'


class SerialService:
    def __init__(self, saved_position_path: Path | None = None, joystick_path: Path | None = None) -> None:
        self._serial: Any = None
        self._reader: threading.Thread | None = None
        self._alive = False
        self._write_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self.control = StageLink(self.send)
        self.saved_position = SavedPositionStore(
            saved_position_path if saved_position_path is not None else
            data_path('data/last_saved_position.json', Path(__file__).resolve().parents[2] / 'data' / 'last_saved_position.json')
        )
        # Target of the last JOYSTICK command, resolved by the next @OK/@ERR reply.
        self._joystick_request: bool | None = None
        # The user's last joystick choice, reapplied on connect; None path keeps it in memory only.
        self._joystick_path = joystick_path
        self._joystick_preference = self._load_joystick_preference()
        # Last @OK/@ERR reply with the telemetry sample that preceded it.
        self._reply: tuple[str, dict[str, Any] | None] | None = None
        self._step: dict[str, Any] | None = None
        self._moving_until = [0.0, 0.0, 0.0]
        self._state = SystemState(
            baudrate=BAUDRATE,
            axes={axis: AxisState(axis=axis, max_travel_mm=DEFAULT_MAX_TRAVEL_MM[axis]) for axis in "XYZ"},
        )

    def list_ports(self) -> list[dict[str, str]]:
        if list_ports is None:
            return []
        return [
            {
                "device": port.device,
                "description": port.description or "Serial device",
            }
            for port in list_ports.comports()
            if port.device
        ]

    def state(self) -> SystemState:
        with self.control.cv:
            with self._state_lock:
                state = self._state.model_copy(deep=True)
            try:
                self._bookmark_sample()
                state.position_bookmark_ready = True
            except RuntimeError:
                state.position_bookmark_ready = False
            return state

    def set_camera_running(self, running: bool) -> None:
        with self._state_lock:
            self._state.camera_running = running

    def _bookmark_sample(self):
        sample = self.control.latest
        if not self.connected or sample is None or time.monotonic() - sample['received'] > .2:
            raise RuntimeError('Fresh STM32 position required; reconnect and wait for telemetry')
        if sample['homed'] != 7:
            raise RuntimeError('HOME ALL is required before saving or restoring a position')
        if (sample['mode'] != 0 or sample['fault'] or self.control.owner is not None):
            raise RuntimeError('Stop motion before saving or restoring a position')
        with self._state_lock:
            if any(axis.busy for axis in self._state.axes.values()):
                raise RuntimeError('Wait for motion completion before saving or restoring a position')
        return sample

    def saved_position_status(self):
        with self.control.cv:
            return {'position': None if self.saved_position.saved is None else self.saved_position.saved.model_dump(),
                    'error': self.saved_position.error}

    def save_current_position(self):
        with self.control.cv:
            sample = self._bookmark_sample()
            coordinates = {a: float(sample['steps'][i]) / float(sample['steps_per_mm'][i])
                           for i, a in enumerate('XYZ')}
            if any(not 0 <= coordinates[a] <= float(sample['limits'][i]) for i, a in enumerate('XYZ')):
                raise RuntimeError('Current position is outside travel limits')
            self.saved_position.save(sample, coordinates)
            status = self.saved_position_status()
        event_hub.publish({'type': 'saved_position', **status})
        return status

    def move_to_saved_position(self):
        with self.control.cv:
            sample = self._bookmark_sample()
            saved = self.saved_position.saved
            if saved is None:
                raise RuntimeError(self.saved_position.error or 'No saved position; use Save Current Position first')
            for i, axis in enumerate('XYZ'):
                if not math.isclose(saved.steps_per_mm[axis], float(sample['steps_per_mm'][i]), rel_tol=1e-6):
                    raise RuntimeError('Mechanics configuration changed since saving; restore it or save a new position')
                if not 0 <= saved.axis_mm[axis] <= float(sample['limits'][i]):
                    raise RuntimeError(f'Saved {axis} target is outside current travel limits')
            command = build_axis_value_command('MOVETO', saved.axis_mm, include_zero=True)
            return {'command': self.send(command)}

    def _publish_with_state(self, event: dict[str, Any]) -> None:
        event_hub.publish({**event, "state": self.state().model_dump()})

    @property
    def connected(self) -> bool:
        with self._state_lock:
            return bool(self._state.connected and self._serial is not None and self._serial.is_open)

    def connect(self, port: str) -> SystemState:
        if serial is None:
            raise RuntimeError("pyserial is not installed")
        self.disconnect()
        self._serial = serial.Serial(port, BAUDRATE, timeout=0.1, write_timeout=1)
        self._alive = True
        with self._state_lock:
            self._state.connected = True
            self._state.port = port
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()
        time.sleep(2.1)
        self._publish_with_state({"type": "connection", "connected": True, "port": port})
        try:
            self.send("POS ALL")
        except Exception as exc:
            event_hub.publish({"type": "serial_error", "message": f"initial position query failed: {exc}", "state": self.state().model_dump()})
        self._sync_joystick()
        return self.state()

    def disconnect(self) -> SystemState:
        if self.connected:
            try:
                self.send("STOP ALL")
            except Exception:
                pass
        self.control.reset()
        self._alive = False
        self._close_serial()
        self._mark_disconnected()
        return self.state()

    def send(self, command: str, *, owner=None) -> str:
        # Ownership check and TX are atomic relative to ARM/manual callers.
        with self.control.cv:
            return self._send(command, owner=owner)

    def start_step(self, command: str) -> dict[str, str]:
        """Send one script command and return once the firmware accepts it.

        ``wait_step`` then reports when the motion has really finished.
        """
        tokens = command.upper().split()
        if not tokens or tokens[0] not in STEP_VERBS or len(tokens) < 2:
            raise ValueError(f"not a script command: {command}")
        command = " ".join(tokens)
        with self.control.cv:
            sample = self.control.latest
            if not self.connected or sample is None:
                raise RuntimeError("the stage is not connected")
            targets, homing = self._step_goal(tokens, sample)
            self._step = None
            self._reply = None
            self._send(command)
            generation = self.control.stop_generation
            self.control.cv.wait_for(
                lambda: self._reply is not None or self.control.stop_generation != generation or not self.connected,
                timeout=STEP_REPLY_TIMEOUT_SEC,
            )
            self._check_step_allowed(generation)
            if self._reply is None:
                raise RuntimeError(f"STM32 did not answer {command}")
            line, before = self._reply
            if line != "@OK":
                raise RuntimeError(f"STM32 rejected {command}: check the travel range, HOME and that the stage is idle")
            self._step = {"command": command, "targets": targets, "homing": homing, "before": before, "generation": generation}
            return {"command": command}

    def wait_step(self, timeout: float = 15.0) -> dict[str, Any]:
        """Wait for the started step; ``done`` is False when it needs another call."""
        with self.control.cv:
            step = self._step
            if step is None:
                raise RuntimeError("no script command is running")

            def finished() -> bool:
                latest = self.control.latest
                # Telemetry sent after @OK already shows the new motion.
                return latest is not None and latest is not step["before"] and latest["mode"] in (0, 4)

            def interrupted() -> bool:
                return self.control.stop_generation != step["generation"] or not self.connected

            deadline = time.monotonic() + timeout
            while not finished() and not interrupted():
                now = time.monotonic()
                if now >= deadline:
                    return {"done": False, "position": None}
                latest = self.control.latest
                if latest is None or now - max(latest["received"], deadline - timeout) > STEP_TELEMETRY_TIMEOUT_SEC:
                    raise RuntimeError("the stage stopped reporting its position")
                self.control.cv.wait(0.2)
            self._check_step_allowed(step["generation"])
            self._step = None
            latest = self.control.latest
            if latest["mode"] == 4:
                fault = int(latest["fault"])
                raise RuntimeError(f"{step['command']} failed: {FIRMWARE_FAULTS.get(fault, f'STM32 fault {fault}')}")
            for i, target in step["targets"].items():
                if abs(int(latest["steps"][i]) - target) > STEP_TARGET_TOLERANCE:
                    raise RuntimeError(f"{step['command']} stopped before {'XYZ'[i]} reached its target")
            if int(latest["homed"]) & step["homing"] != step["homing"]:
                raise RuntimeError(f"{step['command']} did not complete")
            return {"done": True, "position": {a: float(latest["steps"][i]) / float(latest["steps_per_mm"][i]) for i, a in enumerate("XYZ")}}

    def _check_step_allowed(self, generation: int) -> None:
        if not self.connected:
            raise RuntimeError("the stage was disconnected")
        if self.control.stop_generation != generation:
            raise RuntimeError("the stage was stopped")

    @staticmethod
    def _step_goal(tokens: list[str], sample: dict[str, Any]) -> tuple[dict[int, int], int]:
        """Target step counts by axis, and the mask of axes being homed."""
        def axes(group: str) -> list[int]:
            return ["XYZ".index(axis) for axis in normalize_axes(group)]

        verb = tokens[0]
        if verb == "HOME":
            return {}, sum(1 << i for i in axes(tokens[1]))
        if verb in {"SPEED", "ACCEL"}:
            return {}, 0
        if len(tokens) % 2 == 0:
            raise ValueError(f"{verb} needs an axis and a value")
        targets: dict[int, int] = {}
        for group, text in zip(tokens[1::2], tokens[2::2]):
            value = float(text)
            for i in axes(group):
                scale, current = float(sample["steps_per_mm"][i]), int(sample["steps"][i])
                targets[i] = round(value * scale) if verb == "MOVETO" else current + round(value if verb == "RUN" else value * scale)
        return targets, 0

    def set_joystick(self, enabled: bool, remember: bool = True) -> SystemState:
        with self.control.cv:
            self._send('JOYSTICK ON' if enabled else 'JOYSTICK OFF')
            acknowledged = self.control.cv.wait_for(lambda: self._joystick_request is None, timeout=1.)
            if not acknowledged:
                self._joystick_request = None
                raise RuntimeError('JOYSTICK command was not acknowledged')
            with self._state_lock:
                accepted = self._state.joystick_enabled is enabled
        if not accepted:
            raise RuntimeError('Firmware rejected JOYSTICK; wait until the stage is idle')
        if remember:
            self._save_joystick_preference(enabled)
        state = self.state()
        event_hub.publish({"type": "state", "state": state.model_dump()})
        return state

    def _sync_joystick(self) -> None:
        """Apply the saved joystick choice (default off); the firmware boots with it on and never reports it."""
        try:
            self.set_joystick(self._joystick_preference, remember=False)
        except Exception as exc:
            # Not serial_error: the UI treats that as a lost connection.
            self._publish_with_state({"type": "serial_warning", "level": "WARN", "raw": f"[PC] joystick setup failed: {exc}"})

    def _load_joystick_preference(self) -> bool:
        # Off unless the user turned it on: a noisy joystick would otherwise nudge the stage.
        if self._joystick_path is None or not self._joystick_path.exists():
            return False
        try:
            enabled = json.loads(self._joystick_path.read_text(encoding='utf-8')).get('enabled')
        except (OSError, ValueError, AttributeError):
            return False
        return enabled if isinstance(enabled, bool) else False

    def _save_joystick_preference(self, enabled: bool) -> None:
        self._joystick_preference = enabled
        if self._joystick_path is None:
            return
        try:
            self._joystick_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self._joystick_path.with_suffix('.tmp')
            temporary.write_text(json.dumps({'enabled': enabled}), encoding='utf-8')
            temporary.replace(self._joystick_path)
        except OSError as exc:
            self._publish_with_state({"type": "serial_warning", "level": "WARN", "raw": f"[PC] could not save the joystick choice: {exc}"})

    def _resolve_joystick(self, accepted: bool) -> None:
        requested = self._joystick_request
        if requested is None:
            return
        self._joystick_request = None
        if accepted:
            with self._state_lock:
                self._state.joystick_enabled = requested

    def _send(self, command: str, *, owner=None) -> str:
        normalized = command.strip().upper()
        if not normalized:
            raise ValueError("command must not be empty")
        verb = normalized.split()[0]
        if self.control.owner is not None and owner is not self.control.owner and verb not in {"STOP", "DISARM", "POS", "STATUS", "HELLO", "SYNC", "HELP"}:
            raise RuntimeError("Automatic controller owns the stage. Stop it before manual movement or settings.")
        if verb in {"ARM", "VEL"} and (owner is None or owner is not self.control.owner):
            raise RuntimeError("ARM/VEL are reserved for the controller")
        if verb in {"STOP", "DISARM"}:
            with self.control.cv:
                self.control.stop_generation += 1
                self.control.owner = None
                self.control.session = 0
                self.control.pending.clear()
        if not self.connected:
            raise RuntimeError("serial port is not connected")

        payload = (normalized + "\n").encode("ascii", errors="ignore")
        try:
            with self._write_lock:
                self._serial.write(payload)
                self._serial.flush()
        except Exception as exc:
            self._alive = False
            self._close_serial()
            self._mark_disconnected(str(exc))
            raise RuntimeError(f"serial port disconnected: {exc}") from exc
        self._mark_command_started(normalized)
        tokens = normalized.split()
        if verb == 'JOYSTICK' and len(tokens) == 2 and tokens[1] in ('ON', 'OFF'):
            self._joystick_request = tokens[1] == 'ON'
        if verb in {'MOVE','MOVETO','RUN','HOME','JOG','MICRO','MOTOR','LEAD','LIMIT','SPEED','JOYSTICK'}:
            self.control.motion_generation+=1
        self._publish_with_state({"type": "command_tx", "command": normalized})
        return normalized

    def _read_loop(self) -> None:
        last_presence_check = time.monotonic()
        last_data = last_presence_check
        while self._alive and self._serial is not None:
            try:
                raw = self._serial.readline()
            except Exception as exc:
                if self._alive:
                    self._close_serial()
                    self._mark_disconnected(str(exc))
                break
            now = time.monotonic()
            if raw:
                last_data = now
            # Enumerating Windows devices can block the telemetry reader.
            # Incoming data already proves presence; probe only a silent port.
            if not raw and now-last_data >= PORT_PRESENCE_CHECK_INTERVAL_SEC and now - last_presence_check >= PORT_PRESENCE_CHECK_INTERVAL_SEC:
                last_presence_check = now
                port = self._current_port()
                if port and not self._port_available(port):
                    self._close_serial()
                    self._mark_disconnected(f"serial port removed: {port}")
                    break
            if not raw:
                continue
            line = raw.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            with self.control.cv:
                if line.startswith('@OK'):
                    self._resolve_joystick(True)
                if line.startswith('@ERR'):
                    self._resolve_joystick(False)
                if line == '@OK' or line.startswith('@ERR'):
                    self._reply = (line, self.control.latest)
                self.control.cv.notify_all()
            if self.control.consume(line, received=now):
                snapshot = self.control.latest
                if line.startswith("@STATE") and snapshot is not None:
                    self._apply_state_sample(snapshot, now)
                self._publish_with_state({"type":"firmware_log", "raw":line, "parsed":False})
                continue
            parsed = parse_firmware_log(line)
            self._apply_firmware_event(parsed)
            self._publish_with_state(parsed)
        if self._alive:
            self._mark_disconnected("serial reader stopped")

    def _apply_state_sample(self, snapshot: dict[str, Any], now: float) -> None:
        with self._state_lock:
            for i, axis in enumerate("XYZ"):
                state = self._state.axes[axis]
                state.position_mm = float(snapshot["position"][i])
                state.raw_steps = int(snapshot["steps"][i])
                state.steps_per_mm = float(snapshot["steps_per_mm"][i])
                state.mm_per_step = 1/state.steps_per_mm
                state.max_travel_mm = float(snapshot["limits"][i])
                state.busy = snapshot["mode"] in (1,2,3)
                # busy is stage-wide; moving marks only the axes that are turning.
                if snapshot["velocity"][i] != 0:
                    self._moving_until[i] = now + MOVING_HOLD_SEC
                state.moving = now < self._moving_until[i]
                state.homed = bool(int(snapshot["homed"]) & (1 << i))

    def _current_port(self) -> str | None:
        with self._state_lock:
            return self._state.port

    def _port_available(self, port: str) -> bool:
        if list_ports is None:
            return True
        try:
            return any(candidate.device == port for candidate in list_ports.comports())
        except Exception:
            return True

    def _close_serial(self) -> None:
        serial_port = self._serial
        self._serial = None
        if serial_port is None:
            return
        try:
            if serial_port.is_open:
                serial_port.close()
        except Exception:
            pass

    def _mark_disconnected(self, message: str | None = None) -> None:
        self._alive = False
        self._joystick_request = None
        with self._state_lock:
            was_connected = self._state.connected or self._state.port is not None
            self._state.connected = False
            self._state.port = None
            self._state.joystick_enabled = None
            self._moving_until = [0.0, 0.0, 0.0]
            for axis_state in self._state.axes.values():
                axis_state.busy = False
                axis_state.moving = False
                axis_state.homed = False
        state = self.state().model_dump()
        if message:
            event_hub.publish({"type": "serial_error", "message": message, "state": state})
        if was_connected:
            event_hub.publish({"type": "connection", "connected": False, "port": None, "state": state})

    def _mark_command_started(self, command: str) -> None:
        tokens = command.split()
        if not tokens:
            return
        verb = tokens[0]
        if verb not in {"RUN", "MOVE", "MOVETO", "HOME", "JOG"}:
            return
        axes = [token for token in tokens[1:] if token and token[0] in "XYZ" and token.isalpha()]
        direction = None
        if verb == "JOG" and len(tokens) >= 3:
            try:
                direction = int(tokens[2])
            except ValueError:
                direction = None
        with self._state_lock:
            for token in axes:
                for axis in token:
                    if axis in self._state.axes:
                        self._state.axes[axis].busy = True if verb == "JOG" else direction != 0
                        self._state.axes[axis].last_event = verb.lower()

    def _apply_firmware_event(self, event: dict[str, Any]) -> None:
        if not event.get("parsed"):
            return
        name = event.get("event")
        fields = event.get("fields", {})
        axis = event.get("axis")
        with self._state_lock:
            if name == "speed_set" and "feedrate_mm_per_min" in fields:
                self._state.feedrate_mm_per_min = float(fields["feedrate_mm_per_min"])
            if axis in self._state.axes:
                axis_state = self._state.axes[axis]
                axis_state.last_event = str(name)
                if name == "speed_set" and "feedrate_mm_per_min" in fields:
                    axis_state.feedrate_mm_per_min = float(fields["feedrate_mm_per_min"])
                if "motor_full_steps_per_rev" in fields:
                    axis_state.motor_full_steps_per_rev = int(fields["motor_full_steps_per_rev"])
                if "lead_mm_per_rev" in fields:
                    axis_state.lead_mm_per_rev = float(fields["lead_mm_per_rev"])
                if "microsteps" in fields:
                    axis_state.microsteps = int(fields["microsteps"])
                if "mm_per_step" in fields:
                    axis_state.mm_per_step = float(fields["mm_per_step"])
                if "steps_per_mm" in fields:
                    axis_state.steps_per_mm = float(fields["steps_per_mm"])
                if "max_travel_mm" in fields:
                    axis_state.max_travel_mm = float(fields["max_travel_mm"])
                if "position_mm" in fields:
                    axis_state.position_mm = float(fields["position_mm"])
                if "raw_steps" in fields:
                    axis_state.raw_steps = int(fields["raw_steps"])
                if name in {"motion_complete", "homing_complete", "stop", "move_absolute_skipped", "limit_block", "jog_complete", "jog_idle"}:
                    axis_state.busy = False
                if name in {"move_relative", "move_absolute", "run_relative", "homing_start", "motion_progress", "jog_start", "jog_decelerate"}:
                    axis_state.busy = True


serial_service = SerialService(joystick_path=JOYSTICK_PREFERENCE_PATH)
