from __future__ import annotations

from threading import Lock

from app.models import ManualMotionPreset, ManualMotionPresetRequest


class ManualMotionPresetService:
    def __init__(self) -> None:
        self._lock = Lock()
        self._preset = ManualMotionPreset()

    def state(self) -> ManualMotionPreset:
        with self._lock:
            return self._preset

    def update(self, patch: ManualMotionPresetRequest) -> ManualMotionPreset:
        updates = patch.model_dump(exclude_none=True)
        with self._lock:
            self._preset = self._preset.model_copy(update=updates)
            return self._preset


manual_motion_preset_service = ManualMotionPresetService()
