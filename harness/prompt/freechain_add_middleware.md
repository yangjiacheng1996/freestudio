# freechain 中间件与交互能力补充开发提示词

> 历史说明：本提示词的交付项（文件系统扩展、通用用户交互协议、`ToolPermissionPolicyMiddleware`、`AskUserQuestionMiddleware`）已随 freechain `0.1.3` 发布。后续 freestudio 暂停开发，工具权限策略将按新宪法条款 103 重构为 `action + resource + effect` 规则引擎，`ToolPermissionPolicyMiddleware` 将在 `0.1.4` 中移除；新的独立提示词见同目录 `freechain_permission_policy_v2.md`。本文件保留作为第一批交付的历史记录。

你是 freechain 项目的 PM（项目经理智能体）。请先阅读 freechain 仓库中的 `AGENTS.md` 与相关文档，严格遵守其中的开发规范、依赖红线、测试规范与决策流程，然后完成下面三项能力建设。

---

## 一、背景与目标

freechain 是构建在 freegraph 图运行时之上的智能体框架，提供 ReAct Agent Loop、双轨中间件（node track + wrapper track）、工具系统、检查点持久化、中断恢复与 Store 等能力。

下游有一个基于 freechain 构建的桌面端智能体应用，其核心编码智能体需要补齐三项通用能力：

1. **文件操作能力不完整**：现有 `FilesystemMiddleware` 只提供 `ls`、`read_file`、`write_file`、`edit_file`，缺少编码类智能体高频需要的删除文件、移动/重命名文件、应用补丁能力。
2. **缺少复杂工具权限策略能力**：现有 `HumanInTheLoopMiddleware` 只提供简单的工具调用中断审批（`interrupt_on` + approve/edit/reject/respond），缺少面向工具的“风险分级 + 审批模式 + 会话内记住选择”的策略层。
3. **缺少通用用户交互与提问能力**：下游希望智能体能够主动向用户提出选择题/多选题/自由文本问题（类似 OpenCode 的 question 能力），并与复杂工具审批共用一致的“暂停—弹框—恢复”机制。

这三项能力都具备跨应用复用性和行业通用性，因此应在 freechain 上游实现，而不是由下游应用各自重复实现。

### 重要约束：`HumanInTheLoopMiddleware` 保持冻结

- `HumanInTheLoopMiddleware` 与 LangChain 的同名中间件在核心字段和语义上保持一致（`interrupt_on`、审批载荷、`approve` / `edit` / `reject` / `respond` 决策、checkpointer 中断恢复等），目的是**降低 LangChain 用户迁移到 freechain 的成本**，并保持现有公开契约稳定。
- **不要把 `HumanInTheLoopMiddleware` 重写为复杂权限策略或通用提问中间件**，也不要要求它复用新的通用交互协议。
- 现有 `HumanInTheLoopMiddleware` 必须保持原样兼容：公开 API、字段、载荷结构、行为、现有测试、文档与示例不得回归。很多用户只需要简单的 HITL，不需要复杂的权限体系。
- 复杂工具审批需求和通用提问需求，由下面新增的**通用用户交互协议**以及**两个新中间件**（`ToolPermissionPolicyMiddleware`、`AskUserQuestionMiddleware`）实现。

请完成以下四个交付项（文件扩展、通用交互协议、权限策略中间件、提问中间件），保持 freechain 现有设计风格与 API 约定，不破坏已有行为与测试。

---

## 二、交付项 1：扩展 `FilesystemMiddleware`

### 2.1 需求

在现有 `FilesystemMiddleware` 中增加以下工具（保持与现有工具相同的 `root_path` 根目录限制与虚拟绝对路径语义）：

1. **`delete_file(path: str)`**
   - 删除根目录内的单个普通文件。
   - 拒绝删除目录（目录删除必须显式使用其他接口或返回清晰错误，不得递归删除）。
   - 路径穿越（`..`、`~`、绝对路径逃逸）、符号链接逃逸必须拒绝。
   - 文件不存在、目标不是普通文件时抛出清晰的 `ToolException`。

2. **`move_file(source: str, destination: str, overwrite: bool = False)`**
   - 在根目录内移动/重命名文件；支持跨子目录移动，自动创建目标父目录。
   - 若目标已存在且 `overwrite=False`，拒绝覆盖并报错；`overwrite=True` 时才允许覆盖。
   - 拒绝移动到根目录之外，拒绝路径穿越与符号链接逃逸。
   - 只有**源和目标都**解析到根目录内部才允许执行。
   - 源不存在或不是普通文件时报错。

