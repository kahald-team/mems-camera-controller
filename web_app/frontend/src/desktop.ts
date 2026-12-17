import { invoke, isTauri } from "@tauri-apps/api/core";

export const desktop = isTauri();
export type BackendStatus = { phase: string; base_url: string | null; error: string | null; log_path: string };
export const getBackendStatus = () => invoke<BackendStatus>("backend_status");
export const launchBackend = () => invoke("launch_backend");
export const openBackendLog = () => invoke("open_backend_log");
export const openWebsite = () => desktop ? invoke("open_website") : Promise.resolve(window.open("https://kahald.com", "_blank", "noopener"));
export const setDesktopActivity = (busy: boolean) => desktop ? invoke("set_activity", { busy }) : Promise.resolve();
export const recordStartupPhase = (phase: string) => desktop ? invoke("startup_phase", { phase }) : Promise.resolve();

type Grant = { id: string; name: string; path: string; directory: boolean };
type PickerOptions = { suggestedName?: string };

function fileHandle(grant: Grant) {
  return {
    kind: "file" as const, name: grant.name, path: grant.path,
    openFolder: () => invoke<void>("open_folder", { id: grant.id }),
    async createWritable() {
      return {
        async write(data: Blob) {
          await invoke("write_file", new Uint8Array(await data.arrayBuffer()), { headers: { "x-file-grant": grant.id } });
        },
        async close() { /* each native write is completed before returning */ }
      };
    },
    /** Full-size recordings reach gigabytes, so Rust moves the file without loading it here. */
    moveRecording: (recording: string) => invoke<void>("save_recording", { id: grant.id, recording })
  };
}

function directoryHandle(grant: Grant): {
  kind: "directory"; name: string; path: string;
  openFolder: () => Promise<void>;
  getFileHandle: (name: string) => Promise<ReturnType<typeof fileHandle>>;
} {
  return {
    kind: "directory", name: grant.name, path: grant.path,
    openFolder: () => invoke<void>("open_folder", { id: grant.id }),
    async getFileHandle(name: string) {
      return fileHandle(await invoke<Grant>("child_file", { id: grant.id, name }));
    }
  };
}

export function installDesktopFilePickers() {
  if (!desktop) return;
  // Keep the existing capture/recording workflows with native Windows dialogs.
  Object.defineProperty(window, "showSaveFilePicker", { configurable: true, value: async (options?: PickerOptions) => {
    const selected = await invoke<Grant | null>("pick_path", { directory: false, suggestedName: options?.suggestedName ?? null });
    if (!selected) throw new DOMException("Canceled", "AbortError");
    return fileHandle(selected);
  }});
  Object.defineProperty(window, "showDirectoryPicker", { configurable: true, value: async () => {
    const selected = await invoke<Grant | null>("pick_path", { directory: true, suggestedName: null });
    if (!selected) throw new DOMException("Canceled", "AbortError");
    return directoryHandle(selected);
  }});
  // WebView download links also use a native save dialog (including Blob videos).
  document.addEventListener("click", (event) => {
    const anchor = (event.target as Element | null)?.closest<HTMLAnchorElement>("a[download]");
    if (!anchor) return;
    event.preventDefault();
    const url = anchor.href;
    void (async () => {
      const selected = await invoke<Grant | null>("pick_path", { directory: false, suggestedName: anchor.download || "result" });
      if (!selected) return;
      const response = await fetch(url);
      if (!response.ok) throw new Error(`Download failed: ${response.status}`);
      const writable = await fileHandle(selected).createWritable();
      await writable.write(await response.blob());
    })().catch(error => window.alert(`Could not save file: ${String(error)}`));
  }, true);
}
