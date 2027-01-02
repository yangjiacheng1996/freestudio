# STOR-02 存储根清单、升级备份与损坏恢复

> 日期：2026-12-30。状态：已验收。对应宪法条款 42、47。

## 实现内容

- 在存储根目录写入 `manifest.json`，字段包括 `formatVersion`、`schemaVersion` 和单一主库路径 `data/freestudio.db`。
- 根清单的 `schemaVersion` 与 SQLite `schema_meta.schemaVersion` 保持一致；当前版本为 7。
- 启动时先读取根清单和主库版本，再决定初始化、顺序升级或拒绝降级。
- 数据库版本小于当前版本时，先创建升级备份，再在单个顺序事务中执行迁移；任何步骤失败都回滚数据库迁移。
- 根清单写入或其他升级后步骤失败时，使用升级前备份恢复主库和根清单。
- 根清单或主库版本高于当前 runtime 支持版本时，拒绝启动和写入，提示用户升级应用，不静默降级。
- 根清单与主库版本不一致、主库缺失或完整性检查失败时，明确报告损坏，不自动覆盖数据。

## 备份与恢复

- 升级备份位于 `<storage>/backups/schema-<时间>-<随机ID>/`。
- 备份只包含主库 `data/freestudio.db`、根清单（若存在）和 `backup.json` 元数据；不复制 `logs/`、`cache/`、`tmp/`。
- 主库通过 SQLite online backup 创建一致性快照；元数据记录版本、文件校验和和清单存在状态。
- 备份文件权限为 0600；备份失败时停止迁移，不修改原数据。
- 损坏错误会提示最新可用备份路径，并要求人类确认后恢复。当前实现不自动删除或覆盖当前目录。

恢复步骤：

1. 停止 runtime，保留当前损坏目录，不要执行删除或覆盖操作。
2. 从错误提示或 `<storage>/backups/` 找到备份目录，检查 `backup.json` 中的 schemaVersion 和文件校验和。
3. 经人类确认后，由 operator 从备份恢复 `data/freestudio.db` 和 `manifest.json`；若备份没有根清单，仅恢复主库并让启动时重新生成清单。
4. 重启 runtime。若备份版本较低，启动时会再次创建备份并顺序升级；若备份版本较高，必须先升级应用，禁止降级。

## 验证

- `runtime/tests/test_storage_lifecycle.py` 覆盖新存储清单初始化、legacy 升级备份、迁移失败回滚、高版本拒绝、损坏检测和最新备份恢复提示。
- `runtime/tests/test_storage.py`、`test_storage_migration.py` 继续覆盖现有存储和迁移行为。
- 当前验证：Python **102 passed**，ruff check/format 全绿。
- 人类验收：根清单、升级备份/回滚和损坏恢复已验收通过；临时存储浏览器实测中，损坏检测、备份校验和恢复及 Web reconnect 均正常。
