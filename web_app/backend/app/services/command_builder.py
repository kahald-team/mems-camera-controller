from __future__ import annotations

VALID_MICROSTEPS = {1, 2, 4, 8, 16, 32, 64, 128, 256}
VALID_AXES = {"X", "Y", "Z"}


def normalize_axes(axes: str) -> str:
    cleaned = axes.strip().upper()
    if cleaned == "ALL":
        return "XYZ"
    seen: set[str] = set()
    for char in cleaned:
        if char not in VALID_AXES or char in seen:
            raise ValueError("axes must be a unique combination of X, Y, Z, or ALL")
        seen.add(char)
    if not seen:
        raise ValueError("axes must not be empty")
    return "".join(axis for axis in "XYZ" if axis in seen)


def build_axis_value_command(command: str, values: dict[str, int | float], include_zero: bool = False) -> str:
    parts: list[str] = [command.upper()]
    invalid_axes = sorted(set(values) - VALID_AXES)
    if invalid_axes:
        raise ValueError(f"invalid axis keys: {','.join(invalid_axes)}")
    for axis in "XYZ":
        if axis in values and (include_zero or values[axis] != 0):
            parts.extend([axis, str(values[axis])])
    if len(parts) == 1:
        raise ValueError("at least one axis value is required")
    return " ".join(parts)


def build_speed_command(values: dict[str, int | float]) -> str:
    return build_axis_value_command("SPEED", values)


def validate_microsteps(value: int) -> None:
    if value not in VALID_MICROSTEPS:
        raise ValueError("microsteps must be one of 1,2,4,8,16,32,64,128,256")
