# freestudio code 模板 ↔ OpenCode 2.6.7 能力对照表（COMPAT.md）

> **适用基线**：freestudio 预览版 `0.2.2` + Spec Kit 适配（`code` 等内置模板版本 `1.3.0`，2027-01-02）
> **对照对象**：**OpenCode 2.6.7**（宪法条款 4 / 72 锁定的能力参考基线）
> **依据**：`AGENTS.md` 条款 4、30、35、39、40、51–57、65–75、87–94、103；
> 调研报告 `harness/reports/opencode_code_template_capabilities.md`、`harness/reports/opencode_subagent_research.md`。
>
> **关系声明**：freestudio 与 OpenCode 没有代码、商标或运行期关联。本文件只记录“能力对照与刻意差异”，不复制 OpenCode 源码、素材或插件生态。
>
> **状态图例**：
> - `SAME`：核心行为等价（实现自主，未必同 API 名称）
> - `PARTIAL`：具备核心能力，但参数、边界或体验是子集/简单版
> - `STRICTER`：freestudio 主动收紧（安全/权限/资源边界更严格）
> - `DIFF`：刻意差异（含 freestudio 额外扩展），附原因
> - `DEFERRED`：原型阶段不纳入（P1/P2），或明确留待后续里程碑

---

## 1. 总结论

`code` 模板覆盖宪法条款 4 / 72 要求的**核心编码闭环**：

- 文件读取、目录列出、glob/grep 搜索、文件创建/覆盖/精确编辑、删除/移动、严格 unified-diff patch；
- Shell 前台/后台执行与等待、超时与取消；
- Todo 规划、Subagent 委派、Skills 渐进式披露、向用户提问；
- `AGENTS.md` 工作区及上层目录链加载；
- 工具权限 `action + resource + effect` 规则、标准/严格/自由模式预设、硬红线（自由模式为显式例外）与人工审批；
- 上下文裁剪与滚动摘要、运行中 steer/queue、取消与 checkpoint 恢复；
- `web_fetch` / `web_search` 与基于内置 Chromium / 浏览器扩展的浏览器自动化；
- MCP（stdio / HTTP-SSE）、Agent 私有自定义 `@tool` Python 文件、模型供应商 GUI 配置与 fallback；
- Git 工作区文件快照与编辑重发/撤销。

**预览版 P1 对齐结果**：原 COMPAT 中列出的 10 项 P1 差距已全部实现并在浏览器与自动化测试中验证：
文件工具增强、写后格式化、Shell `workdir`/输出落盘/后台重启策略、直接 HTTP `web_fetch` 与可配置 `web_search`、全局/嵌套/`CLAUDE.md`/`instructions` 热更新、`@`/`!`/`/btw`/命令面板、按模型步骤快照与 `/undo` `/redo`（含非 Git 后端）、浏览器多标签/查找/等待/求值/控制台/网络/上传下载/性能 trace、Skills 附带文件与元数据、独立 Subagent 配置文件导入及 Worktree 工具命名空间与会话迁移。

**Spec Kit SDD 适配**：freestudio 支持从工作区 `.freestudio/commands/*.md` 加载自定义斜杠命令（`GET /api/v1/sessions/{id}/commands` 与 `POST /api/v1/sessions/{id}/commands/expand`），按官方 Spec Kit `generic` 集成布局生成命令并原样传递 `$ARGUMENTS` 展开后的提示词；内置模板 System Prompt 同步升级至 `1.3.0`，明确 Spec Kit `.specify/` 工作流与审批/安全边界。

与 OpenCode 2.6.7 相比，当前剩余差距集中在：

1. **设计边界/更严格策略**：统一 Agent 不设 Plan/Build 模式；工具权限默认 fail-closed、不可逆操作强制人工审批且无“始终允许”（仅用户在工具权限页显式确认的自由模式可关闭审批，且仍保留工具自身文件/工作区限制）；Skills 仅 Agent 私有、不设全局/跨 Agent 共享；MCP 默认禁用；
2. **P2/明确不做**：Code Mode（`execute` JS 沙箱）、插件市场/插件生态、`generate_image` 等多模态生成、企业托管策略/MDM、完整远程配对/Console；
3. **OpenCode 外围体验细节**：Anthropic/Gemini 原生 Provider、精确 tokenizer、OpenCode 命令面板的全部内置动作、Worktree 深层 UI 编排等，保持为后续可演进差异。

