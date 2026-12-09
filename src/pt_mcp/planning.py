"""Topology planning, validation and configuration generation.

This module is deliberately independent of the MCP and of a live Packet Tracer
process. It produces a deterministic plan that can be inspected, validated,
turned into IOS/host configuration, or deployed through an adapter.
"""

from __future__ import annotations

import ipaddress
import itertools
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from .errors import PTError

Template = Literal["single_lan", "multi_lan", "star"]
Routing = Literal["none", "static", "ospf"]

TEMPLATES: dict[str, str] = {
    "single_lan": "One router with one switched LAN.",
    "multi_lan": "Several routers in a chain, each with its own switched LAN.",
    "star": "A hub router with branch routers, each with its own switched LAN.",
}

ROUTER_PORTS: dict[str, tuple[str, ...]] = {
    "2911": ("GigabitEthernet0/0", "GigabitEthernet0/1", "GigabitEthernet0/2"),
    "2901": ("GigabitEthernet0/0", "GigabitEthernet0/1"),
    "1941": ("GigabitEthernet0/0", "GigabitEthernet0/1"),
    "2811": ("FastEthernet0/0", "FastEthernet0/1"),
    "Router-PT": (
        "FastEthernet0/0",
        "FastEthernet0/1",
        "FastEthernet0/2",
        "FastEthernet0/3",
    ),
}

SWITCH_PORTS: dict[str, tuple[str, ...]] = {
    "2960-24TT": tuple(f"FastEthernet0/{i}" for i in range(1, 25))
    + ("GigabitEthernet0/1", "GigabitEthernet0/2"),
    "3560-24PS": tuple(f"FastEthernet0/{i}" for i in range(1, 25))
    + ("GigabitEthernet0/1", "GigabitEthernet0/2"),
}

HOST_MODELS: dict[str, str] = {
    "PC-PT": "pc",
    "Laptop-PT": "laptop",
    "Server-PT": "server",
}


class PlanRequest(BaseModel):
    """Input for :func:`plan_topology`."""

    name: str = Field("lab", description="Plan/project name")
    template: Template = "single_lan"
    routers: int = Field(1, ge=1, le=8)
    pcs_per_lan: int = Field(2, ge=0, le=24)
    servers: int = Field(0, ge=0, le=16)
    dhcp: bool = False
    routing: Routing = "static"
    router_model: str = "2911"
    switch_model: str = "2960-24TT"
    base_network: str = "192.168.0.0/16"
    p2p_network: str = "10.0.0.0/16"
    lan_prefix: int = Field(24, ge=24, le=30)
    p2p_prefix: int = Field(30, ge=28, le=30)

    @field_validator("base_network", "p2p_network")
    @classmethod
    def _valid_network(cls, value: str) -> str:
        try:
            return str(ipaddress.IPv4Network(value, strict=False))
        except ValueError as exc:
            raise ValueError(f"Invalid IPv4 network: {value!r}") from exc


class PlannedInterface(BaseModel):
    port: str
    ip: str | None = None
    mask: str | None = None


class PlannedDevice(BaseModel):
    name: str
    model: str
    category: Literal["router", "switch", "host"]
    role: str
    x: float
    y: float
    interfaces: list[PlannedInterface] = Field(default_factory=list)
    gateway: str | None = None
    dhcp: bool = False
    config: list[str] = Field(default_factory=list)
    lan: int | None = None


class PlannedLink(BaseModel):
    from_device: str
    from_port: str
    to_device: str
    to_port: str
    cable: Literal["straight", "cross", "serial", "fiber", "phone", "coaxial"]
    purpose: Literal["lan", "access", "wan"]


class SubnetInfo(BaseModel):
    cidr: str
    kind: Literal["lan", "p2p"]
    purpose: str


class DhcpPool(BaseModel):
    name: str
    network: str
    mask: str
    gateway: str
    dns: str = "8.8.8.8"


class ValidationIssue(BaseModel):
    code: str
    severity: Literal["error", "warning"]
    message: str
    hint: str | None = None


