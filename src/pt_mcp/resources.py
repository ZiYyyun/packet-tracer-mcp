"""MCP resources and prompts: discovery, guide, capabilities and workflows."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from mcp.server.mcpserver import MCPServer

from .planning import HOST_MODELS, ROUTER_PORTS, SWITCH_PORTS, TEMPLATES

if TYPE_CHECKING:
    from .adapter import ExtensionAdapter
    from .fake import FakeAdapter


GUIDE = """\
Packet Tracer MCP workflow
==========================

Discovery
- pt_status: connection, PT version, project and capabilities.
- pt_list_catalog / pt://catalog: real model, module and cable names.
- pt_list_templates / pt://templates: planner templates and supported models.

Plan before touching the canvas
- pt_plan_topology: devices, links, LAN/p2p subnets, DHCP, static/OSPF, configs.
- pt_validate_plan: duplicate names/IPs, unknown ports, port reuse, gateways.
- pt_generate_configs: IOS command blocks and host IPv4 settings.
- pt_full_build(deploy=false): the same pipeline in one call; inspect first.

Deploy and verify
- pt_full_build(deploy=true) only deploys into an EMPTY connected project.
- Or use pt_add_device / pt_add_link / pt_configure_host / pt_cli in small batches.
- pt_diff_plan: compare the plan with the live canvas (missing/extra devices and links).
- pt_health_check: cabled-but-down interfaces, duplicate IPs and unlinked devices.
- pt_verify_connectivity: real ping from a host or IOS console.
- pt_save_project: save the real .pkt; back up an existing target first.

Offline files
- pt_pkt_inspect: read .pkt/.pka without PT.
- pt_pkt_build: create a new .pkt from a spec.
- pt_pkt_edit: rename/move/set host IP/set IOS config/power/description.
- pt_pkt_repair: rebuild a mixed-version or PT-incompatible .pkt on the 8.1.1 skeleton.
- pt_pkt_diff: compare two projects.

Rules
- Never invent a model, port or cable. Discover it first.
- Never guess a missing PT API; an UNSUPPORTED error means the capability is absent.
- Validate a plan before deploying. Use deploy=false for a dry run.
- Do not edit .pka activities without explicit permission; never expose answers.
"""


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

    @server.resource(
        "pt://templates",
        name="Topology templates",
        description="Built-in planner templates and supported router/switch models",
        mime_type="application/json",
    )
    async def templates_resource() -> str:
        return json.dumps(
            {
                "ok": True,
                "data": {
                    "templates": [
                        {"name": name, "description": description}
                        for name, description in TEMPLATES.items()
                    ],
                    "router_models": list(ROUTER_PORTS),
                    "switch_models": list(SWITCH_PORTS),
                    "host_models": list(HOST_MODELS),
                },
            },
            ensure_ascii=False,
        )

    @server.resource(
        "pt://guide",
        name="Packet Tracer MCP guide",
        description="Workflow, tool groups, verification rules and safety constraints",
        mime_type="text/markdown",
    )
    async def guide_resource() -> str:
        return GUIDE

    @server.resource(
        "pt://capabilities",
        name="Server capabilities",
        description="Tools and feature support derived from the live tool registry",
        mime_type="application/json",
    )
    async def capabilities_resource() -> str:
        tools = await server.list_tools()
        names = sorted(tool.name for tool in tools)
        return json.dumps(
            {
                "ok": True,
                "data": {
                    "tools_count": len(names),
                    "tools": names,
                    "resources": [
                        "pt://status",
                        "pt://topology",
                        "pt://catalog",
                        "pt://templates",
                        "pt://guide",
                        "pt://capabilities",
                    ],
                    "supported": {
                        "planning": "pt_plan_topology" in names,
                        "full_build": "pt_full_build" in names,
                        "offline_build": "pt_pkt_build" in names,
                        "offline_repair": "pt_pkt_repair" in names,
                        "live_control": "pt_add_device" in names,
                        "cli": "pt_cli" in names,
                        "simulation": "pt_send_pdu" in names,
                    },
                },
            },
            ensure_ascii=False,
        )

    @server.prompt(
        name="build-lab",
        description="Guide an agent through planning, deploying and verifying a Packet Tracer lab",
    )
    def build_lab(goal: str) -> str:
        return (
            "Build this Packet Tracer lab: "
            f"{goal}\n\n"
            "Follow this order:\n"
            "1. Call pt_status, pt_list_catalog and pt_list_templates; use only "
            "models/ports returned by this PT version.\n"
            "2. Call pt_plan_topology, then pt_validate_plan. Fix every error.\n"
            "3. Inspect the plan and pt_generate_configs before writing anything.\n"
            "4. Deploy with pt_full_build(deploy=true) into an empty project, or "
            "use small pt_add_device/pt_add_link batches.\n"
            "5. Call pt_verify_connectivity, then pt_save_project.\n"
            "Report any UNSUPPORTED or version warnings instead of guessing."
        )

    @server.prompt(
        name="plan-lab",
        description="Plan and review a lab without touching Packet Tracer",
    )
    def plan_lab(goal: str, constraints: str = "") -> str:
        return (
            f"Plan this lab: {goal}\n"
            f"Constraints: {constraints or 'none'}\n\n"
            "Use pt_list_templates, pt_plan_topology, pt_validate_plan and "
            "pt_generate_configs. Return the device list, addressing table, "
            "link list, IOS configs and every validation warning. Do not deploy."
        )

    @server.prompt(
        name="repair-pkt",
        description="Repair a .pkt that Packet Tracer rejects as incompatible",
    )
    def repair_pkt(path: str, symptom: str = "Incompatible File") -> str:
        return (
            f"A .pkt file is failing with: {symptom}\nPath: {path}\n\n"
            "Call pt_pkt_inspect first. If the version and device templates are "
            "mixed/foreign, call pt_pkt_repair to rebuild on the internal 8.1.1 "
            "skeleton. Never overwrite the source: write a .repaired.pkt and ask "
            "the user to open it in their Packet Tracer."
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
