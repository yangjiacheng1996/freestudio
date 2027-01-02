# freestudio 待办事项面板（To-Do Panel）

> 生成日期：2026-12-28
> 基线：`release/v0.1`（v0.1.0 核心闭环已可用）
> 用途：逐条对照 `AGENTS.md`（含补充条款 101–103），列出尚未实现或仅部分实现的功能，供人类安排实施顺序。
> 状态：`未开始` / `部分实现` / `待验收` / `已完成`
> 优先级：**待人类填写**（本文件不预设最终优先级）

## 当前已完成基线（不在下方待办中）

- Web + Electron GUI、Provider/模型管理、加密凭据、Provider 配置与连接测试
- 内置模板 `code` / `general` / `office` / `research`、Agent/会话/工作区管理
- freechain `0.1.4` Agent Loop：文件读写/编辑/补丁、搜索、Shell、Todo、AskUserQuestion、Sub Agent 蜂巢模式
- 工具权限 `action + resource + effect` 规则引擎、标准/严格预设、硬红线、窄规则持久化、审计事件、子智能体权限继承与主会话交互路由（条款 103）
- 上下文预算/压缩、流式输出/推理展示、取消与 checkpoint 恢复、对话级编辑重发
- 浏览器工具与 Electron BrowserBridge、剪贴板、目录选择、Windows 自包含运行时打包
- 三平台 CI（lint / typecheck / test / build / pytest）

---

## A. 记忆、知识库与笔记（已取消）

### MEM-01 记忆基础设施（FTS5 + sqlite-vec + Store 抽象）
- 条款：61、62
- 状态：已取消
- 说明：SQLite FTS5 关键字检索、`sqlite-vec` 向量存储抽象接口、EmbeddingProvider 接口、schemaVersion 迁移与索引重建能力。
- 验收：存储抽象接口可替换；索引可从源文档重建；迁移失败可回滚。

### MEM-02 知识库与文档摄取
- 条款：58、59、62
- 状态：已取消
- 说明：全局/Agent 私有知识库、MD/TXT/PDF/DOCX/HTML 上传与解析、分块参数配置、嵌入模型复用 Provider 配置、文档更新重索引与删除清理。
- 依赖：MEM-01、Provider 嵌入模型配置。

### MEM-03 知识库检索工具与引用展示
- 条款：60、64、65
- 状态：已取消
- 说明：内置工具 `kb_keyword_search` / `kb_semantic_search`，检索结果带来源引用注入上下文，界面展示引用来源。
- 依赖：MEM-01、MEM-02。

### MEM-04 知识库管理、作用域与隐私权利
- 条款：61、64
- 状态：已取消
- 说明：知识库挂载与作用域管理、文档/索引查看编辑删除、整库删除、导出（不含凭据）、远程嵌入数据外发提示。

### NOTE-01 笔记基础功能
- 条款：80
- 状态：已取消
- 说明：Markdown 编辑与预览、目录/标签、全文搜索、基础附件；当前仅有空的 `notes/` 目录。

### NOTE-02 笔记工具与单向导入知识库
- 条款：63、65、80
- 状态：已取消
- 说明：`notes_search` / `notes_read` 工具；显式“一键导入知识库”生成快照文档副本并记录来源笔记 ID，支持手动重新同步。
- 依赖：NOTE-01、MEM-02。

---

## B. 工具扩展：Skills、MCP、自定义工具、模板 (Done)

### SKILL-01 Agent Skills 格式与加载
- 条款：67、68、75
- 状态：已完成
- 说明：每个 Agent 独占 `skills/` 目录，支持 `SKILL.md` 扫描、frontmatter 校验、`SkillsMiddleware` / `load_skill` 工具与技能正文按需加载；该目录本身就是此 Agent 的完整技能集合（freestudio 为多 Agent 架构，不再在单个 Agent 内引入单 Agent 产品式的“技能包”概念，切换一组技能通过切换或创建 Agent 完成）；`GET/PUT /agents/{id}/skills` 与新增/删除技能 API/UI 支持按单个技能启用/禁用，禁用只改配置不删除文件；变更在下一次运行构图安全点生效，不跨 Agent 共享。