3. **`apply_patch(patch: str)`**
   - 对根目录内文本文件应用统一 diff 格式补丁（至少支持标准 `---` / `+++` / `@@` hunk 的文本文件修改），实现精确匹配替换。
   - 路径解析必须严格限定在根目录内，拒绝绝对路径、`..`、`~` 与符号链接逃逸。
   - 若补丁有任何 hunk 无法精确匹配、目标文件不存在、上下文不匹配，必须**整体失败且不修改任何文件**。
   - 修改必须采用安全写入策略（如先写临时文件再原子替换），避免失败时留下半写文件。
   - 返回清晰的变更摘要（修改了哪些文件或错误原因）。
   - 若实现复杂度较高，可与人类确认是否支持有限的补丁子集，但必须明确文档化边界，不得静默忽略无法处理的 hunk。

### 2.2 与现有行为的关系

- `read_only=True` 时：不仅省略原有写工具，也必须省略 `delete_file`、`move_file`、`apply_patch`，只保留 `ls`、`read_file`。
- 所有新工具必须继续使用 `ToolException` 报告业务错误，不能静默吞错。
- 工具名称、参数 schema 与描述必须清晰可读，便于模型调用与人类理解。
- 不得引入不必要的第三方依赖；如需 patch 解析，优先实现轻量、可测试的内部解析逻辑，符合仓库依赖策略。

### 2.3 测试与验收

必须补充并通过以下测试：

- 根目录内正常删除、移动、重命名、补丁应用；
- `read_only=True` 时新工具不存在；
- 路径穿越、绝对路径逃逸、符号链接逃逸全部被拒绝；
- `move_file` 目标存在时的 `overwrite` 行为；
- 删除目录被拒绝；
- 补丁不匹配或部分失败时文件内容保持原样（原子性）；
- 原有 `ls`、`read_file`、`write_file`、`edit_file` 行为与测试不回归；
- 文档与示例更新。

---

## 三、交付项 2：通用用户交互协议（选择题/表单协议）

### 3.1 目标与适用范围

抽取一个**独立的通用用户交互协议与共享实现**（不是 AgentMiddleware，不依赖 `HumanInTheLoopMiddleware`），供以下两个新中间件共同复用：

- `ToolPermissionPolicyMiddleware`（交付项 3）的复杂工具审批弹框；
- `AskUserQuestionMiddleware`（交付项 4）的通用提问弹框。

统一定义“暂停等待用户填写选择题/表单 → 恢复运行”的载荷（request）与回答（response）schema、中断/恢复辅助函数与回答校验逻辑。

**不得修改或重构 `HumanInTheLoopMiddleware` 来实现本协议**；现有 HITL 继续使用原有载荷与逻辑，保持完全兼容。

### 3.2 通用交互协议要求

定义面向 UI 与运行时之间的通用交互载荷与响应 schema，至少包含：

- `version`：协议版本字段，便于未来扩展且不破坏旧前端；
- `kind`：区分交互类型，例如 `tool_approval`（复杂工具审批）与 `question`（用户提问）；
- `id`：交互请求唯一标识；
- `title` / `description`：弹框标题与说明；
- `fields` / `questions`：支持**多问题/多字段**，每个问题至少包含：
  - `id`（对应回答的键）；
  - `label` / 问题文本；
  - 类型：单选、多选、自由文本、布尔等；
  - `options`：预设选项列表（返回值与展示文案，可含描述）；
  - `allow_custom`：是否允许用户在预设选项之外自行输入；
  - `required`、`default` 等校验/默认值信息（按需）；
- `metadata` / 上下文：如关联的工具名、工具参数、来源等；
- 回答必须按同一 schema 结构化返回（例如按键值映射的 answers），并进行合法性校验；非法回答应要求重新填写或返回明确错误，不能静默忽略。

### 3.3 共享实现要求

- 基于 freegraph 的 `interrupt(payload)` 与 `Command(resume=response)` 实现共享的中断/恢复辅助逻辑；需要 checkpointer 时明确报错。
- 必须支持同步与异步路径。
- 统一处理取消、空回答、非法回答、重启后恢复等边界情况（具体行为需明确文档化与测试）。
- 交互事件应可观测、可持久化；不得在日志或载荷中泄露敏感信息。
- 不得引入厂商 SDK 或违反 freechain 依赖红线。
- 不要求现有 `HumanInTheLoopMiddleware` 迁移到该协议，避免破坏其 LangChain 兼容契约。

### 3.4 测试与验收

- 协议 schema 对单选、多选、自由文本、自定义输入、布尔、多问题/多字段的回答与校验测试；
- 共享中断/恢复辅助函数在 sync/async 与 checkpointer 下的测试；
- 取消、非法回答、重启恢复等边界测试；
- 确认 `HumanInTheLoopMiddleware` 的现有测试全部保持原样通过（不被本协议修改影响）；
- 文档更新，明确协议 schema 与版本管理。

---

## 四、交付项 3：`ToolPermissionPolicyMiddleware`（工具权限策略中间件）

