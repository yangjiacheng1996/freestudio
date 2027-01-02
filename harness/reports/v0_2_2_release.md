# freestudio v0.2.2 发布说明

> 日期：2027-01-02
> 版本：`0.2.2`（新增显式确认的“自由模式”工具权限预设）

## 背景与决策

按人类明确批准，新增 Agent 级“自由模式”作为条款 103 硬红线的唯一显式例外，解决希望像 OpenCode 一样“一轮直出”、减少审批弹窗的使用体验；人类同时确认选择**仅取消审批弹窗（方案 A）**：工具实现自身的文件与工作区限制保持不变，不扩大模型可见工具范围。

## 变更内容

- 工具权限预设新增 `free`（界面显示“自由模式（关闭审批）”）：
  - 默认关闭；新建 Agent 仍使用 `standard` 标准预设；
  - 必须在独立工具权限页面看到明显风险提示并勾选二次确认后才能保存；
  - 启用后取消该 Agent 全部工具审批弹窗，包括工作区越界、敏感文件、不可逆操作、动态/无法解析 Shell 与未知/MCP 工具；
  - 仅取消审批，不解除工具自身限制：文件/搜索工具仍在工作区内，Shell 的 `workdir` 仍须位于工作区内；工具可见范围不变；
  - Sub Agent 继承父会话的预设与规则，包括自由模式；
  - 每次工具调用仍执行分析并写入 `tool_permission.decision` 审计事件，标记 `source=free_mode`、`effect=allow`，工具调用记录同样显示 `permission_source=free_mode`；
  - 切换回标准/严格后，硬红线与人工审批立即恢复，原有序例外规则保留。
- 新增 `FreePermissionPolicyMiddleware`，在自由模式下绕过审批引擎但仍记录评估结果与审计事件；标准/严格模式行为不变。
- 更新 `AGENTS.md` 条款 30、36、66、103，明确自由模式为受控显式例外及其边界。
- 更新 API 契约与数据模型文档、`COMPAT.md`、16 种语言 README 与版本号。
- 补充回归测试：
  - `test_free_preset_bypasses_approvals_but_still_audits_and_ignores_unknown`
  - `test_free_preset_runs_without_interaction_and_keeps_workspace_limits`
  - Web 权限页面风险确认回归测试。

## 验证

- Python：`165 passed`，ruff check/format 通过。
- 前端：Web `42 passed`、Core `17 passed`、Desktop `16 passed`，lint/typecheck/build 全绿。
- 重新构建 Linux `deb` 与 Windows `setup` / `portable` 安装包，并更新 SHA-256 校验和与 GitHub Release。
