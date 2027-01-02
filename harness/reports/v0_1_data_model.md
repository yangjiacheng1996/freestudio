# freestudio v0.1 SQLite 数据模型设计

> 状态：待人类评审
> 主库：`<storage>/data/freestudio.db`（WAL 模式，单一主库，按 `agent_id`/`session_id` 逻辑隔离）
> 版本：根清单与数据库均维护 `schemaVersion`，所有升级按顺序迁移且可回滚

## 1. 设计原则

- 会话、消息、运行、工具调用、事件、交互、Provider/模型配置、Agent 注册信息统一存于单一 SQLite。
- Agent 生产者定义（模型/提示词/工具/Skills 配置与 `default_workspace/`）保存在 `agents/<id>/`，SQLite 保存索引、元数据与运行数据；定义文件是 Agent 导出的主数据来源，SQLite 存储运行态。
- 凭据加密后存储，不进入导出包、不返回前端明文。
- 所有表使用稳定唯一 ID；软删除与审计字段（created_at/updated_at）统一。
- 索引与向量（后续记忆阶段）可从源数据重建，不作为不可替代的数据源。

## 2. 核心实体表

### 2.1 `schema_meta`
| 字段 | 类型 | 说明 |
|---|---|---|
| key | TEXT PK | 如 `schemaVersion`、`appVersion` |
| value | TEXT | 值 |
| updated_at | TEXT | ISO8601 |

### 2.2 `agent_templates`
内置只读模板（code/general/office/research），也保存用户 fork 的自定义模板。
| 字段 | 类型 | 说明 |
|---|---|---|
| id | TEXT PK | 模板 ID |
| name | TEXT | 显示名 |
| kind | TEXT | `builtin` / `custom` |
| version | TEXT | 模板版本号 |
| source_template_id | TEXT NULL | fork 来源 |
| config_json | TEXT | 模型/提示词/工具/Skills 四要素配置 |
| created_at / updated_at | TEXT | 时间 |

### 2.3 `agents`
| 字段 | 类型 | 说明 |
|---|---|---|
| id | TEXT PK | Agent ID（与磁盘目录映射） |
| name | TEXT | 展示名 |
| type | TEXT | `main` / `sub`（Sub Agent 禁止定时任务） |
| template_id | TEXT NULL | 来源模板 |
| template_version | TEXT NULL | 来源模板版本 |
| config_path | TEXT | `agents/<id>/` 相对路径 |
| enabled | INTEGER | 0/1 |
| created_at / updated_at | TEXT | 时间 |

唯一性约束：名称按 `NFKC + casefold` 规范化后的唯一性由 runtime 校验并写入 `name_key` 字段（TEXT UNIQUE）。

### 2.4 `provider_configs` 与 `models`
`provider_configs`：
| 字段 | 类型 | 说明 |
|---|---|---|
| id | TEXT PK | Provider ID |
| name | TEXT | 名称 |
| protocol | TEXT | v0.1 固定 `openai_compatible` |
| base_url | TEXT | Base URL |
| headers_json | TEXT | 自定义请求头（非敏感） |
| extra_params_json | TEXT | 额外请求参数 |
| is_local | INTEGER | 本地/远程标识（隐私提示用） |
| credential_ref | TEXT NULL | 指向加密凭据存储引用 |
| enabled | INTEGER | 0/1 |
| last_test_status / last_test_at | TEXT | 连接测试记录 |

`models`：
| 字段 | 类型 | 说明 |
|---|---|---|
| id | TEXT PK | 模型记录 ID |
| provider_id | TEXT FK | 所属 Provider |
| model_id | TEXT | 上游模型 ID |
| display_name | TEXT | 展示名 |
| context_length | INTEGER | 上下文长度 |
| max_output | INTEGER NULL | 最大输出 |
| capabilities_json | TEXT | tool_calling/streaming/vision/reasoning 等能力标签 |
| reasoning_efforts_json | TEXT | 支持的思考强度列表（可探测/手动） |
| default_reasoning_effort | TEXT NULL | 模型默认档位 |
| settings_json | TEXT | temperature/top_k 等高级参数与默认 |
| enabled | INTEGER | 0/1 |
| created_at / updated_at | TEXT | 时间 |

### 2.5 `credentials`（加密凭据）
| 字段 | 类型 | 说明 |
|---|---|---|
| id | TEXT PK | 凭据引用 ID |
| scope | TEXT | `provider` / `mcp` / `sync` 等 |
| ciphertext | BLOB | 加密后的密钥 |
| nonce / alg / key_ref | TEXT/BLOB | 加密元信息 |
| created_at / updated_at | TEXT | 时间 |

### 2.6 `workspaces`
| 字段 | 类型 | 说明 |
|---|---|---|
| id | TEXT PK | 工作区 ID |
| agent_id | TEXT FK | 所属 Agent |
| kind | TEXT | `default` / `external` |
| path | TEXT | 默认工作区相对路径或外部路径（按平台规范保存） |
| is_active | INTEGER | 当前生效工作区 |
| created_at / updated_at | TEXT | 时间 |

