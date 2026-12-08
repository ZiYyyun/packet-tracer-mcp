from __future__ import annotations

from pathlib import Path

import pytest
from mcp.types import ImageContent

from pt_mcp.config import Settings
from pt_mcp.fake import FakeAdapter
from pt_mcp.server import create_server


def make_settings(tmp_path: Path) -> Settings:
    return Settings(
        config_dir=tmp_path,
        token="test-token",
        fake=True,
        allowed_roots=(tmp_path,),
    )


@pytest.mark.asyncio
async def test_tool_catalog_and_topology_roundtrip(tmp_path: Path) -> None:
    server = create_server(FakeAdapter(), make_settings(tmp_path))
    tools = await server.list_tools()
    names = {tool.name for tool in tools}
    assert "pt_add_device" in names
    assert "pt_verify_connectivity" in names
    assert "pt_screenshot" in names

    result = await server.call_tool(
        "pt_add_device", {"name": "R1", "model": "2911"}
    )
    assert result.structured_content["ok"] is True

    result = await server.call_tool("pt_get_topology", {})
    assert result.structured_content["data"]["device_count"] == 1


@pytest.mark.asyncio
async def test_screenshot_returns_image_content(tmp_path: Path) -> None:
    server = create_server(FakeAdapter(), make_settings(tmp_path))
    result = await server.call_tool("pt_screenshot", {"format": "PNG"})
    kinds = [content.type for content in result.content]
    assert "text" in kinds
    assert "image" in kinds
    image = next(content for content in result.content if isinstance(content, ImageContent))
    assert image.mime_type == "image/png"
    assert image.data


@pytest.mark.asyncio
async def test_save_project_creates_backup(tmp_path: Path) -> None:
    server = create_server(FakeAdapter(), make_settings(tmp_path))
    project = tmp_path / "lab.pkt"
    project.write_text("old", encoding="utf-8")
    result = await server.call_tool(
        "pt_save_project", {"path": str(project), "backup": True}
    )
    payload = result.structured_content
    assert payload["ok"] is True
    assert "backup_path" in payload["data"]
    backups = list(tmp_path.glob("lab.backup-*.pkt"))
    assert len(backups) == 1


@pytest.mark.asyncio
async def test_new_project_requires_confirmation(tmp_path: Path) -> None:
    server = create_server(FakeAdapter(), make_settings(tmp_path))
    result = await server.call_tool("pt_new_project", {})
    payload = result.structured_content
    assert payload["ok"] is False
    assert payload["error"]["code"] == "INVALID_ARGUMENT"


@pytest.mark.asyncio
async def test_path_outside_allowed_roots_is_rejected(tmp_path: Path) -> None:
    server = create_server(FakeAdapter(), make_settings(tmp_path))
    outside = tmp_path.parent / "outside.pkt"
    result = await server.call_tool("pt_save_project", {"path": str(outside)})
    payload = result.structured_content
    assert payload["ok"] is False
    assert payload["error"]["code"] == "FILE_ACCESS_DENIED"


@pytest.mark.asyncio
async def test_offline_build_inspect_edit_tools(tmp_path: Path) -> None:
    server = create_server(FakeAdapter(), make_settings(tmp_path))
    source = tmp_path / "sample.pkt"
    built = await server.call_tool(
        "pt_pkt_build",
        {
            "output_path": str(source),
            "spec": {
                "devices": [
                    {"model": "2911", "name": "R1"},
                    {
                        "model": "PC-PT",
                        "name": "PC1",
                        "ipv4": "192.168.1.10/24,192.168.1.1",
                    },
                ],
                "links": [{"from": "R1", "to": "PC1"}],
            },
        },
    )
    assert built.structured_content["ok"] is True
    assert source.exists()

    inspected = await server.call_tool("pt_pkt_inspect", {"path": str(source)})
    assert inspected.structured_content["ok"] is True
    assert inspected.structured_content["data"]["summary"]["devices"] == 2

    output = tmp_path / "edited.pkt"
    edited = await server.call_tool(
        "pt_pkt_edit",
        {
            "input_path": str(source),
            "output_path": str(output),
            "operations": [
                {"op": "rename_device", "device": "R1", "new_name": "CORE-R1"}
            ],
        },
    )
    assert edited.structured_content["ok"] is True
    assert output.exists()
    diff = await server.call_tool(
        "pt_pkt_diff", {"before": str(source), "after": str(output)}
    )
    assert diff.structured_content["data"]["identical"] is False

    repaired = tmp_path / "repaired.pkt"
    repair = await server.call_tool(
        "pt_pkt_repair",
        {"input_path": str(output), "output_path": str(repaired)},
    )
    assert repair.structured_content["ok"] is True
    assert repaired.exists()
