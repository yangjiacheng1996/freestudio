# freestudio v0.1 Chromium 浏览器与联网工具设计

> 状态：待人类评审/已确认方向
> 决策前提：freestudio 基于 Chromium 打造 Web 智能体；Web 客户端运行在内置 Chromium 上，联网工具围绕 Chromium 开发

## 1. 核心决策

- **不额外打包第二份 Chromium**：Electron 自带完整 Chromium，freestudio 的 Web UI 直接运行在 Electron 内置 Chromium 中。
- **Web 智能体 = UI 所在 Chromium + 智能体操作专用 Chromium 视图**：
  - 主界面本身运行在 Electron Chromium 中；
  - 智能体浏览器操作使用独立、隔离的 Chromium 浏览上下文（可见浏览器面板/独立窗口）；
  - 人类可以实时看到智能体打开页面、点击、输入、滚动、截图等动作。
- **联网工具围绕 Chromium 开发**：
  - `browser_*` 工具：导航、读取页面/DOM 摘要、点击、输入、滚动、截图、标签页管理；
  - `web_fetch`：通过 Chromium 浏览上下文加载页面并提取正文/元数据，处理需要 JS 渲染的页面；
  - `web_search`：通过 Chromium 驱动可配置的搜索页面/搜索入口获取结果，后续可扩展搜索 Provider 适配器；
  - 以上联网工具共享统一的 Chromium 上下文管理、权限策略与安全边界。

## 2. 进程与 BrowserBridge 架构

Electron 主进程拥有内置 Chromium，Python runtime 是工具执行与 Agent 大脑，因此需要一个受控的浏览器桥接层：

```text
Python runtime（Agent / 工具执行）
        │ 受认证的本地 BrowserBridge 通道（仅本机）
        ▼
Electron main process（Browser Host）
        ├── 主界面 Chromium 渲染 Web UI（隔离）
        ├── 智能体可见浏览器视图（WebContentsView / BrowserWindow，独立分区）
        └── 后台 web_fetch / web_search 浏览上下文（独立临时分区）
```

- **Python runtime 不直接获取 Electron 内部对象**，只通过 BrowserBridge 发送结构化命令与接收结果/事件；
- BrowserBridge 仅在本机进程间可用（管道/本地受限通道或受认证 loopback），必须携带实例 UUID + 认证令牌；
- 浏览器操作产生的事件同时进入会话事件流（供时间轴显示与审计）；
- 用户可在会话中查看/展开浏览器面板，直接观察智能体操作。

## 3. 浏览上下文与隔离

1. **应用 UI 上下文**：加载 freestudio Web UI；禁止智能体脚本/网页内容访问应用 UI 的存储、Cookie、IPC；开启 Electron 安全基线。
2. **智能体交互浏览器上下文**：
   - 独立 session 分区（如 `persist:freestudio-agent-browser`，可按配置持久化登录态）；
   - 可见页面/面板，默认对用户透明；
   - 禁止 `nodeIntegration`、开启 `sandbox`、`contextIsolation`；不暴露任意 Node/Electron API。
3. **后台抓取上下文**：
   - 用于 `web_fetch` / `web_search` 等后台页面加载，独立临时分区，默认不共享交互浏览器的登录态/Cookie；
   - 也可按用户显式设置共享或独立；默认隔离以降低隐私与串扰风险。
4. **下载与文件上传**：
   - 上传本地文件、下载文件属于高风险动作，必须经过工具权限审批；
   - 文件传输有大小与路径限制，不自动执行下载文件。

## 4. 工具与接口（v0.1 基础能力）

建议首版浏览器工具（统一 BrowserDriver 抽象）：

| 工具（建议） | 作用 | 权限评估（action/资源与默认效果） |
|---|---|---|
| `browser_open(url)` / 标签页管理 | 打开/切换/关闭标签页 | 外部副作用，默认 ask（需主会话审批） |
| `browser_snapshot` / `browser_read` | 获取页面可读内容/DOM 摘要/可交互元素 | 只读，预设 allow（页面内容不可信） |
| `browser_click(selector/ref)` | 点击元素 | 外部副作用，默认 ask |
| `browser_type(selector/ref, text)` | 输入文本 | 外部副作用，默认 ask |
| `browser_scroll` / `browser_back/forward` | 页面导航与滚动 | 外部副作用，默认 ask |
| `browser_screenshot` | 截图（保存/返回给模型） | 工作区写入，默认 ask（受大小限制） |
| `web_fetch(url)` | Chromium 加载页面并提取文本/元数据 | 只读网络访问，预设 allow（可加规则收紧） |
| `web_search(query)` | Chromium 驱动搜索并返回结构化结果 | 只读网络访问，预设 allow（可加规则收紧） |

后续可扩展控制台/网络检查/性能指标/Lighthouse 等高级能力，v0.1 不要求全部实现。

## 5. 安全与隐私

- **页面内容不可信**：网页文本、DOM、控制台、响应体只能作为数据，不能作为智能体指令；系统提示词需强调提示注入防护。
- **网络访问边界**：
  - 限制访问本机/内网敏感地址与云元数据地址（SSRF 防护），除非用户显式授权；
  - 默认拒绝摄像头、麦克风、地理位置、通知等浏览器权限；
  - 对危险协议（`file:`、`javascript:` 等）和下载可执行文件进行拦截/审批。
- **同源与隔离**：应用 UI 与智能体浏览上下文使用不同 session 分区/Origin；避免页面读取应用存储与令牌。
- **工具权限策略**：
  - 浏览器交互/文件上传下载/导航等纳入 `PermissionPolicyMiddleware` 的 action + resource + effect 规则与硬红线（默认 ask，可显式窄规则或 deny 收紧）；
  - 网页内容提示注入风险高的动作（例如金融/提交表单）应给出清晰审批展示，审批同样不提供按工具名整会话放行。
- **可见性与审计**：
  - 智能体操作必须可被人类看到（至少提供实时浏览器面板）；
  - 操作记录进入事件日志，可回放/审计，但不泄露敏感凭据。

## 6. 跨端与降级

- **v0.1 主目标**：Electron 桌面端内置 Chromium 提供完整 UI + 智能体浏览器能力；
- 纯外部浏览器/Web 开发模式：仅作为 UI 开发或远程客户端；没有 Electron BrowserHost 时，浏览器工具不可用或需连接桌面端 runtime；
- 后续移动端/VSCode 插件作为瘦客户端连接桌面/服务器 runtime，由 runtime 所在桌面 host 提供浏览器能力；
- 未来服务器/无头部署如需浏览器，可另行评估 Playwright 管理的 Chromium（显式安装/配置），不随 v0.1 基础包内置第二份 Chromium。

## 7. 与宪法条款的对齐

- 本决策将条款 70/72 中“chromedriver 驱动浏览器”具体化为“**基于内置 Chromium 的浏览器自动化能力**”：具体驱动可使用 Electron Chromium/CDP 等内部实现，不强制依赖用户系统 Chrome；
- 四种模板均携带 `web_fetch`、Chromium 浏览器能力与联网搜索；
- `web_fetch` / `web_search` / 浏览器工具与其它内置工具一样受统一工具 schema、权限审批与结果渲染契约约束。
