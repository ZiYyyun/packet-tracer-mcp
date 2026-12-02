"""Local configuration and bridge discovery for Packet Tracer MCP."""

from __future__ import annotations

import json
import logging
import os
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path

LOG = logging.getLogger(__name__)

APP_DIR_NAME = "pt-mcp"
BRIDGE_FILE_NAME = "bridge.json"


def default_config_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA")
        if base:
            return Path(base) / APP_DIR_NAME
    xdg = os.environ.get("XDG_STATE_HOME")
    if xdg:
        return Path(xdg) / APP_DIR_NAME
    return Path.home() / ".local" / "state" / APP_DIR_NAME


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


@dataclass(slots=True)
class Settings:
    """Runtime settings shared by the server, bridge and tools."""

    config_dir: Path
    token: str
    requested_port: int = 7531
    log_level: str = "INFO"
    fake: bool = False
    allowed_roots: tuple[Path, ...] = field(default_factory=tuple)
    request_timeout: float = 30.0

    @property
    def bridge_file(self) -> Path:
        return self.config_dir / BRIDGE_FILE_NAME

    @property
    def mailbox_dir(self) -> Path:
        return self.config_dir / "bridge"

    @classmethod
    def load(cls) -> Settings:
        config_dir = Path(
            os.environ.get("PT_MCP_CONFIG_DIR") or default_config_dir()
        ).expanduser()
        config_dir.mkdir(parents=True, exist_ok=True)

        existing = _read_json(config_dir / BRIDGE_FILE_NAME)
        token = os.environ.get("PT_MCP_TOKEN") or str(existing.get("token") or "")
        if not token:
            token = secrets.token_urlsafe(32)

        raw_roots = os.environ.get("PT_MCP_ALLOWED_ROOTS", "")
        if raw_roots:
            roots = tuple(
                Path(item).expanduser().resolve()
                for item in raw_roots.split(os.pathsep)
                if item.strip()
            )
        else:
            roots = (Path.home().resolve(),)

        try:
            requested_port = int(os.environ.get("PT_MCP_PORT", "7531"))
        except ValueError:
            requested_port = 7531
        if not (1 <= requested_port <= 65535):
            requested_port = 7531

        return cls(
            config_dir=config_dir,
            token=token,
            requested_port=requested_port,
            log_level=os.environ.get("PT_MCP_LOG_LEVEL", "INFO").upper(),
            fake=os.environ.get("PT_MCP_FAKE", "").lower() in {"1", "true", "yes"},
            allowed_roots=roots,
            request_timeout=float(os.environ.get("PT_MCP_TIMEOUT", "30")),
        )

    def write_bridge_config(self, port: int | None) -> Path:
        """Write the discovery file read by the PT extension.

        The extension reads the token, WebSocket port and mailbox directory
        from this file. The mailbox keeps working even if the WebView cannot
        connect, so a missing port is not fatal.
        """
        payload = {
            "version": 1,
            "token": self.token,
            "port": port or 0,
            "mailbox": str(self.mailbox_dir).replace("\\", "/"),
            "pid": os.getpid(),
            "started_at": time.time(),
        }
        path = self.bridge_file
        _atomic_write(path, json.dumps(payload, ensure_ascii=False, indent=2))
        self.mailbox_dir.mkdir(parents=True, exist_ok=True)
        LOG.info("Bridge discovery file: %s", path)
        return path

    def is_allowed_path(self, path: Path) -> bool:
        candidate = path.expanduser().resolve()
        for root in self.allowed_roots:
            try:
                candidate.relative_to(root)
                return True
            except ValueError:
                continue
        return False
