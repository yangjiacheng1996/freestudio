> **范围更新（2026-12-29）**：`kb_*` 与 `notes_*` 工具已取消，不作为 freestudio 当前实现依据；本文仅保留上游中间件调研历史。

# freechain 中间件与工具清单调研报告

> 调研对象：本地 `/home/ctyun/workspace/github/freechain`（freechain 0.1.2，Python ≥ 3.11）
> 目的：确认 freestudio 首版内置工具与中间件边界，避免重复实现 freechain 已有能力。
> 说明：本报告区分“中间件（AgentMiddleware）”与“工具适配器（非 AgentMiddleware，但生成 Tool）”。

## 一、freechain 现有中间件完整名单（18 个具体中间件 + 1 个基类）

### 1. 仅做流程控制/拦截、不注入工具的中间件（10 个）

| 中间件 | 作用 | 提供工具 |
|---|---|---|
| `ModelRetryMiddleware` | 模型调用失败时按异常类型重试，指数退避 | 无 |
| `ToolRetryMiddleware` | 工具调用失败时重试，可指定工具集合与失败策略 | 无 |
| `ModelFallbackMiddleware` | 主模型失败时切换备用模型 | 无 |
| `ModelCallLimitMiddleware` | 限制每个 thread / 每次 run 的模型调用次数 | 无 |
| `ToolCallLimitMiddleware` | 限制全局或指定工具的调用次数，可继续/结束/报错 | 无 |
| `SummarizationMiddleware` | 超过消息数/token/上下文比例阈值时摘要旧历史，保留近期消息 | 无 |
| `ContextEditingMiddleware` | 使用 `ClearToolUsesEdit` 在 token 超限时清理旧工具输出，保留最新工具结果 | 无 |
| `HumanInTheLoopMiddleware` | 工具调用中断审批，支持 approve / edit / reject / respond，需 checkpointer；当前仅支持工具审批（`type: "tool_approval"`），`respond` 是带消息的拒绝，不是通用提问能力 | 无 |
| `PIIMiddleware` | 检测/脱敏 email、credit_card、ip、mac_address、url 等，支持 redact/mask/hash/block | 无 |
| `LLMToolSelectorMiddleware` | 用（可更小的）选择模型为当前用户消息挑选相关工具子集 | 无 |

辅助项：`AgentMiddleware` 基类定义双轨钩子（before/after agent/model 节点轨 + wrap_model_call/wrap_tool_call 包装轨）；`TokenCounter`、`count_tokens_approximately` 是上下文管理工具函数，不是中间件。

### 2. 自带工具注入的中间件（8 个）

| 中间件 | 注入的工具 | 说明 |
|---|---|---|
| `TodoListMiddleware` | `write_todos` | 任务规划/待办，含规划系统提示与并行调用保护 |
| `FilesystemMiddleware` | `ls`、`read_file`、`write_file`、`edit_file` | 限定 `root_path` 的文件读写，`read_only=True` 时不注入写工具 |
| `FilesystemFileSearchMiddleware` | `glob_search`、`grep_search` | 根目录内文件模式匹配与正则内容搜索，支持 ripgrep 回退纯 Python |
| `ShellToolMiddleware` | `run_command`、`run_background_command`、`wait_background_command` | 短命令阻塞执行、长命令后台执行并在下一模型调用前回填输出；支持命令前缀白名单 |
| `SubAgentMiddleware` | `task` | 按 `SubAgentSpec` 派生子智能体，隔离消息/模型/工具/中间件，支持同步与异步路径 |
| `SkillsMiddleware` | `load_skill` | 扫描 `SKILL.md`，渐进式披露（dynamic_prompt 列名称+描述，按需加载正文），支持热重载 |
| `MemoryMiddleware` | `read_memory`、`search_memories`、`write_memory`、`delete_memory` | 基于 freegraph `Store` 的长期记忆工具；当前 `search_memories` 是内容子串过滤；支持 `read_only=True` |
| `ToolSearchMiddleware` | `tool_search` | 工具目录惰性加载，内置 `BM25ToolRetriever` 对工具名/描述/参数检索，状态记录 `tool_search_loaded` |

