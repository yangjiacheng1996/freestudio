# freechain 工具权限策略重构独立提示词（v2）

> 适用对象：freechain 项目 PM（项目经理智能体）
> 下游项目：freestudio（已暂停开发，等待本次 freechain 新版本发布后再恢复）
> 目标版本：freechain **`0.1.4`**（发起者已确认）；本版本为 breaking change，直接移除旧 `ToolPermissionPolicyMiddleware`，由新的权限引擎/中间件替代。
> 前置状态：freechain `0.1.3` 已交付旧版 `ToolPermissionPolicyMiddleware`、`AskUserQuestionMiddleware` 与通用交互协议；本提示词不再修改旧提示词已交付的 `FilesystemMiddleware` 扩展与通用交互协议基础，只重构工具权限策略相关能力并发布 `0.1.4`。

---

## 一、背景：为什么必须修改 freechain

freestudio 在接入 freechain `0.1.3` 的 `ToolPermissionPolicyMiddleware` 后，发现旧设计存在根本性矛盾：

1. **旧版按工具静态分级**（`read` / `write` / `high`）：
   - 无法正确处理 shell 这类行为取决于实际调用的工具：`cat a.txt` 是只读、`cat a.txt > b.txt` 是写入、`rm -rf` 是高风险；
   - 增加了工具开发者和智能体用户的心智负担。
2. **旧版 `smart` 模式让大模型决定写入/高风险工具是否执行**：
   - 模型自己批准自己的工具调用，存在权限绕过与不可预测风险；
   - freestudio 已明确禁止大模型作为权限审批人。
3. **旧版 `loose` 模式全部放开**，没有区分跨越能力边界、不可逆和未知行为。
4. **旧版审批“记住本次会话选择”按工具名整工具记忆**：
   - 用户点击一次允许该工具后，后续任意参数都放行，粒度过粗；
   - 不可逆/破坏性操作不应提供“始终允许”。
5. **旧版子 Agent 权限与人工交互耦合**：
   - 下游需要子 Agent 继承父会话规则，并将 `ask` 统一收口到主会话/父 Agent；中间件需要提供清晰的结构化评估结果与决策事件，供下游拦截、路由与审计。

freestudio 已把新的工具权限原则写入宪法（条款 103）并暂停开发，等待 freechain 上游提供新的通用权限策略能力后升级依赖。

---

## 二、目标模型（必须对齐）

### 2.1 风险公式

> **工具调用风险 = 是否越过能力边界 + 是否不可逆 + 是否未知/无法解析**

权限管理的对象是**这次调用的实际行为与资源**，不是工具本体的静态风险标签。

每次工具调用先产生一个结构化评估（assessment），再由策略引擎决定 `allow / ask / deny`。

### 2.2 统一的 `action + resource + effect` 规则

- `action`：语义动作名（如 `read`、`edit`、`delete`、`shell`、`network`、`subagent`、`question`、`<server>_<tool>`；也可由调用方自定义）；
- `resource`：本次调用实际涉及的资源值（路径、命令字符串、URL、目标 Agent ID 等）；
- `effect`：`allow` / `ask` / `deny`；
- 规则**按声明顺序匹配，最后匹配生效**（later match wins）；
- 一次调用产生多个资源（如多文件补丁、复合 shell 命令）时：
  - 任意一个资源命中 `deny` → 整个调用拒绝；
  - 否则任意一个资源命中 `ask` → 整个调用请求审批；
  - 否则允许；
- 无规则匹配时默认 `ask`（失败关闭）；
- 支持通配符整值匹配（至少 `*`、`?`；命令前缀等特殊 pattern 由 analyzer 归一化或规则匹配器提供），匹配语义需文档化；
- **硬红线规则/guardrails** 独立于普通规则，最后执行，只能收紧（`deny`/强制 `ask`），用户 allow 规则、审批记忆、模型均不得绕过。

### 2.3 三种特殊情况的引擎语义