class TopologyPlan(BaseModel):
    name: str
    template: Template
    routing: Routing
    devices: list[PlannedDevice] = Field(default_factory=list)
    links: list[PlannedLink] = Field(default_factory=list)
    subnets: list[SubnetInfo] = Field(default_factory=list)
    dhcp_pools: list[DhcpPool] = Field(default_factory=list)
    validation: list[ValidationIssue] = Field(default_factory=list)
    summary: dict[str, Any] = Field(default_factory=dict)

    @property
    def is_valid(self) -> bool:
        return not any(issue.severity == "error" for issue in self.validation)


def validate_request(request: PlanRequest) -> list[ValidationIssue]:
    """Check a request before trying to build it."""

    issues: list[ValidationIssue] = []
    if request.router_model not in ROUTER_PORTS:
        issues.append(
            ValidationIssue(
                code="UNSUPPORTED_ROUTER_MODEL",
                severity="error",
                message=f"Router model {request.router_model!r} is not supported",
                hint=f"Choose one of: {', '.join(ROUTER_PORTS)}",
            )
        )
    if request.switch_model not in SWITCH_PORTS:
        issues.append(
            ValidationIssue(
                code="UNSUPPORTED_SWITCH_MODEL",
                severity="error",
                message=f"Switch model {request.switch_model!r} is not supported",
                hint=f"Choose one of: {', '.join(SWITCH_PORTS)}",
            )
        )
    if request.template == "single_lan" and request.routers > 1:
        issues.append(
            ValidationIssue(
                code="TEMPLATE_ROUTER_COUNT",
                severity="warning",
                message="single_lan uses one router; extra routers are ignored",
            )
        )
    effective_routers = 1 if request.template == "single_lan" else request.routers
    router_ports = ROUTER_PORTS.get(request.router_model, ())
    switch_ports = SWITCH_PORTS.get(request.switch_model, ())
    if request.template == "star" and request.routers > 1:
        required_hub_ports = request.routers
        if required_hub_ports > len(router_ports):
            issues.append(
                ValidationIssue(
                    code="ROUTER_PORT_CAPACITY",
                    severity="error",
                    message=(
                        f"star needs {required_hub_ports} hub router ports, "
                        f"but {request.router_model} has {len(router_ports)}"
                    ),
                    hint="Use fewer routers or a model with more ports",
                )
            )
    if request.template == "multi_lan" and effective_routers > 2:
        middle_ports = 3
        if len(router_ports) < middle_ports:
            issues.append(
                ValidationIssue(
                    code="ROUTER_PORT_CAPACITY",
                    severity="error",
                    message=(
                        f"a chain of {effective_routers} routers needs middle routers "
                        f"with {middle_ports} ports, but {request.router_model} has "
                        f"{len(router_ports)}"
                    ),
                    hint="Use 2911/Router-PT or fewer routers",
                )
            )
    max_hosts = len([p for p in switch_ports if p.startswith("FastEthernet")])
    hosts_per_lan = request.pcs_per_lan + (
        (request.servers + effective_routers - 1) // effective_routers
    )
    if hosts_per_lan > max_hosts:
        issues.append(
            ValidationIssue(
                code="SWITCH_PORT_CAPACITY",
                severity="error",
                message=(
                    f"a LAN can have at most {max_hosts} hosts on "
                    f"{request.switch_model}, requested {hosts_per_lan}"
                ),
            )
        )
    try:
        base = ipaddress.IPv4Network(request.base_network, strict=False)
        if request.lan_prefix < base.prefixlen:
            raise ValueError
        lan_subnets = list(
            itertools.islice(base.subnets(new_prefix=request.lan_prefix), effective_routers)
        )
        if len(lan_subnets) < effective_routers:
            issues.append(
                ValidationIssue(
                    code="LAN_SUBNET_CAPACITY",
                    severity="error",
                    message=f"{request.base_network} cannot hold {effective_routers} LANs",
                )
            )
    except ValueError:
        issues.append(
            ValidationIssue(
                code="INVALID_BASE_NETWORK",
                severity="error",
                message=f"{request.base_network} cannot be split into /{request.lan_prefix} LANs",
            )
        )
    try:
        p2p = ipaddress.IPv4Network(request.p2p_network, strict=False)
        if request.p2p_prefix < p2p.prefixlen:
            raise ValueError
        needed_p2p = max(0, effective_routers - 1)
        available_p2p = sum(
            1
            for _ in itertools.islice(
                p2p.subnets(new_prefix=request.p2p_prefix), needed_p2p
            )
        )
        if available_p2p < needed_p2p:
            issues.append(
                ValidationIssue(
                    code="P2P_SUBNET_CAPACITY",
                    severity="error",
                    message=(
                        f"{request.p2p_network} cannot hold {needed_p2p} "
                        "point-to-point links"
                    ),
                )
            )
    except ValueError:
        issues.append(
            ValidationIssue(
                code="INVALID_P2P_NETWORK",
                severity="error",
                message=f"Invalid point-to-point network {request.p2p_network!r}",
            )
        )
    if request.dhcp and effective_routers == 0:
        issues.append(
            ValidationIssue(
                code="DHCP_WITHOUT_ROUTER",
                severity="error",
                message="DHCP requires at least one router",
            )
        )
    return issues


