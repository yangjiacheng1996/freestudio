# OpenCode 浏览器扩展调研与 freestudio 实现建议

> 日期：2026-12-29。调研对象为 OpenCode V2 官方文档、OpenCode Desktop 浏览器工具、OpenCode Browse 官方仓库与 GUI 插件 API，以及用户在实际使用 OpenCode 中的观察。本文只参考公开设计，不复制上游代码。

## 一、OpenCode 的相关能力

### 1. OpenCode Browse：MCP 服务器 + Chromium 扩展

官方 `https://opencode.ai/product/browse` 和 `https://github.com/anomalyco/browse` 说明：

- `--agent` 通过 `browse` MCP server 使用真实浏览器，扩展负责在用户已有 tabs 中打开、读取、点击、输入、截图、录制和捕获网络 traffic。
- 扩展与本地 relay 通过 WebSocket 连接，relay 通过 Chrome DevTools Protocol 驱动标签；agent 使用 tab ID，而不是让模型直接操作整个浏览器。
- 登录、2FA、支付等需要人工操作时，扩展会把 tab 交还用户，用户点击 Continue 后继续。
- 支持背景标签分组、只读 tab、allowedOrigins、录制、截图、网络捕获等能力。

### 2. 会话级浏览器实例与安全边界

用户实际使用 OpenCode 的观察是：配对是**每个会话绑定一个浏览器实例**，不是项目级共享，也不是整个 Agent 共享。因此 freestudio 不应把一个扩展连接或一组 tabs分享到所有会话。

官方实现的关键约束值得借鉴：

- relay 只监听 loopback，请求需要本地 token；配对码一次有效、短期有效，扩展用 ECDH 交换自己的密钥。
- CDP guardrail 禁止清 cookies、清缓存、关闭浏览器和修改站点权限；agent 只能操作自己打开或用户借出的 tabs。
- `allowedOrigins` 限制导航和新标签，但不会过滤页面自身发起的 fetch/XHR/图片/脚本；`readOnly` 限制写操作，不限制读取。
- 页面内容、日志、响应体都可能是恶意指令，必须当作未信任数据处理；网络捕获要脱敏，截图和页面文本也可能包含敏感信息。
- `execute` 是沙箱，不是安全边界；不能把任意代码直接交给 agent 运行。

### 3. OpenCode Desktop 内置浏览器工具

官方 `https://opencode.ai/docs/tools` 的 `browser` namespace 是桌面应用连接的浏览器：

- 必须显式使用 `tabID`，打开标签后保留 ID，后续操作都传这个 ID。
- 提供标签导航、快照与搜索、点击/表单输入、截图、文件传输、console/network、性能和 Lighthouse 检查。
- 截图要求 focused visible tab；文件转移有 5 MiB 限制，产物是 server-local path。
- 浏览器 deny 规则会移除整个 browser catalog；页面内容一律视为未信任数据。

### 4. Web UI 与 GUI 插件

- OpenCode Web UI 使用一次性、5 分钟有效的配对链接和 session cookie，支持密码、CORS 和可选远程隧道。
- GUI 插件 API 是 experimental，支持面板、槽位、原生 `browserSurface` 和 `embeds` 能力；它适合桌面内嵌浏览器，但不是 freestudio 当前需要直接复用的 API。

### 5. 第三方扩展

GitHub 上还有许多 OpenCode 浏览器扩展，但实现方式和安全模型各不相同。它们不能直接当作项目依赖或代码来源；任何借鉴都必须单独评估许可证、安全和维护状态。

## 二、freestudio 的实现边界

Web/GUI 是全功能端，不能把浏览器扩展能力限定为 Electron Desktop。runtime 是 Web 和 Desktop 共用的能力来源：

- `runtime/src/freestudio_runtime/browser.py` 提供 `BrowserExtensionService`。
- 状态模型是 `Session ID → Browser Instance ID → extension client / tabs / action queue`。
- 每个会话有独立的 pairing code、extension token、client ID、当前 tab、owned tab 列表和待处理任务；扩展可同时保留多个会话连接，不同会话不能读取或完成彼此的任务、不能操作彼此的 tab。
- Web 通过 `GET /api/v1/sessions/{session_id}/browser/pairing` 获取当前会话的配对信息。
- 扩展通过 loopback 的 `/browser-bridge/pair`、`/poll`、`/result` 完成配对、轮询和结果回传；这些端点不属于通用 runtime API，并单独处理 CORS 和 Host 校验。
- Agent 的浏览器工具由 `session_id` 绑定；snapshot/click/type/scroll/screenshot 支持 `tab_id`，打开页面后返回 `tabId`。
- Electron 只保留原生浏览器降级；降级窗口也按 `sessionId` 分开，不恢复全局共享浏览器。

## 三、首版能力

- 在 Web 或 Desktop 选择会话后，点击左侧栏“浏览器”获取当前会话的配对码和 Bridge URL。
- 在 Chrome 以开发者模式加载 `apps/desktop/extension`。
- 在扩展 options 页面填写 Bridge URL、一次性配对码和允许的 origins，保存并配对。
- 在扩展弹窗选择当前会话，输入本地前端 URL 点击“打开”；打开后可在该会话的 owned tab 列表中查看快照和截图。
- 智能体可以通过当前会话的浏览器工具打开、快照、点击、输入、滚动和截图；打开页面后应使用返回的 `tabId`。
- 切换会话后必须为新会话重新配对；一个会话一次只连接一个扩展客户端，扩展弹窗按会话筛选 owned tabs。

首版使用 HTTP 轮询而非 WebSocket，allowedOrigins 默认较保守。内嵌聊天面板、handoff、录制和 network/console 捕获留作后续演进。

## 四、验证

- `runtime/tests/test_browser_extensions.py` 覆盖配对一次性、会话/实例隔离、token 隔离、任务不跨会话、tabId 传递及 Web/扩展 API 契约。
- 桌面端保留扩展 manifest 测试；前端和 runtime 的 lint、typecheck、test、build 需要在提交前全部通过。
- 页面内容和扩展返回数据始终作为未信任输入处理；token 不写日志、截图或提交。
