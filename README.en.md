# freestudio

![freestudio · 飞球 logo](docs/assets/logo.svg)

> **freestudio · Lightweight React Coding Agent** — Pack local LLMs, coding tools, permission approvals, and a visual desktop workbench into a lightweight, auditable, offline-capable application.

![freestudio badges](docs/assets/badges.svg)

[简体中文](README.md) · [繁體中文](README.zh-TW.md) · **English** · [日本語](README.ja.md) · [한국어](README.ko.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md) · [Polski](README.pl.md) · [Nederlands](README.nl.md) · [Svenska](README.sv.md) · [Türkçe](README.tr.md) · [العربية](README.ar.md) · [فارسی](README.fa.md)

> **Status**: The current preview version is `0.2.2` (not v1.0). The Web and Electron desktop apps have completed the core coding loop, achieved alignment with the P1 capabilities of the OpenCode 2.6.7 `code` template, and support SDD workflows based on official Spec Kit commands as well as `1.3.0` built-in template System Prompts.

> **Independent implementation statement**: freestudio is an independent open-source project and has no affiliation, authorization, or partnership with OpenCode, Cherry Studio, LangChain / LangGraph, etc. OpenCode 2.6.7 serves only as a capability reference baseline for the `code` template; Cherry Studio serves only as a reference for UI interaction and information architecture; freestudio's code, interface, icons, and documentation are its own implementation. For capability differences, refer to `COMPAT.md` in the repository root.

| Public commitment | Meaning |
|---|---|
| **Local-first** | The core runtime listens only on `127.0.0.1`; sessions, configuration, credentials, and Agent data are stored locally in `~/.freestudio/`, with no dependency on external databases, vector stores, or cloud control planes |
| **Lightweight and focused** | It does only one thing: a React coding agent; **no RAG knowledge base, vector search, Embedding/Reranker integration, or notes features**; runs on CPU alone |
| **Secure and controllable** | Tool calls are evaluated by `action + resource + effect`; fail-closed by default; irreversible operations must be approved by a human in the main session; credentials are encrypted at rest and logs are redacted |
| **Open source and autonomous** | MIT license; built on its own open-source ecosystem, freegraph / freechain (independent implementations, not LangChain products) |

## Why freestudio

- **Actually complete coding tasks locally**: The default `code` template covers file read/write/edit, directory and regex/keyword search, multi-file patches, foreground/background Shell, Todo planning, Subagent delegation, Skills, Worktree, and `AGENTS.md` project instruction loading.
- **Native Spec Kit SDD support**: Directly uses the official `specify` CLI-generated `speckit.*` command prompts and initializes `.specify/` scripts, templates, and project constitution; supports the full workflow including `/speckit.constitution`, `/speckit.specify`, `/speckit.plan`, `/speckit.tasks`, and `/speckit.implement`, **without rewriting the official command bodies**.
- **A complete workbench for individual developers**: Web and Electron share the same React UI, supporting GUI model provider configuration, session management, tool approvals, context compaction, timeline detail levels, five-level timeline presets, and built-in Chromium browser; the System Prompts of all four built-in templates have been upgraded to `1.3.0`, clearly defining coding workflows, tool policies, approval/security boundaries, and output requirements.
- **Humans always stay in control of high-risk operations**: Out-of-workspace access, sensitive files, irreversible deletion/movement, dynamic Shell, external MCP, write/evaluate browser actions, etc. enter human approval by default; "automatic approval by the LLM" is not supported.
- **Private-model friendly**: First-release support for the OpenAI-compatible protocol, with endpoints such as OpenAI, DeepSeek, Qwen, Kimi, vLLM, Ollama, and LM Studio; API Keys are stored via the system secure store or local encryption; supports local/remote labels, remote-send confirmation, `local_only`, and fallback model chains.
- **Extensible without being heavy**: Agent-private Skills, custom `@tool` Python tools (sandboxed/trusted dual state), MCP (stdio / HTTP-SSE), custom Subagent configuration files, sub-agent background sessions, and Git Worktree tools can all be configured independently per Agent.
- **Transparent, verifiable process**: The project maintains `AGENTS.md` project constitution, `COMPAT.md` capability matrix, `harness/` research/acceptance/weekly records, and multi-layer tests in Python + TypeScript + Playwright.