def plan_topology(request: PlanRequest) -> TopologyPlan:
    """Build a deterministic plan, returning validation issues instead of raising."""

    request = PlanRequest.model_validate(request)
    issues = validate_request(request)
    if any(issue.severity == "error" for issue in issues):
        return TopologyPlan(
            name=request.name,
            template=request.template,
            routing=request.routing,
            validation=issues,
            summary={"devices": 0, "links": 0, "errors": len(issues)},
        )

    effective_routers = 1 if request.template == "single_lan" else request.routers
    base = ipaddress.IPv4Network(request.base_network, strict=False)
    lan_subnets = list(
        itertools.islice(base.subnets(new_prefix=request.lan_prefix), effective_routers)
    )
    p2p_base = ipaddress.IPv4Network(request.p2p_network, strict=False)
    router_ports = ROUTER_PORTS[request.router_model]

    devices: list[PlannedDevice] = []
    links: list[PlannedLink] = []
    subnets = [
        SubnetInfo(cidr=str(net), kind="lan", purpose=f"LAN {index + 1}")
        for index, net in enumerate(lan_subnets)
    ]
    routers: list[PlannedDevice] = []

    for index, net in enumerate(lan_subnets):
        router = PlannedDevice(
            name=f"R{index + 1}",
            model=request.router_model,
            category="router",
            role="router",
            x=240 + index * 360,
            y=140,
            lan=index,
        )
        _add_interface(
            router,
            router_ports[0],
            str(net.network_address + 1),
            str(net.netmask),
        )
        routers.append(router)
        devices.append(router)

        switch = PlannedDevice(
            name=f"SW{index + 1}",
            model=request.switch_model,
            category="switch",
            role="switch",
            x=240 + index * 360,
            y=300,
            lan=index,
        )
        devices.append(switch)
        links.append(
            PlannedLink(
                from_device=router.name,
                from_port=router_ports[0],
                to_device=switch.name,
                to_port="GigabitEthernet0/1",
                cable="straight",
                purpose="lan",
            )
        )

    # Inter-router links and point-to-point addressing.
    p2p_iter = p2p_base.subnets(new_prefix=request.p2p_prefix)
    router_links: list[tuple[int, int, str, str, ipaddress.IPv4Network]] = []
    if effective_routers > 1:
        pairs: list[tuple[int, int]] = []
        if request.template == "star":
            pairs = [(0, index) for index in range(1, effective_routers)]
        else:
            pairs = [(index, index + 1) for index in range(effective_routers - 1)]
        for hub_index, branch_index in pairs:
            p2p_net = next(p2p_iter, None)
            if p2p_net is None:
                break
            if request.template == "star":
                hub_port_index = 1 + branch_index - 1
                branch_port_index = 1
            else:
                # In a chain the middle router needs one port towards each
                # neighbour; reusing port 1 would cable the same port twice.
                hub_port_index = 1 if hub_index == 0 else 2
                branch_port_index = 1
            hub_port = router_ports[hub_port_index]
            branch_port = router_ports[branch_port_index]
            hub_ip = str(p2p_net.network_address + 1)
            branch_ip = str(p2p_net.network_address + 2)
            _add_interface(
                routers[hub_index], hub_port, hub_ip, str(p2p_net.netmask)
            )
            _add_interface(
                routers[branch_index], branch_port, branch_ip, str(p2p_net.netmask)
            )
            router_links.append(
                (hub_index, branch_index, hub_ip, branch_ip, p2p_net)
            )
            links.append(
                PlannedLink(
                    from_device=routers[hub_index].name,
                    from_port=hub_port,
                    to_device=routers[branch_index].name,
                    to_port=branch_port,
                    cable="cross",
                    purpose="wan",
                )
            )
            subnets.append(
                SubnetInfo(
                    cidr=str(p2p_net),
                    kind="p2p",
                    purpose=f"{routers[hub_index].name} ↔ {routers[branch_index].name}",
                )
            )

    # Hosts, distributed across LANs, with deterministic IPs.
    server_counts = [0] * effective_routers
    for server_offset in range(request.servers):
        server_counts[server_offset % effective_routers] += 1
    pc_index = 0
    server_index = 0
    for lan_index, net in enumerate(lan_subnets):
        host_count = request.pcs_per_lan
        host_specs: list[tuple[str, str, str]] = []
        for _ in range(host_count):
            pc_index += 1
            host_specs.append((f"PC{pc_index}", "PC-PT", f"PC{pc_index}"))
        for _ in range(server_counts[lan_index]):
            server_index += 1
            host_specs.append(
                (f"Server{server_index}", "Server-PT", f"Server{server_index}")
            )
        for offset, (name, model, role) in enumerate(host_specs):
            host_ip = str(net.network_address + 10 + offset)
            switch_port = f"FastEthernet0/{offset + 1}"
            host = PlannedDevice(
                name=name,
                model=model,
                category="host",
                role=role.lower(),
                x=80 + lan_index * 360 + offset * 90,
                y=480,
                gateway=str(net.network_address + 1),
                dhcp=request.dhcp,
                lan=lan_index,
            )
            _add_interface(host, "FastEthernet0", host_ip, str(net.netmask))
            devices.append(host)
            links.append(
                PlannedLink(
                    from_device=host.name,
                    from_port="FastEthernet0",
                    to_device=routers[lan_index].name.replace("R", "SW", 1),
                    to_port=switch_port,
                    cable="straight",
                    purpose="access",
                )
            )

    plan = TopologyPlan(
        name=request.name,
        template=request.template,
        routing=request.routing,
        devices=devices,
        links=links,
        subnets=subnets,
        validation=issues,
    )
    plan.dhcp_pools = _dhcp_pools(plan, request)
    _attach_configs(plan, request, lan_subnets, router_links)
    plan.validation.extend(validate_plan(plan))
    plan.summary = _summary(plan)
    return plan


