# 依赖与许可证台账

> 日期：2026-12-31。对应宪法条款 28、100。

## @playwright/test 1.66.1

- 来源：npm `@playwright/test@1.66.1`，锁定 Exact Version。
- 许可证：Apache-2.0。
- 用途：ENG-04 的 Web/E2E、v0.1.0 核心编码闭环、工具审批和会话恢复测试，以及三平台 CI。
- 必要性与跨平台影响：仅作为开发依赖，不进入 runtime 或最终用户运行时；Playwright 支持 Windows、macOS、Linux。
- 审批记录：2026-12-31，人类明确批准引入；Electron 浏览器能力继续单独用于 DESK-01 验证，不替代 E2E 测试框架。
- 依赖锁定：根 `package.json` 和 `pnpm-lock.yaml`；传递依赖由锁文件固定。