## 二、非中间件但会生成工具/能力的适配器（2 类）

| 名称 | 类型 | 能力 |
|---|---|---|
| `SkillsAdapter` | 工具适配器 | 把 Skills 暴露为工具：`tools()` 为每个 skill 生成一个零参数工具；`loader_tool()` 生成单个 `load_skill(name)`；支持热重载。与 `SkillsMiddleware` 功能有部分重叠，应按实现方案二选一或明确组合方式 |
| `MCPToolAdapter` + `McpClient` / `StdioTransport` / `HttpMcpTransport` | MCP 适配器与传输 | 零 MCP SDK 依赖连接 MCP 服务器（JSON-RPC，stdio 或 HTTP/SSE），把服务器工具列表转换为 freechain `Tool`；不是 AgentMiddleware，需要应用层注册生成的工具 |

另外，freechain 核心还包含 ReAct Loop 与强制 Goal 评审（`GoalReviewer`，概念 `agents/goal.py`），不属于可插拔中间件名单，作为框架基础能力直接使用。

## 三、freestudio 处理策略建议

### A. 直接使用 freechain 现有中间件（不重复造轮子）

**流程/安全/上下文类（无工具注入）：**
- `ModelRetryMiddleware`、`ToolRetryMiddleware`
- `ModelFallbackMiddleware`
- `ModelCallLimitMiddleware`、`ToolCallLimitMiddleware`
- `SummarizationMiddleware`、`ContextEditingMiddleware`
- `HumanInTheLoopMiddleware`（保持与 LangChain 兼容的简单审批契约与现有行为，不重写；复杂工具权限与提问由新增能力提供）
- `PIIMiddleware`（按需启用）
- `LLMToolSelectorMiddleware`（工具很多时按需启用）

**工具提供类（内置工具直接复用）：**
- `TodoListMiddleware` → `write_todos`
- `FilesystemMiddleware` → `ls`、`read_file`、`write_file`、`edit_file`
- `FilesystemFileSearchMiddleware` → `glob_search`、`grep_search`
- `ShellToolMiddleware` → `run_command`、`run_background_command`、`wait_background_command`
- `SubAgentMiddleware` → `task`
- `SkillsMiddleware` → `load_skill`（渐进式披露方案优先；`SkillsAdapter` 作为备选适配方式）
- `MemoryMiddleware` → `read_memory`、`search_memories`、`write_memory`、`delete_memory`（用于 freegraph Store；首版可评估 `read_only=True`）
- `ToolSearchMiddleware` → `tool_search`

**适配器类：**
- `MCPToolAdapter` 及其 transports 直接用于把外部 MCP 工具注册进 freestudio Agent。
- `SkillsAdapter` 按技能包管理方案决定是否使用，避免与 `SkillsMiddleware` 双重注入。

### B. 由 freestudio 自己实现为内置 Tool 的功能（freechain 不需要提供通用中间件）

以下功能与 freestudio 的应用形态/产品功能强相关，不属于 freechain 通用中间件范围，作为 freestudio 内置 Tool 注册到 Agent：

| freestudio 工具（建议命名） | 说明 |
|---|---|
| `kb_keyword_search` | RAG 知识库关键字检索（SQLite FTS5 / BM25），对应条款 61 中期记忆 |
| `kb_semantic_search` | RAG 知识库向量语义检索（SQLite + sqlite-vec），对应永久记忆，按需调用 |
| `notes_search` | 检索笔记（首版独立笔记模块挂载给智能体） |
| `notes_read` | 读取笔记内容（首版只读；笔记写入类工具是否开放待后续确认） |
| `web_search` | 联网搜索，作为知识库之外的补充知识来源 |
| `web_fetch` | 抓取并提取网页内容（与 web_search 配套，可按首版范围裁剪） |

说明：
- Store 的读取/写入/搜索/删除已由 freechain `MemoryMiddleware` 提供，不在 freestudio 重复实现同名工具。
- `kb_keyword_search` / `kb_semantic_search` 与 Store 的 `search_memories` 职责不同，分别对应“知识库内容”与“结构化跨会话 Store”。
- 这些 freestudio 工具必须遵循统一工具 schema、风险分级、权限审批与结果事件契约。

