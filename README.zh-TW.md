# freestudio

![freestudio · 飞球 logo](docs/assets/logo.svg)

> **freestudio · 輕量級 React 程式設計智慧代理** —— 將本機大型語言模型、程式碼工具、權限核准與視覺化桌面工作台，裝進一個輕量、可稽核、可離線執行的應用程式。

![freestudio badges](docs/assets/badges.svg)

[简体中文](README.md) · **繁體中文** · [English](README.en.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md) · [Polski](README.pl.md) · [Nederlands](README.nl.md) · [Svenska](README.sv.md) · [Türkçe](README.tr.md) · [العربية](README.ar.md) · [فارسی](README.fa.md)

> **狀態**：目前預覽版本為 `0.3.0`（不是 v1.0）；Web 端與 Electron 桌面端已打通核心程式碼流程，完成對 OpenCode 2.6.7 `code` 模板 P1 能力的對齊，並支援基於官方 Spec Kit 命令的 SDD 工作流程與 `1.3.0` 內建模板 System Prompt。

> **獨立實作聲明**：freestudio 是獨立開源專案，與 OpenCode、Cherry Studio、LangChain / LangGraph 等沒有隸屬、授權或合作關係。OpenCode 2.6.7 僅作為 `code` 模板的能力參考基準；Cherry Studio 僅作為 UI 互動與資訊架構的參考對象；freestudio 的程式碼、介面、圖示與文件均為自有實作。能力差異以儲存庫根目錄 `COMPAT.md` 為準。

| 公開承諾 | 涵義 |
|---|---|
| **本機優先** | 核心執行階段僅監聽 `127.0.0.1`；工作階段、設定、憑證與 Agent 資料儲存在本機 `~/.freestudio/`，不依賴外部資料庫、向量資料庫或雲端控制平面 |
| **輕量專注** | 只專注於 React 程式設計智慧代理；**不提供 RAG 知識庫、向量檢索、Embedding/Reranker 接入與筆記功能**；僅需 CPU 即可執行 |
| **安全可控** | 工具呼叫依 `action + resource + effect` 判定；預設失敗關閉（fail-closed）；不可逆操作必須由人類在主工作階段核准；憑證加密儲存、日誌脫敏 |
| **開源自主** | MIT 授權；基於自有開源生態系 freegraph / freechain（獨立實作，非 LangChain 產品）建構 |

## 為什麼選擇 freestudio

- **真正在本機完成程式設計任務**：預設 `code` 模板涵蓋檔案讀寫/編輯、目錄與正規表達式/關鍵字搜尋、多檔案修補、前景/背景 Shell、Todo 規劃、Subagent 委派、Skills、Worktree 與 `AGENTS.md` 專案指令載入。
- **原生整合 Spec Kit SDD**：直接使用官方 `specify` CLI 產生的 `speckit.*` 命令提示詞，初始化 `.specify/` 腳本、模板與專案章程；支援 `/speckit.constitution`、`/speckit.specify`、`/speckit.plan`、`/speckit.tasks`、`/speckit.implement` 等完整流程，**不重寫官方命令內文**。
- **為個人開發者打造的完整工作台**：Web 與 Electron 共用同一套 React UI，支援模型供應商 GUI 設定、工作階段管理、工具核准、上下文壓縮、時間軸詳情分級、五段時間軸預設與內建 Chromium 瀏覽器；四套內建模板的 System Prompt 均已升級至 `1.3.0`，明確規範程式設計工作流程、工具策略、核准/安全邊界與輸出要求。
- **人類始終掌握高風險操作**：工作區越界、敏感檔案、不可逆刪除/移動、動態 Shell、外部 MCP、寫入/求值類瀏覽器動作等預設進入人工核准；不支援「大型語言模型自動核准」。
- **私有模型友善**：首發支援 OpenAI-compatible 協定，可接入 OpenAI、DeepSeek、Qwen、Kimi、vLLM、Ollama、LM Studio 等端點；API Key 經系統安全儲存或本機加密儲存；支援本機/遠端標記、遠端傳送確認、`local_only` 與 fallback 模型鏈。
- **可擴充但不笨重**：Agent 私有 Skills、自訂 `@tool` Python 工具（沙箱/可信雙態）、MCP（stdio / HTTP-SSE）、自訂 Subagent 設定檔、子智慧代理背景工作階段與 Git Worktree 工具，皆可依 Agent 個別設定。
- **過程透明、可驗證**：專案維護 `AGENTS.md` 專案憲法、`COMPAT.md` 能力矩陣、`harness/` 研究/驗收/週報紀錄，以及 Python + TypeScript + Playwright 多層測試。

