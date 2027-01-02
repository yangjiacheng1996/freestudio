# freestudio v0.1 API 与事件契约设计

> 状态：待人类评审
> 协议版本：`API_PROTOCOL_VERSION = 1`
> 传输：HTTP REST（请求/管理）+ SSE（服务端事件流）；JSON UTF-8

## 1. 通用约定

### 1.1 Base 与版本
- 前缀：`/api/v1`
- 所有 `/api/v1/*` 请求（除明确放行的最小 ping 端点）必须携带：
  - `Authorization: Bearer <token>`（或浏览器同源 HttpOnly 会话 Cookie）；
  - `X-Freestudio-Instance: <instanceId>`（实例 UUID，仅用于身份校验，不是密钥）。
- 所有响应返回 `X-Freestudio-Instance` 响应头；客户端与期望 `instanceId` 不一致时必须断开，不得继续复用会话。
- 所有事件/响应包含协议版本或由端点保证版本；新增字段向前兼容，客户端忽略未知字段。
- 请求 ID：`X-Request-Id`，响应与错误回传，便于日志追踪。
- 时间：ISO-8601 UTC 字符串；ID 使用稳定唯一 ID（UUID/ULID）。

### 1.2 鉴权与实例校验规则

- **默认只监听 `127.0.0.1`**，从端口 `20001` 开始探测，占用则 +1 递增直到找到空闲端口，并将实际端口记录在 `~/.freestudio.toml` 的 `runtime_port` 字段；不向局域网/公网暴露。
- **实例 UUID** 与 **高熵令牌/设备密钥** 分离：UUID 用于核对“是不是同一个实例”，令牌用于证明“有权访问”；有关 freestudio 实例的全部信息统一保存在 `~/.freestudio.toml`（权限 0600），不写日志/导出包，不放进 URL 查询参数。
- 校验失败语义（对未认证调用方不暴露详细内部原因，详细原因只记服务端日志）：
  - `401 auth.missing_token` / `auth.invalid_token`：缺失或无效令牌；
  - `403 auth.instance_mismatch` / `auth.origin_rejected`：实例 UUID 不匹配或 Origin/Host 被拒；
  - `429 auth.rate_limited`：认证失败过多触发限速。
- **Origin/CSRF**：默认拒绝跨源请求，不启用宽松 CORS；校验 `Origin`/`Host`；浏览器使用 SameSite Cookie 或一次性配对换取的会话凭证；SSE 使用带认证头的 fetch 流，不把 token 放 URL。
- **多节点隔离**：A 前端只能连接持有相同 `instanceId` 且接受其令牌的 runtime；连接 B 节点会因 UUID/令牌校验失败被拒；`/health` 认证后返回 `instanceId` 供前端二次确认。
- **限流与防暴力尝试**：认证失败按 IP/实例维度指数退避，连续失败返回 `429`；限制请求体大小与并发连接；记录认证失败审计事件但不记录密钥。
- **远程/移动端配对（后续）**：默认关闭；显式开启后使用短有效期一次性配对码/二维码换取会话令牌，要求加密传输与显式用户同意，不能绕过实例校验。

### 1.3 统一错误模型
```json
{
  "error": {
    "code": "provider.auth_failed",
    "message": "Provider 鉴权失败",
    "hint": "请检查 API Key 与 Base URL",
    "retryable": false,
    "details_ref": "err_01..."
  }
}
```
错误分类建议：`config`、`auth`、`rate_limit`、`timeout`、`tool`、`context_limit`、`permission_denied`、`storage`、`network`、`validation`、`not_found`、`conflict`、`internal`。
禁止在错误信息中返回密钥或完整凭据。

### 1.4 分页
- 列表接口支持 `limit` / `cursor`（或 `offset`）；返回 `{items, next_cursor}`。

## 2. REST 端点（v0.1）

