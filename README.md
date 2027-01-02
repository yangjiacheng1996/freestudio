# freestudio

![freestudio · 飞球 标志](docs/assets/logo.svg)

> **freestudio（飞球）· 轻量级 React 编程智能体** —— 把本地大模型、编码工具、权限审批与可视化桌面工作台，装进一个轻量、可审计、可离线运行的应用。

![freestudio badges](docs/assets/badges.svg)

**简体中文** · [繁體中文](README.zh-TW.md) · [English](README.en.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md) · [Polski](README.pl.md) · [Nederlands](README.nl.md) · [Svenska](README.sv.md) · [Türkçe](README.tr.md) · [العربية](README.ar.md) · [فارسی](README.fa.md)

> **状态**：当前预览版本为 `0.3.0`（不是 v1.0）；Web 端与 Electron 桌面端已跑通核心编码闭环，完成对 OpenCode 2.6.7 `code` 模板 P1 能力的对齐，并支持基于官方 Spec Kit 命令的 SDD 工作流与 `1.3.0` 内置模板 System Prompt。

> **独立实现声明**：freestudio 是独立开源项目，与 OpenCode、Cherry Studio、LangChain / LangGraph 等没有从属、授权或合作关系。OpenCode 2.6.7 仅作为 `code` 模板的能力参考基线；Cherry Studio 仅作为 UI 交互与信息架构的参考对象；freestudio 的代码、界面、图标和文档均为自有实现。能力差异以仓库根目录 [`COMPAT.md`](COMPAT.md) 为准。

| 公开承诺 | 含义 |
|---|---|
| **本地优先** | 核心运行时只监听 `127.0.0.1`；会话、配置、凭据与 Agent 数据保存在本地 `~/.freestudio/`，不依赖外部数据库、向量库或云端控制面 |
| **轻量专注** | 只做 React 编程智能体；**不提供 RAG 知识库、向量检索、Embedding/Reranker 接入和笔记功能**；仅需 CPU 即可运行 |
| **安全可控** | 工具调用按 `action + resource + effect` 判定；默认失败关闭（fail-closed）；不可逆操作必须由人类在主会话审批；凭据加密存储、日志脱敏 |
| **开源自主** | MIT 协议；基于自有开源生态 freegraph / freechain（独立实现，非 LangChain 产品）构建 |

## 为什么选择 freestudio

- **真正在本地完成编码任务**：默认 `code` 模板覆盖文件读写/编辑、目录与正则/关键字符搜索、多文件补丁、前后台 Shell、Todo 规划、Subagent 委派、Skills、Worktree 与 `AGENTS.md` 项目指令加载。
- **原生适配 Spec Kit SDD**：直接使用官方 `specify` CLI 生成的 `speckit.*` 命令提示词，初始化 `.specify/` 脚本、模板与项目 constitution；支持 `/speckit.constitution`、`/speckit.specify`、`/speckit.plan`、`/speckit.tasks`、`/speckit.implement` 等完整流程，**不重写官方命令正文**。
- **面向个人开发者的完整工作台**：Web 与 Electron 共用同一套 React UI，支持模型供应商 GUI 配置、会话管理、工具审批、上下文压缩、时间轴详情分档、五档时间轴预设和内置 Chromium 浏览器；四套内置模板的 System Prompt 均已升级到 `1.3.0`，明确编码工作流、工具策略、审批/安全边界与输出要求。
- **人类始终掌握高风险操作**：工作区越界、敏感文件、不可逆删除/移动、动态 Shell、外部 MCP、写/求值类浏览器动作等默认进入人工审批；不支持“大模型自动批准”。
- **私有模型友好**：首发支持 OpenAI-compatible 协议，可接入 OpenAI、DeepSeek、Qwen、Kimi、vLLM、Ollama、LM Studio 等端点；API Key 经系统安全存储或本地加密保存；支持本地/远程标记、远程发送确认、`local_only` 和 fallback 模型链。
- **可扩展但不沉重**：Agent 私有 Skills、自定义 `@tool` Python 工具（沙箱/可信双态）、MCP（stdio / HTTP-SSE）、自定义 Subagent 配置文件、子智能体后台会话和 Git Worktree 工具均可按 Agent 独立配置。
- **过程透明、可验证**：项目维护 `AGENTS.md` 项目宪法、`COMPAT.md` 能力矩阵、`harness/` 调研/验收/周报记录，以及 Python + TypeScript + Playwright 多层测试。

