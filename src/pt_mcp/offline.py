"""Offline .pkt/.pka inspection and editing.

This module is deliberately isolated from the live Packet Tracer path. It uses
the optional ``pkt-core`` dependency (GPL-3.0-or-later) only when installed.
Without it, every function raises OFFLINE_EXTRA_MISSING with an install hint.
"""

from __future__ import annotations

import dataclasses
import ipaddress
import os
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from .errors import PTError


def _pkt_core() -> Any:
    try:
        import pkt_core  # type: ignore[import-not-found]
    except ImportError as exc:
        raise PTError(
            "OFFLINE_EXTRA_MISSING",
            "Offline .pkt/.pka support requires the optional pkt-core package",
            recoverable=False,
            hint='Install it with: uv pip install -e ".[offline]"',
        ) from exc
    return pkt_core


def _set_text(parent: Any, tag: str, value: str) -> None:
    from pkt_core.xml.nodes import XmlElement, XmlText

    node = parent.find(tag)
    if node is None:
        node = XmlElement(name=tag.encode("utf-8"))
        parent.append(node)
    node.children = [XmlText(data=str(value).encode("utf-8"))]
    node._dirty = True
    parent._dirty = True


def _port_ip(port: Any) -> dict[str, str | None]:
    element = getattr(port, "_el", None)
    if element is None:
        return {"ip": None, "mask": None, "gateway": None, "dns": None}
    values = {}
    for key, tag in (
        ("ip", "IP"),
        ("mask", "SUBNET"),
        ("gateway", "PORT_GATEWAY"),
        ("dns", "PORT_DNS"),
    ):
        node = element.find(tag)
        text = node.text.strip() if node is not None and node.text else ""
        values[key] = text or None
    return values


def _select_host_port(device: Any) -> Any:
    preferred = {"eCopperFastEthernet", "eCopperGigabitEthernet", "eCopperEthernet"}
    ports = list(device.ports)
    for port in ports:
        if port.type in preferred and getattr(port, "_el", None) is not None:
            return port
    if ports:
        return ports[0]
    raise PTError(
        "PORT_NOT_FOUND",
        f"Device {device.name!r} has no configurable port",
        hint="Offline host IP editing supports PC/Server/Laptop devices with an Ethernet port",
    )


def _validate_ipv4(value: str, label: str) -> str:
    try:
        ipaddress.IPv4Address(value)
    except ValueError as exc:
        raise PTError("INVALID_ARGUMENT", f"Invalid IPv4 {label}: {value!r}") from exc
    return value


def _validate_mask(value: str) -> str:
    try:
        ipaddress.IPv4Network(f"0.0.0.0/{value}")
    except ValueError as exc:
        raise PTError("INVALID_ARGUMENT", f"Invalid subnet mask: {value!r}") from exc
    return value


def _running_lines(device: Any) -> list[str]:
    engine = device.engine
    if engine is None:
        return []
    node = engine.find("RUNNINGCONFIG")
    if node is None:
        return []
    return [line.text for line in node.find_all("LINE")]


def inspect_project(path: Path) -> dict[str, Any]:
    pkt_core = _pkt_core()
    try:
        lab = pkt_core.open_lab(path)
        container = pkt_core.decode(path)
    except Exception as exc:
        raise PTError(
            "INVALID_ARGUMENT",
            f"Could not open Packet Tracer project: {exc}",
            hint="Check that the file is a valid .pkt/.pka and is not corrupted",
        ) from exc

    devices = []
    ref_to_name: dict[str, str] = {}
    for device in lab.devices:
        if device.engine is not None:
            save_ref = device.engine.find("SAVE_REF_ID")
            if save_ref is not None and save_ref.text:
                ref_to_name[save_ref.text] = device.name
        ports = []
        for port in device.ports:
            address = _port_ip(port)
            ports.append(
                {
                    "type": port.type,
                    "mac": port.mac_address,
                    "ip": address["ip"],
                    "mask": address["mask"],
                    "gateway": address["gateway"],
                    "dns": address["dns"],
                }
            )
        config = _running_lines(device)
        devices.append(
            {
                "name": device.name,
                "model": device.model,
                "kind": device.kind,
                "x": device.position[0],
                "y": device.position[1],
                "power": device.powered,
                "ports": ports,
                "running_config": config[:200],
                "running_config_truncated": len(config) > 200,
            }
        )

    links = []
    for link in lab.links:
        cable = link.cable
        from_name = ref_to_name.get(cable.from_ref, "") if cable else ""
        to_name = ref_to_name.get(cable.to_ref, "") if cable else ""
        links.append(
            {
                "type": link.type,
                "cable": link.cable_type,
                "from_device": from_name,
                "to_device": to_name,
                "ports": link.port_names,
            }
        )

    summary = lab.summary()
    return {
        "path": str(path),
        "size": path.stat().st_size,
        "format": container.format_name,
        "version": lab.version,
        "summary": summary,
        "is_activity": lab.is_activity,
        "activity": {
            "password_protected": bool(lab.activity_password),
            "sections": len(lab.activity_sections),
            "scoring_nodes": len(lab.scoring_tree),
        }
        if lab.is_activity
        else None,
        "devices": devices,
        "links": links,
    }


