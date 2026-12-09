"""CLI entry point: python -m pt_mcp / pt-mcp."""

from __future__ import annotations

import argparse
import logging
import sys
from contextlib import asynccontextmanager

from . import __version__
from .adapter import ExtensionAdapter
from .bridge import Bridge
from .config import Settings
from .fake import FakeAdapter
from .server import create_server

LOG = logging.getLogger("pt_mcp")


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="pt-mcp",
        description="MCP server for Cisco Packet Tracer",
    )
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default="stdio",
        help="MCP transport (default: stdio)",
    )
    parser.add_argument(
        "--fake",
        action="store_true",
        help="Use the in-memory Fake Adapter (no Packet Tracer required)",
    )
    parser.add_argument(
        "--http-port",
        type=int,
        default=8765,
        help="Port for --transport streamable-http (bind is always 127.0.0.1)",
    )
    parser.add_argument("--log-level", default=None, help="DEBUG/INFO/WARNING/ERROR")
    parser.add_argument("--version", action="version", version=__version__)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args_list = list(sys.argv[1:] if argv is None else argv)
    if args_list[:1] == ["install-skill"]:
        from .skill_install import main as install_skill

        raise SystemExit(install_skill(args_list[1:]))
    args = _parse_args(args_list)
    settings = Settings.load()
    level = (args.log_level or settings.log_level or "INFO").upper()
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )

    fake = bool(args.fake or settings.fake)
    bridge: Bridge | None = None
    adapter: FakeAdapter | ExtensionAdapter
    if fake:
        adapter = FakeAdapter()
        LOG.info("Packet Tracer MCP %s starting with the Fake Adapter", __version__)
    else:
        bridge = Bridge(settings)
        adapter = ExtensionAdapter(bridge)
        LOG.info(
            "Packet Tracer MCP %s starting; bridge config: %s",
            __version__,
            settings.bridge_file,
        )

    @asynccontextmanager
    async def lifespan(_server):  # type: ignore[no-untyped-def]
        if bridge is not None:
            await bridge.start()
        try:
            yield
        finally:
            if bridge is not None:
                await bridge.stop()

    server = create_server(adapter, settings, lifespan=lifespan)
    if args.transport == "stdio":
        server.run(transport="stdio")
    else:
        LOG.info("Serving streamable HTTP on 127.0.0.1:%s", args.http_port)
        server.run(transport="streamable-http", host="127.0.0.1", port=args.http_port)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit(130) from None
