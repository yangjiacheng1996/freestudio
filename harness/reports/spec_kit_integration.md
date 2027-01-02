# freestudio 适配 Spec Kit（SDD）说明

> 日期：2027-01-02
> 依据：GitHub Spec Kit（`specify` CLI `1.0.9`）官方 `generic` 集成与项目宪法
> 状态：已实现并验证

## 1. 目标与原则

Spec Kit 是一套面向多种编程智能体的 SDD（Spec-Driven Development）工作流框架。它的核心
是官方生成到项目中的斜杠命令提示词（`speckit.constitution`、`speckit.specify`、
`speckit.plan`、`speckit.tasks`、`speckit.implement` 等），以及 `.specify/` 下的脚本、
模板与项目 constitution。**这些提示词本身就是智能体要执行的工作流，不允许在适配层
擅自改写或简化。**

因此 freestudio 的适配遵循两条原则：

1. **原样使用官方命令提示词**：通过 Spec Kit 官方 `generic` 集成把命令生成到
   `.freestudio/commands/`，freestudio 只做命令发现、frontmatter `description` 读取与
   `$ARGUMENTS` 展开，不改写命令正文；
2. **System Prompt 只声明边界、不重复流程**：内置模板（`code` / `general` / `office` /
   `research`）升级到 `1.3.0`，说明工作区斜杠命令的展开语义、`AGENTS.md` 与 `.specify/`
   的约束、工具权限与验证/汇报要求，但不复制 Spec Kit 各命令的具体步骤。

## 2. Spec Kit 初始化与仓库文件

freestudio 仓库使用官方命令初始化：

```bash
specify init . --force --non-interactive \
  --integration generic \
  --script py \
  --integration-options="--commands-dir .freestudio/commands/"
```

生成并纳入版本管理的内容：

- `.freestudio/commands/speckit.*.md`：10 个官方核心/增强命令提示词，保持官方内容未改动；
- `.specify/`：官方共享基础设施（`scripts/python` 与 `scripts/bash`、`templates/`、
  `workflows/`、`.gitignore`、`integration.json`、`init-options.json` 与集成 manifest）；
- `.specify/memory/constitution.md`：与仓库根 `AGENTS.md` 一致的 SDD 精简生效副本，
  明确 `AGENTS.md` 为完整权威。

其他 freestudio 项目或工作区可按同样命令启用 Spec Kit；命令文件随工作区/外部工作区或
Git worktree 生效，不需要修改 freestudio 源码。

## 3. 运行时与前端实现

### 3.1 Runtime 命令发现与展开

新增 `runtime/src/freestudio_runtime/commands.py`：

- 仅扫描会话当前工作区下的 `.freestudio/commands/*.md`；
- 文件名（转小写、去掉 `.md`）作为命令名，必须匹配 `[a-z0-9][a-z0-9._-]*`；
- 解析 Markdown 顶部 frontmatter 的 `description`，忽略 `handoffs` 等嵌套 UI 元数据；
- 跳过符号链接、越界路径、超过 512 KiB / 200 个命令上限的文件；
- `$ARGUMENTS` 替换为用户输入；若模板没有占位符且用户提供了参数，则追加到正文末尾；
- 会话级 API：
  - `GET /api/v1/sessions/{session_id}/commands`：返回 `name` / `description` / `path`；
  - `POST /api/v1/sessions/{session_id}/commands/expand`：返回展开后的 `prompt`。

命令不存在返回 `command.not_found`（404）并附可用命令提示。API 只返回展开文本，不执行
命令本身；展开后的文本作为普通用户消息进入既有队列 / 插队 / 远程确认 / 权限审批流程。

### 3.2 Web UI

- 输入框输入 `/` 时，斜杠菜单合并内置命令与当前会话工作区的自定义命令（显示“工作区”
  标记）；内置命令优先，不能被同名工作区文件覆盖；
- 发送 `/speckit.specify <描述>` 时调用 expand API，再把展开后的提示词提交给 Agent；
- `/help` 与 `Ctrl/Cmd+K` 命令面板同步展示工作区命令；
- 切换会话、切换工作区或发生 `session.worktree_migrated` 事件时重新加载工作区命令。

### 3.3 System Prompt（模板版本 1.3.0）

- `code`：补充编码工作方法（先检查再改、最小改动、验证、Todo/Skill/Subagent 使用边界、
  网页内容不可信、禁止未要求的提交/推送/破坏性操作）、工具审批不可绕过、Spec Kit
  `.specify/` 工作流与 `.specify/memory/constitution.md` 权威性，以及最终汇报要求；
- `general` / `office` / `research`：分别补齐任务拆解、办公文件保护与校验、事实/假设/
  引用与局限说明；统一说明工作区斜杠命令的展开语义、审批与输出约束；
- 所有模板使用现有 `{{workspace_path}}` 变量，不新增模板变量或外部依赖。

## 4. 验证

- `runtime/tests/test_workspace_commands.py`：frontmatter/参数展开、Spec Kit 布局 API、
  外部工作区切换、非法/符号链接文件过滤、内置模板 `1.3.0` 提示词断言；
- `apps/web/tests/composerCommands.test.ts`：工作区命令合并、内置命令优先级、带点命令解析；
- `packages/core/tests/core.test.ts`：命令列表与展开客户端；
- `tests/e2e/p1.spec.ts`：浏览器中加载 `/speckit.specify`、斜杠菜单选择、参数展开并发送；
- 既有 lint / typecheck / pytest / Vitest / Playwright 门禁保持通过。

## 5. 边界与后续

- 当前适配覆盖 Spec Kit 官方核心命令与通用 Markdown 命令提示词流程；
  frontmatter `handoffs` 暂不生成 freestudio UI 交接按钮，下一步命令由提示词引导用户发起；
- Spec Kit 扩展（extensions）的 mandatory hook 自动执行尚未接入 freestudio 事件系统；
  若工作区安装扩展并配置 `.specify/extensions.yml`，需要由主会话审批/用户触发后续命令，
  不得绕过 freestudio 工具权限；
- 后续 `specify` CLI 若增加内置 `freestudio` 集成，只需保持 `.freestudio/commands/` 与
  `$ARGUMENTS` 约定即可无缝切换，无需改动 runtime。
