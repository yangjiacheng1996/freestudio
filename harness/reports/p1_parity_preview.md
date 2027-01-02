# freestudio code 模板 P1 对齐与预览版报告

- 日期：2027-01-02
- 预览版本：`0.2.0-preview.2`
- 基线：`release/v0.1`（`5ce27ec`）
- 分支：`feat/code-template-p1`
- 对照基线：OpenCode 2.6.7（宪法条款 4 / 72）
- 对照清单：根目录 `COMPAT.md`

## 1. 范围与结果

按人类要求暂不实现 COMPAT 中的 P2 项，P1 10 项能力全部对齐：

1. **文件工具增强**：`read_file` 默认 2000 行 / 50 KiB、offset/limit、PNG/JPEG/GIF/WebP/PDF（模型声明 vision 时返回多模态内容块，20 MiB 上限）；`glob_search` 增加 `limit/hidden/timeout`；`grep_search` 增加 `literal/case_sensitive/limit/timeout/hidden`；`apply_patch` 支持新增（`/dev/null`）、删除、重命名、纯插入 hunk，全量校验后原子提交；删除/重命名补丁标记不可逆并强制人工审批。
2. **写后格式化**：Agent 配置支持 `formatter.command`（UI 在编辑 Agent 基础配置中可填写，支持 `{files}` 占位符），`write_file`/`edit_file`/`apply_patch` 成功后执行并反馈结果；格式化失败不掩盖写入成功。
3. **Shell 增强**：`run_command`/`run_background_command` 支持工作区内 `workdir`；超长输出截断并保存全文到 `tmp/tool-output/`；后台命令记录状态 JSON，runtime 重启后标记 `interrupted` 并在会话中提示，不自动恢复；正常退出时清理子进程组。
4. **联网能力**：`web_fetch` 改为标准库直接 HTTP(S)，支持 `markdown/text/html` 与超时/字节/字符上限，不再依赖浏览器；`web_search` 抽象 Provider（DuckDuckGo/Brave/Tavily/SearXNG），凭证加密脱敏、每分钟限流、结果数/超时与禁用开关；离线环境不影响应用和其他工具使用。
5. **指令加载**：新增 `ProjectInstructionsMiddleware`，支持全局 `config/AGENTS.md`（及 `~/.config/freestudio/AGENTS.md`）、工作区到上层目录链 `AGENTS.md`、缺失时回退同目录 `CLAUDE.md`、Agent `instructions` 列表（文件/glob/`~/`/HTTP(S) URL）、按最近工具访问路径发现嵌套 `AGENTS.md`/`CLAUDE.md`，每次模型调用重新读取实现热重载。
6. **输入体验**：`@` 工作区文件自动补全并支持 `#L10-L20`/`:10-20` 行范围展开为只读 `<file-reference>`（敏感文件不自动读取）；`!` Shell 快捷命令直接提交并写入时间轴；`/btw` 侧问不写入消息/事件历史；新增 `Ctrl/Cmd+K` 命令面板与 `+` 菜单入口。
7. **撤销/快照**：新增 `StepSnapshotMiddleware` 与 `StepSnapshotManager`，在每次模型调用前拍摄按步骤文件快照（内容寻址 blob 存储于 `data/snapshots/`，跳过 >2 MiB 文件及缓存目录，支持非 Git 工作区）；独立 `/undo` `/redo` 命令与 API，新步骤清空 redo 分支；原用户消息级编辑重发/撤销仍保留 Git 快照语义。
8. **浏览器工具**：新增 `browser_tabs`（list/new/select/close）、`browser_find`、`browser_wait_for`、`browser_evaluate`、`browser_console`、`browser_network`、`browser_upload`、`browser_download`、`browser_trace`；同步扩展 Chrome MV3 桥接与 Electron BrowserHost 多标签实现；只读检查默认允许，写/求值动作按权限审批。
9. **Skills**：支持 `autoinvoke`、`disable-model-invocation` 等 frontmatter 元数据（兼容嵌套 `metadata.opencode.*`）；`load_skill` 列出最多 10 个附带文件样例；内置 `code-workspace-guide` 携带 `reference/checklist.md` 示例；保持 Agent 私有与热更新。
10. **Subagent/Worktree**：支持 Agent 私有 `subagents/` 目录独立 `.md`/`.json` 子智能体配置文件导入/删除/导出；新增 `worktree_list`/`worktree_create`/`worktree_remove` 工具命名空间、Worktree 管理弹窗、会话迁移到受管 Git worktree 或迁回主工作区（运行中禁止，移除需确认，工具删除不可逆）。

