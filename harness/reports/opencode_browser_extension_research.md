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

Web/GUI 是全功能端，不能把浏览器能力限定为 Electron Desktop 或手动 Chrome 扩展。首选方案是复用 Electron Chromium 作为本地宿主：

- `apps/desktop/src/browser_host.ts` 提供会话隔离的 Electron 浏览器实现和 loopback HTTP 服务。
- `apps/desktop/src/browser_host_main.ts` 是可独立启动的 helper 入口；Desktop 主程序和 runtime-launched helper 共用实现。
- `runtime/src/freestudio_runtime/electron_host.py` 自动探测 Electron、启动 helper、 在内部生成 token 并等待 ready 文件；不需要用户手动配对。
- Web 通过 `POST /api/v1/sessions/{session_id}/browser/ensure` 确保当前会话浏览器就绪；智能体首次调用浏览器工具时也会自动启动宿主。
- 浏览器窗口和实例按 `session_id` 隔离；不同会话不能共享窗口或任务。
- `BrowserExtensionService` 保留为可选的 Chromium 扩展连接方式，不作为 Web 的必经步骤；扩展状态同样按会话隔离。

## 三、自动使用方式

- 在 Web 或 Desktop 选择会话后点击左侧栏“浏览器”，runtime 自动启动本地 Electron Chromium；地址栏和页面位于**同一个原生窗口**的两个 `WebContentsView` 中。用户可输入 `www.baidu.com`、`localhost:5173` 等网址，主进程自动补全协议并导航，不显示手动配对码；成功时不弹出提示，仅失败时显示错误。
- 智能体调用 `browser_open` 时自动启动或复用宿主，直接打开 Electron Chromium；后续 snapshot/click/type/scroll/screenshot 直接操作当前会话窗口。
- 可选扩展模式仍支持多会话 owned tabs，但不是打开 Chrome 的必经流程。
- 内嵌聊天面板、handoff、录制和 network/console 捕获留作后续演进。

## 四、验证与阻塞

- `runtime/tests/test_browser_extensions.py` 覆盖会话/实例隔离、token 隔离、任务不跨会话、tabId 和 API 契约。
- `runtime/tests/test_electron_host.py` 用临时模拟 executable 验证自动启动、ready 文件、token 调用、复用和关闭生命周期。
- 桌面端扩展 manifest/owned-tab 测试及前端、runtime 的 lint、typecheck、test、build 需要在提交前全部通过。
- 本机 SUID sandbox 权限修复后，已实际验证 Electron 宿主自动启动、单窗口地址栏导航、打开 `http://localhost:5173/`，并读取到页面快照及可交互元素；`www.baidu.com` 和 `localhost:5173` 的 URL 规范化也有自动化测试。
- 浏览器宿主和主 Electron 窗口均抑制默认应用菜单；真实验证 `applicationMenu=null`、`menuBarVisible=false`，File / Edit / View / Window 不再显示。
- 页面内容和浏览器返回数据始终作为未信任输入处理；token 不写日志、截图或提交。

## 五、Linux 低门槛打包

- 新增 `deb` / `rpm` Linux 打包目标，使用 electron-builder 内置安装后脚本：无用户命名空间时自动执行 `chmod 4755`，支持用户命名空间时使用 `0755`，并附带 AppArmor profile；小白用户不需要手动执行 `chown/chmod` 或关闭 sandbox。
- 新增 `scripts/prepare-linux-runtime.sh`，通过 uv 准备自包含 Python 3.12 runtime，并解析真实路径避免把开发机符号链接打进安装包。
- 已实际构建 `freestudio-0.1.0-amd64.deb`，检查安装后脚本并从包中解包运行内嵌 `freestudio_runtime info`，验证无开发机 Python 路径依赖。RPM 构建需要 CI 安装 `rpmbuild` 工具。

## 六、Agent 工具权限页面顺序

- 新建 Agent 默认使用 `standard` 预设，自定义模板不能改变这一默认值；已有 Agent 保留用户已保存的预设和例外规则。
- 工具权限页顺序调整为“预设 → 内置硬红线 → 例外规则”，避免例外规则变多时把硬红线挤到页面下方。
