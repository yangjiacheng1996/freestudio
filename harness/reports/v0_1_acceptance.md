# freestudio v0.1.0 验收记录

- 验收日期：2026-12-26
- 集成分支：`release/v0.1`
- 验收环境：Linux 本机 Web 调试环境（Vite dev + 本地 Python runtime + SQLite）
- 模型服务：MiniMax OpenAI-compatible Provider（模型 `DeepSeek-Flash`）

## 验收场景一：GUI 配置私有大模型

1. 在“模型管理”中通过内置供应商预设选择 MiniMax，自动填入 Base URL；API Key 加密落盘且界面不回显。
2. 点击“自动获取模型列表和模型信息”，成功获取 11 个模型，并推断出视觉能力标记（MiniMax-M3/M3.1-Flash/M4）。
3. 对单个模型执行测试连接，结果以居中弹框显示成功、耗时与 HTTP 200；修改供应商配置后旧测试状态会清空。
4. 模型列表支持启用开关、多选与批量启用/禁用/删除；创建/编辑 Agent 仅展示已启用模型。

结论：通过。

## 验收场景二：code Agent 完成编码闭环

使用 `haha`（code 模板）在默认工作区执行任务：

1. 创建 `acceptance.txt`（`write_file`，严格模式人工审批）；
2. 修改内容为 `hello freestudio`（`write_file`/`edit_file`，人工审批）；
3. 执行 `run_command`：`cat acceptance.txt`，工作目录限制在工作区根目录；
4. 最终工作区文件内容为 `hello freestudio`，工具调用时间轴展示：
   - `EDIT write_file 已完成`
   - `READ ls 已完成`
   - `SHELL run_command 已完成`（展开可查看参数与真实输出）；
5. 工具权限独立页面可配置“标准 / 严格”预设、有序 action + resource + effect 例外规则并查看只读硬红线（freechain 0.1.4 权限模型；旧静态风险模式已废止）。

结论：通过。

## 验收场景三：中断恢复与工具结果展示

1. 严格预设审批中断：`审批恢复测试` 会话在严格预设下的 `write_file` 前进入 `waiting_input`；刷新浏览器后待审批交互与“等待审批”的工具卡片仍正确显示。
2. 在界面提交“允许一次（approve）”后 run 继续执行完成，工具卡片更新为“已完成”，最终回复显示正确。
3. 运行中取消：`停止测试` 会话点击“停止”后调用 `POST /api/v1/sessions/{id}/interrupt`：
   - run 状态变为 `cancelled`；
   - 保留 `checkpoint_ref`（`00000000000000000000000000000002`）；
   - 写入 `run.cancelled` 事件，会话回到 `idle`。
4. Runtime 冷启动重启后 checkpoint 历史仍在，后续消息上下文包含上一轮问答（自动化测试覆盖）。

结论：通过。

## 自动化检查

- `pnpm lint` 通过
- `pnpm typecheck` 通过
- `pnpm test` 通过
- `pnpm build` 通过
- `ruff check .` 通过
- `pytest` 35 项通过

## 发布

- 发布方式：验收通过后将 `release/v0.1` 合并入 `main` 并打标签 `v0.1.0`。
- Windows NSIS 安装包与 portable 包由 GitHub Actions `Package` 工作流在 `v0.1.0` 标签上重新构建并上传 artifact `freestudio-windows`。

## 2026-12-28 权限模型迁移复验（freechain 0.1.4）

- 工具权限接口与页面改为预设（标准/严格）+ 有序规则 + 只读硬红线；`agent.json` 写入 `permission`，旧 `tool_permission` 配置按兼容规则迁移。
- 权限判定改为每次工具调用的 `action + resource + effect` 规则引擎（后匹配者胜出、硬红线只收紧、未匹配/不可解析默认 ask、不可逆强制人工审批且不提供 always）。
- 审批“始终允许”只保存本次 action + resource 的窄规则并持久化到 Agent 配置；重启后生效。
- 子智能体继承父会话权限预设/规则；子会话审批/提问路由到根主会话统一处理并标注来源，子会话不再直接展示人工交互。
- 自动化：新增权限单元/集成测试，覆盖 shell analyzer、预设与硬红线、不可逆、窄规则持久化、审计事件、子智能体交互路由与权限继承；全量 `ruff` / `pytest` 与前端 `lint/typecheck/test/build` 通过。
