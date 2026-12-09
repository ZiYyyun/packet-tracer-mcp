"""MCP tools for offline topology planning, validation and configuration."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from .config import Settings
from .errors import PTError
from .planning import (
    HOST_MODELS,
    ROUTER_PORTS,
    SWITCH_PORTS,
    TEMPLATES,
    PlanRequest,
    TopologyPlan,
    deploy_plan,
    diff_plan,
    generate_configs,
    health_check,
    plan_topology,
    validate_plan,
)
from .tools import _validate_project_path

if TYPE_CHECKING:
    from .adapter import ExtensionAdapter
    from .fake import FakeAdapter


def register_planning_tools(
    server: MCPServer,
    adapter: ExtensionAdapter | FakeAdapter,
    settings: Settings,
) -> None:
    read_only = ToolAnnotations(read_only_hint=True, open_world_hint=False)
    write = ToolAnnotations(
        read_only_hint=False, destructive_hint=False, open_world_hint=False
    )

    @server.tool(
        name="pt_list_templates",
        description=(
            "List built-in topology templates and the router/switch models supported "
            "by the offline planner. Call this before pt_plan_topology."
        ),
        annotations=read_only,
    )
    async def pt_list_templates() -> dict[str, Any]:
        return {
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
        }

    @server.tool(
        name="pt_plan_topology",
        description=(
            "Plan a complete topology offline: devices, links, LAN/point-to-point "
            "subnets, DHCP pools, static/OSPF routing and IOS/host configuration. "
            "This never changes Packet Tracer; inspect the returned plan first."
        ),
        annotations=read_only,
    )
    async def pt_plan_topology(
        request: Annotated[PlanRequest, Field(description="Topology planning request")],
    ) -> dict[str, Any]:
        try:
            plan = plan_topology(request)
        except Exception as exc:  # Pydantic validation and planning boundary
            return {
                "ok": False,
                "error": {
                    "code": "INVALID_ARGUMENT",
                    "message": str(exc),
                    "recoverable": True,
                },
            }
        return {
            "ok": plan.is_valid,
            "data": {
                "plan": plan.model_dump(mode="json"),
                "configs": generate_configs(plan),
                "validation": [issue.model_dump() for issue in plan.validation],
            },
            **(
                {}
                if plan.is_valid
                else {
                    "error": {
                        "code": "PLAN_INVALID",
                        "message": "The plan has validation errors",
                        "recoverable": True,
                    }
                }
            ),
        }

    @server.tool(
        name="pt_validate_plan",
        description=(
            "Re-validate a plan JSON produced by pt_plan_topology: duplicate names/IPs, "
            "unknown ports, port reuse and gateway/subnet consistency."
        ),
        annotations=read_only,
    )
    async def pt_validate_plan(
        plan: Annotated[dict[str, Any], Field(description="Plan JSON")],
    ) -> dict[str, Any]:
        try:
            parsed = TopologyPlan.model_validate(plan)
            issues = validate_plan(parsed)
        except Exception as exc:
            return {
                "ok": False,
                "error": {
                    "code": "INVALID_ARGUMENT",
                    "message": str(exc),
                    "recoverable": True,
                },
            }
        errors = [issue for issue in issues if issue.severity == "error"]
        return {
            "ok": not errors,
            "data": {
                "valid": not errors,
                "issues": [issue.model_dump() for issue in issues],
                "errors": len(errors),
                "warnings": len(issues) - len(errors),
            },
        }

    @server.tool(
        name="pt_generate_configs",
        description=(
            "Generate IOS command blocks for routers/switches and IPv4 settings for "
            "hosts from a plan. Nothing is sent to Packet Tracer."
        ),
        annotations=read_only,
    )
    async def pt_generate_configs(
        plan: Annotated[dict[str, Any], Field(description="Plan JSON")],
    ) -> dict[str, Any]:
        try:
            parsed = TopologyPlan.model_validate(plan)
            return {"ok": True, "data": generate_configs(parsed)}
        except Exception as exc:
            return {
                "ok": False,
                "error": {
                    "code": "INVALID_ARGUMENT",
                    "message": str(exc),
                    "recoverable": True,
                },
            }

    @server.tool(
        name="pt_health_check",
        description=(
            "Inspect the live topology for cabled-but-down interfaces, duplicate IPs "
            "and unlinked devices. Read-only; useful after a deploy."
        ),
        annotations=read_only,
    )
    async def pt_health_check() -> dict[str, Any]:
        try:
            return {"ok": True, "data": await health_check(adapter)}
        except PTError as exc:
            return {"ok": False, "error": exc.to_dict()}

    @server.tool(
        name="pt_diff_plan",
        description=(
            "Compare a plan JSON with the live Packet Tracer canvas: missing/extra "
            "devices, model or IP mismatches and missing/extra links."
        ),
        annotations=read_only,
    )
    async def pt_diff_plan(
        plan: Annotated[dict[str, Any], Field(description="Plan JSON")],
    ) -> dict[str, Any]:
        try:
            parsed = TopologyPlan.model_validate(plan)
            return {"ok": True, "data": await diff_plan(adapter, parsed)}
        except Exception as exc:
            return {
                "ok": False,
                "error": {
                    "code": "INVALID_ARGUMENT",
                    "message": str(exc),
                    "recoverable": True,
                },
            }

    @server.tool(
        name="pt_full_build",
        description=(
            "Plan, validate and generate a complete lab in one call. With deploy=true "
            "it also creates the devices, links and configurations in an EMPTY live "
            "Packet Tracer project and optionally saves the .pkt. deploy=false is the "
            "safe default."
        ),
        annotations=write,
    )
    async def pt_full_build(
        request: Annotated[PlanRequest, Field(description="Topology planning request")],
        deploy: Annotated[
            bool, Field(description="Deploy into the currently connected, empty PT project")
        ] = False,
        save_path: Annotated[
            str | None, Field(description="Optional .pkt path to save after deployment")
        ] = None,
        verify: Annotated[
            bool, Field(description="Ping the first host to its gateway after deployment")
        ] = True,
    ) -> dict[str, Any]:
        try:
            plan = plan_topology(request)
            configs = generate_configs(plan)
        except Exception as exc:
            return {
                "ok": False,
                "error": {
                    "code": "INVALID_ARGUMENT",
                    "message": str(exc),
                    "recoverable": True,
                },
            }
        result: dict[str, Any] = {
            "ok": plan.is_valid,
            "data": {
                "plan": plan.model_dump(mode="json"),
                "configs": configs,
                "validation": [issue.model_dump() for issue in plan.validation],
                "deployed": False,
            },
        }
        if not plan.is_valid:
            result["error"] = {
                "code": "PLAN_INVALID",
                "message": "Fix the validation errors before deploying",
                "recoverable": True,
            }
            return result
        if not deploy:
            return result

        target: str | None = None
        if save_path:
            try:
                target = str(_validate_project_path(settings, save_path, must_exist=False))
            except PTError as exc:
                result["ok"] = False
                result["error"] = exc.to_dict()
                return result
        try:
            deployed = await deploy_plan(
                adapter, plan, save_path=target, verify=verify
            )
        except PTError as exc:
            result["ok"] = False
            result["error"] = exc.to_dict()
            return result
        result["data"]["deployed"] = True
        result["data"]["deployment"] = deployed
        return result