1. **越过能力边界（boundary）**
   - 评估可标记 `boundary=True`；
   - 由普通规则/预设决定 `allow/ask/deny`；无匹配默认 `ask`；硬红线可强制 `deny`。
2. **不可逆（irreversible）**
   - 评估可标记 `irreversible=True`；
   - **永远只能进入人工审批（`ask`）或 `deny`，不能由规则自动 `allow`**；
   - 不提供“始终允许”选项，不可由模型/记忆自动批准。
3. **未知/无法解析（known=False）**
   - 默认失败关闭为 `ask`；
   - 命中 `deny` 直接拒绝；
   - 只有显式 `allow` 规则可放行（对应下游“用户显式窄 allow 规则”）。

### 2.4 不允许的行为

- **禁止**使用决策模型/大模型自动批准工具调用（旧版 `smart` 的模型审批语义废止）；
- **禁止**新引擎默认按工具名做整工具“本次会话记住允许”；
- **禁止**修改或重写冻结的 `HumanInTheLoopMiddleware`；
- **禁止**引入厂商 SDK、LangChain/LangGraph 运行时依赖、环境变量读取、隐式外网请求；
- 未经人类批准不得新增第三方依赖。

---

## 三、freechain 需要交付的能力

### 3.1 通用权限评估与决策引擎

提供独立、可测试、可复用的权限核心（模块名与类名可按 freechain 风格命名，但必须导出稳定公开 API 并在文档说明）：

- `PermissionRule`（或等价结构）：`action`、`resource`、`effect`（`allow`/`ask`/`deny`），支持字符串/映射构造及序列化；
- `PermissionAssessment`（或等价结构）：
  - `action: str`
  - `resources: Sequence[str]`
  - 可选标志：`boundary: bool = False`、`irreversible: bool = False`、`known: bool = True`
  - `reason: str = ""`
  - 可选 `save_rules: Sequence[PermissionRule] | None`（供“始终允许”提议窄规则；见 3.1 / 3.3）
- `PermissionDecision`：
  - `effect: Literal["allow","ask","deny"]`
  - `reason: str`
  - `action`、命中资源、命中的规则/红线/默认来源（便于审计）；
  - 是否允许“始终允许”、提议保存的规则列表；
- 纯决策函数/引擎入口：输入 `assessment + rules + guardrails`，输出 `PermissionDecision`，不依赖图执行即可单测与被下游复用；
- 决策规则按 2.2/2.3 实现：有序、last-match-wins、多资源聚合、默认 ask、未知失败关闭、不可逆强制 ask、硬红线不可绕过；
- `guardrails`/硬红线支持 `deny`（以及必要的强制 `ask`），优先级高于普通 allow 与审批记忆/保存规则。

### 3.2 工具行为分析器（Analyzer）

新增可插拔的评估器协议，使工具开发者**默认无需声明风险等级**：

- Analyzer 接收 `ToolCallRequest`（或等价请求上下文），返回 `PermissionAssessment`；
- 支持按工具名配置 analyzer 映射，以及全局 fallback analyzer；
- 无 analyzer 时默认：
  - `action = tool_name`
  - `resources = ["*"]`
  - `known = False`
  - 默认 `ask`（失败关闭）；
- analyzer 可以是同步函数；如仓库现有中间件约定支持异步，请一并支持异步路径并测试；
- 为 freechain 自带的内置工具提供默认 analyzer 或可注册适配器：
  - **FilesystemMiddleware 系列工具**：
    - `ls` / `read_file` / `glob_search` / `grep_search` → `action="read"`，资源为规范化路径/模式；
    - `write_file` / `edit_file` / `apply_patch` → `action="edit"`（或 `write`，需文档统一），资源为目标路径；
    - `delete_file` / `move_file` → 标记 `irreversible=True`，`action="delete"`/`"move"` 或统一 `delete`；资源为源/目标路径；
    - 根目录外/路径穿越在工具执行前仍按现有安全逻辑拦截，同时在评估中标记 `boundary=True`（若可判定）；
  - **ShellToolMiddleware**：
    - 不得静态标记为 `high` 风险；
    - 提供可插拔的 shell analyzer hook（command → assessment），默认无 analyzer 时按 `action="shell"`、`resources=[command]`、`known=False` 失败关闭；
    - 下游 freestudio 会注入自己的 shell scanner 实现；freechain 只需保证 hook 可注入、默认安全、文档说明资源/边界/不可逆标志如何传递。
