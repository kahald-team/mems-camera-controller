"""Writable desktop data paths; preserve legacy paths outside desktop mode."""
import os
from pathlib import Path


def data_path(name: str, fallback: Path) -> Path:
    root = os.environ.get("MIRIA_DESKTOP_DATA")
    return Path(root) / name if root else fallback


def settings_path() -> Path:
    return Path(os.environ["MIRIA_SETTINGS_DIR"]) if os.environ.get("MIRIA_SETTINGS_DIR") else Path(os.environ.get("LOCALAPPDATA", Path.home()/".local/share"))/"MIRIA"
