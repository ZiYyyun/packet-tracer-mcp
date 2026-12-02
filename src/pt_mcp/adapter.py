"""Packet Tracer adapter: translates tool operations into bridge calls."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from .bridge import Bridge
from .compat import assess_pt_version
from .errors import PTError

LOG = logging.getLogger(__name__)

REJECTION_MARKERS = (
    "% invalid input",
    "% incomplete command",
    "% ambiguous command",
    "% unknown command",
    "% error",
    "error:",
)


class ExtensionAdapter:
    """Adapter backed by the live Packet Tracer Script Module."""

    def __init__(self, bridge: Bridge) -> None:
        self.bridge = bridge

    async def _call(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        timeout: float | None = None,
        idempotent: bool = False,
    ) -> dict[str, Any]:
        return await self.bridge.call(
            method, params, timeout=timeout, idempotent=idempotent
        )

    # ------------------------------------------------------------------
    # Status / catalog / topology
    # ------------------------------------------------------------------
    async def status(self) -> dict[str, Any]:
        from . import __version__

        local: dict[str, Any] = {
            "server_version": __version__,
            "connected": False,
            "channel": self.bridge.channel,
            "port": self.bridge.port,
            "mailbox": str(self.bridge.settings.mailbox_dir),
            "peer": dict(self.bridge.peer_info),
        }
        if not self.bridge.ws_connected and not self.bridge.mailbox_alive():
            local["hint"] = (
                "Open Packet Tracer and enable Extensions > Scripting > "
                "Configure PT Script Modules, then open Extensions > Packet Tracer MCP Bridge."
            )
            return local
        try:
            data = await self._call("system.status", {}, timeout=2.0, idempotent=True)
        except PTError as exc:
            local["error"] = exc.to_dict()
            return local
        result = dict(data)
        result["connected"] = True
        result["channel"] = self.bridge.channel
        result["server_version"] = __version__
        result["port"] = self.bridge.port
        result["peer"] = dict(self.bridge.peer_info)
        result["compatibility"] = assess_pt_version(result.get("pt_version"))
        return result

    async def catalog(self, kind: str = "all") -> dict[str, Any]:
        return await self._call("catalog.list", {"kind": kind}, idempotent=True)

    async def topology(self) -> dict[str, Any]:
        return await self._call("topology.snapshot", {}, idempotent=True)

    async def device_info(self, device: str) -> dict[str, Any]:
        return await self._call("device.info", {"device": device}, idempotent=True)

    # ------------------------------------------------------------------
    # Topology writes
    # ------------------------------------------------------------------
    async def add_device(
        self, name: str, model: str, x: float = 100, y: float = 100
    ) -> dict[str, Any]:
        return await self._call(
            "device.add", {"name": name, "model": model, "x": x, "y": y}
        )

    async def remove_device(self, names: list[str]) -> dict[str, Any]:
        return await self._call("device.remove", {"names": names})

    async def rename_device(self, device: str, new_name: str) -> dict[str, Any]:
        return await self._call(
            "device.rename", {"device": device, "new_name": new_name}
        )

    async def move_device(self, device: str, x: float, y: float) -> dict[str, Any]:
        return await self._call("device.move", {"device": device, "x": x, "y": y})

    async def set_power(self, device: str, power: bool) -> dict[str, Any]:
        return await self._call("device.setPower", {"device": device, "power": power})

    async def add_module(self, device: str, slot: str, model: str) -> dict[str, Any]:
        return await self._call(
            "module.add", {"device": device, "slot": slot, "model": model}
        )

    async def add_link(
        self,
        device1: str,
        port1: str,
        device2: str,
        port2: str,
        cable: str = "auto",
    ) -> dict[str, Any]:
        return await self._call(
            "link.add",
            {
                "device1": device1,
                "port1": port1,
                "device2": device2,
                "port2": port2,
                "cable": cable,
            },
        )

    async def remove_link(self, links: list[dict[str, str]]) -> dict[str, Any]:
        return await self._call("link.remove", {"links": links})

    # ------------------------------------------------------------------
    # Host / CLI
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
        params: dict[str, Any] = {"device": device}
        if ip is not None:
            params["ip"] = ip
        if mask is not None:
            params["mask"] = mask
        if gateway is not None:
            params["gateway"] = gateway
        if dns is not None:
            params["dns"] = dns
        if dhcp_enabled is not None:
            params["dhcp_enabled"] = dhcp_enabled
        if port is not None:
            params["port"] = port
        return await self._call("host.configure", params)

    async def cli_exec(
        self,
        device: str,
        commands: list[str],
        *,
        timeout_ms: int = 30000,
    ) -> dict[str, Any]:
        if not commands:
            raise PTError("INVALID_ARGUMENT", "commands must not be empty")
        await self._call("cli.begin", {"device": device}, timeout=10.0)
        results: list[dict[str, Any]] = []
        per_command = max(2.0, min(12.0, (timeout_ms / 1000.0) / len(commands)))
        try:
            for command in commands:
                await self._call(
                    "cli.send", {"device": device, "command": command}, timeout=10.0
                )
                await asyncio.sleep(0.15)
                deadline = time.monotonic() + per_command
                output = ""
                prompt = ""
                done = False
                while time.monotonic() < deadline:
                    read = await self._call(
                        "cli.read", {"device": device}, timeout=10.0
                    )
                    output = str(read.get("output") or "")
                    prompt = str(read.get("prompt") or "")
                    done = bool(read.get("done"))
                    if done:
                        break
                    await asyncio.sleep(0.15)
                if not done:
                    try:
                        await self._call(
                            "cli.interrupt", {"device": device}, timeout=5.0
                        )
                    except PTError:
                        LOG.debug("Could not interrupt CLI after timeout", exc_info=True)
                results.append(
                    {
                        "command": command,
                        "output": output,
                        "prompt": prompt,
                        "done": done,
                        "ok": _looks_accepted(output),
                    }
                )
                if not done:
                    break
        finally:
            try:
                await self._call("cli.finish", {"device": device}, timeout=5.0)
            except PTError:
                LOG.debug("Could not finish CLI session", exc_info=True)
        return {"device": device, "results": results}

    async def host_command(self, device: str, command: str) -> dict[str, Any]:
        result = await self.cli_exec(device, [command], timeout_ms=15000)
        rows = result.get("results") or []
        first = rows[0] if rows else {}
        return {
            "device": device,
            "command": command,
            "output": first.get("output", ""),
            "ok": bool(first.get("ok", False)),
            "done": bool(first.get("done", False)),
        }

    async def ping(
        self, source: str, target: str, *, timeout_ms: int = 15000
    ) -> dict[str, Any]:
        result = await self.cli_exec(
            source, [f"ping {target}"], timeout_ms=timeout_ms
        )
        rows = result.get("results") or []
        output = str(rows[0].get("output", "")) if rows else ""
        return {
            "source": source,
            "target": target,
            "success": _ping_succeeded(output),
            "output": output,
        }

    async def verify_connectivity(
        self, source: str, targets: list[str], *, timeout_ms: int = 15000
    ) -> dict[str, Any]:
        results = []
        for target in targets:
            results.append(await self.ping(source, target, timeout_ms=timeout_ms))
        passed = sum(1 for row in results if row["success"])
        return {
            "source": source,
            "total": len(results),
            "passed": passed,
            "failed": len(results) - passed,
            "results": results,
        }

    # ------------------------------------------------------------------
    # Project files
    # ------------------------------------------------------------------
    async def new_project(self, confirm: bool = False) -> dict[str, Any]:
        return await self._call("project.new", {"confirm": confirm})

    async def open_project(self, path: str) -> dict[str, Any]:
        return await self._call("project.open", {"path": path})

    async def save_project(self, path: str | None = None) -> dict[str, Any]:
        if path:
            return await self._call("project.save_as", {"path": path})
        return await self._call("project.save", {})

    async def screenshot(self, fmt: str = "PNG") -> dict[str, Any]:
        return await self._call("screenshot.capture", {"format": fmt}, idempotent=True)

    # ------------------------------------------------------------------
    # Simulation
    # ------------------------------------------------------------------
    async def set_simulation_mode(self, enabled: bool) -> dict[str, Any]:
        return await self._call("simulation.setMode", {"enabled": enabled})

    async def send_pdu(self, source: str, destination: str) -> dict[str, Any]:
        return await self._call(
            "simulation.sendPdu", {"source": source, "destination": destination}
        )

    async def step_simulation(self, direction: str, steps: int = 1) -> dict[str, Any]:
        return await self._call(
            "simulation.step", {"direction": direction, "steps": steps}
        )

    async def simulation_status(self) -> dict[str, Any]:
        return await self._call("simulation.status", {}, idempotent=True)

    async def pdu_results(self, types: list[str] | None = None) -> dict[str, Any]:
        return await self._call(
            "simulation.pduResults", {"types": types or []}, idempotent=True
        )


def _looks_accepted(output: str) -> bool:
    lowered = output.lower()
    return not any(marker in lowered for marker in REJECTION_MARKERS)


def _ping_succeeded(output: str) -> bool:
    lowered = output.lower()
    if not lowered.strip():
        return False
    if "100 percent" in lowered or "0% packet loss" in lowered or "0 % packet loss" in lowered:
        return True
    if "reply from" in lowered and "request timed out" not in lowered:
        return True
    if "!!!!!" in output and "....." not in output:
        return True
    return False