- analyzer 不应泄露敏感参数到事件/日志；需要展示时按仓库现有脱敏约定处理。

### 3.3 新权限中间件（替换/演进旧版）

提供等价中间件（可命名 `PermissionPolicyMiddleware` 或经人类确认的其他名称），基于上述引擎在工具执行前拦截，支持 sync 与 async Agent 路径：

- 配置项至少包括：
  - `rules: Sequence[PermissionRule]`（有序普通规则）
  - `guardrails`/`hard_deny`（硬红线，只收紧）
  - `default_effect="ask"`
  - `analyzers` / `tool_analyzers`（工具 analyzer 映射）及可选全局 analyzer
  - `allow_always`/`remember` 开关（默认行为需与条款 103 一致：只有允许且非不可逆/非硬红线时才提供“始终允许”）
  - `on_save_rules` 回调或等价机制（“始终允许”产生的窄规则交给调用方持久化，而不是中间件按工具名写整工具记忆）
- 行为：
  - `allow` → 直接执行工具；
  - `deny` → 不执行，返回 `ToolMessage(status="error")`，内容包含可理解原因且不泄露敏感信息；
  - `ask` → 使用通用交互协议发起 `kind="tool_approval"` 中断，经 checkpointer 暂停/恢复；
  - `irreversible=True`：最终决策只可能是 `deny` 或 `ask`；审批请求中**不得提供“始终允许”选项**；
  - 硬红线 deny 不可被普通 allow 规则、保存规则或任何“始终允许”绕过；
  - 多工具调用（per-call tools）各自评估、各自决定；
  - 决策事件写入 stream/可观测通道（与现有 `tool_permission.decision` 类似但载荷扩展）：
    - 工具名、`action`、`resources`、`known`/`boundary`/`irreversible`、最终 `effect`、来源（rule/guardrail/default/human）、原因、是否保存规则；
    - 事件 payload 不包含未脱敏凭据。
- **审批交互协议增强**（使用现有 `interaction` 通用协议，不修改 `HumanInTheLoopMiddleware`）：
  - 请求 metadata 至少包含：工具名、`action`、`resources`、`boundary`、`irreversible`、`known`、`reason`、允许的决策、可保存的窄规则列表；
  - 决策选项至少支持：
    - 允许一次（`once`/`approve`）
    - 拒绝（`reject`）
    - 始终允许（仅当允许且非不可逆/非硬红线且存在可保存窄规则时提供；选择后通过回调/返回值交付规则，由应用持久化；不得退化为按工具名整工具记忆）
    - 不要求保留旧的 `approve_session`/`reject_session` 语义；如需兼容旧版可保留旧中间件行为，但新引擎必须按本提示词实现；
  - 取消、非法回答、重启恢复、并发审批等边界行为需明确并测试；
  - 交互请求/响应需继续通过现有协议 schema 校验，版本兼容策略遵循免费仓库 `COMPAT.md` 流程。

### 3.4 移除旧 `ToolPermissionPolicyMiddleware`

发起者已确认：**直接移除 `ToolPermissionPolicyMiddleware`**，不保留 deprecated 兼容层；这是 freechain `0.1.4` 的 breaking change，必须在 `CHANGELOG.md`、`COMPAT.md` 与迁移说明中明确标注。

移除范围（以 freechain 仓库当前实现为准，PM 可补充检查结果）：

