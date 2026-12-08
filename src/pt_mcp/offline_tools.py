"""MCP tools for direct, offline .pkt/.pka inspection and editing."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from . import offline
from .config import Settings
from .errors import PTError

LOG = logging.getLogger(__name__)


def _resolve_project(settings: Settings, raw: str, *, must_exist: bool) -> Path:
    path = Path(raw).expanduser()
    path = (Path.cwd() / path).resolve() if not path.is_absolute() else path.resolve()
    if not settings.is_allowed_path(path):
        raise PTError(
            "FILE_ACCESS_DENIED",
            f"Path is outside the allowed roots: {path}",
            hint="Set PT_MCP_ALLOWED_ROOTS to add a directory (semicolon-separated)",
            recoverable=False,
        )
    if path.suffix.lower() not in {".pkt", ".pka"}:
        raise PTError("INVALID_ARGUMENT", "Project path must end with .pkt or .pka")
    if must_exist and not path.exists():
        raise PTError("INVALID_ARGUMENT", f"Project file does not exist: {path}")
    return path


async def _wrap(awaitable: Any) -> dict[str, Any]:
    try:
        data = await awaitable
        return {"ok": True, "data": data}
    except PTError as exc:
        return {"ok": False, "error": exc.to_dict()}
    except Exception as exc:  # pragma: no cover - last-resort mapping
        LOG.exception("Unhandled offline tool error")
        return {
            "ok": False,
            "error": {
                "code": "INTERNAL",
                "message": str(exc) or "Unexpected offline error",
                "recoverable": True,
            },
        }


def register_offline_tools(server: MCPServer, settings: Settings) -> None:
    read_only = ToolAnnotations(read_only_hint=True, open_world_hint=False)
    write = ToolAnnotations(
        read_only_hint=False, destructive_hint=True, open_world_hint=False
    )

    @server.tool(
        name="pt_pkt_inspect",
        description=(
            "Inspect a local .pkt/.pka without starting Packet Tracer. Returns device "
            "names/models/positions/ports, IP settings, running config, links and "
            "activity metadata. Never returns activity passwords or answer keys."
        ),
        annotations=read_only,
    )
    async def pt_pkt_inspect(
        path: Annotated[str, Field(description="Absolute path to a .pkt or .pka file")],
    ) -> dict[str, Any]:
        try:
            project = _resolve_project(settings, path, must_exist=True)
        except PTError as exc:
            return {"ok": False, "error": exc.to_dict()}
        return await _wrap(_in_thread(offline.inspect_project, project))

    @server.tool(
        name="pt_pkt_build",
        description=(
            "Build a brand-new .pkt offline from a declarative spec, without Packet "
            "Tracer. Spec: {devices:[{model,name,x,y,config,startConfig,ipv4}], "
            "links:[{from,to,fromPort,toPort,cable}]}. The output uses the PT 8.1 "
            "skeleton and opens in PT 9.x."
        ),
        annotations=write,
    )
    async def pt_pkt_build(
        spec: Annotated[
            dict[str, Any],
            Field(
                description=(
                    'Topology spec, e.g. {"devices":[{"model":"2911","name":"R1",'
                    '"config":["hostname R1"]},{"model":"PC-PT","name":"PC1",'
                    '"ipv4":"192.168.1.10/24,192.168.1.1"}],'
                    '"links":[{"from":"R1","to":"PC1"}]}'
                )
            ),
        ],
        output_path: Annotated[str, Field(description="Target .pkt path")],
        backup: Annotated[
            bool, Field(description="Back up an existing output file before replacing it")
        ] = True,
    ) -> dict[str, Any]:
        try:
            target = _resolve_project(settings, output_path, must_exist=False)
            return await _wrap(
                _in_thread(offline.build_project, spec, target, backup=backup)
            )
        except PTError as exc:
            return {"ok": False, "error": exc.to_dict()}

    @server.tool(
        name="pt_pkt_repair",
        description=(
            "Repair a .pkt that PT rejects as incompatible, usually because it "
            "mixes a newer version string with older/minimal device templates. "
            "Rebuilds the topology on the internal PT 8.1.1 skeleton, preserving "
            "devices, positions, IOS config, PC IPv4 settings and links."
        ),
        annotations=write,
    )
    async def pt_pkt_repair(
        input_path: Annotated[str, Field(description="Source .pkt path")],
        output_path: Annotated[
            str | None, Field(description="Output .pkt path; defaults to <name>.repaired.pkt")
        ] = None,
        backup: Annotated[
            bool, Field(description="Back up an existing output file before replacing it")
        ] = True,
    ) -> dict[str, Any]:
        try:
            source = _resolve_project(settings, input_path, must_exist=True)
            if output_path:
                target = _resolve_project(settings, output_path, must_exist=False)
            else:
                target = _resolve_project(
                    settings,
                    str(source.with_name(f"{source.stem}.repaired.pkt")),
                    must_exist=False,
                )
            return await _wrap(
                _in_thread(offline.repair_project, source, target, backup=backup)
            )
        except PTError as exc:
            return {"ok": False, "error": exc.to_dict()}

    @server.tool(
        name="pt_pkt_edit",
        description=(
            "Edit a .pkt/.pka directly and write a new file without Packet Tracer. "
            "Supported operations: rename_device, move_device, set_host_ip, "
            "set_ios_config, set_power, set_description. The input is never modified "
            "unless output_path points to it; existing output is backed up first. "
            "Editing .pka requires allow_activity=true."
        ),
        annotations=write,
    )
    async def pt_pkt_edit(
        input_path: Annotated[str, Field(description="Source .pkt/.pka path")],
        operations: Annotated[
            list[dict[str, Any]],
            Field(
                description=(
                    "Ordered edit operations. Examples: "
                    '{"op":"rename_device","device":"R1","new_name":"CORE-R1"}, '
                    '{"op":"move_device","device":"R1","x":200,"y":150}, '
                    '{"op":"set_host_ip","device":"PC1","ip":"192.168.1.10",'
                    '"mask":"255.255.255.0","gateway":"192.168.1.1"}, '
                    '{"op":"set_ios_config","device":"R1","commands":["hostname R1"]}'
                )
            ),
        ],
        output_path: Annotated[
            str | None,
            Field(description="Output path; defaults to <input>.edited.<suffix>"),
        ] = None,
        allow_activity: Annotated[
            bool, Field(description="Explicitly allow editing a .pka activity")
        ] = False,
        backup: Annotated[
            bool, Field(description="Back up an existing output file before replacing it")
        ] = True,
    ) -> dict[str, Any]:
        try:
            source = _resolve_project(settings, input_path, must_exist=True)
            if output_path:
                target = _resolve_project(settings, output_path, must_exist=False)
            else:
                target = source.with_name(f"{source.stem}.edited{source.suffix}")
                if not settings.is_allowed_path(target):
                    raise PTError(
                        "FILE_ACCESS_DENIED",
                        f"Derived output path is outside allowed roots: {target}",
                    )
            return await _wrap(
                _in_thread(
                    offline.edit_project,
                    source,
                    target,
                    operations,
                    allow_activity=allow_activity,
                    backup=backup,
                )
            )
        except PTError as exc:
            return {"ok": False, "error": exc.to_dict()}

    @server.tool(
        name="pt_pkt_diff",
        description=(
            "Compare two local .pkt/.pka files offline and return device/link/config "
            "differences. Useful to verify an edit before opening it in Packet Tracer."
        ),
        annotations=read_only,
    )
    async def pt_pkt_diff(
        before: Annotated[str, Field(description="Original .pkt/.pka path")],
        after: Annotated[str, Field(description="Edited .pkt/.pka path")],
    ) -> dict[str, Any]:
        try:
            left = _resolve_project(settings, before, must_exist=True)
            right = _resolve_project(settings, after, must_exist=True)
        except PTError as exc:
            return {"ok": False, "error": exc.to_dict()}
        return await _wrap(_in_thread(offline.diff_projects, left, right))


async def _in_thread(function: Any, *args: Any, **kwargs: Any) -> Any:
    import asyncio

    return await asyncio.to_thread(function, *args, **kwargs)
