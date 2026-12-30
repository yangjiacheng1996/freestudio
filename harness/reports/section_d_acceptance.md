# Section D 数据生命周期验收与 release 集成记录

> 日期：2026-12-30。状态：本地发布集成已验证，待跨平台 CI 与人类发布审查。

## 人类确认

- STOR-01：人类确认实际迁移、自动重启和 Web reconnect 验收通过。
- STOR-02：人类确认根清单、升级备份/回滚和损坏恢复指引验收通过。
- CLEAN-01：人类确认清理配置、自动/手动清理和日志脱敏/审计验收通过；历史日志中的 6 处高置信度敏感信息仍由人类单独处理，原日志备份于 `/home/ctyun/.freestudio-cleanup-backups/20261230T030930711408Z`。
- CRED-01：人类确认 OS/local 凭据存储、`freestudio auth`、掩码和审计验收通过，并授权按分支流程继续集成。

## 分支与合并

- 辅助分支：`feat/storage/section-d-lifecycle`，仅隔离 Section D 存储改动，不引入 storage 分支中的 Electron 宿主实现。
- `module/storage`：合并为 `6ab86e3`，并合并重启 timeout 修复 `1f5e464`。
- `release/v0.1`：依次合并 storage 和 browser/web-session-bridge，合并提交 `4afe2d0`、`3e76f9b`，补回 Electron 清理保护方法 `b5d8b7b`，并合并重启 timeout 修复 `e6caf8d`。
- `module/scheduler`：合并为 `6bf5331`；`release/v0.1` 合并为 `155893b`。人类反馈后，宪法第 78/79 条及项目提案文档已改为四元组 `cron - 主 Agent ID - 会话 ID - prompt`，并要求主会话，禁止静默新建会话。
- 未直接推送当前 `feat/integration/web-gui-navigation`，也未合入或推送 `main`。

## 验证证据

- storage 工作区：Python **106 passed**、Core **11 passed**、Web **30 passed**、Desktop **1 passed**。
- release 工作区：Python **115 passed**、Core **14 passed**、Web **33 passed**、Desktop **6 passed**；ruff、lint、typecheck、build 全绿。
- SCH-01 后续验证：schemaVersion 7、主 Agent/主会话 trigger、缺少 session_id 的旧任务拒绝迁移；当前 integration 页面已实际显示“定时任务”按钮和主会话选择器。界面已按人类反馈调整为双列选择器、独立新建/已有区域，已有任务只读且仅支持删除和关闭/启用。
- release 独立 Web/runtime 浏览器验证：`智能体`、`模型管理`、`浏览器`、`存储与安全`四个按钮同时存在；storage、cleanup、credential 面板及 API 正常，无 `client.* is not a function` 或模块解析错误。仅有既有的 favicon 404。
- 实际迁移验证：用户请求后已迁回默认目录 `/home/ctyun/.freestudio/`，迁移前完整备份于 `/home/ctyun/.freestudio-migration-backups/20261230T061010029834Z`；长连接迁移测试通过，Web 已重新连接。凭据状态为本地加密模式，2 条加密记录，潜在明文请求头和文件均为 0。

## 剩余发布门槛

- 尚未执行 Windows、macOS、Linux 三平台 GitHub Actions 全量构建和关键 E2E，因此不推送、不打发布 tag、不合入 `main`。
- 发布前需完成跨平台 CI、全量测试和关键 E2E，并由人类进行最终发布审查。
