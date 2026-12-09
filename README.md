<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:0B1220,45:0F2A4A,100:0EA5E9&height=210&section=header&text=Packet%20Tracer%20MCP&fontSize=46&fontColor=ffffff&animation=fadeIn&fontAlignY=36&desc=Drive%20Cisco%20Packet%20Tracer%20from%20any%20MCP%20client&descAlignY=58&descSize=15" alt="Packet Tracer MCP" width="100%" />

<a href="https://github.com/ZiYyyun/packet-tracer-mcp">
  <img src="https://readme-typing-svg.demolab.com?font=JetBrains+Mono&weight=600&size=19&pause=1200&color=38BDF8&center=true&vCenter=true&width=760&lines=Build+topologies+with+natural+language;Configure+IOS+devices+through+MCP;Verify+connectivity+end-to-end;Inspect+and+edit+.pkt%2F.pka+offline" alt="Typing animation" />
</a>

<p>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/MCP-2.x-0EA5E9?style=for-the-badge" alt="MCP" />
  <img src="https://img.shields.io/badge/Packet%20Tracer-9.0.1-1BA0D7?style=for-the-badge" alt="Packet Tracer" />
  <img src="https://img.shields.io/badge/License-MIT-22C55E?style=for-the-badge" alt="License" />
  <img src="https://img.shields.io/badge/Tests-33%20passed-16A34A?style=for-the-badge" alt="Tests" />
</p>

<p>
  <a href="#quick-start">Quick start</a> ·
  <a href="#tools">Tools</a> ·
  <a href="#offline-editing">Offline editing</a> ·
  <a href="#compatibility">Compatibility</a> ·
  <a href="#security">Security</a>
</p>

</div>

<img src="docs/assets/topology-demo.gif" alt="Animated Packet Tracer topology: PC, switch, router and Internet with a moving ICMP packet" width="100%" />

**Packet Tracer MCP** 把 Cisco Packet Tracer 变成一个可被任意 MCP 客户端驱动的网络实验室：用自然语言建拓扑、配 IOS、跑 ping/PDU、保存工程；不启动 PT 时，也能直接检查和编辑 `.pkt/.pka`。

> **Local-first.** 所有通信仅在本机回环；写操作可审计、可备份；不暴露任意 JavaScript 执行；不绕过 `.pka` 密码或读取答案。

| Feature | What it gives you |
| --- | --- |
| **Live control** | WebSocket + token 连接 PT Script Module，直接操作拓扑、CLI、仿真与截图。 |
| **Offline editing** | 无需启动 PT，直接读取或修改 `.pkt/.pka` 的设备名、位置、主机 IP 与 IOS 配置。 |
| **Version-aware** | 握手携带 PT/扩展/协议版本；能力缺失返回 `UNSUPPORTED`，不猜测替代 API。 |
| **Testable by design** | Fake Adapter 覆盖全部工具契约；协议、路径安全、离线回环都有自动化测试。 |

## Architecture

```mermaid
flowchart LR
    Client["MCP Client"] -->|stdio / HTTP| Server["packet-tracer-mcp"]
    Server <-->|WebSocket + token| Bridge["PT Script Module WebView"]
    Server -.->|file mailbox| Mailbox[("bridge/")]
    Bridge --> Engine["Script Engine (ES5)"]
    Engine <--> Core["Packet Tracer Core"]
    Server --> Offline["Offline .pkt / .pka engine"]
    Offline --> Files[(".pkt / .pka")]
```

一条 MCP Server，两条路径：

- **实时路径**：WebSocket（主）+ 文件邮箱（扩展窗口关闭时兜底）。
- **离线路径**：直接读写工程文件，适合批量修改、检查与 CI。

## Quick start