## 你能用它做什麼

| 你想建構… | freestudio 提供 |
|---|---|
| 本機個人程式設計助手 | 預設 `code` Agent：檔案/搜尋/修補/Shell/Todo/Subagent/Skills/瀏覽器/網路工具，工作區隔離與人工核准 |
| 規格驅動開發（SDD） | 官方 Spec Kit 整合：`.freestudio/commands/speckit.*.md`、`.specify/` 腳本/模板/章程、斜線選單與參數展開，工具權限與人工核准維持不變 |
| 連接私有或內部大型語言模型 | OpenAI-compatible Provider GUI 設定、連線測試、模型能力宣告、進階取樣參數、上下文與最大輸出設定、fallback 鏈 |
| 安全敏感任務自動化 | 標準/嚴格權限預設、有序例外規則、內建硬性紅線、窄範圍「總是允許」、不可逆操作單次核准、稽核事件 |
| 多任務/多工作階段協作 | 同一 Agent 多工作階段、不同工作階段並行、工作階段內 Run 嚴格串行、執行中 steer/queue、取消後 checkpoint 復原 |
| 排程任務 | 五段式 cron + 時區 + 主 Agent/主工作階段 + Prompt；支援錯過任務提示、重疊 skip/queue、有限重試與失敗暫停 |
| 桌面瀏覽器自動化 | 內建 Chromium BrowserHost（打包後重用應用程式自帶 Electron）或 Chrome MV3 擴充功能橋接；分頁/快照/尋找/等待/求值/主控台/網路/上傳下載/效能 trace |
| 即時時間軸與瀏覽器 | 工具呼叫在執行過程中即時顯示；緊湊模式將連續工具呼叫折疊為一行可展開摘要；`browser_open()` 無參數可直接開啟內建瀏覽器視窗，也可傳入 URL 或工作區檔案，桌面端自動重新整理目前瀏覽器 bridge，無須模型探測連接埠或 token |
| 辦公與研究任務 | 內建 `office`、`research` 模板與可擴充 Skills/自訂工具 |
| 多端演進 | 同一 runtime HTTP REST + SSE 契約面向 Web、Electron、CLI、行動端響應式 Web/PWA 與 VSCode WebView 瘦用戶端 |

## 架構一覽

```mermaid
flowchart TB
    subgraph Client["用戶端（共用 React + TypeScript + Vite UI）"]
        WEB["Web 瀏覽器"]
        DESK["Electron 桌面殼層<br/>preload / 最小 IPC / sandbox"]
    end
    subgraph Runtime["本機 Python Runtime（僅監聽 127.0.0.1）"]
        API["FastAPI + uvicorn<br/>REST + SSE（protocol v1）"]
        RUNNER["Agent Runner<br/>freechain create_agent + 中介層"]
        POL["工具權限策略<br/>action + resource + effect"]
        CTX["上下文管理<br/>工具輸出裁剪 + 滾動摘要"]
        STORE["SQLite（WAL）<br/>工作階段 / 事件 / checkpoint / 快照"]
    end
    subgraph Upstream["上游開源套件（版本鎖定）"]
        FC["freechain==0.1.4"]
        FG["freegraph==0.0.7"]
    end
    subgraph Model["模型與外部能力"]
        LLM["OpenAI-compatible Provider<br/>雲端或本機端點"]
        MCP["MCP Server<br/>stdio / HTTP-SSE"]
        BROWSER["Electron Chromium /<br/>Chrome 擴充功能橋接"]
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

### 儲存庫結構

```text
apps/
  web/                  React + TypeScript(strict) + Vite 前端（Web 與 Electron 共用）
  desktop/              Electron 主程序、preload、BrowserHost、Chrome 擴充功能橋接