### 4.1 需求

新增一个通用中间件（建议命名 `ToolPermissionPolicyMiddleware`，也可按仓库命名习惯调整），在工具真正执行前依据“工具风险等级 + 审批模式 + 会话内记忆”决定是否允许执行、自动放行或中断请求人类审批。

该中间件必须复用交付项 2 的通用用户交互协议来发起人类审批弹框，但**不得依赖或修改 `HumanInTheLoopMiddleware` 的内部实现**。

#### 4.1.1 工具风险等级

- 每个工具可声明或映射风险等级：`read`（只读）、`write`（写入）、`high`（高风险）。
- 支持通过工具名、通配符/列表或显式覆盖配置风险等级。
- 未显式配置的工具必须有**安全默认策略**（默认按高风险或要求审批，不得默认高风险自动放行；具体默认值需在文档中明确）。
- 读类工具默认允许执行；写入类和高风险类按审批模式处理。

#### 4.1.2 三种审批模式

1. **严格模式（strict）**
   - 写入类（write）和高风险类（high）工具每次执行前都必须中断并等待人类审批。
   - 只读类（read）工具允许直接执行。

2. **Smart 模式（smart）**
   - 写入类和高风险类工具在执行前，由一个可配置的“审批决策模型/回调”判断是否可以直接执行还是需要人类审批。
   - 决策模型必须支持通过参数注入（符合 freechain 零厂商 SDK 约束，不绑定特定 Provider）。
   - 决策不可用、返回格式解析失败或结果不明确时，必须 **fail-closed**（请求人类审批），不得静默放行。
   - 决策结果应可观测（例如记录决策摘要/事件），便于调试与审计。

3. **宽松模式（loose）**
   - 全部放开，所有工具自动 approve 执行，不发起审批中断。

#### 4.1.3 会话内记住选择

- 当人类审批工具调用时，除了单次允许/拒绝外，应支持“本次会话内记住此选择”：
  - “本会话始终允许该工具”；
  - “本会话始终拒绝该工具”（或等价语义）。
- 记住的选择必须在当前会话/线程作用域内生效，并可通过状态持久化（需与 checkpointer 配合，符合 freechain 的持久化与断点续跑设计）。
- 必须提供清理/重置会话记忆的接口或策略，且不得跨会话意外泄露。
- 审批交互通过交付项 2 的通用协议发起，使用 freegraph 中断/恢复机制；需要审批时明确要求 checkpointer。

#### 4.1.4 与现有 `HumanInTheLoopMiddleware` 的关系

- **现有 `HumanInTheLoopMiddleware` 保持不变**，二者是并存的独立中间件：
  - 需要简单、LangChain 兼容审批的用户继续使用 `HumanInTheLoopMiddleware`；
  - 需要风险分级、审批模式、会话记忆的用户使用 `ToolPermissionPolicyMiddleware`。
- 不得修改 `HumanInTheLoopMiddleware` 的公开 API、载荷、行为、测试与文档契约。
- 若用户在同一个 Agent 中同时配置两个中间件并覆盖了同一工具的审批：必须明确文档化行为，最好在初始化/配置阶段检测冲突并 fail-fast 报错，避免双重中断或决策冲突。
- 支持 sync 与 async Agent 路径（与 freechain 现有中间件异步约定一致）。

### 4.2 配置与 API 期望（可按仓库风格细化并在文档中说明）

至少能够配置：

- 审批模式：strict / smart / loose；
- 工具风险映射或风险声明方式；
- Smart 模式的决策模型/回调；
- 记住选择的开关与作用域；
- 工具名匹配规则与例外规则；
- 与 HITL 的重叠冲突处理策略（或明确禁止同时配置）。

### 4.3 约束与安全要求

- 必须遵守 freechain 依赖红线：不引入厂商 SDK、不引入 LangChain/LangGraph 依赖、不读取环境变量、不做隐式主动外网请求。
- Smart 模式使用决策模型时应遵循 freechain 现有模型适配方式，不破坏零密钥/离线测试能力。
- 中间件必须遵循 freechain 双轨中间件模型，在 `wrap_tool_call` 或等价安全位置拦截，不能只在文档层约束。
- 任何审批中断载荷必须清晰标明：工具名、风险等级、参数、审批原因/模式等信息（不泄露不必要的敏感信息）。
- 审批失败、中间件配置错误等必须显式报错（参考现有 `ToolMiddlewareError` 语义），不得绕过策略执行高风险工具。

### 4.4 测试与验收

必须补充并通过以下测试：

