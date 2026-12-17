import { useEffect, useState } from "react";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { Minus, Square, Copy, X } from "lucide-react";
import { desktop } from "./desktop";

export function WindowControls() {
  const [maximized, setMaximized] = useState(false);
  useEffect(() => {
    if (!desktop) return;
    const window = getCurrentWindow();
    let disposed = false;
    let unlisten: (() => void) | undefined;
    const update = async () => { const value = await window.isMaximized(); if (!disposed) setMaximized(value); };
    void update();
    void window.onResized(update).then(stop => { if (disposed) stop(); else unlisten = stop; });
    return () => { disposed = true; unlisten?.(); };
  }, []);
  if (!desktop) return null;
  const window = getCurrentWindow();
  return <div className="window-controls">
    <button title="Minimize" aria-label="Minimize window" onClick={() => void window.minimize()}><Minus size={16} /></button>
    <button title={maximized ? "Restore" : "Maximize"} aria-label="Maximize or restore window" onClick={() => void window.toggleMaximize()}>{maximized ? <Copy size={14} /> : <Square size={14} />}</button>
    <button className="window-close" title="Close" aria-label="Close window" onClick={() => void window.close()}><X size={18} /></button>
  </div>;
}
