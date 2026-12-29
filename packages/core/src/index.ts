import type { RuntimeHealth } from "@freestudio/shared";

export { API_PROTOCOL_VERSION, type RuntimeHealth } from "@freestudio/shared";

export interface RuntimeConnection {
  baseUrl: string;
  instanceId: string;
  token: string;
}

export interface ProviderApiModel {
  id: string;
  name: string;
  protocol: string;
  base_url: string;
  headers: Record<string, string>;
  extra_params: Record<string, unknown>;
  is_local: boolean;
  enabled: boolean;
  has_credential: boolean;
  last_test_status: string | null;
  last_test_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ModelApiModel {
  id: string;
  provider_id: string;
  model_id: string;
  display_name: string;
  context_length: number;
  max_output: number | null;
  capabilities: Record<string, unknown>;
  reasoning_efforts: string[];
  default_reasoning_effort: string | null;
  settings: Record<string, unknown>;
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface CreateModelInput {
  provider_id: string;
  model_id: string;
  display_name: string;
  context_length: number;
  max_output?: number | null;
  capabilities?: Record<string, unknown>;
  reasoning_efforts?: string[];
  default_reasoning_effort?: string | null;
  settings?: Record<string, unknown>;
  enabled?: boolean;
}

export interface ProviderTestResult {
  ok: boolean;
  status_code: number | null;
  latency_ms: number;
  message: string;
}

export type ModelTestResult = ProviderTestResult;

export interface CreateProviderInput {
  name: string;
  base_url: string;
  api_key?: string;
  headers?: Record<string, string>;
  extra_params?: Record<string, unknown>;
  is_local?: boolean;
  enabled?: boolean;
}

export interface TemplateApiModel {
  id: string;
  name: string;
  version: string;
  description: string;
  config: Record<string, unknown>;
  kind?: "builtin" | "custom";
  source_template_id?: string | null;
}

export interface AgentApiModel {
  id: string;
  name: string;
  type: string;
  template_id: string | null;
  template_version: string | null;
  config_path: string;
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface SystemPromptVersionApiModel {
  content: string;
  saved_at: string;
}

export interface AgentDetailApiModel extends AgentApiModel {
  model_pks: string[];
  default_model_pk: string | null;
  fallback_model_pks?: string[];
  local_only?: boolean;
  system_prompt: string;
  template_system_prompt: string;
  template_latest_version?: string | null;
  template_update_available?: boolean;
  system_prompt_history?: SystemPromptVersionApiModel[];
  workspace_kind: "default" | "external";
  workspace_path: string;
  default_workspace_path: string;
  workspace_shared_with: string[];
}

export interface UpdateAgentInput {
  name?: string;
  model_pks?: string[];
  default_model_pk?: string | null;
  fallback_model_pks?: string[];
  local_only?: boolean;
  system_prompt?: string;
}


export interface SkillApiModel {
  name: string;
  description: string;
  path: string;
  enabled: boolean;
  valid: boolean;
  error: string | null;
}

export interface AgentSkillsApiModel {
  agent_id: string;
  skills_dir: string;
  enabled: string[];
  skills: SkillApiModel[];
}

export interface SkillUpsertInput {
  name: string;
  description: string;
  body: string;
  enabled?: boolean;
}

export interface McpConfigApiModel {
  agent_id: string;
  config_path: string;
  content: string;
}

export type McpServerStatusValue = "connected" | "disabled" | "error";

export interface McpServerStatusApiModel {
  name: string;
  description: string;
  transport: string;
  enabled: boolean;
  status: McpServerStatusValue;
  tools: string[];
  error: string | null;
  latency_ms: number;
}

export interface CustomToolFileApiModel {
  path: string;
  content: string;
  valid: boolean;
  error: string | null;
  tool_names: string[];
}

export interface CustomToolDefinitionApiModel {
  name: string;
  description: string;
  file: string;
  parameters: Record<string, unknown>;
  trusted: boolean;
}

export interface AgentToolsApiModel {
  agent_id: string;
  tools_dir: string;
  trusted_tools: string[];
  valid: boolean;
  errors: string[];
  files: CustomToolFileApiModel[];
  tools: CustomToolDefinitionApiModel[];
}

export interface McpTestApiModel {
  ok: boolean;
  server: string;
  tools: string[];
  message: string;
  latency_ms: number;
}

export interface WorkspaceApiModel {
  agent_id: string;
  workspace_id: string;
  kind: "default" | "external";
  path: string;
  default_path: string;
  shared_with: string[];
}

export interface DirectoryEntryApiModel {
  name: string;
  path: string;
}

export interface DirectoryListingApiModel {
  path: string;
  parent: string | null;
  home: string;
  entries: DirectoryEntryApiModel[];
}

export type PermissionPreset = "standard" | "strict";
export type PermissionEffect = "allow" | "ask" | "deny";

export interface PermissionRuleApiModel {
  action: string;
  resource: string;
  effect: PermissionEffect;
}

export interface ToolPermissionsApiModel {
  agent_id: string;
  preset: PermissionPreset;
  rules: PermissionRuleApiModel[];
  guardrails: PermissionRuleApiModel[];
}

export interface UpdateToolPermissionsInput {
  preset: PermissionPreset;
  rules: PermissionRuleApiModel[];
}

export interface EventCursorApiModel {
  cursor: number;
}

export interface SessionModelOptionApiModel {
  id: string;
  model_id: string;
  display_name: string;
  provider_id: string;
  provider_name: string;
  is_local: boolean;
  context_length: number;
  capabilities: Record<string, unknown>;
}

export interface SessionModelInfoApiModel {
  session_id: string;
  model_pk: string | null;
  model_id: string | null;
  display_name: string | null;
  provider_id: string | null;
  provider_name: string | null;
  is_local: boolean;
  local_only: boolean;
  fallback_model_pks: string[];
  options: SessionModelOptionApiModel[];
}

export interface SessionApiModel {
  id: string;
  agent_id: string;
  workspace_id: string | null;
  title: string;
  status: string;
  parent_session_id: string | null;
  subagent_type?: string | null;
  parent_tool_call_id?: string | null;
  model_pk?: string | null;
  created_at: string;
  updated_at: string;
}

export interface SubagentSessionApiModel extends SessionApiModel {
  summary: string;
  last_run_status: string | null;
  last_run_error: string | null;
}

export interface MessageImageApiModel {
  data_url: string;
  filename?: string | null;
  mime_type?: string | null;
}

export interface MessageApiModel {
  id: string;
  session_id: string;
  run_id: string | null;
  role: string;
  content: {
    type?: string;
    text?: string;
    images?: MessageImageApiModel[];
    reasoning?: string;
    compaction?: Record<string, unknown>;
    notice_kind?: string;
    queued?: boolean;
    delivery?: "queue" | "steer";
  };
  status: string;
  created_at: string;
  seq: number;
}

export interface ContextUsageApiModel {
  session_id: string;
  model_pk: string | null;
  model_id: string | null;
  context_length: number;
  usable_tokens: number;
  used_tokens: number;
  remaining_tokens: number;
  percent: number;
  estimated: boolean;
  source: "provider" | "estimate";
  warning_ratio: number;
  compact_ratio: number;
  warning_tokens: number;
  compact_tokens: number;
  level: "ok" | "warning" | "critical";
  compactions: number;
  breakdown?: Record<string, number>;
  updated_at: string | null;
}

export interface ContextCompactApiModel {
  compacted: boolean;
  message: string;
  context: ContextUsageApiModel;
}

export interface SessionRevertApiModel {
  session_id: string;
  staged: boolean;
  target_message_id: string | null;
  target_seq: number | null;
  target_run_id: string | null;
  prompt_text: string | null;
  created_at: string | null;
}

export interface PromptImageInput {
  data_url: string;
  filename?: string | null;
}

export interface ToolCallApiModel {
  id: string;
  run_id: string;
  tool_name: string;
  args: Record<string, unknown>;
  permission_action?: string | null;
  permission_resources?: string[];
  permission_effect?: string | null;
  permission_source?: string | null;
  permission_reason?: string | null;
  status: string;
  result: unknown;
  started_at: string | null;
  finished_at: string | null;
}

export interface QuestionOption {
  value: string;
  label: string;
  description?: string;
}

export interface InteractionQuestion {
  id: string;
  label: string;
  type: "single_select" | "multi_select" | "text" | "boolean";
  options?: QuestionOption[];
  allow_custom?: boolean;
  required?: boolean;
  default?: unknown;
}

export interface InteractionRequest {
  version: number;
  kind: "tool_approval" | "question";
  id: string;
  title: string;
  description?: string;
  questions: InteractionQuestion[];
  metadata?: Record<string, unknown>;
}

export interface InteractionApiModel {
  id: string;
  session_id: string;
  run_id: string | null;
  tool_call_id: string | null;
  kind: string;
  status: string;
  request: InteractionRequest;
  response: Record<string, unknown> | null;
  created_at: string;
  resolved_at: string | null;
  origin_session_id?: string | null;
  origin_subagent_type?: string | null;
  origin_subagent_title?: string | null;
}

export interface InteractionReply {
  version: number;
  id: string;
  cancelled: boolean;
  answers: Record<string, unknown>;
}

export interface PromptResult {
  run_id: string;
  assistant_message_id: string | null;
  content: string;
  status: "completed" | "interrupted" | "cancelled" | "queued";
  interaction: InteractionApiModel | null;
}

export interface SessionInterruptResult {
  session_id: string;
  cancelled: boolean;
  run_id: string | null;
  message: string;
}

export interface RuntimeEvent {
  id: string;
  seq: number;
  sessionId: string;
  runId: string | null;
  type: string;
  ts: string;
  payload: Record<string, unknown>;
  protocolVersion: number;
}

export class RuntimeApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly hint: string | null;
  readonly retryable: boolean;

  constructor(
    message: string,
    options: { code: string; status: number; hint?: string | null; retryable?: boolean },
  ) {
    super(message);
    this.name = "RuntimeApiError";
    this.code = options.code;
    this.status = options.status;
    this.hint = options.hint ?? null;
    this.retryable = options.retryable ?? false;
  }
}

export function normalizeBaseUrl(baseUrl: string): string {
  return baseUrl.replace(/\/+$/, "");
}

export interface RagKnowledgeBaseApiModel {
  id: string;
  name: string;
  scope: "global" | "agent";
  owner_agent_id: string | null;
  description: string;
  retrieval_strategy: "keyword" | "semantic" | "hybrid";
  parser_strategy: "auto" | "text" | "markdown" | "html" | "pdf" | "docx";
  embedding_model_pk: string | null;
  embedding_model_id: string | null;
  embedding_model_name: string | null;
  embedding_provider_id: string | null;
  embedding_provider_name: string | null;
  embedding_provider_is_local: boolean;
  embedding_dimension: number | null;
  reranker_model_pk: string | null;
  reranker_model_id: string | null;
  reranker_model_name: string | null;
  reranker_provider_id: string | null;
  reranker_provider_name: string | null;
  reranker_provider_is_local: boolean;
  allow_remote_embedding: boolean;
  allow_remote_reranker: boolean;
  chunk_size: number;
  chunk_overlap: number;
  candidate_k: number;
  document_count: number;
  chunk_count: number;
  mounted_agent_ids: string[];
  accessible: boolean;
  mounted: boolean;
  created_at: string;
  updated_at: string;
}

export interface CreateKnowledgeBaseInput {
  name: string;
  scope?: "global" | "agent";
  owner_agent_id?: string | null;
  description?: string;
  retrieval_strategy?: "keyword" | "semantic" | "hybrid";
  parser_strategy?: "auto" | "text" | "markdown" | "html" | "pdf" | "docx";
  embedding_model_pk?: string | null;
  reranker_model_pk?: string | null;
  chunk_size?: number;
  chunk_overlap?: number;
  candidate_k?: number;
  allow_remote_embedding?: boolean;
  allow_remote_reranker?: boolean;
}

export interface UpdateKnowledgeBaseInput {
  name?: string;
  description?: string;
  retrieval_strategy?: "keyword" | "semantic" | "hybrid";
  parser_strategy?: "auto" | "text" | "markdown" | "html" | "pdf" | "docx";
  embedding_model_pk?: string | null;
  reranker_model_pk?: string | null;
  chunk_size?: number;
  chunk_overlap?: number;
  candidate_k?: number;
  allow_remote_embedding?: boolean;
  allow_remote_reranker?: boolean;
}

export interface RagDocumentApiModel {
  id: string;
  kb_id: string;
  title: string;
  filename: string;
  mime_type: string;
  source_type: string;
  source_note_id: string | null;
  size_bytes: number;
  checksum: string;
  status: string;
  error: string | null;
  chunk_count: number;
  created_at: string;
  updated_at: string;
}

export interface RagChunkApiModel {
  id: string;
  chunk_index: number;
  content: string;
  char_start: number;
  char_end: number;
}

export interface RagDocumentDetailApiModel extends RagDocumentApiModel {
  chunks: RagChunkApiModel[];
}

export interface CreateRagDocumentInput {
  title?: string | null;
  filename: string;
  mime_type?: string | null;
  content_base64: string;
}

export interface UpdateRagDocumentInput {
  title?: string | null;
  content_base64?: string | null;
  text_content?: string | null;
}

export interface RagReindexApiModel {
  kb_id: string;
  documents: number;
  chunks: number;
  embedded_chunks: number;
  embedding_model_pk: string | null;
  warnings: string[];
}

export interface RagSearchResultApiModel {
  kb_id: string;
  kb_name: string;
  document_id: string;
  document_title: string;
  chunk_id: string;
  chunk_index: number;
  content: string;
  score: number;
  char_start: number;
  char_end: number;
}

export interface RagSearchApiModel {
  query: string;
  mode: "keyword" | "semantic" | "hybrid";
  results: RagSearchResultApiModel[];
  total: number;
  warnings: string[];
}

export interface RagExportApiModel {
  schema_version: number;
  exported_at: string;
  knowledge_base: Record<string, unknown>;
  documents: Array<Record<string, unknown>>;
  mounts: string[];
  embeddings_included: boolean;
}

export interface AgentKnowledgeBasesApiModel {
  agent_id: string;
  knowledge_bases: RagKnowledgeBaseApiModel[];
}

export class RuntimeClient {
  private readonly baseUrl: string;
  private readonly instanceId: string;
  private readonly token: string;
  private readonly fetchImpl: typeof fetch;

  constructor(connection: RuntimeConnection, fetchImpl?: typeof fetch) {
    this.baseUrl = normalizeBaseUrl(connection.baseUrl);
    this.instanceId = connection.instanceId;
    this.token = connection.token;
    // Browser fetch requires Window/globalThis as its receiver; storing the
    // bare function and calling it as a method throws "Illegal invocation".
    this.fetchImpl = fetchImpl ?? globalThis.fetch.bind(globalThis);
  }

  private headers(extra?: Record<string, string>): Record<string, string> {
    return {
      Authorization: `Bearer ${this.token}`,
      "X-Freestudio-Instance": this.instanceId,
      ...extra,
    };
  }

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    const response = await this.fetchImpl(`${this.baseUrl}/api/v1${path}`, {
      ...init,
      headers: this.headers({
        Accept: "application/json",
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
        ...(init?.headers as Record<string, string> | undefined),
      }),
    });
    const responseInstance = response.headers.get("x-freestudio-instance");
    if (responseInstance && responseInstance !== this.instanceId) {
      throw new RuntimeApiError("连接的 runtime 实例 UUID 不匹配", {
        code: "auth.instance_mismatch",
        status: 403,
      });
    }
    if (!response.ok) {
      let code = "internal";
      let message = `Runtime 请求失败 (HTTP ${response.status})`;
      let hint: string | null = null;
      let retryable = false;
      try {
        const body = (await response.json()) as {
          error?: { code?: string; message?: string; hint?: string | null; retryable?: boolean };
        };
        if (body.error) {
          code = body.error.code ?? code;
          message = body.error.message ?? message;
          hint = body.error.hint ?? null;
          retryable = body.error.retryable ?? false;
        }
      } catch {
        // keep fallback message
      }
      throw new RuntimeApiError(message, { code, status: response.status, hint, retryable });
    }
    if (response.status === 204) {
      return undefined as T;
    }
    return (await response.json()) as T;
  }

  async ping(): Promise<boolean> {
    const response = await this.fetchImpl(`${this.baseUrl}/api/v1/ping`, { method: "GET" });
    return response.ok;
  }

  async health(): Promise<RuntimeHealth> {
    const health = await this.request<RuntimeHealth>("/health");
    if (health.instanceId !== this.instanceId) {
      throw new RuntimeApiError("连接的 runtime 实例 UUID 不匹配", {
        code: "auth.instance_mismatch",
        status: 403,
      });
    }
    return health;
  }

  async listProviders(): Promise<ProviderApiModel[]> {
    return this.request<ProviderApiModel[]>("/providers");
  }

  async createProvider(input: CreateProviderInput): Promise<ProviderApiModel> {
    return this.request<ProviderApiModel>("/providers", {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async updateProvider(
    providerId: string,
    input: Partial<CreateProviderInput>,
  ): Promise<ProviderApiModel> {
    return this.request<ProviderApiModel>(`/providers/${providerId}`, {
      method: "PATCH",
      body: JSON.stringify(input),
    });
  }

  async deleteProvider(providerId: string): Promise<void> {
    await this.request<void>(`/providers/${providerId}`, { method: "DELETE" });
  }

  async testProvider(providerId: string): Promise<ProviderTestResult> {
    return this.request<ProviderTestResult>(`/providers/${providerId}/test`, {
      method: "POST",
    });
  }

  async listModels(providerId?: string): Promise<ModelApiModel[]> {
    const query = providerId ? `?provider_id=${encodeURIComponent(providerId)}` : "";
    return this.request<ModelApiModel[]>(`/models${query}`);
  }

  async discoverModels(providerId: string): Promise<ModelApiModel[]> {
    return this.request<ModelApiModel[]>(`/providers/${providerId}/models/discover`, {
      method: "POST",
    });
  }

  async createModel(providerId: string, input: CreateModelInput): Promise<ModelApiModel> {
    return this.request<ModelApiModel>(`/providers/${providerId}/models`, {
      method: "POST",
      body: JSON.stringify({ ...input, provider_id: providerId }),
    });
  }

  async updateModel(
    modelPk: string,
    input: Partial<Omit<CreateModelInput, "provider_id" | "model_id">>,
  ): Promise<ModelApiModel> {
    return this.request<ModelApiModel>(`/models/${modelPk}`, {
      method: "PATCH",
      body: JSON.stringify(input),
    });
  }

  async deleteModel(modelPk: string): Promise<void> {
    await this.request<void>(`/models/${modelPk}`, { method: "DELETE" });
  }

  async testModel(modelPk: string): Promise<ModelTestResult> {
    return this.request<ModelTestResult>(`/models/${modelPk}/test`, {
      method: "POST",
    });
  }

  async listTemplates(): Promise<TemplateApiModel[]> {
    return this.request<TemplateApiModel[]>("/templates");
  }

  async forkTemplate(templateId: string, input: { name: string; description?: string }): Promise<TemplateApiModel> {
    return this.request<TemplateApiModel>(`/templates/${templateId}/fork`, {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async updateTemplate(
    templateId: string,
    input: { name?: string; description?: string; config?: Record<string, unknown> },
  ): Promise<TemplateApiModel> {
    return this.request<TemplateApiModel>(`/templates/${templateId}`, {
      method: "PATCH",
      body: JSON.stringify(input),
    });
  }

  async deleteTemplate(templateId: string): Promise<void> {
    await this.request<void>(`/templates/${templateId}`, { method: "DELETE" });
  }

  async listAgents(): Promise<AgentApiModel[]> {
    return this.request<AgentApiModel[]>("/agents");
  }

  async createAgent(input: {
    name: string;
    template_id?: string;
    model_pk?: string;
    model_pks?: string[];
    default_model_pk?: string | null;
    fallback_model_pks?: string[];
    local_only?: boolean;
    system_prompt?: string;
    workspace_path?: string | null;
  }): Promise<AgentApiModel> {
    return this.request<AgentApiModel>("/agents", {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async getAgentDetail(agentId: string): Promise<AgentDetailApiModel> {
    return this.request<AgentDetailApiModel>(`/agents/${agentId}/config`);
  }

  async cloneAgent(agentId: string, name: string): Promise<AgentApiModel> {
    return this.request<AgentApiModel>(`/agents/${agentId}/clone`, {
      method: "POST",
      body: JSON.stringify({ name }),
    });
  }

  async resetAgentTemplate(agentId: string): Promise<AgentDetailApiModel> {
    return this.request<AgentDetailApiModel>(`/agents/${agentId}/reset-template`, {
      method: "POST",
    });
  }

  async getAgentSkills(agentId: string): Promise<AgentSkillsApiModel> {
    return this.request<AgentSkillsApiModel>(`/agents/${agentId}/skills`);
  }

  async updateAgentSkills(agentId: string, enabled: string[]): Promise<AgentSkillsApiModel> {
    return this.request<AgentSkillsApiModel>(`/agents/${agentId}/skills`, {
      method: "PUT",
      body: JSON.stringify({ enabled }),
    });
  }

  async upsertAgentSkill(agentId: string, input: SkillUpsertInput): Promise<AgentSkillsApiModel> {
    return this.request<AgentSkillsApiModel>(`/agents/${agentId}/skills`, {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async deleteAgentSkill(agentId: string, skillName: string): Promise<AgentSkillsApiModel> {
    return this.request<AgentSkillsApiModel>(
      `/agents/${agentId}/skills/${encodeURIComponent(skillName)}`,
      { method: "DELETE" },
    );
  }

  async getAgentMcp(agentId: string): Promise<McpConfigApiModel> {
    return this.request<McpConfigApiModel>(`/agents/${agentId}/mcp`);
  }

  async updateAgentMcp(agentId: string, content: string): Promise<McpConfigApiModel> {
    return this.request<McpConfigApiModel>(`/agents/${agentId}/mcp`, {
      method: "PUT",
      body: JSON.stringify({ content }),
    });
  }

  async setAgentMcpServerEnabled(
    agentId: string,
    serverName: string,
    enabled: boolean,
  ): Promise<McpConfigApiModel> {
    return this.request<McpConfigApiModel>(
      `/agents/${agentId}/mcp/${encodeURIComponent(serverName)}`,
      {
        method: "PATCH",
        body: JSON.stringify({ enabled }),
      },
    );
  }

  async getAgentMcpStatuses(agentId: string): Promise<McpServerStatusApiModel[]> {
    return this.request<McpServerStatusApiModel[]>(`/agents/${agentId}/mcp/status`);
  }

  async testAgentMcp(agentId: string, serverName: string): Promise<McpTestApiModel> {
    return this.request<McpTestApiModel>(
      `/agents/${agentId}/mcp/${encodeURIComponent(serverName)}/test`,
      { method: "POST" },
    );
  }

  async getAgentTools(agentId: string): Promise<AgentToolsApiModel> {
    return this.request<AgentToolsApiModel>(`/agents/${agentId}/tools`);
  }

  async upsertAgentToolFile(
    agentId: string,
    input: { path: string; content: string },
  ): Promise<AgentToolsApiModel> {
    return this.request<AgentToolsApiModel>(`/agents/${agentId}/tools/files`, {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async deleteAgentToolFile(agentId: string, fileName: string): Promise<AgentToolsApiModel> {
    return this.request<AgentToolsApiModel>(
      `/agents/${agentId}/tools/files/${encodeURIComponent(fileName)}`,
      { method: "DELETE" },
    );
  }

  async updateAgentToolTrust(
    agentId: string,
    trusted: string[],
  ): Promise<AgentToolsApiModel> {
    return this.request<AgentToolsApiModel>(`/agents/${agentId}/tools/trust`, {
      method: "PUT",
      body: JSON.stringify({ trusted }),
    });
  }

  async updateAgent(agentId: string, input: UpdateAgentInput): Promise<AgentDetailApiModel> {
    return this.request<AgentDetailApiModel>(`/agents/${agentId}`, {
      method: "PATCH",
      body: JSON.stringify(input),
    });
  }

  async getToolPermissions(agentId: string): Promise<ToolPermissionsApiModel> {
    return this.request<ToolPermissionsApiModel>(`/agents/${agentId}/tool-permissions`);
  }

  async updateToolPermissions(
    agentId: string,
    input: UpdateToolPermissionsInput,
  ): Promise<ToolPermissionsApiModel> {
    return this.request<ToolPermissionsApiModel>(`/agents/${agentId}/tool-permissions`, {
      method: "PUT",
      body: JSON.stringify(input),
    });
  }

  async deleteAgent(agentId: string): Promise<void> {
    await this.request<void>(`/agents/${agentId}`, { method: "DELETE" });
  }

  async getAgentWorkspace(agentId: string): Promise<WorkspaceApiModel> {
    return this.request<WorkspaceApiModel>(`/agents/${agentId}/workspace`);
  }

  async setAgentExternalWorkspace(
    agentId: string,
    path: string,
  ): Promise<WorkspaceApiModel> {
    return this.request<WorkspaceApiModel>(`/agents/${agentId}/workspace/external`, {
      method: "POST",
      body: JSON.stringify({ path }),
    });
  }

  async resetAgentWorkspace(agentId: string): Promise<WorkspaceApiModel> {
    return this.request<WorkspaceApiModel>(`/agents/${agentId}/workspace/reset`, {
      method: "POST",
    });
  }

  async listDirectories(path?: string): Promise<DirectoryListingApiModel> {
    const query = path ? `?path=${encodeURIComponent(path)}` : "";
    return this.request<DirectoryListingApiModel>(`/fs/directories${query}`);
  }

  async writeClipboard(text: string): Promise<boolean> {
    const result = await this.request<{ ok: boolean }>("/clipboard", {
      method: "POST",
      body: JSON.stringify({ text }),
    });
    return Boolean(result.ok);
  }

  async listSessions(agentId: string): Promise<SessionApiModel[]> {
    return this.request<SessionApiModel[]>(`/agents/${agentId}/sessions`);
  }

  async getSession(sessionId: string): Promise<SessionApiModel> {
    return this.request<SessionApiModel>(`/sessions/${sessionId}`);
  }

  async listChildSessions(sessionId: string): Promise<SubagentSessionApiModel[]> {
    return this.request<SubagentSessionApiModel[]>(`/sessions/${sessionId}/children`);
  }

  async getSessionEventCursor(sessionId: string): Promise<EventCursorApiModel> {
    return this.request<EventCursorApiModel>(`/sessions/${sessionId}/event-cursor`);
  }

  async getSessionModel(sessionId: string): Promise<SessionModelInfoApiModel> {
    return this.request<SessionModelInfoApiModel>(`/sessions/${sessionId}/model`);
  }

  async setSessionModel(sessionId: string, modelPk: string | null): Promise<SessionApiModel> {
    return this.request<SessionApiModel>(`/sessions/${sessionId}/model`, {
      method: "PATCH",
      body: JSON.stringify({ model_pk: modelPk }),
    });
  }

  async createSession(
    agentId: string,
    input: { title?: string | null },
  ): Promise<SessionApiModel> {
    return this.request<SessionApiModel>(`/agents/${agentId}/sessions`, {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async renameSession(sessionId: string, title: string): Promise<SessionApiModel> {
    return this.request<SessionApiModel>(`/sessions/${sessionId}`, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    });
  }

  async deleteSession(sessionId: string): Promise<void> {
    await this.request<void>(`/sessions/${sessionId}`, { method: "DELETE" });
  }

  async listMessages(sessionId: string): Promise<MessageApiModel[]> {
    return this.request<MessageApiModel[]>(`/sessions/${sessionId}/messages`);
  }

  async listToolCalls(sessionId: string): Promise<ToolCallApiModel[]> {
    return this.request<ToolCallApiModel[]>(`/sessions/${sessionId}/tool-calls`);
  }

  async listInteractions(
    sessionId: string,
    status?: "pending" | "resolved" | "cancelled",
  ): Promise<InteractionApiModel[]> {
    const query = status ? `?status=${encodeURIComponent(status)}` : "";
    return this.request<InteractionApiModel[]>(
      `/sessions/${sessionId}/interactions${query}`,
    );
  }

  async getSessionContext(sessionId: string): Promise<ContextUsageApiModel> {
    return this.request<ContextUsageApiModel>(`/sessions/${sessionId}/context`);
  }

  async compactSession(sessionId: string): Promise<ContextCompactApiModel> {
    return this.request<ContextCompactApiModel>(`/sessions/${sessionId}/compact`, {
      method: "POST",
      body: JSON.stringify({ confirm: true }),
    });
  }

  async getSessionRevert(sessionId: string): Promise<SessionRevertApiModel> {
    return this.request<SessionRevertApiModel>(`/sessions/${sessionId}/revert`);
  }

  async stageSessionRevert(
    sessionId: string,
    messageId: string,
  ): Promise<SessionRevertApiModel> {
    return this.request<SessionRevertApiModel>(`/sessions/${sessionId}/revert/stage`, {
      method: "POST",
      body: JSON.stringify({ message_id: messageId }),
    });
  }

  async clearSessionRevert(sessionId: string): Promise<SessionRevertApiModel> {
    return this.request<SessionRevertApiModel>(`/sessions/${sessionId}/revert/clear`, {
      method: "POST",
    });
  }

  async commitSessionRevert(sessionId: string): Promise<SessionRevertApiModel> {
    return this.request<SessionRevertApiModel>(`/sessions/${sessionId}/revert/commit`, {
      method: "POST",
    });
  }

  async replyInteraction(interactionId: string, reply: InteractionReply): Promise<PromptResult> {
    return this.request<PromptResult>(`/interactions/${interactionId}/reply`, {
      method: "POST",
      body: JSON.stringify(reply),
    });
  }

  async sendPrompt(
    sessionId: string,
    input: {
      content: string;
      images?: PromptImageInput[] | undefined;
      delivery?: "queue" | "steer";
      confirm_remote?: boolean;
    },
  ): Promise<PromptResult> {
    return this.request<PromptResult>(`/sessions/${sessionId}/prompt`, {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async interruptSession(sessionId: string): Promise<SessionInterruptResult> {
    return this.request<SessionInterruptResult>(`/sessions/${sessionId}/interrupt`, {
      method: "POST",
    });
  }

  async listKnowledgeBases(agentId?: string): Promise<RagKnowledgeBaseApiModel[]> {
    const query = agentId ? `?agent_id=${encodeURIComponent(agentId)}` : "";
    return this.request<RagKnowledgeBaseApiModel[]>(`/rag/knowledge-bases${query}`);
  }

  async getKnowledgeBase(kbId: string): Promise<RagKnowledgeBaseApiModel> {
    return this.request<RagKnowledgeBaseApiModel>(
      `/rag/knowledge-bases/${encodeURIComponent(kbId)}`,
    );
  }

  async createKnowledgeBase(input: CreateKnowledgeBaseInput): Promise<RagKnowledgeBaseApiModel> {
    return this.request<RagKnowledgeBaseApiModel>("/rag/knowledge-bases", {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async updateKnowledgeBase(
    kbId: string,
    input: UpdateKnowledgeBaseInput,
  ): Promise<RagKnowledgeBaseApiModel> {
    return this.request<RagKnowledgeBaseApiModel>(
      `/rag/knowledge-bases/${encodeURIComponent(kbId)}`,
      {
        method: "PATCH",
        body: JSON.stringify(input),
      },
    );
  }

  async deleteKnowledgeBase(kbId: string): Promise<void> {
    await this.request<void>(`/rag/knowledge-bases/${encodeURIComponent(kbId)}`, {
      method: "DELETE",
    });
  }

  async listRagDocuments(kbId: string): Promise<RagDocumentApiModel[]> {
    return this.request<RagDocumentApiModel[]>(
      `/rag/knowledge-bases/${encodeURIComponent(kbId)}/documents`,
    );
  }

  async getRagDocument(kbId: string, docId: string): Promise<RagDocumentDetailApiModel> {
    return this.request<RagDocumentDetailApiModel>(
      `/rag/knowledge-bases/${encodeURIComponent(kbId)}/documents/${encodeURIComponent(docId)}`,
    );
  }

  async createRagDocument(
    kbId: string,
    input: CreateRagDocumentInput,
  ): Promise<RagDocumentApiModel> {
    return this.request<RagDocumentApiModel>(
      `/rag/knowledge-bases/${encodeURIComponent(kbId)}/documents`,
      {
        method: "POST",
        body: JSON.stringify(input),
      },
    );
  }

  async updateRagDocument(
    kbId: string,
    docId: string,
    input: UpdateRagDocumentInput,
  ): Promise<RagDocumentDetailApiModel> {
    return this.request<RagDocumentDetailApiModel>(
      `/rag/knowledge-bases/${encodeURIComponent(kbId)}/documents/${encodeURIComponent(docId)}`,
      {
        method: "PATCH",
        body: JSON.stringify(input),
      },
    );
  }

  async deleteRagDocument(kbId: string, docId: string): Promise<void> {
    await this.request<void>(
      `/rag/knowledge-bases/${encodeURIComponent(kbId)}/documents/${encodeURIComponent(docId)}`,
      { method: "DELETE" },
    );
  }

  async reindexRagDocument(kbId: string, docId: string): Promise<RagDocumentApiModel> {
    return this.request<RagDocumentApiModel>(
      `/rag/knowledge-bases/${encodeURIComponent(kbId)}/documents/${encodeURIComponent(docId)}/reindex`,
      { method: "POST" },
    );
  }

  async reindexKnowledgeBase(kbId: string): Promise<RagReindexApiModel> {
    return this.request<RagReindexApiModel>(
      `/rag/knowledge-bases/${encodeURIComponent(kbId)}/reindex`,
      { method: "POST" },
    );
  }

  async searchRag(input: {
    query: string;
    mode?: "keyword" | "semantic" | "hybrid";
    kb_ids?: string[];
    agent_id?: string | null;
    top_k?: number;
    include_neighbors?: boolean;
  }): Promise<RagSearchApiModel> {
    return this.request<RagSearchApiModel>("/rag/search", {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async exportKnowledgeBase(kbId: string): Promise<RagExportApiModel> {
    return this.request<RagExportApiModel>(
      `/rag/knowledge-bases/${encodeURIComponent(kbId)}/export`,
    );
  }

  async getAgentKnowledgeBases(agentId: string): Promise<AgentKnowledgeBasesApiModel> {
    return this.request<AgentKnowledgeBasesApiModel>(
      `/agents/${encodeURIComponent(agentId)}/knowledge-bases`,
    );
  }

  async updateAgentKnowledgeBases(
    agentId: string,
    kbIds: string[],
  ): Promise<AgentKnowledgeBasesApiModel> {
    return this.request<AgentKnowledgeBasesApiModel>(
      `/agents/${encodeURIComponent(agentId)}/knowledge-bases`,
      {
        method: "PUT",
        body: JSON.stringify({ kb_ids: kbIds }),
      },
    );
  }

  async *streamEvents(
    sessionId: string,
    options?: { after?: number; signal?: AbortSignal },
  ): AsyncGenerator<RuntimeEvent> {
    const after = options?.after ?? 0;
    const response = await this.fetchImpl(
      `${this.baseUrl}/api/v1/events?session_id=${encodeURIComponent(sessionId)}&after=${after}`,
      {
        headers: this.headers({ Accept: "text/event-stream" }),
        ...(options?.signal ? { signal: options.signal } : {}),
      },
    );
    if (!response.ok) {
      throw new RuntimeApiError(`事件流连接失败 (HTTP ${response.status})`, {
        code: "stream.failed",
        status: response.status,
      });
    }
    if (!response.body) {
      throw new RuntimeApiError("事件流没有响应体", { code: "stream.failed", status: 500 });
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) {
          break;
        }
        buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
        let boundary = buffer.indexOf("\n\n");
        while (boundary >= 0) {
          const block = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          const dataLines = block
            .split("\n")
            .filter((line) => line.startsWith("data:"))
            .map((line) => line.slice(5).trim());
          if (dataLines.length > 0) {
            const payload = dataLines.join("\n");
            try {
              yield JSON.parse(payload) as RuntimeEvent;
            } catch {
              // Ignore malformed/unknown events instead of breaking the stream.
            }
          }
          boundary = buffer.indexOf("\n\n");
        }
      }
    } finally {
      reader.releaseLock();
    }
  }
}

export function runtimeProtocolVersion(): number {
  return 1;
}
