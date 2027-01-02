# freestudio

![freestudio · 飞球 logo](docs/assets/logo.svg)

> **freestudio · 軽量 React コーディングエージェント** —— ローカル LLM、コーディングツール、権限承認、ビジュアルデスクトップワークベンチを、軽量で監査可能、オフライン実行可能なアプリケーションにまとめます。

![freestudio badges](docs/assets/badges.svg)

[简体中文](README.md) · [繁體中文](README.zh-TW.md) · [English](README.en.md) · **日本語** · [한국어](README.ko.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md) · [Polski](README.pl.md) · [Nederlands](README.nl.md) · [Svenska](README.sv.md) · [Türkçe](README.tr.md) · [العربية](README.ar.md) · [فارسی](README.fa.md)

> **ステータス**：現在のプレビュー版は `0.2.2`（v1.0 ではありません）。Web と Electron デスクトップはコアコーディングループを完了し、OpenCode 2.6.7 `code` テンプレートの P1 機能への整合を達成しました。公式 Spec Kit コマンドに基づく SDD ワークフローと `1.3.0` 内蔵テンプレート System Prompt もサポートしています。

> **独立実装の声明**：freestudio は独立したオープンソースプロジェクトであり、OpenCode、Cherry Studio、LangChain / LangGraph などとの従属、許諾、提携関係はありません。OpenCode 2.6.7 は `code` テンプレートの機能参考ベースラインとしてのみ位置付けられ、Cherry Studio は UI 操作と情報アーキテクチャの参考対象にすぎません。freestudio のコード、UI、アイコン、ドキュメントはすべて独自実装です。機能差異はリポジトリルートの `COMPAT.md` を参照してください。

| 公開コミットメント | 意味 |
|---|---|
| **ローカル優先** | コアランタイムは `127.0.0.1` のみをリッスンします。セッション、設定、認証情報、Agent データはローカルの `~/.freestudio/` に保存され、外部データベース、ベクトルストア、クラウドコントロールプレーンに依存しません |
| **軽量・集中** | React コーディングエージェントだけに集中します。**RAG ナレッジベース、ベクトル検索、Embedding/Reranker 連携、ノート機能は提供しません**。CPU のみで動作します |
| **安全で制御可能** | ツール呼び出しは `action + resource + effect` で判定されます。デフォルトは失敗時拒否（fail-closed）です。不可逆操作はメインセッションで人間が承認する必要があります。認証情報は暗号化して保存し、ログはマスキングします |
| **オープンソース・自律** | MIT ライセンス。独自のオープンソースエコシステム freegraph / freechain（独立実装であり LangChain 製品ではありません）の上に構築されています |

## freestudio を選ぶ理由