def validate_plan(plan: TopologyPlan | dict[str, Any]) -> list[ValidationIssue]:
    """Structural validation for a plan produced by :func:`plan_topology`."""

    if isinstance(plan, dict):
        plan = TopologyPlan.model_validate(plan)
    issues: list[ValidationIssue] = []
    if not plan.devices:
        issues.append(
            ValidationIssue(
                code="EMPTY_PLAN",
                severity="error",
                message="The plan has no devices",
            )
        )
        return issues
    names = [device.name for device in plan.devices]
    if len(names) != len(set(names)):
        issues.append(
            ValidationIssue(
                code="DUPLICATE_DEVICE",
                severity="error",
                message="Device names must be unique",
            )
        )
    by_name = {device.name: device for device in plan.devices}
    ports: dict[tuple[str, str], str] = {}
    ips: dict[str, str] = {}
    for link in plan.links:
        if link.from_device not in by_name or link.to_device not in by_name:
            issues.append(
                ValidationIssue(
                    code="LINK_DEVICE_MISSING",
                    severity="error",
                    message=(
                        "Link references an unknown device: "
                        f"{link.from_device} ↔ {link.to_device}"
                    ),
                )
            )
            continue
        for device_name, port in (
            (link.from_device, link.from_port),
            (link.to_device, link.to_port),
        ):
            key = (device_name, port)
            if key in ports:
                issues.append(
                    ValidationIssue(
                        code="PORT_USED_TWICE",
                        severity="error",
                        message=f"{device_name}:{port} is used by more than one link",
                    )
                )
            ports[key] = link.to_device if device_name == link.from_device else link.from_device
        if not _device_has_port(by_name[link.from_device], link.from_port):
            issues.append(
                ValidationIssue(
                    code="PORT_NOT_FOUND",
                    severity="error",
                    message=f"{link.from_device} has no port {link.from_port}",
                )
            )
        if not _device_has_port(by_name[link.to_device], link.to_port):
            issues.append(
                ValidationIssue(
                    code="PORT_NOT_FOUND",
                    severity="error",
                    message=f"{link.to_device} has no port {link.to_port}",
                )
            )
    for device in plan.devices:
        for interface in device.interfaces:
            if not interface.ip:
                continue
            if interface.ip in ips:
                issues.append(
                    ValidationIssue(
                        code="DUPLICATE_IP",
                        severity="error",
                        message=(
                            f"IP {interface.ip} is used by {device.name} and "
                            f"{ips[interface.ip]}"
                        ),
                    )
                )
            ips[interface.ip] = device.name
            try:
                network = ipaddress.IPv4Network(
                    f"{interface.ip}/{interface.mask}", strict=False
                )
                if ipaddress.IPv4Address(interface.ip) not in network:
                    raise ValueError
            except ValueError:
                issues.append(
                    ValidationIssue(
                        code="INVALID_INTERFACE",
                        severity="error",
                        message=f"Invalid interface address on {device.name}:{interface.port}",
                    )
                )
    for host in (device for device in plan.devices if device.category == "host"):
        if host.gateway:
            try:
                iface = host.interfaces[0]
                network = ipaddress.IPv4Network(
                    f"{iface.ip}/{iface.mask}", strict=False
                )
                if ipaddress.IPv4Address(host.gateway) not in network:
                    issues.append(
                        ValidationIssue(
                            code="GATEWAY_OUTSIDE_SUBNET",
                            severity="error",
                            message=f"{host.name} gateway {host.gateway} is outside its subnet",
                        )
                    )
            except (IndexError, ValueError):
                pass
    return issues