### 2.1 系统与存储
| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 鉴权后返回 `{status:"ok", version, protocolVersion, instanceId}`，前端用于确认连接实例 |
| GET | `/storage` | 当前存储目录、schemaVersion、锁状态 |
| POST | `/storage/migrate` | 触发/确认存储目录切换（需无运行任务）；标准启动方式自动重启并恢复连接，响应包含 `autoRestart` |
| GET/PATCH | `/storage/cleanup` | 读取/更新缓存、临时文件和日志清理配置 |
| POST | `/storage/cleanup/run` | 显式确认后执行清理；未确认返回 409 |
| GET | `/storage/cleanup/audit` | 审计日志敏感信息，只返回位置不返回凭据 |
| GET | `/credentials/status` | 返回 OS/local 存储模式、旧密文和潜在明文审计，不返回凭据 |
| GET | `/events` | SSE 订阅（支持 `session_id`、`Last-Event-ID`/`seq` 重放） |

### 2.1a 定时任务（SCH-01）
| 方法 | 路径 | 说明 |
|---|---|---|
| GET/POST | `/schedules` | 列出/创建主 Agent 的主会话定时任务，必须携带 `session_id` |
| POST | `/schedules/preview` | 按五段 cron 和时区预览下一触发时间 |
| GET/PATCH | `/schedules/{id}` | 查询/更新定时任务 |
| DELETE | `/schedules/{id}` | 显式确认后删除定时任务 |

### 2.2 Provider 与模型
| 方法 | 路径 | 说明 |
|---|---|---|
| GET/POST | `/providers` | 列出/创建 Provider |
| PATCH/DELETE | `/providers/{id}` | 修改/删除（删除前提示关联模型/Agent） |
| POST | `/providers/{id}/test` | 供应商级 `/models` 连通性测试（保留兼容） |
| POST | `/providers/{id}/models/discover` | 从 OpenAI-compatible `/models` 自动获取模型列表与可推断信息 |
| GET/POST | `/providers/{id}/models` | 模型列表/手动添加模型 |
| PATCH/DELETE | `/models/{id}` | 修改/删除模型配置 |
| POST | `/models/{id}/test` | 按单个模型发起最小 chat completion 连接测试，返回延迟/状态码/错误并更新供应商最近测试时间 |
| GET | `/models/{id}/reasoning-efforts` | 尝试获取/返回可选思考强度列表及默认值 |

响应中的密钥字段永不回传，仅返回 `has_credential: true` 等状态。

### 2.3 模板与 Agent
| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/templates` | 内置模板（code/general/office/research）及版本 |
| POST | `/agents` | 基于模板创建 Agent，或使用自定义配置；可选 `workspace_path` 指定外部工作区 |
| GET | `/agents` | Agent 列表（含类型 main/sub、模板来源/版本） |
| GET/PATCH/DELETE | `/agents/{id}` | Agent 详情/修改/删除；PATCH 支持 `name`、`model_pks`、`default_model_pk`、`system_prompt` |
| GET | `/agents/{id}/config` | Agent 可编辑配置：已选模型、默认模型、系统提示词、模板默认提示词、模板来源/版本 |
| POST | `/agents/{id}/clone` | fork/复制为自定义 Agent |
| GET/PUT | `/agents/{id}/tools` | 工具清单、开关（自定义/Skills）与权限策略配置 |
| GET/PUT | `/agents/{id}/tool-permissions` | 独立工具权限页面数据：预设（`standard` 标准 / `strict` 严格 / `free` 自由模式）、有序例外规则 `rules: [{action, resource, effect}]`（`allow/ask/deny`，后匹配者胜出）与只读硬红线 `guardrails`；按 Agent 持久化到 `agent.json` 的 `permission` 字段；`free` 为显式确认后关闭审批的硬红线例外（仅取消审批，保留工具自身文件/工作区限制，审计 `source=free_mode`）；旧 `tool_permission`（mode/risk_levels）仅作为只读迁移输入 |
| GET/PUT | `/agents/{id}/skills` | 该 Agent 私有技能启用/禁用（不设全局技能） |
| POST | `/agents/{id}/export` | 导出定义包/完整迁移包（选项：含历史、含默认工作区等） |
| POST | `/agents/import` | 导入 Agent 压缩包 |

### 2.4 工作区
| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/agents/{id}/workspace` | 返回当前工作区（`kind: default \| external`、绝对 `path`、`default_path`、共用同一路径的其他 Agent `shared_with`） |
| POST | `/agents/{id}/workspace/external` | 选择外部工作区，body `{ "path": "/abs/path" }`；校验目录存在/可读写/不在存储目录内部，运行中返回 409 |
| POST | `/agents/{id}/workspace/reset` | 切回默认工作区（Agent 运行中返回 409） |
| GET | `/fs/directories?path=/abs/path` | 浏览本机目录（返回当前路径、父目录、用户主目录与子目录列表），用于浏览器端目录选择器 |
| POST | `/clipboard` | 本机回环连接专用的系统剪贴板写入桥接（body `{ "text": "..." }`），用于浏览器拒绝网页剪贴板权限时的回退；非回环来源返回 403 |
| POST | `/workspaces/open` | 请求桌面端打开工作区目录（仅 Electron） |

