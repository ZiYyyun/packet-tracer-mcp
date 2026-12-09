"""Install the bundled Packet Tracer Agent Skill.

The skill ships inside the wheel as ``pt_mcp/_skill`` (see pyproject.toml), or
lives in the repository's ``skill/`` directory when running from a clone.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

SKILL_NAME = "packet-tracer"


def skill_source() -> Path:
    bundled = Path(__file__).resolve().parent / "_skill"
    if (bundled / "SKILL.md").is_file():
        return bundled
    repo = Path(__file__).resolve().parents[2] / "skill"
    if (repo / "SKILL.md").is_file():
        return repo
    raise FileNotFoundError(
        "the packet-tracer skill is not in this install (no _skill/ and no skill/)"
    )


def default_dest() -> Path:
    return Path.home() / ".claude" / "skills"


def install(dest_root: Path) -> Path:
    source = skill_source()
    dest = dest_root.expanduser() / SKILL_NAME
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(source, dest)
    return dest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pt-mcp install-skill",
        description="Install the Packet Tracer Agent Skill for your MCP client.",
    )
    parser.add_argument(
        "--dest",
        type=Path,
        default=default_dest(),
        help="skills folder (default: ~/.claude/skills)",
    )
    args = parser.parse_args(argv)
    try:
        dest = install(args.dest)
    except (OSError, FileNotFoundError) as exc:
        print(f"could not install the skill: {exc}", file=sys.stderr)
        return 1
    print(f"skill installed: {dest}")
    print("Restart your agent (or reload skills) so it picks up the skill.")
    return 0
