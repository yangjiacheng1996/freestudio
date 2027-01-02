# CRED-01 凭据安全存储、CLI 与审计

> 日期：2026-12-30。状态：已验收。对应宪法条款 17、38、49、50。

## 存储优先级与兼容性

- 新增 `OSCredentialStore`，只在 OS 安全存储中保存随机 Fernet 密钥，不保存 API Key 明文：
  - Linux：`secret-tool` / Secret Service；
  - macOS：`security` / Keychain；
  - Windows：Credential Manager（`ctypes`，无新依赖）。
- 无法使用 OS 安全存储时回退到本地 authenticated Fernet 加密，并明确显示警告；实例 token 指针仍按条款 41 使用 0600 文件保护。
- 保留旧 token 派生密钥的解密兼容。OS 模式下读取旧密文时会重新加密为当前密钥，不丢失历史凭据。
- Provider `api_key` 和敏感请求头均加密落盘；界面返回 `***`，保存未修改的掩码值时保留原密钥。启动迁移会先创建一致性数据库备份，再在事务中处理明文请求头。

## CLI

```text
freestudio auth add --provider <provider_id> [--stdin | --api-key] [--json]
freestudio auth list [--json]
freestudio auth remove --provider <provider_id> [--json]
freestudio auth status [--json]
```

- 推荐交互提示或 `--stdin`，避免密钥进入 shell 历史；命令不打印密钥。
- 支持 human-readable 和 JSON 输出。退出码：0 成功，1 操作/凭据/存储失败，2 参数或配置错误。
- `freestudio-runtime` 保留为兼容入口。

## 审计与界面

- `GET /api/v1/credentials/status` 返回存储模式、警告、加密记录数、旧密文数、潜在明文请求头/文件数和相对位置，不返回凭据内容。
- “存储与安全 → 凭据安全”页面展示同一状态并支持重新审计。
- 日志脱敏与历史日志审计仍由 CLEAN-01 独立处理，不把历史日志内容写入凭据审计结果。

## 验证

- `runtime/tests/test_credentials.py` 覆盖 OS/local 模式、旧密文兼容、Provider 加密/掩码/保留原密钥、备份迁移、审计和 CLI add/list/status/remove。
- Core 和 Web 契约测试覆盖凭据状态 API与页面入口。
- 当前验证：Python **112 passed**、Core **13 passed**、Web **32 passed**，lint/typecheck/build 全绿。
- 实际存储验证：本地加密模式、2 条加密记录、潜在明文请求头和文件均为 0；页面正常显示警告与状态。
- 人类验收：OS 安全存储优先、Fernet 回退及 `freestudio auth` 已验收通过；临时存储浏览器实测中，本地回退、加密记录审计及 CLI add/list/remove/status 正常，OS 分支由专项测试覆盖。
