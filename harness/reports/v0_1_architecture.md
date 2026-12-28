# freestudio v0.1 运行时架构设计

> 状态：待人类评审
> 适用：v0.1.0 核心闭环（Web + Electron GUI、Python runtime、默认 code 模板）
> 依据：`AGENTS.md` 条款 1–100 与相关调研报告

## 1. 目标与边界

v0.1.0 目标是跑通三条验收场景：
1. GUI 配置私有大模型（OpenAI-compatible，无需手改配置文件）；
2. 默认 `code` 智能体在默认/外部工作区完成文件读取、编辑、Shell 执行等编码闭环；
3. 运行中断后重开会话可恢复，工具结果显示正确。

不在 v0.1 验收范围：
- 记忆系统完整实现（仅保留架构扩展点）；
- 笔记模块与同步备份；
- 定时任务调度器；
- 移动端、VSCode 插件、CLI 完整功能；
- 多端远程配对（保留协议扩展点）；
- Token/费用统计（已明确不做）。

## 2. 总体拓扑

```text
┌─────────────────────────────┐
│ React Web UI（apps/web）    │
│ 供浏览器与 Electron 共用     │
└──────────────┬──────────────┘
               │ HTTP REST + SSE（版本化协议）
┌──────────────▼──────────────┐
│ Electron main / preload     │
│ 安全基线：sandbox/preload   │
└──────────────┬──────────────┘
               │ 本地 HTTP + SSE
┌──────────────▼──────────────┐
│ Python runtime（runtime/）  │
│  - FastAPI/ASGI HTTP API    │
│  - Event log / SSE 流       │
│  - Agent Runner (freechain) │
│  - Provider 适配层          │
│  - Storage / SQLite         │
│  - Interaction 协议桥接     │
└──────────────┬──────────────┘
               │
   ┌───────────┼────────────┬──────────────┐
   ▼           ▼            ▼              ▼
~/.freestudio  data/freestudio.db  agents/<id>/  logs/cache/tmp
```

- **单一 monorepo**：`apps/web`、`apps/desktop`、`packages/*`、`runtime/`。
- **前端唯一 UI 实现**：Web 与 Electron 共享同一套 React UI；Electron 仅作为带安全基线的主进程壳。
- **Python runtime 是唯一后端**：持有会话、配置、权限、工具执行、SQLite 数据、事件日志。
- **前后端解耦**：前端只通过版本化 HTTP REST + SSE 通信，不直接依赖 runtime 内部实现。

## 3. 进程与生命周期

### 3.1 Runtime 进程
- 由 Electron GUI 或 CLI 启动/连接；本地默认只监听 `127.0.0.1`，默认不向局域网/公网暴露。
- 启动时：
  1. 读取 `~/.freestudio.toml` 获取存储目录，缺失时回退 `~/.freestudio/`；
  2. 获取存储目录锁（防止多实例并发写同一 SQLite）；
  3. 执行 `schemaVersion` 检查与迁移（迁移前备份）；
  4. 启动 HTTP 服务并注册事件订阅；
  5. 通过运行状态文件/标准输出向启动方暴露端口与一次性认证令牌（不写入日志）。
- 端口策略：默认从端口 `20001` 开始绑定 `127.0.0.1`；若被占用则 +1 探测直到找到空闲端口，并将实际 `runtime_host` / `runtime_port` 记录到 `~/.freestudio.toml`，前端/Electron/CLI 从该文件读取连接地址。

### 3.1.1 实例身份与鉴权设计

- **实例 UUID（`instanceId`）**：
  - 每个安装/节点首次启动生成唯一 UUID（UUIDv4/v7），与实例 token、created_at 一起统一保存在 `~/.freestudio.toml`（文件权限 0600），**不放进可同步/可导出的存储目录数据**，避免存储目录复制导致身份重复；切换存储目录时保留实例字段；
  - 仅作为实例身份标识与多节点防串连校验，**UUID 本身不是密钥**。
- **高熵认证密钥**：
  - 生成 256-bit 随机密钥/令牌；持久设备 token 统一保存于 `~/.freestudio.toml`（文件权限 0600），不以明文写入日志/存储导出包；
  - Electron/CLI 本地启动时通过父进程管道/受限状态文件获取每次启动的短期会话令牌；前端不得在 URL/查询参数中携带令牌；
  - 浏览器 Web 模式使用同源 HttpOnly + `SameSite=Strict` 会话 Cookie，或一次性配对码换取会话凭证；不使用 localStorage 长期保存原始密钥。
- **请求校验**：
  - 所有 `/api/v1/*`（除明确放行的最小 ping 端点）必须同时满足：
    1. `Authorization: Bearer <token>`（或同源会话 Cookie）；
    2. `X-Freestudio-Instance: <instanceId>` 且与后端实例一致；
    3. 校验 `Host`/`Origin`，默认仅允许本机已知前端来源，拒绝跨站请求；禁用宽松 CORS；
  - 快速失败返回 `401`（缺失/无效令牌）、`403`（实例 UUID 不匹配/来源被拒）、`429`（失败过多）；不泄露具体是哪一项校验失败给未认证调用方。