- 删除 `src/freechain/agents/middleware/tool_permission.py`；
- `src/freechain/agents/middleware/__init__.py`：移除 `ToolPermissionPolicyMiddleware`、`DecisionCallback`、`RiskLevel`、`PermissionMode`、`ToolPermissionState` 等旧导出；
- `src/freechain/agents/factory.py`：移除旧中间件 import 及其与 `HumanInTheLoopMiddleware` 的旧冲突检测；改为按新权限中间件与 `HumanInTheLoopMiddleware` 的共存/冲突策略实现并补测试；
- `examples/interaction_demo.py`：改用新权限中间件/引擎示例；
- `docs/zh/harness/tool-permission.md`、`docs/en/harness/tool-permission.md` 及对应 `harness/index.md` 重写为新规则引擎文档；
- 清理 `filesystem.py`、`interaction.py` 等 docstring/注释中对旧中间件的引用；
- 删除 `tests/test_tool_permission.py` 中的旧语义测试，替换为新引擎与新中间件的完整测试；
- 更新 `COMPAT.md`、`CHANGELOG.md`、迁移说明：说明旧 `risk_levels`、`strict/smart/loose` 三模式、`decision_model` 大模型审批、按工具名整工具会话记忆不再可用，以及如何迁移到 analyzer / rules / 新中间件；
- 不保留旧版“smart 大模型审批”或“loose 全放行”兼容路径；
- **`HumanInTheLoopMiddleware` 必须保持冻结**（API、载荷、行为、测试不回归）；通用交互协议 `interaction.py` 与 `AskUserQuestionMiddleware` 保留。

### 3.5 文档、示例与迁移说明

- 更新中文/英文文档：风险公式、规则模型（action/resource/effect）、last-match-wins/多资源聚合、默认 ask、不可逆/未知/边界语义、analyzer 接口、审批协议与保存规则、硬红线；
- 提供离线可运行示例：普通规则允许/拒绝、`ask` + checkpointer 中断恢复、不可逆强制审批且无“始终允许”、自定义 analyzer、FilesystemMiddleware 默认适配器、Shell analyzer 注入示例；
- 更新 `COMPAT.md`、`CHANGELOG.md`、README（按 freechain 仓库的多语言 README 规则）与发布说明；
- 提供从旧版 `ToolPermissionPolicyMiddleware` 迁移到新引擎的说明，明确旧中间件已在 `0.1.4` 移除，列出旧概念到新 `PermissionAssessment` / `PermissionRule` / analyzer / 审批协议的对应关系。

---

## 四、测试与验收要求

必须补充并通过以下测试（遵循 freechain 现有 pytest / ruff / mypy / CI 门禁）：

1. 规则引擎：
   - 有序规则 last-match-wins；
   - 通配符 `*`/`?` 匹配与文档一致；
   - 多资源聚合：任一 deny -> deny、否则任一 ask -> ask、否则 allow；
   - 无规则默认 ask；
   - hard guardrail deny 不能被普通 allow 覆盖；
   - `known=False` 默认 ask、显式 allow 可放行、命中 deny 拒绝；
   - `boundary=True` 由规则/默认决定；
   - `irreversible=True` 强制 ask（或 deny），普通 allow 不能自动放行，且无“始终允许”。
2. Analyzer：
   - 无 analyzer 默认 action=tool_name、resource=*、known=False；
   - 自定义同步 analyzer（及异步如支持）；
   - FilesystemMiddleware 各工具默认 action/resource/irreversible 映射正确；
   - Shell analyzer hook 可注入、默认未知失败关闭、不静态标高风险。
3. 中间件：
   - allow/deny/ask 三路径与事件 payload；
   - sync 与 async 路径；
   - checkpointer 中断/恢复、取消、非法回答、重启恢复；
   - 审批请求包含必要 metadata；始终允许只触发窄规则回调、不会写入按工具名的整工具记忆；不可逆不提供始终允许；
   - `per_call_tools` 下多工具调用独立评估；
   - 旧 `HumanInTheLoopMiddleware` 全部原有测试不回归；
   - 仓库中已无 `ToolPermissionPolicyMiddleware` 及旧类型导出/文档/示例/测试残留引用（迁移说明中的历史引用除外）。
