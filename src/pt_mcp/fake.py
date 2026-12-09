"""In-memory Packet Tracer adapter used for tests and offline development."""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field
from typing import Any

from .compat import assess_pt_version
from .errors import PTError

FAKE_PNG = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
    "/x8AAusB9Wl2n1YAAAAASUVORK5CYII="
)

MODELS: dict[str, dict[str, Any]] = {
    "2911": {
        "type": 0,
        "ports": ["GigabitEthernet0/0", "GigabitEthernet0/1", "GigabitEthernet0/2"],
    },
    "2901": {
        "type": 0,
        "ports": ["GigabitEthernet0/0", "GigabitEthernet0/1"],
    },
    "2811": {"type": 0, "ports": ["FastEthernet0/0", "FastEthernet0/1"]},
    "1941": {
        "type": 0,
        "ports": ["GigabitEthernet0/0", "GigabitEthernet0/1"],
    },
    "2960-24TT": {
        "type": 1,
        "ports": [f"FastEthernet0/{i}" for i in range(1, 25)]
        + ["GigabitEthernet0/1", "GigabitEthernet0/2"],
    },
    "2950-24": {
        "type": 1,
        "ports": [f"FastEthernet0/{i}" for i in range(1, 25)],
    },
    "3560-24PS": {
        "type": 16,
        "ports": [f"FastEthernet0/{i}" for i in range(1, 25)]
        + ["GigabitEthernet0/1", "GigabitEthernet0/2"],
    },
    "PC-PT": {"type": 8, "ports": ["FastEthernet0"]},
    "Laptop-PT": {"type": 18, "ports": ["FastEthernet0"]},
    "Server-PT": {"type": 9, "ports": ["FastEthernet0"]},
    "AccessPoint-PT": {"type": 7, "ports": ["Port 0"]},
}

MODULES: dict[str, dict[str, Any]] = {
    "HWIC-2T": {"type": 1, "ports": ["Serial0/0/0", "Serial0/0/1"]},
    "WIC-2T": {"type": 2, "ports": ["Serial0/0/0", "Serial0/0/1"]},
    "HWIC-4ESW": {"type": 1, "ports": [f"FastEthernet0/{i}" for i in range(1, 5)]},
}

LINK_TYPES = [
    "auto",
    "straight",
    "cross",
    "roll",
    "fiber",
    "phone",
    "cable",
    "serial",
    "console",
    "coaxial",
    "usb",
    "custom_io",
]

CABLE_CODES = {
    "straight": 8100,
    "cross": 8101,
    "roll": 8102,
    "fiber": 8103,
    "phone": 8104,
    "cable": 8105,
    "serial": 8106,
    "auto": 8107,
    "console": 8108,
    "wireless": 8109,
    "coaxial": 8110,
    "octal": 8111,
    "cellular": 8112,
    "usb": 8113,
    "custom_io": 8114,
}


@dataclass
class FakePort:
    name: str
    in_use: bool = False
    up: bool = True
    link_id: str | None = None
    ip: str | None = None
    mask: str | None = None

    def public(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "in_use": self.in_use,
            "light": "green" if self.up else "off",
            "portUp": self.up,
            "protocolUp": self.up,
            "ip": self.ip,
            "mask": self.mask,
        }


@dataclass
class FakeDevice:
    name: str
    model: str
    type: int
    x: float = 100
    y: float = 100
    power: bool = True
    ports: dict[str, FakePort] = field(default_factory=dict)
    gateway: str | None = None
    dns: str | None = None
    dhcp: bool = False
    hostname: str | None = None
    cli_mode: str = "user"
    current_interface: str | None = None

    def public(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "model": self.model,
            "type": self.type,
            "x": self.x,
            "y": self.y,
            "power": self.power,
            "interfaces": [port.public() for port in self.ports.values()],
        }