def generate_configs(plan: TopologyPlan | dict[str, Any]) -> dict[str, Any]:
    """Return IOS command blocks and host settings for a plan."""

    if isinstance(plan, dict):
        plan = TopologyPlan.model_validate(plan)
    ios: dict[str, list[str]] = {}
    hosts: dict[str, dict[str, Any]] = {}
    for device in plan.devices:
        if device.category == "router" and device.config:
            ios[device.name] = list(device.config)
        elif device.category == "switch" and device.config:
            ios[device.name] = list(device.config)
        elif device.category == "host":
            interface = device.interfaces[0] if device.interfaces else None
            hosts[device.name] = {
                "port": interface.port if interface else "FastEthernet0",
                "ip": interface.ip if interface else None,
                "mask": interface.mask if interface else None,
                "gateway": device.gateway,
                "dhcp": device.dhcp,
            }
    return {"ios": ios, "hosts": hosts}


async def deploy_plan(
    adapter: Any,
    plan: TopologyPlan,
    *,
    save_path: str | None = None,
    verify: bool = True,
) -> dict[str, Any]:
    """Deploy a validated plan through an adapter (live PT or FakeAdapter)."""

    issues = validate_plan(plan)
    errors = [issue for issue in issues if issue.severity == "error"]
    if errors:
        raise PTError(
            "PLAN_INVALID",
            "The plan has validation errors and was not deployed",
            details={"errors": [issue.model_dump() for issue in errors]},
        )
    status = await adapter.status()
    if not status.get("connected"):
        raise PTError(
            "NOT_CONNECTED",
            "Packet Tracer is not connected",
            hint="Open Packet Tracer with the MCP Bridge extension, then retry",
        )
    topology = await adapter.topology()
    if topology.get("device_count", 0):
        raise PTError(
            "PRECONDITION_FAILED",
            "pt_full_build deploys only into an empty project",
            hint="Create a new project first, or add the plan devices manually",
        )

    created: list[str] = []
    for device in plan.devices:
        await adapter.add_device(device.name, device.model, device.x, device.y)
        created.append(device.name)
    for link in plan.links:
        await adapter.add_link(
            link.from_device,
            link.from_port,
            link.to_device,
            link.to_port,
            link.cable,
        )
    configured_hosts: list[str] = []
    for device in plan.devices:
        if device.category != "host":
            continue
        interface = device.interfaces[0] if device.interfaces else None
        await adapter.configure_host(
            device.name,
            ip=None if device.dhcp else (interface.ip if interface else None),
            mask=None if device.dhcp else (interface.mask if interface else None),
            gateway=device.gateway,
            dhcp_enabled=device.dhcp,
            port=interface.port if interface else None,
        )
        configured_hosts.append(device.name)
    configured_ios: list[str] = []
    for device in plan.devices:
        if device.category in {"router", "switch"} and device.config:
            await adapter.cli_exec(device.name, device.config)
            configured_ios.append(device.name)
    if save_path:
        await adapter.save_project(save_path)

    verification = None
    if verify:
        hosts = [d for d in plan.devices if d.category == "host"]
        if hosts:
            first = hosts[0]
            targets = [
                d.gateway
                for d in hosts
                if d.gateway and d.name != first.name
            ][:1]
            if targets:
                verification = await adapter.verify_connectivity(
                    first.name, targets, timeout_ms=15000
                )
    return {
        "deployed": True,
        "devices": created,
        "links": len(plan.links),
        "configured_hosts": configured_hosts,
        "configured_ios": configured_ios,
        "saved_to": save_path,
        "verification": verification,
    }


