# freestudio v0.1 Provider 与模型配置设计

> 状态：待人类评审
> 依据：条款 51–57、70、72

## 1. 支持范围

- v0.1 仅支持 **OpenAI-compatible** 协议（与 freechain 当前能力一致），不要求 Anthropic/Gemini 原生协议。
- 可接入：OpenAI、DeepSeek、Qwen、Kimi、vLLM、Ollama、LM Studio 及其他 OpenAI-compatible 网关/本地端点。
- 所有配置在 GUI 完成，不要求用户手改配置文件。

## 2. Provider 配置字段

| 字段 | 必填 | 说明 |
|---|---|---|
| 名称 | 是 | 显示名称，支持中文/空格等，遵循命名规则 |
| 协议类型 | 是 | v0.1 固定 `OpenAI-compatible`（为未来扩展留字段） |
| Base URL | 是 | 完整 API 根地址（例如 `http://localhost:11434/v1`） |
| API Key | 视 Provider | 通过 UI 添加时加密存储；界面只显示“已配置/脱敏”状态 |
| 自定义请求头 | 否 | 键值映射，非敏感；敏感值走凭据机制 |
| 额外请求参数 | 否 | JSON 对象，合并到模型请求体（不覆盖关键保护字段） |
| 本地/远程标记 | 是 | `local` / `remote`；决定隐私提示与数据外发确认 |
| 启用状态 | 是 | 启用/禁用 Provider |

### 连接测试
- `POST /providers/{id}/test`：
  - 检查 Base URL 可达性、鉴权有效性与模型列表/最小请求；
  - 返回成功/失败、耗时、可读错误（复用统一错误模型）；
  - 测试结果不写入日志中的密钥。

## 3. 模型配置字段

| 字段 | 说明 |
|---|---|
| 模型 ID | 上游模型标识（如 `deepseek-chat`） |
| 显示名称 | GUI 展示名称 |
| 上下文长度 | token 上限，用于上下文预算与压缩触发 |
| 最大输出 | 可空，模型最大输出 token |
| 能力标签 | `tool_calling`、`streaming`、`vision`、`reasoning` 等，支持自动探测并允许手动覆盖 |
| 思考强度列表 | 支持档位（如 low / medium / high / xhigh）；可探测或手动配置 |
| 默认思考强度 | 模型默认档位；策略见第 4 节 |
| 采样参数 | `temperature`、`top_p`、`top_k`、`min_p`、`frequency_penalty`、`presence_penalty`、`repetition_penalty`、`seed`、`stop`，放在 GUI 高级配置区，默认折叠，并透传给模型请求（`max_output` 映射到 `max_tokens`） |
| 启用状态 | 启用/禁用 |

## 4. 思考强度（Reasoning Effort）规则

参考 OpenCode 做法：
1. 尝试从 Provider/模型元数据获取支持的思考强度列表；
2. 优先采用模型自身的默认思考强度；
3. 若默认偏好不匹配（本项目默认偏好为 **medium 中等档**），则保留模型默认值，不做强行降级/升级；
4. 用户可在模型配置中显式覆盖默认档位；
5. 模型不支持推理能力时隐藏/忽略相关配置，不向请求发送无效参数。

## 5. 模型路由与 fallback

- 全局默认模型：应用级默认；模板可携带推荐模型；Agent/Sub Agent 可覆盖，会话内允许临时切换。
- **fallback 链**：每个 Agent 或会话可配置备用模型顺序；主模型失败/限流时按顺序切换，并在事件/日志记录切换事件（不展示 Token 费用）。
- 默认模型不存在或不可用时给出可操作错误提示，不静默改用未授权模型。

## 6. 隐私与本地/远程提示

- 每个 Provider 标注本地/远程，会话界面持续显示当前模型来源。
- 首次为某 Agent/会话启用远程 Provider 时提示“对话与工具结果将发送到该 Provider”，按 Provider/Agent 维度记住确认。
- 不承诺自动识别敏感数据；用户可选默认本地模型或“仅允许本地模型”模式。
- 本地模型模式下，除用户主动配置的远端能力外可离线工作。

## 7. 明确不做

- **不提供 Token/费用统计与估算**（基于 OpenAI-compatible 的 tokenizer 估算误差约 30%，无实际价值）；用户前往 Provider 控制台查看。
- 不集成各厂商 SDK，统一走 OpenAI-compatible 协议适配层。
- v0.1 不支持 Anthropic/Gemini 原生协议。

## 8. GUI 流程（对应前端设计）

1. 模型管理 → 供应商 → 添加供应商（可从国内/国外/本地预设选择或自定义）；
2. 填写名称、Base URL、API Key、本地/远程标记，自动获取或手动添加模型；
3. 填写或确认上下文长度、最大输出、能力标签、思考强度；
4. 高级配置折叠区可配置 temperature / top_p / top_k / min_p / frequency_penalty / presence_penalty / repetition_penalty / seed / stop；
5. 对单个模型执行连接测试，结果以居中弹框展示成功/失败、耗时、HTTP 状态与错误详情；
6. 选择默认模型/Agent 模型/fallback 链；
7. 首次切换远程 Provider 时弹出数据外发确认。

## 9. 安全要求

- 凭据加密落盘（优先系统安全存储/等效加密），不出现在导出包、日志、错误信息；
- 请求头/额外参数需校验，禁止覆盖内部鉴权/框架关键字段；
- 错误统一映射到错误模型，方便前端展示操作提示。