- 三种审批模式下 read / write / high 工具的行为矩阵；
- Smart 模式：模型批准、拒绝、解析失败 fail-closed、离线测试替身；
- 严格模式每次写入/高风险均中断，恢复后可继续/拒绝（若支持编辑参数则测试编辑路径）；
- 宽松模式全部自动执行且不产生中断；
- 审批中断使用通用交互协议载荷并通过 schema 校验；
- 会话内记住允许/拒绝在本会话生效、跨会话不泄露、状态可持久化/恢复；
- 与 checkpointer 配合的中断与恢复测试；
- sync 与 async 路径测试；
- 与 `HumanInTheLoopMiddleware` 共存/冲突配置行为符合文档（无双重中断或 fail-fast）；
- `HumanInTheLoopMiddleware` 原有测试全部不回归；
- 文档与示例更新。

---

## 五、交付项 4：`AskUserQuestionMiddleware`（通用提问中间件）

### 5.1 需求

新增 `AskUserQuestionMiddleware`（如果仓库命名习惯不同可调整，但必须是**新增独立中间件**），为智能体提供主动向用户提问的能力：

- 智能体可在执行过程中发起一个或多个问题，支持单选、多选、自由文本、允许自定义输入、多个问题同时提交；
- 调用时通过交付项 2 的通用交互协议触发 `interrupt`，等待用户回答后恢复执行，并将结构化答案返回给智能体继续推理；
- 可注册为工具（建议默认工具名 `ask_user_question` 或 `question`，可配置），名称与 schema 需文档化；
- **不得修改或依赖 `HumanInTheLoopMiddleware` 的内部实现**；它是独立新增中间件；
- 必须要求 checkpointer，中断/恢复约定与通用协议一致；同步与异步 Agent 路径都必须支持；
- 运行中并发/多次提问的处理规则需明确并有测试（例如同一时刻只允许一个待回答交互，其他排队或报错，按 freegraph 实际能力设计）；
- 等待期间用户取消、非法回答、进程重启后恢复等边界情况需有明确行为与测试；
- 不得在提问/回答中泄露敏感信息到日志；交互事件应可观测、可持久化。

### 5.2 测试与验收

必须补充并通过以下测试：

- 通用交互协议 schema 的单选、多选、自由文本、自定义输入、多字段回答与校验（可复用协议层测试并覆盖中间件集成）；
- `AskUserQuestionMiddleware` 在 sync/async Agent 中发起提问、中断、恢复并返回结构化答案；
- 多问题与非法回答校验、取消/拒绝场景；
- 并发提问的排队/报错行为明确且测试覆盖；
- 与 checkpointer 持久化与断点恢复测试；
- `HumanInTheLoopMiddleware` 全部原有测试不回归，且 HITL 行为/载荷未被改变；
- 文档与示例更新（包含一个离线可运行的交互示例）。

---

## 六、开发流程与交付要求

1. **先调研与设计**：阅读 freechain 现有 `FilesystemMiddleware`、`HumanInTheLoopMiddleware`、`AgentMiddleware`、中间件状态 schema、checkpointer 测试与文档规范；先给出简要实现方案（含 API、状态字段、错误类型、通用交互协议 schema、与 HITL 并存关系）并经人类确认后再编码。
2. **按里程碑交付**：先完成交付项 1（文件操作扩展），再完成交付项 2（通用用户交互协议），然后完成交付项 3（`ToolPermissionPolicyMiddleware`），最后完成交付项 4（`AskUserQuestionMiddleware`）；每项都需有可运行测试与文档更新。
3. **不要破坏兼容性**：现有 18 个中间件的行为、导出符号、示例与测试不得回归；特别是 `HumanInTheLoopMiddleware` 必须保持原有 API、字段和载荷兼容，不得改为依赖新协议；如必须做破坏性变更，先向人类申请。
4. **遵守 freechain 宪法**：以仓库内 `AGENTS.md` 为最高准则；本提示词未覆盖之处按 `AGENTS.md` 执行。
5. **验收清单**：
   - [ ] `FilesystemMiddleware` 新增工具与原子补丁行为通过全部测试；
   - [ ] 通用用户交互协议（schema、校验、中断/恢复、版本化）通过完整测试；
   - [ ] `ToolPermissionPolicyMiddleware` 三种模式与会话记忆通过全部测试，审批弹框使用通用协议；
   - [ ] `AskUserQuestionMiddleware` 提问能力通过全部测试，使用通用协议；
   - [ ] `HumanInTheLoopMiddleware` 保持冻结：API、载荷、行为与全部既有测试无回归；
   - [ ] 同步/异步路径、checkpointer 中断恢复、fail-closed 行为验证通过；
   - [ ] 依赖红线、零环境变量读取、无隐式外网等检查通过；
   - [ ] README/文档/示例与变更记录更新；
   - [ ] 全部既有测试通过。

如有需求歧义（例如补丁格式支持范围、默认风险等级、通用交互协议字段命名与多问题并发策略、工具命名、与 HITL 冲突策略），请先向人类提出澄清问题，确认后再实现。
