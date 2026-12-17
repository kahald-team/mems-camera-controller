import { ChevronDown, TriangleAlert } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ButtonGroup } from "@/components/ui/button-group";
import {
  Dialog as DialogRoot,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle
} from "@/components/ui/dialog";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch as SwitchControl } from "@/components/ui/switch";
import { cn } from "@/lib/utils";

export type Tone = "ok" | "warn" | "error" | "off" | "rec";

export function StatusChip({ tone, children, title }: { tone: Tone; children: ReactNode; title?: string }) {
  return (
    <Badge variant="outline" className="chip" title={title}>
      <span className={`chip-dot ${tone}`} aria-hidden="true" />
      {children}
    </Badge>
  );
}

/** Status message that needs attention, such as a held stage or a locked control. */
export function Notice({ children }: { children: ReactNode }) {
  return (
    <Alert role="status" className="notice">
      <TriangleAlert aria-hidden="true" />
      <AlertDescription>{children}</AlertDescription>
    </Alert>
  );
}

/** Title-bar status chip that opens a small panel of quick controls. */
export function StatusMenu({ tone, label, title, onOpenChange, children }: {
  tone: Tone;
  label: ReactNode;
  title?: string;
  onOpenChange?: (open: boolean) => void;
  children: (close: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const changeOpen = (next: boolean) => {
    setOpen(next);
    onOpenChange?.(next);
  };

  return (
    <Popover open={open} onOpenChange={changeOpen}>
      <PopoverTrigger asChild>
        <Button type="button" variant="outline" size="sm" className="chip chip-trigger" title={title}>
          <span className={`chip-dot ${tone}`} aria-hidden="true" />
          {label}
          <ChevronDown className="chip-chevron" aria-hidden="true" />
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="status-menu">
        {children(() => changeOpen(false))}
      </PopoverContent>
    </Popover>
  );
}

export function Switch({ checked, onChange, label, disabled, size }: {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: string;
  disabled?: boolean;
  size?: "sm" | "default";
}) {
  return <SwitchControl checked={checked} onCheckedChange={onChange} aria-label={label} disabled={disabled} size={size} />;
}

/** Single choice as a joined button group; the chosen button is filled. */
export function Segmented<T extends string>({ value, options, onChange, label, disabled, itemClassName }: {
  value: T;
  options: Array<{ value: T; label: string }>;
  onChange: (next: T) => void;
  label: string;
  disabled?: boolean;
  itemClassName?: string;
}) {
  return (
    <ButtonGroup className="segmented" aria-label={label}>
      {options.map((option) => (
        <Button
          key={option.value}
          type="button"
          variant={option.value === value ? "default" : "outline"}
          className={cn("px-3", itemClassName)}
          aria-pressed={option.value === value}
          disabled={disabled}
          onClick={() => onChange(option.value)}
        >
          {option.label}
        </Button>
      ))}
    </ButtonGroup>
  );
}

export type SelectOption = { value: string; label: ReactNode; disabled?: boolean };

// Radix Select reserves "" for "no selection", so an empty option value is mapped to a sentinel.
const EMPTY_OPTION = "__empty__";

export function SelectField({ value, options, onValueChange, disabled, className, label }: {
  value: string;
  options: SelectOption[];
  onValueChange: (next: string) => void;
  disabled?: boolean;
  className?: string;
  label?: string;
}) {
  return (
    <Select
      value={value === "" ? EMPTY_OPTION : value}
      onValueChange={(next) => onValueChange(next === EMPTY_OPTION ? "" : next)}
      disabled={disabled}
    >
      <SelectTrigger className={cn("select", className)} aria-label={label}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent position="popper" align="start" className="max-w-[min(32rem,var(--radix-select-content-available-width))]">
        {options.map((option) => (
          <SelectItem key={option.value} value={option.value === "" ? EMPTY_OPTION : option.value} disabled={option.disabled}>
            {option.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

export function SectionHeading({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="section-heading">
      <h2>{children}</h2>
      {action}
    </div>
  );
}

/** A section the user can fold away; the choice is kept after a restart. Folding only hides the content, so work inside it continues. */
export function CollapsibleSection({ title, id, defaultOpen = true, className = "", children }: {
  title: ReactNode;
  id: string;
  defaultOpen?: boolean;
  className?: string;
  children: ReactNode;
}) {
  const storageKey = `section-${id}`;
  const [open, setOpen] = useState(() => {
    const saved = localStorage.getItem(storageKey);
    return saved ? saved === "open" : defaultOpen;
  });
  function toggle() {
    localStorage.setItem(storageKey, open ? "closed" : "open");
    setOpen(!open);
  }
  return (
    <>
      <div className="section-heading">
        <h2>
          <button type="button" className="section-toggle" aria-expanded={open} aria-controls={storageKey} onClick={toggle}>
            {title}<ChevronDown size={16} aria-hidden="true" />
          </button>
        </h2>
      </div>
      <div id={storageKey} className={`section-content ${className}`} hidden={!open}>{children}</div>
    </>
  );
}

/** One settings row: icon, title + description, trailing control. */
export function SettingRow({ icon, title, description, children, className = "" }: {
  icon?: ReactNode;
  title: ReactNode;
  description?: ReactNode;
  children?: ReactNode;
  className?: string;
}) {
  return (
    <div className={`card setting-row ${className}`}>
      {icon && <span className="setting-icon" aria-hidden="true">{icon}</span>}
      <div className="setting-text">
        <span>{title}</span>
        {description && <small>{description}</small>}
      </div>
      {children && <div className="setting-control">{children}</div>}
    </div>
  );
}

export function Dialog({ title, icon, onClose, children, footer, wide = false, closeDisabled = false }: {
  labelId?: string;
  title: ReactNode;
  icon?: ReactNode;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
  closeDisabled?: boolean;
}) {
  // Callers mount the dialog only while it is open.
  return (
    <DialogRoot open onOpenChange={(open) => !open && !closeDisabled && onClose()}>
      <DialogContent
        showCloseButton={!closeDisabled}
        aria-describedby={undefined}
        className={cn("max-h-[calc(100vh-2rem)] grid-cols-[minmax(0,1fr)] grid-rows-[auto_minmax(0,1fr)_auto] p-6", wide ? "sm:max-w-3xl" : "sm:max-w-md")}
      >
        <DialogHeader className="flex-row items-center gap-3 pr-8">
          {icon && <span className="dialog-icon" aria-hidden="true">{icon}</span>}
          <DialogTitle className="text-lg font-semibold">{title}</DialogTitle>
        </DialogHeader>
        <div className="flex min-h-0 flex-col gap-4">{children}</div>
        {footer && <DialogFooter className="-mx-6 -mb-6 px-6 py-4">{footer}</DialogFooter>}
      </DialogContent>
    </DialogRoot>
  );
}

export type LogEntry = {
  id: number;
  text: string;
  tone: "tx" | "info" | "warn" | "error" | "pc";
};

export function SerialLog({ logs, className = "" }: { logs: LogEntry[]; className?: string }) {
  const listRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const list = listRef.current;
    if (list) list.scrollTop = list.scrollHeight;
  }, [logs]);

  return (
    <div className={`log-list scroll ${className}`} ref={listRef} role="log" aria-live="off">
      {logs.length === 0 && <div className="log-empty">No serial traffic yet.</div>}
      {logs.map((line) => (
        <div key={line.id} className={`log-line ${line.tone}`}>{line.text}</div>
      ))}
    </div>
  );
}
