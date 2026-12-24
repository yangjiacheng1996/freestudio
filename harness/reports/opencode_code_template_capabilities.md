# OpenCode 2.6.7 代码模板能力调研报告

> 调研对象：OpenCode 2.6.7（官方文档与 v2.6.7 源码/配置说明，2026-12）
> 目的：为 freestudio 默认 `code` 模板提供能力基线，明确哪些能力复刻、哪些结合 freechain/自由实现、哪些暂不纳入首版。
> 配套宪法：`AGENTS.md` 条款 4、条款 65、条款 66、条款 70、条款 72。

## 一、总体架构与交互模式

- **客户端/服务器架构**：OpenCode 服务端是独立 HTTP 服务，拥有会话、配置、权限、工具执行与 SQLite 数据；TUI、Web、Desktop、SDK、脚本都是客户端，会话与任务不绑定窗口。
- **多界面**：全屏 TUI、`opencode mini`、无头 `opencode run`、Desktop GUI、Web（`opencode pair`）。
- **会话与项目**：
  - 每个会话有独立历史与工作目录；支持多会话、标签页、会话切换、最近会话。
  - 工作目录所在 Git 仓库（含 worktree）视为一个 project；非 Git 目录独立成 project。
  - 支持 Git worktree 创建/列举/删除与会话迁移。
- **输入与上下文**：
  - `@` 文件引用（含行号范围）、`!` Shell 模式、`/` 命令与命令面板。
  - 侧问 `/btw`：基于当前会话上下文回答问题，但不写入会话历史。
- **运行中交互**：
  - 运行中 Enter 为 steer（插入下一次模型调用前），Ctrl+X 后 Enter 为 queue（排队）。
  - `/undo`、`/redo` 基于会话 Rollback + 文件系统快照；消息从活跃视图回滚，持久历史与快照保留。
  - 上下文自动 compaction（可配置保留 token 与 buffer）。
- **快照**：每个模型步骤前后 best-effort 拍照，保存在独立内部 Git 对象库；仅覆盖 Git 工作区目录内文件，未跟踪且超 2 MiB、被忽略文件、外部副作用不覆盖。

## 二、内置工具完整清单（官方文档，2.6.7）

### 文件类
| 工具 | 能力要点 |
|---|---|
| `read` | 读取文本文件或非递归列目录；支持 `offset` / `limit` 分页；文本默认 2000 行 / 50 KiB 每页；可读取 PNG/JPEG/GIF/WebP/PDF（源数据上限 20 MiB）；二进制其他失败 |
| `glob` | 按 glob 模式找文件；默认 limit 100，搜索超时 30s；可指定相对目录与 hidden |
| `grep` | 正则或字面量内容搜索；返回路径、行号、片段；`path`/`include`/`caseSensitive`/`limit`，默认 100 行、30s |
| `edit` | 精确替换文本，要求唯一匹配（除非 `replaceAll`）；写入后可触发格式化 |
| `write` | 创建或覆盖文本文件，自动建父目录，可触发格式化 |
| `patch` | 一个补丁可新增/修改/移动/删除多文件（`*** Add File` / `*** Update File` / `*** Delete File`）；部分模型暴露（如 GPT），其他模型用 edit/write 替代 |

### 命令/Shell
| 工具 | 能力要点 |
|---|---|
| `shell` | 使用宿主用户 shell 执行命令；支持 `workdir`、`timeout`（毫秒，默认前台 2 分钟）；`background=true` 用于长驻进程，返回后完成时通知，无默认超时；大输出截断但完整输出保存在管理文件中；权限资源为扫描出的命令及可推断的外部目录 |

### Web
| 工具 | 能力要点 |
|---|---|
| `webfetch` | 抓取单个 HTTP/HTTPS URL，输出 `markdown`（默认）/`text`/`html`；`timeout` 最大 120s；不支持图片等二进制下载；大输出截断并保留全文 |
| `websearch` | 通过选定搜索集成执行搜索，返回当前信息；可配置 provider、凭证、限流或禁用 |

### 交互
| 工具 | 能力要点 |
|---|---|
| `question` | 暂停执行并向用户展示一个或多个问题；每题有 header、prompt、choices；`multiple` 支持多选；始终提供自由输入；客户端不支持交互则取消；权限 action=`question` |
| `skill` | 按 skill ID 加载技能正文（渐进式披露）；只能加载已宣告或用户明确指定的 skill ID；权限 action=`skill` |

