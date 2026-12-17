import { useEffect, useState } from "react";
import { desktop, getBackendStatus, installDesktopFilePickers, openBackendLog, recordStartupPhase, launchBackend } from "./desktop";
import { setApiBase } from "./api";

import { App } from "./App";
installDesktopFilePickers();

export function DesktopApp() {
  const [ready, setReady] = useState(!desktop);
  const [error, setError] = useState<string | null>(null);
  const [closing, setClosing] = useState(false);
  useEffect(() => {
    if (!desktop) return;
    let disposed = false;
    let recordedReady = false;
    requestAnimationFrame(() => requestAnimationFrame(() => {
      void recordStartupPhase("first_paint").then(launchBackend).catch(error => setError(String(error)));
    }));
    let timer: ReturnType<typeof setTimeout>;
    const close = () => { disposed = true; clearTimeout(timer); setClosing(true); };
    window.addEventListener("miria-closing", close);
    const poll = async () => {
      try {
        const status = await getBackendStatus();
        if (disposed) return;
        if (status.error) { setError(status.error); setReady(false); return; }
        if (status.base_url) {
          const response = await fetch(`${status.base_url}/api/health`, { signal: AbortSignal.timeout(1200) });
          if (response.ok) {
            setApiBase(status.base_url);
            setReady(true);
            if (!recordedReady) { recordedReady = true; void recordStartupPhase("api_ready"); }
          }
        }
      } catch { /* imports/server startup may still be in progress */ }
      if (!disposed) {
        timer = setTimeout(poll, 750);
      }
    };
    void poll();
    return () => { disposed = true; clearTimeout(timer); window.removeEventListener("miria-closing", close); };
  }, []);

  return <>
    <App backendReady={ready} closing={closing} />
    {error && <div className="desktop-error" role="alert">{error} <button onClick={() => void openBackendLog()}>Open log</button></div>}
  </>;
}