### 2.5 会话、消息与运行
| 方法 | 路径 | 说明 |
|---|---|---|
| GET/POST | `/agents/{id}/sessions` | 列表/创建会话（仅返回顶层用户会话；Sub Agent 子会话通过 `/sessions/{id}/children` 获取） |
| GET/DELETE | `/sessions/{id}` | 会话详情/删除（删除父会话会级联删除其 Sub Agent 子会话）；详情含 `parent_session_id`、`subagent_type`、`parent_tool_call_id`、`model_pk` |
| GET | `/sessions/{id}/children` | 直接 Sub Agent 子会话列表：父会话 ID、`subagent_type`、标题、状态、`summary`（最近助手结果）、`last_run_status`、`last_run_error` |
| PUT | `/browser/bridge` | 桌面主进程注册/刷新当前 loopback BrowserHost 地址与一次性 token（仅允许 `http://127.0.0.1:<port>`）；runtime 每次启动或复用旧运行时都会更新，避免沿用已退出桌面进程的旧端口/旧 token；响应不回传 token |
| POST | `/sessions/{id}/browser/ensure` | 自动启动当前会话的 Electron Chromium 宿主，在同一个原生窗口内显示地址栏和页面视图，或返回已连接扩展状态；优先使用桌面已注册 bridge，失效时回退到 `--freestudio-browser-host` helper；不需要用户手动配对 |
| GET | `/sessions/{id}/browser/pairing` | 可选扩展模式：返回当前会话独立浏览器实例的一次性配对码、Bridge URL、`sessionId` 和 `browserInstanceId`；不返回 token |
| GET | `/sessions/{id}/event-cursor` | 返回该会话当前最新事件游标 `{cursor}`，供前端切换会话后从游标之后订阅 SSE，避免重放历史流式事件 |
| GET | `/sessions/{id}/messages` | 历史消息（含引用与工具结果渲染数据；Sub Agent 回报以 `role="subagent_result"` 存储，`content` 含 `text`、`child_session_id`、`agent`、`description`、`state`、`model_text`） |
| GET | `/sessions/{id}/tool-calls` | 会话工具调用时间轴：工具名、参数、权限判定元数据（`permission_action`、`permission_resources`、`permission_effect`、`permission_source`、`permission_reason`）、状态与结果 |
| POST | `/sessions/{id}/prompt` | 发送用户消息（支持 `delivery: "steer" \| "queue"`；`images: [{ "data_url": "data:image/png;base64,...", "filename": "..." }]` 最多 4 张、单张 ≤5MB，模型未声明 `vision` 能力时返回 400 `config.vision_unsupported`；若存在暂存撤销会先自动提交回滚再运行） |
| POST | `/sessions/{id}/interrupt` | 暂停/取消当前执行（保留 checkpoint） |
| GET | `/sessions/{id}/context` | 当前上下文用量：`used_tokens`、`context_length`、`usable_tokens`、`percent`、`estimated`、`source=provider\|estimate`、`level=ok\|warning\|critical`、阈值、`compactions` 与 `breakdown`（`system`/`tools`/`user`/`assistant`/`tool_outputs`/`summary`/`other` 成分 token 数） |
| POST | `/sessions/{id}/compact` | 手动压缩上下文，必须显式传 body `{ "confirm": true }`（由 `/compact` 命令触发）；对 checkpoint 旧历史生成摘要并保留最近消息，若压缩后 token 未减少则取消；运行中/等待输入返回 409 |
| GET | `/sessions/{id}/revert` | 当前暂存撤销状态（`staged`、目标消息/序号、原提示词文本） |
| POST | `/sessions/{id}/revert/stage` | 暂存撤销到指定用户提示词之前（body `{ "message_id": "..." }`；仅 user 消息，运行中/有待处理交互返回 409；旧持久记录不删除，仅从活跃视图隐藏） |
| POST | `/sessions/{id}/revert/clear` | 取消暂存回滚（redo，恢复被暂存隐藏的消息与运行记录） |
| POST | `/sessions/{id}/revert/commit` | 提交回滚：裁剪 checkpoint 到目标提示词之前（运行中拒绝；文件快照回滚仅 Git 工作区，后续里程碑） |
| GET | `/sessions/{id}/interactions` | 待回答/历史交互列表 |
| POST | `/interactions/{id}/reply` | 提交交互回答（审批/提问统一协议） |

