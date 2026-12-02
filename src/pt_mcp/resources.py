"""MCP resources and prompts for the first version."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from mcp.server.mcpserver import MCPServer

if TYPE_CHECKING:
    from .adapter import ExtensionAdapter
    from .fake import FakeAdapter


def register_resources(
    server: MCPServer, adapter: ExtensionAdapter | FakeAdapter
) -> None:
    @server.resource(
        "pt://status",
        name="PT status",
        description="Packet Tracer connection, version, project and compatibility status",
        mime_type="application/json",
    )
    async def status_resource() -> str:
        return json.dumps(
            {"ok": True, "data": await adapter.status()}, ensure_ascii=False
        )

    @server.resource(
        "pt://topology",
        name="PT topology",
        description="Live devices, interfaces, links and project path",
        mime_type="application/json",
    )
    async def topology_resource() -> str:
        return json.dumps(
            {"ok": True, "data": await adapter.topology()}, ensure_ascii=False
        )

    @server.resource(
        "pt://catalog",
        name="PT catalog",
        description="Device models, modules and cable types for the installed PT version",
        mime_type="application/json",
    )
    async def catalog_resource() -> str:
        return json.dumps(
            {"ok": True, "data": await adapter.catalog("all")}, ensure_ascii=False
        )

    @server.prompt(
        name="build-lab",
        description="Guide an agent through building and verifying a Packet Tracer lab",
    )
    def build_lab(goal: str) -> str:
        return (
            "Build this Packet Tracer lab: "
            f"{goal}\n\n"
            "Follow this order:\n"
            "1. Call pt_status and pt_get_topology.\n"
            "2. Call pt_list_catalog and only use models/ports returned by this PT version.\n"
            "3. Add devices and links in small batches; verify each batch with pt_get_topology.\n"
            "4. Configure IOS devices with pt_cli and hosts with pt_configure_host.\n"
            "5. Call pt_verify_connectivity, then save with pt_save_project.\n"
            "Report any UNSUPPORTED or version warnings instead of guessing an alternative API."
        )

    @server.prompt(
        name="troubleshoot-connectivity",
        description="Guide an agent through isolating a connectivity failure",
    )
    def troubleshoot_connectivity(source: str, target: str) -> str:
        return (
            f"Troubleshoot connectivity from {source} to {target}.\n"
            "Read pt://topology, pt_get_device_info for both endpoints, interface status "
            "and IP configuration. Form one hypothesis at a time, run the smallest test "
            "that can falsify it, and only then change configuration. Finish with "
            "pt_verify_connectivity and a summary of the root cause."
        )