- **本当にローカルでコーディングタスクを完了**：デフォルトの `code` テンプレートは、ファイルの読み書き/編集、ディレクトリおよび正規表現/キーワード検索、複数ファイルパッチ、フォアグラウンド/バックグラウンド Shell、Todo 計画、Subagent 委譲、Skills、Worktree、`AGENTS.md` プロジェクト指示の読み込みに対応しています。
- **Spec Kit SDD をネイティブに統合**：公式 `specify` CLI が生成する `speckit.*` コマンドプロンプトをそのまま使用し、`.specify/` スクリプト、テンプレート、プロジェクト constitution を初期化します。`/speckit.constitution`、`/speckit.specify`、`/speckit.plan`、`/speckit.tasks`、`/speckit.implement` などの完全なフローをサポートし、**公式コマンドの本文を書き換えません**。
- **個人開発者向けのフルワークベンチ**：Web と Electron は同じ React UI を共有し、モデルプロバイダーの GUI 設定、セッション管理、ツール承認、コンテキスト圧縮、タイムライン詳細レベル、5 段階タイムラインプリセット、内蔵 Chromium ブラウザをサポートします。4 つの内蔵テンプレートの System Prompt はすべて `1.3.0` にアップグレードされ、コーディングワークフロー、ツールポリシー、承認/安全境界、出力要件を明確にしています。
- **高リスク操作は常に人間が掌握**：ワークスペース外アクセス、機密ファイル、不可逆な削除/移動、動的 Shell、外部 MCP、書き込み/評価系ブラウザ操作などはデフォルトで人間の承認に回ります。「LLM による自動承認」はサポートしません。
- **プライベートモデルに親和的**：初回リリースは OpenAI-compatible プロトコルをサポートし、OpenAI、DeepSeek、Qwen、Kimi、vLLM、Ollama、LM Studio などのエンドポイントに接続できます。API Key は OS のセキュアストレージまたはローカル暗号化で保存されます。ローカル/リモート表示、リモート送信確認、`local_only`、fallback モデルチェーンをサポートします。
- **拡張可能だが重くない**：Agent プライベート Skills、カスタム `@tool` Python ツール（サンドボックス/信頼の 2 状態）、MCP（stdio / HTTP-SSE）、カスタム Subagent 設定ファイル、サブエージェントのバックグラウンドセッション、Git Worktree ツールを Agent ごとに個別設定できます。
- **透明で検証可能なプロセス**：プロジェクトは `AGENTS.md` プロジェクト憲法、`COMPAT.md` 機能マトリックス、`harness/` の調査/受け入れ/週報記録、Python + TypeScript + Playwright の多層テストを維持しています。

## できること

| 作りたいもの… | freestudio が提供するもの |
|---|---|
| ローカル個人コーディングアシスタント | デフォルトの `code` Agent：ファイル/検索/パッチ/Shell/Todo/Subagent/Skills/ブラウザ/Web ツール、ワークスペース分離、人間による承認 |
| 仕様駆動開発（SDD） | 公式 Spec Kit 統合：`.freestudio/commands/speckit.*.md`、`.specify/` スクリプト/テンプレート/constitution、スラッシュメニューと引数展開。ツール権限と人間による承認はそのまま維持 |
| プライベートまたは社内 LLM の接続 | OpenAI-compatible Provider の GUI 設定、接続テスト、モデル機能宣言、高度なサンプリングパラメータ、コンテキストと最大出力の設定、fallback チェーン |
| セキュリティ重視のタスク自動化 | 標準/厳格権限プリセット、順序付き例外ルール、内蔵ハードレッドライン、狭範囲の「常に許可」、不可逆操作の単回承認、監査イベント |
| マルチタスク/マルチセッション協調 | 同一 Agent の複数セッション、異なるセッションの並行実行、セッション内 Run の厳密な直列実行、実行中の steer/queue、キャンセル後の checkpoint 復元 |
| 定期タスク | 5 フィールド cron + タイムゾーン + メイン Agent/メインセッション + Prompt。見逃し通知、重複時の skip/queue、限定的なリトライ、失敗時の一時停止をサポート |
| デスクトップブラウザ自動化 | 内蔵 Chromium BrowserHost（パッケージ後はアプリ同梱 Electron を再利用）または Chrome MV3 拡張ブリッジ。タブ/スナップショット/検索/待機/評価/コンソール/ネットワーク/アップロード・ダウンロード/パフォーマンストレース |
| リアルタイムタイムラインとブラウザ | ツール呼び出しを実行中にリアルタイム表示；コンパクトモードは連続するツール呼び出しを展開可能な 1 行の要約に折りたたみます；`browser_open()` は引数なしで内蔵ブラウザウィンドウを直接開け、URL やワークスペースファイルも指定可能。デスクトップは現在の browser bridge を自動更新し、ポートや token の探索は不要です |
| オフィスおよび研究タスク | 内蔵 `office`、`research` テンプレートと拡張可能な Skills/カスタムツール |
| マルチクライアント展開 | 同一の runtime HTTP REST + SSE 契約を Web、Electron、CLI、モバイル向けレスポンシブ Web/PWA、VSCode WebView シンクライアントに提供 |

