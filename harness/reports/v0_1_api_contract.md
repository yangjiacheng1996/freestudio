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
| POST | `/storage/migrate` | 触发/确认存储目录切换（需无运行任务） |
| GET | `/events` | SSE 订阅（支持 `session_id`、`Last-Event-ID`/`seq` 重放） |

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
| GET/PUT | `/agents/{id}/tool-permissions` | 独立工具权限页面数据：工具清单与风险等级映射、默认风险、审批模式（strict/smart/loose）、记住选择开关；按 Agent 持久化到 agent.json |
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
| GET/POST | `/agents/{id}/sessions` | 列表/创建会话（会话代表一个待办任务） |
| GET/DELETE | `/sessions/{id}` | 会话详情/删除 |
| GET | `/sessions/{id}/messages` | 历史消息（含引用与工具结果渲染数据） |
| GET | `/sessions/{id}/tool-calls` | 会话工具调用时间轴：工具名、参数、风险等级、审批模式、状态与结果 |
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

### 2.6 交互统一协议（复用 freechain 协议）
`interaction.requested` 载荷示例：
```json
{
  "version": 1,
  "kind": "tool_approval",
  "id": "perm-call_123",
  "title": "Approve tool call: destroy",
  "description": "strict mode requires approval for high tools",
  "questions": [
    {
      "id": "decision",
      "label": "Allow tool call destroy?",
      "type": "single_select",
      "options": [
        {"value": "approve", "label": "Approve once"},
        {"value": "approve_session", "label": "Always allow this tool in this session"},
        {"value": "reject", "label": "Reject"},
        {"value": "reject_session", "label": "Always reject this tool in this session"}
      ],
      "allow_custom": false,
      "required": true
    }
  ],
  "metadata": {"tool_name": "destroy", "risk": "high", "mode": "strict"}
}
```
回答：
```json
{"version": 1, "id": "perm-call_123", "cancelled": false, "answers": {"decision": "approve"}}
```
- `kind="question"` 由 `AskUserQuestionMiddleware` 使用，支持多题、单选/多选/文本/布尔、自定义输入；freestudio 将选项限制为最多 4 个并始终允许自定义答案；前端单击单选选项即直接提交回答。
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
- 工具：`tool.call.started`、`tool.call.updated`、`tool.call.awaiting_approval`、`tool.call.completed`、`tool.call.failed`（当前在运行收尾时同步持久化）
- 交互：`interaction.requested`、`interaction.resolved`、`interaction.cancelled`
- 回滚/状态：`revert.staged`、`revert.cleared`、`revert.committed`
- 错误：`error`（按统一错误模型）
- 用量：每个 run 的 `usage_json` 记录最近一次 Provider `usage_metadata`（`input_tokens` / `output_tokens` / 上下文估算）与估算标记；不提供费用统计界面（条款 56）。上下文策略可在 `agent.json` 的 `context_policy` 中配置 `warning_ratio`、`compact_ratio`、`keep_recent_messages`、`keep_tool_results`。

事件 payload 必须包含 UI 所需信息；工具结果包含渲染契约字段（见第 4 节）。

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