#### 2.5.1 会话级浏览器扩展桥接

- 扩展端点为 loopback 的 `/browser-bridge/pair`、`/browser-bridge/poll`、`/browser-bridge/result`，不属于通用 `/api/v1` 认证链；pair 使用一次性配对码，poll/result 使用配对后按会话隔离的 Bearer token。
- 每个会话独立维护浏览器实例、扩展 client、owned tab 和任务队列；一个扩展客户端不能读取或完成其他会话的任务，也不能操作其他会话的 tab。result 可携带 `sessionId` 并由服务端二次校验。端点仅接受 loopback Host，并单独处理扩展 origin 的 CORS/preflight。
- Agent 工具通过当前 `session_id` 调度；首选 Electron 宿主由 runtime 自动启动并内部鉴权，打开页面后续操作直接作用于该会话窗口。可选扩展模式打开页面返回 `tabId`，后续操作可显式传 `tab_id`，未传时使用该会话当前 tab。

### 2.6 交互统一协议（复用 freechain 0.1.4 协议）
`interaction.requested` 载荷示例：
```json
{
  "version": 1,
  "kind": "tool_approval",
  "id": "perm-call_123",
  "title": "Approve tool call: delete_file",
  "description": "irreversible action requires human approval",
  "questions": [
    {
      "id": "decision",
      "label": "Allow tool call delete_file?",
      "type": "single_select",
      "options": [
        {"value": "approve", "label": "Allow once"},
        {"value": "reject", "label": "Reject"}
      ],
      "allow_custom": false,
      "required": true
    }
  ],
  "metadata": {
    "tool_name": "delete_file",
    "tool_call_id": "call_123",
    "action": "delete",
    "resources": ["/workspace/a.txt"],
    "boundary": false,
    "irreversible": true,
    "known": true,
    "reason": "irreversible action requires human approval",
    "allowed_decisions": ["approve", "reject"],
    "save_rules": []
  }
}
```
回答：
```json
{"version": 1, "id": "perm-call_123", "cancelled": false, "answers": {"decision": "approve"}}
```
- 权限判定遵循条款 103：`action + resource + effect` 有序规则（后匹配者胜出）+ 只收紧的硬红线 `guardrails`；未匹配或无法解析默认 `ask`。审批选项为 `approve` / `reject`，仅当 `allow_always and can_save` 时追加 `always`（保存仅匹配本次 action + resource 的窄 `allow` 规则）；不可逆、命中硬红线、未知/无法解析（资源 `*`）或被既有 `deny` 规则阻挡时不提供 `always`，也不提供按工具名的整会话记忆。
- `always` 通过 `on_save_rules` 持久化到 Agent 配置 `permission.rules`，重启后重新传入权限引擎；保存规则不能覆盖 `deny` 或硬红线。
- `kind="question"` 由 `AskUserQuestionMiddleware` 使用，支持多题、单选/多选/文本/布尔、自定义输入；freestudio 将选项限制为最多 4 个并始终允许自定义答案；前端对提问单击单选选项直接提交，对工具审批需选择后提交。
- **Sub Agent 交互路由**：子会话不直接产生面向人类的待处理交互；子会话的 `tool_approval` / `question` 中断统一保存到根主会话并在主会话展示（`origin_session_id`、`origin_subagent_type`、`origin_subagent_title` 标识来源，请求 metadata 同样携带 `origin_session_id`）。主会话回答后恢复子会话对应 checkpoint；子会话继承父会话的预设与规则，不设独立权限模式。
- 用户消息 `content_json`：`{ "type": "text", "text": "...", "images": [{ "data_url": "...", "filename": "...", "mime_type": "image/png" }], "reasoning": "..." }`（无图片/推理时不含对应字段）；上下文压缩会写入 `role="notice"` 的提示消息（不进入模型上下文）。
- 前端只实现一个统一表单组件协议；非法回答由协议校验拒绝并提示。

