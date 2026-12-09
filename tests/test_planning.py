"""Tests for offline planning, validation, configuration and deployment."""

from __future__ import annotations

import pytest

from pt_mcp.errors import PTError
from pt_mcp.fake import FakeAdapter
from pt_mcp.planning import (
    PlanRequest,
    deploy_plan,
    diff_plan,
    generate_configs,
    health_check,
    plan_topology,
    validate_plan,
)


def test_single_lan_plan() -> None:
    plan = plan_topology(
        PlanRequest(
            name="single",
            template="single_lan",
            routers=1,
            pcs_per_lan=2,
            routing="static",
        )
    )
    assert plan.is_valid
    assert plan.summary["devices"] == 4
    assert plan.summary["links"] == 3
    assert {device.name for device in plan.devices} == {"R1", "SW1", "PC1", "PC2"}
    configs = generate_configs(plan)
    assert "R1" in configs["ios"]
    assert "SW1" in configs["ios"]
    assert configs["hosts"]["PC1"]["ip"] == "192.168.0.10"


def test_multi_lan_plan_has_unique_router_ports_and_routes() -> None:
    plan = plan_topology(
        PlanRequest(
            name="multi",
            template="multi_lan",
            routers=3,
            pcs_per_lan=1,
            routing="static",
        )
    )
    assert plan.is_valid
    router_links = [link for link in plan.links if link.purpose == "wan"]
    assert len(router_links) == 2
    endpoints = [
        (link.from_device, link.from_port) for link in router_links
    ] + [(link.to_device, link.to_port) for link in router_links]
    assert len(endpoints) == len(set(endpoints))
    configs = generate_configs(plan)
    assert any(line.startswith("ip route ") for line in configs["ios"]["R2"])


def test_dhcp_and_ospf_plan() -> None:
    plan = plan_topology(
        PlanRequest(
            name="ospf",
            template="multi_lan",
            routers=2,
            pcs_per_lan=2,
            dhcp=True,
            routing="ospf",
        )
    )
    assert plan.is_valid
    assert len(plan.dhcp_pools) == 2
    configs = generate_configs(plan)
    assert any("ip dhcp pool LAN1" in line for line in configs["ios"]["R1"])
    assert any("router ospf 1" in line for line in configs["ios"]["R1"])


def test_invalid_model_returns_errors_instead_of_raising() -> None:
    plan = plan_topology(
        PlanRequest(
            router_model="not-a-router",
            template="single_lan",
            pcs_per_lan=1,
        )
    )
    assert plan.is_valid is False
    assert any(issue.code == "UNSUPPORTED_ROUTER_MODEL" for issue in plan.validation)
    assert plan.devices == []


def test_validate_plan_detects_duplicate_ips() -> None:
    plan = plan_topology(
        PlanRequest(template="single_lan", pcs_per_lan=2, routing="none")
    )
    data = plan.model_dump(mode="json")
    data["devices"][2]["interfaces"][0]["ip"] = data["devices"][3]["interfaces"][0]["ip"]
    issues = validate_plan(data)
    assert any(issue.code == "DUPLICATE_IP" for issue in issues)


@pytest.mark.asyncio
async def test_deploy_plan_to_fake_adapter() -> None:
    adapter = FakeAdapter()
    plan = plan_topology(
        PlanRequest(template="single_lan", pcs_per_lan=2, routing="none")
    )
    result = await deploy_plan(adapter, plan, verify=False)
    assert result["deployed"] is True
    assert len(adapter.devices) == 4
    assert len(adapter.links) == 3


@pytest.mark.asyncio
async def test_health_and_plan_diff_after_deploy() -> None:
    adapter = FakeAdapter()
    plan = plan_topology(
        PlanRequest(template="single_lan", pcs_per_lan=2, routing="none")
    )
    await deploy_plan(adapter, plan, verify=False)
    health = await health_check(adapter)
    assert health["device_count"] == 4
    assert health["errors"] == 0
    diff = await diff_plan(adapter, plan)
    assert diff["match"] is True
    assert diff["devices"]["missing"] == []
    assert diff["links"]["missing"] == []


@pytest.mark.asyncio
async def test_full_build_refuses_non_empty_project() -> None:
    adapter = FakeAdapter()
    await adapter.add_device("EXISTING", "2911")
    plan = plan_topology(
        PlanRequest(template="single_lan", pcs_per_lan=1, routing="none")
    )
    with pytest.raises(PTError) as exc:
        await deploy_plan(adapter, plan, verify=False)
    assert exc.value.code == "PRECONDITION_FAILED"