- **多节点防串连**：
  - 前端本地保存期望连接的 `instanceId` + 端口/地址；
  - 首次握手读取认证后的 `/health` 返回的 `instanceId`，若与期望不一致立即断开并提示“连接到错误实例”，不得静默复用会话；
  - A 节点前端持有的 token/instanceId 对 B 节点后端无效（密钥与 UUID 均不同），端口冲突不会导致误连。
- **防骚扰与滥用**：
  - 默认仅 loopback 监听，内网机器无法直接访问；如未来开启远程/LAN，必须显式配置并配合配对码、鉴权、限流与加密传输；
  - 认证失败按 IP/实例维度限速、指数退避，连续失败返回 `429` 并记录审计（不含密钥）；
  - 限制请求体大小与并发连接数；SSE 需同样通过认证头（或授权 Cookie），使用 fetch 流式读取，避免把令牌放进 URL。
- **远程/移动端配对（后续）**：
  - 默认关闭；用户显式开启后生成短有效期一次性配对码/二维码，扫码后换取会话令牌；
  - 远程通道必须加密（TLS/中继端到端加密），且不能绕过实例 UUID 与令牌校验。

### 3.2 Agent Runner
- 使用 **freechain v0.1.4** 构建 ReAct Agent Loop。
- 直接复用的能力：
  - `FilesystemMiddleware`（含 v0.1.3 的 `delete_file`/`move_file`/`apply_patch`）；
  - `FilesystemFileSearchMiddleware`、`ShellToolMiddleware`、`TodoListMiddleware`；
  - `SubAgentMiddleware`、`SkillsMiddleware`、`MemoryMiddleware`、`ToolSearchMiddleware`；
  - `ModelRetryMiddleware`、`ToolRetryMiddleware`、`ModelFallbackMiddleware`、调用上限、上下文摘要/清理；
  - `PermissionPolicyMiddleware`（freechain 0.1.4 的 `action + resource + effect` 有序规则引擎 + 只收紧硬红线 + analyzer；freestudio 提供 shell scanner / 内置工具 analyzer、标准/严格预设与窄规则持久化）；
  - `AskUserQuestionMiddleware`（通用提问）；
  - `HumanInTheLoopMiddleware` 保持冻结，不修改，不与策略中间件在同一工具上重叠（继承 `create_agent` fail-fast 冲突检测）。
- `code` 模板装配：
  - 工作区限定 `root_path`；读取工作区及上层目录链 `AGENTS.md` 合并注入上下文；
  - 默认启用 `web_search` / `web_fetch` 与基于内置 Chromium 的浏览器自动化能力（按模板四要素；见 `v0_1_browser_design.md`）；
  - 工具权限预设（标准/严格）与有序例外规则在 Agent 配置 `permission` 中声明；审批决策写入 `tool_permission.decision` 审计事件。

### 3.3 Event Log 与流式传输
- 所有运行状态转换以持久事件写入 SQLite（按 `session_id` 递增 `seq`）。
- 前端通过 **SSE** 订阅事件流（HTTP POST 发送用户输入/取消/回复动作）；SSE 支持 `Last-Event-ID`/`seq` 断线重放。
- 事件协议面向 UI，不泄露 runtime 内部对象；未知事件类型由前端兜底不崩溃。
- 选择 SSE 的原因：单向流足够覆盖文本/推理/工具/交互事件，基于标准 HTTP、易断线重连、跨平台实现简单；后续如需要双向实时通道可在不破坏事件契约的前提下增加 WebSocket。

### 3.3.1 Sub Agent 运行时
- 参照 OpenCode 2.6.x 的 `subagent` 后台 child session 语义，在 freestudio runtime 内实现（详见 `opencode_subagent_research.md`）：
  - 每个子会话是独立 `sessions` 行（`parent_session_id`、`subagent_type`、`parent_tool_call_id`、`model_pk`），拥有独立 checkpoint/事件流；权限预设与规则继承父会话，审批/提问中断路由到根主会话统一处理；
  - `subagent` 工具立即返回 `sessionID`，子会话在后台线程执行；子会话完成/失败/取消后写入 `subagent_reports`，父会话空闲时注入 `<background-result kind="subagent">` 并自动续跑；
  - 内建 `general`、`explore` 只读子 Agent，支持 `agent.json` 的 `subagents` 自定义、`subagent_depth`（默认 2）与 `subagent_max_concurrent`（默认 4）；
  - 取消父会话会取消子会话树并抑制回报；删除父会话级联删除子会话；
  - 工具调用/审批继续复用 freechain 0.1.4 权限与交互中间件；子会话不直接面向人类审批；默认使用 `DefaultGoalReviewer()` 防止模型在等待后台回报期间循环续写。

