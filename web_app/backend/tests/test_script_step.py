import threading
import time
import unittest
from types import SimpleNamespace

from app.services.serial_service import SerialService

SCALE = 25600


class FakeStage:
    """Answers like the STM32: @OK or @ERR, then @STATE until the motion ends."""

    def __init__(self, steps=(0, 0, 0)):
        self.steps = list(steps)
        self.homed = 7
        self.mode = 0
        self.fault = 0
        self.sent = []
        self.reply = "@OK"
        self.motion = []  # (mode, steps, homed, fault) reported after an accepted command
        self.service = SerialService()
        self.service._serial = SimpleNamespace(is_open=True, write=self.write, flush=lambda: None, readline=self.readline, close=lambda: None)
        self.service._state.connected = True
        self.service._alive = True
        self.lines = []
        self.cv = threading.Condition()
        self.state()
        self.reader = threading.Thread(target=self.service._read_loop, daemon=True)
        self.reader.start()
        while self.service.control.latest is None:
            time.sleep(0.001)

    def put(self, line):
        with self.cv:
            self.lines.append(line)
            self.cv.notify_all()

    def state(self):
        self.put(f"@STATE 1000 0 0 {self.mode} {self.homed} {' '.join(map(str, self.steps))} 0 0 0 "
                 f"{SCALE} {SCALE} {SCALE} 60 30 25 {self.fault} 0 0")

    def readline(self):
        with self.cv:
            self.cv.wait_for(lambda: self.lines, timeout=0.02)
            return (self.lines.pop(0) + "\n").encode() if self.lines else b""

    def write(self, payload):
        command = payload.decode().strip()
        self.sent.append(command)
        if command.startswith("STOP"):
            self.mode = 0
            self.put("@OK STOP")
            return self.state()
        # A sample sent before the command arrived must not count as "finished".
        self.state()
        self.put(self.reply)
        if self.reply == "@OK":
            for self.mode, self.steps, self.homed, self.fault in self.motion:
                self.state()

    def close(self):
        self.service._alive = False
        self.reader.join(2)


class ScriptStepTests(unittest.TestCase):
    def stage(self, *args):
        stage = FakeStage(*args)
        self.addCleanup(stage.close)
        return stage

    def test_relative_move_finishes_at_its_target(self):
        stage = self.stage((SCALE, 0, 0))
        stage.motion = [(1, [SCALE, 0, 0], 7, 0), (1, [2 * SCALE, 0, 0], 7, 0), (0, [3 * SCALE, 0, 0], 7, 0)]
        self.assertEqual(stage.service.start_step("move  x 2"), {"command": "MOVE X 2"})
        result = stage.service.wait_step(2)
        self.assertTrue(result["done"])
        self.assertEqual(result["position"], {"X": 3.0, "Y": 0.0, "Z": 0.0})

    def test_idle_sample_from_before_the_command_is_not_the_end(self):
        stage = self.stage()
        stage.motion = [(1, [0, 0, 0], 7, 0)]
        stage.service.start_step("MOVE X 2")
        self.assertFalse(stage.service.wait_step(0.2)["done"])

    def test_groups_and_several_axes_use_their_own_targets(self):
        stage = self.stage((0, SCALE, SCALE))
        stage.motion = [(0, [SCALE // 2, SCALE // 2, 100 + SCALE], 7, 0)]
        stage.service.start_step("MOVETO XY 0.5")
        self.assertTrue(stage.service.wait_step(2)["done"])
        stage.motion = [(0, [SCALE // 2, SCALE // 2, SCALE], 7, 0)]
        stage.service.start_step("RUN Z -100 X 0")
        self.assertTrue(stage.service.wait_step(2)["done"])

    def test_rejected_command_is_an_error(self):
        stage = self.stage()
        stage.reply = "@ERR REJECTED"
        with self.assertRaisesRegex(RuntimeError, "rejected MOVE X 99"):
            stage.service.start_step("MOVE X 99")

    def test_motion_that_ends_early_is_an_error(self):
        stage = self.stage()
        stage.motion = [(0, [SCALE, 0, 0], 7, 0)]
        stage.service.start_step("MOVE X 2")
        with self.assertRaisesRegex(RuntimeError, "before X reached"):
            stage.service.wait_step(2)

    def test_fault_is_reported(self):
        stage = self.stage()
        stage.motion = [(4, [0, 0, 0], 6, 4)]
        stage.service.start_step("MOVE X 2")
        with self.assertRaisesRegex(RuntimeError, "limit switch"):
            stage.service.wait_step(2)

    def test_stop_interrupts_the_wait(self):
        stage = self.stage()
        stage.motion = [(1, [0, 0, 0], 7, 0)]
        stage.service.start_step("MOVE X 2")
        threading.Timer(0.1, lambda: stage.service.send("STOP ALL")).start()
        started = time.monotonic()
        with self.assertRaisesRegex(RuntimeError, "was stopped"):
            stage.service.wait_step(5)
        self.assertLess(time.monotonic() - started, 2)

    def test_home_waits_for_the_homed_axes(self):
        stage = self.stage()
        stage.motion = [(3, [0, 0, 0], 0, 0), (0, [0, 0, 25 * SCALE], 7, 0)]
        stage.service.start_step("HOME ALL")
        self.assertTrue(stage.service.wait_step(2)["done"])

    def test_speed_is_done_once_accepted(self):
        stage = self.stage()
        stage.motion = [(0, [0, 0, 0], 7, 0)]
        stage.service.start_step("SPEED XY 18 Z 9")
        self.assertTrue(stage.service.wait_step(2)["done"])

    def test_other_commands_are_refused_before_sending(self):
        stage = self.stage()
        for command in ("", "JOG X 1", "ARM 5", "MICRO X 16", "MOVE", "MOVE X", "MOVE Q 1", "CAPTURE"):
            with self.subTest(command=command), self.assertRaises(ValueError):
                stage.service.start_step(command)
        self.assertEqual(stage.sent, [])


if __name__ == "__main__":
    unittest.main()