## アーキテクチャ概要

```mermaid
flowchart TB
    subgraph Client["クライアント（共有 React + TypeScript + Vite UI）"]
        WEB["Web ブラウザ"]
        DESK["Electron デスクトップシェル<br/>preload / 最小 IPC / sandbox"]
    end
    subgraph Runtime["ローカル Python Runtime（127.0.0.1 のみをリッスン）"]
        API["FastAPI + uvicorn<br/>REST + SSE（protocol v1）"]
        RUNNER["Agent Runner<br/>freechain create_agent + ミドルウェア"]
        POL["ツール権限ポリシー<br/>action + resource + effect"]
        CTX["コンテキスト管理<br/>ツール出力の切り詰め + ローリング要約"]
        STORE["SQLite（WAL）<br/>セッション / イベント / checkpoint / スナップショット"]
    end
    subgraph Upstream["上流オープンソースパッケージ（バージョン固定）"]
        FC["freechain==0.1.4"]
        FG["freegraph==0.0.7"]
    end
    subgraph Model["モデルと外部機能"]
        LLM["OpenAI-compatible Provider<br/>クラウドまたはローカルエンドポイント"]
        MCP["MCP Server<br/>stdio / HTTP-SSE"]
        BROWSER["Electron Chromium /<br/>Chrome 拡張ブリッジ"]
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

### リポジトリ構成

```text
apps/
  web/                  React + TypeScript(strict) + Vite フロントエンド（Web と Electron で共有）
  desktop/              Electron メインプロセス、preload、BrowserHost、Chrome 拡張ブリッジ
packages/
  core/                 Runtime API クライアントとフロントエンド/バックエンド型契約
  shared/               プロトコルバージョンと共有定数
  ui/                   共有 UI コンポーネント