---

## 2. 工具能力逐项对照

| 能力 | OpenCode 2.6.7 | freestudio `code` 模板 | 状态 | 差异与依据 |
|---|---|---|---|---|
| 读取文件/列目录 | `read`：文件或非递归目录；`offset`/`limit`；默认 2000 行 / 50 KiB；支持 PNG/JPEG/GIF/WebP/PDF（源上限 20 MiB）；其他二进制报错 | `ls(path)` + `read_file(path, offset=0, limit=None)`：根工作区虚拟路径；默认 2000 行 / 50 KiB；UTF-8 文本按行分页；PNG/JPEG/GIF/WebP 与 PDF 在模型声明 vision 时以多模态内容块返回（源上限 20 MiB）；路径被严格限制在工作区内 | `SAME`（核心） | 默认读取上限、分页与图片/PDF 能力已对齐；Media 读取依赖模型 vision 声明，文本无 OpenCode 的独立二进制报错细节 |
| 文件写入 | `write`：创建/覆盖，自动建父目录，可触发格式化 | `write_file(path, content)`：UTF-8 创建/覆盖，自动建父目录，工作区边界校验；支持 Agent 配置的写后格式化命令 | `SAME`（核心） | 已支持 `formatter.command`（`{files}` 占位符/自动追加文件路径），格式化失败不掩盖写入成功 |
| 精确编辑 | `edit`：唯一匹配替换，支持 `replaceAll`；可触发格式化 | `edit_file(path, old_string, new_string, replace_all=False)`：唯一匹配校验，多匹配默认报错，支持全部替换；成功后执行写后格式化 | `SAME`（核心） | 核心语义与格式化钩子已对齐 |
| 多文件补丁 | `patch`：支持 Add/Update/Delete/Move 多文件；部分模型才暴露 | `apply_patch(patch)`：unified-diff 支持新增（`/dev/null`）、更新、删除、重命名、纯插入 hunk；全量校验后原子提交并支持写后格式化；不支持二进制补丁 | `SAME`（核心） / `DIFF` | 新增/删除/重命名已补齐；仍只接受严格 UTF-8 文本 diff，不处理二进制 |
| 删除/移动文件 | 无独立删除/移动工具（通过 `patch` 的 Delete/Move） | `delete_file(path)`、`move_file(source, destination, overwrite=False)`：单文件；拒绝目录/符号链接；覆盖需显式 `overwrite`；补丁中的删除/重命名同样强制人工审批 | `DIFF`（额外工具 + `STRICTER`） | freestudio 提供独立细粒度工具，禁止递归删除、拒绝 symlink、默认不覆盖，并将补丁删除/重命名标记为不可逆 |
| Glob 搜索 | `glob`：pattern、相对 path、hidden 选项、默认 limit 100、30s 超时 | `glob_search(pattern, path="/", limit=100, hidden=False, timeout=30)`：Python glob，按 mtime 排序返回路径；根内过滤；支持数量上限、隐藏文件与超时 | `SAME`（核心） | 参数面已补齐；超时/上限会返回明确提示 |
| Grep 搜索 | `grep`：正则或字面量、path/include/caseSensitive/limit（默认 100 行）、30s、返回路径行号片段 | `grep_search(pattern, path="/", include=None, output_mode="files_with_matches"/"content"/"count", literal=False, case_sensitive=True, limit=100, timeout=30, hidden=False)`：优先 `rg --json`，否则 Python 遍历；单文件 10 MiB 上限 | `SAME`（核心） | 字面量、大小写、limit/超时/hidden 与三种输出模式已补齐 |
| Shell 执行 | `shell`：支持 `workdir`、`timeout`（默认前台 2 分钟）、`background=true`；后台完成通知；大输出截断并保存到管理文件 | `run_command(command, timeout=None, workdir=None)`、`run_background_command(...)`（默认 600s、最多 16 个）、`wait_background_command(...)`；`workdir` 限定在工作区内；输出超限截断并保存全文到 `tmp/tool-output/`；后台命令记录状态文件，runtime 重启后标记 `interrupted` 并在会话中提示，不自动恢复 | `SAME`（核心） / `STRICTER` | 已补齐工作区内 `workdir`、输出落盘与后台生命周期策略；工作目录仍严格限制在工作区（条款 66） |
| Todo 规划 | OpenCode 任务规划/Todo 能力（调研 P0 基线） | `write_todos`：PlanningState + 动态提示；同一模型轮次重复并行调用会报错 | `SAME`（核心） | 核心规划能力具备；状态与事件模型由 freestudio/freechain 自主实现 |
| 向用户提问 | `question`：一个或多个问题；header/prompt/choices/multiple；始终提供自由输入；不支持交互时取消；action=`question` | `ask_user_question`：多题；支持单选/多选/布尔/文本；选项最多 4 个（超出截断）；始终提供自定义输入；通过 interaction 协议持久化、中断与恢复 | `PARTIAL` / `DIFF` | 核心交互等价；freestudio 限制选项数 ≤4 并与自身审批/子智能体路由协议统一；父会话统一处理子会话提问 |
| Skill 加载 | `skill`：全局/项目/兼容目录、配置目录或 HTTP 技能源；最多 6 层发现；元数据含 `metadata.opencode/autoinvoke`、`disable-model-invocation`；正文加载时列出最多 10 个附带文件样例；权限 action=`skill` | `load_skill(name)`：仅 Agent 私有 `skills/` 目录（条款 68）；递归发现 `SKILL.md`（最多 4 层）；支持 `autoinvoke`、`disable-model-invocation` 元数据（含嵌套 `metadata.opencode.*`）；加载时列出最多 10 个附带文件样例；按 Agent 开关启用，每次调用重扫热更新；内置 `code-workspace-guide` 含示例参考文件 | `PARTIAL` / `STRICTER` | P1 元数据与附带文件样例已对齐；仍保持 Agent 私有、不设全局/HTTP 技能源（宪法条款 68 的刻意收紧） |
| Subagent 委派 | `subagent` 工具：子会话、全新上下文、后台运行并回报；配置化子代理；支持 `subagent_depth` 配置（默认 2）；仅 subagent 模式 Agent 可作为子代理 | `subagent` 工具：内置 `general`（全工具、不可再委派）、`explore`（只读工具白名单）、`agent.json#subagents` 自定义定义，并支持在 Agent 私有 `subagents/` 目录导入独立 `.md`/`.json` 配置文件；始终后台返回 `sessionID`；`<background-result kind="subagent">` 回报并可续聊；默认深度 2、每父会话并发上限 4；支持按子代理模型覆盖；子会话权限继承父会话，审批/提问路由到主会话 | `SAME`（核心） / `DIFF` | 后台 child session、隔离上下文、回报/续聊、独立子代理配置文件导入均已对齐；freestudio 增加并发上限、主会话审批路由，配置文件随 Agent 私有导出/导入 |
| Web 抓取 | `webfetch`：直接 HTTP(S) 获取；输出 markdown（默认）/text/html；timeout 最大 120s；不支持图片等二进制 | `web_fetch(url, format="markdown"|"text"|"html", timeout=None)`：直接 HTTP(S) 获取（标准库，无浏览器依赖）；HTML→Markdown/Text、`html` 原文、超时/最大字节/最大字符可配置 | `SAME`（核心） | 直接 HTTP、三种输出格式与超时上限已对齐；返回结构化 JSON 便于渲染与审计 |
| 联网搜索 | `websearch`：通过选定搜索集成执行；可配置 provider、凭证、限流或禁用 | `web_search(query, max_results=None)`：可配置 provider（DuckDuckGo、Brave、Tavily、SearXNG），API Key 加密落盘并脱敏，支持超时、结果数、每分钟限流与禁用开关；无网络时应用与其他工具仍可离线工作 | `PARTIAL` / `DIFF` | provider 抽象、凭据、限流、禁用已对齐 P1；内置 provider 集合少于 OpenCode 的插件式搜索集成，未配置网络时搜索返回可操作错误 |
| 浏览器自动化 | Desktop `browser` 命名空间：标签页/导航、快照/查找、点击/填写/选择、截图、文件上传/下载、控制台/网络、性能 trace、CPU/堆、Lighthouse 等；操作不逐个弹权限 | 15 个工具：`browser_open/snapshot/click/type/scroll/screenshot`、`browser_tabs`（list/new/select/close）、`browser_find`、`browser_wait_for`、`browser_evaluate`、`browser_console`、`browser_network`、`browser_upload`、`browser_download`、`browser_trace`（start/stop 保存 JSON）；Electron BrowserHost 多标签实现 + Chrome 扩展桥接同步支持；只读查找/等待/控制台/网络快照默认允许，其余按权限审批 | `PARTIAL` / `STRICTER` | P1 要求的标签页、查找/求值/等待、控制台/网络、上传下载与性能 trace 已补齐；仍缺 Lighthouse、CPU/Heap profiler、hover/drag/select 等完整 DevTools 工具，且写/求值类动作需要审批 |
| MCP 接入 | MCP 本地/远程 Server；默认通过 Code Mode server 命名空间，`codemode:false` 时直接列出工具；权限 action=`<server>_<tool>`；支持外部 MCP 配置 | 原生 `freechain` MCP 适配：`stdio` 与 HTTP/SSE；工具名 `<server>_<tool>` 直接暴露；Agent 私有 `mcp.json`；默认禁用示例配置；env/headers 凭据加密脱敏；连接失败隔离、状态/测试/启停 UI；未知 MCP 工具默认 `action=<server>_<tool>, resource=*, effect=ask` | `PARTIAL` / `DIFF` | 支持两种传输与安全/审计；无 Code Mode 命名空间、无 OAuth/资源订阅等高级 MCP 能力；默认禁用以满足条款 73/74 |
| 自定义工具/插件 | OpenCode 插件生态与配置；插件可扩展客户端/服务端能力 | Agent 私有 `tools/*.py` `@tool` 文件：默认沙箱执行、可显式晋升可信、语法/扫描门禁、30s 超时、输出 ≤200 KB、变更安全点生效；内置 `format_json` 示例工具；不提供 npm 插件市场/插件运行时 | `DIFF` / `DEFERRED`（插件生态） | freestudio 以声明式/Python 自定义 Tool 替代插件市场；插件生态按条款 4/72 不纳入 |
| Code Mode | `execute`：受限 JS 运行时组合/并行调用工具，无直接 fs/导入/定时器，仅提供 fetch；所有工具调用仍走权限 | 未实现 | `DEFERRED` | 宪法条款 72 明确原型阶段不对齐 Code Mode；MCP 工具直接列出 |
| 图片生成 | 实验性 `generate_image`（连接图片模型时出现） | 未实现 | `DEFERRED` | 与编码核心闭环无关，按条款 72 不纳入原型 |
| Session/Worktree 工具 | `opencode.session`（rename/move）、`opencode.worktree`（create/list/remove） | UI/API 支持会话改名、Agent 默认/外部工作区切换与重置；新增 `worktree_list`、`worktree_create`、`worktree_remove` 工具命名空间与 Worktree 管理弹窗；会话可迁移到受管 Git worktree 或迁回主工作区（运行中禁止，移除需显式确认且不可逆审批） | `SAME`（核心） / `DIFF` | Worktree 工具与会话迁移已补齐；工作树保存在 freestudio 数据目录并登记到 Agent 工作区表，不自动移动 Agent 级默认/外部工作区 |
| 附件/上下文引用 | 附件、`@` 文件引用（含行号）、外部目录/仓库引用 | Prompt 支持 PNG/JPEG/WebP/GIF 图片附件（最多 4 张、单张 ≤5 MB、需模型启用 vision）并持久化；无 `@` 文件引用/行号范围、外部目录/仓库引用；工作区切换由 UI 完成 | `PARTIAL` / `DEFERRED` | 图片输入可用；文本文件引用与外部目录引用留待后续（前端已放置“后续版本支持”占位） |

