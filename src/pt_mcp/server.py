"""MCP server assembly."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

from mcp.server.mcpserver import MCPServer

from . import __version__
from .config import Settings
from .offline_tools import register_offline_tools
from .resources import register_resources
from .tools import register_tools

INSTRUCTIONS = """\
Packet Tracer MCP drives Cisco Packet Tracer on this machine. Start with pt_status, then
pt_get_topology before changing anything. Use pt_list_catalog to discover model
and port names valid for the installed Packet Tracer version. Prefer small,
verifiable steps: add devices and links, configure, then call
pt_verify_connectivity. The extension reports UNSUPPORTED when a capability is
missing on the installed PT version; do not guess an alternative API.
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
    register_offline_tools(server, settings)
    register_resources(server, adapter)
    return server
