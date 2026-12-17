"""Persistent position bookmark. Called under SerialService.control.cv."""
from __future__ import annotations

from datetime import datetime, timezone
import math
from pathlib import Path

from pydantic import BaseModel, ConfigDict, field_validator


class SavedPosition(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    version: int = 1
    axis_mm: dict[str, float]
    steps_per_mm: dict[str, float]
    saved_at: str

    @field_validator('version')
    @classmethod
    def valid_version(cls, value):
        if value != 1:
            raise ValueError('Unsupported saved position version')
        return value

    @field_validator('axis_mm', 'steps_per_mm')
    @classmethod
    def valid_axes(cls, values, info):
        if set(values) != set('XYZ') or any(not math.isfinite(v) or v < 0 for v in values.values()):
            raise ValueError('Expected finite, nonnegative XYZ values')
        if info.field_name == 'steps_per_mm' and any(v <= 0 for v in values.values()):
            raise ValueError('Step scales must be positive')
        return values


class SavedPositionStore:
    def __init__(self, path: Path):
        self.path = path
        self.saved = None
        self.error = None
        try:
            if path.exists():
                self.saved = SavedPosition.model_validate_json(path.read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            self.error = f'Cannot read saved position: {exc}'

    def save(self, sample, coordinates):
        saved = SavedPosition(
            axis_mm=coordinates,
            steps_per_mm={a: float(sample['steps_per_mm'][i]) for i, a in enumerate('XYZ')},
            saved_at=datetime.now(timezone.utc).isoformat(),
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix('.tmp')
        temporary.write_text(saved.model_dump_json(indent=2), encoding='utf-8')
        temporary.replace(self.path)
        self.saved = saved
        self.error = None
        return saved