### 2.7 `sessions`
| 字段 | 类型 | 说明 |
|---|---|---|
| id | TEXT PK | 会话 ID |
| agent_id | TEXT FK | 所属 Agent |
| workspace_id | TEXT FK NULL | 当前工作区（默认/外部） |
| title | TEXT | 会话标题 |
| status | TEXT | `idle` / `running` / `waiting_input` / `error` |
| parent_session_id | TEXT NULL | Sub Agent 派生关系（顶层会话为 NULL） |
| subagent_type | TEXT NULL | 子会话的 Sub Agent 类型（`general` / `explore` / 自定义） |
| parent_tool_call_id | TEXT NULL | 派生该子会话的父会话 `subagent` 工具调用 ID |
| model_pk | TEXT NULL | 子会话继承/覆盖的模型 pk（顶层会话可为空） |
| last_seq | INTEGER | 事件序号游标 |
| created_at / updated_at | TEXT | 时间 |

### 2.8 `runs`
| 字段 | 类型 | 说明 |
|---|---|---|
| id | TEXT PK | 一次执行 Run ID |
| session_id | TEXT FK | 所属会话 |
| agent_id | TEXT FK | 执行 Agent |
| parent_run_id | TEXT NULL | Sub Agent 父 Run |
| status | TEXT | `queued` / `running` / `completed` / `failed` / `cancelled` / `interrupted` |
| trigger | TEXT | `user` / `schedule` / `subagent` |
| checkpoint_ref | TEXT NULL | 关联 checkpoint 标识 |
| error_code / error_message | TEXT NULL | 失败信息 |
| started_at / finished_at | TEXT | 时间 |

### 2.9 `messages`
| 字段 | 类型 | 说明 |
|---|---|---|
| id | TEXT PK | 消息 ID |
| session_id | TEXT FK | 所属会话 |
| run_id | TEXT NULL FK | 所属 Run |
| role | TEXT | `user` / `assistant` / `tool` / `system` |
| content_json | TEXT | 结构化内容块（文本/推理引用/工具引用等） |
| status | TEXT | 消息状态 |
| created_at | TEXT | 时间 |
| seq | INTEGER | 会话内顺序（唯一索引 session_id, seq） |

### 2.10 `events`
持久事件日志（用于 SSE 重放与审计）。
| 字段 | 类型 | 说明 |
|---|---|---|
| id | TEXT PK | 事件 ID |
| session_id | TEXT FK | 所属会话 |
| run_id | TEXT NULL | 所属 Run |
| seq | INTEGER | 会话内递增序号 |
| type | TEXT | 事件类型 |
| payload_json | TEXT | 事件载荷（不含凭据） |
| created_at | TEXT | 时间 |

唯一索引 `(session_id, seq)`。

### 2.11 `tool_calls`
| 字段 | 类型 | 说明 |
|---|---|---|
| id | TEXT PK | 工具调用 ID |
| run_id | TEXT FK | 所属 Run |
| message_id | TEXT NULL | 触发工具调用的 assistant 消息 |
| tool_name | TEXT | 工具名 |
| args_json | TEXT | 参数 |
| permission_action | TEXT NULL | 权限判定动作（read/write/delete/move/shell/...，schemaVersion 4 新增） |
| permission_resources_json | TEXT NULL | 权限判定资源 JSON 数组（schemaVersion 4 新增） |
| permission_effect | TEXT NULL | allow/ask/deny 最终效果（schemaVersion 4 新增） |
| permission_source | TEXT NULL | rule/guardrail/default/irreversible/human 等来源（schemaVersion 4 新增） |
| permission_reason | TEXT NULL | 判定原因（schemaVersion 4 新增） |
| risk_level | TEXT | 旧版静态风险列（已废弃，仅保留兼容旧库，不参与判定） |
| approval_mode | TEXT | 旧版模式列（已废弃，仅保留兼容旧库，不参与判定） |
| status | TEXT | pending/awaiting_approval/running/completed/failed/rejected/cancelled |
| result_json | TEXT | 结果与渲染契约 |
| started_at / finished_at | TEXT | 时间 |

### 2.12 `interactions`
| 字段 | 类型 | 说明 |
|---|---|---|
| id | TEXT PK | 交互 ID（与协议 `id` 对应） |
| session_id | TEXT FK | 所属会话 |
| run_id | TEXT NULL | 所属 Run |
| tool_call_id | TEXT NULL | 关联工具调用 |
| kind | TEXT | `tool_approval` / `question` |
| request_json | TEXT | 通用交互协议请求载荷 |
| response_json | TEXT NULL | 回答载荷 |
| status | TEXT | pending/resolved/cancelled |
| created_at / resolved_at | TEXT | 时间 |

