"""MCP tool registration. Keep handlers thin: validation + adapter call."""

from __future__ import annotations

import json
import logging
import shutil
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ImageContent, TextContent, ToolAnnotations
from pydantic import Field

from .config import Settings
from .errors import PTError
from .models import LinkRef

if TYPE_CHECKING:
    from .adapter import ExtensionAdapter
    from .fake import FakeAdapter

LOG = logging.getLogger(__name__)

CableType = Literal[
    "auto", "straight", "cross", "roll", "fiber", "phone", "cable",
    "serial", "console", "coaxial", "usb", "custom_io",
]


async def _wrap(awaitable: Any) -> dict[str, Any]:
    try:
        data = await awaitable
        return {"ok": True, "data": data if isinstance(data, dict) else {"value": data}}
    except PTError as exc:
        return {"ok": False, "error": exc.to_dict()}
    except Exception as exc:  # pragma: no cover - last-resort mapping
        LOG.exception("Unhandled tool error")
        return {
            "ok": False,
            "error": {
                "code": "INTERNAL",
                "message": str(exc) or "Unexpected server error",
                "recoverable": True,
            },
        }


def _validate_project_path(settings: Settings, raw: str, *, must_exist: bool) -> Path:
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    else:
        path = path.resolve()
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


def _backup(path: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.stem}.backup-{stamp}{path.suffix}")
    shutil.copy2(path, backup)
    return backup


