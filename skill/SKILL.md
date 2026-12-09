---
name: packet-tracer
description: Drive Cisco Packet Tracer with the Packet Tracer MCP. Use when the user asks to build, inspect, configure, verify, repair or save a Packet Tracer lab or .pkt/.pka file.
---

# Packet Tracer

Use the `pt_*` tools. Discover before acting; never invent a model, port,
cable, CLI command or Packet Tracer API.

## New lab

1. `pt_status` — confirm connection and PT version.
2. `pt_list_catalog` and `pt_list_templates` — use only returned models/ports.
3. `pt_plan_topology` — create a plan with devices, links, addressing,
   DHCP, routing and configs.
4. `pt_validate_plan` — fix every error before touching the canvas.
5. `pt_generate_configs` — inspect IOS blocks and host IPv4 settings.
6. `pt_full_build(deploy=true)` — only into an empty connected project; or
   deploy in small batches with `pt_add_device`, `pt_add_link`,
   `pt_configure_host`, `pt_cli`.
7. `pt_verify_connectivity` — use a real ping from a host or IOS console.
8. `pt_save_project` — save as `.pkt`; existing targets are backed up.

## Existing lab

`pt_status` → `pt_get_topology` → `pt_get_device_info` → change one thing →
read it back. Prefer small verified steps. `pt_cli` uses a send/poll/read
protocol; include `enable` and `configure terminal` when needed.

## Offline .pkt/.pka

- `pt_pkt_inspect` — devices, interfaces, configs, links, positions.
- `pt_pkt_build` — new `.pkt` from a declarative spec.
- `pt_pkt_edit` — rename, move, host IP, IOS config, power, description.
- `pt_pkt_repair` — rebuild a mixed-version or PT-incompatible `.pkt` on the
  internal 8.1.1 skeleton. Write a new file; never overwrite the source.
- `pt_pkt_diff` — compare two projects.

`.pka` edits require explicit `allow_activity=true`; never expose answers or
try to bypass passwords.

## Rules

- `UNSUPPORTED` means the installed PT/extension lacks that capability. Stop
  and report it; do not guess another API.
- Validate before deploy. Use `deploy=false` for a dry run.
- Save before destructive operations; use backups.
- Report the actual verification result, not just "done".
- Read `pt://guide` and `pt://capabilities` when unsure.
