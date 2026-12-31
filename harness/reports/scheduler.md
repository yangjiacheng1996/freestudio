# SCH-01/SCH-02 定时任务数据模型、API、UI 与 runtime 调度

> 日期：2026-12-31。状态：Web／代码范围已验收；Electron 系统通知随 DESK-01 开发，待桌面端验收。对应宪法条款 76、77、78、79、90。

## 数据模型与约束

- 数据库升级到 `schemaVersion 8`：保留 SCH-01 的 `session_id` 外键和主会话 trigger，并增加 `running`、`missed`、`overlap_mode`、`retry_count`、`consecutive_failures`、`last_error`、`last_error_code`、`last_run_id` 与 due 查询索引。
- 新增 insert/update trigger：只有 `agents.type = 'main'` 的 Agent 才能创建或重新绑定定时任务；将已有任务的 Agent 转为 sub 也会被 trigger 拒绝。
- 定时任务保存 `cron - 主 Agent ID - 会话 ID - prompt - timezone`，必须属于同一 main Agent 的主会话，并维护 `enabled`、`next_run_at`、`last_run_at`、`last_status`。

## cron 与预览

- 严格支持 Linux 五段式 `分 时 日 月 星期`，支持 `*`、列表、范围和 step；不支持秒级、interval、`@daily`、`L/W/#/H` 等扩展语法。
- 支持月 names 和 weekday names， weekday 0/7 均表示周日；day-of-month 与 day-of-week 同时限制时采用标准 OR 语义。
- 时区默认使用系统本地时区，也可显式指定 IANA 时区；下次触发时间按该时区计算，合法但十年内无 occurrence 时返回 null。

## API 与 UI

- `GET/POST /api/v1/schedules`
- `POST /api/v1/schedules/preview`
- `GET/PATCH/DELETE /api/v1/schedules/{schedule_id}`，删除必须 `confirmed: true`。
- Web 新增“定时任务”入口，主 Agent 和主会话选择器并列各占一半；主会话下拉框默认提供“新建会话”选项，用户显式选择时先为该 main Agent 新建主会话，再将新会话 ID 写入定时任务四元组；也可选择已有主会话。新建区默认启用，不提供启用 Checkbox；已有任务区分离展示只读四元组信息，仅支持删除和“关闭/启用”临时开关，不提供编辑。
- 空白会话守卫同步收窄为「仅拦截再建一个空标题且无消息的空白会话」：侧边栏“新建会话”与定时任务“新建会话”不再互相阻塞；已命名会话（含定时任务新建会话）随时可创建，空标题会话显示文案统一为“新建会话”（下拉列表中已有空白会话标注“新建会话（已有）”）。
- `default_timezone()` 在无法取得 IANA 时区键时依次检查 `TZ` 与 `/etc/timezone`，最终回退 `UTC`，避免系统时区缩写（如 `CST`）导致定时 API 422。
- SCH-02 已接入 runtime 常驻调度：启动时清理 stale running 标记并标记 missed，提供 `POST /api/v1/schedules/{id}/missed` 的“补跑一次/跳过”；支持 skip/queue 重叠策略、有限次可重试失败重试、连续失败自动 pause，并写入会话内 `schedule.*` 通知事件。运行中禁止修改四元组或删除任务。

## 验证

- `runtime/tests/test_scheduler.py` 覆盖 cron 解析/下一触发、无效语法、主 Agent API 与 DB trigger、CRUD、预览和删除确认。
- `runtime/tests/test_scheduler_runtime.py` 覆盖成功执行、missed 补跑/跳过、可重试失败、连续失败 pause、忙碌会话跳过和 queue 策略。
- `apps/web/tests/schedulesPanel.test.ts` 和 Core 契约测试覆盖页面入口、重叠策略和 missed 请求。
- 独立临时 runtime + main Agent 的浏览器验证通过：选择 main Agent、cron 预览、创建任务、列表展示和确认删除。
- 修复与复测：新增 `GET /api/v1/sessions/{session_id}/events`（最近 200 条）和 Core `listEvents`，Web 时间轴展示 `schedule.*` 通知卡片，任务面板定期刷新状态；`ModelError` 保留原始 HTTP 状态码并正确判断 `retryable`，HTTP 400 不再被错误重试。
- 隔离浏览器复测确认调度通知可见、HTTP 400 的 `retry_count=0`、任务状态定期刷新；当前验证：integration/release Python **147 passed**、Core **16 passed**、Web **38 passed**、Desktop **6 passed**，lint/typecheck/build 全绿。
- Web 站内通知已修复并复测通过；Electron 系统通知已在 DESK-01 实现，待桌面端人类验收，详见 `harness/reports/desktop.md`。
