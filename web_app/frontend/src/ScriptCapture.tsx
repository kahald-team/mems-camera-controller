import { ArrowRight, CircleHelp, CircleStop, FileDown, FileUp, Play } from "lucide-react";
import { type MutableRefObject, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { api } from "./api";
import { parseCaptureScript, type ScriptStep } from "./captureScript";
import { isCanceled, type SaveFilePickerWindow, writeBlobToDirectory, writeBlobToFile } from "./files";
import type { SnackMessage } from "./Snackbar";
import type { AxisName, SystemState } from "./types";
import { CollapsibleSection, Dialog } from "./ui";

const STORAGE_KEY = "capture-script";
const EXAMPLE = "MOVE X 10\nCAPTURE\nMOVE Y 20\nCAPTURE";
/** Lets vibration fade and a frame taken after the stop arrive. */
const SETTLE_MS = 150;
const MAX_IMPORT_BYTES = 1_000_000;

const GUIDE: Array<[command: string, meaning: string]> = [
  ["CAPTURE", "Save one PNG image at the current position"],
  ["MOVE X 10", "Move by a distance in mm; negative values go back"],
  ["MOVE X 0.005", "Move 5 µm: 0.001 mm is 1 µm, so 10 µm is 0.01"],
  ["MOVE X 1 Y -2", "Move several axes at the same time"],
  ["MOVETO X 30 Y 15", "Go to an absolute position in mm"],
  ["RUN Z 2560", "Move by a number of motor steps"],
  ["HOME XYZ", "Home the axes"],
  ["SPEED XY 18", "Speed in mm/min, at most 60; stays set after the script"],
  ["ACCEL XYZ 0.5", "Acceleration in mm/s², at most 5; stays set after the script"],
  ["WAIT 2", "Pause for a number of seconds"],
  ["# note", "Comment; empty lines are also skipped"]
];

type Run = { line: number; images: number };

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function timestamp(): string {
  const now = new Date();
  const two = (value: number) => String(value).padStart(2, "0");
  return `${now.getFullYear()}${two(now.getMonth() + 1)}${two(now.getDate())}_${two(now.getHours())}${two(now.getMinutes())}${two(now.getSeconds())}`;
}

export function ScriptCapture({ state, homed, locked, blockedReason, canceled, onRunningChange, stopStage, notify }: {
  state: SystemState;
  homed: boolean;
  /** Same lock as the other stage controls. */
  locked: boolean;
  blockedReason: string | null;
  /** Set by every stop control, including Stop all and Esc. */
  canceled: MutableRefObject<boolean>;
  onRunningChange: (running: boolean) => void;
  stopStage: () => void;
  notify: (message: SnackMessage) => void;
}) {
  const [text, setText] = useState(() => localStorage.getItem(STORAGE_KEY) ?? "");
  const [run, setRun] = useState<Run | null>(null);
  const [guideOpen, setGuideOpen] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const editor = useRef<HTMLTextAreaElement>(null);
  const gutter = useRef<HTMLDivElement>(null);

  const { X, Y, Z } = state.axes;
  const stage = useMemo(() => {
    const perAxis = (value: (axis: SystemState["axes"][AxisName]) => number) => ({ X: value(X), Y: value(Y), Z: value(Z) });
    return {
      position: homed ? perAxis((axis) => axis.position_mm) : null,
      limits: perAxis((axis) => axis.max_travel_mm),
      stepsPerMm: perAxis((axis) => axis.steps_per_mm)
    };
    // Telemetry replaces the axis objects many times a second; only these values matter.
  }, [homed, X.position_mm, Y.position_mm, Z.position_mm, X.max_travel_mm, Y.max_travel_mm, Z.max_travel_mm, X.steps_per_mm, Y.steps_per_mm, Z.steps_per_mm]);
  const running = run !== null;
  const script = useMemo(() => running ? null : parseCaptureScript(text, stage), [running, text, stage]);
  // The last check stays valid while the script moves the stage.
  const checked = useRef(script);
  if (script) checked.current = script;
  const { steps, images, error } = checked.current!;
  const lineCount = useMemo(() => text.split("\n").length, [text]);
  const currentLine = run?.line ?? null;

  useEffect(() => {
    localStorage.setItem(STORAGE_KEY, text);
  }, [text]);

  function syncGutter() {
    if (gutter.current && editor.current) gutter.current.scrollTop = editor.current.scrollTop;
  }

  // Keep the running line in view.
  useLayoutEffect(() => {
    const area = editor.current;
    if (!area || !currentLine) return;
    const style = getComputedStyle(area);
    const height = parseFloat(style.lineHeight);
    const top = parseFloat(style.paddingTop) + (currentLine - 1) * height;
    if (top < area.scrollTop + height || top + 2 * height > area.scrollTop + area.clientHeight) {
      area.scrollTop = Math.max(0, top - area.clientHeight / 2);
    }
    syncGutter();
  }, [currentLine]);

  async function importScript(file: File | undefined) {
    if (!file) return;
    try {
      if (file.size > MAX_IMPORT_BYTES) throw new Error("The file is too large for a script");
      const content = await file.text();
      if (content.includes("\0")) throw new Error("This is not a text file");
      setText(content.replace(/\r\n?/g, "\n"));
      notify({ topic: "script-file", tone: "success", title: "Script imported", detail: file.name });
    } catch (failure) {
      notify({ topic: "script-file", tone: "error", title: "Script not imported", detail: errorText(failure) });
    }
  }

  async function exportScript() {
    try {
      const picker = (window as SaveFilePickerWindow).showSaveFilePicker;
      if (!picker) throw new Error("Saving is not available in this browser");
      const handle = await picker({ suggestedName: "capture-script.txt", types: [{ description: "Capture script", accept: { "text/plain": [".txt"] } }] });
      await writeBlobToFile(handle, new Blob([text.replace(/\n/g, "\r\n")], { type: "text/plain" }));
      notify({ topic: "script-file", tone: "success", title: "Script exported", path: handle.path, openFolder: handle.openFolder });
    } catch (failure) {
      if (!isCanceled(failure)) notify({ topic: "script-file", tone: "error", title: "Script not exported", detail: errorText(failure) });
    }
  }

  function throwIfCanceled() {
    if (canceled.current) throw new Error("Script stopped");
  }

  async function pause(ms: number) {
    const end = performance.now() + ms;
    for (let left = ms; left > 0; left = end - performance.now()) {
      throwIfCanceled();
      await new Promise((resolve) => window.setTimeout(resolve, Math.min(left, 100)));
    }
    throwIfCanceled();
  }

  async function runStageCommand(command: string): Promise<Record<AxisName, number>> {
    await api.startStep(command);
    for (;;) {
      throwIfCanceled();
      const result = await api.waitStep();
      if (result.done && result.position) return result.position;
    }
  }

  async function runScript() {
    const plan: ScriptStep[] = steps;
    const picker = (window as SaveFilePickerWindow).showDirectoryPicker;
    if (!picker) {
      notify({ topic: "script", tone: "error", title: "Script failed", detail: "Choosing a folder is not available in this browser" });
      return;
    }
    let directory;
    onRunningChange(true);
    canceled.current = false;
    let images = 0;
    let line = plan[0].line;
    let position = { X: X.position_mm, Y: Y.position_mm, Z: Z.position_mm };
    const total = plan.filter((step) => step.kind === "capture").length;
    try {
      directory = await picker({ mode: "readwrite" });
      throwIfCanceled();
      const prefix = timestamp();
      notify({ topic: "script", tone: "info", title: "Script started", detail: `${plan.length} commands, ${total} images`, path: directory.path });
      for (const step of plan) {
        line = step.line;
        setRun({ line, images });
        throwIfCanceled();
        if (step.kind === "stage") {
          position = await runStageCommand(step.command);
        } else if (step.kind === "wait") {
          await pause(step.seconds * 1000);
        } else {
          await pause(SETTLE_MS);
          const frame = await api.cameraPngFrame();
          const place = Object.entries(position).map(([axis, mm]) => `${axis.toLowerCase()}${mm.toFixed(5)}`).join("_");
          await writeBlobToDirectory(directory, `${prefix}_${String(images + 1).padStart(4, "0")}_${place}.png`, frame);
          images++;
        }
      }
      notify({ topic: "script", tone: "success", title: "Script finished", detail: `${images} images saved`, path: directory.path, openFolder: directory.openFolder });
    } catch (failure) {
      if (isCanceled(failure)) return;
      const stopped = canceled.current;
      // Also covers a move accepted just after the stop, and a command that lost contact.
      await api.stop("ALL").catch(() => undefined);
      notify({
        topic: "script",
        tone: stopped ? "info" : "error",
        title: stopped ? "Script stopped" : "Script failed",
        detail: `${stopped ? `At line ${line}. ` : `Line ${line}: ${errorText(failure)}. `}${images} of ${total} images saved.`,
        path: images ? directory?.path : undefined,
        openFolder: images ? directory?.openFolder : undefined
      });
    } finally {
      setRun(null);
      onRunningChange(false);
    }
  }

  function stopScript() {
    canceled.current = true;
    stopStage();
  }

  const stepIndex = run ? steps.findIndex((step) => step.line === run.line) : -1;
  const summary = run ? `Line ${run.line} · ${run.images} / ${images} images`
    : error ? `Line ${error.line}: ${error.message}`
    : !steps.length ? "Write one command per line"
    : !images ? "Add at least one CAPTURE"
    : blockedReason ?? "Ready to run";

  return (
    <>
      <CollapsibleSection title="Script capture" id="script" className="fill">
        <div className="card script-card">
          <div className="script-toolbar">
            <Button type="button" variant="outline" size="sm" disabled={running} onClick={() => fileInput.current?.click()}><FileUp size={14} /> Import</Button>
            <Button type="button" variant="outline" size="sm" disabled={!text.trim()} onClick={() => void exportScript()}><FileDown size={14} /> Export</Button>
            <Button type="button" variant="ghost" size="icon-sm" className="ml-auto" aria-label="Script guide" title="How to write a script" onClick={() => setGuideOpen(true)}>
              <CircleHelp size={16} />
            </Button>
            <input ref={fileInput} type="file" accept=".txt,text/plain" hidden
              onChange={(event) => { void importScript(event.target.files?.[0]); event.target.value = ""; }} />
          </div>
          <div className="script-editor">
            <div ref={gutter} className="script-gutter" aria-hidden="true">
              {Array.from({ length: lineCount }, (_, index) => {
                const number = index + 1;
                return (
                  <div key={number} className={number === currentLine ? "current" : !running && error?.line === number ? "invalid" : undefined}>
                    {number === currentLine && <ArrowRight size={13} strokeWidth={2.5} />}{number}
                  </div>
                );
              })}
            </div>
            <textarea
              ref={editor}
              aria-label="Capture script"
              aria-invalid={!running && error !== null}
              value={text}
              readOnly={running}
              placeholder={EXAMPLE}
              wrap="off"
              rows={8}
              spellCheck={false}
              autoCapitalize="off"
              autoComplete="off"
              onChange={(event) => setText(event.target.value)}
              onScroll={syncGutter}
            />
          </div>
          <div className="script-footer">
            <div className="setting-text">
              <span className={error && !running ? "script-error" : undefined} role="status">{summary}</span>
              {run
                ? <Progress className="my-1" value={(stepIndex / Math.max(steps.length, 1)) * 100} />
                : <small>{steps.length} commands · {images} images</small>}
            </div>
            {running
              ? <Button type="button" variant="outline" onClick={stopScript}><CircleStop size={15} /> Stop</Button>
              : <Button type="button" variant="default" disabled={locked || blockedReason !== null || error !== null || !images} onClick={() => void runScript()}><Play size={14} /> Run script</Button>}
          </div>
        </div>
      </CollapsibleSection>

      {guideOpen && (
        <Dialog labelId="script-guide-title" title="Script guide" icon={<CircleHelp size={18} />} wide onClose={() => setGuideOpen(false)}
          footer={<>
            {!text.trim() && <Button type="button" variant="outline" onClick={() => { setText(EXAMPLE); setGuideOpen(false); }}>Use the example</Button>}
            <Button type="button" variant="default" onClick={() => setGuideOpen(false)}>Close</Button>
          </>}>
          <div className="script-guide">
            <p>Write one command per line. They run from top to bottom, and each move finishes before the next line starts. Stage commands are the same as the STM32 commands.</p>
            <pre>{EXAMPLE}</pre>
            <table>
              <tbody>
                {GUIDE.map(([command, meaning]) => <tr key={command}><td><code>{command}</code></td><td>{meaning}</td></tr>)}
              </tbody>
            </table>
            <p>The script is checked before it runs: a move outside the travel range is shown with its line number. You choose the folder for the images when it starts. Stop, Stop all and Esc end the script and stop the stage.</p>
          </div>
        </Dialog>
      )}
    </>
  );
}