## 你能用它做什么

| 你想构建… | freestudio 提供 |
|---|---|
| 本地个人编码助手 | 默认 `code` Agent：文件/搜索/补丁/Shell/Todo/Subagent/Skills/浏览器/联网工具，工作区隔离与人类审批 |
| 规格驱动开发（SDD） | 官方 Spec Kit 集成：`.freestudio/commands/speckit.*.md`、`.specify/` 脚本/模板/constitution、斜杠菜单与参数展开，工具权限与人工审批保持不变 |
| 接入私有或内部大模型 | OpenAI-compatible Provider GUI 配置、连接测试、模型能力声明、高级采样参数、上下文与最大输出配置、fallback 链 |
| 安全敏感任务自动化 | 标准/严格权限预设、有序例外规则、内置硬红线、窄范围“始终允许”、不可逆操作单次审批、审计事件 |
| 多任务/多会话协作 | 同一 Agent 多会话、不同会话并行、会话内 Run 严格串行、运行中 steer/queue、取消后 checkpoint 恢复 |
| 定时任务 | 五段式 cron + 时区 + 主 Agent/主会话 + Prompt；支持错过任务提示、重叠 skip/queue、有限重试和失败暂停 |
| 桌面浏览器自动化 | 内置 Chromium BrowserHost（打包后复用应用自带 Electron）或 Chrome MV3 扩展桥接；标签页/快照/查找/等待/求值/控制台/网络/上传下载/性能 trace |
| 实时时间轴与浏览器 | 工具调用在执行过程中实时显示；紧凑模式将连续工具调用折叠为一行可展开摘要；`browser_open()` 无参数可直接打开内置浏览器窗口，也可传入 URL 或工作区文件，桌面端自动刷新当前浏览器 bridge，无需模型探测端口或 token |
| 办公与科研任务 | 内置 `office`、`research` 模板与可扩展 Skills/自定义工具 |
| 多端演进 | 同一 runtime HTTP REST + SSE 契约面向 Web、Electron、CLI、移动端响应式 Web/PWA 与 VSCode WebView 瘦客户端 |

## 架构一览

```mermaid
flowchart TB
    subgraph Client["客户端（共享 React + TypeScript + Vite UI）"]
        WEB["Web 浏览器"]
        DESK["Electron 桌面壳<br/>preload / 最小 IPC / sandbox"]
    end
    subgraph Runtime["本地 Python Runtime（仅监听 127.0.0.1）"]
        API["FastAPI + uvicorn<br/>REST + SSE（protocol v1）"]
        RUNNER["Agent Runner<br/>freechain create_agent + 中间件"]
        POL["工具权限策略<br/>action + resource + effect"]
        CTX["上下文管理<br/>工具输出裁剪 + 滚动摘要"]
        STORE["SQLite（WAL）<br/>会话 / 事件 / checkpoint / 快照"]
    end
    subgraph Upstream["上游开源包（版本锁定）"]
        FC["freechain==0.1.4"]
        FG["freegraph==0.0.7"]
    end
    subgraph Model["模型与外部能力"]
        LLM["OpenAI-compatible Provider<br/>云端或本地端点"]
        MCP["MCP Server<br/>stdio / HTTP-SSE"]
        BROWSER["Electron Chromium /<br/>Chrome 扩展桥接"]
    end
    WEB --> API
    DESK --> API
    API --> RUNNER
    RUNNER --> POL
    RUNNER --> CTX
    RUNNER --> STORE
    RUNNER --> FC --> FG
    RUNNER --> LLM
    RUNNER --> MCP
    RUNNER --> BROWSER
```

### 仓库结构

```text
apps/
  web/                  React + TypeScript(strict) + Vite 前端（Web 与 Electron 共用）
  desktop/              Electron 主进程、preload、BrowserHost、Chrome 扩展桥接
packages/
  core/                 Runtime API 客户端与前后端类型契约
  shared/               协议版本与共享常量
  ui/                   共享 UI 组件
runtime/                Python 本地运行时（FastAPI / Agent Runner / SQLite）
scripts/                自包含 Python 运行时的跨平台准备脚本
.freestudio/commands/   工作区自定义斜杠命令（含官方 Spec Kit 生成命令）
.specify/               Spec Kit 共享脚手架（脚本 / 模板 / constitution / 工作流）
tests/e2e/              Playwright 核心场景与 P1 能力验收
harness/                项目宪法、提案、调研报告、验收记录与周报（简体中文）
```