## 3. SSE 事件协议

### 3.1 事件信封
```json
{
  "id": "evt_...",
  "seq": 42,
  "sessionId": "ses_...",
  "runId": "run_...",
  "type": "message.text.delta",
  "ts": "2026-12-26T00:00:00Z",
  "payload": {},
  "protocolVersion": 1
}
```
- `seq` 按会话递增，持久化；SSE 重连带 `Last-Event-ID` 可重放。
- 未知 event type：前端忽略/通用显示兜底，不得崩溃（条款 94）。

### 3.2 v0.1 事件类型
- 会话/生命周期：`session.created`、`session.updated`、`session.deleted`、`run.started`、`run.completed`、`run.failed`、`run.cancelled`、`run.interrupted`
- 消息/流式：`message.user`、`message.completed`、`message.delta`（`{run_id, segment, delta}`，文本增量）、`reasoning.delta`（推理增量；`<thinking>` 标签与 `reasoning_content` 归一化为独立推理事件，不混入正式回答）
- Agent Loop 状态：`run.activity`（`{run_id, phase, label, ...}`，phase 覆盖 `preparing`、`thinking`、`generating`、`tool`、`compacting`、`recovering`、`waiting_input` 等）
- 上下文：`context.usage`（与 `GET /sessions/{id}/context` 同结构）、`context.compacted`（自动/手动压缩信息）
- 工具：`tool.call.started`、`tool.call.updated`、`tool.call.awaiting_approval`、`tool.call.completed`、`tool.call.failed`（内置工具在运行收尾时同步持久化；`subagent` 调用开始时即持久化；载荷携带权限 action/resources/effect/source/reason）
- 权限审计：`tool_permission.decision`（每次最终权限判定：`tool_name/tool_call_id/action/resources/known/boundary/irreversible/engine_effect/effect/source/reason/saved`，保存窄规则时附 `saved_rules`）
- Sub Agent：`subagent.started`、`subagent.updated`、`subagent.completed`、`subagent.failed`、`subagent.cancelled`（父会话事件，载荷含 `child_session_id`、`tool_call_id`、`agent`、`description`、`status/state` 与结果摘要）、`subagent.report`（父会话收到子会话 `<background-result kind="subagent">` 回报并自动唤醒父会话时产生，载荷含 `report_id`、`message_id`、`child_session_id`）
- 交互：`interaction.requested`、`interaction.resolved`、`interaction.cancelled`、`interaction.routed`（子会话交互上报主会话）
- 回滚/状态：`revert.staged`、`revert.cleared`、`revert.committed`
- 错误：`error`（按统一错误模型）
- 用量：每个 run 的 `usage_json` 记录最近一次 Provider `usage_metadata`（`input_tokens` / `output_tokens` / 上下文估算）与估算标记；不提供费用统计界面（条款 56）。上下文策略可在 `agent.json` 的 `context_policy` 中配置 `warning_ratio`、`compact_ratio`、`keep_recent_messages`、`keep_tool_results`。

事件 payload 必须包含 UI 所需信息；工具结果包含渲染契约字段（见第 4 节）。

