import { create } from "zustand";

import {
  RuntimeApiError,
  RuntimeClient,
  type AgentApiModel,
  type InteractionApiModel,
  type MessageApiModel,
  type ModelApiModel,
  type PromptImageInput,
  type ProviderApiModel,
  type RuntimeConnection,
  type SessionApiModel,
  type TemplateApiModel,
  type ToolCallApiModel,
  type WorkspaceApiModel,
} from "@freestudio/core";

function formatError(error: unknown): string {
  if (error instanceof RuntimeApiError) {
    return `${error.code}: ${error.message}`;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return String(error);
}

interface AppState {
  client: RuntimeClient | null;
  status: string;
  error: string | null;
  alertMessage: string | null;
  templates: TemplateApiModel[];
  agents: AgentApiModel[];
  providers: ProviderApiModel[];
  models: ModelApiModel[];
  selectedProviderId: string | null;
  sessions: SessionApiModel[];
  activeAgentId: string | null;
  activeSessionId: string | null;
  workspace: WorkspaceApiModel | null;
  messages: MessageApiModel[];
  toolCalls: ToolCallApiModel[];
  interactions: InteractionApiModel[];
  sending: boolean;
  stopping: boolean;
  connecting: boolean;
  streamAbort: AbortController | null;

  connect(connection: RuntimeConnection): Promise<boolean>;
  refreshAgents(): Promise<void>;
  loadProviders(selectId?: string | null): Promise<void>;
  selectProvider(providerId: string | null): Promise<void>;
  refreshModels(): Promise<void>;
  selectAgent(agentId: string): Promise<void>;
  createAgent(
    name: string,
    templateId: string,
    modelPks: string[],
    defaultModelPk?: string | null,
    workspacePath?: string | null,
  ): Promise<void>;
  refreshWorkspace(): Promise<void>;
  deleteAgent(agentId: string): Promise<void>;
  createSession(title?: string): Promise<void>;
  renameSession(sessionId: string, title: string): Promise<void>;
  deleteSession(sessionId: string): Promise<void>;
  selectSession(sessionId: string): Promise<void>;
  refreshSession(): Promise<void>;
  sendPrompt(content: string, images?: PromptImageInput[]): Promise<boolean>;
  cancelRun(): Promise<void>;
  clearAlert(): void;
  replyInteraction(interactionId: string, reply: Parameters<RuntimeClient["replyInteraction"]>[1]): Promise<void>;
}

export const useAppStore = create<AppState>((set, get) => ({
  client: null,
  status: "未连接 runtime",
  error: null,
  alertMessage: null,
  templates: [],
  agents: [],
  providers: [],
  models: [],
  selectedProviderId: null,
  sessions: [],
  activeAgentId: null,
  activeSessionId: null,
  workspace: null,
  messages: [],
  toolCalls: [],
  interactions: [],
  sending: false,
  stopping: false,
  connecting: false,
  streamAbort: null,

  async connect(connection) {
    set({ connecting: true, status: "正在验证实例身份...", error: null });
    try {
      const client = new RuntimeClient(connection);
      const health = await client.health();
      set({
        client,
        status: `已连接 protocol v${health.protocolVersion} / ${health.version}`,
        error: null,
      });
      await get().refreshAgents();
      return true;
    } catch (error) {
      set({ status: "连接失败", error: formatError(error) });
      return false;
    } finally {
      set({ connecting: false });
    }
  },

  async refreshAgents() {
    const { client } = get();
    if (!client) {
      return;
    }
    try {
      const [templates, agents] = await Promise.all([client.listTemplates(), client.listAgents()]);
      set({ templates, agents, error: null });
      const activeAgentId = get().activeAgentId;
      if (!activeAgentId && agents[0]) {
        await get().selectAgent(agents[0].id);
      } else if (activeAgentId && !agents.some((agent) => agent.id === activeAgentId)) {
        await get().selectAgent(agents[0]?.id ?? "");
      }
    } catch (error) {
      set({ error: formatError(error) });
    }
  },

  async loadProviders(selectId) {
    const { client } = get();
    if (!client) {
      return;
    }
    try {
      const providers = await client.listProviders();
      const current = get().selectedProviderId;
      let selected = selectId !== undefined ? selectId : current;
      if (selected && !providers.some((provider) => provider.id === selected)) {
        selected = providers[0]?.id ?? null;
      }
      if (selected === null && selectId === undefined && providers.length > 0) {
        selected = providers[0]?.id ?? null;
      }
      set({ providers, selectedProviderId: selected, error: null });
      set({ models: selected ? await client.listModels(selected) : [] });
    } catch (error) {
      set({ error: formatError(error) });
    }
  },

  async selectProvider(providerId) {
    set({ selectedProviderId: providerId, models: [] });
    const { client } = get();
    if (!client || !providerId) {
      return;
    }
    try {
      set({ models: await client.listModels(providerId), error: null });
    } catch (error) {
      set({ error: formatError(error) });
    }
  },

  async refreshModels() {
    const { client, selectedProviderId } = get();
    if (!client || !selectedProviderId) {
      return;
    }
    try {
      set({ models: await client.listModels(selectedProviderId), error: null });
    } catch (error) {
      set({ error: formatError(error) });
    }
  },

  async selectAgent(agentId) {
    get().streamAbort?.abort();
    if (!agentId) {
      set({
        activeAgentId: null,
        activeSessionId: null,
        workspace: null,
        sessions: [],
        messages: [],
        toolCalls: [],
        interactions: [],
        streamAbort: null,
      });
      return;
    }
    set({
      activeAgentId: agentId,
      activeSessionId: null,
      workspace: null,
      sessions: [],
      messages: [],
      toolCalls: [],
      interactions: [],
      streamAbort: null,
    });
    const { client } = get();
    if (!client) {
      return;
    }
    try {
      const [sessions, workspace] = await Promise.all([
        client.listSessions(agentId),
        client.getAgentWorkspace(agentId),
      ]);
      set({ sessions, workspace, error: null });
      if (sessions[0]) {
        await get().selectSession(sessions[0].id);
      }
    } catch (error) {
      set({ error: formatError(error) });
    }
  },

  async createAgent(name, templateId, modelPks, defaultModelPk, workspacePath) {
    const { client } = get();
    if (!client) {
      return;
    }
    try {
      const agent = await client.createAgent({
        name,
        template_id: templateId,
        model_pks: modelPks,
        default_model_pk: defaultModelPk || null,
        workspace_path: workspacePath || null,
      });
      await get().refreshAgents();
      await get().selectAgent(agent.id);
      set({ error: null });
    } catch (error) {
      set({ error: formatError(error) });
    }
  },

  async refreshWorkspace() {
    const { client, activeAgentId } = get();
    if (!client || !activeAgentId) {
      return;
    }
    try {
      const workspace = await client.getAgentWorkspace(activeAgentId);
      if (get().activeAgentId === activeAgentId) {
        set({ workspace });
      }
    } catch (error) {
      set({ error: formatError(error) });
    }
  },

  async deleteAgent(agentId) {
    const { client, activeAgentId } = get();
    if (!client) {
      return;
    }
    try {
      await client.deleteAgent(agentId);
      if (activeAgentId === agentId) {
        get().streamAbort?.abort();
        set({
          activeAgentId: null,
          activeSessionId: null,
          workspace: null,
          sessions: [],
          messages: [],
          toolCalls: [],
          interactions: [],
          streamAbort: null,
        });
      }
      await get().refreshAgents();
      set({ error: null });
    } catch (error) {
      set({ error: formatError(error) });
    }
  },

  async createSession(title) {
    const { client, activeAgentId } = get();
    if (!client || !activeAgentId) {
      return;
    }
    try {
      const session = await client.createSession(activeAgentId, title ? { title } : {});
      const sessions = await client.listSessions(activeAgentId);
      set({ sessions, error: null });
      await get().selectSession(session.id);
    } catch (error) {
      if (
        error instanceof RuntimeApiError &&
        (error.code === "conflict.blank_session" || error.code === "conflict.session_title")
      ) {
        set({ alertMessage: error.message });
      } else {
        set({ error: formatError(error) });
      }
    }
  },

  async renameSession(sessionId, title) {
    const { client, activeAgentId } = get();
    if (!client) {
      return;
    }
    try {
      await client.renameSession(sessionId, title);
      if (activeAgentId) {
        const sessions = await client.listSessions(activeAgentId);
        set({ sessions, error: null, alertMessage: null });
      }
    } catch (error) {
      if (error instanceof RuntimeApiError && error.code === "conflict.session_title") {
        set({ alertMessage: error.message });
      } else {
        set({ error: formatError(error) });
      }
    }
  },

  async deleteSession(sessionId) {
    const { client, activeAgentId, activeSessionId } = get();
    if (!client) {
      return;
    }
    try {
      await client.deleteSession(sessionId);
      if (activeSessionId === sessionId) {
        get().streamAbort?.abort();
        set({
          activeSessionId: null,
          messages: [],
          toolCalls: [],
          interactions: [],
          streamAbort: null,
        });
      }
      if (activeAgentId) {
        const sessions = await client.listSessions(activeAgentId);
        set({ sessions, error: null });
        if (activeSessionId === sessionId && sessions[0]) {
          await get().selectSession(sessions[0].id);
        }
      }
    } catch (error) {
      set({ error: formatError(error) });
    }
  },

  clearAlert() {
    set({ alertMessage: null });
  },

  async selectSession(sessionId) {
    get().streamAbort?.abort();
    const controller = new AbortController();
    set({
      activeSessionId: sessionId,
      messages: [],
      toolCalls: [],
      interactions: [],
      streamAbort: controller,
    });
    await get().refreshSession();
    const { client } = get();
    if (!client) {
      return;
    }
    void (async () => {
      let refreshTimer: ReturnType<typeof setTimeout> | null = null;
      const scheduleRefresh = (): void => {
        if (refreshTimer !== null) {
          return;
        }
        refreshTimer = setTimeout(() => {
          refreshTimer = null;
          if (!controller.signal.aborted) {
            void get().refreshSession();
          }
        }, 80);
      };
      try {
        for await (const event of client.streamEvents(sessionId, {
          signal: controller.signal,
        })) {
          if (controller.signal.aborted) {
            break;
          }
          if (
            event.type === "session.updated" ||
            event.type === "message.user" ||
            event.type === "message.completed" ||
            event.type === "interaction.requested" ||
            event.type === "interaction.resolved" ||
            event.type === "interaction.cancelled" ||
            event.type === "tool.call.started" ||
            event.type === "tool.call.updated" ||
            event.type === "tool.call.awaiting_approval" ||
            event.type === "tool.call.completed" ||
            event.type === "tool.call.failed" ||
            event.type === "run.completed" ||
            event.type === "run.cancelled" ||
            event.type === "run.failed"
          ) {
            scheduleRefresh();
          }
        }
      } catch (error) {
        if (!controller.signal.aborted) {
          set({ error: formatError(error) });
        }
      } finally {
        if (refreshTimer !== null) {
          clearTimeout(refreshTimer);
        }
      }
    })();
  },

  async refreshSession() {
    const { client, activeSessionId, activeAgentId } = get();
    if (!client || !activeSessionId) {
      return;
    }
    try {
      const [messages, toolCalls, interactions, sessions] = await Promise.all([
        client.listMessages(activeSessionId),
        client.listToolCalls(activeSessionId),
        client.listInteractions(activeSessionId, "pending"),
        activeAgentId ? client.listSessions(activeAgentId) : Promise.resolve(get().sessions),
      ]);
      if (get().activeSessionId !== activeSessionId) {
        return;
      }
      set({ messages, toolCalls, interactions, sessions, error: null });
    } catch (error) {
      set({ error: formatError(error) });
    }
  },

  async sendPrompt(content, images) {
    const { client, activeSessionId } = get();
    if (!client || !activeSessionId) {
      return false;
    }
    set({ sending: true, error: null });
    try {
      await client.sendPrompt(activeSessionId, { content, images });
      await get().refreshSession();
      return true;
    } catch (error) {
      set({ error: formatError(error) });
      return false;
    } finally {
      set({ sending: false });
    }
  },

  async cancelRun() {
    const { client, activeSessionId, sending } = get();
    if (!client || !activeSessionId || !sending) {
      return;
    }
    set({ stopping: true, error: null });
    try {
      const result = await client.interruptSession(activeSessionId);
      if (!result.cancelled) {
        set({ alertMessage: result.message || "当前会话没有运行中的任务" });
      }
      await get().refreshSession();
    } catch (error) {
      set({ error: formatError(error) });
    } finally {
      set({ stopping: false });
    }
  },

  async replyInteraction(interactionId, reply) {
    const { client } = get();
    if (!client) {
      return;
    }
    set({ sending: true, error: null });
    try {
      await client.replyInteraction(interactionId, reply);
      await get().refreshSession();
    } catch (error) {
      if (error instanceof RuntimeApiError && error.code === "not_found") {
        const state = get();
        if (state.client && state.activeAgentId) {
          try {
            const sessions = await state.client.listSessions(state.activeAgentId);
            if (!sessions.some((session) => session.id === state.activeSessionId)) {
              get().streamAbort?.abort();
              set({
                sessions,
                activeSessionId: null,
                messages: [],
                toolCalls: [],
                interactions: [],
                streamAbort: null,
              });
              if (sessions[0]) {
                await get().selectSession(sessions[0].id);
              }
            } else {
              await get().refreshSession();
            }
          } catch {
            await get().refreshSession();
          }
        } else {
          await get().refreshSession();
        }
      }
      set({ error: formatError(error) });
    } finally {
      set({ sending: false });
    }
  },
}));