**技术栈**

- 前端：React 19 + TypeScript strict + Vite + Zustand，原生 CSS 变量设计系统
- 桌面：Electron 45 + electron-builder；`contextIsolation` / `sandbox` 开启、`nodeIntegration` 关闭、仅暴露最小 preload IPC 白名单
- 运行时：Python ≥ 3.11 + FastAPI + uvicorn + SQLite（标准库 `sqlite3`，WAL）
- 智能体内核：`freechain==0.1.4`（Agent Loop / 中间件）+ `freegraph==0.0.7`（图运行时 / checkpoint / 中断恢复）
- 协议：本地 HTTP REST + SSE，事件协议版本化；前端只通过统一 API 契约通信
- 测试：pytest、Vitest、Node test、Playwright；CI 覆盖 Windows / macOS / Linux

## 核心能力

### 默认 `code` 模板（对齐 OpenCode 2.6.7 P1）

| 类别 | 能力 |
|---|---|
| 文件与补丁 | `ls`、`read_file`（默认 2000 行 / 50 KiB，模型支持 vision 时读取图片/PDF）、`write_file`、`edit_file`、`delete_file`、`move_file`、`apply_patch`（新增/更新/删除/重命名/原子提交） |
| 搜索 | `glob_search`（limit/hidden/timeout）、`grep_search`（正则/字面量/大小写/limit/timeout/隐藏文件/三种输出模式） |
| Shell | `run_command`、`run_background_command`、`wait_background_command`；工作区内 `workdir`、超时、后台状态与输出落盘；不可逆/动态命令需审批 |
| 规划与交互 | `write_todos`、`ask_user_question`、对话输入 `@` 文件引用（支持 `#L10-L20` 行范围）、`!` Shell 快捷命令、`/btw` 不落历史侧问、`Ctrl/Cmd+K` 命令面板；图片附件（最多 4 张、单张 ≤ 5 MB，需模型启用 vision） |
| 规格驱动（SDD） | 工作区 `.freestudio/commands/*.md` 自定义斜杠命令（含官方 Spec Kit `speckit.*`）；`/` 菜单、`/help` 与命令面板可见；读取 frontmatter `description`，将 `$ARGUMENTS` 展开为普通用户消息并复用既有队列/插队与权限审批 |
| 指令与上下文 | 全局/工作区/上层目录链 `AGENTS.md`、`CLAUDE.md` fallback、Agent `instructions` 文件/glob/`~/`/URL、嵌套按需发现与热更新；上下文预算、旧工具输出裁剪、滚动摘要与 `/compact` |
| Skills 与工具扩展 | Agent 私有 Skills（渐进式披露、附带文件样例、`autoinvoke`/`disable-model-invocation`）、Agent 私有 `tools/*.py` 自定义 `@tool`、MCP（stdio / HTTP-SSE） |
| 子智能体与工作树 | 内置 `general` / `explore` 子智能体与自定义 Subagent 配置文件；后台 child session、回报/续聊、并发与深度限制、审批路由主会话；`worktree_create/list/remove` 与会话迁移 |
| 联网与浏览器 | `web_fetch`（直接 HTTP + markdown/text/html）、`web_search`（DuckDuckGo/Brave/Tavily/SearXNG，API Key 加密、限流、可禁用）；15 个浏览器工具覆盖多标签、快照、查找、等待、求值、控制台、网络、上传/下载与性能 trace |
| 快照与恢复 | 每模型步骤文件快照、独立 `/undo` / `/redo`（含非 Git 工作区内部 blob 后端）、编辑重发/Git 快照回滚、checkpoint 断点续跑 |

能力逐项对照见 [`COMPAT.md`](COMPAT.md)；状态标注为 `SAME` / `PARTIAL` / `STRICTER` / `DIFF` / `DEFERRED`。

### 内置 Agent 模板

| 模板 | 版本 | 定位与默认 System Prompt |
|---|---|---|
| `code` | `1.3.0` | 默认编程智能体：核心编码闭环、文件/搜索/补丁/Shell/浏览器/联网/子智能体/Worktree；Prompt 强调先检查再修改、最小改动、工具选择策略、验证后汇报、不可信网页/工具输出、审批不可绕过与 Spec Kit `.specify/` 工作流 |
| `general` | `1.3.0` | 通用任务智能体：日常问答、工具调用与任务拆解；Prompt 强调澄清歧义、Todo 规划、事实核验与输出总结 |
| `office` | `1.3.0` | 办公智能体：文档、表格、演示等办公文件任务；Prompt 强调确认格式/受众、保护原始文件、生成后校验可重新打开 |
| `research` | `1.3.0` | 科研智能体：科研、计算与论文相关工作；Prompt 强调区分事实/假设、记录来源、展示计算步骤、不编造引用 |

