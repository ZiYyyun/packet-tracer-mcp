# Packet Tracer MCP Script Module

这是运行在 Packet Tracer 进程内的扩展源码。它不依赖 PT 安装目录中的私有文件，通过官方 Script Module + IPC API 工作。

## 文件清单与加载顺序

推荐先生成单文件 bundle，减少导入顺序出错：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build_extension_bundle.ps1
```

生成 `extension/dist/pt-mcp.bundle.js`，在 PT 的 **Script Engine** 中添加这一个文件即可。

也可以按以下顺序逐个加入（`main.js` 必须最后）：

1. `util.js`
2. `core.js`
3. `api/system.js`
4. `api/topology.js`
5. `api/host.js`
6. `api/cli.js`
7. `api/simulation.js`
8. `api/project.js`
9. `api/visual.js`
10. `main.js`

在 **Custom Interfaces** 中导入：

- `index.html`
- `interface.js`
- `styles.css`

保持三个文件在同一相对目录下；WebView 入口是 `this-sm:index.html`。

## General 配置

| 项 | 建议值 |
| --- | --- |
| ID | `com.ptmcp.bridge` |
| Name | `Packet Tracer MCP Bridge` |
| Version | `0.1.0` |
| Startup | `On Startup`（若隐藏窗口不可用，退化为按需打开） |
| Password | 不设置，便于二次打包 |

### 权限

在 Security Privileges 中只勾选完成功能所必需的类别：

- 读取网络模型与设备/端口（拓扑快照、CLI 前置检查）
- 修改网络模型（添加/删除设备与链路、配置主机、电源）
- GUI / 菜单 / WebView（注册菜单、打开状态窗口）
- 文件系统 `systemFileManager`（读取 `bridge.json`、文件邮箱、`alive.txt`）

具体权限名称以当前 PT 版本界面为准；不要勾选与本项目无关的权限。权限不足时，扩展会返回 `UNSUPPORTED` 或 IPC 拒绝错误，`pt_status` 会显示缺失能力。

## 打包步骤（PT 9.0.1）

1. 打开 Packet Tracer → `Extensions → Scripting → New PT Script Module`。
2. 在 General 中填写上表信息，启动方式设为 On Startup。
3. 在 Script Engine 中添加 `pt-mcp.bundle.js`（或按上面的顺序添加 10 个文件）；用 `Start` 检查是否有语法/加载错误。
4. 在 Custom Interfaces 中按相对路径添加 `index.html`、`interface.js`、`styles.css`。
5. 在 Security Privileges 中勾选最小权限。
6. 点击 `Start`，再通过 `Extensions → Packet Tracer MCP Bridge` 打开窗口，确认状态为 `connected`。
7. 保存/导出为 `pt-mcp.pts`，放入 `extension/dist/`（仓库不提交二进制）。
8. 记录 SHA-256；在干净 PT 配置中重新添加一次，确认可加载。

> `.pts` 是 PT 的加密扩展容器，必须由 PT 的 Scripting Interface 生成；本仓库的源码不能直接改名为 `.pts` 使用。

## 版本兼容

- 主验证：**PT 9.0.1**；目标兼容 **8.2.x**。
- Script Engine 代码严格使用 **ES5**（无 `let/const`、箭头函数、模板字符串、`async/await`）。
- 设备/模块目录优先通过 `ipc.hardwareFactory()` 运行时读取；若旧版本缺少该接口，则使用 `util.js` 中的兼容表。
- 扩展在 `system.status` 中返回 `capabilities`；服务端在 WebSocket 握手时记录 `pt_version`、`extension_version`、`protocol`。
- 协议不匹配（非 v1）会被服务端拒绝；缺少某项 IPC 能力时，对应工具返回 `UNSUPPORTED`，不会猜测替代 API。
- WebSocket 被 WebView 安全策略阻断时，文件邮箱仍可用；邮箱不需要窗口保持打开。

## 真机联调检查表

1. 启动 MCP Server，确认用户目录出现 `bridge.json` 与 `bridge/` 邮箱目录。
2. 安装 `.pts`，`Start`，打开 `Extensions → Packet Tracer MCP Bridge`；窗口显示 `connected`。
3. 调用 `pt_status`：`connected=true`，`channel=websocket`，`compatibility.status=tested`。
4. 依次调用 `pt_new_project(confirm=true)` → `pt_list_catalog` → `pt_add_device` → `pt_add_link` → `pt_get_topology`。
5. 调用 `pt_cli` 配置接口地址，`pt_verify_connectivity` 验证 ping，`pt_save_project` 保存。
6. 关闭扩展窗口，再调用 `pt_get_topology`；应切换为 `channel=mailbox` 并继续工作。
7. 若 WebSocket 始终失败：检查窗口日志中的 URL/错误，确认 `bridge.json` 的 port/token 与窗口一致；文件邮箱不受此影响。

## 本地自检

```powershell
node --check extension/source/script-engine/util.js
node --test extension/tests
```

`node --test` 使用模拟的 `ipc` 对象验证 ES5 分发、目录回退、添加设备与拓扑读取，不需要安装 PT。

## 已知限制

- CLI 使用“发送 → 轮询 `cli.read` → 提示符出现”的分步协议；长命令受服务端超时限制。
- 文件邮箱轮询间隔为 250–1500 ms，比 WebSocket 慢。
- 活动向导、答案读取、离线 `.pkt` 编解码不在 v0.1 范围。
- 不同 PT 小版本对隐藏端口（Console、`RS 232`、WIC Serial）的枚举行为可能不同；`link.add` 失败时会返回明确提示。
