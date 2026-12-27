# OpenCode 2.6.x Sub Agent 机制调研与 freestudio 落地设计

> 调研时间：2026-12-27
> 参考基线：OpenCode 2.6.x（源码 `anomalyco/opencode` `e0414aa`，官方文档 `https://opencode.ai/docs/agents`）
> 依据：`AGENTS.md` 条款 31（蜂巢模式）、32（并发/取消）、35（时间轴 subagents 类别）、36（权限审批）、65（复用 freechain 中间件）、70（内置模板）、79（Sub Agent 禁止定时任务）、95（职责边界）

## 一、调研范围与一手来源

本次调研直接阅读 OpenCode 2.6.x 源码与官方文档，而非仅依据二手描述：

- 官方文档 `docs/agents`：Agent 定义、`mode`（`primary`/`subagent`/`all`）、内置 Agent、`subagent` 权限规则、subagent 后台回报语义。
- `packages/core/src/tool/plugin/subagent.ts`：`subagent` 工具输入/输出 schema、深度检查、子会话创建/续接、权限断言、后台返回文案。
- `packages/core/src/session/subagent-job.ts`：子会话后台 Job 生命周期、取消/恢复语义。
- `packages/core/src/session/subagent-completion.ts`：`<background-result kind="subagent">` 回报格式、无文本兜底、后台未完成任务列表。
- `packages/core/src/session/subagent-depth.ts`：`experimental.subagent_depth` 默认值 2 及祖先链深度检查。
- `packages/core/src/session/execution/subagent-report.ts`：子会话 idle 时向父会话投递 synthetic 回报、held/pending 与唤醒机制。
- `packages/core/src/session/compaction-subagents.ts`：上下文压缩时在 checkpoint 中记录直接子会话清单 `<subagents>`。
- `packages/desktop/.../subagent_card.rs`、`features/subagents`、TUI `routes/session/tools/subagent.rs`：子智能体卡片、后台活动胶囊、子会话状态栏与返回父会话交互。
- 测试 `packages/core/test/tool-subagent.test.ts`、`subagent-*`：后台续接、深度、权限、重启回放等行为断言。

## 二、OpenCode 机制拆解

### 2.1 Agent 模式与内置 Sub Agent

- Agent 具备 `mode`：`primary`（主会话）、`subagent`（仅由子会话工具启动）、`all`（两者皆可）；新自定义 Agent 默认 `primary`。
- 内置可见 Agent：
  - `build`（primary，默认编码）
  - `plan`（primary，只读规划）
  - `general`（subagent，研究/多步工作，不能继续派生子代理）
  - `explore`（subagent，只读搜索代码/网页）
  - 隐藏维护 Agent：`compaction`、`title`、`summary`。
- `subagent` 工具只允许解析 `mode != primary` 的 Agent；`agent.mode === "primary"` 直接报错。

### 2.2 `subagent` 工具契约

- 输入（`SubagentTool.Input`）：
  - `agent: string`：目标子 Agent ID；
  - `description: string`：3–5 词任务标签，用于 UI 展示；
  - `prompt: string`：完整任务说明（子会话全新上下文，必须自带上下文）；
  - `model?: string`：可选 `provider/model` 或 `provider/model#variant`，仅用户明确指定时使用，且必须是聊天模型；
  - `sessionID?: Session.ID`：可选，向已有子会话发送后续消息（运行中或已完成均可）。
- 输出（`SubagentTool.Output`）：
  - `{ sessionID, status: "running", output }`；
  - `output` 明确告诉父模型：子智能体在后台运行；空闲及之后每一轮工作结束时都会收到 `<background-result kind="subagent">`；**禁止 sleep/poll/主动轮询或重复工作**；可以并行做不重叠任务或告知用户后结束本轮；续接同一 `sessionID`。
- 关键行为：
  - `subagent` 调用立即返回 `sessionID`，**始终后台运行**；父模型结束本轮后，子会话完成会以 synthetic 消息唤醒父会话。
  - 子会话以 `parentID: context.sessionID` 创建，拥有独立上下文与模型；默认继承父会话模型，可被 Agent 配置或 `model` 覆盖；续接时切换 Agent 时可切换子会话 Agent/模型。
  - OpenCode 会为子会话用户提示前加 `"You are a subagent spawned by another session.\n"`，避免子模型误以为在与用户直接对话。
  - 续接时校验 `existing.parentID === context.sessionID`，防止跨父会话越权续接；子会话 ID 不存在或不属于当前父会话会直接报 ToolFailure。
  - 权限：父会话执行 `subagent` 权限检查（`action: subagent`, `resource: agent.id`）；**子会话使用自己的权限配置**，父无法通过派生绕过自身/子 Agent 权限。
  - 取消：父会话停止树会递归停止子会话（`SessionStopTree`）；被取消的子任务不会把迟到结果误交付；子会话取消由调用方触发时会产生 cancelled 回报。
  - 嵌套：`experimental.subagent_depth` 默认 2，按父会话祖先链计数；达到上限后拒绝再派生（`Subagent depth limit reached`）。
  - 持久化与恢复：子会话及 Job 持久化在 SQLite；崩溃后 held/rehydrate 恢复未领取的子任务与回报；回报 ID 与消息 ID 一致，避免重复投递。

