# STOR-01 存储目录迁移与切换

> 日期：2026-12-29。状态：待人类验收。对应宪法条款 41，Section D 推荐顺序中的第二项。

## 实现范围

- 在 `runtime/src/freestudio_runtime/storage_migration.py` 实现单一存储根目录迁移服务。
- 新增 authenticated API：`POST /api/v1/storage/migrate`。
- 在左侧导航新增独立的“存储与安全”入口，用于查看当前目录并通过可视化文件系统选择空目录；与“浏览器”按钮并存，不互相替换。不提供目标路径输入框或非空策略下拉框，非空选择会提示重新选择；已实际点击验证面板和空目录选择流程。已删除的初始路径会自动回退到主目录，避免选择器锁死。
- 迁移成功后返回 `restartRequired: true`，前端提示用户重启 runtime；不假装当前进程已经完成热切换。

## 安全与可靠性

- 使用存储目录内的文件锁，并发迁移或其他 runtime 实例竞争时返回 `storage.busy`。
- 在持锁后检查 sessions/runs 是否运行、排队或等待审批，存在时返回 `storage.agent_busy`。
- 拒绝目标与当前存储目录重叠、目标为符号链接或非目录、指针文件位于当前存储目录内等不安全路径。
- 检查目标及父目录的写/执行权限和剩余空间；非空目标默认拒绝覆盖，也可选择创建唯一子目录。
- 同文件系统使用 rename；跨文件系统先复制到临时目录，再比较文件、目录和符号链接的完整性快照。
- 指针通过临时文件 + rename 原子写入，并保持 0600 权限；失败时恢复旧目录和旧指针，复制失败不删除原目录。
- 成功后尝试清理旧目录；清理失败时保留旧目录并返回 warning，不因为清理失败而丢失数据。

## API 契约

请求：

```json
{
  "path": "/absolute/new-storage",
  "nonempty": "reject"
}
```

`nonempty` 也可为 `unique_subdirectory`。响应包含 `storageDir`、`previousStorageDir`、`restartRequired` 和可选 `warning`。

## 验证

- `runtime/tests/test_storage_migration.py` 覆盖同文件系统迁移、跨文件系统复制、非空目标、重叠路径、运行中拦截、文件锁竞争、指针失败回滚及 API 契约。
- `packages/core/tests/core.test.ts` 覆盖 storage 查询和迁移请求。
- `apps/web/tests/storageSettings.test.ts` 覆盖设置页入口和迁移 UI 契约。
- 当前验证结果：后端 86 passed，前端 lint/typecheck/test/build 全绿。