packages/
  core/                 Runtime API 用戶端與前後端型別契約
  shared/               協定版本與共用常數
  ui/                   共用 UI 元件
runtime/                Python 本機執行階段（FastAPI / Agent Runner / SQLite）
scripts/                自包含 Python 執行階段的跨平台準備腳本
.freestudio/commands/   工作區自訂斜線命令（含官方 Spec Kit 產生命令）
.specify/               Spec Kit 共用腳手架（腳本 / 模板 / 章程 / 工作流程）
tests/e2e/              Playwright 核心情境與 P1 能力驗收
harness/                專案憲法、提案、研究報告、驗收紀錄與週報（簡體中文）
```

**技術堆疊**

- 前端：React 19 + TypeScript strict + Vite + Zustand，原生 CSS 變數設計系統
- 桌面：Electron 45 + electron-builder；`contextIsolation` / `sandbox` 開啟、`nodeIntegration` 關閉、僅暴露最小 preload IPC 白名單
- 執行階段：Python ≥ 3.11 + FastAPI + uvicorn + SQLite（標準函式庫 `sqlite3`，WAL）
- 智慧代理核心：`freechain==0.1.4`（Agent Loop / 中介層）+ `freegraph==0.0.7`（圖執行階段 / checkpoint / 中斷復原）
- 協定：本機 HTTP REST + SSE，事件協定版本化；前端僅透過統一 API 契約通訊
- 測試：pytest、Vitest、Node test、Playwright；CI 涵蓋 Windows / macOS / Linux

## 核心能力

### 預設 `code` 模板（對齊 OpenCode 2.6.7 P1）

| 類別 | 能力 |
|---|---|
| 檔案與修補 | `ls`、`read_file`（預設 2000 行 / 50 KiB，模型支援視覺時讀取圖片/PDF）、`write_file`、`edit_file`、`delete_file`、`move_file`、`apply_patch`（新增/更新/刪除/重新命名/原子提交） |
| 搜尋 | `glob_search`（limit/hidden/timeout）、`grep_search`（正規表達式/字面值/大小寫/limit/timeout/隱藏檔案/三種輸出模式） |
| Shell | `run_command`、`run_background_command`、`wait_background_command`；工作區內 `workdir`、逾時、背景狀態與輸出寫入磁碟；不可逆/動態命令需核准 |
| 規劃與互動 | `write_todos`、`ask_user_question`、對話輸入 `@` 檔案參照（支援 `#L10-L20` 行範圍）、`!` Shell 快捷命令、`/btw` 不寫入歷史的側問、`Ctrl/Cmd+K` 命令面板；圖片附件（最多 4 張、單張 ≤ 5 MB，需模型啟用視覺） |
| 規格驅動（SDD） | 工作區 `.freestudio/commands/*.md` 自訂斜線命令（含官方 Spec Kit `speckit.*`）；`/` 選單、`/help` 與命令面板可見；讀取 frontmatter `description`，將 `$ARGUMENTS` 展開為一般使用者訊息並沿用既有佇列/插隊與權限核准 |
| 指令與上下文 | 全域/工作區/上層目錄鏈 `AGENTS.md`、`CLAUDE.md` 備援、Agent `instructions` 檔案/glob/`~/`/URL、巢狀按需探索與熱更新；上下文預算、舊工具輸出裁剪、滾動摘要與 `/compact` |
| Skills 與工具擴充 | Agent 私有 Skills（漸進式揭露、附帶檔案範例、`autoinvoke`/`disable-model-invocation`）、Agent 私有 `tools/*.py` 自訂 `@tool`、MCP（stdio / HTTP-SSE） |
| 子智慧代理與工作樹 | 內建 `general` / `explore` 子智慧代理與自訂 Subagent 設定檔；背景 child session、回報/續聊、並行與深度限制、核准路由至主工作階段；`worktree_create/list/remove` 與工作階段遷移 |
| 網路與瀏覽器 | `web_fetch`（直接 HTTP + markdown/text/html）、`web_search`（DuckDuckGo/Brave/Tavily/SearXNG，API Key 加密、限流、可停用）；15 個瀏覽器工具涵蓋多分頁、快照、尋找、等待、求值、主控台、網路、上傳/下載與效能 trace |
| 快照與復原 | 每個模型步驟的檔案快照、獨立 `/undo` / `/redo`（含非 Git 工作區內部 blob 後端）、編輯重送/Git 快照還原、checkpoint 斷點續跑 |

