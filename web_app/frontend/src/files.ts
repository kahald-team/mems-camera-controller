export type SaveFilePickerOptions = {
  suggestedName?: string;
  types?: Array<{
    description: string;
    accept: Record<string, string[]>;
  }>;
};

type SaveFileWritable = {
  write: (data: Blob) => Promise<void>;
  close: () => Promise<void>;
};

export type SaveFileHandle = {
  createWritable: () => Promise<SaveFileWritable>;
  /** Set by the desktop app; a browser hides the real path. */
  path?: string;
  openFolder?: () => Promise<unknown>;
  moveRecording?: (recording: string) => Promise<void>;
};

export type DirectoryHandle = {
  path?: string;
  openFolder?: () => Promise<unknown>;
  getFileHandle: (name: string, options?: { create?: boolean }) => Promise<SaveFileHandle>;
};

export type SaveFilePickerWindow = Window & {
  showSaveFilePicker?: (options?: SaveFilePickerOptions) => Promise<SaveFileHandle>;
  showDirectoryPicker?: (options?: { mode?: "read" | "readwrite" }) => Promise<DirectoryHandle>;
};

export async function writeBlobToFile(handle: SaveFileHandle, data: Blob) {
  const writable = await handle.createWritable();
  await writable.write(data);
  await writable.close();
}

export async function writeBlobToDirectory(directory: DirectoryHandle, fileName: string, data: Blob) {
  await writeBlobToFile(await directory.getFileHandle(fileName, { create: true }), data);
}

/** The user closed the dialog without choosing. */
export function isCanceled(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}
