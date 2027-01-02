# freestudio 项目宪法（Spec Kit 生效副本）

> 本文件用于 Spec Kit `/speckit.*` 工作流的项目原则与治理校验。
> 仓库根目录 **`AGENTS.md`** 是 freestudio 的完整项目宪法与最高准则；本文件是与其一致的
> SDD 精简副本。若两者存在歧义，以 `AGENTS.md` 及人类裁决为准。

## Core Principles

### I. 轻量专注（NON-NEGOTIABLE）

freestudio 只做轻量级 React 编程智能体，客户端保持 CPU 可运行、体积小、部署维护简单。
**不提供** RAG 知识库、向量检索、Embedding/Reranker 接入、笔记或 Token 费用统计；
代码检索优先使用 `grep`、正则表达式与关键字搜索。依据：`AGENTS.md` 条款 X、56。

### II. 本地优先与数据边界

本地 Python runtime 默认只监听 `127.0.0.1`；会话、消息、配置与凭据保存在本地存储目录
（默认 `~/.freestudio/`，指针文件 `~/.freestudio.toml` 权限 `0600`）。API Key 等敏感数据
必须加密存储、界面脱敏，禁止出现在日志、导出包或事件记录中。依据：条款 41–50、85、100。

### III. 安全可控与人类审批（NON-NEGOTIABLE）

工具调用风险按 `action + resource + effect` 有序规则判定，未匹配或无法解析默认 `ask`；
内置硬红线不可被预设、用户规则或审批记录覆盖。越界、敏感文件、不可逆操作与动态/未知
Shell 默认进入主会话人工审批；不可逆操作不提供“始终允许”，也不能由大模型自动批准。
Sub Agent 继承父会话权限，审批/提问统一路由主会话。依据：条款 30、36、103。

### IV. 独立实现与上游边界

freestudio 为 MIT 协议独立开源项目，与 OpenCode、Cherry Studio、LangChain / LangGraph
等无从属或合作关系。freegraph / freechain 作为锁定版本的独立上游包引入；禁止在本仓库
修改上游源码，发现问题回到各自上游修复后按流程升级依赖。依据：条款 3、21–28。

### V. 可验证交付与测试门禁（NON-NEGOTIABLE）

新增或修改行为必须有对应测试；提交/合并前通过 lint、typecheck 与相关单元测试，发布前
在 Windows、macOS、Linux 三平台 CI 全量通过。禁止通过跳过或删除测试让 CI 变绿。
Spec Kit 功能的实现必须使用官方生成的 `.freestudio/commands/speckit.*.md` 提示词与
`.specify/` 脚手架，不得自创替代流程。依据：条款 97–98。

### VI. 规范文档与人机交互

`harness/` 目录使用简体中文，重要决策、调研、验收与周报写入其中；`harness/` 之外代码
与文档可使用英文。所有变更遵循 Conventional Commits 与三层分支模型；文档必须与实现
保持同步。依据：条款 7、95、97、99。

## Governance

- 只有人类拥有项目宪法最终修改权；PM 与 Sub Agent 可提出修订草案，但须经批准后生效。
- Spec Kit 的 `/speckit.specify`、`/speckit.plan`、`/speckit.tasks`、`/speckit.implement`
  等命令必须遵守本宪法与 `AGENTS.md`；分析、澄清、清单与收敛命令不得绕过测试与审批门禁。
- 任何偏离本宪法的实现或契约变更必须在 `harness/` 记录理由，并经人类批准。

**Version**: 1.0.0 | **Ratified**: 2027-01-02 | **Last Amended**: 2027-01-02