能力逐項對照見 `COMPAT.md`；狀態標註為 `SAME` / `PARTIAL` / `STRICTER` / `DIFF` / `DEFERRED`。

### 內建 Agent 模板

| 模板 | 版本 | 定位與預設 System Prompt |
|---|---|---|
| `code` | `1.3.0` | 預設程式設計智慧代理：核心程式設計流程、檔案/搜尋/修補/Shell/瀏覽器/網路/子智慧代理/Worktree；Prompt 強調先檢查再修改、最小變更、工具選擇策略、驗證後回報、不可信網頁/工具輸出、核准不可繞過與 Spec Kit `.specify/` 工作流程 |
| `general` | `1.3.0` | 通用任務智慧代理：日常問答、工具呼叫與任務拆解；Prompt 強調釐清歧義、Todo 規劃、事實查核與輸出摘要 |
| `office` | `1.3.0` | 辦公智慧代理：文件、試算表、簡報等辦公檔案任務；Prompt 強調確認格式/受眾、保護原始檔案、產生後驗證可重新開啟 |
| `research` | `1.3.0` | 科學研究智慧代理：科研、計算與論文相關工作；Prompt 強調區分事實/假設、記錄來源、展示計算步驟、不編造引用 |

內建模板為唯讀且附版本號，可 fork 為自訂模板或還原預設設定；每個 Agent 擁有獨立的模型設定、系統提示詞、Skills、自訂工具、MCP、Subagents 與預設工作區。Agent 的 System Prompt 可檢視、編輯並保留版本歷史（支援 `{{workspace_path}}` 等變數與一鍵還原）；既有 Agent 不會被模板升級自動覆蓋，需「還原模板預設設定」或新建 Agent 才會使用 `1.3.0` 提示詞。

### Spec Kit（SDD）適配

- 使用 GitHub Spec Kit 官方 `generic` 整合初始化專案，官方命令提示詞原樣產生至 `.freestudio/commands/`（`speckit.constitution`、`speckit.specify`、`speckit.clarify`、`speckit.plan`、`speckit.tasks`、`speckit.analyze`、`speckit.checklist`、`speckit.implement`、`speckit.converge`、`speckit.taskstoissues`），**不重寫或裁剪官方流程**。
- `.specify/` 提供官方腳本（Python/Bash）、模板、工作流程與專案章程；freestudio 儲存庫內的 `.specify/memory/constitution.md` 與根目錄 `AGENTS.md` 保持一致。
- 在其他工作區啟用：

```bash
specify init . --force --non-interactive \
  --integration generic \
  --script py \
  --integration-options="--commands-dir .freestudio/commands/"
```

