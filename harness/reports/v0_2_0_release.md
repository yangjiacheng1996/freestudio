# freestudio v0.2.0 预览版发布说明

> 日期：2027-01-02
> 版本：`0.2.0`（首个公开发布版本，预发布阶段，稳定后再进入 v1.0）
> 分支：`release/v0.1` → `main`

## 发布内容

- 完整 `code` 模板 P1 能力：文件工具增强、写后格式化、Shell `workdir`/输出落盘/后台恢复策略、直接 HTTP `web_fetch`、可配置 `web_search`、指令热加载、`@`/`!`/`/btw`/命令面板、步骤快照与 `/undo` `/redo`、浏览器多工具、Skills 元数据/附带文件、Subagent 配置导入、Worktree 工具与会话迁移。
- Spec Kit SDD 适配：官方 `specify` 1.0.9 `generic` 集成生成的 10 个 `speckit.*` 命令（`.freestudio/commands/`）、`.specify/` 脚本/模板/constitution；runtime 工作区命令 API、Web 斜杠菜单/命令面板集成与 `$ARGUMENTS` 展开。
- 内置四种模板 System Prompt 升级到 `1.3.0`：编码工作流、工具策略、审批/安全边界、不可信网页/工具输出、Spec Kit `.specify/` 约束与语言/汇报要求。
- 16 语言 README（简体中文/繁體中文/English/日本語/한국어/Deutsch/Français/Español/Português (Brasil)/Русский/Polski/Nederlands/Svenska/Türkçe/العربية/فارسی）、飞球品牌 Logo/Logo Mark、badges 与 star history 折线图。
- 存储/清理/凭据验收记录更新；版本号统一更新为 `0.2.0`。

## 验证

- Python：`161 passed`，ruff check/format 通过。
- Web：`41 passed`；Core：`17 passed`；Desktop：`16 passed`。
- JS/TS lint、typecheck、E2E lint/typecheck、build 全部通过。
- Playwright E2E：`7 passed`（含 Spec Kit 命令加载与参数展开场景）。
- 打包：`./scripts/prepare-linux-runtime.sh` + electron-builder 生成
  `freestudio-0.2.0-amd64.deb`；内置 runtime 自检版本 `0.2.0`。

## 公开仓库发布边界

- 公开仓库只同步 `main` 与本次发布 tag `v0.2.0`，不推送私有开发分支与其他历史 tag。
- 公开仓库 Actions 保持关闭，避免公开 CI 运行记录。
- 闭源仓库保留全部开发分支、工作过程与完整历史。
