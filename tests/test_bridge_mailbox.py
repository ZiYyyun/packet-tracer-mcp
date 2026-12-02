from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from pt_mcp.bridge import Bridge
from pt_mcp.config import Settings
from pt_mcp.errors import PTError


def make_settings(tmp_path: Path) -> Settings:
    return Settings(
        config_dir=tmp_path,
        token="mailbox-token",
        requested_port=7531,
        fake=False,
        allowed_roots=(tmp_path,),
    )


@pytest.mark.asyncio
async def test_mailbox_roundtrip(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    bridge = Bridge(settings)
    mailbox = settings.mailbox_dir

    async def extension() -> None:
        for _ in range(100):
            files = sorted(mailbox.glob("req_*.json"))
            if files:
                request = json.loads(files[0].read_text(encoding="utf-8"))
                assert request["token"] == settings.token
                response = {
                    "v": 1,
                    "id": request["id"],
                    "type": "response",
                    "ok": True,
                    "data": {"pt_version": "9.0.1-test", "device_count": 0},
                }
                (mailbox / f"res_{request['id']}.json").write_text(
                    json.dumps(response), encoding="utf-8"
                )
                files[0].unlink()
                return
            await asyncio.sleep(0.02)

    task = asyncio.create_task(extension())
    result = await bridge.call("system.status", {}, timeout=2.0)
    await task
    assert result["pt_version"] == "9.0.1-test"


@pytest.mark.asyncio
async def test_mailbox_error_is_mapped(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    bridge = Bridge(settings)
    mailbox = settings.mailbox_dir

    async def extension() -> None:
        for _ in range(100):
            files = sorted(mailbox.glob("req_*.json"))
            if files:
                request = json.loads(files[0].read_text(encoding="utf-8"))
                response = {
                    "v": 1,
                    "id": request["id"],
                    "type": "response",
                    "ok": False,
                    "error": {
                        "code": "DEVICE_NOT_FOUND",
                        "message": "Device R9 does not exist",
                        "recoverable": True,
                    },
                }
                (mailbox / f"res_{request['id']}.json").write_text(
                    json.dumps(response), encoding="utf-8"
                )
                files[0].unlink()
                return
            await asyncio.sleep(0.02)

    task = asyncio.create_task(extension())
    with pytest.raises(PTError) as exc:
        await bridge.call("device.info", {"device": "R9"}, timeout=2.0)
    await task
    assert exc.value.code == "DEVICE_NOT_FOUND"


@pytest.mark.asyncio
async def test_mailbox_timeout(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    bridge = Bridge(settings)
    with pytest.raises(PTError) as exc:
        await bridge.call("system.status", {}, timeout=0.3)
    assert exc.value.code == "TIMEOUT"