---

## 3. 智能体核心机制对照

| 机制 | OpenCode 2.6.7 | freestudio `code` 模板 | 状态 | 差异与依据 |
|---|---|---|---|---|
| 内置 Agent 与模板体系 | 内置 `build`/`plan`/`general`/`explore` + 隐藏 compaction/title/summary；Markdown/JSONC 自定义 Agent；`primary`/`subagent`/`all` 模式；`plan` 为只读规划 | 内置只读模板 `code`/`general`/`office`/`research`，带版本 `1.3.0`、可 fork 为自定义模板、一键恢复模板默认；Agent 存于 SQLite/私有目录；`code` 带内置 skill `code-workspace-guide` 与 `format_json` 工具，System Prompt 覆盖编码工作流、工具策略、审批/安全、Spec Kit SDD 与输出规范；不设 Plan/Build 模式开关（条款 30 统一 Agent，权限由工具权限页控制） | `DIFF` | 模板只读、版本化、fork/reset 符合条款 71；以 Sub Agent 定义替代独立 subagent Agent 文件；无 Plan 模式，改为统一权限预设与规则 |
| 工具权限/审批 | 有序 `action + resource + effect`，最后匹配生效；通配符、路径归一化、`~/` 展开；支持 `shell/edit/read/glob/grep/webfetch/websearch/subagent/skill/external_directory` 等；上层 `policies`（provider.use/tool.use/skill.use）系统/托管策略 | 同一 `action + resource + effect` 有序规则（后匹配胜出）；内置硬红线 guardrails 只可收紧；三个预设 `standard`（工作区内只读/可逆写入/可证明只读 shell 自动允许）、`strict`（除只读/敏感文件外人工审批）与 `free`（默认关闭，需在工具权限页风险提示+二次确认；取消全部审批弹窗但保留工具自身文件/工作区限制，全部调用以 `source=free_mode` 审计）；默认 `ask` fail-closed；不可逆操作在标准/严格模式强制人工审批且无“始终允许”；保存窄 resource allow 规则；Sub Agent 继承父预设/规则（含自由模式）且审批/提问统一路由根主会话；独立工具权限配置页；每次决策写入 `tool_permission.decision` 审计事件 | `SAME`（核心规则引擎） / `STRICTER` / `DIFF` | 规则模型对齐条款 103；无企业托管/system policies 层、无大模型审批、无静态 `risk_levels`、无按工具名整会话放行；`external_directory` 改为工作区边界分析；浏览器/Shell 越界与敏感文件在标准/严格模式默认 ask；自由模式为用户显式确认的受限例外。依据：`permissions.py` |
| `AGENTS.md` / 项目指令 | 加载全局 `~/.config/opencode/AGENTS.md` + 项目根/向上目录；无则回退 `CLAUDE.md`；`instructions` 配置可加文件/glob/`~/`/URL；工作区以下嵌套 `AGENTS.md` 按需发现；运行中修改下一次请求生效 | 全局 `config/AGENTS.md`（及 `~/.config/freestudio/AGENTS.md`）、工作区及上层目录链 `AGENTS.md`，缺失时回退同目录 `CLAUDE.md`；Agent `instructions` 配置支持文件/glob/`~/`/HTTP(S) URL；根据最近工具访问路径按需发现嵌套 `AGENTS.md`/`CLAUDE.md`；通过 `ProjectInstructionsMiddleware.dynamic_prompt` 每次模型调用重新读取实现热重载 | `SAME`（核心） | P1 指令加载项已对齐；全局路径使用 freestudio 配置目录（与 OpenCode 路径不同），嵌套发现基于工具访问路径而非全工作区预扫描 |
| 上下文预算与压缩 | 自动 compaction；可配置保留 token 与 buffer；分层上下文管理 | 可配置 `context_policy`：警告比例 0.70、压缩比例 0.85、保留最近 10 条消息、保留最近 3 条工具结果、输出预留比例/下限；先 `ClearToolUsesEdit` 清理旧工具输出，仍超阈值则 `SummarizationMiddleware` 生成滚动摘要并保留近期消息；优先使用 Provider `usage_metadata`，否则近似估算；支持 `/compact` 手动压缩（需确认）；UI 展示上下文成分环形占比 | `SAME`（核心） / `DIFF` | 分层清理 + 摘要 + 预算可配置满足条款 34；无 OpenCode 的精确 tokenizer/compaction 配置 schema；Token 估算为近似值（且按条款 56 不提供费用统计）。依据：`context.py` |
| Subagent 生命周期 | 子会话隔离上下文、后台运行、空闲/每轮回报；可配置嵌套深度；子代理配置独立 | 子会话写入独立 `sessions` 行（`parent_session_id` / `subagent_type` / `parent_tool_call_id` / `model_pk`）；后台线程执行，父会话空闲时投递 `<background-result>` 并自动续跑；并发限制与深度限制可配；父子取消级联并抑制回报；子会话提问/审批路由主会话；父会话工具时间轴展示 Sub Agent 卡片 | `SAME`（核心） / `DIFF`（扩展） | 语义与 OpenCode 后台 child session 对齐，额外提供并发上限、审批路由、子会话可见性/父子关系 API。依据：`subagents.py`、`runner.py` |
| Skills 机制 | 全局/项目/兼容目录/配置/HTTP；嵌套发现最多 6 层；frontmatter 元数据含 autoinvoke/disable；附带文件样例；可被权限拒绝 | Agent 私有 `skills/`（条款 68 禁止全局/跨 Agent 共享）；最多 4 层相对目录；简化 frontmatter（name/description）；按 Agent 启停；`load_skill` 渐进披露；Skill 目录可含脚本/参考文件但不自动列出样例；无 autoinvoke/disable 元数据 | `PARTIAL` / `STRICTER`（私有隔离） | 渐进披露核心具备；隔离更彻底；元数据与发现来源较 OpenCode 少。依据：`extensions.py`、`agents.py` |
| MCP 配置与安全 | MCP 本地/远程配置；工具经 Code Mode 命名空间或直接列出；权限按 `<server>_<tool>`；外部 MCP 默认可配置 | Agent 私有 `mcp.json`：stdio command/args/env、HTTP URL/headers、timeout ≤300s、description/enabled；默认禁用示例；凭据加密、UI 脱敏；连接测试/状态/启停；连接或调用失败隔离为通知/事件并跳过该 Server；MCP 工具默认 fail-closed `ask` | `PARTIAL` / `STRICTER` | 功能覆盖条款 73/74 且默认禁用；无 Code Mode 命名空间、无 OAuth/资源订阅/服务端通知订阅等高级协议特性；内置 MCP SDK 为 freechain 自研零 SDK 客户端 |
| 自定义 Tool / 插件 | OpenCode 插件系统（客户端/服务端扩展），MCP、Skills、配置化 Agent、工具；不要求插件市场兼容 | Agent 私有 `tools/*.py` 声明式 Python `@tool`；默认沙箱（子进程最小环境、写根临时目录、import/路径门禁），必须在 UI/配置中显式晋升为“可信”；扫描/语法门禁阻止启动；执行超时 30s、输出 200KB；热加载安全点生效；不提供 npm 插件运行时/市场 | `DIFF` / `DEFERRED`（插件生态） | 用声明式自定义 Tool 替代插件生态；符合条款 40 沙箱/可信双态；无第三方插件市场 |
| 模型与 Provider | 多 Provider（OpenAI-compatible、Anthropic、Gemini 等原生 SDK/API）；模型 variant、headers、limits、结构化输出等 | 首发仅 OpenAI-compatible（条款 51）；GUI 配置 Base URL、API Key（加密）、模型列表、context_length、max_output、能力（tool/stream/vision/reasoning）、思考强度列表/默认档、temperature/top_p/top_k/min_p/presence/frequency/repetition penalty/seed/stop 等高级采样（默认折叠）、连接测试；支持 fallback 链、Agent/模板/Sub Agent/会话级模型覆盖；本地/远程标识与远程发送确认、`local_only`；无 Token 费用统计（条款 56） | `PARTIAL` / `DIFF` | 只支持 OpenAI-compatible 是条款 51 的明确约束；无 Anthropic/Gemini 原生协议、无 Token 费用统计；本地隐私确认与 fallback 链为额外能力 |
| 会话运行模型 | 客户端/服务端分离，多会话与项目，TUI/Web/Desktop/SDK 客户端；独立会话历史 | Python runtime HTTP REST + SSE 版本化协议 + SQLite（WAL）；按会话严格串行 Run，不同会话并行受全局并发上限约束（默认 4，可配 `FREESTUDIO_MAX_CONCURRENT_RUNS`）；run 事件持久化与 SSE 断线重放；运行中 steer/queue、取消立即生效并保留 checkpoint；重启后从 checkpoint 恢复 | `SAME`（核心） / `DIFF` | 同样服务端会话持久化/多客户端；freestudio 明确会话串行、队列持久化、checkpoint 恢复与事件回放，UI 支持队列/插队选择；无 TUI/SDK 对等面（CLI/移动端/VSCode 为独立任务） |
| 运行中 steer / queue / 取消 | Enter=steer，Ctrl+X Enter=queue；取消/中断当前运行；保留 checkpoint | API `delivery=steer\|queue`；UI 下拉“排队等待 / 插队到下一步”；steer 在下一个模型调用前由 `SessionInboxMiddleware` 注入；queue 在当前 Run 完成后由后台 worker 取出并开启新 Run；待审批可取消；取消在模型/工具边界生效并写 `run.cancelled`、保存 checkpoint | `SAME`（核心） / `DIFF`（入口） | 语义对齐；freestudio 通过 UI/API 控制而非 OpenCode TUI 快捷键；队列状态持久化到 SQLite |
| Undo/Redo/编辑重发与文件快照 | `/undo` `/redo` 基于会话 rollback + 文件系统快照；每模型步骤前后 best-effort 拍照，内部独立 Git 对象库；只覆盖 Git 工作区、忽略文件、未跟踪 >2 MiB 不覆盖；外部副作用不覆盖 | 两套能力并存：① 用户消息级“编辑并重发/撤销到这里”（`stage/clear/commit`，Git 快照，符合条款 39）；② 独立 `/undo` `/redo` 命令与按钮，基于 `StepSnapshotMiddleware` 在每次模型调用前拍摄按步骤快照（内部内容寻址 blob 存储，可恢复非 Git 工作区，跳过 >2 MiB/缓存目录，新步骤清空 redo 分支），并在时间轴产生 `snapshot.*` 事件 | `SAME`（核心） / `DIFF` | P1 的按模型步骤快照、独立 `/undo` `/redo`、redo 栈与非 Git 后端已对齐；编辑重发的 Git-only 文件恢复仍按宪法条款 39 保留，两套栈互不覆盖 |
| 输入语法与快捷模式 | `@` 文件引用（含行号范围）、`!` Shell 模式、`/` 命令与命令面板、`/btw` 侧问（不写入历史） | `/` 命令：`/new`、`/stop`、`/compact`、`/model`、`/undo`、`/redo`、`/btw`、`/help`，并从工作区 `.freestudio/commands/*.md` 加载自定义命令（如 Spec Kit 官方 `generic` 集成生成的 `/speckit.specify`、`/speckit.plan` 等；`$ARGUMENTS` 由 runtime 展开后作为普通用户消息提交）；`@` 引用支持工作区文件自动补全与 `#L10-L20` / `:10-20` 行范围（后端展开为只读 `<file-reference>`，敏感文件不自动读取）；`!` 直接在工作区执行 Shell 并把结果写入时间轴；`/btw` 侧问不写入消息/事件历史；`Ctrl/Cmd+K` 命令面板与 `+` 菜单入口 | `SAME`（核心） / `PARTIAL` | P1 输入体验项已对齐；`@` 暂不引用外部目录/仓库，命令面板动作集为 freestudio 自有命令的子集；Spec Kit 命令 frontmatter `handoffs` 暂由提示词/用户后续命令承接，不自动执行 UI 交接 |
| 时间轴与工具结果展示 | OpenCode 2.6 时间轴详细度（条款 35 参考基线） | 五档预设：`仅文本 / 安静 / 紧凑 / 详情 / 一切`；分类覆盖 shell/edit/thinking/subagents/notices/tools；工具结果版本化渲染契约（terminal/file/diff/search/browser/subagent/interaction/generic），未知类型/版本降级 JSON；推理过程独立折叠不混入正式回答 | `SAME`（核心） / `DIFF`（UI 自主实现） | 按条款 35/94 对齐时间轴分档与渲染兜底；具体预设/UI 为自有实现 |

