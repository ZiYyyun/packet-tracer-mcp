from __future__ import annotations

import asyncio
import json
import socket
from pathlib import Path

import pytest
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from pt_mcp.bridge import Bridge
from pt_mcp.config import Settings


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def make_settings(tmp_path: Path, port: int) -> Settings:
    return Settings(
        config_dir=tmp_path,
        token="ws-token",
        requested_port=port,
        fake=False,
        allowed_roots=(tmp_path,),
    )


@pytest.mark.asyncio
async def test_websocket_handshake_and_request(tmp_path: Path) -> None:
    port = free_port()
    settings = make_settings(tmp_path, port)
    bridge = Bridge(settings)
    await bridge.start()
    assert bridge.port == port

    try:
        async with connect(f"ws://127.0.0.1:{port}/ws") as ws:
            await ws.send(
                json.dumps(
                    {
                        "v": 1,
                        "type": "hello",
                        "token": settings.token,
                        "pt_version": "9.0.1",
                        "extension_version": "0.1.0",
                        "capabilities": ["topology.read"],
                    }
                )
            )
            ack = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
            assert ack["type"] == "hello_ack"

            async def respond() -> None:
                request = json.loads(await asyncio.wait_for(ws.recv(), timeout=2))
                assert request["method"] == "system.status"
                await ws.send(
                    json.dumps(
                        {
                            "v": 1,
                            "id": request["id"],
                            "type": "response",
                            "ok": True,
                            "data": {"pt_version": "9.0.1", "device_count": 0},
                        }
                    )
                )

            responder = asyncio.create_task(respond())
            result = await bridge.call("system.status", {}, timeout=2.0)
            await responder
            assert result["pt_version"] == "9.0.1"
            assert bridge.peer_info["pt_version"] == "9.0.1"
    finally:
        await bridge.stop()


@pytest.mark.asyncio
async def test_websocket_rejects_bad_token(tmp_path: Path) -> None:
    port = free_port()
    settings = make_settings(tmp_path, port)
    bridge = Bridge(settings)
    await bridge.start()
    try:
        async with connect(f"ws://127.0.0.1:{port}/ws") as ws:
            await ws.send(
                json.dumps(
                    {
                        "v": 1,
                        "type": "hello",
                        "token": "wrong",
                        "pt_version": "9.0.1",
                        "extension_version": "0.1.0",
                    }
                )
            )
            with pytest.raises(ConnectionClosed):
                await asyncio.wait_for(ws.recv(), timeout=2)
    finally:
        await bridge.stop()
