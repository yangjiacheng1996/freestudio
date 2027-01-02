# freestudio v0.2.1 补丁发布说明

> 日期：2027-01-02
> 版本：`0.2.1`（修复 v0.2.0 Windows 权限审批体验问题）

## 修复内容

- Windows 标准模式下的只读 Shell 命令自动放行：新增 `dir`、`findstr`、`more`、`where`、`tree`、`fc`、`comp`、`ver`、`vol`、`hostname`、`ipconfig`、`systeminfo`、`tasklist`、`driverquery` 等 Windows 只读命令。
- 修复 `/b`、`/i`、`/s` 等 cmd.exe 开关被误判为 POSIX 绝对路径越界的问题。
- 修复 Windows 反斜杠路径在 shlex 解析时被剥离导致路径边界识别异常的问题；同时保留对工作区外绝对路径的边界审批。
- `>nul`、`2>nul`、`>$null`、`/dev/null` 以及 `2>&1` 等空设备/fd 复制重定向不再被误判为不可逆写文件。
- 保留敏感文件、工作区越界、不可逆操作等硬红线；不可逆操作仍不提供“始终允许”；可逆的未知/自定义 Shell 命令在工作区内仍提供“始终允许”。
- 补充回归测试：`test_windows_readonly_shell_commands_and_null_redirection_auto_allowed`、`test_read_only_file_tools_are_auto_allowed_under_standard_preset`。

## 验证

- Python：`163 passed`，ruff check/format 通过。
- 重新构建 Linux `deb` 与 Windows `setup` / `portable` 安装包，并更新公开放行说明。
