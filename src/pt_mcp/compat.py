"""Packet Tracer version compatibility assessment."""

from __future__ import annotations

import re
from typing import Any

MIN_SUPPORTED = (8, 2)
TESTED = (9, 0, 1)


def parse_version(value: str | None) -> tuple[int, ...] | None:
    if not value:
        return None
    match = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", str(value))
    if not match:
        return None
    parts = [int(match.group(1)), int(match.group(2))]
    if match.group(3) is not None:
        parts.append(int(match.group(3)))
    return tuple(parts)


def assess_pt_version(value: str | None) -> dict[str, Any]:
    """Classify a PT version without blocking the call.

    The extension performs capability detection at runtime; this is a
    diagnostic for the agent and the user, not a hard gate.
    """
    parsed = parse_version(value)
    result: dict[str, Any] = {
        "min_supported": ".".join(str(x) for x in MIN_SUPPORTED),
        "tested": ".".join(str(x) for x in TESTED),
        "status": "unknown",
    }
    if parsed is None:
        result["warning"] = "Packet Tracer version could not be parsed"
        return result

    major, minor = parsed[0], parsed[1]
    if (major, minor) < MIN_SUPPORTED:
        result["status"] = "unsupported"
        result["warning"] = (
            f"Packet Tracer {value} is older than the supported minimum 8.2; "
            "some IPC methods may be missing."
        )
    elif parsed[:3] == TESTED:
        result["status"] = "tested"
    elif (major, minor) == MIN_SUPPORTED:
        result["status"] = "compatible"
        result["warning"] = (
            "PT 8.2 is within the supported range but is not the primary test target"
        )
    elif parsed > TESTED:
        result["status"] = "newer_untested"
        result["warning"] = (
            f"Packet Tracer {value} is newer than the tested {TESTED}; "
            "verify tool behavior and capability flags."
        )
    else:
        result["status"] = "compatible"
    return result
