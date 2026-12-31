# PKG-01 跨平台打包与 CI

> 日期：2026-12-31。状态：进行中，待三平台构建和人类验收。对应宪法条款 6、18、19、98。

## 已完成的配置

- 保留 Windows 自包含 Python 准备脚本和 Linux 自包含 Python 准备脚本。
- 新增 `scripts/prepare-macos-runtime.sh`：通过 uv 安装独立 Python 3.12，复制运行时依赖并验证嵌入式 runtime。
- `apps/desktop/package.json` 新增 `package:mac`，使用 electron-builder 生成 macOS DMG 和 ZIP。
- `apps/desktop/electron-builder.yml` 新增 macOS DMG/ZIP target。
- `.github/workflows/package.yml` 新增 `package-macos` job，使用 `macos-15-intel`，准备 runtime、构建并上传 DMG/ZIP；同时将 module/feat/fix 分支纳入打包触发范围。

## 验证

- 桌面端 **15 passed**，包含 macOS脚本 syntax、electron-builder配置和 workflow静态检查。
- `.github/workflows/ci.yml` 和 `package.yml` 均通过 YAML 解析检查。
- 尚未在 macOS runner 上执行真实 DMG/ZIP 构建，不能宣称三平台发布验收通过。

## 下一项

- 在 macOS runner 完成真实打包并上传产物。
- 补齐 ENG-04 Playwright 端到端测试并纳入三平台 CI；新增依赖需单独记录许可证、必要性和人类批准。
