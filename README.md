# Packet Tracer MCP

本地 MCP Server，用结构化工具驱动 Cisco Packet Tracer。调用链：

```text
MCP Client -> pt-mcp (Python) -> 127.0.0.1 WebSocket / 文件邮箱
           -> PT Script Module (.pts) -> PT IPC API -> 拓扑 / CLI / 仿真
```

## 第一版能力（v0.1）

- 状态与硬件目录：`pt_status`、`pt_list_catalog`
- 工程：`pt_new_project`、`pt_open_project`、`pt_save_project`
- 拓扑：读取拓扑、设备详情、添加/删除/重命名/移动设备、添加/删除链路、电源开关、安装模块
- 配置：`pt_cli`（分步控制台，避免阻塞 PT 界面）、`pt_configure_host`、`pt_host_command`
- 验证：`pt_verify_connectivity`
- 仿真：模式切换、发送 PDU、单步/后退/重置、状态与结果
- 视觉：`pt_screenshot`
- **离线文件编辑**：`pt_pkt_inspect`、`pt_pkt_edit`、`pt_pkt_diff`；不启动 PT 即可检查/修改 `.pkt/.pka` 的设备名、位置、主机 IP、IOS 运行配置、电源和描述。

## 当前进度（v0.1）

- 已完成：MCP Server、28 个工具（25 个实时 + 3 个离线）、WebSocket + 文件邮箱桥接、Fake Adapter、扩展 ES5 源码、离线编辑能力。
- 已验证：Python 20 项测试（含 WebSocket 握手/邮箱协议/离线编辑）、Node 5 项扩展测试、MCP stdio 客户端调用（Fake 模式）、真实桥接启动/断开状态。
- 待完成：通过 PT Scripting Interface 打包 `.pts`，并在 PT 9.0.1 上做真机联调（本仓库不伪造加密扩展文件）。

## 离线编辑示例

```powershell
# 安装可选依赖（GPL-3.0 的 pkt-core）
uv pip install -e ".[dev,offline]"

# 生成样例工程后，可由 MCP 客户端调用：
# pt_pkt_inspect(path="C:/labs/sample.pkt")
# pt_pkt_edit(input_path="C:/labs/sample.pkt",
#             operations=[{"op":"rename_device","device":"R1","new_name":"CORE-R1"},
#                         {"op":"set_host_ip","device":"PC1","ip":"192.168.1.10",
#                          "mask":"255.255.255.0","gateway":"192.168.1.1"}])
```

支持的操作：`rename_device`、`move_device`、`set_host_ip`、`set_ios_config`、`set_power`、`set_description`。输出默认写入 `<input>.edited.<suffix>`，不改原文件；覆盖已有输出前自动备份；`.pka` 需显式 `allow_activity=true`。

## 版本兼容策略

- Python Server：`>=3.11`，MCP SDK 版本锁定为 `mcp>=2.3,<3`。
- Packet Tracer：主验证 **9.0.1**，目标兼容 8.2.x；所有工具通过扩展握手返回的 `capabilities` 判断能力，缺失时返回 `UNSUPPORTED`。
- Script Engine 代码按 **ES5** 编写（无 `let/const`、箭头函数、模板字符串、`async`）。
- 扩展首次运行会通过 `ipc.hardwareFactory()` 读取设备/模块目录；读取失败时使用内置的兼容模型表。
- 不依赖 PT 安装目录中的私有文件；`.pts` 由 PT 的 Scripting Interface 打包。

## 安装

```powershell
# 1. 安装 uv（已安装可跳过）
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

# 2. 创建环境并安装
uv venv --python 3.12
uv pip install -e ".[dev,offline]"

# 3. 离线试跑（不需要 PT，使用内存 Fake Adapter）
$env:PT_MCP_FAKE = "1"
uv run pt-mcp --transport stdio
```

## 安装 PT 扩展

先生成 Script Engine bundle：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build_extension_bundle.ps1
```

然后：

1. 打开 Packet Tracer 9.0.1。
2. `Extensions -> Scripting -> Configure PT Script Modules...`。
3. `Add...`，选择打包好的 `pt-mcp.pts`（见 `extension/README.md` 的打包步骤）。
4. 确认最小权限并 `Start`。
5. `Extensions -> Packet Tracer MCP Bridge` 打开状态窗口，显示 `connected`。

扩展源码位于 `extension/source`，尚未附带已打包 `.pts`；打包需要 PT 的 Scripting Interface（官方格式为加密容器，不能由本仓库直接生成）。

## MCP 客户端配置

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

## 安全边界

- 桥接仅监听 `127.0.0.1`；WebSocket 首帧必须携带令牌。
- 令牌与邮箱配置写入用户本地目录（Windows 默认 `%LOCALAPPDATA%\\pt-mcp`），文件权限尽量限制为当前用户。
- 文件读写限制在用户主目录（可用 `PT_MCP_ALLOWED_ROOTS` 覆盖，分号分隔）。
- 不向 MCP 暴露任意 JavaScript 执行；扩展只接受白名单方法。
- 不提供绕过 `.pka` 密码或读取答案的能力；离线编辑 `.pka` 必须显式 `allow_activity=true`。
- 离线编辑默认写新文件并备份；原文件不会被静默覆盖。

## 限制（v0.1）

- `.pts` 需手工通过 PT 的 Scripting Interface 打包；仓库提供源码与清单。
- CLI 采用“发送-轮询-完成”的分步协议；长命令受超时限制。
- 离线编辑当前支持字段修改，不支持设备/链路增删或从计划生成新工程。
- 活动检查、macOS/Linux 正式支持尚未实现。
- 真实 PT 联调前，`PT_MCP_FAKE=1` 可用于验证 MCP 工具契约。
