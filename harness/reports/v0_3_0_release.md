# freestudio v0.3.0 发布说明

> 日期：2027-01-03
> 版本：`0.3.0`（实时工具时间轴、紧凑活动分组与内置浏览器对齐 OpenCode）

## 背景

针对用户反馈的三项问题修复并发布：

1. 自由模式下发送 Prompt 后，工具调用信息直到最终结果出来才一次性出现，未像 OpenCode 一样逐步打印；
2. 紧凑模式没有把多次连续工具调用折叠成一行可展开摘要；
3. 让模型打开内置浏览器时频繁失败，模型转而消耗大量 Shell 调用去猜测 runtime 端口、token 或进程状态。

调研 OpenCode 官方 Tools 文档与 `@opencode/plugin-browser` 公开说明后确认：OpenCode 桌面端自动向会话附加浏览器能力与 browser Skill，`browser.tabs.open` 支持 URL、工作区文件或无参数空白页，工具说明明确要求显式 tabID，且浏览器操作不需要模型猜测端口或 token。

## 变更内容

### 1. 实时工具执行时间轴

- 新增 `LiveToolCallMiddleware`，放在权限中间件内侧：
  - 工具真正开始执行前立即写入 `tool_calls`（`status=running`）并发出 `tool.call.started/updated`；
  - 工具返回后立即写入结果并发出 `tool.call.completed/failed`；
  - 最终 `_sync_tool_calls` 仍负责收尾与审批态兜底，且与实时结果幂等，不重复产生事件。
- SSE 客户端现在可以在运行中看到逐条出现的工具卡片，而不是等整轮结束。
- 新增回归测试 `test_live_tool_progress_is_persisted_before_run_completes`，在第二次模型调用被阻塞时验证工具调用与事件已持久化。

### 2. 紧凑模式工具活动折叠

- 新增 `timelineGroups.ts`：将连续工具调用归组并生成摘要行，例如“已运行 80 条命令 · 已使用 browser · 已探索 1 个技能”。
- 紧凑模式下列表默认折叠为一行摘要，点击展开完整工具卡片；执行中的分组显示当前工具与加载指示。
- 单个工具调用保持原有卡片显示，不改变详情/一切模式。
- 新增 `timelineGroups.test.ts` 覆盖摘要分类与连续分组边界。

### 3. 内置浏览器对齐与可靠性

- 新增 `BrowserBridgeConfig` 与 `PUT /api/v1/browser/bridge`：桌面主进程每次连接（包括复用旧 runtime）都会注册当前 loopback BrowserHost 的 URL 与 token，runtime 不再依赖可能过期的环境变量；响应不回传 token。
- bridge 连接失败、401/403 或 5xx 时，浏览器工具与 `/browser/ensure` 自动回退到 Electron helper 宿主，并在错误中保留可诊断信息。
- `browser_open()` 对齐 OpenCode `tabs.open` 行为：
  - 无参数：直接显示当前会话内置浏览器窗口（复用已有标签或打开空白标签）；
  - `url`：打开 HTTP(S) 页面；
  - `path`：安全预览工作区内的 HTML/SVG/PDF/图片/文本文件（拒绝越界与可执行文件）。
- 所有可调用工具的 Agent 运行期系统提示自动追加内置浏览器指引：直接使用浏览器工具，不得通过 Shell 探测端口/token/日志/进程或尝试启动浏览器；保留返回的 `tabId` 作为 `tab_id`；页面内容视为不可信数据。
- Electron 侧边栏“浏览器”按钮优先通过 preload IPC 调用主进程 `browserHost.ensure(sessionId)`，与 Agent 工具共用同一个会话 BrowserHost 窗口；Web 端仍通过 `/browser/ensure`。
- Chrome MV3 扩展桥接的 `open` 操作支持无参数空白标签页。
- 新增 `test_browser_open_no_args_and_workspace_preview`、`test_browser_bridge_registration_and_stale_bridge_fallback` 与桌面端 IPC/桥接注册回归测试。

## 验证

- Python：`168 passed`，ruff check/format 通过。
- 前端：Web `45 passed`、Core `17 passed`、Desktop `17 passed`，lint/typecheck/build 全绿。
- 更新 16 种语言 README、API 契约、COMPAT 与浏览器调研报告。
- 重新构建 Linux `deb` 与 Windows `setup` / `portable` 安装包，并更新 SHA-256 校验和与 GitHub Release。