内置模板只读且带版本号，可 fork 为自定义模板或恢复默认配置；每个 Agent 拥有独立的模型配置、系统提示词、Skills、自定义工具、MCP、Subagents 与默认工作区。Agent 的 System Prompt 可查看、编辑并保留版本历史（支持 `{{workspace_path}}` 等变量与一键恢复）；已有 Agent 不会被模板升级自动覆盖，需要“恢复模板默认配置”或新建 Agent 才会使用 `1.3.0` 提示词。

### Spec Kit（SDD）适配

- 使用 GitHub Spec Kit 官方 `generic` 集成初始化项目，官方命令提示词原样生成到 `.freestudio/commands/`（`speckit.constitution`、`speckit.specify`、`speckit.clarify`、`speckit.plan`、`speckit.tasks`、`speckit.analyze`、`speckit.checklist`、`speckit.implement`、`speckit.converge`、`speckit.taskstoissues`），**不重写或裁剪官方流程**。
- `.specify/` 提供官方脚本（Python/Bash）、模板、工作流与项目 constitution；freestudio 仓库内的 `.specify/memory/constitution.md` 与根目录 `AGENTS.md` 保持一致。
- 在其他工作区启用：

```bash
specify init . --force --non-interactive \
  --integration generic \
  --script py \
  --integration-options="--commands-dir .freestudio/commands/"
```

- 输入 `/` 可从菜单选择 `/speckit.specify` 等命令并输入参数；runtime 按当前会话工作区（含外部工作区与 Git worktree）加载命令并展开 `$ARGUMENTS`，随后作为普通用户消息进入既有队列/插队、远程模型确认与工具审批流程。
- 当前边界：Spec Kit 命令 frontmatter 的 `handoffs` UI 交接按钮，以及 extensions 的 mandatory hook 自动执行尚未接入；需要用户显式发起下一步命令，或由主会话按权限审批执行。

### 工具权限与审批

- 统一模型：`action + resource + effect`（`allow` / `ask` / `deny`）有序规则，**最后匹配生效**；未匹配或无法解析默认 `ask`（失败关闭）
- 三种预设：**标准**（工作区内只读、可逆写入、可证明只读 Shell 自动允许）、**严格**（除只读外需人工审批）与**自由模式**（默认关闭，须在工具权限页完成风险提示与二次确认；取消全部审批弹窗，但保留工具自身的文件/工作区限制，所有调用仍记录审计事件）
- 内置硬红线只可收紧，不能被预设、用户规则或审批记录覆盖：敏感文件、工作区越界、不可逆操作、动态/无法解析的 Shell 命令等（自由模式的显式例外除外）
- 不可逆操作不提供“始终允许”，且不能由大模型自动批准；审批选项为允许一次 / 始终允许（仅窄 resource pattern）/ 拒绝（自由模式的显式例外除外）
- Sub Agent 不设独立权限模式，继承父会话预设与规则；审批/提问统一路由到根主会话
- 每次权限决策写入持久事件日志，用于审计且不泄露凭据
- 默认不设 Plan/Build 模式开关；工作与对话统一在一个 Agent 中，通过工具权限策略控制能力边界

### 模型与隐私

- 首发协议：**OpenAI-compatible**；GUI 配置 Base URL、API Key、模型列表、上下文长度、最大输出、工具调用/流式/视觉/推理能力、思考强度与高级采样参数（默认折叠）
- 支持全局默认、模板推荐、Agent/子智能体/会话级模型覆盖与 fallback 模型链
- 每个 Provider 明确标注本地/远程；首次发送到远程 Provider 需确认，可按 Agent/供应商记住选择；支持 Agent 级“仅允许本地模型”
- **不提供 Token 费用估算与统计**：不同厂商 tokenizer 不一致，估算误差大；请前往 Provider 控制台查看实际用量
- API Key / Header 凭据加密存储并脱敏；导出的 Agent 包不包含 Provider 凭据

### 存储、恢复与备份

