# CLEAN-01 缓存、临时文件与日志安全

> 日期：2026-12-30。状态：已验收。对应宪法条款 50。

## 配置与自动清理

- 默认配置：`<storage>/config/cleanup.json`，带 `schemaVersion: 1`。
- 默认策略：自动启用；缓存保留 7 天、临时文件保留 1 天、轮转日志保留 30 天；日志单文件 2 MiB、保留 3 个滚动备份；周期清理间隔 6 小时。
- runtime 启动时执行一次清理，并在后台周期执行；配置可通过 authenticated API 或“存储与安全 → 清理与日志安全”页面更新。
- 按文件 mtime 清理，不跟随符号链接；保留当前 `runtime.log` 和 Electron 当前 ready 文件。空目录会被安全移除。
- 单文件删除失败会计入 `errors` 并写日志，不静默吞错；并发清理会跳过并提示。
- 手动“立即清理”必须经过界面确认，API 也要求 `confirmed: true`，否则返回 `storage.cleanup_confirmation_required`。

## 日志敏感信息安全

- 文件 handler 统一使用 `SecretRedactingFilter`，对 Bearer、API key、token、password、secret、authorization 及常见 `sk-...` 凭据进行替换。
- 历史日志只进行审计，不自动改写或删除；审计结果只返回文件名和行号，不返回匹配到的凭据。
- `logs/`、`cache/`、`tmp/` 不进入 STOR-02 的主库/根清单备份，也不应纳入后续远端备份。

## API

- `GET/PATCH /api/v1/storage/cleanup`
- `POST /api/v1/storage/cleanup/run`（必须 `confirmed: true`）
- `GET /api/v1/storage/cleanup/audit`

## 验证

- `runtime/tests/test_cleanup.py`：默认配置、年龄清理、配置更新/禁用、无效配置、保护文件、软链接、日志脱敏和审计。
- `runtime/tests/test_cleanup_api.py`：配置读写、参数校验、手动确认拦截、清理执行和审计响应。
- 前端 `apps/web/tests/cleanupSettings.test.ts` 与 Core API 契约测试覆盖页面入口和请求。
- 当前验证：Python **108 passed**；前端 Core **13 passed**、Web **31 passed**，lint/typecheck 全绿。
- 实际存储验证：根清单和清理 API 正常；历史 `runtime.log` 审计发现 6 处高置信度敏感信息，已只保留位置供人类处理，未自动改写。原日志已备份到 `/home/ctyun/.freestudio-cleanup-backups/20261230T030930711408Z`。
- 人类验收：缓存、临时文件和日志清理策略已验收通过；临时存储浏览器实测中，配置保存、确认清理及日志审计正常。
