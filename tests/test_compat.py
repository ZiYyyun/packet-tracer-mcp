from __future__ import annotations

from pt_mcp.compat import assess_pt_version, parse_version


def test_parse_version() -> None:
    assert parse_version("Cisco Packet Tracer 9.0.1.0858") == (9, 0, 1)
    assert parse_version("8.2.2") == (8, 2, 2)
    assert parse_version(None) is None
    assert parse_version("unknown") is None


def test_version_assessment() -> None:
    assert assess_pt_version("9.0.1")["status"] == "tested"
    assert assess_pt_version("8.2.2")["status"] == "compatible"
    assert assess_pt_version("8.1.1")["status"] == "unsupported"
    assert assess_pt_version("9.1.0")["status"] == "newer_untested"
    assert assess_pt_version(None)["status"] == "unknown"
