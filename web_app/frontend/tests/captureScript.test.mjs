import assert from "node:assert/strict";
import { test } from "node:test";
import { parseCaptureScript } from "../src/captureScript.ts";

const stage = { position: { X: 0, Y: 0, Z: 25 }, limits: { X: 60, Y: 30, Z: 25 }, stepsPerMm: { X: 25600, Y: 25600, Z: 25600 } };
const parse = (text, context = stage) => parseCaptureScript(text, context);

test("keeps STM32 syntax, line numbers and image count", () => {
  const { steps, images, error } = parse("move x 10\r\nCAPTURE\r\n\r\n# note\r\nMOVE XY 1 Z -2  # both\nWAIT 0.5\nCapture");
  assert.equal(error, null);
  assert.equal(images, 2);
  assert.deepEqual(steps.map((step) => [step.line, step.command ?? step.kind]), [
    [1, "MOVE X 10"], [2, "capture"], [5, "MOVE XY 1 Z -2"], [6, "wait"], [7, "capture"]
  ]);
});

test("follows the position and reports the line that leaves the range", () => {
  assert.equal(parse("MOVE X 40\nMOVE X 20").error, null);
  assert.deepEqual(parse("MOVE X 40\nCAPTURE\nMOVE X 30").error, { line: 3, message: "X would go to 70 mm, outside 0–60 mm" });
  assert.equal(parse("MOVETO ALL 26").error.line, 1);
  assert.equal(parse("RUN X -1").error, null, "one motor step is within rounding");
  assert.equal(parse("RUN X -25600").error.line, 1);
  assert.equal(parse("MOVE X 50\nHOME X\nMOVE X 50").error, null);
});

test("relative moves of 0.1 mm do not accumulate a range error", () => {
  assert.equal(parse("MOVE Y 0.1\n".repeat(300)).error, null);
  assert.equal(parse("MOVE Y 0.1\n".repeat(301)).error.line, 301);
});

test("accepts micrometre moves written in millimetres", () => {
  const { steps, error } = parse("MOVE X 0.005\nMOVE Z -.01");
  assert.equal(error, null);
  assert.deepEqual(steps.map((step) => step.command), ["MOVE X 0.005", "MOVE Z -.01"]);
});

test("relative moves are only checked from a known position", () => {
  const unknown = { ...stage, position: null };
  assert.equal(parse("MOVE X 70", unknown).error, null);
  assert.equal(parse("MOVETO X 70", unknown).error.line, 1);
  assert.equal(parse("HOME X\nMOVE X 70", unknown).error.line, 2);
});

test("refuses what the stage would reject or never finish", () => {
  for (const line of ["MOVE", "MOVE X", "MOVE X 1 Y", "MOVE X ten", "MOVE X 1,5", "MOVE X 0x10", "MOVE Q 1", "MOVE XX 1", "MOVE X 1 X 2", "MOVE ALL 1 X 2",
    "RUN X 1.5", "SPEED X 0", "SPEED X 61", "ACCEL X 6", "HOME", "HOME X Y", "CAPTURE 2", "WAIT", "WAIT 0", "WAIT -1", "JOG X 1", "MICRO X 16", "STOP", "ARM 1", "FOO"]) {
    assert.equal(parse(`CAPTURE\n${line}`).error?.line, 2, line);
  }
});