- 指针文件：`~/.freestudio.toml`（权限 `0600`，记录存储目录、实例 UUID、认证 token、runtime host/port 与创建时间）
- 默认存储目录：`~/.freestudio/`
  - `agents/<agent-id>/`：Agent 私有配置、Skills、自定义工具、Subagents、`default_workspace/`
  - `data/freestudio.db`：单一 SQLite 主库（WAL，按 `agent_id` 逻辑隔离）
  - `data/snapshots/`：步骤快照 manifest 与内容寻址 blob
  - `config/`、`logs/`、`cache/`、`tmp/`
- 所有持久化结构带 `schemaVersion`，升级前自动备份；高版本数据库拒绝静默降级
- 支持存储目录切换（权限/空间校验、运行中拦截、同文件系统原子移动或跨文件系统复制校验、自动重启 runtime）
- 支持清理与日志轮转、凭据加密与审计、Agent 定义/完整迁移 ZIP 导入导出
- 支持 S3 兼容存储与 WebDAV 远端备份/恢复（凭据加密，排除 `logs/`、`cache/`、`tmp/`）
- 在设置页统一管理：模型管理、联网与指令、存储安全（存储目录更改、清理与日志安全、凭据安全、同步与远端备份）

### 定时任务

- 严格采用 Linux crontab 五段式 `分 时 日 月 星期`，支持本地时区或显式时区
- 三元组语义：`cron - 主 Agent ID（主会话）+ 提示词`
- runtime 内置调度器常驻；错过的任务标记 `missed` 并在下次启动提示；支持 skip/queue 重叠策略、有限重试、连续失败暂停与系统通知
- Sub Agent 禁止创建或绑定定时任务（API 层与数据库约束同时限制）

## 快速上手

### 环境要求

- Node.js ≥ 24，pnpm 12.30.1（`corepack enable`）
- Python ≥ 3.11，uv
- Windows 10+ / macOS 12+ / Linux 主流发行版，或现代浏览器
- 如需构建 Electron 桌面端，需安装对应平台 Electron 依赖

### 本地开发

```bash
# 1. 安装前端依赖
pnpm install

# 2. 安装 Python runtime 依赖
cd runtime && uv sync

# 3. 启动本地 runtime（默认监听 127.0.0.1:20001，端口占用时自动 +1）
uv run python -m freestudio_runtime serve --host 127.0.0.1 --port 20001

# 4. 另一个终端启动 Web 前端（Vite）
pnpm --filter @freestudio/web dev
```

打开终端提示的本地地址（默认 `http://127.0.0.1:5173/`）。Web 开发模式从 `~/.freestudio.toml` 读取 runtime 连接信息。

Electron 桌面端开发：

```bash
pnpm --filter @freestudio/web build
pnpm --filter @freestudio/desktop dev
```

### 首次使用

1. 打开 **设置 → 模型管理**，选择预设或填写自定义 OpenAI-compatible Base URL、API Key 与模型信息，点击“测试连接”
2. 在 **智能体** 中创建 Agent，选择模板、模型与工作区（默认工作区或外部工作区）
3. 新建会话并输入任务；Agent 会读取工作区 `AGENTS.md` 并按需调用工具
4. 高风险操作会在会话中弹出审批表单；可在 **设置 → 存储安全** 查看权限策略、凭据与存储状态
5. 支持 `/new`、`/stop`、`/compact`、`/model`、`/undo`、`/redo`、`/btw`、`/help` 等内置斜杠命令，以及 `@` 文件引用、`!` Shell 快捷命令和 `Ctrl/Cmd+K` 命令面板
6. 如果工作区包含 `.freestudio/commands`（例如按上文初始化了 Spec Kit），斜杠菜单会显示 `/speckit.*` 等命令；输入 `/speckit.specify 需求描述` 即可开始 SDD 流程

### 构建与打包

```bash
# 前端 + Electron 桌面端构建
pnpm build

# Linux：准备自包含 Python runtime，再打包 deb / rpm
./scripts/prepare-linux-runtime.sh
pnpm --filter @freestudio/desktop package:linux

# Windows（PowerShell）
./scripts/prepare-windows-runtime.ps1
pnpm --filter @freestudio/desktop package:win

# macOS
./scripts/prepare-macos-runtime.sh
pnpm --filter @freestudio/desktop package:mac
```

打包产物位于 `apps/desktop/release/`；桌面端内置自包含 Python 运行时与 Electron Chromium，不依赖用户系统 Python。打包后的 Electron 浏览器宿主通过 `--freestudio-browser-host` 复用应用自身 Chromium 启动。

### 测试与代码检查

