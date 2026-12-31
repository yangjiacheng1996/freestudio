# SYNC-01 远端备份与模块频率

> 日期：2026-12-31。状态：已实现，待人类验收。对应宪法条款 82、83、85。

## 配置与安全

- 配置保存在 `config/sync.json`，`schemaVersion = 1`，文件权限 `0600`。
- S3 Access Key ID/Secret Access Key 与 WebDAV 用户名/密码通过 `CredentialCipher` 加密存储；API 只返回是否已保存的布尔标记，不返回明文凭据。
- 远端 endpoint 必须使用 HTTPS，禁止 HTTP；`sync.json` 本身不上传远端，也不进入 Agent 导出包。
- 支持 S3 兼容存储和 WebDAV，不引入新的第三方依赖；S3 使用 SigV4 签名，WebDAV 使用 PUT/PROPFIND。

## 备份行为

- `storage` 模块复用 `StorageLifecycle.create_backup()` 创建一致性主库、根清单和 `backup.json`，上传前检查运行中的 Agent 任务；忙碌时记录 `skipped_busy`，不上传。
- 已取消远端 `config` 备份模块和按钮，仅保留 Agent 的 `storage` 备份与恢复；本地 `cleanup.json` 的清理功能不受影响。`logs/`、`cache/`、`tmp/` 不参与备份。
- 远端采用单 Bucket + 根前缀：`backups/<时间戳>/...` 和 `config/<时间戳>/cleanup.json`，时间戳保留不同版本，避免静默覆盖。
- 网络失败按 1、2、4 秒有限退避重试；失败状态、错误和文件数持久化，下一周期重试，不静默丢任务。
- 手动备份要求显式确认，后端按模块加锁防止重复并发；`max_backups` 默认 10，0 表示不限，达到上限会阻止新备份，不自动删除旧版本。

## API 与 UI

- `GET/PUT /api/v1/sync`
- `POST /api/v1/sync/test`
- `POST /api/v1/sync/run`
- “存储与安全”菜单包含四个子菜单：存储目录更改、清理与日志安全、凭据安全、同步与远端备份；每个子菜单只显示对应面板。
- 同步面板将历史错误标为“上次记录”，并提供“清除历史错误记录”操作，避免历史错误造成用户恐慌。

## 验证

- `runtime/tests/test_sync.py` 覆盖配置加密、TLS 校验、一致性备份上传、busy 跳过、配置模块、有限重试、API 路由和 S3 SigV4 签名，6 项测试通过。
- integration/release：Python **128 passed**、Core **15 passed**、Web **34 passed**、Desktop **6 passed**，lint/typecheck/build 全绿。
- 浏览器已实际检查同步面板加载和保存配置，无页面错误。
- 通过 1Panel 安装 Silo `2026-10-15`（容器 `1Panel-silo-VyIX`，API 9000、控制台 9001），使用测试 Bucket `freestudio-test` 验证 S3 签名、上传和时钟偏移重试。
- 使用仅测试用途的 HTTPS 反向代理 `freestudio-silo-tls:9443` 和测试 CA完成端到端验证：`POST /api/v1/sync/test` 返回成功，`POST /api/v1/sync/run` 的 `config` 模块上传 `config/<时间戳>/cleanup.json` 并在 Silo 中确认。为避免上传真实数据，已将 `storage` 间隔设为 0，并在测试后将全局同步开关关闭。

## 恢复备份（SYNC-03）

- storage 备份额外包含每个 Agent 的完整迁移 ZIP，并记录设备 ID 和文件校验和。
- `GET /api/v1/sync/backups` 列出远端版本；`POST /api/v1/sync/restore` 下载并校验 backup.json、数据库和 Agent ZIP。
- 恢复在 staging 中复制当前存储并导入远端 Agent：同 ID 跳过，同名不同 ID 自动使用 ` (恢复)` / ` (恢复 2)` 后缀；完成后原子替换并支持回滚和 runtime 重启。
- 不上传凭据，新设备需要重新配置 Provider。
- 隔离的 Silo 端到端验证已成功：本地 `Coder` 保留，远端同名不同 ID Agent 导入为 `Coder (恢复)`。