### 自动化/扩展
| 工具/命名空间 | 能力要点 |
|---|---|
| `subagent` | 启动配置好的子智能体（child session）；传 agent ID、description、完整 prompt；始终后台运行，立即返回 sessionID，子智能体空闲及后续每轮工作回报父会话；仅 subagent 模式 Agent 可作为子代理；默认嵌套深度 1（可配 `subagent_depth`，默认 2） |
| `execute`（Code Mode） | 在受限 JS 运行时调用/组合工具目录，适合并行调用与结果处理；运行时无直接文件系统、导入、定时器，仅提供 `fetch`；所有调用仍走各工具自身权限；禁用后 MCP 工具改为直接列出 |
| `opencode.session` 命名空间 | `rename` 改会话标题、`move` 迁移会话目录（安全边界生效） |
| `opencode` worktree 命名空间 | `worktree_create` / `worktree_list` / `worktree_remove` |
| `browser` 命名空间（Desktop） | 控制桌面端附着的浏览器：标签页/导航、页面快照/搜索、点击/表单输入、截图、文件传输、控制台与网络检查、性能 trace、堆内存检查、Lighthouse 审计；文件传输上限 5 MiB；browser 操作不逐个弹权限；页面内容视为不可信数据 |
| `generate_image`（实验） | 生成或编辑图片，后台运行，完成通知保存路径；仅连接了图片模型时出现 |

### 扩展工具
- **MCP**：连接本地/远程 MCP server 后增加工具，权限 action 为 `<server>_<tool>`，默认通过 Code Mode 的 server 命名空间访问，可设 `codemode: false` 直接列出。
- **Skills**：任务说明型扩展，不新增可执行工具，通过 `skill` 工具加载。
- **Attachments / References**：附件注入上下文、引用外部目录/仓库；仍走权限检查。

## 三、`AGENTS.md` 与指令加载机制

- 加载全局 `~/.config/opencode/AGENTS.md`，再加载从当前工作区向 home 方向（或项目根）的各级 `AGENTS.md`；按从近到远的顺序拼接，不解决冲突。
- 工作区外只加载全局文件；可用环境变量关闭项目级发现。
- 目录没有 `AGENTS.md` 时回退读取 `CLAUDE.md`。
- 探索项目时按需发现工作区以下的嵌套 `AGENTS.md`：读取文件/列目录会加载目标到工作区之间的 `AGENTS.md`，去重并保持在模型可见历史中。
- 指令拼接顺序：Agent/provider 系统提示词 → Code Mode 工具指引 → MCP/引用/Skill 指引 → 全局与项目 AGENTS.md 及配置的 instructions → 内置日期/环境上下文 → 会话级指令。
- `opencode.jsonc` 的 `instructions` 数组可附加文件、glob、`~/`、绝对路径、HTTP(S) URL，按配置顺序加载。
- 支持运行中修改 `AGENTS.md` 后在下一次模型请求前更新指令；revert 提交后清空并重载。

## 四、Skills 机制

- 目录结构：`.opencode/skills/<skill-id>/SKILL.md`，可附带 `scripts/`、`references/`、模板文件；技能内路径相对 `SKILL.md` 所在目录。
- 发现位置：全局 `~/.config/opencode/skills`、兼容 `~/.claude/skills` 与 `~/.agents/skills`、项目 `.opencode/skills`（及兼容目录）；向文件系统根搜索；也支持配置 `skills` 数组（本地目录或 HTTP 目录）。
- 支持根级 `*.md` 与嵌套 `SKILL.md`；跳过隐藏目录与 `node_modules`；最多向下搜索 6 层。
- 前置元数据：`name`、`description`、`metadata.opencode/autoinvoke`、`disable-model-invocation`；`name` 只是显示名，ID 由路径决定且大小写敏感。
- 渐进式披露：每个模型步骤只列出允许且有 description 的 skill（ID/name/description），模型调用 `skill(id)` 后才把正文加入上下文，并展示技能目录下最多 10 个附带文件路径样例。
- 权限：`skill` action 支持 allow/ask/deny（隐藏/拒绝加载）。

## 五、Agents 与权限/配置体系

- **Agent 定义**：Markdown 文件（frontmatter + 正文为系统提示词）或 JSONC 配置。
- **模式**：`primary`、`subagent`、`all`；子智能体独立 child session，全新上下文，后台运行并回报父会话。
- **内置 Agent**：`build`（默认编码，允许工具与工作区外访问，敏感 env 读取需审批）、`plan`（只读规划，可写 plan 文件，shell 仍受权限控制）、`general`（subagent，研究/多步工作，不能继续派生子代理）、`explore`（subagent，只读搜索代码/网页）；隐藏维护 agent：compaction/title/summary。
- **Agent 配置项**：description、mode、model（可带 variant，如 `#high`）、system、permissions、steps、hidden、color、disabled、request（V2 保留但暂未发送）。
- **权限模型**：有序规则 `action` + `resource` + `effect`（allow/ask/deny），最后匹配规则生效；action 覆盖 shell、edit（含 write/patch）、read/glob/grep、webfetch/websearch、subagent、skill、external_directory 等；支持通配符、路径归一化、`~/` 展开（shell 资源不展开）。
- **Policies**：更上层的 allow/deny 策略（如 provider.use、tool.use、skill.use），系统/托管策略优先级最高。
- **全局配置**：`opencode.jsonc` 支持 model、default_agent、permissions、policies、agents、snapshots、watcher、formatter、media、tool_output、websearch、mcp、compaction、warming、skills、commands、instructions、references、worktree、plugins、providers 等。
- **Providers**：支持多 provider 配置、自定义模型/上下文/输出限制、headers、variants、OpenAI-compatible 等。