def register_tools(
    server: MCPServer, adapter: ExtensionAdapter | FakeAdapter, settings: Settings
) -> None:
    read_only = ToolAnnotations(read_only_hint=True, open_world_hint=False)
    write = ToolAnnotations(
        read_only_hint=False, destructive_hint=False, open_world_hint=False
    )
    destructive = ToolAnnotations(
        read_only_hint=False, destructive_hint=True, open_world_hint=False
    )

    # ------------------------------------------------------------------
    # System
    # ------------------------------------------------------------------
    @server.tool(
        name="pt_status",
        description=(
            "Return Packet Tracer connection, version, project and capability status. "
            "Safe to call at any time; it never mutates the network."
        ),
        annotations=read_only,
    )
    async def pt_status() -> dict[str, Any]:
        return await _wrap(adapter.status())

    @server.tool(
        name="pt_list_catalog",
        description=(
            "List device models, interface modules and cable types available in the "
            "running Packet Tracer version. Use this before adding devices to avoid "
            "hard-coding version-specific model names."
        ),
        annotations=read_only,
    )
    async def pt_list_catalog(
        kind: Annotated[
            Literal["all", "devices", "modules", "links"],
            Field(description="Which catalog section to return"),
        ] = "all",
    ) -> dict[str, Any]:
        return await _wrap(adapter.catalog(kind))

    # ------------------------------------------------------------------
    # Project files
    # ------------------------------------------------------------------
    @server.tool(
        name="pt_new_project",
        description=(
            "Create a new empty Packet Tracer project. This discards unsaved changes, "
            "so confirm=true is required."
        ),
        annotations=destructive,
    )
    async def pt_new_project(
        confirm: Annotated[
            bool, Field(description="Must be true; acknowledges unsaved changes are lost")
        ] = False,
    ) -> dict[str, Any]:
        return await _wrap(adapter.new_project(confirm=confirm))

    @server.tool(
        name="pt_open_project",
        description=(
            "Open an existing .pkt or .pka project from an allowed local path. "
            "Save any unsaved work first; Packet Tracer may prompt before discarding it."
        ),
        annotations=write,
    )
    async def pt_open_project(
        path: Annotated[str, Field(description="Absolute path to a .pkt or .pka file")],
    ) -> dict[str, Any]:
        try:
            project = _validate_project_path(settings, path, must_exist=True)
        except PTError as exc:
            return {"ok": False, "error": exc.to_dict()}
        return await _wrap(adapter.open_project(str(project)))

    @server.tool(
        name="pt_save_project",
        description=(
            "Save the current project. With a path, performs Save As and creates a "
            "timestamped backup first when the target already exists."
        ),
        annotations=write,
    )
    async def pt_save_project(
        path: Annotated[
            str | None, Field(description="Optional .pkt/.pka target path; omit to Save")
        ] = None,
        backup: Annotated[
            bool, Field(description="Create a timestamped backup before overwriting")
        ] = True,
    ) -> dict[str, Any]:
        try:
            if path:
                project = _validate_project_path(settings, path, must_exist=False)
                project.parent.mkdir(parents=True, exist_ok=True)
                backup_path = _backup(project) if backup and project.exists() else None
                result = await adapter.save_project(str(project))
                if backup_path:
                    result["backup_path"] = str(backup_path)
                return {"ok": True, "data": result}
            return await _wrap(adapter.save_project(None))
        except PTError as exc:
            return {"ok": False, "error": exc.to_dict()}

    # ------------------------------------------------------------------
    # Topology
    # ------------------------------------------------------------------
    @server.tool(
        name="pt_get_topology",
        description=(
            "Return a snapshot of all devices, interfaces, link states and the current "
            "project path. Read this before writing configurations."
        ),
        annotations=read_only,
    )
    async def pt_get_topology() -> dict[str, Any]:
        return await _wrap(adapter.topology())

    @server.tool(
        name="pt_get_device_info",
        description="Return one device with its interfaces and directly connected links.",
        annotations=read_only,
    )
    async def pt_get_device_info(
        device: Annotated[str, Field(description="Exact device name, e.g. R1")],
    ) -> dict[str, Any]:
        return await _wrap(adapter.device_info(device))

    @server.tool(
        name="pt_add_device",
        description=(
            "Add a device to the logical workspace. Model names are Packet Tracer "
            "models such as 2911, 2960-24TT, PC-PT or Server-PT."
        ),
        annotations=write,
    )
    async def pt_add_device(
        name: Annotated[str, Field(description="Unique device name, e.g. R1")],
        model: Annotated[str, Field(description="Packet Tracer model, e.g. 2911")],
        x: Annotated[float, Field(description="Canvas X coordinate")] = 100,
        y: Annotated[float, Field(description="Canvas Y coordinate")] = 100,
    ) -> dict[str, Any]:
        return await _wrap(adapter.add_device(name, model, x, y))

    @server.tool(
        name="pt_remove_device",
        description="Delete one or more devices and all links attached to them.",
        annotations=destructive,
    )
    async def pt_remove_device(
        names: Annotated[list[str], Field(description="Device names to delete")],
    ) -> dict[str, Any]:
        return await _wrap(adapter.remove_device(names))

    @server.tool(
        name="pt_rename_device",
        description="Rename an existing device; the new name must be unique.",
        annotations=write,
    )
    async def pt_rename_device(
        device: Annotated[str, Field(description="Current device name")],
        new_name: Annotated[str, Field(description="New unique device name")],
    ) -> dict[str, Any]:
        return await _wrap(adapter.rename_device(device, new_name))

    @server.tool(
        name="pt_move_device",
        description="Move a device to new canvas coordinates.",
        annotations=write,
    )
    async def pt_move_device(
        device: Annotated[str, Field(description="Device name")],
        x: Annotated[float, Field(description="Canvas X coordinate")],
        y: Annotated[float, Field(description="Canvas Y coordinate")],
    ) -> dict[str, Any]:
        return await _wrap(adapter.move_device(device, x, y))

    @server.tool(
        name="pt_set_power",
        description="Power a device on or off.",
        annotations=write,
    )
    async def pt_set_power(
        device: Annotated[str, Field(description="Device name")],
        power: Annotated[bool, Field(description="True for on, false for off")],
    ) -> dict[str, Any]:
        return await _wrap(adapter.set_power(device, power))

    @server.tool(
        name="pt_add_module",
        description=(
            "Install an interface module into a device slot. Slot is a port path such "
            "as '0/0'; use pt_list_catalog(kind='modules') to discover models."
        ),
        annotations=write,
    )
    async def pt_add_module(
        device: Annotated[str, Field(description="Device name")],
        slot: Annotated[str, Field(description="Slot path, e.g. 0/0")],
        model: Annotated[str, Field(description="Module model, e.g. HWIC-2T")],
    ) -> dict[str, Any]:
        return await _wrap(adapter.add_module(device, slot, model))

    @server.tool(
        name="pt_add_link",
        description=(
            "Connect two device ports with a cable. Use cable='auto' to let the "
            "extension choose straight/cross; explicit serial/fiber/console values "
            "are honored."
        ),
        annotations=write,
    )
    async def pt_add_link(
        device1: Annotated[str, Field(description="First device name")],
        port1: Annotated[str, Field(description="First port, e.g. GigabitEthernet0/0")],
        device2: Annotated[str, Field(description="Second device name")],
        port2: Annotated[str, Field(description="Second port, e.g. FastEthernet0/1")],
        cable: Annotated[CableType, Field(description="Cable type")] = "auto",
    ) -> dict[str, Any]:
        return await _wrap(adapter.add_link(device1, port1, device2, port2, cable))

    @server.tool(
        name="pt_remove_link",
        description="Remove links by endpoint. Each endpoint is {device, port}.",
        annotations=destructive,
    )
    async def pt_remove_link(
        links: Annotated[list[LinkRef], Field(description="Link endpoints to disconnect")],
    ) -> dict[str, Any]:
        payload = [link.model_dump() for link in links]
        return await _wrap(adapter.remove_link(payload))

    # ------------------------------------------------------------------
    # Host and CLI
    # ------------------------------------------------------------------
    @server.tool(
        name="pt_configure_host",
        description=(
            "Configure IPv4 settings on a PC/Server/Laptop. Set dhcp_enabled=true for "
            "DHCP; otherwise provide ip and mask. The first Ethernet port is used unless "
            "port is supplied."
        ),
        annotations=write,
    )
    async def pt_configure_host(
        device: Annotated[str, Field(description="Host device name")],
        ip: Annotated[str | None, Field(description="IPv4 address")] = None,
        mask: Annotated[str | None, Field(description="Subnet mask")] = None,
        gateway: Annotated[str | None, Field(description="Default gateway")] = None,
        dns: Annotated[str | None, Field(description="DNS server")] = None,
        dhcp_enabled: Annotated[bool | None, Field(description="Enable DHCP")] = None,
        port: Annotated[str | None, Field(description="Port name; default first port")] = None,
    ) -> dict[str, Any]:
        if dhcp_enabled is not True and (ip is None or mask is None):
            return {
                "ok": False,
                "error": {
                    "code": "INVALID_ARGUMENT",
                    "message": "Provide ip and mask, or set dhcp_enabled=true",
                    "recoverable": True,
                },
            }
        return await _wrap(
            adapter.configure_host(
                device,
                ip=ip,
                mask=mask,
                gateway=gateway,
                dns=dns,
                dhcp_enabled=dhcp_enabled,
                port=port,
            )
        )

    @server.tool(
        name="pt_cli",
        description=(
            "Run IOS or PC terminal commands in a device console and return each "
            "command's output. The extension uses a send/poll/read protocol so Packet "
            "Tracer stays responsive. Include 'enable' and 'configure terminal' when "
            "needed; set save=true to send 'end' and 'write memory' afterwards."
        ),
        annotations=write,
    )
    async def pt_cli(
        device: Annotated[str, Field(description="Device name")],
        commands: Annotated[list[str], Field(description="Commands in execution order")],
        save: Annotated[
            bool, Field(description="Append 'end' and 'write memory' after commands")
        ] = False,
        timeout_ms: Annotated[
            int, Field(description="Total timeout in milliseconds", ge=1000, le=120000)
        ] = 30000,
    ) -> dict[str, Any]:
        if len(commands) > 50:
            return {
                "ok": False,
                "error": {
                    "code": "INVALID_ARGUMENT",
                    "message": "At most 50 commands per call",
                    "recoverable": True,
                },
            }
        sequence = list(commands)
        if save:
            sequence.extend(["end", "write memory"])
        return await _wrap(adapter.cli_exec(device, sequence, timeout_ms=timeout_ms))

    @server.tool(
        name="pt_host_command",
        description="Run one command in a PC/Server command prompt and return its output.",
        annotations=write,
    )
    async def pt_host_command(
        device: Annotated[str, Field(description="Host device name")],
        command: Annotated[str, Field(description="Command, e.g. ipconfig or ping 1.1.1.1")],
    ) -> dict[str, Any]:
        return await _wrap(adapter.host_command(device, command))

    @server.tool(
        name="pt_verify_connectivity",
        description=(
            "Ping one or more targets from a source device and return per-target results. "
            "Uses the device console; works for PC-PT and IOS devices."
        ),
        annotations=write,
    )
    async def pt_verify_connectivity(
        source: Annotated[str, Field(description="Source device name")],
        targets: Annotated[list[str], Field(description="Destination IPv4 addresses")],
        timeout_ms: Annotated[
            int, Field(description="Per-target timeout in milliseconds", ge=1000, le=60000)
        ] = 15000,
    ) -> dict[str, Any]:
        if not targets:
            return {
                "ok": False,
                "error": {
                    "code": "INVALID_ARGUMENT",
                    "message": "targets must not be empty",
                    "recoverable": True,
                },
            }
        if len(targets) > 20:
            return {
                "ok": False,
                "error": {
                    "code": "INVALID_ARGUMENT",
                    "message": "At most 20 targets per call",
                    "recoverable": True,
                },
            }
        return await _wrap(
            adapter.verify_connectivity(source, targets, timeout_ms=timeout_ms)
        )

    # ------------------------------------------------------------------
    # Simulation
    # ------------------------------------------------------------------
    @server.tool(
        name="pt_set_simulation_mode",
        description="Switch between realtime and simulation mode.",
        annotations=write,
    )
    async def pt_set_simulation_mode(
        enabled: Annotated[bool, Field(description="True for simulation mode")],
    ) -> dict[str, Any]:
        return await _wrap(adapter.set_simulation_mode(enabled))

    @server.tool(
        name="pt_send_pdu",
        description="Create a simple ICMP PDU between two devices and enable simulation mode.",
        annotations=write,
    )
    async def pt_send_pdu(
        source: Annotated[str, Field(description="Source device name")],
        destination: Annotated[str, Field(description="Destination device name")],
    ) -> dict[str, Any]:
        return await _wrap(adapter.send_pdu(source, destination))

    @server.tool(
        name="pt_step_simulation",
        description="Advance, rewind or reset the simulation frame cursor.",
        annotations=write,
    )
    async def pt_step_simulation(
        direction: Annotated[
            Literal["forward", "backward", "reset"], Field(description="Step direction")
        ] = "forward",
        steps: Annotated[int, Field(description="Number of steps (1-100)", ge=1, le=100)] = 1,
    ) -> dict[str, Any]:
        return await _wrap(adapter.step_simulation(direction, steps))

    @server.tool(
        name="pt_get_simulation_status",
        description="Return the current simulation mode, frame count and cursor.",
        annotations=read_only,
    )
    async def pt_get_simulation_status() -> dict[str, Any]:
        return await _wrap(adapter.simulation_status())

    @server.tool(
        name="pt_get_pdu_results",
        description="Return frame-level PDU results, optionally filtered by traffic type.",
        annotations=read_only,
    )
    async def pt_get_pdu_results(
        types: Annotated[
            list[str] | None,
            Field(description="Optional traffic types, e.g. ['ICMP','TCP']"),
        ] = None,
    ) -> dict[str, Any]:
        return await _wrap(adapter.pdu_results(types))

    # ------------------------------------------------------------------
    # Visual
    # ------------------------------------------------------------------
    @server.tool(
        name="pt_screenshot",
        description=(
            "Capture the logical workspace as a PNG/JPEG image and return it to the "
            "client as image content plus a JSON summary."
        ),
        annotations=read_only,
        structured_output=False,
    )
    async def pt_screenshot(
        format: Annotated[
            Literal["PNG", "JPG"], Field(description="Image format")
        ] = "PNG",
    ) -> list[TextContent | ImageContent]:
        try:
            data = await adapter.screenshot(format)
        except PTError as exc:
            return [
                TextContent(
                    type="text",
                    text=json.dumps({"ok": False, "error": exc.to_dict()}),
                )
            ]
        summary = {
            "ok": True,
            "format": data.get("format"),
            "bytes": data.get("bytes"),
            "fake": bool(data.get("fake")),
        }
        return [
            TextContent(type="text", text=json.dumps(summary)),
            ImageContent(
                type="image",
                data=str(data.get("data") or ""),
                mime_type=str(data.get("mime_type") or "image/png"),
            ),
        ]
