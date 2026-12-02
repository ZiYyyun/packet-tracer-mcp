"""Error model shared by the bridge, adapter and MCP tools."""

from __future__ import annotations

from typing import Any


class PTError(Exception):
    """An error that can be returned to an MCP client without leaking internals."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        recoverable: bool = True,
        hint: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.recoverable = recoverable
        self.hint = hint
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "code": self.code,
            "message": self.message,
            "recoverable": self.recoverable,
        }
        if self.hint:
            payload["hint"] = self.hint
        if self.details:
            payload["details"] = self.details
        return payload

    @classmethod
    def from_payload(cls, payload: dict[str, Any] | None) -> PTError:
        data = payload or {}
        return cls(
            str(data.get("code") or "INTERNAL"),
            str(data.get("message") or "Unknown Packet Tracer error"),
            recoverable=bool(data.get("recoverable", True)),
            hint=data.get("hint"),
            details=data.get("details") if isinstance(data.get("details"), dict) else {},
        )


def internal_error(message: str = "Unexpected server error") -> PTError:
    return PTError("INTERNAL", message, recoverable=True)