## 六、freestudio code 模板能力对照与落地建议

### P0：首版 code 模板必须覆盖（核心编码闭环）

| 能力 | 来源/实现方式 |
|---|---|
| 文件读取/分页、目录列表、glob、grep | freechain `FilesystemMiddleware` / `FilesystemFileSearchMiddleware` 已有（需评估文件读取媒体与输出限制等增强） |
| 文件创建/覆盖、精确编辑 | freechain `write_file` / `edit_file` 已有；格式化能力可作为增强 |
| 多文件补丁、删除、移动/重命名 | freechain 当前缺失，已纳入 `harness/prompt/freechain_add_middleware.md` 上游补充 |
| Shell 前台/后台/等待命令、超时、工作目录 | freechain `ShellToolMiddleware` 已有；需保证工作区工作目录限制与权限审批 |
| 待办规划 | freechain `TodoListMiddleware`（`write_todos`） |
| Sub Agent 任务委派（隔离上下文、向父汇报） | freechain `SubAgentMiddleware`（`task`）；行为比 OpenCode 同步 `task` 略有差异（OpenCode 子会话后台回报） |
| Skills 渐进式披露 | freechain `SkillsMiddleware`（`load_skill`）+ Agent 私有技能目录；已确认不设全局技能 |
| 项目规范 AGENTS.md | 由 freestudio code 模板实现：读取工作区根及上层目录链 `AGENTS.md` 并合并注入上下文；后续可扩展嵌套按需发现 |
| 工具权限审批与策略 | freechain HITL 已有基础中断审批；风险分级/审批模式/会话记住选择已纳入上游提示词 |
| 向用户提问 | OpenCode 有 `question`；已纳入上游提示词：通用选择题框协议 + Question 中间件 |
| 上下文压缩/清理旧工具输出/摘要 | freechain `SummarizationMiddleware`、`ContextEditingMiddleware` |
| 重试/模型 fallback/调用上限 | freechain Retry/Fallback/CallLimit 中间件 |
| 运行中 steer/queue、取消、编辑回滚 | freestudio runtime + freegraph checkpoint/快照机制按条款 32、39 实现 |
| 联网能力 | `web_fetch`、`web_search` 为 freestudio 自研内置工具；四种模板均需携带 |
| 浏览器自动化 | freestudio 需实现 chromedriver 驱动浏览器工具/能力（对应条款 70） |

### P1：首版应支持或明确的增强

- **MCP 工具接入**：freechain `MCPToolAdapter` + 配置管理。
- **Skills 管理 UI**：按 Agent 私有技能包切换、导入导出，不删除其他技能。
- **模型/Provider 配置 GUI**、连接测试、思考强度列表、高级采样参数（对应条款 51–54）。
- **工具权限页面**：只读/写入/高风险 + 严格/Smart/宽松 + 会话记住选择。
- **格式化器**：写入/编辑后调用可配置 formatter（可作为 code 模板增强）。
- **多会话/子智能体并行与状态事件**：基于 freegraph/自由 runtime 实现。
- **文件快照/undo redo**：按条款 39，Git 工作区文件快照作为独立里程碑，不阻塞 v0.1。
- **Worktree/项目目录管理**：可后续补齐，非 v0.1 核心闭环。

### P2：OpenCode 有但 freestudio 原型阶段可不做

- Code Mode（`execute` JS 沙箱自动组合工具）——可按自身架构后置。
- Desktop 内嵌浏览器完整控制（截图、网络/性能/堆检查、Lighthouse 等）——freestudio 用 chromedriver 提供核心浏览任务即可，深度开发者工具后置。
- `generate_image`、视频生成等与编码模板核心闭环无关的多模态生成工具。
- 插件生态（已明确不需要完全对齐）。
- 托管系统策略/MDM/企业策略、云端 Console 等。

## 七、结论

freestudio 的 `code` 模板以**核心编码闭环**为目标，不追求 OpenCode 外围生态完全对齐：
- 尽量复用 freechain 已有的文件、搜索、Shell、Todo、SubAgent、Skills、上下文与可靠性中间件；
- 通过 freechain 上游补充文件补丁/删除/移动、权限策略、Question 通用交互协议；
- 由 freestudio 自身实现 `AGENTS.md` 加载、web_search/web_fetch、chromedriver 浏览器能力、运行中 steer/queue/回滚与多端 UI；
- 明确 P2 项目不进入 v0.1 范围，避免范围膨胀。