### 2.3 回报格式与父上下文

- synthetic 消息文本：
  ```text
  <background-result kind="subagent" sessionID="ses_..." state="completed" description="...">
  ...子会话最后文本...
  </background-result>
  ```
- `state` 可为 `completed` / `running`（仍有后台子任务）/ `error` / `cancelled`；无文本完成时使用 `"Subagent completed without a text response."`；失败使用错误信息；取消使用 `"Subagent cancelled"`。
- 子会话完成后父会话被唤醒，合成消息进入父模型上下文（作为用户/合成输入），由父模型决定如何向用户汇报或继续工作。
- 上下文压缩时（`compaction-subagents.ts`）会收集直接子会话列表写入压缩 checkpoint 的 `<subagents>` 块，保留“有哪些子代理、状态、标题”，最多 20 个（运行中的优先，最多 10 个最近空闲）。

### 2.4 UI/交互要点

- 时间轴工具卡片（Desktop/TUI）：
  - 标题如 `General Subagent — description`，带模型标签、耗时；
  - 运行中显示 running/spinner，完成后显示首行结果或失败错误；
  - 点击卡片可进入子会话页面；子会话状态栏显示状态、耗时、Agent/模型与“Main session（Esc 返回父会话）”；
  - 子会话不提供普通输入框，只能查看进度、处理审批/提问并返回父会话。
- 后台活动胶囊（Desktop `features/subagents`）：在输入框上方聚合显示正在运行的子智能体/脚本/Shell 数量与条目，可暂停/取消并进入子会话。
- 子会话等待权限/提问时，父会话卡片显示等待状态，需要打开子会话处理。

## 三、freestudio 现状核对（开发前）

- 数据库 `sessions` 已有 `parent_session_id` 列，但只是预留：`AgentService` 从未创建子会话，`GET /agents/{id}/sessions` 也不区分父子。
- 运行时 `build_agent` 未装配 freechain `SubAgentMiddleware`，也没有自定义 Sub Agent 工具；默认 `code` 模板 `tools` 列表无 `subagent`/`task`。
- 前端仅 `toolCategory()` 将 `task`/`subagent*` 映射到 `subagents` 类别；没有子会话查看、回报卡片、运行活动条等交互。
- 结论：**Sub Agent 功能在本次开发前尚未实现**，仅有数据模型预留与 UI 分类占位。

## 四、freestudio 落地方案

### 4.1 与 OpenCode 的语义对齐

采用 OpenCode 2.6.x 的 `subagent` 后台 child session 语义，而不是仅使用 freechain `SubAgentMiddleware` 的同步 `task` 返回文本路径：

| 能力 | OpenCode 2.6.x | freestudio v0.1 实现 |
|---|---|---|
| 工具 | `subagent` 始终后台返回 sessionID | 新增 `subagent` 工具（同输入字段，兼容 `subagent_type`/`session_id` 别名），立即返回 `{sessionID,status:"running",output}` |
| 子会话 | 独立 child session，全新上下文，后台运行 | `sessions` 子会话行（`parent_session_id`/`subagent_type`/`parent_tool_call_id`/`model_pk`），独立 checkpoint/事件/审批/消息 |
| 回报 | `<background-result kind="subagent">` 唤醒父会话 | 子会话结束写入 `subagent_reports`；父会话空闲时生成 `role="subagent_result"` 消息并以 `<background-result>` 注入父模型自动续跑 |
| 续接 | 传 `sessionID`；运行中子任务 join | 传 `sessionID`；运行/等待中子会话新提示词入队（DB queued 消息），序列执行后统一回报 |
| 子 Agent 类型 | 内置 `general`/`explore` + 自定义 Markdown/config | 内置 `general`（全工具、不可再派生）、`explore`（只读工具白名单）；`agent.json` 的 `subagents` 可覆盖/新增 |
| 工具权限 | 父 `subagent` 权限控制可派生；子会话用自身权限 | 父工具权限策略控制 `subagent`（默认风险 `read`，可改 `write`/`high` 走审批）；子会话复用 `ToolPermissionPolicyMiddleware`，审批/提问出现在子会话 UI |
| 嵌套深度 | `experimental.subagent_depth` 默认 2 | `agent.json` 的 `subagent_depth`（或 `experimental.subagent_depth`）默认 2；按祖先链检查 |
| 并发控制 | 后台 Job / Session 停止树 | `subagent_max_concurrent` 默认 4（同父并发子会话上限）；父取消递归取消子会话并抑制回报 |
| 取消/删除 | stop tree / 会话级联 | `request_cancel` 向子会话树传播取消；删除父会话使用递归 CTE 级联删除子会话 |
| UI | 子智能体卡片 + 后台活动胶囊 + 子会话页面 | 父时间轴 Sub Agent 卡片（状态/摘要/提示词/打开子会话）、输入框上方活动条、子会话页（标题返回主会话、无普通输入框、显示工具/审批/提问/状态条）、`subagent_result` 回报卡片 |
| 压缩 | 压缩 checkpoint 记录 `<subagents>` | 暂未在压缩提示中加入子会话清单（后续可与上下文压缩策略一起增强）；压缩仍保留当前消息历史 |

