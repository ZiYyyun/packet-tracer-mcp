from __future__ import annotations

import pytest

from pt_mcp.fake import FakeAdapter


@pytest.mark.asyncio
async def test_fake_topology_and_ping() -> None:
    adapter = FakeAdapter()
    await adapter.add_device("R1", "2911")
    await adapter.add_device("SW1", "2960-24TT")
    await adapter.add_device("PC1", "PC-PT")
    await adapter.add_link("R1", "GigabitEthernet0/0", "SW1", "GigabitEthernet0/1")
    await adapter.add_link("SW1", "FastEthernet0/1", "PC1", "FastEthernet0")
    await adapter.configure_host(
        "PC1", ip="192.168.1.10", mask="255.255.255.0", gateway="192.168.1.1"
    )
    topology = await adapter.topology()
    assert topology["device_count"] == 3
    assert topology["link_count"] == 2
    ping = await adapter.ping("PC1", "192.168.1.10")
    assert ping["success"] is True
    ping_bad = await adapter.ping("PC1", "10.0.0.1")
    assert ping_bad["success"] is False


@pytest.mark.asyncio
async def test_fake_cli_configures_and_reads_back() -> None:
    adapter = FakeAdapter()
    await adapter.add_device("R1", "2911")
    result = await adapter.cli_exec(
        "R1",
        [
            "enable",
            "configure terminal",
            "interface GigabitEthernet0/0",
            "ip address 10.0.0.1 255.255.255.0",
            "no shutdown",
            "end",
            "show ip interface brief",
        ],
    )
    outputs = [row["output"] for row in result["results"]]
    assert any("10.0.0.1" in output for output in outputs)
    assert all(row["done"] for row in result["results"])


@pytest.mark.asyncio
async def test_fake_link_validation() -> None:
    adapter = FakeAdapter()
    await adapter.add_device("PC1", "PC-PT")
    await adapter.add_device("PC2", "PC-PT")
    with pytest.raises(Exception) as exc:
        await adapter.add_link("PC1", "FastEthernet9", "PC2", "FastEthernet0")
    assert "PORT_NOT_FOUND" in str(getattr(exc.value, "code", ""))
