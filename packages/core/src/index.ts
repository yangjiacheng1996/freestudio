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

export interface SessionApiModel {
  id: string;
  agent_id: string;
  workspace_id: string | null;
  title: string;
  status: string;
  parent_session_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface MessageApiModel {
  id: string;
  session_id: string;
  run_id: string | null;
  role: string;
  content: { type?: string; text?: string };
  status: string;
  created_at: string;
  seq: number;
}

export interface PromptResult {
  run_id: string;
  assistant_message_id: string;
  content: string;
  status: "completed";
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

export class RuntimeClient {
  private readonly baseUrl: string;
  private readonly instanceId: string;
  private readonly token: string;
  private readonly fetchImpl: typeof fetch;

  constructor(connection: RuntimeConnection, fetchImpl: typeof fetch = fetch) {
    this.baseUrl = normalizeBaseUrl(connection.baseUrl);
    this.instanceId = connection.instanceId;
    this.token = connection.token;
    this.fetchImpl = fetchImpl;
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

  async listTemplates(): Promise<TemplateApiModel[]> {
    return this.request<TemplateApiModel[]>("/templates");
  }

  async listAgents(): Promise<AgentApiModel[]> {
    return this.request<AgentApiModel[]>("/agents");
  }

  async createAgent(input: {
    name: string;
    template_id?: string;
    model_pk?: string;
    system_prompt?: string;
  }): Promise<AgentApiModel> {
    return this.request<AgentApiModel>("/agents", {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async createSession(agentId: string, input: { title?: string }): Promise<SessionApiModel> {
    return this.request<SessionApiModel>(`/agents/${agentId}/sessions`, {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async listMessages(sessionId: string): Promise<MessageApiModel[]> {
    return this.request<MessageApiModel[]>(`/sessions/${sessionId}/messages`);
  }

  async sendPrompt(
    sessionId: string,
    input: { content: string; delivery?: "queue" | "steer" },
  ): Promise<PromptResult> {
    return this.request<PromptResult>(`/sessions/${sessionId}/prompt`, {
      method: "POST",
      body: JSON.stringify(input),
    });
  }
}

export function runtimeProtocolVersion(): number {
  return 1;
}