### MCP-01 MCP 客户端与传输接入
- 条款：73
- 状态：已完成
- 说明：每个 Agent 通过私有 `mcp.json`（`{"mcpServers": {...}}`，兼容 Cline 风格字段）管理 MCP Server，复用 freechain `MCPToolAdapter` / `McpClient` / `StdioTransport` / `HttpMcpTransport`，支持 stdio 与 HTTP/SSE、参数/环境变量/请求头（加密落盘并脱敏显示）、超时与禁用状态；内置默认禁用 `example` 示例配置；网页提供 mcp.json 原始 JSON 编辑器、保存校验、每个 Server 的连接状态（connected/disabled/error、工具列表、耗时/错误）与可视化启停开关，`GET /agents/{id}/mcp` / `PUT`、`GET /agents/{id}/mcp/status`、`PATCH /agents/{id}/mcp/{server}` 与 `POST .../test`。

### MCP-02 MCP 权限、展示与失败隔离
- 条款：74
- 状态：已完成
- 说明：外部 MCP 默认禁用且需用户显式开启开关；工具名使用 `<server>_<tool>` 前缀，默认 fail-closed 产生 `action=<server>_<tool>`、`resource=*`、`effect=ask` 审批（可由用户显式窄规则放行）；工具卡片与结果契约展示 `MCP · <server>` 来源、参数与通用结果兜底；连接/调用失败记录通知与 `tool.extension_error` 事件并跳过故障 Server，状态面板显示连接失败原因，其他工具与下一轮运行继续可用/自动重试。

### TOOL-01 自定义工具定义、沙箱与可信晋升
- 条款：40、69
- 状态：已完成
- 说明：Agent 目录固定包含 `tools/`，扫描所有 `*.py` 并使用 `@tool` 装饰器（支持 `from freechain.tools import tool` 或目录默认注入）发现 Python 工具函数；启动前通过独立子进程检查语法、导入与工具名（重复/内置冲突）异常，任何异常都会阻止 Agent 启动，网页弹框提示并在用户确认后跳转到“工具扩展 → 自定义工具”显示错误文件；网页支持查看/编辑/新增/删除工具文件与可信晋升；工具默认在独立子进程沙箱中执行（隔离模式、临时目录、最小环境、审计钩子阻断网络/子进程/外部写入、超时），可信后允许访问工作区但仍走权限引擎默认 `ask`。

### TPL-01 模板四要素补齐、fork 与升级流程
- 条款：70、71、72
- 状态：已完成
- 说明：四种内置模板升级至 v1.2.0，补齐模型配置、系统提示词、`@tool` 工具文件（`format_json.py` / `text_stats.py`，Agent 创建时物化到私有 `tools/` 目录）与内置 Skill 定义；内置模板只读，支持 `POST /templates/{id}/fork` 创建自定义模板、PATCH/DELETE 自定义模板；新增 Agent clone（复制技能、tools/、mcp.json、默认工作区）与 `POST /agents/{id}/reset-template` 恢复最新模板默认配置并提示模板升级可用性。记忆系统能力随 Section A 后续接入。

---

## C. 模型、权限之外的核心交互能力 (Done)

### MOD-01 模型 fallback 链与会话内临时切换
- 条款：54
- 状态：已完成
- 说明：fallback 模型链（主模型失败/限流自动切换并记录 `model.fallback` 事件）、会话内临时切换模型（`GET/PATCH /api/v1/sessions/{id}/model` + 会话头部选择器）、启用 `/model` 命令与界面。

### MOD-02 模型能力声明与显式降级
- 条款：53
- 状态：已完成
- 说明：`tool_calling` / `streaming` 等能力缺失时明确提示并降级为纯文本或非流式；写入 `model.capability_degraded` 事件与唯一 notice 消息，系统提示同步声明降级。

### MOD-03 本地/远程隐私提示与确认
- 条款：57
- 状态：已完成
- 说明：会话界面持续显示当前模型来源（本地/远程徽标 + 供应商）；首次为某 Agent/供应商启用远程 Provider 时弹窗确认并按 Agent 记住；支持 Agent 级“仅允许本地模型”，fallback 远程模型同样受隐私约束。

### PROV-01 Provider 高级配置 GUI
- 条款：52
- 状态：已完成
- 说明：模型管理供应商表单高级配置区暴露自定义请求头 `headers` 与额外请求参数 `extra_params`，含 JSON 对象解析与值类型校验。

### PROMPT-01 System Prompt 变量与版本历史
- 条款：33
- 状态：已完成
- 说明：支持 `{{agent_name}}`、`{{workspace_path}}`、`{{workspace_name}}`、`{{session_title}}`、`{{model_id}}`、`{{current_date}}`、`{{current_time}}` 变量渲染；按 Agent 保存系统提示词版本历史（上限 20）并可一键恢复，界面提供变量提示与历史恢复。