class FakeAdapter:
    """Small deterministic PT clone, sufficient to exercise every tool."""

    def __init__(self) -> None:
        self.devices: dict[str, FakeDevice] = {}
        self.links: list[dict[str, Any]] = []
        self.project_path: str | None = None
        self.simulation = False
        self.frames: list[dict[str, Any]] = []
        self.frame_index = 0

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _device(self, name: str) -> FakeDevice:
        device = self.devices.get(name)
        if device is None:
            raise PTError(
                "DEVICE_NOT_FOUND",
                f"Device {name!r} does not exist",
                hint="Call pt_get_topology to list current device names",
            )
        return device

    @staticmethod
    def _normalize_link_ends(link: dict[str, Any]) -> tuple[str, str, str, str]:
        from_device = str(link.get("from", {}).get("device") or link.get("device1") or "")
        from_port = str(link.get("from", {}).get("port") or link.get("port1") or "")
        to_device = str(link.get("to", {}).get("device") or link.get("device2") or "")
        to_port = str(link.get("to", {}).get("port") or link.get("port2") or "")
        return from_device, from_port, to_device, to_port

    def _known_ips(self) -> set[str]:
        ips: set[str] = set()
        for device in self.devices.values():
            for port in device.ports.values():
                if port.ip:
                    ips.add(port.ip)
            if device.gateway:
                ips.add(device.gateway)
        return ips

    def _ping_output(self, source: str, target: str) -> str:
        device = self.devices.get(source)
        if device is None:
            return "% Invalid input"
        source_ips = [p.ip for p in device.ports.values() if p.ip]
        if not source_ips and device.model not in {"2911", "2901"}:
            return "Request timed out."
        if target in self._known_ips() or target == "127.0.0.1":
            return (
                "Type escape sequence to abort.\n"
                f"Sending 5, 100-byte ICMP Echos to {target}, timeout is 2 seconds:\n"
                "!!!!!\n"
                "Success rate is 100 percent (5/5), round-trip min/avg/max = 1/1/1 ms"
            )
        return (
            "Type escape sequence to abort.\n"
            f"Sending 5, 100-byte ICMP Echos to {target}, timeout is 2 seconds:\n"
            ".....\n"
            "Success rate is 0 percent (0/5)"
        )

    # ------------------------------------------------------------------
    # Status / catalog / topology
    # ------------------------------------------------------------------
    async def status(self) -> dict[str, Any]:
        from . import __version__

        return {
            "connected": True,
            "fake": True,
            "channel": "fake",
            "server_version": __version__,
            "extension_version": "fake",
            "pt_version": "9.0.1-fake",
            "project_path": self.project_path,
            "device_count": len(self.devices),
            "link_count": len(self.links),
            "capabilities": [
                "topology.read",
                "topology.write",
                "cli.exec",
                "host.configure",
                "simulation",
                "screenshot",
                "project.save",
            ],
            "compatibility": assess_pt_version("9.0.1-fake"),
        }

    async def catalog(self, kind: str = "all") -> dict[str, Any]:
        devices = [
            {"model": model, "type": info["type"], "ports": info["ports"]}
            for model, info in MODELS.items()
        ]
        modules = [
            {"model": model, "type": info["type"], "ports": info["ports"]}
            for model, info in MODULES.items()
        ]
        links = [{"name": name, "code": code} for name, code in CABLE_CODES.items()]
        if kind == "devices":
            return {"devices": devices}
        if kind == "modules":
            return {"modules": modules}
        if kind == "links":
            return {"links": links}
        return {"devices": devices, "modules": modules, "links": links}

    async def topology(self) -> dict[str, Any]:
        devices = [device.public() for device in self.devices.values()]
        return {
            "device_count": len(devices),
            "link_count": len(self.links),
            "devices": devices,
            "links": list(self.links),
            "project_path": self.project_path,
        }

    async def device_info(self, device: str) -> dict[str, Any]:
        row = self._device(device)
        related = [
            link
            for link in self.links
            if link["from"]["device"] == device or link["to"]["device"] == device
        ]
        return {"device": row.public(), "links": related}

    # ------------------------------------------------------------------
    # Topology writes
    # ------------------------------------------------------------------
    async def add_device(
        self, name: str, model: str, x: float = 100, y: float = 100
    ) -> dict[str, Any]:
        if name in self.devices:
            raise PTError("INVALID_ARGUMENT", f"Device {name!r} already exists")
        info = MODELS.get(model)
        if info is None:
            raise PTError(
                "MODEL_NOT_FOUND",
                f"Unknown device model {model!r}",
                hint="Call pt_list_catalog(kind='devices') for supported models",
            )
        ports = {port: FakePort(port) for port in info["ports"]}
        device = FakeDevice(
            name=name, model=model, type=info["type"], x=x, y=y, ports=ports
        )
        self.devices[name] = device
        return {"name": name, "model": model, "type": info["type"]}

    async def remove_device(self, names: list[str]) -> dict[str, Any]:
        results = []
        for name in names:
            device = self.devices.get(name)
            if device is None:
                results.append({"name": name, "ok": False, "error": "Device not found"})
                continue
            self.links = [
                link
                for link in self.links
                if link["from"]["device"] != name and link["to"]["device"] != name
            ]
            del self.devices[name]
            results.append({"name": name, "ok": True})
        return {
            "total": len(results),
            "succeeded": sum(1 for row in results if row["ok"]),
            "failed": sum(1 for row in results if not row["ok"]),
            "results": results,
        }

    async def rename_device(self, device: str, new_name: str) -> dict[str, Any]:
        if new_name in self.devices:
            raise PTError("INVALID_ARGUMENT", f"Device {new_name!r} already exists")
        row = self._device(device)
        self.devices.pop(device)
        row.name = new_name
        self.devices[new_name] = row
        for link in self.links:
            for end in ("from", "to"):
                if link[end]["device"] == device:
                    link[end]["device"] = new_name
        return {"old_name": device, "new_name": new_name}

    async def move_device(self, device: str, x: float, y: float) -> dict[str, Any]:
        row = self._device(device)
        row.x, row.y = x, y
        return {"device": device, "x": x, "y": y}

    async def set_power(self, device: str, power: bool) -> dict[str, Any]:
        row = self._device(device)
        row.power = power
        for port in row.ports.values():
            port.up = power
        return {"device": device, "power": power}

    async def add_module(self, device: str, slot: str, model: str) -> dict[str, Any]:
        row = self._device(device)
        info = MODULES.get(model)
        if info is None:
            raise PTError("MODEL_NOT_FOUND", f"Unknown module model {model!r}")
        for port in info["ports"]:
            row.ports.setdefault(port, FakePort(port))
        return {"device": device, "slot": slot, "model": model, "ports": info["ports"]}

    async def add_link(
        self,
        device1: str,
        port1: str,
        device2: str,
        port2: str,
        cable: str = "auto",
    ) -> dict[str, Any]:
        if cable not in CABLE_CODES:
            raise PTError("LINK_INVALID", f"Unknown cable type {cable!r}")
        left = self._device(device1)
        right = self._device(device2)
        if port1 not in left.ports:
            raise PTError("PORT_NOT_FOUND", f"{device1} has no port {port1!r}")
        if port2 not in right.ports:
            raise PTError("PORT_NOT_FOUND", f"{device2} has no port {port2!r}")
        if left.ports[port1].in_use:
            raise PTError("LINK_INVALID", f"{device1}:{port1} is already connected")
        if right.ports[port2].in_use:
            raise PTError("LINK_INVALID", f"{device2}:{port2} is already connected")
        actual = cable
        if cable == "auto":
            interconnect = {1, 3, 4, 5, 16}
            actual = (
                "cross"
                if left.type in interconnect and right.type in interconnect
                else "straight"
            )
        link_id = f"link-{len(self.links) + 1}"
        link = {
            "id": link_id,
            "from": {"device": device1, "port": port1},
            "to": {"device": device2, "port": port2},
            "cable": actual,
            "up": True,
        }
        self.links.append(link)
        left.ports[port1].in_use = True
        right.ports[port2].in_use = True
        left.ports[port1].link_id = link_id
        right.ports[port2].link_id = link_id
        return link

    async def remove_link(self, links: list[dict[str, str]]) -> dict[str, Any]:
        removed = 0
        for ref in links:
            device_name = str(ref.get("device") or "")
            port_name = str(ref.get("port") or "")
            device = self.devices.get(device_name)
            if device is None or port_name not in device.ports:
                continue
            link_id = device.ports[port_name].link_id
            if not link_id:
                continue
            for link in list(self.links):
                if link["id"] == link_id:
                    self.links.remove(link)
                    for end in ("from", "to"):
                        owner = self.devices.get(link[end]["device"])
                        if owner and link[end]["port"] in owner.ports:
                            owner.ports[link[end]["port"]].in_use = False
                            owner.ports[link[end]["port"]].link_id = None
                    removed += 1
                    break
        return {"removed": removed, "links": list(self.links)}

    # ------------------------------------------------------------------
    # Host configuration
    # ------------------------------------------------------------------
    async def configure_host(
        self,
        device: str,
        *,
        ip: str | None = None,
        mask: str | None = None,
        gateway: str | None = None,
        dns: str | None = None,
        dhcp_enabled: bool | None = None,
        port: str | None = None,
    ) -> dict[str, Any]:
        row = self._device(device)
        if port is None:
            port = next(iter(row.ports))
        if port not in row.ports:
            raise PTError("PORT_NOT_FOUND", f"{device} has no port {port!r}")
        if ip is not None:
            try:
                ipaddress.IPv4Address(ip)
            except ValueError as exc:
                raise PTError("INVALID_ARGUMENT", f"Invalid IPv4 address {ip!r}") from exc
        if mask is not None:
            try:
                ipaddress.IPv4Network(f"0.0.0.0/{mask}")
            except ValueError as exc:
                raise PTError("INVALID_ARGUMENT", f"Invalid subnet mask {mask!r}") from exc
        if dhcp_enabled is not None:
            row.dhcp = dhcp_enabled
        if ip is not None:
            row.ports[port].ip = ip
        if mask is not None:
            row.ports[port].mask = mask
        if gateway is not None:
            row.gateway = gateway
        if dns is not None:
            row.dns = dns
        return {
            "device": device,
            "port": port,
            "ip": row.ports[port].ip,
            "mask": row.ports[port].mask,
            "gateway": row.gateway,
            "dns": row.dns,
            "dhcp": row.dhcp,
        }

    # ------------------------------------------------------------------
    # CLI
    # ------------------------------------------------------------------
    async def cli_exec(
        self, device: str, commands: list[str], *, timeout_ms: int = 30000
    ) -> dict[str, Any]:
        row = self._device(device)
        results = []
        for command in commands:
            output, ok = self._run_command(row, command)
            results.append(
                {
                    "command": command,
                    "output": output,
                    "prompt": "#" if row.cli_mode != "user" else ">",
                    "done": True,
                    "ok": ok,
                }
            )
        return {"device": device, "results": results}

    def _run_command(self, row: FakeDevice, command: str) -> tuple[str, bool]:
        text = command.strip()
        lowered = text.lower()
        if not text:
            return "", True
        if lowered in {"enable", "en"}:
            row.cli_mode = "enable"
            return "", True
        if lowered in {"configure terminal", "conf t", "config t"}:
            row.cli_mode = "config"
            return "Enter configuration commands, one per line. End with CNTL/Z.", True
        if lowered == "end":
            row.cli_mode = "enable"
            row.current_interface = None
            return "", True
        if lowered == "exit":
            row.current_interface = None
            return "", True
        if lowered.startswith(
            (
                "ip dhcp pool ",
                "network ",
                "default-router ",
                "dns-server ",
                "router ospf ",
                "ip route ",
            )
        ):
            return "", True
        if lowered.startswith("hostname "):
            row.hostname = text.split(None, 1)[1]
            return "", True
        if lowered.startswith("interface "):
            name = text.split(None, 1)[1]
            if name not in row.ports:
                return f"% Invalid interface: {name}", False
            row.current_interface = name
            return "", True
        if lowered.startswith("ip address "):
            parts = text.split()
            if len(parts) != 4 or row.current_interface is None:
                return "% Incomplete command.", False
            row.ports[row.current_interface].ip = parts[2]
            row.ports[row.current_interface].mask = parts[3]
            return "", True
        if lowered in {"no shutdown", "no shut"}:
            if row.current_interface:
                row.ports[row.current_interface].up = True
            return "", True
        if lowered == "shutdown":
            if row.current_interface:
                row.ports[row.current_interface].up = False
            return "", True
        if lowered.startswith("show ip interface brief"):
            lines = [
                "Interface              IP-Address      OK? Method Status                Protocol"
            ]
            for port in row.ports.values():
                ip = port.ip or "unassigned"
                status = "up" if port.up else "administratively down"
                lines.append(f"{port.name:<22} {ip:<15} YES manual {status:<21} up")
            return "\n".join(lines), True
        if lowered.startswith("show running-config"):
            lines = [f"hostname {row.hostname or row.name}", "!"]
            for port in row.ports.values():
                lines.append(f"interface {port.name}")
                if port.ip:
                    lines.append(f" ip address {port.ip} {port.mask or '255.255.255.0'}")
                lines.append("!")
            return "\n".join(lines), True
        if lowered.startswith("ping "):
            target = text.split(None, 1)[1]
            return self._ping_output(row.name, target), True
        if lowered in {"write memory", "copy running-config startup-config", "wr"}:
            return "Building configuration...\n[OK]", True
        if lowered in {"ipconfig", "ipconfig /all"}:
            port = next(iter(row.ports.values()))
            return (
                f"FastEthernet0: {port.ip or '0.0.0.0'} / {port.mask or '0.0.0.0'}"
                f" gateway {row.gateway or '0.0.0.0'}"
            ), True
        return f"% Invalid input detected at '^' marker.\n{text}", False

    async def host_command(self, device: str, command: str) -> dict[str, Any]:
        row = self._device(device)
        output, ok = self._run_command(row, command)
        return {"device": device, "command": command, "output": output, "ok": ok, "done": True}

    async def ping(
        self, source: str, target: str, *, timeout_ms: int = 15000
    ) -> dict[str, Any]:
        output = self._ping_output(source, target)
        return {
            "source": source,
            "target": target,
            "success": "100 percent" in output or "!!!!!" in output,
            "output": output,
        }

    async def verify_connectivity(
        self, source: str, targets: list[str], *, timeout_ms: int = 15000
    ) -> dict[str, Any]:
        results = [await self.ping(source, target) for target in targets]
        passed = sum(1 for row in results if row["success"])
        return {
            "source": source,
            "total": len(results),
            "passed": passed,
            "failed": len(results) - passed,
            "results": results,
        }

    # ------------------------------------------------------------------
    # Project / screenshot / simulation
    # ------------------------------------------------------------------
    async def new_project(self, confirm: bool = False) -> dict[str, Any]:
        if not confirm:
            raise PTError(
                "INVALID_ARGUMENT",
                "new_project requires confirm=true because unsaved changes are discarded",
            )
        self.devices.clear()
        self.links.clear()
        self.project_path = None
        return {"new": True}

    async def open_project(self, path: str) -> dict[str, Any]:
        self.project_path = path
        return {"path": path, "opened": True}

    async def save_project(self, path: str | None = None) -> dict[str, Any]:
        if path:
            self.project_path = path
        return {"saved": True, "path": self.project_path, "fake": True}

    async def screenshot(self, fmt: str = "PNG") -> dict[str, Any]:
        normalized = "JPG" if fmt.upper() == "JPEG" else fmt.upper()
        if normalized not in {"PNG", "JPG"}:
            raise PTError("INVALID_ARGUMENT", "format must be PNG or JPG")
        return {
            "format": normalized,
            "mime_type": "image/png" if normalized == "PNG" else "image/jpeg",
            "data": FAKE_PNG,
            "bytes": 68,
            "fake": True,
        }

    async def set_simulation_mode(self, enabled: bool) -> dict[str, Any]:
        self.simulation = enabled
        return {"mode": "simulation" if enabled else "realtime"}

    async def send_pdu(self, source: str, destination: str) -> dict[str, Any]:
        self._device(source)
        self._device(destination)
        self.simulation = True
        frame = {
            "index": len(self.frames),
            "source": source,
            "destination": destination,
            "trafficType": "ICMP",
            "status": "accepted",
        }
        self.frames.append(frame)
        return {
            "message": f"ICMP PDU added from {source} to {destination}",
            "simulationModeEnabled": True,
            "frame": frame,
        }

    async def step_simulation(self, direction: str, steps: int = 1) -> dict[str, Any]:
        if not self.simulation:
            raise PTError("INVALID_ARGUMENT", "Not in simulation mode")
        if direction == "reset":
            self.frame_index = 0
            return {"message": "Simulation reset"}
        count = max(1, min(int(steps), 100))
        if direction == "forward":
            self.frame_index = min(len(self.frames), self.frame_index + count)
        elif direction == "backward":
            self.frame_index = max(0, self.frame_index - count)
        else:
            raise PTError("INVALID_ARGUMENT", f"Unknown direction {direction!r}")
        return {
            "message": f"{direction} {count} step(s)",
            "currentFrameIndex": self.frame_index,
            "frameCount": len(self.frames),
        }

    async def simulation_status(self) -> dict[str, Any]:
        return {
            "mode": "simulation" if self.simulation else "realtime",
            "frameCount": len(self.frames),
            "currentFrameIndex": self.frame_index,
        }

    async def pdu_results(self, types: list[str] | None = None) -> dict[str, Any]:
        allowed = {item.upper() for item in (types or [])}
        frames = [
            frame
            for frame in self.frames
            if not allowed or str(frame["trafficType"]).upper() in allowed
        ]
        return {"totalFrames": len(frames), "shown": len(frames), "frames": frames}
