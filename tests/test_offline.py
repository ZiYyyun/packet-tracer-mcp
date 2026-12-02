from __future__ import annotations

from pathlib import Path

import pytest

pkt_core = pytest.importorskip("pkt_core")

from pt_mcp.errors import PTError  # noqa: E402
from pt_mcp.offline import diff_projects, edit_project, inspect_project  # noqa: E402


def make_sample(path: Path) -> Path:
    lab = pkt_core.Lab()
    lab.add_device(
        model="2911",
        name="R1",
        x=200,
        y=200,
        ios_config=[
            "hostname R1",
            "interface GigabitEthernet0/0",
            " ip address 192.168.1.1 255.255.255.0",
            " no shutdown",
            "end",
        ],
    )
    lab.add_device(
        model="PC-PT",
        name="PC1",
        x=500,
        y=200,
        pc_ip=("192.168.1.10", "255.255.255.0", "192.168.1.1"),
    )
    lab.connect("R1", "GigabitEthernet0/0", "PC1", "FastEthernet0")
    lab.export(path)
    return path


def test_inspect_project(tmp_path: Path) -> None:
    source = make_sample(tmp_path / "sample.pkt")
    data = inspect_project(source)
    assert data["summary"]["devices"] == 2
    assert [device["name"] for device in data["devices"]] == ["R1", "PC1"]
    assert any(link["from_device"] == "R1" for link in data["links"])
    assert data["is_activity"] is False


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
                    " ip address 10.0.0.1 255.255.255.0",
                    " no shutdown",
                    "end",
                ],
            },
        ],
    )
    assert result["summary"]["devices"] == 2
    reopened = pkt_core.open_lab(output)
    assert reopened.device_named("CORE-R1") is not None
    assert reopened.device_named("CORE-R1").position == (320.0, 220.0)
    pc = reopened.device_named("PC1")
    assert pc.ports[0]._el.find("IP").text == "10.0.0.10"
    assert "10.0.0.1" in reopened.device_named("CORE-R1").engine.find(
        "RUNNINGCONFIG"
    ).text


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


def test_activity_requires_explicit_flag(tmp_path: Path) -> None:
    source = tmp_path / "exam.pka"
    source.write_bytes(b"not-a-real-activity")
    with pytest.raises(PTError) as exc:
        edit_project(source, tmp_path / "out.pka", [])
    assert exc.value.code == "ACTIVITY_EDIT_NOT_ALLOWED"