runtime/                Python ローカルランタイム（FastAPI / Agent Runner / SQLite）
scripts/                自己完結 Python ランタイムのクロスプラットフォーム準備スクリプト
.freestudio/commands/   ワークスペース独自スラッシュコマンド（公式 Spec Kit 生成コマンドを含む）
.specify/               Spec Kit 共有スキャフォールディング（スクリプト / テンプレート / constitution / ワークフロー）
tests/e2e/              Playwright コアシナリオと P1 機能受け入れ
harness/                プロジェクト憲法、提案、調査レポート、受け入れ記録、週報（簡体字中国語）
```

**技術スタック**

- フロントエンド：React 19 + TypeScript strict + Vite + Zustand、ネイティブ CSS 変数デザインシステム
- デスクトップ：Electron 45 + electron-builder；`contextIsolation` / `sandbox` 有効、`nodeIntegration` 無効、最小限の preload IPC ホワイトリストのみ公開
- ランタイム：Python ≥ 3.11 + FastAPI + uvicorn + SQLite（標準ライブラリ `sqlite3`、WAL）
- エージェントコア：`freechain==0.1.4`（Agent Loop / ミドルウェア）+ `freegraph==0.0.7`（グラフランタイム / checkpoint / 中断復元）
- プロトコル：ローカル HTTP REST + SSE、イベントプロトコルはバージョン管理；フロントエンドは統一 API 契約のみで通信
- テスト：pytest、Vitest、Node test、Playwright；CI は Windows / macOS / Linux をカバー

## コア機能

### デフォルト `code` テンプレート（OpenCode 2.6.7 P1 に整合）

| カテゴリ | 機能 |
|---|---|
| ファイルとパッチ | `ls`、`read_file`（デフォルト 2000 行 / 50 KiB、モデルが vision 対応時は画像/PDF を読み取り）、`write_file`、`edit_file`、`delete_file`、`move_file`、`apply_patch`（追加/更新/削除/リネーム/アトミックコミット） |
| 検索 | `glob_search`（limit/hidden/timeout）、`grep_search`（正規表現/リテラル/大文字小文字/limit/timeout/隠しファイル/3 種類の出力モード） |
| Shell | `run_command`、`run_background_command`、`wait_background_command`；ワークスペース内 `workdir`、タイムアウト、バックグラウンド状態と出力のディスク保存；不可逆/動的コマンドは承認が必要 |
| 計画と対話 | `write_todos`、`ask_user_question`、チャット入力の `@` ファイル参照（`#L10-L20` 行範囲対応）、`!` Shell ショートカット、履歴に残らない `/btw` サイド質問、`Ctrl/Cmd+K` コマンドパレット；画像添付（最大 4 枚、1 枚 ≤ 5 MB、モデルの vision 有効が条件） |
| 仕様駆動（SDD） | ワークスペース `.freestudio/commands/*.md` のカスタムスラッシュコマンド（公式 Spec Kit `speckit.*` を含む）；`/` メニュー、`/help`、コマンドパレットに表示；frontmatter `description` を読み取り、`$ARGUMENTS` を通常のユーザーメッセージに展開し、既存のキュー/割り込みと権限承認を再利用 |
| 指示とコンテキスト | グローバル/ワークスペース/親ディレクトリチェーン `AGENTS.md`、`CLAUDE.md` フォールバック、Agent `instructions` のファイル/glob/`~/`/URL、ネストされたオンデマンド検出とホットリロード；コンテキスト予算、古いツール出力の切り詰め、ローリング要約、`/compact` |
| Skills とツール拡張 | Agent プライベート Skills（段階的開示、同梱ファイル例、`autoinvoke`/`disable-model-invocation`）、Agent プライベート `tools/*.py` カスタム `@tool`、MCP（stdio / HTTP-SSE） |
| サブエージェントとワークツリー | 内蔵 `general` / `explore` サブエージェントとカスタム Subagent 設定ファイル；バックグラウンド child session、報告/継続会話、並行数と深さの制限、承認をメインセッションへルーティング；`worktree_create/list/remove` とセッション移行 |
| Web とブラウザ | `web_fetch`（直接 HTTP + markdown/text/html）、`web_search`（DuckDuckGo/Brave/Tavily/SearXNG、API Key 暗号化、レート制限、無効化可能）；15 個のブラウザツールが複数タブ、スナップショット、検索、待機、評価、コンソール、ネットワーク、アップロード/ダウンロード、パフォーマンストレースをカバー |
| スナップショットと復元 | モデルステップごとのファイルスナップショット、独立した `/undo` / `/redo`（非 Git ワークスペース向け内部 blob バックエンドを含む）、編集再送信/Git スナップショットロールバック、checkpoint 再開 |

機能の項目別比較は `COMPAT.md` を参照してください。状態ラベルは `SAME` / `PARTIAL` / `STRICTER` / `DIFF` / `DEFERRED` です。

### 内蔵 Agent テンプレート

| テンプレート | バージョン | 位置付けとデフォルト System Prompt |
|---|---|---|
| `code` | `1.3.0` | デフォルトのコーディングエージェント：コアコーディングループ、ファイル/検索/パッチ/Shell/ブラウザ/Web/サブエージェント/Worktree；Prompt は確認してから変更すること、最小変更、ツール選択ポリシー、検証後の報告、信頼できない Web ページ/ツール出力、バイパスできない承認、Spec Kit `.specify/` ワークフローを重視 |
| `general` | `1.3.0` | 汎用タスクエージェント：日常的な Q&A、ツール呼び出し、タスク分解；Prompt は曖昧さの明確化、Todo 計画、事実確認、出力要約を重視 |
| `office` | `1.3.0` | オフィスエージェント：文書、表計算、プレゼンテーションなどのオフィスファイルタスク；Prompt は形式/対象者の確認、元ファイルの保護、生成後に再オープンできることを検証することを重視 |
| `research` | `1.3.0` | 研究エージェント：研究、計算、論文関連作業；Prompt は事実/仮説の区別、出典記録、計算手順の提示、引用を捏造しないことを重視 |