### C. freechain 目前缺失、建议回去补充的中间件能力（需人类决策）

按条款 23 的“复用性 / 行业标准性 / LangChain/LangGraph 是否已有适配器”原则，以下为候选缺口，需人类评审后决定是否在上游 freechain 补充：

| 候选缺口 | 现状 | 建议方案 | 是否应上游补充 |
|---|---|---|---|
| 文件删除/移动/重命名/补丁应用 | `FilesystemMiddleware` 只有 `ls`、`read_file`、`write_file`、`edit_file`，没有 delete/move/apply_patch | 扩展 `FilesystemMiddleware` 增加 `delete_file`、`move_file`、`apply_patch`（或 `patch_file`）并保持 root 约束 | 建议上游补充（编码智能体高频、通用） |
| 工具权限策略模型（旧版静态风险分级 + 严格/Smart/宽松 + 会话记忆，0.1.4 起已被规则引擎替代） | `HumanInTheLoopMiddleware` 只提供与 LangChain 兼容的简单单次中断审批与 approve/edit/reject，没有按真实 action/resource 的策略判定与硬红线 | **不修改 HITL**；采用 freechain 0.1.4 `PermissionPolicyMiddleware`（`action + resource + effect` 有序规则 + analyzer + 只收紧 guardrails），复用通用用户交互协议发起审批 | 已在上游 0.1.4 交付并移除旧 `ToolPermissionPolicyMiddleware` |
| 通用选择题/自定义输入交互协议与 Question 能力 | `HumanInTheLoopMiddleware` 只处理 `tool_approval` 中断，`respond` 仅是拒绝消息，没有通用提问/表单能力；且为保持 LangChain 迁移兼容不应重写 HITL | 新增**通用用户交互协议**（支持单选、多选、自由文本、自定义输入、多字段，版本化 schema）以及独立的 `AskUserQuestionMiddleware`；`PermissionPolicyMiddleware`（0.1.4 起）与 `AskUserQuestionMiddleware` 共同复用该协议，HITL 保持冻结不动 | 建议上游补充（OpenCode、Claude Code 等均有 question 类能力，行业通用） |
| 工具结果/状态事件的 UI 呈现协议 | freechain 负责 ToolMessage/事件流，但没有“工具 UI 渲染类型/schema 版本”契约 | 属于 freestudio 前后端协议层，不建议放进 freechain 中间件；由 freestudio runtime 统一转换 | 不需要上游补充 |
| RAG / 笔记 / 联网搜索工具 | freechain 无对应内置工具或中间件 | 作为 freestudio 内置工具实现；若未来证明跨应用通用，再按条款 23 评估是否上提到 freechain（或作为可选集成包） | 首版不需要上游补充 |
| Store 的完整 BM25 关键字检索 | `MemoryMiddleware.search_memories` 目前是子串过滤，Store 接口能力需检查 | 首版中期记忆的 BM25 关键字走 SQLite FTS5 RAG；Store 用 key/子串/命名空间检索已够用；若未来要求 Store 全文 BM25，再评估上游增强 | 暂不阻塞首版 |

### D. 结论清单（供第 65 题写入宪法）

1. **直接复用 freechain 中间件**：全部 18 个现有中间件按需组合，其中工具注入类直接提供 Todo、文件读写、文件搜索、Shell、SubAgent、Skills、Store Memory、ToolSearch 等内置工具；适配器直接复用 `MCPToolAdapter`，`SkillsAdapter` 与 `SkillsMiddleware` 二选一。
2. **freestudio 自研内置 Tool**：`kb_keyword_search`、`kb_semantic_search`、`notes_search`、`notes_read`、`web_search`、`web_fetch`（首版范围可按产品确认裁剪）。
3. **需 freechain 上游补充的候选**：扩展 `FilesystemMiddleware`（delete/move/apply_patch）、新增通用用户交互/选择题框协议、新增 `PermissionPolicyMiddleware` 与 `AskUserQuestionMiddleware`（后两者共同复用通用交互协议）；现有 `HumanInTheLoopMiddleware` 保持冻结并维持 LangChain 兼容 API，不重写；其余由 freestudio 应用层实现。