### 4.2 实现位置

- `runtime/src/freestudio_runtime/subagents.py`：内置/自定义定义解析、`subagent` 工具与输入 schema、只读工具白名单 `ToolAllowlistMiddleware`、回报渲染。
- `runtime/src/freestudio_runtime/runner.py`：
  - 按会话生效配置（`_effective_agent_config`）注入子 Agent 提示词/模型/工具白名单；
  - 后台子会话 worker、队列、取消传播、回报入库、父会话自动唤醒 worker；
  - 会话级 RLock 串行化同一会话 Run（含父会话回报唤醒与子会话续接）；
  - 父会话 `subagent` 工具调用即时持久化，子会话状态事件驱动父 UI 刷新；
  - `DefaultGoalReviewer()`：关闭 freechain 默认 goal-review 模型调用，避免模型在等待后台回报时被自动 CONTINUE 循环续写。
- `runtime/src/freestudio_runtime/db.py`：`schemaVersion = 3`，新增 `sessions.subagent_type/parent_tool_call_id/model_pk` 与 `subagent_reports` 表。
- `runtime/src/freestudio_runtime/agents.py`：模板加入 `subagent` 工具与默认 `read` 风险；顶层会话列表过滤 child；子会话创建/摘要列表/级联删除。
- `runtime/src/freestudio_runtime/app.py`：`GET /sessions/{id}/children`。
- `packages/core/src/index.ts`：`SessionApiModel` 新字段、`SubagentSessionApiModel`、`getSession`、`listChildSessions`。
- `apps/web/src/App.tsx`、`store.ts`、`subagents.ts`、`styles.css`：子智能体卡片/回报卡片/活动条/子会话页面/事件刷新与状态处理。
- 测试：`runtime/tests/test_subagents.py`（后台派发、回报唤醒、只读 explore、续接、深度限制、子会话审批恢复、级联删除）、`apps/web/tests/subagents.test.ts`。

### 4.3 配置说明

在 `agents/<agent-id>/agent.json` 中可选配置：

```json
{
  "subagent_depth": 2,
  "subagent_max_concurrent": 4,
  "subagents": {
    "reviewer": {
      "description": "审查当前改动并列出问题",
      "system_prompt": "Review the changes. Do not edit files.",
      "tools": ["read_file", "grep_search", "glob_search"],
      "model_pk": "mdl_...",
      "can_delegate": false,
      "tool_permission": {"mode": "strict", "default_risk": "read"}
    }
  }
}
```

- `tools` 缺省表示继承完整工具集；内置 `explore` 固定只读白名单；`can_delegate: false` 时不装配 `subagent` 工具。
- 子 Agent 定义随宿主 Agent 导出/导入；凭据仍由 Provider 加密管理，不进入 Agent 配置。

### 4.4 已知差异与后续增强

- OpenCode 的子会话 Job 支持进程崩溃后的 held/rehydrate 恢复；freestudio 当前后台线程在进程退出后会遗留 `running` 行，后续里程碑需增加启动恢复/重连与任务超时。
- OpenCode 压缩时记录 `<subagents>` 列表；freestudio 尚未加入压缩摘要块，但保留子会话与回报表，后续可接入 `SummarizationMiddleware` 生成的摘要上下文。
- OpenCode 支持子会话跨服务恢复与 `subagent_join` 标记；freestudio v0.1 先保证本地单 runtime 后台执行、队列续接、审批交互与自动回报闭环。
- 本方案复用 freechain 工具权限/交互/checkpoint 中间件，但后台子会话与回报唤醒由 freestudio runtime 自研编排（freechain `SubAgentMiddleware` 为同步内联执行，无法满足 child session UI/审批/持久回报要求）；如后续 freechain 提供对应异步子智能体契约，可按条款 23 反馈上游并评估迁移。