**Requirements:** Python 3.11+、[uv](https://docs.astral.sh/uv/)、Cisco Packet Tracer 8.2+/9.0.1。

```powershell
# 1. 创建环境并安装（内置离线读写引擎，无需额外依赖）
uv venv --python 3.12
uv pip install -e ".[dev]"

# 2. 先离线试跑，不需要 Packet Tracer
$env:PT_MCP_FAKE = "1"
uv run pt-mcp
```

连接真实 PT：

```powershell
# 生成 Script Engine 单文件 bundle
powershell -ExecutionPolicy Bypass -File scripts/build_extension_bundle.ps1

# 启动 Server（另开终端）
uv run pt-mcp
```

<details>
<summary><b>安装 PT 扩展（.pts）</b></summary>

1. 打开 Packet Tracer 9.0.1。
2. `Extensions → Scripting → Configure PT Script Modules...`。
3. `Add...` 选择打包好的 `pt-mcp.pts`；确认最小权限并 `Start`。
4. 打开 `Extensions → Packet Tracer MCP Bridge`，窗口显示 `connected`。
5. 调用 `pt_status` 验证版本与能力。

`.pts` 是 PT 的加密扩展容器，必须通过 PT 的 Scripting Interface 打包；源码与步骤见 [extension/README.md](extension/README.md)。

</details>

MCP 客户端配置：

```json
{
  "mcpServers": {
    "packet-tracer-mcp": {
      "command": "uv",
      "args": [
        "run",
        "--directory",
        "C:\\Users\\15839\\Documents\\GitHub\\Cisco_PT_MCP",
        "pt-mcp"
      ],
      "env": {
        "PT_MCP_LOG_LEVEL": "INFO"
      }
    }
  }
}
```

## Tools

37 个工具，分四层；完整参数与错误码见 [需求文档](docs/需求文档.md)。

| Group | Tools | What it does |
| --- | --- | --- |
| System | `pt_status`, `pt_list_catalog` | 连接、版本、能力与运行时设备/模块目录 |
| Project | `pt_new_project`, `pt_open_project`, `pt_save_project` | 新建、打开、保存/另存，保存前备份 |
| Topology | `pt_get_topology`, `pt_get_device_info`, `pt_add_device`, `pt_remove_device`, `pt_rename_device`, `pt_move_device`, `pt_add_module`, `pt_add_link`, `pt_remove_link`, `pt_set_power` | 设备、模块、链路与画布位置 |
| Configure | `pt_cli`, `pt_configure_host`, `pt_host_command` | 分步 IOS 控制台、主机 IP、PC 终端命令 |
| Verify | `pt_verify_connectivity`, `pt_set_simulation_mode`, `pt_send_pdu`, `pt_step_simulation`, `pt_get_simulation_status`, `pt_get_pdu_results`, `pt_screenshot` | ping/PDU、仿真步进、结果与截图 |
| Planning | `pt_list_templates`, `pt_plan_topology`, `pt_validate_plan`, `pt_generate_configs`, `pt_full_build`, `pt_health_check`, `pt_diff_plan` | 离线规划整套实验：子网/链路/IP/路由/DHCP、校验、生成配置、一键部署、健康检查与计划差异 |
| Offline | `pt_pkt_build`, `pt_pkt_inspect`, `pt_pkt_edit`, `pt_pkt_repair`, `pt_pkt_diff` | 不启动 PT 的新建、检查、编辑、修复与差异比较 |

> 扩展在握手时上报 `capabilities`。某项 IPC 能力缺失时，对应工具返回 `UNSUPPORTED`，并给出升级/降级提示。

### Resources / Prompts

- Resources：`pt://status`、`pt://topology`、`pt://catalog`、`pt://templates`、`pt://guide`、`pt://capabilities`。
- Prompts：`build-lab`、`plan-lab`、`repair-pkt`、`troubleshoot-connectivity`。
- `pt://capabilities` 会动态汇总当前注册的工具、资源与支持的整体流程，便于 Agent 自检。

### One-command skill install

把内置 Agent Skill 安装到 Claude Code / 兼容目录：

```powershell
uv run pt-mcp install-skill
# 或指定目录
uv run pt-mcp install-skill --dest C:\Users\you\.claude\skills
```

## Offline editing

离线引擎已内置。可以直接从 spec 生成新 `.pkt`：

```json
{
  "name": "pt_pkt_build",
  "arguments": {
    "output_path": "C:/labs/branch.pkt",
    "spec": {
      "devices": [
        {"model": "2911", "name": "R1",
         "config": ["hostname R1", "interface GigabitEthernet0/0",
                    "ip address 10.10.0.254 255.255.255.0", "no shutdown", "end"]},
        {"model": "2960-24TT", "name": "SW1"},
        {"model": "PC-PT", "name": "PC1", "ipv4": "10.10.0.11/24,10.10.0.254"}
      ],
      "links": [{"from": "R1", "to": "SW1"}, {"from": "PC1", "to": "SW1"}]
    }
  }
}
```

也可以直接修改工程文件并输出新文件：

```json
{
  "name": "pt_pkt_edit",
  "arguments": {
    "input_path": "C:/labs/sample.pkt",
    "output_path": "C:/labs/sample.edited.pkt",
    "operations": [
      {"op": "rename_device", "device": "R1", "new_name": "CORE-R1"},
      {"op": "move_device", "device": "CORE-R1", "x": 320, "y": 220},
      {"op": "set_host_ip", "device": "PC1", "ip": "10.0.0.10",
       "mask": "255.255.255.0", "gateway": "10.0.0.1"},
      {"op": "set_ios_config", "device": "CORE-R1",
       "commands": ["hostname CORE-R1", "interface GigabitEthernet0/0",
                    " ip address 10.0.0.1 255.255.255.0", " no shutdown", "end"]}
    ]
  }
}
```

支持 `rename_device`、`move_device`、`set_host_ip`、`set_ios_config`、`set_power`、`set_description`。

如果 PT 报 `Incompatible File`（常见于旧生成器把 9.x 版本号和旧设备模板混在一起），直接重建到内置的 8.1.1 骨架：

```json
{
  "name": "pt_pkt_repair",
  "arguments": {
    "input_path": "C:/labs/broken.pkt",
    "output_path": "C:/labs/broken.repaired.pkt"
  }
}
```

修复会保留设备名、型号、位置、IOS 配置、PC IPv4 和链路，只重建容器/模板结构。

- 默认写 `<input>.edited.<suffix>`，不修改原文件；覆盖已有输出前自动备份。
- 写后重新解析输出；失败不替换目标文件。
- `.pka` 需显式 `allow_activity=true`；不绕过活动密码、不读取答案。
- 离线引擎内置自 `dsh-ptforge`（MIT）；其 `ptcrypto` 子包包含来自 strykey/pka-decipher 的 Twofish/EAX 实现，上游未声明许可证，商业分发前请阅读 [NOTICE](NOTICE)。

## Compatibility

| Layer | Supported |
| --- | --- |
| Server | Python `>=3.11`；`mcp>=2.3,<3` |
| Packet Tracer | **9.0.1** 主验证；8.2.x 在支持范围内（待真机验证） |
| Extension | PT Script Engine（ES5）；QtWebEngine WebView |
| Offline | 内置引擎（vendored dsh-ptforge；PT 8.1 骨架，9.x 可打开） |
| OS | Windows 10/11（当前）；macOS/Linux 后续 |

`pt_status` 会返回：

```json
{
  "compatibility": {
    "status": "tested",
    "min_supported": "8.2",
    "tested": "9.0.1"
  }
}
```

## Security

| Control | Behavior |
| --- | --- |
| Network | 仅绑定 `127.0.0.1`；WebSocket 首帧必须携带令牌 |
| Origin | 校验 Host；记录 Origin；依赖令牌认证；默认关闭 CORS |
| Files | 路径白名单；默认写新文件；覆盖前备份 |
| Code | 扩展只接受白名单方法；不向 MCP 暴露任意 JS 执行 |
| Activities | `.pka` 编辑需显式授权；不提供密码绕过或答案读取 |

## Status

- [x] MCP Server、37 个工具、6 Resources / 4 Prompts
- [x] WebSocket + 文件邮箱桥接
- [x] PT 扩展 ES5 源码与 WebView
- [x] 离线 `.pkt/.pka` 新建、检查、编辑、修复、diff
- [x] 规划 → 校验 → 配置生成 → 部署 → 健康检查 → 差异比对完整流水线
- [x] Python 33 项 + Node 5 项测试，`ruff` / `mypy` 通过
- [x] `pt-mcp install-skill` 一键安装 Agent Skill
- [ ] 通过 PT Scripting Interface 打包 `.pts`，完成 PT 9.0.1 真机联调
- [ ] 活动检查、macOS/Linux 正式支持

## Project layout

```text
src/pt_mcp/          MCP Server、桥接、工具、离线引擎
extension/source/    PT Script Engine (ES5) + WebView
tests/               Python 协议/工具/离线测试
extension/tests/     ES5 逻辑离线测试
scripts/             扩展 bundle 与 README 动图生成脚本
docs/                需求、开发规划、README 动图资源
```

## License

主包采用 MIT；离线引擎内置自 MIT 的 `dsh-ptforge`，但其加密子包的上游许可证需单独确认。详见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。

本项目为社区项目，与 Cisco Systems 无隶属或背书关系。

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:0EA5E9,100:0B1220&height=110&section=footer" alt="" width="100%" />
