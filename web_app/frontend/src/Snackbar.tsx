import { CircleAlert, CircleCheck, FolderOpen, Info, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";

type SnackTone = "success" | "info" | "error";

export interface SnackMessage {
  /** A newer message with the same topic replaces the older one. */
  topic: string;
  tone: SnackTone;
  title: string;
  detail?: string;
  /** Saved file or folder. */
  path?: string;
  openFolder?: () => Promise<unknown>;
}

type Snack = SnackMessage & { id: number };

/** Errors stay until they are closed. */
const VISIBLE_MS: Record<SnackTone, number | null> = { success: 10_000, info: 5_000, error: null };
const ICONS = { success: CircleCheck, info: Info, error: CircleAlert };

export function useSnackbar() {
  const [snacks, setSnacks] = useState<Snack[]>([]);
  const nextId = useRef(0);
  const notify = useCallback((message: SnackMessage) => {
    const snack = { ...message, id: nextId.current++ };
    setSnacks((current) => [...current.filter((item) => item.topic !== message.topic), snack]);
  }, []);
  const dismiss = useCallback((id: number) => setSnacks((current) => current.filter((item) => item.id !== id)), []);
  return { snacks, notify, dismiss };
}

function SnackItem({ snack, onClose, onOpenFailed }: { snack: Snack; onClose: (id: number) => void; onOpenFailed: (error: unknown) => void }) {
  const [held, setHeld] = useState(false);
  const Icon = ICONS[snack.tone];
  const visibleMs = VISIBLE_MS[snack.tone];
  useEffect(() => {
    if (held || visibleMs === null) return;
    const timer = window.setTimeout(() => onClose(snack.id), visibleMs);
    return () => window.clearTimeout(timer);
  }, [held, visibleMs, snack.id, onClose]);

  return (
    <div
      className={`snack ${snack.tone}`}
      role={snack.tone === "error" ? "alert" : "status"}
      onMouseEnter={() => setHeld(true)}
      onMouseLeave={() => setHeld(false)}
    >
      <Icon size={18} className="snack-icon" aria-hidden="true" />
      <div className="snack-text">
        <strong>{snack.title}</strong>
        {snack.detail && <span>{snack.detail}</span>}
        {snack.path && <span className="snack-path">{snack.path}</span>}
      </div>
      {snack.openFolder && (
        <Button type="button" variant="ghost" size="icon-sm" aria-label="Open folder" title="Open folder"
          onClick={() => { snack.openFolder?.().catch(onOpenFailed); }}>
          <FolderOpen size={16} />
        </Button>
      )}
      <Button type="button" variant="ghost" size="icon-sm" aria-label="Close notification" title="Close" onClick={() => onClose(snack.id)}>
        <X size={15} />
      </Button>
    </div>
  );
}

export function SnackbarStack({ snacks, onClose, onOpenFailed }: { snacks: Snack[]; onClose: (id: number) => void; onOpenFailed: (error: unknown) => void }) {
  return (
    <div className="snack-stack" role="region" aria-label="Notifications">
      {snacks.map((snack) => <SnackItem key={snack.id} snack={snack} onClose={onClose} onOpenFailed={onOpenFailed} />)}
    </div>
  );
}