```bash
# JS/TS
pnpm lint
pnpm typecheck
pnpm lint:e2e
pnpm typecheck:e2e
pnpm test
pnpm build

# Python
cd runtime
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen pytest

# 端到端（真实 runtime + 本地假模型 + Playwright）
pnpm test:e2e
```

## 明确边界与不做清单

- **不做 RAG / 向量检索 / Embedding / Reranker / 笔记功能**：编程搜索优先使用 `grep`、正则表达式与关键字搜索；这些方式低成本、速度快、CPU 可运行，不引入文档解析、分块、嵌入、重排与索引维护的复杂度
- **不做 Token 费用统计与估算**（条款 56）
- **不做多人实时协作、公开插件市场、云端托管服务**
- **原型阶段不做**：Code Mode（`execute` JS 沙箱）、OpenCode 插件生态兼容、`generate_image`/视频生成等多模态生成、企业托管策略/MDM、完整远程配对/Console
- **协议边界**：首发仅 OpenAI-compatible；Anthropic/Gemini 原生协议后续再评估
- **平台边界**：首发聚焦 Web 与 Electron GUI；CLI、移动端响应式 PWA、VSCode 插件作为后续里程碑按子集能力推进
- **Spec Kit 扩展边界**：已适配官方核心命令与 `.freestudio/commands` 自定义命令；命令 `handoffs` 的 UI 交接按钮与 extensions 的 mandatory hook 自动执行尚未接入，下一步命令需由用户显式发起
- **上游依赖原则**：freegraph / freechain 是独立上游仓库，通过锁定版本依赖引入；不在 freestudio 仓库内修改上游源码，发现问题回到各自上游修复并升级版本

## 路线图

- **已完成**：v0.1 核心闭环（Web + Electron GUI、Python runtime、默认 `code` 模板）；存储安全/同步备份/定时任务/Agent 导入导出；`0.3.0` 完成 P1 能力对齐、设置页整合、GitHub 图标与打包后 Chromium 宿主修复；Spec Kit SDD 官方命令适配与四套模板 System Prompt `1.3.0` 更新
- **后续里程碑**：CLI 官方客户端、竖屏优先移动端响应式 PWA、VSCode WebView 瘦客户端、完整 16 语言 README、中英文用户文档、主题与国际化完善、Windows/macOS/Linux 三平台发布验收
- **暂不做（P2）**：Code Mode、插件市场/插件运行时、图片/视频生成、企业托管策略、完整远程配对/Console

## 相关文档

| 文档 | 内容 |
|---|---|
| [`COMPAT.md`](COMPAT.md) | freestudio `code` 模板与 OpenCode 2.6.7 能力逐项对照及状态矩阵（含 Spec Kit 适配记录） |
| [`AGENTS.md`](AGENTS.md) | 项目宪法与开发准则（简体中文） |
| [`harness/reports/spec_kit_integration.md`](harness/reports/spec_kit_integration.md) | Spec Kit SDD 适配方案、命令展开机制、System Prompt 约束与边界说明 |
| [`harness/reports/`](harness/reports) | 架构、浏览器、权限、存储、打包、测试等调研与验收报告（简体中文） |
| [`harness/weekly/`](harness/weekly) | 每周开发与验收流水（简体中文） |
| [`LICENSE`](LICENSE) | MIT 许可证 |

相关开源项目：

- [freegraph](https://github.com/yangjiacheng1996/freegraph) — 零第三方运行时依赖的图运行时（Graph Runtime）
- [freechain](https://github.com/yangjiacheng1996/freechain) — 构建于 freegraph 之上的轻量 Agent 框架

## 参与贡献

- 先阅读 [`AGENTS.md`](AGENTS.md) 项目宪法与开发准则
- 遵循 `feat/fix/docs/chore` 约定式提交与三层分支工作流（辅助短分支 → 模块分支 → release 集成分支 → main）
- 提交前通过 lint、typecheck、相关单元测试与 E2E；不得通过跳过或删除测试让 CI 变绿
- 涉及权限、工具、存储、协议或跨平台行为变更时同步更新 `COMPAT.md`、测试与 `harness/` 文档
- 不复制 OpenCode / Cherry Studio / LangChain 等项目的源码、商标或受版权保护素材

## License

[MIT](LICENSE) © 2026 杨家成

[GitHub 仓库](https://github.com/yangjiacheng1996/freestudio)

![freestudio star history](docs/assets/star-history.svg)
