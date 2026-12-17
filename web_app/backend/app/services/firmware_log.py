from __future__ import annotations

import re
from typing import Any


LOG_RE = re.compile(r"^\[(?P<level>[A-Z]+)\] \[(?P<scope>[A-Z]+(?::[XYZ])?)\] t_ms=(?P<t_ms>\d+) (?P<body>.*)$")
TOKEN_RE = re.compile(r"(?P<key>[A-Za-z0-9_]+)=(?P<value>\"[^\"]*\"|\S+)")


def _coerce_value(value: str) -> str | int | float:
    if value.startswith('"') and value.endswith('"'):
        return value[1:-1]
    try:
        if "." in value:
            return float(value)
        return int(value)
    except ValueError:
        return value


def parse_firmware_log(line: str) -> dict[str, Any]:
    match = LOG_RE.match(line.strip())
    if not match:
        return {
            "type": "serial_line",
            "raw": line,
            "parsed": False,
        }

    body = match.group("body").strip()
    event, _, remainder = body.partition(" ")
    fields = {
        item.group("key"): _coerce_value(item.group("value"))
        for item in TOKEN_RE.finditer(remainder)
    }
    scope = match.group("scope")
    axis = scope.split(":", 1)[1] if scope.startswith("AXIS:") else None
    return {
        "type": "firmware_log",
        "raw": line,
        "parsed": True,
        "level": match.group("level"),
        "scope": scope,
        "axis": axis,
        "firmware_ms": int(match.group("t_ms")),
        "event": event,
        "fields": fields,
    }