## What you can do with it

| What you want to build… | What freestudio provides |
|---|---|
| A local personal coding assistant | The default `code` Agent: file/search/patch/Shell/Todo/Subagent/Skills/browser/web tools, workspace isolation, and human approval |
| Specification-driven development (SDD) | Official Spec Kit integration: `.freestudio/commands/speckit.*.md`, `.specify/` scripts/templates/constitution, slash menu and argument expansion, with tool permissions and human approval unchanged |
| Connect private or internal LLMs | OpenAI-compatible Provider GUI configuration, connection testing, model capability declarations, advanced sampling settings, context and max output configuration, fallback chains |
| Security-sensitive task automation | Standard/strict permission presets, ordered exception rules, built-in hard red lines, narrow-scope "always allow", one-time approval for irreversible operations, audit events |
| Multi-task/multi-session collaboration | Multiple sessions per Agent, different sessions in parallel, strictly serial Runs within a session, in-run steer/queue, checkpoint recovery after cancellation |
| Scheduled tasks | Five-field cron + time zone + main Agent/main session + Prompt; missed-task prompts, overlap skip/queue, limited retries, and pause on failure |
| Desktop browser automation | Built-in Chromium BrowserHost (reuses the app's bundled Electron after packaging) or Chrome MV3 extension bridge; tabs/snapshot/find/wait/evaluate/console/network/upload & download/performance trace |
| Live timeline & browser | Tool calls stream live while executing; compact mode folds consecutive tool calls into one expandable summary line; `browser_open()` with no arguments opens the built-in browser window directly, and also accepts an URL or workspace file; the desktop app refreshes the active browser bridge automatically without probing ports or tokens |
| Office and research tasks | Built-in `office` and `research` templates plus extensible Skills/custom tools |
| Multi-client evolution | The same runtime HTTP REST + SSE contract serves Web, Electron, CLI, mobile responsive Web/PWA, and VSCode WebView thin clients |

## Architecture overview

```mermaid
flowchart TB
    subgraph Client["Clients (shared React + TypeScript + Vite UI)"]
        WEB["Web Browser"]
        DESK["Electron Desktop Shell<br/>preload / minimal IPC / sandbox"]
    end
    subgraph Runtime["Local Python Runtime (listens only on 127.0.0.1)"]
        API["FastAPI + uvicorn<br/>REST + SSE (protocol v1)"]
        RUNNER["Agent Runner<br/>freechain create_agent + middleware"]
        POL["Tool permission policy<br/>action + resource + effect"]
        CTX["Context management<br/>tool output pruning + rolling summary"]
        STORE["SQLite (WAL)<br/>sessions / events / checkpoint / snapshots"]
    end
    subgraph Upstream["Upstream open-source packages (pinned versions)"]
        FC["freechain==0.1.4"]
        FG["freegraph==0.0.7"]
    end
    subgraph Model["Models and external capabilities"]
        LLM["OpenAI-compatible Provider<br/>cloud or local endpoints"]
        MCP["MCP Server<br/>stdio / HTTP-SSE"]
        BROWSER["Electron Chromium /<br/>Chrome extension bridge"]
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

### Repository structure

```text
apps/
  web/                  React + TypeScript(strict) + Vite frontend (shared by Web and Electron)
  desktop/              Electron main process, preload, BrowserHost, Chrome extension bridge
packages/
  core/                 Runtime API client and frontend/backend type contracts
  shared/               Protocol versions and shared constants
  ui/                   Shared UI components
runtime/                Python local runtime (FastAPI / Agent Runner / SQLite)
scripts/                Cross-platform preparation scripts for the self-contained Python runtime
.freestudio/commands/   Workspace custom slash commands (including official Spec Kit generated commands)
.specify/               Spec Kit shared scaffolding (scripts / templates / constitution / workflows)
tests/e2e/              Playwright core scenarios and P1 capability acceptance
harness/                Project constitution, proposals, research reports, acceptance records, and weekly reports (Simplified Chinese)
```

**Tech stack**

- Frontend: React 19 + TypeScript strict + Vite + Zustand, native CSS variable design system
- Desktop: Electron 45 + electron-builder; `contextIsolation` / `sandbox` enabled, `nodeIntegration` disabled, only a minimal preload IPC allowlist exposed
- Runtime: Python ≥ 3.11 + FastAPI + uvicorn + SQLite (standard library `sqlite3`, WAL)
- Agent core: `freechain==0.1.4` (Agent Loop / middleware) + `freegraph==0.0.7` (graph runtime / checkpoint / interrupt recovery)
- Protocol: local HTTP REST + SSE, versioned event protocol; the frontend communicates only through the unified API contract
- Testing: pytest, Vitest, Node test, Playwright; CI covers Windows / macOS / Linux

## Core capabilities

### Default `code` template (aligned with OpenCode 2.6.7 P1)

| Category | Capabilities |
|---|---|
| Files and patches | `ls`, `read_file` (default 2000 lines / 50 KiB, reads images/PDFs when the model supports vision), `write_file`, `edit_file`, `delete_file`, `move_file`, `apply_patch` (add/update/delete/rename/atomic commit) |
| Search | `glob_search` (limit/hidden/timeout), `grep_search` (regex/literal/case/limit/timeout/hidden files/three output modes) |
| Shell | `run_command`, `run_background_command`, `wait_background_command`; in-workspace `workdir`, timeouts, background status and output persisted to disk; irreversible/dynamic commands require approval |
| Planning and interaction | `write_todos`, `ask_user_question`, `@` file references in chat input (supports `#L10-L20` line ranges), `!` Shell shortcuts, `/btw` side questions not saved to history, `Ctrl/Cmd+K` command palette; image attachments (up to 4, ≤ 5 MB each, requires vision enabled on the model) |
| Specification-driven (SDD) | Workspace `.freestudio/commands/*.md` custom slash commands (including official Spec Kit `speckit.*`); visible in the `/` menu, `/help`, and command palette; reads frontmatter `description`, expands `$ARGUMENTS` into a normal user message, and reuses existing queue/steer and permission approval flows |
| Instructions and context | Global/workspace/parent-directory-chain `AGENTS.md`, `CLAUDE.md` fallback, Agent `instructions` files/glob/`~/`/URL, nested on-demand discovery and hot reload; context budget, old tool output pruning, rolling summaries, and `/compact` |
| Skills and tool extensions | Agent-private Skills (progressive disclosure, bundled file examples, `autoinvoke`/`disable-model-invocation`), Agent-private `tools/*.py` custom `@tool`, MCP (stdio / HTTP-SSE) |
| Sub-agents and worktrees | Built-in `general` / `explore` sub-agents and custom Subagent configuration files; background child sessions, report-back/follow-up chat, concurrency and depth limits, approval routing to the main session; `worktree_create/list/remove` and session migration |
| Web and browser | `web_fetch` (direct HTTP + markdown/text/html), `web_search` (DuckDuckGo/Brave/Tavily/SearXNG, encrypted API Keys, rate limiting, can be disabled); 15 browser tools covering multiple tabs, snapshot, find, wait, evaluate, console, network, upload/download, and performance trace |
| Snapshots and recovery | File snapshots per model step, independent `/undo` / `/redo` (including an internal blob backend for non-Git workspaces), edit-and-resend/Git snapshot rollback, checkpoint resume |

See `COMPAT.md` for an item-by-item capability comparison; status labels are `SAME` / `PARTIAL` / `STRICTER` / `DIFF` / `DEFERRED`.

### Built-in Agent templates

| Template | Version | Purpose and default System Prompt |
|---|---|---|
| `code` | `1.3.0` | Default coding agent: core coding loop, files/search/patch/Shell/browser/web/sub-agents/Worktree; the Prompt emphasizes inspecting before modifying, minimal changes, tool selection strategy, reporting after verification, untrusted web pages/tool outputs, approvals that cannot be bypassed, and the Spec Kit `.specify/` workflow |
| `general` | `1.3.0` | General-purpose task agent: everyday Q&A, tool calling, and task decomposition; the Prompt emphasizes clarifying ambiguity, Todo planning, fact verification, and output summaries |
| `office` | `1.3.0` | Office agent: office file tasks such as documents, spreadsheets, and presentations; the Prompt emphasizes confirming format/audience, protecting original files, and verifying generated files can be reopened |
| `research` | `1.3.0` | Research agent: research, computation, and paper-related work; the Prompt emphasizes distinguishing facts/hypotheses, recording sources, showing computation steps, and not fabricating citations |

Built-in templates are read-only and versioned, and can be forked into custom templates or restored to default configuration; each Agent has its own model configuration, system prompt, Skills, custom tools, MCP, Subagents, and default workspace. An Agent's System Prompt can be viewed, edited, and kept with version history (supports variables such as `{{workspace_path}}` and one-click restore); existing Agents are not automatically overwritten by template upgrades—only "restore template default configuration" or creating a new Agent will use the `1.3.0` prompts.

### Spec Kit (SDD) integration

- Uses the official GitHub Spec Kit `generic` integration to initialize projects; official command prompts are generated verbatim into `.freestudio/commands/` (`speckit.constitution`, `speckit.specify`, `speckit.clarify`, `speckit.plan`, `speckit.tasks`, `speckit.analyze`, `speckit.checklist`, `speckit.implement`, `speckit.converge`, `speckit.taskstoissues`), **without rewriting or trimming the official workflow**.
- `.specify/` provides official scripts (Python/Bash), templates, workflows, and the project constitution; `.specify/memory/constitution.md` in the freestudio repository stays consistent with `AGENTS.md` at the repository root.
- To enable it in another workspace:

```bash
specify init . --force --non-interactive \
  --integration generic \
  --script py \
  --integration-options="--commands-dir .freestudio/commands/"
```

- Typing `/` opens a menu to select commands such as `/speckit.specify` and enter arguments; the runtime loads commands from the current session workspace (including external workspaces and Git worktrees) and expands `$ARGUMENTS`, after which the command enters the existing queue/steer, remote model confirmation, and tool approval flows as a normal user message.
- Current boundaries: UI handoff buttons for the `handoffs` field in Spec Kit command frontmatter and automatic execution of extensions' mandatory hooks are not yet integrated; the user must explicitly initiate the next command, or the main session executes it according to permission approval.

### Tool permissions and approvals

- Unified model: ordered `action + resource + effect` (`allow` / `ask` / `deny`) rules, **last match wins**; unmatched or unparseable calls default to `ask` (fail-closed)
- Three presets: **Standard** (in-workspace read-only, reversible writes, and provably read-only Shell commands are allowed automatically), **Strict** (everything except read-only requires human approval), and **Free mode** (off by default; requires a risk warning and explicit confirmation on the tool permissions page; cancels all approval prompts while keeping the tools' own file/workspace restrictions, and every call is still audited)
- Built-in hard red lines can only be tightened and cannot be overridden by presets, user rules, or approval records: sensitive files, out-of-workspace access, irreversible operations, dynamic/unparseable Shell commands, etc. (except for the explicit Free mode exception)
- Irreversible operations do not offer "always allow" and cannot be automatically approved by the LLM; approval options are allow once / always allow (narrow resource pattern only) / deny (except for the explicit Free mode exception)
- Sub Agents do not have an independent permission mode; they inherit the parent session's presets and rules, and approvals/questions are routed uniformly to the root main session
- Every permission decision is written to a persistent event log for auditing without leaking credentials
- No Plan/Build mode toggle by default; work and conversation are unified in one Agent, with capability boundaries controlled through tool permission policies

### Models and privacy

- First-release protocol: **OpenAI-compatible**; GUI configuration for Base URL, API Key, model list, context length, max output, tool calling/streaming/vision/reasoning capabilities, reasoning effort, and advanced sampling parameters (collapsed by default)
- Supports global defaults, template recommendations, Agent/sub-agent/session-level model overrides, and fallback model chains
- Every Provider is explicitly labeled local/remote; the first send to a remote Provider requires confirmation, and the choice can be remembered per Agent/Provider; supports Agent-level "local models only"
- **No Token cost estimation or statistics**: tokenizers differ across vendors and estimates have large errors; check actual usage in the Provider console
- API Keys / Header credentials are encrypted at rest and redacted; exported Agent packages do not contain Provider credentials

### Storage, recovery, and backup

- Pointer file: `~/.freestudio.toml` (permissions `0600`, records storage directory, instance UUID, auth token, runtime host/port, and creation time)
- Default storage directory: `~/.freestudio/`
  - `agents/<agent-id>/`: Agent-private configuration, Skills, custom tools, Subagents, `default_workspace/`
  - `data/freestudio.db`: single SQLite main database (WAL, logically isolated by `agent_id`)
  - `data/snapshots/`: step snapshot manifests and content-addressed blobs
  - `config/`, `logs/`, `cache/`, `tmp/`
- All persisted structures carry `schemaVersion` and are backed up automatically before upgrades; databases from newer versions refuse silent downgrade
- Supports storage directory switching (permission/space checks, interception while running, atomic move on the same filesystem or copy-and-verify across filesystems, automatic runtime restart)
- Supports cleanup and log rotation, credential encryption and auditing, Agent definition/full-migration ZIP import and export
- Supports S3-compatible storage and WebDAV remote backup/restore (credentials encrypted; excludes `logs/`, `cache/`, `tmp/`)
- Managed centrally on the settings page: model management, web and instructions, storage security (storage directory changes, cleanup and log security, credential security, sync and remote backup)

### Scheduled tasks

- Strictly uses five-field Linux crontab `minute hour day month weekday`, supporting local time zone or an explicit time zone
- Triple semantics: `cron - main Agent ID (main session) + prompt`
- The runtime's built-in scheduler runs continuously; missed tasks are marked `missed` and prompted on next startup; supports skip/queue overlap policies, limited retries, pause after consecutive failures, and system notifications
- Sub Agents are prohibited from creating or binding scheduled tasks (enforced by both the API layer and database constraints)

## Quick start

### Requirements

- Node.js ≥ 24, pnpm 12.30.1 (`corepack enable`)
- Python ≥ 3.11, uv
- Windows 10+ / macOS 12+ / mainstream Linux distributions, or a modern browser
- To build the Electron desktop app, install the Electron dependencies for the target platform

### Local development

```bash
# 1. Install frontend dependencies
pnpm install

# 2. Install Python runtime dependencies
cd runtime && uv sync

# 3. Start the local runtime (listens on 127.0.0.1:20001 by default; increments by 1 if the port is in use)
uv run python -m freestudio_runtime serve --host 127.0.0.1 --port 20001

# 4. In another terminal, start the Web frontend (Vite)
pnpm --filter @freestudio/web dev
```

Open the local address printed in the terminal (default `http://127.0.0.1:5173/`). Web development mode reads runtime connection information from `~/.freestudio.toml`.

Electron desktop development:

```bash
pnpm --filter @freestudio/web build
pnpm --filter @freestudio/desktop dev
```

### First use

1. Open **Settings → Model Management**, choose a preset or enter a custom OpenAI-compatible Base URL, API Key, and model information, then click "Test Connection"
2. In **Agents**, create an Agent and select a template, model, and workspace (default workspace or external workspace)
3. Create a new session and enter a task; the Agent reads the workspace `AGENTS.md` and calls tools as needed
4. High-risk operations trigger an approval form in the session; view permission policies, credentials, and storage status in **Settings → Storage Security**
5. Built-in slash commands such as `/new`, `/stop`, `/compact`, `/model`, `/undo`, `/redo`, `/btw`, and `/help` are supported, along with `@` file references, `!` Shell shortcuts, and the `Ctrl/Cmd+K` command palette
6. If the workspace contains `.freestudio/commands` (for example, after initializing Spec Kit as described above), the slash menu shows commands such as `/speckit.*`; enter `/speckit.specify <requirements description>` to start the SDD workflow

### Build and packaging

```bash
# Frontend + Electron desktop build
pnpm build

# Linux: prepare the self-contained Python runtime, then package deb / rpm
./scripts/prepare-linux-runtime.sh
pnpm --filter @freestudio/desktop package:linux

# Windows (PowerShell)
./scripts/prepare-windows-runtime.ps1
pnpm --filter @freestudio/desktop package:win

# macOS
./scripts/prepare-macos-runtime.sh
pnpm --filter @freestudio/desktop package:mac
```

Build artifacts are located in `apps/desktop/release/`; the desktop app bundles a self-contained Python runtime and Electron Chromium, with no dependency on the user's system Python. After packaging, the Electron browser host is launched with `--freestudio-browser-host` to reuse the app's own Chromium.

### Testing and linting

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

# End-to-end (real runtime + local fake model + Playwright)
pnpm test:e2e
```

## Explicit boundaries and non-goals

- **No RAG / vector search / Embedding / Reranker / notes features**: coding search prioritizes `grep`, regular expressions, and keyword search; these approaches are low-cost, fast, and run on CPU, avoiding the complexity of document parsing, chunking, embedding, reranking, and index maintenance
- **No Token cost statistics or estimation** (Clause 56)
- **No multi-user real-time collaboration, public plugin marketplace, or cloud-hosted service**
- **Not in the prototype stage**: Code Mode (`execute` JS sandbox), OpenCode plugin ecosystem compatibility, multimodal generation such as `generate_image`/video generation, enterprise managed policies/MDM, full remote pairing/Console
- **Protocol boundary**: First release supports only OpenAI-compatible; Anthropic/Gemini native protocols will be evaluated later
- **Platform boundary**: First release focuses on Web and Electron GUI; CLI, mobile responsive PWA, and VSCode extension will be advanced as follow-up milestones with subset capabilities
- **Spec Kit extension boundary**: Official core commands and `.freestudio/commands` custom commands are integrated; UI handoff buttons for command `handoffs` and automatic execution of extensions' mandatory hooks are not yet integrated, and the next command must be explicitly initiated by the user
- **Upstream dependency principle**: freegraph / freechain are independent upstream repositories introduced through pinned versions; do not modify upstream source code in the freestudio repository—report and fix issues in their respective upstream repositories, then upgrade versions

## Roadmap

- **Completed**: v0.1 core loop (Web + Electron GUI, Python runtime, default `code` template); storage security/sync backup/scheduled tasks/Agent import & export; `0.2.2` completed P1 capability alignment, settings page consolidation, GitHub icons, and post-packaging Chromium host fixes; official Spec Kit SDD command integration and four-template System Prompt `1.3.0` update
- **Upcoming milestones**: official CLI client, portrait-first mobile responsive PWA, VSCode WebView thin client, complete 16-language README, Chinese and English user documentation, theme and internationalization refinement, Windows/macOS/Linux three-platform release acceptance
- **Not planned for now (P2)**: Code Mode, plugin marketplace/plugin runtime, image/video generation, enterprise managed policies, full remote pairing/Console

## Related documentation

| Document | Contents |
|---|---|
| `COMPAT.md` | Item-by-item comparison and status matrix between the freestudio `code` template and OpenCode 2.6.7 (including Spec Kit integration records) |
| `AGENTS.md` | Project constitution and development guidelines (Simplified Chinese) |
| `harness/reports/spec_kit_integration.md` | Spec Kit SDD integration approach, command expansion mechanism, System Prompt constraints, and boundaries |
| `harness/reports/` | Research and acceptance reports on architecture, browser, permissions, storage, packaging, testing, etc. (Simplified Chinese) |
| `harness/weekly/` | Weekly development and acceptance log (Simplified Chinese) |
| [`LICENSE`](LICENSE) | MIT License |

Related open-source projects:

- [freegraph](https://github.com/yangjiacheng1996/freegraph/blob/main/README.en.md) — a graph runtime with zero third-party runtime dependencies
- [freechain](https://github.com/yangjiacheng1996/freechain) — a lightweight Agent framework built on freegraph

## Contributing

- First read the `AGENTS.md` project constitution and development guidelines
- Follow `feat/fix/docs/chore` Conventional Commits and the three-tier branch workflow (auxiliary short branch → module branch → release integration branch → main)
- Before submitting, pass lint, typecheck, relevant unit tests, and E2E; do not make CI green by skipping or deleting tests
- When changing permissions, tools, storage, protocols, or cross-platform behavior, update `COMPAT.md`, tests, and `harness/` documentation together
- Do not copy source code, trademarks, or copyrighted materials from OpenCode / Cherry Studio / LangChain or other projects

## License

[MIT](LICENSE) © 2026 杨家成

[GitHub repository](https://github.com/yangjiacheng1996/freestudio)

![freestudio star history](docs/assets/star-history.svg)