---

## 4. P1 对齐记录与 P2 边界

### 本预览版已对齐的 P1 能力（已验证）

1. 文件工具增强：`read_file` 默认 2000 行 / 50 KiB、图片/PDF（模型 vision）、`glob_search`/`grep_search` 的 limit/timeout/hidden/caseSensitive/literal、`apply_patch` 新增/删除/重命名/纯插入。
2. 写后格式化：Agent 配置 `formatter.command`，`write_file`/`edit_file`/`apply_patch` 成功后执行并反馈。
3. Shell 增强：工作区内 `workdir`、大输出截断并落盘全文、后台命令状态文件与重启中断提示（不自动恢复）。
4. 联网能力：`web_fetch` 直接 HTTP + `markdown/text/html`；`web_search` 多 Provider、API Key 加密、限流、禁用与离线可用。
5. 指令加载：全局/工作区/上层 `AGENTS.md`、`CLAUDE.md` fallback、嵌套按需发现、`instructions` 文件/glob/`~/`/URL 与每次模型调用前热更新。
6. 输入体验：`@` 文件引用与行号范围、`!` Shell 快捷命令、`/btw` 侧问、`Ctrl/Cmd+K` 命令面板。
7. 撤销/快照：每模型步骤快照、独立 `/undo` `/redo`、redo 栈与非 Git 工作区内部 blob 快照后端。
8. 浏览器工具：多标签、find/wait/evaluate、控制台/网络、上传/下载与性能 trace（Electron BrowserHost 与扩展桥接）。
9. Skills：`autoinvoke`/`disable-model-invocation` 元数据、附带文件样例展示，保持 Agent 私有隔离。
10. Subagent/Worktree：独立 `.md`/`.json` 子智能体配置导入、`worktree_*` 工具命名空间、Worktree 弹窗与会话迁移。
11. Spec Kit SDD 适配：官方 `generic` 集成安装到 `.freestudio/commands/`；runtime 按会话工作区扫描 `.freestudio/commands/*.md` 并展开 `$ARGUMENTS`；前端 `/` 菜单、`/help`、命令面板展示工作区命令；四种内置模板 System Prompt 升级至 `1.3.0` 并明确 SDD 与安全边界；仓库自身初始化 `.specify/` 与官方 `speckit.*` 命令。