数据库 schemaVersion 由 8 升至 9，新增 `file_snapshots` 与 `worktrees` 表；Agent 导出/导入白名单同步允许 `agent/subagents/`。

## 2. 测试与验证

### 自动化

- Python：`ruff check`、`ruff format --check` 通过；`pytest` **156 passed**（新增 `runtime/tests/test_p1_parity.py` 9 项专项测试，覆盖文件工具/补丁/搜索/formatter、Shell workdir/输出/后台状态、直接 HTTP 抓取与加密搜索设置、指令热更新/嵌套/CLAUDE/URL、Skills 元数据/附带文件、Subagent 配置导入、步骤快照/undo/redo、@ 引用、! shell、/btw、Worktree 创建/迁移/移除及浏览器工具清单）。
- JS/TS：`pnpm lint`、`pnpm typecheck`、`pnpm lint:e2e`、`pnpm typecheck:e2e`、`pnpm test`（core 16 + web 39 + desktop 15 passed）、`pnpm build` 全部通过。
- Playwright E2E：`pnpm test:e2e` **6 passed**（原 4 项核心场景 + 新增 `tests/e2e/p1.spec.ts` 的联网设置/全局 AGENTS.md、`!` Shell、`@` 文件菜单与命令面板 2 项）。
- Electron BrowserHost 真机验证（DISPLAY=:0，独立 loopback 宿主）：依次验证 ensure/open/wait/snapshot/find/evaluate/console/network/type/click/upload/download/trace start-stop/tabs new-select-close，全部通过。

### 浏览器实测（Web 端 + 真实 runtime + 本地 mock 模型）

- 启动独立 HOME 的 runtime（20101）与 Vite Web（5174），使用 OpenCode 内置浏览器完成：
  - `!echo browser-shell-ok`：时间轴显示 Shell 结果；
  - `@notes` 自动补全、选择后输入 `@/notes.txt#L1-L2` 并发送，展开内容包含正确行范围；
  - `/btw SIDE_QUESTION`：弹出“侧问（不写入历史）”并返回临时回答，不新增消息/事件；
  - 命令面板搜索并打开“Git 工作树与会话迁移”，创建 `ui-wt` 工作树、迁移会话、迁回主工作区；
  - 联网与指令页保存 Brave Provider/API Key/结果数，并保存全局 `AGENTS.md`，验证 `web.json` 中 `api_key` 为 `enc:` 前缀且界面不回显明文；
  - 编辑 Agent 保存 `instructions` 与 `formatter_command` 后重开回显正确；
  - 工具扩展页确认 `code-workspace-guide` 附带文件样例展示，并导入 `reviewer.md` 独立子智能体配置；
  - 模型工具调用 `write_file` 后 `/undo` 恢复文件原始内容、`/redo` 恢复修改后内容；
  - 浏览器控制台无应用级错误（仅 favicon 404）。

## 3. 预览版说明

`0.2.0-preview.2` 在 `preview.1` 基础上补充：侧边栏 GitHub 图标（MIT 仓库链接）、设置导航统一（“存储安全”与“联网与指令”收进“设置”标签页，不再作为顶级入口）、修复打包后 Electron 浏览器宿主启动路径（通过 `--freestudio-browser-host` 复用内置 Chromium）。

- 根 `package.json`、`apps/web`、`apps/desktop`、Python runtime 版本统一更新为 `0.2.0-preview.2`；Chrome 扩展 manifest 版本 `0.2.0`。
- 预览版不是 `v1.0`，P2 项（Code Mode、插件市场/运行时、`generate_image` 等）仍不做。
- 打包由 GitHub Actions `Package` 工作流在 `v0.2.0-preview.2` 标签上构建 Windows/Linux/macOS 产物。
