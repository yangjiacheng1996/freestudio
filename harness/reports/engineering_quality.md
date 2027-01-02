# ENG-04 Playwright 端到端测试

> 日期：2027-01-01。状态：本地 4 项 E2E 已通过，待 Windows/macOS/Linux 三平台 CI 验收。对应宪法条款 9、18、98。

## 已搭建的基础

- 根 `playwright.config.ts`、独立 `tsconfig.e2e.json` 和 `test:e2e`脚本。
- 全局 setup/teardown 启动隔离 runtime、本地假模型和 Vite；测试共用临时 HOME，Token 仅从临时配置读取，不写入日志或截图。
- 假模型支持 `write_file`、只读 `cat`、需要审批的 `rm` 和延迟响应，用于覆盖编码闭环、权限审批和会话恢复。
- E2E typecheck/lint 已通过；`@playwright/test@1.66.1` 的审批和许可证记录见 `harness/reports/dependencies.md`。

## 当前用例

1. 通过 GUI 配置私有模型并创建 Agent，完成文件写入、只读 Shell 和最终回复。
2. 验证不可逆 Shell 调用必须经过人类审批，选择“允许一次”后继续。
3. 中断运行后重新打开会话，展开工具调用并确认工具结果正确显示。
4. 委派内置 general 子智能体，确认创建子会话并展示子任务卡片。

本地 Chromium 已完成 **4 passed**。仍待 Windows/macOS/Linux 三平台 CI 验证。
