import type { AxisName } from "./types";

/** One executable line of a capture script. Stage commands use the STM32 syntax unchanged. */
export type ScriptStep = { line: number } & (
  | { kind: "stage"; command: string }
  | { kind: "capture" }
  | { kind: "wait"; seconds: number }
);

export interface StageContext {
  /** Coordinates when the script starts; null while the stage is not homed. */
  position: Record<AxisName, number> | null;
  limits: Record<AxisName, number>;
  stepsPerMm: Record<AxisName, number>;
}

export interface ParsedScript {
  steps: ScriptStep[];
  images: number;
  error: { line: number; message: string } | null;
}

const AXES: AxisName[] = ["X", "Y", "Z"];
const NUMBER = /^[+-]?(\d+\.?\d*|\.\d+)$/;
const MAX_STEPS = 10_000;
const MAX_WAIT_SEC = 3600;
/** Upper bounds checked by the firmware. */
const SETTING_MAX = { SPEED: 60, ACCEL: 5 };
/** Tolerates the rounding of positions built from many relative moves. */
const RANGE_TOLERANCE_MM = 1e-4;

function parseAxes(text: string): AxisName[] | null {
  if (text === "ALL") return AXES;
  const axes = [...text] as AxisName[];
  return axes.length && axes.every((axis, index) => AXES.includes(axis) && axes.indexOf(axis) === index) ? axes : null;
}

class LineError extends Error {}

function parseNumber(text: string): number {
  if (!NUMBER.test(text)) throw new LineError(`"${text}" is not a number${text.includes(",") ? "; use a point for decimals" : ""}`);
  return Number(text);
}

function parseLine(words: string[], line: number, position: Record<AxisName, number | null>, stage: StageContext): ScriptStep {
  const [verb, ...rest] = words;
  if (verb === "CAPTURE") {
    if (rest.length) throw new LineError("CAPTURE takes no values");
    return { line, kind: "capture" };
  }
  if (verb === "WAIT") {
    const seconds = rest.length === 1 ? parseNumber(rest[0]) : NaN;
    if (!(seconds > 0 && seconds <= MAX_WAIT_SEC)) throw new LineError(`WAIT needs a time from 0 to ${MAX_WAIT_SEC} seconds, e.g. WAIT 2`);
    return { line, kind: "wait", seconds };
  }

  const step: ScriptStep = { line, kind: "stage", command: words.join(" ") };
  if (verb === "HOME") {
    const axes = rest.length === 1 ? parseAxes(rest[0]) : null;
    if (!axes) throw new LineError("HOME needs the axes, e.g. HOME XYZ");
    for (const axis of axes) position[axis] = axis === "Z" ? stage.limits.Z : 0;
    return step;
  }
  if (verb === "MOVE" || verb === "MOVETO" || verb === "RUN" || verb === "SPEED" || verb === "ACCEL") {
    if (!rest.length || rest.length % 2) throw new LineError(`${verb} needs an axis and a value, e.g. ${verb} X 10`);
    const seen = new Set<AxisName>();
    for (let index = 0; index < rest.length; index += 2) {
      const axes = parseAxes(rest[index]);
      if (!axes) throw new LineError(`"${rest[index]}" is not an axis; use X, Y, Z or a group such as XY`);
      const value = parseNumber(rest[index + 1]);
      if (verb === "RUN" && !Number.isInteger(value)) throw new LineError("RUN counts whole motor steps; use MOVE for millimetres");
      for (const axis of axes) {
        if (seen.has(axis)) throw new LineError(`${axis} appears twice`);
        seen.add(axis);
        if (verb === "SPEED" || verb === "ACCEL") {
          if (!(value > 0 && value <= SETTING_MAX[verb])) throw new LineError(`${verb} must be above 0 and at most ${SETTING_MAX[verb]} ${verb === "SPEED" ? "mm/min" : "mm/s²"}`);
          continue;
        }
        const current = position[axis];
        const target = verb === "MOVETO" ? value : current === null ? null : current + (verb === "RUN" ? value / stage.stepsPerMm[axis] : value);
        if (target !== null && (target < -RANGE_TOLERANCE_MM || target > stage.limits[axis] + RANGE_TOLERANCE_MM)) {
          throw new LineError(`${axis} would go to ${Number(target.toFixed(4))} mm, outside 0–${stage.limits[axis]} mm`);
        }
        position[axis] = target;
      }
    }
    return step;
  }
  if (verb === "JOG") throw new LineError("JOG has no end point; use MOVE or MOVETO");
  if (["MICRO", "MOTOR", "LEAD", "LIMIT"].includes(verb)) throw new LineError(`${verb} is an axis setting; change it on the Settings page`);
  throw new LineError(`${verb} cannot be used in a script`);
}

/** Checks the whole script, following the stage position, before anything moves. */
export function parseCaptureScript(text: string, stage: StageContext): ParsedScript {
  const steps: ScriptStep[] = [];
  const position: Record<AxisName, number | null> = stage.position ? { ...stage.position } : { X: null, Y: null, Z: null };
  let images = 0;
  for (const [index, raw] of text.split(/\r\n|\r|\n/).entries()) {
    const words = raw.replace(/#.*/, "").trim().toUpperCase().split(/\s+/).filter(Boolean);
    if (!words.length) continue;
    const line = index + 1;
    try {
      if (steps.length >= MAX_STEPS) throw new LineError(`a script is limited to ${MAX_STEPS} commands`);
      const step = parseLine(words, line, position, stage);
      if (step.kind === "capture") images++;
      steps.push(step);
    } catch (error) {
      if (!(error instanceof LineError)) throw error;
      return { steps, images, error: { line, message: error.message } };
    }
  }
  return { steps, images, error: null };
}