### CONC-01 主会话追加消息与并发控制
- 条款：32
- 状态：已完成
- 说明：主会话运行中支持 `queue`（排队后自动开启下一 Run）与 `steer`（下个模型调用前注入并记录 `message.injected`），同会话串行；跨会话/子会话运行受全局并发信号量限制（默认 4，可通过 `FREESTUDIO_MAX_CONCURRENT_RUNS` 配置）。

### REVERT-01 Git 工作区文件快照回滚
- 条款：39
- 状态：已完成
- 说明：Git 工作区在每次用户提示词运行前捕获 Git 快照（SQLite schemaVersion 5 `workspace_snapshots`），暂存撤销提交或编辑重发时恢复工作区文件并记录 `file_snapshot_restored`；非 Git 工作区仅执行对话回滚。

### TL-01 时间轴五档显示预设
- 条款：35
- 状态：已完成
- 说明：`text-only` / `quiet` / `compact` / `detailed` / `everything` 五档预设持久化到本地设置；覆盖 shell/edit/thinking/subagents/notices/tools 分类的显示、隐藏与默认展开/折叠状态。

### ENV-01 工具结果渲染契约完善
- 条款：35、94
- 状态：已完成
- 说明：工具结果写入 `{type: terminal|file|diff|search|browser|subagent|interaction|generic, version: 1, payload, raw}` 渲染契约；前端按注册类型渲染，未知类型/未来版本/旧结果统一降级为通用 JSON 文本，并补充契约测试。

---

## D. 数据生命周期、存储与安全

### AGENT-IO-01 Agent 导入导出
- 条款：43
- 状态：已完成
- 说明：始终导出完整迁移包，必须包含 `default_workspace` 和 `data/agent.sqlite3`，不再提供定义包选项；manifest 与 schemaVersion 校验、防路径穿越/大小写安全解压、凭据剔除、按 `agent_id` 导出便携 SQLite、导入时单事务合并及 ID 重分配；Agent 有运行中或等待审批的会话时禁止导出并提示等待空闲；导入先调用 `/agents/import/check` 校验 ZIP，同名时拒绝并提示先将本地 Agent 改名，可跳转到本地 Agent 编辑页重命名。导入导出入口统一在智能体菜单，编辑 Agent 页只负责编辑。详见 `runtime/src/freestudio_runtime/agent_io.py` 与 `runtime/tests/test_agent_io.py`。

### STOR-01 存储目录迁移与切换
- 条款：41
- 状态：已验收
- 说明：已实现迁移 API/UI、左侧独立“存储与安全”导航入口、可视化选择空目录（支持隐藏目录和非空重新选择）、目标路径可写与空间检查、禁止与当前目录重叠、运行中任务检查与存储锁、跨文件系统复制校验回滚、原子更新 `~/.freestudio.toml`；标准启动方式自动重启 runtime 并由 Web 自动 reconnect，界面显示迁移/重启/完成状态。详见 `runtime/src/freestudio_runtime/storage_migration.py`、`runtime/src/freestudio_runtime/__main__.py`、`runtime/tests/test_storage_migration.py` 和 `harness/reports/storage_migration.md`；人类已确认实际迁移及自动重启验收通过。

### STOR-02 根清单、升级备份与损坏恢复
- 条款：42、47
- 状态：已验收
- 说明：存储根目录 `manifest.json` 与数据库 schemaVersion 一致；启动时版本检查、升级前 SQLite 备份、单事务顺序迁移和失败回滚；高版本拒绝写入；损坏检测及最新备份恢复指引。详见 `runtime/src/freestudio_runtime/storage_lifecycle.py`、`runtime/tests/test_storage_lifecycle.py` 和 `harness/reports/storage_lifecycle.md`；人类已确认根清单、升级备份/回滚和损坏恢复验收通过。

### CLEAN-01 缓存/临时文件清理策略
- 条款：50
- 状态：已验收
- 说明：`config/cleanup.json` 可配置缓存/临时文件/日志保留策略，启动和周期清理、保护活动文件和软链接安全、错误可观测；手动清理需显式确认；新日志脱敏和历史日志审计不泄露凭据。详见 `runtime/src/freestudio_runtime/cleanup.py`、`log_security.py`、`runtime/tests/test_cleanup.py` 和 `harness/reports/cleanup.md`；人类已确认缓存/临时文件/日志清理策略验收通过。