4. 工程门禁：
   - 不新增未批准依赖、不引入厂商 SDK/LangChain 运行时依赖、不读取环境变量、不做隐式外网请求；
   - ruff / mypy / pytest 全绿，CI 通过；
   - 文档/示例/CHANGELOG/COMPAT 更新。

---

## 五、开发流程与发版要求

1. 先阅读 freechain 仓库 `AGENTS.md`、`COMPAT.md`、`RELEASING.md` 与现有 `tool_permission.py`、`interaction.py`、`filesystem.py`、`shell.py` 及测试；
2. **先提交设计方案与公共 API 草案**给发起者确认：规则/评估/决策数据结构、analyzer 协议、新中间件名称与配置、审批协议字段、是否新增依赖、`0.1.4` 发布计划；发起者已确认「移除旧 `ToolPermissionPolicyMiddleware`」与目标版本 `0.1.4`，但新公共 API 细节、依赖与最终发版仍按 freechain `AGENTS.md` 提交审批；
3. 实现、补测试、更新文档与示例；全程保持 `HumanInTheLoopMiddleware` 冻结；
4. 发版：
   - 按发起者确认的目标版本 `0.1.4` 更新 `pyproject.toml` 与 `src/freechain/__init__.py` 版本号（freechain 采用 0.x 阶段 SemVer 风格，允许 API 演进，但必须在 `CHANGELOG.md`/`COMPAT.md`/迁移说明中明确标注 breaking removal）；
   - 更新 `CHANGELOG.md`、`COMPAT.md`、多语言 README/文档、发布说明；
   - 全部测试与 CI 全绿后按 `RELEASING.md` 打包并发布到 PyPI，打 `v0.1.4` tag，并在 `harness/` 报告中记录：
     - 新版本号 `0.1.4`；
     - 新能力/API 摘要；
     - 旧 `ToolPermissionPolicyMiddleware` 移除与迁移说明；
     - 给 freestudio 的升级/迁移说明（迁移完成前 freestudio 继续暂停开发）。
5. 不要把 freestudio 特有概念（预设名“标准/严格”、主会话/子会话路由表、freestudio 数据库/事件名）硬编码进 freechain 通用 API；freechain 提供通用引擎、analyzer 接口、审批协议和可观测事件即可，由 freestudio 自己实现预设、shell scanner、子会话路由和持久化规则。

---

## 六、验收清单

- [ ] 新的 `action + resource + effect` 有序规则引擎已实现并导出稳定公开 API；
- [ ] 默认 ask、多资源聚合、last-match-wins、硬红线、未知失败关闭、不可逆强制 ask 全部测试通过；
- [ ] 不包含大模型自动审批路径；
- [ ] analyzer 协议 + 默认未知回退 + Filesystem 默认适配器 + Shell analyzer hook 可用；
- [ ] 新权限中间件支持 sync/async、checkpointer 中断恢复、once/always(窄规则回调)/reject，且不可逆无始终允许；
- [ ] 旧 `HumanInTheLoopMiddleware` 完全未改动且测试无回归；
- [ ] 旧 `ToolPermissionPolicyMiddleware`、旧类型导出、旧测试/示例/文档引用已移除（仅迁移说明保留历史说明）；
- [ ] `Agent` 工厂冲突检测已适配新权限中间件；
- [ ] 文档、示例、COMPAT、CHANGELOG、多语言 README、迁移指南更新；
- [ ] CI 全绿，`0.1.4` 版本已按批准发布并给 freestudio 提供升级说明。

如对规则匹配细节、analyzer 同步/异步接口、审批协议字段、新中间件 API 细节或发布节奏有歧义，请先向发起者提出澄清与方案选择，确认后再实施与发版。