def edit_project(
    input_path: Path,
    output_path: Path,
    operations: list[dict[str, Any]],
    *,
    allow_activity: bool = False,
    backup: bool = True,
) -> dict[str, Any]:
    if input_path.suffix.lower() == ".pka" and not allow_activity:
        raise PTError(
            "ACTIVITY_EDIT_NOT_ALLOWED",
            "Editing a .pka activity requires allow_activity=true",
            recoverable=False,
            hint="Activities may be assessed work; only edit them with explicit permission",
        )
    if not operations:
        raise PTError("INVALID_ARGUMENT", "operations must not be empty")

    pkt_core = _pkt_core()
    try:
        lab = pkt_core.open_lab(input_path)
        container = pkt_core.decode(input_path)
    except Exception as exc:
        raise PTError(
            "INVALID_ARGUMENT",
            f"Could not open Packet Tracer project: {exc}",
            hint="Check that the file is a valid .pkt/.pka and is not corrupted",
        ) from exc

    applied: list[dict[str, Any]] = []
    for index, operation in enumerate(operations):
        if not isinstance(operation, dict):
            raise PTError("INVALID_ARGUMENT", f"Operation #{index} must be an object")
        kind = str(operation.get("op") or "")
        device_name = str(operation.get("device") or "")
        device = lab.device_named(device_name) if device_name else None
        if device is None:
            raise PTError(
                "DEVICE_NOT_FOUND",
                f"Device {device_name!r} does not exist in the project",
                hint="Call pt_pkt_inspect to list device names",
            )

        if kind == "rename_device":
            new_name = str(operation.get("new_name") or "").strip()
            if not new_name:
                raise PTError("INVALID_ARGUMENT", "new_name is required")
            if lab.device_named(new_name) is not None:
                raise PTError("INVALID_ARGUMENT", f"Device {new_name!r} already exists")
            device.set_name(new_name)
            applied.append({"op": kind, "device": device_name, "new_name": new_name})
        elif kind == "move_device":
            if "x" not in operation or "y" not in operation:
                raise PTError("INVALID_ARGUMENT", "move_device requires x and y")
            x = float(operation["x"])
            y = float(operation["y"])
            device.set_position(x, y)
            applied.append({"op": kind, "device": device_name, "x": x, "y": y})
        elif kind == "set_host_ip":
            ip = operation.get("ip")
            mask = operation.get("mask")
            gateway = operation.get("gateway")
            dns = operation.get("dns")
            dhcp = operation.get("dhcp")
            port = _select_host_port(device)
            if dhcp is not True:
                if not ip or not mask:
                    raise PTError(
                        "INVALID_ARGUMENT",
                        "set_host_ip requires ip and mask unless dhcp=true",
                    )
                _set_text(port._el, "IP", _validate_ipv4(str(ip), "address"))
                _set_text(port._el, "SUBNET", _validate_mask(str(mask)))
                if gateway:
                    _set_text(port._el, "PORT_GATEWAY", _validate_ipv4(str(gateway), "gateway"))
            _set_text(port._el, "PORT_DHCP_ENABLE", "true" if dhcp is True else "false")
            if dns:
                _set_text(port._el, "PORT_DNS", _validate_ipv4(str(dns), "DNS"))
            if gateway:
                _set_text(device.engine, "GATEWAY", _validate_ipv4(str(gateway), "gateway"))
            applied.append(
                {
                    "op": kind,
                    "device": device_name,
                    "ip": ip,
                    "mask": mask,
                    "gateway": gateway,
                    "dns": dns,
                    "dhcp": dhcp is True,
                }
            )
        elif kind == "set_ios_config":
            commands = operation.get("commands")
            if not isinstance(commands, list) or not all(
                isinstance(line, str) for line in commands
            ):
                raise PTError("INVALID_ARGUMENT", "commands must be a list of strings")
            engine = device.engine
            running = engine.find("RUNNINGCONFIG") if engine is not None else None
            if running is None:
                raise PTError(
                    "UNSUPPORTED",
                    f"Device {device_name!r} has no IOS running configuration",
                )
            target = str(operation.get("target") or "both")
            targets = [running]
            startup = engine.find("STARTUPCONFIG") if engine is not None else None
            if target in {"both", "startup"} and startup is not None:
                targets.append(startup)
            from pkt_core.xml.nodes import XmlElement, XmlText

            for config_node in targets:
                for line in list(config_node.find_all("LINE")):
                    config_node.remove(line)
                for command in commands:
                    line = XmlElement(name=b"LINE")
                    line.children = [XmlText(data=command.encode("utf-8"))]
                    config_node.append(line)
                config_node._dirty = True
            applied.append(
                {
                    "op": kind,
                    "device": device_name,
                    "commands": len(commands),
                    "targets": [node.name for node in targets],
                }
            )
        elif kind == "set_power":
            power = operation.get("power")
            if not isinstance(power, bool):
                raise PTError("INVALID_ARGUMENT", "power must be true or false")
            _set_text(device.engine, "POWER", "true" if power else "false")
            applied.append({"op": kind, "device": device_name, "power": power})
        elif kind == "set_description":
            _set_text(device.engine, "DESCRIPTION", str(operation.get("description") or ""))
            applied.append({"op": kind, "device": device_name})
        else:
            raise PTError(
                "UNSUPPORTED",
                f"Unknown offline operation: {kind!r}",
                hint=(
                    "Supported: rename_device, move_device, set_host_ip, "
                    "set_ios_config, set_power, set_description"
                ),
            )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    backup_path = None
    if output_path.exists() and backup:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup_path = output_path.with_name(
            f"{output_path.stem}.backup-{stamp}{output_path.suffix}"
        )
        shutil.copy2(output_path, backup_path)

    temp_path = output_path.with_name(output_path.name + ".tmp")
    try:
        pkt_core.encode(temp_path, lab.to_xml(), fmt=container.format_name)
        os.replace(temp_path, output_path)
    except Exception as exc:
        try:
            temp_path.unlink()
        except OSError:
            pass
        raise PTError(
            "INTERNAL",
            f"Could not write edited project: {exc}",
            hint="The output file was not replaced",
        ) from exc

    try:
        check = pkt_core.open_lab(output_path)
        summary = check.summary()
    except Exception:
        summary = {}

    result = {
        "input": str(input_path),
        "output": str(output_path),
        "applied": applied,
        "summary": summary,
        "format": container.format_name,
    }
    if backup_path:
        result["backup_path"] = str(backup_path)
    return result


def diff_projects(before: Path, after: Path) -> dict[str, Any]:
    pkt_core = _pkt_core()
    try:
        diff = pkt_core.diff_labs(
            pkt_core.open_lab(before), pkt_core.open_lab(after)
        )
    except Exception as exc:
        raise PTError("INVALID_ARGUMENT", f"Could not diff projects: {exc}") from exc
    return {
        "identical": bool(diff.identical),
        "summary": list(diff.summary_lines()),
        "devices": _jsonable(diff.devices),
        "links": _jsonable(diff.links),
        "configs": _jsonable(diff.configs),
        "meta_changes": _jsonable(diff.meta_changes),
    }


def _jsonable(value: Any) -> Any:
    if dataclasses.is_dataclass(value):
        return {
            field.name: _jsonable(getattr(value, field.name))
            for field in dataclasses.fields(value)
        }
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if hasattr(value, "__dict__"):
        return {str(key): _jsonable(item) for key, item in vars(value).items()}
    return str(value)
