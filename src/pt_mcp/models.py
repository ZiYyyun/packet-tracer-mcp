"""Small shared models used by MCP tool signatures."""

from __future__ import annotations

from pydantic import BaseModel, Field


class LinkRef(BaseModel):
    """One endpoint of a cable."""

    device: str = Field(description="Device name, e.g. R1")
    port: str = Field(description="Port name, e.g. GigabitEthernet0/0")


class PingPair(BaseModel):
    """A source device and one destination address."""

    source: str = Field(description="Source device name")
    target: str = Field(description="Destination IP address or hostname")
