"""Local bridge to the Packet Tracer Script Module.

Two channels share one JSON protocol:

* WebSocket (preferred, low latency), hosted on 127.0.0.1.
* File mailbox (fallback, works when the extension window is closed).

The MCP Server is always the request origin; the extension answers. The
mailbox uses plain JSON rather than executable JavaScript so the bridge has
no arbitrary-code-execution surface.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import time
import uuid
from pathlib import Path
from typing import Any

from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed

from .config import Settings
from .errors import PTError

LOG = logging.getLogger(__name__)

PROTOCOL_VERSION = 1
MAX_FRAME_BYTES = 16 * 1024 * 1024


class Bridge:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.port: int | None = None
        self._server: Any = None
        self._ws: ServerConnection | None = None
        self._pending_ws: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._send_lock = asyncio.Lock()
        self._stopping = False
        self.peer_info: dict[str, Any] = {}

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    async def start(self) -> None:
        self.settings.mailbox_dir.mkdir(parents=True, exist_ok=True)
        requested = self.settings.requested_port
        for port in range(requested, min(requested + 10, 65536)):
            try:
                self._server = await serve(
                    self._handle_connection,
                    "127.0.0.1",
                    port,
                    max_size=MAX_FRAME_BYTES,
                    ping_interval=20,
                    ping_timeout=20,
                )
                self.port = port
                break
            except OSError as exc:
                LOG.debug("Bridge port %s unavailable: %s", port, exc)
        if self._server is None:
            LOG.warning(
                "No WebSocket port available on 127.0.0.1:%s; using the file mailbox only",
                requested,
            )
        self.settings.write_bridge_config(self.port)
        LOG.info(
            "Packet Tracer MCP bridge ready: ws=%s mailbox=%s",
            f"127.0.0.1:{self.port}" if self.port else "unavailable",
            self.settings.mailbox_dir,
        )

    async def stop(self) -> None:
        self._stopping = True
        await self._drop_ws()
        if self._server is not None:
            self._server.close()
            try:
                await self._server.wait_closed()
            except Exception:  # pragma: no cover - defensive shutdown
                LOG.debug("Error while closing bridge server", exc_info=True)
            self._server = None
        LOG.info("Packet Tracer MCP bridge stopped")

    # ------------------------------------------------------------------
    # WebSocket channel
    # ------------------------------------------------------------------
    async def _handle_connection(self, ws: ServerConnection) -> None:
        try:
            first = await asyncio.wait_for(ws.recv(), timeout=2.0)
            hello = json.loads(first)
            if hello.get("type") != "hello":
                await ws.close(code=1008, reason="hello required")
                return
            if int(hello.get("v") or 0) != PROTOCOL_VERSION:
                LOG.warning("Rejected extension with protocol %r", hello.get("v"))
                await ws.close(code=1002, reason="protocol mismatch")
                return
            token = str(hello.get("token") or "")
            if not hmac.compare_digest(token, self.settings.token):
                LOG.warning("Rejected PT extension WebSocket: bad token")
                await ws.close(code=1008, reason="auth failed")
                return
            request = getattr(ws, "request", None)
            origin = request.headers.get("Origin") if request is not None else None
            if origin and origin not in {
                "null",
                "file://",
                "this-sm://",
                "http://127.0.0.1",
                "http://localhost",
            }:
                LOG.info("PT extension connected with Origin=%r", origin)

            if self._ws is not None and self._ws is not ws:
                await self._drop_ws()
            self._ws = ws
            self.peer_info = {
                "protocol": hello.get("v"),
                "pt_version": hello.get("pt_version"),
                "extension_version": hello.get("extension_version"),
                "capabilities": hello.get("capabilities") or [],
                "privileges": hello.get("privileges") or [],
            }
            await ws.send(
                json.dumps(
                    {
                        "v": PROTOCOL_VERSION,
                        "type": "hello_ack",
                        "server_version": _server_version(),
                    }
                )
            )
            LOG.info(
                "PT extension connected (pt=%s extension=%s)",
                hello.get("pt_version"),
                hello.get("extension_version"),
            )
            async for raw in ws:
                try:
                    message = json.loads(raw)
                except ValueError:
                    LOG.warning("Ignoring malformed bridge frame")
                    continue
                if message.get("type") == "response":
                    request_id = str(message.get("id") or "")
                    future = self._pending_ws.pop(request_id, None)
                    if future is not None and not future.done():
                        future.set_result(message)
                elif message.get("type") == "ping":
                    await ws.send(json.dumps({"v": 1, "type": "pong"}))
        except (TimeoutError, ConnectionClosed):
            pass
        except Exception:
            LOG.warning("PT extension WebSocket failed", exc_info=True)
        finally:
            if self._ws is ws:
                await self._drop_ws()

    async def _drop_ws(self) -> None:
        ws = self._ws
        self._ws = None
        pending = list(self._pending_ws.values())
        self._pending_ws.clear()
        for future in pending:
            if not future.done():
                future.set_exception(
                    PTError(
                        "BRIDGE_DISCONNECTED",
                        "Packet Tracer extension disconnected",
                        hint="Reopen Extensions > Packet Tracer MCP Bridge in Packet Tracer",
                    )
                )
        if ws is not None:
            try:
                await ws.close()
            except Exception:
                LOG.debug("Error closing extension socket", exc_info=True)

    @property
    def ws_connected(self) -> bool:
        return self._ws is not None

    async def _call_ws(
        self, method: str, params: dict[str, Any], timeout: float
    ) -> dict[str, Any]:
        ws = self._ws
        if ws is None:
            raise PTError("BRIDGE_DISCONNECTED", "Packet Tracer extension is not connected")
        request_id = uuid.uuid4().hex
        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending_ws[request_id] = future
        payload = {
            "v": PROTOCOL_VERSION,
            "id": request_id,
            "type": "request",
            "method": method,
            "params": params,
            "deadline_ms": int(timeout * 1000),
        }
        try:
            async with self._send_lock:
                await ws.send(json.dumps(payload, ensure_ascii=False))
            message = await asyncio.wait_for(future, timeout=timeout)
            return self._unwrap(message)
        except ConnectionClosed as exc:
            self._pending_ws.pop(request_id, None)
            await self._drop_ws()
            raise PTError(
                "BRIDGE_DISCONNECTED",
                "Packet Tracer extension disconnected during the request",
                hint="Reopen Extensions > Packet Tracer MCP Bridge in Packet Tracer",
            ) from exc
        except TimeoutError as exc:
            self._pending_ws.pop(request_id, None)
            await self._drop_ws()
            raise PTError(
                "TIMEOUT",
                f"Packet Tracer did not answer {method} within {timeout:.1f}s",
                hint="Check whether Packet Tracer is busy or the extension window is open",
            ) from exc
        finally:
            self._pending_ws.pop(request_id, None)

    # ------------------------------------------------------------------
    # File mailbox channel
    # ------------------------------------------------------------------
    def mailbox_alive(self, max_age: float = 15.0) -> bool:
        alive = self.settings.mailbox_dir / "alive.txt"
        try:
            return (time.time() - alive.stat().st_mtime) <= max_age
        except OSError:
            return False

    @property
    def channel(self) -> str:
        if self.ws_connected:
            return "websocket"
        if self.mailbox_alive():
            return "mailbox"
        return "disconnected"

    async def _call_mailbox(
        self, method: str, params: dict[str, Any], timeout: float
    ) -> dict[str, Any]:
        mailbox = self.settings.mailbox_dir
        mailbox.mkdir(parents=True, exist_ok=True)
        request_id = uuid.uuid4().hex
        request_path = mailbox / f"req_{request_id}.json"
        response_path = mailbox / f"res_{request_id}.json"
        request = {
            "v": PROTOCOL_VERSION,
            "id": request_id,
            "type": "request",
            "method": method,
            "params": params,
            "token": self.settings.token,
        }
        await asyncio.to_thread(_write_json_atomic, request_path, request)

        deadline = time.monotonic() + timeout
        delay = 0.1
        while time.monotonic() < deadline:
            if response_path.exists():
                try:
                    raw = await asyncio.to_thread(response_path.read_text, "utf-8")
                    await asyncio.to_thread(_unlink_quiet, response_path)
                    message = json.loads(raw)
                except (OSError, ValueError):
                    await asyncio.sleep(0.05)
                    continue
                return self._unwrap(message)
            await asyncio.sleep(delay)
            delay = min(delay * 1.4, 0.5)

        raise PTError(
            "TIMEOUT",
            f"Packet Tracer extension did not answer {method} via the file mailbox",
            hint=(
                "Install/enable the PT Script Module and keep Packet Tracer open. "
                f"Mailbox: {mailbox}"
            ),
        )

    # ------------------------------------------------------------------
    # Shared helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _unwrap(message: dict[str, Any]) -> dict[str, Any]:
        if message.get("ok") is True:
            data = message.get("data")
            return data if isinstance(data, dict) else {"value": data}
        raise PTError.from_payload(message.get("error"))

    async def call(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        timeout: float | None = None,
        idempotent: bool = False,
    ) -> dict[str, Any]:
        payload = params or {}
        effective_timeout = timeout or self.settings.request_timeout
        if self.ws_connected:
            try:
                return await self._call_ws(method, payload, effective_timeout)
            except PTError as exc:
                if exc.code in {"BRIDGE_DISCONNECTED", "TIMEOUT"} and idempotent:
                    LOG.info("Falling back to mailbox after WebSocket error: %s", exc.code)
                else:
                    raise
        mailbox_timeout = effective_timeout if self.mailbox_alive() else min(effective_timeout, 5.0)
        return await self._call_mailbox(method, payload, mailbox_timeout)


def _server_version() -> str:
    from . import __version__

    return __version__


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _unlink_quiet(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass
