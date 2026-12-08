"""Offline .pkt/.pka inspection, building and editing.

The container engine is vendored from dsh-ptforge (MIT): it ships the PT 8.1
skeleton, device templates and the Twofish-EAX codec. It can open PT 9.x files
too and re-encodes them without changing their XML version. Keep this module
free of MCP concerns so it can be tested and used from plain Python.
"""

from __future__ import annotations

import ipaddress
import os
import shutil
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any

from .errors import PTError
from .pkt import catalog as pkt_catalog
from .pkt import edit as pkt_edit
from .pkt import spec as pkt_spec
from .pkt import state as pkt_state
from .pkt.ptcrypto import ptfile as pkt_file


def _set_text(parent: ET.Element, tag: str, value: str) -> ET.Element:
    element = parent.find(tag)
    if element is None:
        element = ET.SubElement(parent, tag)
    element.text = str(value)
    return element


def _device_map(root: ET.Element) -> dict[str, ET.Element]:
    found: dict[str, ET.Element] = {}
    for device in root.findall("NETWORK/DEVICES/DEVICE"):
        engine = device.find("ENGINE")
        name = engine.findtext("NAME") if engine is not None else None
        if name:
            found[name] = device
    return found


def _device(root: ET.Element, name: str) -> ET.Element:
    devices = _device_map(root)
    for device_name, element in devices.items():
        if device_name.casefold() == name.casefold():
            return element
    raise PTError(
        "DEVICE_NOT_FOUND",
        f"Device {name!r} does not exist in the project",
        hint="Call pt_pkt_inspect to list device names",
    )


def _engine(device: ET.Element) -> ET.Element:
    engine = device.find("ENGINE")
    if engine is None:
        raise PTError("UNSUPPORTED", "Device has no ENGINE block")
    return engine


def _save_ref_map(root: ET.Element) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for device in root.findall("NETWORK/DEVICES/DEVICE"):
        engine = device.find("ENGINE")
        if engine is None:
            continue
        name = engine.findtext("NAME")
        ref = engine.findtext("SAVE_REF_ID")
        if name and ref:
            mapping[ref] = name
    return mapping


def _link_rows(root: ET.Element) -> list[dict[str, Any]]:
    refs = _save_ref_map(root)
    rows: list[dict[str, Any]] = []
    for link in root.findall("NETWORK/LINKS/LINK"):
        cable = link.find("CABLE")
        if cable is None:
            continue
        ports = [element.text or "" for element in cable.findall("PORT")]
        rows.append(
            {
                "type": link.findtext("TYPE"),
                "cable": cable.findtext("TYPE"),
                "from_device": refs.get(cable.findtext("FROM") or "", ""),
                "to_device": refs.get(cable.findtext("TO") or "", ""),
                "ports": ports,
                "from_port": ports[0] if ports else "",
                "to_port": ports[1] if len(ports) > 1 else "",
                "up": (cable.findtext("FUNCTIONAL") or "true").lower() == "true",
            }
        )
    return rows


def inspect_project(path: Path) -> dict[str, Any]:
    try:
        root = pkt_file.decode(path)
        pkt_state.describe(root)
    except Exception as exc:
        raise PTError(
            "INVALID_ARGUMENT",
            f"Could not open Packet Tracer project: {exc}",
            hint="Check that the file is a valid .pkt/.pka and is not corrupted",
        ) from exc

    devices = []
    for device in root.findall("NETWORK/DEVICES/DEVICE"):
        engine = device.find("ENGINE")
        if engine is None:
            continue
        name = engine.findtext("NAME") or ""
        try:
            row = pkt_state.device_state(root, name)
        except Exception:
            row = {"interfaces": [], "config_lines": []}
        coord = engine.find("COORD_SETTINGS")
        type_element = engine.find("TYPE")
        x_text = coord.findtext("X_COORD") if coord is not None else None
        y_text = coord.findtext("Y_COORD") if coord is not None else None
        devices.append(
            {
                "name": name,
                "model": type_element.get("model") if type_element is not None else None,
                "kind": type_element.text if type_element is not None else None,
                "x": float(x_text) if x_text else None,
                "y": float(y_text) if y_text else None,
                "power": (engine.findtext("POWER") or "true").lower() == "true",
                "description": engine.findtext("DESCRIPTION") or "",
                "interfaces": row.get("interfaces", []),
                "static_routes": row.get("static_routes", []),
                "running_config": (row.get("config_lines") or [])[:5000],
                "running_config_truncated": len(row.get("config_lines") or []) > 5000,
            }
        )

    links = _link_rows(root)
    version = root.findtext("VERSION") or ""
    suffix = path.suffix.lower()
    password = root.findtext(".//PASSWORD") or ""
    is_activity = suffix == ".pka"
    return {
        "path": str(path),
        "size": path.stat().st_size,
        "format": "pka" if suffix == ".pka" else "pkt",
        "version": version,
        "summary": {
            "root_tag": root.tag,
            "version": version,
            "is_activity": is_activity,
            "devices": len(devices),
            "links": len(links),
        },
        "is_activity": is_activity,
        "activity": {"password_protected": bool(password)}
        if is_activity
        else None,
        "devices": devices,
        "links": links,
    }


def build_project(
    spec_data: dict[str, Any],
    output_path: Path,
    *,
    backup: bool = True,
) -> dict[str, Any]:
    if output_path.suffix.lower() != ".pkt":
        raise PTError(
            "INVALID_ARGUMENT",
            "Offline building currently supports .pkt only",
            hint="Use pt_pkt_edit for .pka activities",
        )
    if not isinstance(spec_data, dict):
        raise PTError("INVALID_ARGUMENT", "spec must be an object")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    backup_path = (
        _backup_existing(output_path) if backup and output_path.exists() else None
    )
    temp = output_path.with_name(output_path.name + ".tmp")
    try:
        pkt_spec.build_from_spec(spec_data, temp)
        os.replace(temp, output_path)
    except Exception as exc:
        try:
            temp.unlink()
        except OSError:
            pass
        raise PTError(
            "INVALID_ARGUMENT",
            f"Could not build .pkt: {exc}",
            hint=(
                "Spec format: {\"devices\":[{\"model\":\"2911\",\"name\":\"R1\","
                "\"config\":[...]}],\"links\":[{\"from\":\"R1\",\"to\":\"SW1\"}]}"
            ),
        ) from exc
    info = inspect_project(output_path)
    result = {
        "output": str(output_path),
        "devices": info["summary"]["devices"],
        "links": info["summary"]["links"],
        "version": info["version"],
        "summary": info["summary"],
    }
    if backup_path:
        result["backup_path"] = str(backup_path)
    return result


_CABLE_MAP = {
    "eStraightThrough": "straight",
    "eCrossOver": "cross",
    "eSerial": "serial",
    "eFiber": "fiber",
    "ePhone": "phone",
    "eCoaxial": "coaxial",
}
_PC_KINDS = {"pc", "laptop", "server", "tablet", "smartphone"}


def repair_project(
    input_path: Path,
    output_path: Path,
    *,
    backup: bool = True,
) -> dict[str, Any]:
    """Rebuild a mixed/foreign .pkt on the internal PT 8.1.1 skeleton.

    PT rejects some files that combine a 9.x version string with older or
    minimal device templates. Rebuilding through the internal spec engine
    produces a self-consistent 8.1.1 document while preserving devices,
    positions, IOS config, PC IPv4 settings and links.
    """
    if input_path.suffix.lower() == ".pka":
        raise PTError(
            "UNSUPPORTED",
            "Repairing .pka activities is not supported; only .pkt",
        )
    info = inspect_project(input_path)
    spec_data = _spec_from_inspection(info)
    result = build_project(spec_data, output_path, backup=backup)
    result["source_version"] = info["version"]
    result["repaired_to_version"] = result["version"]
    return result


def _spec_from_inspection(info: dict[str, Any]) -> dict[str, Any]:
    devices: list[dict[str, Any]] = []
    for device in info["devices"]:
        entry: dict[str, Any] = {
            "model": device["model"],
            "name": device["name"],
        }
        if device.get("x") is not None:
            entry["x"] = device["x"]
        if device.get("y") is not None:
            entry["y"] = device["y"]
        if device.get("running_config"):
            entry["config"] = list(device["running_config"])
        if str(device.get("kind") or "").lower() in _PC_KINDS:
            for interface in device.get("interfaces", []):
                if interface.get("ip") and not interface.get("dhcp"):
                    gateway = interface.get("gateway") or ""
                    entry["ipv4"] = (
                        f"{interface['ip']} {interface.get('mask') or ''} {gateway}"
                    ).strip()
                    break
        devices.append(entry)

    links: list[dict[str, Any]] = []
    for link in info["links"]:
        links.append(
            {
                "from": link["from_device"],
                "to": link["to_device"],
                "fromPort": link.get("from_port"),
                "toPort": link.get("to_port"),
                "cable": _CABLE_MAP.get(link.get("cable") or "", "straight"),
            }
        )
    return {
        "name": Path(info["path"]).stem,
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

    try:
        root = pkt_file.decode(input_path)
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
        device = _device(root, device_name) if device_name else None
        if device is None:
            raise PTError("INVALID_ARGUMENT", f"Operation #{index} needs 'device'")

        if kind == "rename_device":
            new_name = str(operation.get("new_name") or "").strip()
            if not new_name:
                raise PTError("INVALID_ARGUMENT", "new_name is required")
            if any(
                name.casefold() == new_name.casefold()
                for name in _device_map(root)
            ):
                raise PTError("INVALID_ARGUMENT", f"Device {new_name!r} already exists")
            pkt_edit.rename(device, new_name)
            applied.append({"op": kind, "device": device_name, "new_name": new_name})
        elif kind == "move_device":
            if "x" not in operation or "y" not in operation:
                raise PTError("INVALID_ARGUMENT", "move_device requires x and y")
            engine = _engine(device)
            coord = engine.find("COORD_SETTINGS")
            if coord is None:
                coord = ET.SubElement(engine, "COORD_SETTINGS")
            _set_text(coord, "X_COORD", f"{float(operation['x']):.2f}")
            _set_text(coord, "Y_COORD", f"{float(operation['y']):.2f}")
            applied.append(
                {"op": kind, "device": device_name, "x": operation["x"], "y": operation["y"]}
            )
        elif kind == "set_host_ip":
            port_name = _choose_host_port(device, operation.get("port"), pkt_catalog)
            ip = operation.get("ip")
            mask = operation.get("mask")
            gateway = operation.get("gateway")
            dns = operation.get("dns")
            dhcp = operation.get("dhcp")
            if dhcp is not True:
                if not ip or not mask:
                    raise PTError(
                        "INVALID_ARGUMENT",
                        "set_host_ip requires ip and mask unless dhcp=true",
                    )
                _validate_ipv4(str(ip), "address")
                _validate_mask(str(mask))
                pkt_edit.set_ipv4(
                    device,
                    port_name,
                    str(ip),
                    str(mask),
                    str(gateway) if gateway else None,
                )
            else:
                engine = _engine(device)
                if ip is not None:
                    _set_text(
                        _port_element(device, port_name, pkt_catalog), "IP", str(ip)
                    )
                if mask is not None:
                    _set_text(
                        _port_element(device, port_name, pkt_catalog), "SUBNET", str(mask)
                    )
                if gateway:
                    gateway_port = _port_element(device, port_name, pkt_catalog)
                    _set_text(gateway_port, "PORT_GATEWAY", str(gateway))
                    _set_text(engine, "GATEWAY", str(gateway))
            port_el = _port_element(device, port_name, pkt_catalog)
            _set_text(port_el, "PORT_DHCP_ENABLE", "true" if dhcp is True else "false")
            if dns:
                _set_text(port_el, "PORT_DNS", _validate_ipv4(str(dns), "DNS"))
            applied.append(
                {
                    "op": kind,
                    "device": device_name,
                    "port": port_name,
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
            engine = _engine(device)
            if engine.find("RUNNINGCONFIG") is None:
                raise PTError(
                    "UNSUPPORTED",
                    f"Device {device_name!r} has no IOS running configuration",
                )
            target = str(operation.get("target") or "both")
            tags = ["RUNNINGCONFIG"]
            if target in {"both", "startup"} and engine.find("STARTUPCONFIG") is not None:
                tags.append("STARTUPCONFIG")
            for tag in tags:
                pkt_edit.set_config(device, commands, tag=tag, replace=True)
            applied.append(
                {
                    "op": kind,
                    "device": device_name,
                    "commands": len(commands),
                    "targets": tags,
                }
            )
        elif kind == "set_power":
            power = operation.get("power")
            if not isinstance(power, bool):
                raise PTError("INVALID_ARGUMENT", "power must be true or false")
            _set_text(_engine(device), "POWER", "true" if power else "false")
            applied.append({"op": kind, "device": device_name, "power": power})
        elif kind == "set_description":
            _set_text(_engine(device), "DESCRIPTION", str(operation.get("description") or ""))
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
    backup_path = _backup_existing(output_path) if backup and output_path.exists() else None
    temp = output_path.with_name(output_path.name + ".tmp")
    try:
        pkt_file.encode(root, temp)
        os.replace(temp, output_path)
    except Exception as exc:
        try:
            temp.unlink()
        except OSError:
            pass
        raise PTError(
            "INTERNAL",
            f"Could not write edited project: {exc}",
            hint="The output file was not replaced",
        ) from exc

    check = inspect_project(output_path)
    result = {
        "input": str(input_path),
        "output": str(output_path),
        "applied": applied,
        "summary": check["summary"],
        "version": check["version"],
    }
    if backup_path:
        result["backup_path"] = str(backup_path)
    return result


def diff_projects(before: Path, after: Path) -> dict[str, Any]:
    try:
        left = _snapshot(pkt_file.decode(before))
        right = _snapshot(pkt_file.decode(after))
    except Exception as exc:
        raise PTError("INVALID_ARGUMENT", f"Could not diff projects: {exc}") from exc

    added = sorted(set(right["devices"]) - set(left["devices"]))
    removed = sorted(set(left["devices"]) - set(right["devices"]))
    changed = []
    configs = []
    for name in sorted(set(left["devices"]) & set(right["devices"])):
        left_device = left["devices"][name]
        right_device = right["devices"][name]
        fields = {}
        for field in ("model", "kind", "x", "y", "power", "description"):
            if left_device[field] != right_device[field]:
                fields[field] = [left_device[field], right_device[field]]
        if left_device["interfaces"] != right_device["interfaces"]:
            fields["interfaces"] = [
                left_device["interfaces"],
                right_device["interfaces"],
            ]
        if fields:
            changed.append({"device": name, "fields": fields})
        if left_device["config"] != right_device["config"]:
            configs.append({"device": name})

    links_added = sorted(right["links"] - left["links"])
    links_removed = sorted(left["links"] - right["links"])
    summary = []
    if added:
        summary.append(f"devices added: {', '.join(added)}")
    if removed:
        summary.append(f"devices removed: {', '.join(removed)}")
    if changed:
        summary.append(f"devices changed: {', '.join(item['device'] for item in changed)}")
    if links_added:
        summary.append(f"links added: {len(links_added)}")
    if links_removed:
        summary.append(f"links removed: {len(links_removed)}")
    if configs:
        summary.append(f"configs changed: {', '.join(item['device'] for item in configs)}")
    if not summary:
        summary.append("projects are identical")
    return {
        "identical": not (
            added
            or removed
            or changed
            or links_added
            or links_removed
            or configs
            or left["version"] != right["version"]
        ),
        "summary": summary,
        "devices": {"added": added, "removed": removed, "changed": changed},
        "links": {"added": links_added, "removed": links_removed},
        "configs": configs,
        "meta_changes": {
            "version": [left["version"], right["version"]],
        }
        if left["version"] != right["version"]
        else {},
    }


def _snapshot(root: ET.Element) -> dict[str, Any]:
    devices: dict[str, dict[str, Any]] = {}
    device_map = _device_map(root)
    for name, device in device_map.items():
        try:
            row = pkt_state.device_state(root, name)
        except Exception:
            row = {"interfaces": [], "config_lines": []}
        engine = _engine(device)
        coord = engine.find("COORD_SETTINGS")
        type_element = engine.find("TYPE")
        devices[name] = {
            "model": type_element.get("model") if type_element is not None else None,
            "kind": type_element.text if type_element is not None else None,
            "x": coord.findtext("X_COORD") if coord is not None else None,
            "y": coord.findtext("Y_COORD") if coord is not None else None,
            "power": (engine.findtext("POWER") or "true").lower() == "true",
            "description": engine.findtext("DESCRIPTION") or "",
            "interfaces": tuple(
                (
                    item.get("name"),
                    item.get("ip"),
                    item.get("mask"),
                    item.get("gateway"),
                    item.get("shutdown"),
                    item.get("description"),
                )
                for item in row.get("interfaces", [])
            ),
            "config": tuple(row.get("config_lines") or []),
        }
    links = set()
    for row in _link_rows(root):
        links.add(
            (
                row["from_device"],
                row["from_port"],
                row["to_device"],
                row["to_port"],
                row["cable"],
            )
        )
    return {
        "version": root.findtext("VERSION") or "",
        "devices": devices,
        "links": links,
    }


def _choose_host_port(device: ET.Element, requested: Any, catalog: Any) -> str:
    names = [name for name in catalog.port_names(device) if name]
    if requested:
        for name in names:
            if name.casefold() == str(requested).casefold():
                return name
        raise PTError("PORT_NOT_FOUND", f"Interface {requested!r} not found")
    for name in names:
        if name.startswith(("FastEthernet", "GigabitEthernet", "Ethernet")):
            return name
    if names:
        return names[0]
    raise PTError("PORT_NOT_FOUND", "Device has no configurable port")


def _port_element(device: ET.Element, port_name: str, catalog: Any) -> ET.Element:
    index = catalog.port_index(device, port_name)
    ports = catalog.ports(device)
    if index is None or index >= len(ports):
        raise PTError("PORT_NOT_FOUND", f"Interface {port_name!r} not found")
    return ports[index]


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


def _backup_existing(path: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.stem}.backup-{stamp}{path.suffix}")
    shutil.copy2(path, backup)
    return backup
