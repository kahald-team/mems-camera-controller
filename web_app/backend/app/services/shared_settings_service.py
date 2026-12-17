from __future__ import annotations

import json
from pathlib import Path
from threading import Lock
from typing import Any

from app.models import CaptureSettings, CaptureSettingsRequest
from app.runtime_paths import settings_path


class CaptureSettingsService:
    """Shared capture settings; only the output resolution survives a restart."""

    def __init__(self, path: Path | None = None) -> None:
        self._lock = Lock()
        self._path = path
        self._settings = CaptureSettings()
        if path is not None:
            try:
                saved = json.loads(path.read_text(encoding="utf-8"))
                self._settings = CaptureSettings(output_width=saved["output_width"])
            except (OSError, ValueError, KeyError, TypeError):
                pass  # Missing or damaged file: keep the full resolution.

    def state(self) -> CaptureSettings:
        with self._lock:
            return self._settings

    def update(self, patch: CaptureSettingsRequest) -> CaptureSettings:
        updates = patch.model_dump(exclude_none=True)
        with self._lock:
            self._settings = self._settings.model_copy(update=updates)
            if self._path is not None and "output_width" in updates:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                self._path.write_text(json.dumps({"output_width": self._settings.output_width}), encoding="utf-8")
            return self._settings


capture_settings_service = CaptureSettingsService(settings_path() / "capture.json")