### CRED-01 凭据安全存储与 `freestudio auth`
- 条款：49、17
- 状态：已验收
- 说明：OS keychain 随机密钥优先（Linux/macOS/Windows），本地 Fernet 回退并明确警告；旧密文兼容及 OS 读取重加密；Provider api_key/敏感请求头加密和界面掩码；`freestudio auth add/list/remove/status`、JSON/human 输出、稳定退出码及凭据审计 API/页面。详见 `runtime/src/freestudio_runtime/credentials.py`、`os_credentials.py`、`credential_audit.py` 和 `harness/reports/credentials.md`；人类已确认 OS 安全存储优先、Fernet 回退及 `freestudio auth` 验收通过。

---

## E. 定时任务与同步备份

### SCH-01 定时任务数据模型与 API/UI
- 条款：76、78、79
- 状态：已验收
- 说明：schemaVersion 7 与主 Agent/主会话 DB trigger；严格五段 cron、时区和下次触发预览；定时任务必须指定 Agent ID + 会话 ID + prompt，CRUD/API、删除确认及 main Agent/main 会话专用可视化编辑器；新建/已有任务区分离，已有任务只读且仅支持删除和关闭/启用。详见 `runtime/src/freestudio_runtime/cron.py`、`scheduler.py`、`apps/web/src/SchedulesPanel.tsx` 和 `harness/reports/scheduler.md`。

### SCH-02 调度器、错过处理与失败策略
- 状态：已验收
- 范围：Web／代码
- 说明：schemaVersion 8、runtime 常驻调度、`missed` 标记与补跑/跳过 API、重叠跳过/排队、有限次重试、连续失败暂停；已修复 Web 调度事件展示、状态定期刷新和模型错误重试映射。运行中禁止修改四元组或删除任务。Electron 系统通知已在 DESK-01 实现，待桌面端人类验收。

### SYNC-01 S3/WebDAV Agent 远端备份
- 状态：已验收
- 说明：S3 兼容存储/WebDAV、加密凭据、单 Bucket + 前缀目录、Agent 级备份频率、运行中 Agent 任务互斥、排除 `logs/cache/tmp` 和 `sync.json`；已取消远端 config 备份模块。详见 `runtime/src/freestudio_runtime/sync.py` 和 `harness/reports/sync.md`。

### SYNC-02 笔记增量同步与冲突
- 状态：已取消
- 说明：人类决定不开发；该功能与“不做笔记/RAG”的宪法边界冲突。

### SYNC-03 恢复、版本保留与传输安全
- 状态：部分实现
- 说明：核心恢复流程已验收；已增加显式确认的远端删除和备份/恢复/删除后端互斥锁。跨设备远程租约/冲突处理、可选端到端加密和断点续传按人类决定留至后续 SYNC-03 里程碑继续开发；旧版本不自动清理。详见 `runtime/src/freestudio_runtime/restore.py` 和 `harness/reports/sync.md`。

---

## F. 多端形态与桌面发布

### CLI-01 官方 CLI 客户端
- 条款：17
- 状态：未开始
- 说明：交互式/非交互式 `run`、`--server` 连接或自动发现启动共享 runtime、JSON/人类可读输出、稳定退出码、服务管理命令。

### MOBILE-01 移动端 PWA / 响应式瘦客户端
- 条款：16、89、92
- 状态：未开始
- 说明：竖屏优先响应式 PWA、连接桌面/服务器 runtime、一次性二维码配对与短时令牌、离线缓存与笔记编辑队列；不内置完整 Python runtime。

### VSC-01 VSCode 插件
- 条款：16、89、91
- 状态：未开始
- 说明：WebView 复用共享 UI 组件、聊天/Agent 面板、当前文件/选区/工作区上下文引用、diff 查看应用；不承载完整配置/笔记/记忆管理。

### DESK-01 Electron 桌面能力补齐
- 条款：90
- 状态：部分实现（浏览器窗口/目录选择/剪贴板/外链已有）
- 说明：窗口状态保存、打开工作区目录 IPC 和基于全局事件流的系统通知监听器已实现；托盘/开机自启/全局快捷键（默认关闭）和自动更新签名校验仍待后续开发。详见 `harness/reports/desktop.md`。

### PKG-01 macOS / Linux 自包含运行时与打包
- 条款：6、19、90
- 状态：部分实现（Windows/Linux/macOS 脚本与 CI 配置已补齐，待三平台构建验证）
- 说明：macOS/Linux 自包含 Python 运行时准备、electron-builder 对应平台安装包、CI 三平台构建验证与发布产物；macOS DMG/ZIP 配置和 package-macos job 已补齐，详见 `harness/reports/packaging.md`。