### 2.12a `subagent_reports`（schemaVersion 3）
| 字段 | 类型 | 说明 |
|---|---|---|
| id | TEXT PK | 回报 ID |
| parent_session_id | TEXT FK | 父会话（`ON DELETE CASCADE`） |
| child_session_id | TEXT | 子会话 ID |
| parent_run_id | TEXT NULL | 触发子任务/续接的父 run ID |
| tool_call_id | TEXT NULL | 父会话 `subagent` 工具调用 ID |
| agent | TEXT | 子 Agent 类型 |
| description | TEXT | 子任务标签 |
| body | TEXT | 子会话最终文本/错误/取消说明 |
| state | TEXT | `completed` / `failed` / `cancelled` |
| status | TEXT | `pending` / `delivered` / `discarded` |
| message_id | TEXT NULL | 投递到父会话的 `subagent_result` 消息 ID |
| created_at / delivered_at | TEXT | 创建/投递时间 |

父会话仅在空闲且无待处理交互/暂存回滚时投递 pending 回报并自动续跑；子会话独立运行但继承父 Agent 的权限预设/规则，其审批与提问交互统一路由到根主会话的 `interactions` 行（请求 metadata 携带 `origin_session_id` 等来源信息），`sessions` 中 `parent_session_id` 形成派生树，删除父会话时级联删除子会话。数据库 `schemaVersion` 由 2 升至 3。

### 2.12b 权限模型与 schemaVersion 4 变更
- `agents/<id>/agent.json` 的权限配置改为 `permission: {preset: "standard"|"strict"|"free", rules: [{action, resource, effect}]}`；`free` 为默认关闭、需显式确认的自由模式（取消审批弹窗，但保留工具自身文件/工作区限制并以 `source=free_mode` 审计）；旧 `tool_permission`（mode/risk_levels/remember_choices）仅作迁移读取，不再写入。
- `tool_calls` 新增 `permission_action`、`permission_resources_json`、`permission_effect`、`permission_source`、`permission_reason` 五列（`schemaVersion` 3→4），替代原静态 `risk_level`/`approval_mode` 语义；旧列保留兼容既有数据库。
- `interactions.request_json.metadata` 对子会话上报的交互增加 `origin_session_id` / `origin_subagent_type` / `origin_subagent_title`；`events` 新增 `tool_permission.decision` 与 `interaction.routed` 审计事件。

### 2.13 `schedules`（SCH-01/SCH-02，schemaVersion 8）
- 仅允许 `agent_id` 外键关联 `agents.type = 'main'`，并必须显式指定属于同一 main Agent 的主会话 `session_id`；insert/update trigger 在数据库层强制执行，Sub Agent 及其会话禁止定时任务。
- SCH-01 字段：id、agent_id、session_id、cron（五段式）、timezone、prompt、enabled、next_run_at、last_run_at、last_status、created_at/updated_at。
- SCH-02 增加：running、missed、overlap_mode（skip/queue）、retry_count、consecutive_failures、last_error、last_error_code、last_run_id，并增加 due 查询索引；运行中禁止修改四元组或删除任务。
- SCH-02 提供 runtime 实际调度、missed 补跑/跳过、有限重试、连续失败暂停与会话内通知。

### 2.14 记忆/笔记表（已取消）
- 当前项目不实现 RAG 知识库、向量检索或笔记表，不引入 `knowledge_bases`、`documents`、`chunks`、`embeddings` 或 FTS5 RAG 索引；
- Store 命名空间数据仅作为 runtime 内部结构化状态，不作为 RAG 或笔记功能。

## 3. Checkpoint 与持久化

- 图运行 checkpoint 按条款 24 在步骤/工具边界落盘，恢复语义至少一次 + 工具幂等；
- 优先通过适配层复用 freegraph SQLite checkpointer 并与 `data/freestudio.db` 保持单一主库原则（使用同库不同表前缀/命名空间，具体实现遵循 freegraph 能力；若上游要求独立文件需按条款 21/23 向上游提出并由人类决策）。

## 4. 迁移与兼容

- 根清单与 `schema_meta.schemaVersion` 一致；启动时检查：
  - 小于当前版本：自动备份 → 顺序迁移 → 成功更新版本；失败回滚；
  - 大于当前版本：拒绝写入并提示升级（禁止静默降级）。
- 所有配置与表结构变更必须递增 `schemaVersion` 并提供迁移脚本与测试。
- 删除文档/会话等需支持软删除或清理策略，清理需人类确认（破坏性数据操作）。

## 5. Agent 独立导出包中的 SQLite 数据

- 默认定义包不含运行时 SQLite；需要完整迁移时，在用户显式勾选后从主库按 `agent_id` 以只读事务/一致性快照导出 `data/agent.sqlite3`。
- 导出范围（按选择）：`sessions`、`messages`、`runs`、`events`、`tool_calls`、`interactions`、该 Agent 的 Store 命名空间数据、默认工作区（可选）；
- 不导出：RAG 知识库、笔记、凭据密钥、Runtime 全局配置及相关检索索引。
- 导入：校验 `manifest.json` 格式版本与 `schemaVersion`；安全解压 Agent 目录到 `agents/<id>/`；`agent.sqlite3` 在单一事务中校验并合并进 `data/freestudio.db`；ID 冲突重映射并记录映射，禁止覆盖其他 Agent；完成后清理临时 `agent.sqlite3`。
