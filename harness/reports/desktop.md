# DESK-01 Electron 桌面能力补齐

> 日期：2026-12-31。状态：进行中，待人类验收。对应宪法条款 90。

## 已实现

- 窗口状态保存到 Electron `userData/window-state.json`，使用临时文件加原子 rename；恢复时校验尺寸并限制非法边界，支持最大化状态。
- 新增最小化 preload IPC `freestudio:open-directory`：仅接受已存在的目录，通过 `shell.openPath` 打开，不暴露节点能力。
- Web 的外部工作区和默认工作区提供“打开”入口，失败时明确提示。
- 新增全局事件游标 `GET /api/v1/events/cursor`；Electron 主进程通过全局 SSE 事件流监听 `schedule.*`，按游标去重、重连后继续处理，并用系统 `Notification` 显示任务状态，不显示提示词或敏感错误详情。

## 验证

- 桌面端 **12 passed**：窗口状态读写、SSE 解析、通知映射、监听器游标与停止逻辑、目录 IPC 和通知生命周期静态检查。
- Python **147 passed**、Core **16 passed**、Web **39 passed**，lint/typecheck/build 全绿。
- 实际启动 Electron smoke 窗口，确认应用正常启动并生成 `window-state.json`；主进程无通知相关启动错误。

## 仍待后续

- 托盘、开机自启、全局快捷键（默认关闭）和自动更新签名校验。
- macOS/Linux 自包含运行时、electron-builder 和三平台 CI 属于 PKG-01，不在本项宣称完成。