内蔵テンプレートは読み取り専用でバージョン番号を持ち、カスタムテンプレートとして fork するかデフォルト設定に復元できます。各 Agent は独立したモデル設定、システムプロンプト、Skills、カスタムツール、MCP、Subagents、デフォルトワークスペースを持ちます。Agent の System Prompt は閲覧、編集、バージョン履歴の保持が可能です（`{{workspace_path}}` などの変数とワンクリック復元に対応）。既存 Agent はテンプレートアップグレードで自動的に上書きされず、「テンプレートのデフォルト設定を復元」または新しい Agent の作成時にのみ `1.3.0` プロンプトが使われます。

### Spec Kit（SDD）統合

- GitHub Spec Kit 公式の `generic` 統合でプロジェクトを初期化し、公式コマンドプロンプトを `.freestudio/commands/` にそのまま生成します（`speckit.constitution`、`speckit.specify`、`speckit.clarify`、`speckit.plan`、`speckit.tasks`、`speckit.analyze`、`speckit.checklist`、`speckit.implement`、`speckit.converge`、`speckit.taskstoissues`）。**公式フローを書き換えたり削減したりしません**。
- `.specify/` は公式スクリプト（Python/Bash）、テンプレート、ワークフロー、プロジェクト constitution を提供します。freestudio リポジトリ内の `.specify/memory/constitution.md` はルートの `AGENTS.md` と一致を保ちます。
- 他のワークスペースで有効化：

```bash
specify init . --force --non-interactive \
  --integration generic \
  --script py \
  --integration-options="--commands-dir .freestudio/commands/"
```

- `/` を入力するとメニューから `/speckit.specify` などのコマンドを選んで引数を入力できます。runtime は現在のセッションワークスペース（外部ワークスペースと Git worktree を含む）からコマンドを読み込み、`$ARGUMENTS` を展開し、通常のユーザーメッセージとして既存のキュー/割り込み、リモートモデル確認、ツール承認フローに入ります。
- 現在の境界：Spec Kit コマンド frontmatter の `handoffs` UI ハンドオフボタン、および extensions の mandatory hook 自動実行は未統合です。ユーザーが次のコマンドを明示的に開始するか、メインセッションが権限承認に従って実行する必要があります。

### ツール権限と承認

- 統一モデル：`action + resource + effect`（`allow` / `ask` / `deny`）の順序付きルールで、**最後に一致したものが有効**；未一致または解析不能はデフォルト `ask`（fail-closed）
- 3 つのプリセット：**標準**（ワークスペース内の読み取り専用、可逆な書き込み、読み取り専用と証明できる Shell を自動許可）、**厳格**（読み取り専用以外は人間の承認が必要）、**フリーモード**（既定では無効。ツール権限ページでリスク警告と明示的な確認が必要。すべての承認ダイアログをキャンセルするが、ツール自体のファイル/ワークスペース制限は維持し、すべての呼び出しは引き続き監査されます）
- 内蔵のハードレッドラインは強化のみ可能で、プリセット、ユーザールール、承認記録で上書きできません：機密ファイル、ワークスペース外アクセス、不可逆操作、動的/解析不能な Shell コマンドなど（明示的なフリーモードの例外を除く）
- 不可逆操作には「常に許可」を提供せず、LLM による自動承認も不可；承認オプションは 1 回許可 / 常に許可（狭い resource pattern のみ）/ 拒否（明示的なフリーモードの例外を除く）
- Sub Agent は独立した権限モードを持たず、親セッションのプリセットとルールを継承；承認/質問はルートのメインセッションに統一ルーティング
- すべての権限判断は監査用の永続イベントログに記録され、認証情報を漏らしません
- デフォルトでは Plan/Build モード切り替えを設けず、作業と対話を 1 つの Agent に統合し、ツール権限ポリシーで機能境界を制御

