"""MCP server assembly."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

from mcp.server.mcpserver import MCPServer

from . import __version__
from .config import Settings
from .offline_tools import register_offline_tools
from .planning_tools import register_planning_tools
from .resources import register_resources
from .tools import register_tools

INSTRUCTIONS = """\
Packet Tracer MCP drives Cisco Packet Tracer locally. For a new lab, discover
with pt_status, pt_list_catalog and pt_list_templates, then plan with
pt_plan_topology, check with pt_validate_plan, and only then deploy with
pt_full_build(deploy=true) or small pt_add_device/pt_add_link batches. For an
existing canvas, read pt_get_topology before changing anything. Verify with
pt_verify_connectivity and save with pt_save_project. Offline .pkt/.pka work is
available through pt_pkt_inspect/build/edit/repair/diff. The extension returns
UNSUPPORTED when a capability is missing; never guess an alternative PT API.
Read pt://guide and pt://capabilities for the full workflow.
"""


def create_server(
    adapter: Any,
    settings: Settings,
    lifespan: Callable[[Any], AbstractAsyncContextManager[Any]] | None = None,
) -> MCPServer:
    server = MCPServer(
        name="packet-tracer-mcp",
        version=__version__,
        instructions=INSTRUCTIONS,
        lifespan=lifespan,
    )
    register_tools(server, adapter, settings)
    register_planning_tools(server, adapter, settings)
    register_offline_tools(server, settings)
    register_resources(server, adapter)
    return server
