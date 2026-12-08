from __future__ import annotations

from pathlib import Path

import pytest

from pt_mcp.errors import PTError
from pt_mcp.offline import (
    build_project,
    diff_projects,
    edit_project,
    inspect_project,
    repair_project,
)
from pt_mcp.pkt.ptcrypto import ptfile


def make_sample(path: Path) -> Path:
    spec = {
        "name": "sample",
        "devices": [
            {
                "model": "2911",
                "name": "R1",
                "x": 200,
                "y": 200,
                "config": [
                    "hostname R1",
                    "interface GigabitEthernet0/0",
                    "ip address 192.168.1.1 255.255.255.0",
                    "no shutdown",
                    "end",
                ],
            },
            {"model": "2960-24TT", "name": "SW1", "x": 400, "y": 200},
            {
                "model": "PC-PT",
                "name": "PC1",
                "x": 600,
                "y": 200,
                "ipv4": "192.168.1.10/24,192.168.1.1",
            },
        ],
        "links": [
            {"from": "R1", "to": "SW1"},
            {"from": "PC1", "to": "SW1"},
        ],
    }
    build_project(spec, path)
    return path


def test_inspect_project(tmp_path: Path) -> None:
    source = make_sample(tmp_path / "sample.pkt")
    data = inspect_project(source)
    assert data["summary"]["devices"] == 3
    assert data["summary"]["links"] == 2
    assert {device["name"] for device in data["devices"]} == {"R1", "SW1", "PC1"}
    assert data["is_activity"] is False
    assert data["version"].startswith("8.1.")


def test_edit_project_roundtrip(tmp_path: Path) -> None:
    source = make_sample(tmp_path / "sample.pkt")
    output = tmp_path / "edited.pkt"
    result = edit_project(
        source,
        output,
        [
            {"op": "rename_device", "device": "R1", "new_name": "CORE-R1"},
            {"op": "move_device", "device": "CORE-R1", "x": 320, "y": 220},
            {
                "op": "set_host_ip",
                "device": "PC1",
                "ip": "10.0.0.10",
                "mask": "255.255.255.0",
                "gateway": "10.0.0.1",
                "dns": "8.8.8.8",
            },
            {
                "op": "set_ios_config",
                "device": "CORE-R1",
                "commands": [
                    "hostname CORE-R1",
                    "interface GigabitEthernet0/0",
                    "ip address 10.0.0.1 255.255.255.0",
                    "no shutdown",
                    "end",
                ],
            },
        ],
    )
    assert result["summary"]["devices"] == 3
    reopened = inspect_project(output)
    assert "CORE-R1" in {device["name"] for device in reopened["devices"]}
    core = next(device for device in reopened["devices"] if device["name"] == "CORE-R1")
    assert core["x"] == 320.0
    assert core["y"] == 220.0
    assert any("10.0.0.1" in line for line in core["running_config"])
    pc = next(device for device in reopened["devices"] if device["name"] == "PC1")
    assert any(
        interface["ip"] == "10.0.0.10" for interface in pc["interfaces"]
    )


def test_diff_projects(tmp_path: Path) -> None:
    source = make_sample(tmp_path / "sample.pkt")
    output = tmp_path / "renamed.pkt"
    edit_project(
        source,
        output,
        [{"op": "rename_device", "device": "R1", "new_name": "R9"}],
    )
    diff = diff_projects(source, output)
    assert diff["identical"] is False
    assert diff["summary"]
    assert diff["devices"]["added"] == ["R9"]
    assert diff["devices"]["removed"] == ["R1"]


def test_build_project_creates_openable_file(tmp_path: Path) -> None:
    output = tmp_path / "built.pkt"
    result = build_project(
        {
            "devices": [
                {"model": "PC-PT", "name": "PC1", "ipv4": "192.168.1.10/24"},
                {"model": "PC-PT", "name": "PC2", "ipv4": "192.168.1.11/24"},
            ],
            "links": [{"from": "PC1", "to": "PC2", "cable": "cross"}],
        },
        output,
    )
    assert result["summary"]["devices"] == 2
    assert output.exists()
    inspected = inspect_project(output)
    assert {device["name"] for device in inspected["devices"]} == {"PC1", "PC2"}


def test_repair_mixed_version_project(tmp_path: Path) -> None:
    source = make_sample(tmp_path / "sample.pkt")
    mixed = tmp_path / "mixed.pkt"
    root = ptfile.decode(source)
    version = root.find("VERSION")
    assert version is not None
    version.text = "9.0.1.0858"
    ptfile.encode(root, mixed)

    repaired = tmp_path / "repaired.pkt"
    result = repair_project(mixed, repaired)
    assert result["source_version"] == "9.0.1.0858"
    assert result["repaired_to_version"].startswith("8.1.")
    reopened = inspect_project(repaired)
    assert reopened["summary"]["devices"] == 3
    assert reopened["summary"]["links"] == 2
    core = next(device for device in reopened["devices"] if device["name"] == "R1")
    assert any("192.168.1.1" in line for line in core["running_config"])
    pc = next(device for device in reopened["devices"] if device["name"] == "PC1")
    assert any(
        interface.get("ip") == "192.168.1.10" for interface in pc["interfaces"]
    )


def test_activity_requires_explicit_flag(tmp_path: Path) -> None:
    source = tmp_path / "exam.pka"
    source.write_bytes(b"not-a-real-activity")
    with pytest.raises(PTError) as exc:
        edit_project(source, tmp_path / "out.pka", [])
    assert exc.value.code == "ACTIVITY_EDIT_NOT_ALLOWED"