### P2：原型阶段明确不做/以后再看

- Code Mode（`execute` JS 沙箱组合工具）；
- 插件运行时与公开插件市场（仅保留 Agent 私有自定义 `@tool` 与 MCP/Skills）；
- `generate_image`、视频生成等多模态生成；
- 企业托管 `policies`/MDM/Cloud Console；
- MCP OAuth/资源订阅/服务端通知等高级协议能力（按实际需求经人类批准后扩展）；
- 移动端/VSCode 专用差异能力（二者是 Web/GUI 能力子集，另行任务维护）。

---

## 5. 关键实现与测试索引

- 模板与工具装配：`runtime/src/freestudio_runtime/agents.py`、`runtime/src/freestudio_runtime/runner.py`
- 工作区斜杠命令 / Spec Kit 适配：`runtime/src/freestudio_runtime/commands.py`、`apps/web/src/composerCommands.ts`、`.freestudio/commands/`、`.specify/`
- 文件工具增强与写后格式化：`runtime/src/freestudio_runtime/file_tools.py`
- 指令加载（全局/嵌套/CLAUDE/URL 热更新）：`runtime/src/freestudio_runtime/instructions.py`
- 直接 HTTP 抓取与搜索 Provider：`runtime/src/freestudio_runtime/web_tools.py`
- 步骤快照与 /undo /redo：`runtime/src/freestudio_runtime/step_snapshots.py`
- Worktree 工具与会话迁移：`runtime/src/freestudio_runtime/worktrees.py`
- Shell：`runtime/src/freestudio_runtime/shell.py`
- 权限与硬红线：`runtime/src/freestudio_runtime/permissions.py`
- 上下文压缩与流式代理：`runtime/src/freestudio_runtime/context.py`
- 子智能体：`runtime/src/freestudio_runtime/subagents.py`
- Skills / MCP / 自定义 Tool：`runtime/src/freestudio_runtime/extensions.py`
- 浏览器与网页工具：`runtime/src/freestudio_runtime/browser.py`、`runtime/src/freestudio_runtime/web_tools.py`、`runtime/src/freestudio_runtime/electron_host.py`、`apps/desktop/src/browser_host.ts`、`apps/desktop/extension/background.js`
- 前端 P1 交互：`apps/web/src/App.tsx`、`apps/web/src/CommandPalette.tsx`、`apps/web/src/WebSettingsPage.tsx`、`apps/web/src/WorktreeModal.tsx`、`apps/web/src/ExtensionsPage.tsx`、`apps/web/src/EditAgentModal.tsx`
- 提问交互：`runtime/src/freestudio_runtime/questions.py`
- 取消：`runtime/src/freestudio_runtime/cancellation.py`
- 撤销/快照：`runtime/src/freestudio_runtime/workspace_snapshots.py`、`runtime/src/freestudio_runtime/runner.py`
- 代表性测试：`runtime/tests/test_agent_runner.py`、`test_browser_extensions.py`、`test_interactions.py`、`test_permissions.py`、`test_section_c.py`、`test_second_batch.py`、`test_subagents.py`、`test_tool_extensions.py`、`test_workspace_commands.py`、`test_workspace_vision.py`

> **维护规则**：每次调整 `code` 模板的内置工具、权限、上下文、Skills/MCP/Subagent 或运行交互能力时，必须同步更新本文件对应行及状态；涉及与 OpenCode 行为差异的变更需在 PR/提交说明中注明依据条款。