def _add_interface(device: PlannedDevice, port: str, ip: str, mask: str) -> None:
    device.interfaces.append(PlannedInterface(port=port, ip=ip, mask=mask))


def _device_has_port(device: PlannedDevice, port: str) -> bool:
    return port in {
        interface.port for interface in device.interfaces
    } or port in ROUTER_PORTS.get(device.model, ()) or port in SWITCH_PORTS.get(
        device.model, ()
    ) or port in {"FastEthernet0"}


def _dhcp_pools(plan: TopologyPlan, request: PlanRequest) -> list[DhcpPool]:
    if not request.dhcp:
        return []
    pools: list[DhcpPool] = []
    for index, subnet in enumerate(plan.subnets):
        if subnet.kind != "lan":
            continue
        network = ipaddress.IPv4Network(subnet.cidr)
        pools.append(
            DhcpPool(
                name=f"LAN{index + 1}",
                network=str(network.network_address),
                mask=str(network.netmask),
                gateway=str(network.network_address + 1),
            )
        )
    return pools


def _attach_configs(
    plan: TopologyPlan,
    request: PlanRequest,
    lan_subnets: list[ipaddress.IPv4Network],
    router_links: list[tuple[int, int, str, str, ipaddress.IPv4Network]],
) -> None:
    routers = [d for d in plan.devices if d.category == "router"]
    for index, router in enumerate(routers):
        commands = ["enable", "configure terminal", f"hostname {router.name}"]
        for interface in router.interfaces:
            commands.extend(
                [
                    f"interface {interface.port}",
                    f"ip address {interface.ip} {interface.mask}",
                    "no shutdown",
                    "exit",
                ]
            )
        if request.dhcp:
            pool = next(
                (p for p in plan.dhcp_pools if p.name == f"LAN{index + 1}"), None
            )
            if pool:
                commands.extend(
                    [
                        f"ip dhcp pool {pool.name}",
                        f"network {pool.network} {pool.mask}",
                        f"default-router {pool.gateway}",
                        f"dns-server {pool.dns}",
                        "exit",
                    ]
                )
        if request.routing == "static":
            commands.extend(_static_routes(index, routers, lan_subnets, router_links))
        elif request.routing == "ospf":
            commands.append("router ospf 1")
            for interface in router.interfaces:
                if not interface.ip:
                    continue
                network = ipaddress.IPv4Network(
                    f"{interface.ip}/{interface.mask}", strict=False
                )
                commands.extend(
                    [
                        f"network {network.network_address} "
                        f"{network.hostmask} area 0"
                    ]
                )
            commands.append("exit")
        commands.extend(["end", "write memory"])
        router.config = commands
    for device in plan.devices:
        if device.category == "switch":
            device.config = [
                "enable",
                "configure terminal",
                f"hostname {device.name}",
                "interface GigabitEthernet0/1",
                "no shutdown",
                "exit",
                "end",
                "write memory",
            ]


