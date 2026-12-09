from __future__ import annotations

from pathlib import Path

import pytest

from pt_mcp.config import Settings
from pt_mcp.fake import FakeAdapter
from pt_mcp.server import create_server
from pt_mcp.skill_install import install


def make_settings(tmp_path: Path) -> Settings:
    return Settings(
        config_dir=tmp_path,
        token="test-token",
        fake=True,
        allowed_roots=(tmp_path,),
    )


@pytest.mark.asyncio
async def test_mcp_surface_has_resources_and_prompts(tmp_path: Path) -> None:
    server = create_server(FakeAdapter(), make_settings(tmp_path))
    resources = await server.list_resources()
    prompts = await server.list_prompts()
    resource_uris = {str(resource.uri) for resource in resources}
    prompt_names = {prompt.name for prompt in prompts}
    assert "pt://capabilities" in resource_uris
    assert "pt://guide" in resource_uris
    assert "pt://templates" in resource_uris
    assert {"build-lab", "plan-lab", "repair-pkt"} <= prompt_names


def test_skill_install_copies_skill(tmp_path: Path) -> None:
    installed = install(tmp_path)
    assert (installed / "SKILL.md").is_file()
    text = (installed / "SKILL.md").read_text(encoding="utf-8")
    assert "pt_plan_topology" in text
    assert "pt_pkt_repair" in text
