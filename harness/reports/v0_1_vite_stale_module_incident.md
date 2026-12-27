# Vite 共享包缓存导致 `client.getSession is not a function` 事故复盘

> 日期：2026-12-27
> 现象：Sub Agent 功能合入后，刷新 Web 前端出现 `client.getSession is not a function`；此前上下文圆环修复后也出现过同类问题。
> 结论：属于开发服务器模块缓存/分支切换时序问题，不是业务接口契约或 runtime 缺失。

## 一、直接原因

1. **新旧模块混用**：`packages/core/src/index.ts` 新增了 `RuntimeClient.getSession` / `listChildSessions`，`apps/web/src/store.ts` 的 `refreshSession` 调用它们；但 Vite 开发服务器返回给浏览器的 `@freestudio/core` 模块仍是旧版本，只有 `getSessionContext`，没有 `getSession`，因此运行期抛出 `client.getSession is not a function`。
2. **证据**：
   - 浏览器实际请求地址为 `http://localhost:5173/@fs/home/.../packages/core/src/index.ts`；重新拉取该 URL 的内容，`listChildSessions` 不存在，`async getSession(` 也不存在，只有 `async getSessionContext(`。
   - Vite 日志显示在 Git 分支切换/合并时刻（12:35:20）连续发生前端文件 HMR 与 `Failed to reload /src/App.tsx` 错误（分支切换瞬间重写了 `App.tsx`，而新文件 `subagents.ts` 尚未写入/被解析）。
   - 我此前的浏览器验收发生在合并前；合并分支时 `git switch`/`git merge` 连续改写工作区文件，触发了 Vite 的部分 HMR/reload，结束后没有再次刷新浏览器验收，用户刷新后看到旧共享包 + 新前端。
3. **为什么共享包会被缓存**：
   - `@freestudio/core` 等 workspace 包通过 pnpm symlink 指向 `packages/*`，源码位于 Vite root（`apps/web`）之外；
   - Vite 默认对模块图和依赖做缓存/预构建，且快速的分支切换写入可能落在 watcher 的防抖窗口内，导致模块图未失效或只重载了部分模块；
   - 之前每次通过“重启 Vite + `--force`”临时恢复，但没有从配置与工作流上消除隐患，所以重复发生。

## 二、修复措施

1. `apps/web/vite.config.ts`：
   - 将 `@freestudio/core`、`@freestudio/shared`、`@freestudio/ui` 显式 alias 到各包源码入口；
   - 加入 `optimizeDeps.exclude`，避免共享包被预构建缓存；
   - 新增 `freestudio-workspace-source-watch` 插件：监听 `packages/*/src` 与 `apps/web/src`；共享包变更时使 Vite 模块图失效并整页 reload；同时按请求 URL 检查文件 `mtime/ctime/size` 签名，即使 watcher 漏事件也会在下次请求时失效缓存。
2. `apps/web` dev 脚本改为 `vite --force`，每次启动开发服务器强制清理预构建缓存。
3. 回归测试：`apps/web/tests/app.test.ts` 断言 workspace alias、`optimizeDeps.exclude` 与监听插件存在。
4. 宪法新增**条款 102**（`AGENTS.md`、`harness/proposal/AGENTS.md`）：
   - 修改共享包 API、执行会改写前端/共享包文件的 Git 分支切换/合并/变基后，必须重启 Vite 开发服务器并强制刷新浏览器；
   - **最终分支合并完成之后**必须重新验证浏览器无 `client.* is not a function` / 模块解析错误，才能汇报完成；
   - 共享包新增导出 API 必须同步补配置回归测试。

## 三、验证记录

- 重启 Vite 后，浏览器请求 `@freestudio/core` 模块包含 `getSession`、`listChildSessions`，页面无错误，恢复会话列表正常显示。
- 临时向 `packages/core/src/index.ts` 追加探针注释：无需重启 Vite，模块请求立即返回含探针的新内容；恢复文件后旧探针立即消失，验证 mtime/签名失效与整页 reload 生效。
- 验证结束后恢复源文件，工作区仅包含本次修复改动。