### モデルとプライバシー

- 初回リリースプロトコル：**OpenAI-compatible**；GUI で Base URL、API Key、モデルリスト、コンテキスト長、最大出力、ツール呼び出し/ストリーミング/vision/推論機能、推論強度、高度なサンプリングパラメータ（デフォルト折りたたみ）を設定
- グローバルデフォルト、テンプレート推奨、Agent/サブエージェント/セッションレベルのモデル上書き、fallback モデルチェーンをサポート
- 各 Provider はローカル/リモートを明示；リモート Provider への初回送信は確認が必要で、Agent/プロバイダーごとに選択を記憶可能；Agent レベルの「ローカルモデルのみ許可」をサポート
- **Token 費用の見積もりと統計は提供しません**：ベンダーごとに tokenizer が異なり推定誤差が大きいため、実際の使用量は Provider コンソールで確認してください
- API Key / Header 認証情報は暗号化保存・マスキング；エクスポートした Agent パッケージに Provider 認証情報は含まれません

### ストレージ、復元、バックアップ

- ポインターファイル：`~/.freestudio.toml`（権限 `0600`、ストレージディレクトリ、インスタンス UUID、認証 token、runtime host/port、作成時刻を記録）
- デフォルトストレージディレクトリ：`~/.freestudio/`
  - `agents/<agent-id>/`：Agent プライベート設定、Skills、カスタムツール、Subagents、`default_workspace/`
  - `data/freestudio.db`：単一 SQLite メインデータベース（WAL、`agent_id` で論理分離）
  - `data/snapshots/`：ステップスナップショット manifest とコンテンツアドレス blob
  - `config/`、`logs/`、`cache/`、`tmp/`
- すべての永続構造は `schemaVersion` を持ち、アップグレード前に自動バックアップ；上位バージョンのデータベースはサイレントダウングレードを拒否
- ストレージディレクトリの切り替えをサポート（権限/空き容量チェック、実行中はブロック、同一ファイルシステムはアトミック移動、異なるファイルシステムはコピー検証、runtime を自動再起動）
- クリーンアップとログローテーション、認証情報の暗号化と監査、Agent 定義/完全移行 ZIP のインポート・エクスポートをサポート
- S3 互換ストレージと WebDAV リモートバックアップ/リストアをサポート（認証情報は暗号化、`logs/`、`cache/`、`tmp/` は除外）
- 設定ページで一元管理：モデル管理、Web と指示、ストレージセキュリティ（ストレージディレクトリ変更、クリーンアップとログセキュリティ、認証情報セキュリティ、同期とリモートバックアップ）

### 定期タスク

- Linux crontab の 5 フィールド `分 時 日 月 曜日` を厳守し、ローカルタイムゾーンまたは明示的なタイムゾーンをサポート
- 3 つ組の意味：`cron - メイン Agent ID（メインセッション）+ プロンプト`
- runtime 内蔵スケジューラは常駐；見逃したタスクは `missed` とマークし次回起動時に通知；skip/queue の重複ポリシー、限定的なリトライ、連続失敗時の一時停止、システム通知をサポート
- Sub Agent は定期タスクの作成やバインドを禁止（API 層とデータベース制約の両方で制限）

## クイックスタート

### 環境要件

- Node.js ≥ 24、pnpm 12.30.1（`corepack enable`）
- Python ≥ 3.11、uv
- Windows 10+ / macOS 12+ / 主要 Linux ディストリビューション、またはモダンブラウザ
- Electron デスクトップをビルドする場合は、対象プラットフォームの Electron 依存関係をインストール

### ローカル開発