- 輸入 `/` 可從選單選擇 `/speckit.specify` 等命令並輸入參數；runtime 依目前工作階段工作區（含外部工作區與 Git worktree）載入命令並展開 `$ARGUMENTS`，隨後作為一般使用者訊息進入既有佇列/插隊、遠端模型確認與工具核准流程。
- 目前邊界：Spec Kit 命令 frontmatter 的 `handoffs` UI 交接按鈕，以及 extensions 的 mandatory hook 自動執行尚未接入；需要使用者明確發起下一步命令，或由主工作階段依權限核准執行。

### 工具權限與核准

- 統一模型：`action + resource + effect`（`allow` / `ask` / `deny`）有序規則，**最後符合者生效**；未符合或無法解析預設 `ask`（失敗關閉）
- 三種預設：**標準**（工作區內唯讀、可逆寫入、可證明唯讀 Shell 自動允許）、**嚴格**（除唯讀外需人工核准）與**自由模式**（預設關閉，須在工具權限頁完成風險提示與二次確認；取消全部核准彈窗，但保留工具自身的檔案/工作區限制，所有呼叫仍記錄稽核事件）
- 內建硬性紅線只可收緊，不能被預設、使用者規則或核准紀錄覆蓋：敏感檔案、工作區越界、不可逆操作、動態/無法解析的 Shell 命令等（自由模式的顯式例外除外）
- 不可逆操作不提供「總是允許」，且不能由大型語言模型自動核准；核准選項為允許一次 / 總是允許（僅窄 resource pattern）/ 拒絕（自由模式的顯式例外除外）
- Sub Agent 不設獨立權限模式，繼承父工作階段預設與規則；核准/提問統一路由至根主工作階段
- 每次權限決策寫入持久事件日誌，用於稽核且不洩露憑證
- 預設不設 Plan/Build 模式開關；工作與對話統一在一個 Agent 中，透過工具權限策略控制能力邊界

### 模型與隱私

- 首發協定：**OpenAI-compatible**；GUI 設定 Base URL、API Key、模型列表、上下文長度、最大輸出、工具呼叫/串流/視覺/推理能力、思考強度與進階取樣參數（預設摺疊）
- 支援全域預設、模板推薦、Agent/子智慧代理/工作階段級模型覆寫與 fallback 模型鏈
- 每個 Provider 明確標註本機/遠端；首次傳送至遠端 Provider 需確認，可依 Agent/供應商記住選擇；支援 Agent 級「僅允許本機模型」
- **不提供 Token 費用估算與統計**：不同廠商 tokenizer 不一致，估算誤差大；請前往 Provider 主控台檢視實際用量
- API Key / Header 憑證加密儲存並脫敏；匯出的 Agent 套件不包含 Provider 憑證

### 儲存、復原與備份

- 指標檔案：`~/.freestudio.toml`（權限 `0600`，記錄儲存目錄、執行個體 UUID、認證 token、runtime host/port 與建立時間）
- 預設儲存目錄：`~/.freestudio/`
  - `agents/<agent-id>/`：Agent 私有設定、Skills、自訂工具、Subagents、`default_workspace/`
  - `data/freestudio.db`：單一 SQLite 主資料庫（WAL，依 `agent_id` 邏輯隔離）
  - `data/snapshots/`：步驟快照 manifest 與內容定址 blob
  - `config/`、`logs/`、`cache/`、`tmp/`
- 所有持久化結構帶 `schemaVersion`，升級前自動備份；高版本資料庫拒絕靜默降級
- 支援儲存目錄切換（權限/空間檢查、執行中攔截、同檔案系統原子移動或跨檔案系統複製驗證、自動重新啟動 runtime）
- 支援清理與日誌輪轉、憑證加密與稽核、Agent 定義/完整遷移 ZIP 匯入匯出
- 支援 S3 相容儲存與 WebDAV 遠端備份/還原（憑證加密，排除 `logs/`、`cache/`、`tmp/`）
- 在設定頁統一管理：模型管理、網路與指令、儲存安全（儲存目錄變更、清理與日誌安全、憑證安全、同步與遠端備份）