---

## G. 界面、国际化与文档

### UI-I18N-01 中英文国际化与主题
- 条款：7、93
- 状态：未开始（界面硬编码简体中文，主题仅跟随系统）
- 说明：简体中文 + 英文双语与切换、i18n 结构预留、手动浅色/深色/跟随系统主题、无障碍（键盘导航/焦点可见/对比度/语义标签）完善。

### DOC-01 README 16 语言与中英文用户文档
- 条款：7、88、99
- 状态：未开始（当前 README 仅 2 行）
- 说明：16 种语言 README（非中文 README 链接英文文档，中文 README 链接中文文档）、简体中文/英文用户文档、自有设计规范维护。

---

## H. 工程质量与契约

### ENG-01 工具调用幂等与重复执行保护
- 条款：24
- 状态：部分实现（有 checkpoint 恢复）
- 说明：工具调用幂等键与副作用去重验证，保证至少一次执行语义下的安全恢复。

### ENG-02 重试/退避/调用上限与错误模型完善
- 条款：25、38
- 状态：部分实现
- 说明：模型超时/限流有限次指数退避、工具失败重试、调用上限、不可恢复错误显式终止；统一错误码与前端一致展示/日志脱敏。

### ENG-03 freegraph/freechain 鸭子类型协议与契约测试
- 条款：27
- 状态：未开始
- 说明：定义 State/Node/Checkpoint/Tool/Message/Model/Embedding 等鸭子类型最小协议，并补充替换实现兼容的契约测试。

### ENG-04 Playwright 端到端测试
- 条款：9、18、98
- 状态：进行中（本地 4 项 E2E 已通过，待三平台 CI 验证）
- 说明：已覆盖 v0.1.0 核心编码闭环、权限审批、会话恢复和子智能体委派，并纳入三平台 CI。`@playwright/test@1.66.1` 的 Apache-2.0 许可证、必要性和人类批准记录见 `harness/reports/dependencies.md`，用例说明见 `harness/reports/engineering_quality.md`。

### ENG-05 依赖与许可证台账
- 条款：28、100
- 状态：部分实现
- 说明：新增依赖必要性/许可证/安全/维护活跃度记录与审批台账，确保无许可证不兼容或来源不明依赖。

---

## 人类排期记录（待填写）

> 人类可在此记录最终选择的实施顺序；建议先按模块分组选择，避免跨模块同时推进造成协议分叉。

| 顺序 | 待办编号 | 决策/备注 | 负责人/分支 | 状态 |
|---|---|---|---|---|
| 1 | DESK-01 | Electron能力补齐，含定时任务系统通知 | PM / feat/integration/web-gui-navigation | 进行中 |
| 2 | PKG-01 + ENG-04 | macOS/Linux打包、Playwright与三平台CI | PM / feat/desktop/pkg-01 | 进行中 |
| 3 | UI-I18N-01 | 中英文、主题与无障碍 | PM / feat/frontend/i18n-theme | 待开发 |
| 4 | DOC-01 | 16语言README与中英文用户文档 | PM / docs/readme-i18n | 待开发 |
| 5 | CLI-01 → MOBILE-01 → VSC-01 | 多端瘦客户端 | PM / 后续模块分支 | 待开发 |

## 实施顺序候选分组（仅为参考，不预设优先级）

- **知识库与笔记组**：MEM-01 → MEM-02 → MEM-03 → MEM-04 → NOTE-01 → NOTE-02 → NOTE-03/SYNC-02
- **工具扩展组**：SKILL-01 → MCP-01 → MCP-02 → TOOL-01 → TPL-01
- **模型与交互组**：MOD-01 → MOD-02 → MOD-03 → PROV-01 → PROMPT-01 → CONC-01 → REVERT-01 → TL-01 → ENV-01
- **数据生命周期组**：AGENT-IO-01 → STOR-01 → STOR-02 → CLEAN-01 → CRED-01
- **自动化组**：SCH-01 → SCH-02 → SYNC-01 → SYNC-02 → SYNC-03
- **多端与发布组**：DESK-01 → PKG-01 → CLI-01 → MOBILE-01 → VSC-01
- **体验与工程组**：UI-I18N-01 → DOC-01 → ENG-01 → ENG-02 → ENG-03 → ENG-04 → ENG-05