### 3.4 Interaction 桥接
- freechain 通用交互协议（`version/kind/id/questions/...`）通过事件流发送 `interaction.requested`；
- 前端渲染统一选择题框/表单，提交 `POST /api/v1/interactions/{id}/reply`；子会话交互保存到根主会话并带 `origin_session_id` 来源标记；
- runtime 将回答转换为 `Command(resume=response)` 恢复 graph；
- 覆盖 `tool_approval` 与 `question` 两种 `kind`；
- 暂停期间用户取消/关闭界面后重开：从持久化 interaction 与 checkpoint 恢复并继续等待。

### 3.5 后台任务与调度
- v0.1 不实现定时任务；runtime 进程保持常驻以支撑会话执行、事件订阅与后续调度器扩展。
- 后续调度器作为 runtime 内部领域模块接入，不改前后端协议。

## 4. 存储目录与数据

```text
~/.freestudio.toml                 # 统一实例配置：存储目录、runtime host/port、实例 UUID、认证 token、创建时间（0600）
~/.freestudio/
├── config/                       # 静态配置
├── agents/<agent-id>/            # Agent 生产者目录
│   ├── agent.json                # 模型/提示词/工具/Skill 配置
│   ├── skills/
│   └── default_workspace/        # 默认工作区
├── memory/                       # 未来记忆数据/附件
├── notes/                        # 未来笔记
├── data/
│   └── freestudio.db             # 单一 SQLite 主库（WAL）
├── logs/
├── cache/
└── tmp/
```

- 单主库 `data/freestudio.db`，按 `agent_id`/`session_id` 逻辑隔离；Agent 目录内不放运行时数据库。
- 静态配置与根清单带 `schemaVersion`；SQLite 迁移失败回滚并保留升级前备份。
- `logs/cache/tmp` 不参与备份；凭据加密存储且不进入导出包/日志。
- 存储目录切换：权限/空间检查 → 无运行任务并加锁 → 同盘 rename / 跨盘复制校验后切换 → 原子更新 `~/.freestudio.toml`。

## 5. Provider 与模型层

- v0.1 仅支持 OpenAI-compatible 协议（同 freechain 当前能力），通过 Base URL 接入 OpenAI、DeepSeek、Qwen、Kimi、vLLM、Ollama、LM Studio 等。
- GUI 完整配置 Provider/Model/能力/思考强度/高级采样参数；连接测试；密钥加密。
- 模型路由支持全局默认、模板推荐、按 Agent/Sub Agent 覆盖、fallback 链与会话内临时切换。
- 不提供 Token/费用估算，用户前往 Provider 控制台查看。

## 6. 工作区与文件安全

- 每个 Agent 有独立 `default_workspace/`；用户可显式选择外部工作区，读写默认限定根目录内。
- 文件与 Shell 工具受 freechain 0.1.4 `PermissionPolicyMiddleware`（`action + resource + effect` 规则与硬红线）约束；越界、不可逆、未知/无法解析及严格预设下的写入进入主会话审批。
- 工具结果采用统一渲染契约（见 API 契约文档），未知工具走通用文本/JSON 兜底。
- 文件快照/编辑重发回滚后续里程碑实现，v0.1 先支持对话回滚与 checkpoint 续跑。

## 7. 前端与多端

- Web/Electron 共享 React + TypeScript(strict) + Vite UI。
- 信息架构、五档时间轴、工具权限页面、通用交互表单见 `v0_1_frontend_ia.md`。
- 后续移动端/VSCode 插件通过响应式 WebView 复用共享组件与同一 runtime 接口，功能为子集。
- 主题支持深浅色跟随系统；首版界面简体中文 + 英文。

## 8. 可观测、错误与恢复

- 统一错误模型（稳定 code、message、可操作提示、retryable、详情引用），前后端一致展示；
- 运行时日志滚动、敏感信息脱敏；事件持久化支持回放；
- 断点续跑基于 freechain/freegraph checkpoint：节点/步骤边界及工具调用前后落盘，至少一次 + 工具幂等；
- 故障处理：解析失败有限重试/模型修复、超时限流退避、不可恢复错误显式终止并保留状态。

## 9. 依赖与待评审决策

建议在实现阶段引入并需人类批准的依赖：
- Python runtime：FastAPI + uvicorn（HTTP/SSE 服务）；SQLite 使用标准库 `sqlite3`（后续记忆阶段加 sqlite-vec）；freechain==0.1.3；
- 前端：React/TypeScript/Vite 已有；状态管理采用 Zustand，样式采用 CSS 变量 + 原生 CSS/CSS Modules；
- 浏览器自动化：基于 Electron 内置 Chromium 与 BrowserBridge 抽象，不额外打包第二份 Chromium；详见 `v0_1_browser_design.md`。

已确认的设计决策：
1. 本地 runtime 默认监听 `127.0.0.1`，从端口 `20001` 起自动探测空闲端口（+1 递增）并将实际 host/port 写入 `~/.freestudio.toml`；启用实例 UUID + Bearer token 鉴权；
2. 前端使用 Zustand + CSS 变量/CSS Modules；
3. `code` 模板在 v0.1 提供基于内置 Chromium 的基础浏览器工具（开放页面/读取页面/点击/输入/截图等），其余高级能力后置。