def _static_routes(
    index: int,
    routers: list[PlannedDevice],
    lan_subnets: list[ipaddress.IPv4Network],
    router_links: list[tuple[int, int, str, str, ipaddress.IPv4Network]],
) -> list[str]:
    commands: list[str] = []
    for target_index in range(len(routers)):
        if target_index == index:
            continue
        next_hop = _next_hop(index, target_index, router_links)
        if next_hop is None:
            continue
        commands.extend(
            [
                f"ip route {target_lan(lan_subnets, target_index).network_address} "
                f"{target_lan(lan_subnets, target_index).netmask} {next_hop}"
            ]
        )
    return commands


def target_lan(
    lan_subnets: list[ipaddress.IPv4Network], index: int
) -> ipaddress.IPv4Network:
    return lan_subnets[index]


def _next_hop(
    source: int,
    target: int,
    router_links: list[tuple[int, int, str, str, ipaddress.IPv4Network]],
) -> str | None:
    for a, b, a_ip, b_ip, _ in router_links:
        if a == source and b == target:
            return b_ip
        if b == source and a == target:
            return a_ip
    # Star or chain: route via the first directly connected neighbour.
    for a, b, a_ip, b_ip, _ in router_links:
        if a == source:
            return b_ip
        if b == source:
            return a_ip
    return None


async def health_check(adapter: Any) -> dict[str, Any]:
    """Inspect the live topology for common lab defects."""

    topology = await adapter.topology()
    devices = topology.get("devices", [])
    links = topology.get("links", [])
    issues: list[dict[str, Any]] = []
    linked: set[str] = set()
    for link in links:
        for end in ("from", "to"):
            endpoint = link.get(end) or {}
            name = endpoint.get("device")
            if name:
                linked.add(name)
    ip_owners: dict[str, list[str]] = {}
    for device in devices:
        name = str(device.get("name") or "")
        for interface in device.get("interfaces", []):
            ip = interface.get("ip")
            if ip:
                ip_owners.setdefault(str(ip), []).append(name)
            if interface.get("in_use") and (
                interface.get("portUp") is False
                or interface.get("protocolUp") is False
            ):
                issues.append(
                    {
                        "code": "LINK_DOWN",
                        "severity": "error",
                        "device": name,
                        "port": interface.get("name"),
                        "message": "A cabled interface is down",
                    }
                )
        if name and name not in linked:
            issues.append(
                {
                    "code": "DEVICE_UNLINKED",
                    "severity": "warning",
                    "device": name,
                    "message": "Device has no links",
                }
            )
    for ip, owners in ip_owners.items():
        if len(owners) > 1:
            issues.append(
                {
                    "code": "DUPLICATE_IP",
                    "severity": "error",
                    "ip": ip,
                    "devices": owners,
                    "message": "The same IP is configured on multiple devices",
                }
            )
    return {
        "device_count": len(devices),
        "link_count": len(links),
        "issues": issues,
        "errors": sum(1 for issue in issues if issue["severity"] == "error"),
        "warnings": sum(1 for issue in issues if issue["severity"] == "warning"),
        "healthy": not any(issue["severity"] == "error" for issue in issues),
    }