```bash
# 1. フロントエンド依存関係をインストール
pnpm install

# 2. Python runtime の依存関係をインストール
cd runtime && uv sync

# 3. ローカル runtime を起動（デフォルトは 127.0.0.1:20001 をリッスン、ポート使用時は自動で +1）
uv run python -m freestudio_runtime serve --host 127.0.0.1 --port 20001

# 4. 別のターミナルで Web フロントエンド（Vite）を起動
pnpm --filter @freestudio/web dev
```

ターミナルに表示されたローカルアドレス（デフォルト `http://127.0.0.1:5173/`）を開きます。Web 開発モードは `~/.freestudio.toml` から runtime の接続情報を読み取ります。

Electron デスクトップ開発：

```bash
pnpm --filter @freestudio/web build
pnpm --filter @freestudio/desktop dev
```

### 初回利用

1. **設定 → モデル管理** を開き、プリセットを選択するか、カスタムの OpenAI-compatible Base URL、API Key、モデル情報を入力し、「接続テスト」をクリック
2. **エージェント** で Agent を作成し、テンプレート、モデル、ワークスペース（デフォルトワークスペースまたは外部ワークスペース）を選択
3. 新しいセッションを作成してタスクを入力；Agent はワークスペースの `AGENTS.md` を読み込み、必要に応じてツールを呼び出します
4. 高リスク操作ではセッション内に承認フォームが表示されます；**設定 → ストレージセキュリティ** で権限ポリシー、認証情報、ストレージ状態を確認できます
5. `/new`、`/stop`、`/compact`、`/model`、`/undo`、`/redo`、`/btw`、`/help` などの内蔵スラッシュコマンド、`@` ファイル参照、`!` Shell ショートカット、`Ctrl/Cmd+K` コマンドパレットをサポート
6. ワークスペースに `.freestudio/commands` が含まれる場合（たとえば上記の手順で Spec Kit を初期化した場合）、スラッシュメニューに `/speckit.*` などのコマンドが表示されます。`/speckit.specify 要件の説明` と入力すると SDD フローを開始できます

### ビルドとパッケージング

```bash
# フロントエンド + Electron デスクトップのビルド
pnpm build

# Linux：自己完結 Python runtime を準備してから deb / rpm をパッケージ
./scripts/prepare-linux-runtime.sh
pnpm --filter @freestudio/desktop package:linux

# Windows（PowerShell）
./scripts/prepare-windows-runtime.ps1
pnpm --filter @freestudio/desktop package:win

# macOS
./scripts/prepare-macos-runtime.sh
pnpm --filter @freestudio/desktop package:mac
```

パッケージ成果物は `apps/desktop/release/` にあります。デスクトップ版は自己完結 Python runtime と Electron Chromium を内蔵し、ユーザーのシステム Python に依存しません。パッケージ後の Electron ブラウザホストは `--freestudio-browser-host` でアプリ自身の Chromium を再利用して起動します。

### テストとコードチェック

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