### 排程任務

- 嚴格採用 Linux crontab 五段式 `分 時 日 月 星期`，支援本機時區或明確時區
- 三元組語意：`cron - 主 Agent ID（主工作階段）+ 提示詞`
- runtime 內建排程器常駐；錯過的任務標記 `missed` 並在下次啟動提示；支援 skip/queue 重疊策略、有限重試、連續失敗暫停與系統通知
- Sub Agent 禁止建立或綁定排程任務（API 層與資料庫約束同時限制）

## 快速上手

### 環境需求

- Node.js ≥ 24，pnpm 12.30.1（`corepack enable`）
- Python ≥ 3.11，uv
- Windows 10+ / macOS 12+ / Linux 主流發行版，或現代瀏覽器
- 如需建置 Electron 桌面端，需安裝對應平台 Electron 相依套件

### 本機開發

```bash
# 1. 安裝前端相依套件
pnpm install

# 2. 安裝 Python runtime 相依套件
cd runtime && uv sync

# 3. 啟動本機 runtime（預設監聽 127.0.0.1:20001，連接埠被占用時自動 +1）
uv run python -m freestudio_runtime serve --host 127.0.0.1 --port 20001

# 4. 另一個終端機啟動 Web 前端（Vite）
pnpm --filter @freestudio/web dev
```

開啟終端機提示的本機位址（預設 `http://127.0.0.1:5173/`）。Web 開發模式從 `~/.freestudio.toml` 讀取 runtime 連線資訊。

Electron 桌面端開發：

```bash
pnpm --filter @freestudio/web build
pnpm --filter @freestudio/desktop dev
```

### 首次使用

1. 開啟 **設定 → 模型管理**，選擇預設或填寫自訂 OpenAI-compatible Base URL、API Key 與模型資訊，點擊「測試連線」
2. 在 **智慧代理** 中建立 Agent，選擇模板、模型與工作區（預設工作區或外部工作區）
3. 新建工作階段並輸入任務；Agent 會讀取工作區 `AGENTS.md` 並按需呼叫工具
4. 高風險操作會在工作階段中彈出核准表單；可在 **設定 → 儲存安全** 檢視權限策略、憑證與儲存狀態
5. 支援 `/new`、`/stop`、`/compact`、`/model`、`/undo`、`/redo`、`/btw`、`/help` 等內建斜線命令，以及 `@` 檔案參照、`!` Shell 快捷命令和 `Ctrl/Cmd+K` 命令面板
6. 如果工作區包含 `.freestudio/commands`（例如依上文初始化了 Spec Kit），斜線選單會顯示 `/speckit.*` 等命令；輸入 `/speckit.specify 需求描述` 即可開始 SDD 流程

### 建置與打包

```bash
# 前端 + Electron 桌面端建置
pnpm build

# Linux：準備自包含 Python runtime，再打包 deb / rpm
./scripts/prepare-linux-runtime.sh
pnpm --filter @freestudio/desktop package:linux

# Windows（PowerShell）
./scripts/prepare-windows-runtime.ps1
pnpm --filter @freestudio/desktop package:win

# macOS
./scripts/prepare-macos-runtime.sh
pnpm --filter @freestudio/desktop package:mac
```

打包產物位於 `apps/desktop/release/`；桌面端內建自包含 Python runtime 與 Electron Chromium，不依賴使用者系統 Python。打包後的 Electron 瀏覽器宿主透過 `--freestudio-browser-host` 重用應用程式自身 Chromium 啟動。

### 測試與程式碼檢查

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