async def diff_plan(adapter: Any, plan: TopologyPlan | dict[str, Any]) -> dict[str, Any]:
    """Compare a planned topology with the live Packet Tracer canvas."""

    if isinstance(plan, dict):
        plan = TopologyPlan.model_validate(plan)
    topology = await adapter.topology()
    live_devices = {
        str(device.get("name")): device
        for device in topology.get("devices", [])
        if device.get("name")
    }
    planned_devices = {device.name: device for device in plan.devices}
    missing = sorted(set(planned_devices) - set(live_devices))
    extra = sorted(set(live_devices) - set(planned_devices))
    mismatched: list[dict[str, Any]] = []
    for name in sorted(set(planned_devices) & set(live_devices)):
        planned = planned_devices[name]
        live = live_devices[name]
        if live.get("model") and live.get("model") != planned.model:
            mismatched.append(
                {
                    "device": name,
                    "field": "model",
                    "planned": planned.model,
                    "live": live.get("model"),
                }
            )
        live_ips = {
            str(interface.get("ip"))
            for interface in live.get("interfaces", [])
            if interface.get("ip")
        }
        planned_ips = {
            interface.ip for interface in planned.interfaces if interface.ip
        }
        if planned_ips - live_ips:
            mismatched.append(
                {
                    "device": name,
                    "field": "ip",
                    "planned": sorted(planned_ips),
                    "live": sorted(live_ips),
                }
            )
    live_links = {
        _normalize_live_link(link) for link in topology.get("links", [])
    }
    planned_links = {
        _normalize_planned_link(link) for link in plan.links
    }
    missing_links = sorted(planned_links - live_links)
    extra_links = sorted(live_links - planned_links)
    match = not (missing or extra or mismatched or missing_links or extra_links)
    return {
        "match": match,
        "summary": {
            "planned_devices": len(planned_devices),
            "live_devices": len(live_devices),
            "planned_links": len(planned_links),
            "live_links": len(live_links),
        },
        "devices": {
            "missing": missing,
            "extra": extra,
            "mismatched": mismatched,
        },
        "links": {
            "missing": missing_links,
            "extra": extra_links,
        },
    }


def _normalize_live_link(link: dict[str, Any]) -> tuple[str, str, str, str]:
    start = link.get("from") or {}
    end = link.get("to") or {}
    left = (str(start.get("device") or ""), str(start.get("port") or ""))
    right = (str(end.get("device") or ""), str(end.get("port") or ""))
    return (left + right) if left <= right else (right + left)


def _normalize_planned_link(link: PlannedLink) -> tuple[str, str, str, str]:
    left = (link.from_device, link.from_port)
    right = (link.to_device, link.to_port)
    return (left + right) if left <= right else (right + left)


def _summary(plan: TopologyPlan) -> dict[str, Any]:
    return {
        "devices": len(plan.devices),
        "routers": sum(1 for d in plan.devices if d.category == "router"),
        "switches": sum(1 for d in plan.devices if d.category == "switch"),
        "hosts": sum(1 for d in plan.devices if d.category == "host"),
        "links": len(plan.links),
        "subnets": len(plan.subnets),
        "dhcp_pools": len(plan.dhcp_pools),
        "errors": sum(1 for i in plan.validation if i.severity == "error"),
        "warnings": sum(1 for i in plan.validation if i.severity == "warning"),
    }