# エンドツーエンド（実 runtime + ローカル偽モデル + Playwright）
pnpm test:e2e
```

## 明確な境界と非対象リスト

- **RAG / ベクトル検索 / Embedding / Reranker / ノート機能は提供しません**：コーディング検索は `grep`、正規表現、キーワード検索を優先します。低コストで高速、CPU で動作し、文書解析、チャンク分割、埋め込み、リランク、インデックス保守の複雑さを持ち込みません
- **Token 費用の統計と見積もりは提供しません**（条項 56）
- **複数人リアルタイム協調、公開プラグインマーケット、クラウドホスティングサービスは提供しません**
- **プロトタイプ段階では対象外**：Code Mode（`execute` JS サンドボックス）、OpenCode プラグインエコシステム互換、`generate_image`/動画生成などのマルチモーダル生成、企業向け管理ポリシー/MDM、完全なリモートペアリング/Console
- **プロトコル境界**：初回リリースは OpenAI-compatible のみ；Anthropic/Gemini ネイティブプロトコルは今後評価
- **プラットフォーム境界**：初回リリースは Web と Electron GUI に集中；CLI、モバイル向けレスポンシブ PWA、VSCode 拡張は今後のマイルストーンでサブセット機能として段階的に展開
- **Spec Kit 拡張境界**：公式コアコマンドと `.freestudio/commands` カスタムコマンドは統合済み；コマンド `handoffs` の UI ハンドオフボタンと extensions の mandatory hook 自動実行は未統合で、次のコマンドはユーザーが明示的に開始する必要があります
- **上流依存の原則**：freegraph / freechain は独立した上流リポジトリであり、バージョンを固定した依存として導入します。freestudio リポジトリ内で上流ソースコードを変更せず、問題は各上流で修正してバージョンをアップグレードします

## ロードマップ

- **完了済み**：v0.1 コアコーディングループ（Web + Electron GUI、Python runtime、デフォルト `code` テンプレート）；ストレージセキュリティ/同期バックアップ/定期タスク/Agent インポート・エクスポート；`0.2.2` で P1 機能整合、設定ページ統合、GitHub アイコン、パッケージ後の Chromium ホスト修正を完了；Spec Kit SDD 公式コマンド統合と 4 テンプレートの System Prompt `1.3.0` 更新
- **今後のマイルストーン**：CLI 公式クライアント、縦画面優先のモバイル向けレスポンシブ PWA、VSCode WebView シンクライアント、完全な 16 言語 README、中国語・英語ユーザードキュメント、テーマと国際化の改善、Windows/macOS/Linux 3 プラットフォームのリリース受け入れ
- **当面対象外（P2）**：Code Mode、プラグインマーケット/プラグイン runtime、画像/動画生成、企業向け管理ポリシー、完全なリモートペアリング/Console

## 関連ドキュメント

| ドキュメント | 内容 |
|---|---|
| `COMPAT.md` | freestudio `code` テンプレートと OpenCode 2.6.7 の機能項目別比較および状態マトリックス（Spec Kit 統合記録を含む） |
| `AGENTS.md` | プロジェクト憲法と開発ガイドライン（簡体字中国語） |
| `harness/reports/spec_kit_integration.md` | Spec Kit SDD 統合方式、コマンド展開メカニズム、System Prompt 制約、境界の説明 |
| `harness/reports/` | アーキテクチャ、ブラウザ、権限、ストレージ、パッケージング、テストなどの調査・受け入れレポート（簡体字中国語） |
| `harness/weekly/` | 週次の開発・受け入れログ（簡体字中国語） |
| [`LICENSE`](LICENSE) | MIT ライセンス |

関連オープンソースプロジェクト：

- [freegraph](https://github.com/yangjiacheng1996/freegraph/blob/main/README.en.md) — サードパーティ実行時依存ゼロのグラフランタイム（Graph Runtime）
- [freechain](https://github.com/yangjiacheng1996/freechain) — freegraph 上に構築された軽量 Agent フレームワーク

## コントリビューション

- まず `AGENTS.md` のプロジェクト憲法と開発ガイドラインを読む
- `feat/fix/docs/chore` の Conventional Commits と 3 層ブランチワークフロー（補助短ブランチ → モジュールブランチ → release 統合ブランチ → main）に従う
- 提出前に lint、typecheck、関連する単体テスト、E2E を通過させる；テストをスキップまたは削除して CI をグリーンにしてはならない
- 権限、ツール、ストレージ、プロトコル、クロスプラットフォーム挙動の変更時は `COMPAT.md`、テスト、`harness/` ドキュメントを同時に更新
- OpenCode / Cherry Studio / LangChain などのプロジェクトのソースコード、商標、著作権保護素材をコピーしない

## ライセンス

[MIT](LICENSE) © 2026 杨家成

[GitHub リポジトリ](https://github.com/yangjiacheng1996/freestudio)

![freestudio star history](docs/assets/star-history.svg)