# 端對端（真實 runtime + 本機假模型 + Playwright）
pnpm test:e2e
```

## 明確邊界與不做清單

- **不做 RAG / 向量檢索 / Embedding / Reranker / 筆記功能**：程式設計搜尋優先使用 `grep`、正規表達式與關鍵字搜尋；這些方式低成本、速度快、CPU 可執行，不引入文件解析、分塊、嵌入、重排與索引維護的複雜度
- **不做 Token 費用統計與估算**（條款 56）
- **不做多人即時協作、公開外掛市集、雲端託管服務**
- **原型階段不做**：Code Mode（`execute` JS 沙箱）、OpenCode 外掛生態相容、`generate_image`/影片生成等多模態生成、企業託管策略/MDM、完整遠端配對/Console
- **協定邊界**：首發僅 OpenAI-compatible；Anthropic/Gemini 原生協定後續再評估
- **平台邊界**：首發聚焦 Web 與 Electron GUI；CLI、行動端響應式 PWA、VSCode 外掛作為後續里程碑按子集能力推進
- **Spec Kit 擴充邊界**：已適配官方核心命令與 `.freestudio/commands` 自訂命令；命令 `handoffs` 的 UI 交接按鈕與 extensions 的 mandatory hook 自動執行尚未接入，下一步命令需由使用者明確發起
- **上游相依原則**：freegraph / freechain 是獨立上游儲存庫，透過鎖定版本相依引入；不在 freestudio 儲存庫內修改上游原始碼，發現問題回到各自上游修復並升級版本

## 路線圖

- **已完成**：v0.1 核心流程（Web + Electron GUI、Python runtime、預設 `code` 模板）；儲存安全/同步備份/排程任務/Agent 匯入匯出；`0.3.0` 完成 P1 能力對齊、設定頁整合、GitHub 圖示與打包後 Chromium 宿主修復；Spec Kit SDD 官方命令適配與四套模板 System Prompt `1.3.0` 更新
- **後續里程碑**：CLI 官方用戶端、直向優先行動端響應式 PWA、VSCode WebView 瘦用戶端、完整 16 語言 README、中英文使用者文件、主題與國際化完善、Windows/macOS/Linux 三平台發布驗收
- **暫不做（P2）**：Code Mode、外掛市集/外掛 runtime、圖片/影片生成、企業託管策略、完整遠端配對/Console

## 相關文件

| 文件 | 內容 |
|---|---|
| `COMPAT.md` | freestudio `code` 模板與 OpenCode 2.6.7 能力逐項對照及狀態矩陣（含 Spec Kit 適配紀錄） |
| `AGENTS.md` | 專案憲法與開發準則（簡體中文） |
| `harness/reports/spec_kit_integration.md` | Spec Kit SDD 適配方案、命令展開機制、System Prompt 約束與邊界說明 |
| `harness/reports/` | 架構、瀏覽器、權限、儲存、打包、測試等研究與驗收報告（簡體中文） |
| `harness/weekly/` | 每週開發與驗收流水（簡體中文） |
| [`LICENSE`](LICENSE) | MIT 授權 |

相關開源專案：

- [freegraph](https://github.com/yangjiacheng1996/freegraph/blob/main/README.en.md) — 零第三方執行階段相依的圖執行階段（Graph Runtime）
- [freechain](https://github.com/yangjiacheng1996/freechain) — 建構於 freegraph 之上的輕量 Agent 框架

## 參與貢獻

- 先閱讀 `AGENTS.md` 專案憲法與開發準則
- 遵循 `feat/fix/docs/chore` 約定式提交與三層分支工作流程（輔助短分支 → 模組分支 → release 集成分支 → main）
- 提交前通過 lint、typecheck、相關單元測試與 E2E；不得透過跳過或刪除測試讓 CI 變綠
- 涉及權限、工具、儲存、協定或跨平台行為變更時同步更新 `COMPAT.md`、測試與 `harness/` 文件
- 不複製 OpenCode / Cherry Studio / LangChain 等專案的原始碼、商標或受著作權保護素材

## 授權

[MIT](LICENSE) © 2026 杨家成

[GitHub 儲存庫](https://github.com/yangjiacheng1996/freestudio)

![freestudio star history](docs/assets/star-history.svg)