### 3.2.1 Sub Agent 工具与运行契约（对齐 OpenCode 2.6.x）

- 内置 `subagent` 工具默认对所有顶层 Agent 开放，动作 `subagent` 由预设规则自动放行；子会话继承父 Agent 的权限预设与有序规则，**不设独立权限模式**，子 Agent 定义中的旧 `tool_permission` 配置会被忽略：
  - 输入：`agent`（`general` / `explore` / `agent.json` 的 `subagents` 自定义项）、`description`（3-5 词标签）、`prompt`（完整任务说明）、可选 `model`（模型 pk 或 `provider/model`）、可选 `sessionID`（续接已有子会话）。
  - 输出（JSON 字符串，工具结果 `content`）：`{ "sessionID": "ses_...", "status": "running", "output": "...background result guidance..." }`；调用立即返回，不阻塞父会话。
- 子会话：独立 `session`（`parent_session_id` 指向父会话，新上下文、独立 checkpoint/事件流），子会话默认继承父会话模型，可由子 Agent 定义或 `model` 参数覆盖；工作区与父 Agent 相同。子会话的审批/提问中断不直接向人类展示，而是路由到根主会话处理。
- 后台回报与唤醒：子会话空闲时向父会话写入 `subagent_result` 消息（以 `<background-result kind="subagent" sessionID="..." state="completed|failed|cancelled" description="...">` 注入父模型上下文）并自动触发父会话续跑；父会话运行中/等待交互/存在暂存回滚时回报排队，待父会话空闲后统一投递。连续续接同一子会话时，前一轮未结束前的新提示词入队，子会话序列执行，全部完成后才回报最终结果。
- 内建子 Agent：`general`（完整工具集，不能继续派生）、`explore`（仅 `ls`/`read_file`/`glob_search`/`grep_search`/`web_fetch`/`web_search`/`write_todos`/`ask_user_question`，只读）。自定义可在 `agent.json` 增加 `subagents.<id>`（`description`、`system_prompt`/`system`、`tools`、`model_pk`、`can_delegate`）。
- 限制：`subagent_depth` 默认 `2`（父会话祖先层数达到上限后拒绝嵌套），`subagent_max_concurrent` 默认 `4`（同一父会话同时运行的子会话上限）；取消父会话会向子会话树发送取消并抑制其回报；删除父会话级联删除子会话。
- 历史消息中 `role="subagent_result"` 不进入普通用户气泡，前端渲染为独立回报卡片；父会话工具调用记录中 `tool_name="subagent"` 对应独立 Sub Agent 卡片，可打开子会话查看其工具调用；子会话需要审批/提问时统一在主会话的交互表单中处理并标注来源子智能体。
- 运行时使用 `DefaultGoalReviewer()`（不额外发起模型 goal-review 调用），避免父会话在等待后台回报期间被自动续写或循环；子会话回报通过显式事件/消息投递。

### 3.3 时间轴五档
事件在 UI 按类别归类：`shell`、`edit`、`thinking`、`subagents`、`notices`、`tools`（对齐条款 35），由前端根据用户选择的五档预设（`text-only`、`quiet`、`compact`、`detailed`、`everything`）决定隐藏/分组/独立展开。

## 4. 工具结果渲染契约

```json
{
  "render": {
    "type": "diff | terminal | file | search | generic | ...",
    "version": 1,
    "payload": {}
  },
  "raw": {}
}
```
- 每个内置工具声明结果 schema 与可选渲染类型；前端按注册表渲染；
- 未知 `render.type` 或未知事件使用通用文本/JSON 折叠兜底，不崩溃；
- render 契约版本化，新增字段可忽略，缺失字段使用默认值；
- 工具结果必须可追溯 tool_call_id、名称、参数、状态、耗时（可选）。

## 5. 兼容性与测试要求

- 契约测试覆盖未知事件/未知工具渲染兜底、旧字段缺失默认、非法交互回答校验；
- API 与事件类型变更需版本化并更新本文档；
- 前后端同一协议版本常量来自 `packages/shared`。
