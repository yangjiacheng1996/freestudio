import { create } from "zustand";

import {
  RuntimeApiError,
  RuntimeClient,
  type AgentApiModel,
  type ContextCompactApiModel,
  type ContextUsageApiModel,
  type InteractionApiModel,
  type MessageApiModel,
  type ModelApiModel,
  type PromptImageInput,
  type ProviderApiModel,
  type RuntimeConnection,
  type RuntimeEvent,
  type SessionApiModel,
  type SessionModelInfoApiModel,
  type SessionRevertApiModel,
  type SideQuestionResultApiModel,
  type SubagentSessionApiModel,
  type TemplateApiModel,
  type ToolCallApiModel,
  type UserShellResultApiModel,
  type WorkspaceApiModel,
  type WorkspaceCommandApiModel,
} from "@freestudio/core";

export interface RunActivityState {
  runId: string | null;
  phase: string;
  label: string;
  tool?: string;
  modelCall?: number;
}

export interface StreamDraftState {
  runId: string | null;
  segment: number;
  text: string;
  reasoning: string;
}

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
  currentSession: SessionApiModel | null;
  children: SubagentSessionApiModel[];
  workspace: WorkspaceApiModel | null;
  workspaceCommands: WorkspaceCommandApiModel[];
  messages: MessageApiModel[];
  toolCalls: ToolCallApiModel[];
  events: RuntimeEvent[];
  interactions: InteractionApiModel[];
  contextUsage: ContextUsageApiModel | null;
  sessionModel: SessionModelInfoApiModel | null;
  remoteConfirm: {
    message: string;
    content: string;
    images: PromptImageInput[];
    delivery: "queue" | "steer";
  } | null;
  toolValidationAlert: {
    agentId: string | null;
    message: string;
    details: string;
  } | null;
  runActivity: RunActivityState | null;
  streamDraft: StreamDraftState | null;
  revert: SessionRevertApiModel | null;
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
    options?: { fallbackModelPks?: string[]; localOnly?: boolean },
  ): Promise<void>;
  refreshWorkspace(): Promise<void>;
  refreshWorkspaceCommands(): Promise<void>;
  deleteAgent(agentId: string): Promise<void>;
  createSession(title?: string): Promise<void>;
  renameSession(sessionId: string, title: string): Promise<void>;
  deleteSession(sessionId: string): Promise<void>;
  selectSession(sessionId: string): Promise<void>;
  refreshSession(): Promise<void>;
  refreshSessionModel(): Promise<void>;
  setSessionModel(modelPk: string | null): Promise<void>;
  sendPrompt(
    content: string,
    images?: PromptImageInput[],
    options?: { delivery?: "queue" | "steer"; confirmRemote?: boolean },
  ): Promise<"ok" | "queued" | "confirm_required" | "failed">;
  confirmRemoteSend(): Promise<void>;
  cancelRemoteConfirm(): void;
  clearToolValidationAlert(): void;
  cancelRun(): Promise<void>;
  compactContext(): Promise<ContextCompactApiModel | null>;
  stageRevert(messageId: string): Promise<SessionRevertApiModel | null>;
  clearRevert(): Promise<boolean>;
  commitRevert(): Promise<boolean>;
  undoSnapshot(): Promise<boolean>;
  redoSnapshot(): Promise<boolean>;
  runUserShell(command: string): Promise<UserShellResultApiModel | null>;
  askSideQuestion(content: string, confirmRemote?: boolean): Promise<SideQuestionResultApiModel | null>;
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
  currentSession: null,
  children: [],
  workspace: null,
  workspaceCommands: [],
  messages: [],
  toolCalls: [],
  events: [],
  interactions: [],
  contextUsage: null,
  sessionModel: null,
  remoteConfirm: null,
  toolValidationAlert: null,
  runActivity: null,
  streamDraft: null,
  revert: null,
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
        currentSession: null,
        children: [],
        workspace: null,
        workspaceCommands: [],
        sessions: [],
        messages: [],
        toolCalls: [],
        events: [],
        interactions: [],
        contextUsage: null,
        sessionModel: null,
        remoteConfirm: null,
        toolValidationAlert: null,
        runActivity: null,
        streamDraft: null,
        revert: null,
        streamAbort: null,
      });
      return;
    }
    set({
      activeAgentId: agentId,
      activeSessionId: null,
      currentSession: null,
      children: [],
      workspace: null,
      workspaceCommands: [],
      sessions: [],
      messages: [],
      toolCalls: [],
      events: [],
      interactions: [],
      contextUsage: null,
      sessionModel: null,
      remoteConfirm: null,
      toolValidationAlert: null,
      runActivity: null,
      streamDraft: null,
      revert: null,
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

  async createAgent(
    name,
    templateId,
    modelPks,
    defaultModelPk,
    workspacePath,
    options,
  ) {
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
        fallback_model_pks: options?.fallbackModelPks ?? [],
        local_only: options?.localOnly ?? false,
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
      await get().refreshWorkspaceCommands();
    } catch (error) {
      set({ error: formatError(error) });
    }
  },

  async refreshWorkspaceCommands() {
    const { client, activeSessionId } = get();
    if (!client || !activeSessionId) {
      set({ workspaceCommands: [] });
      return;
    }
    try {
      const workspaceCommands = await client.listWorkspaceCommands(activeSessionId);
      if (get().activeSessionId === activeSessionId) {
        set({ workspaceCommands });
      }
    } catch {
      if (get().activeSessionId === activeSessionId) {
        set({ workspaceCommands: [] });
      }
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
          currentSession: null,
          children: [],
          workspace: null,
          workspaceCommands: [],
          sessions: [],
          messages: [],
          toolCalls: [],
          events: [],
          interactions: [],
          contextUsage: null,
          runActivity: null,
          streamDraft: null,
          revert: null,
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
          currentSession: null,
          children: [],
          workspaceCommands: [],
          messages: [],
          toolCalls: [],
          events: [],
          interactions: [],
          contextUsage: null,
          sessionModel: null,
          remoteConfirm: null,
          toolValidationAlert: null,
          runActivity: null,
          streamDraft: null,
          revert: null,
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

  async compactContext() {
    const { client, activeSessionId } = get();
    if (!client || !activeSessionId) {
      return null;
    }
    set({ error: null });
    try {
      const result = await client.compactSession(activeSessionId);
      set({ contextUsage: result.context, alertMessage: result.message });
      await get().refreshSession();
      return result;
    } catch (error) {
      const message = error instanceof RuntimeApiError ? error.message : formatError(error);
      set({ error: formatError(error), alertMessage: message });
      return null;
    }
  },

  async stageRevert(messageId) {
    const { client, activeSessionId } = get();
    if (!client || !activeSessionId) {
      return null;
    }
    set({ error: null });
    try {
      const revert = await client.stageSessionRevert(activeSessionId, messageId);
      await get().refreshSession();
      return revert;
    } catch (error) {
      const message = error instanceof RuntimeApiError ? error.message : formatError(error);
      set({ error: formatError(error), alertMessage: message });
      return null;
    }
  },

  async clearRevert() {
    const { client, activeSessionId } = get();
    if (!client || !activeSessionId) {
      return false;
    }
    set({ error: null });
    try {
      await client.clearSessionRevert(activeSessionId);
      await get().refreshSession();
      return true;
    } catch (error) {
      const message = error instanceof RuntimeApiError ? error.message : formatError(error);
      set({ error: formatError(error), alertMessage: message });
      return false;
    }
  },

  async commitRevert() {
    const { client, activeSessionId } = get();
    if (!client || !activeSessionId) {
      return false;
    }
    set({ error: null });
    try {
      await client.commitSessionRevert(activeSessionId);
      await get().refreshSession();
      return true;
    } catch (error) {
      const message = error instanceof RuntimeApiError ? error.message : formatError(error);
      set({ error: formatError(error), alertMessage: message });
      return false;
    }
  },

  async undoSnapshot() {
    const { client, activeSessionId } = get();
    if (!client || !activeSessionId) {
      return false;
    }
    set({ error: null });
    try {
      const result = await client.undoSession(activeSessionId);
      set({ alertMessage: result.message });
      await get().refreshSession();
      return true;
    } catch (error) {
      const message = error instanceof RuntimeApiError ? error.message : formatError(error);
      set({ error: formatError(error), alertMessage: message });
      return false;
    }
  },

  async redoSnapshot() {
    const { client, activeSessionId } = get();
    if (!client || !activeSessionId) {
      return false;
    }
    set({ error: null });
    try {
      const result = await client.redoSession(activeSessionId);
      set({ alertMessage: result.message });
      await get().refreshSession();
      return true;
    } catch (error) {
      const message = error instanceof RuntimeApiError ? error.message : formatError(error);
      set({ error: formatError(error), alertMessage: message });
      return false;
    }
  },

  async runUserShell(command) {
    const { client, activeSessionId } = get();
    if (!client || !activeSessionId) {
      return null;
    }
    set({ error: null });
    try {
      const result = await client.runUserShell(activeSessionId, command);
      await get().refreshSession();
      return result;
    } catch (error) {
      const message = error instanceof RuntimeApiError ? error.message : formatError(error);
      set({ error: formatError(error), alertMessage: message });
      return null;
    }
  },

  async askSideQuestion(content, confirmRemote = false) {
    const { client, activeSessionId } = get();
    if (!client || !activeSessionId) {
      return null;
    }
    set({ error: null });
    try {
      return await client.askSideQuestion(activeSessionId, content, confirmRemote);
    } catch (error) {
      const message = error instanceof RuntimeApiError ? error.message : formatError(error);
      set({ error: formatError(error), alertMessage: message });
      return null;
    }
  },

  async selectSession(sessionId) {
    get().streamAbort?.abort();
    const controller = new AbortController();
    set({
      activeSessionId: sessionId,
      currentSession: null,
      children: [],
      workspaceCommands: [],
      messages: [],
      toolCalls: [],
      events: [],
      interactions: [],
      contextUsage: null,
      sessionModel: null,
      remoteConfirm: null,
      toolValidationAlert: null,
      runActivity: null,
      streamDraft: null,
      revert: null,
      sending: false,
      streamAbort: controller,
    });
    const { client } = get();
    let startCursor = 0;
    if (client) {
      try {
        startCursor = (await client.getSessionEventCursor(sessionId)).cursor;
      } catch {
        startCursor = 0;
      }
    }
    if (controller.signal.aborted || get().activeSessionId !== sessionId) {
      return;
    }
    await Promise.all([get().refreshSession(), get().refreshWorkspaceCommands()]);
    if (!client || controller.signal.aborted || get().activeSessionId !== sessionId) {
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
          after: startCursor,
          signal: controller.signal,
        })) {
          if (controller.signal.aborted) {
            break;
          }
          if (event.type.startsWith("schedule.")) {
            scheduleRefresh();
            continue;
          }
          if (event.type === "run.started") {
            const payload = event.payload;
            const runId = typeof payload.run_id === "string" ? payload.run_id : null;
            set({
              sending: true,
              streamDraft: null,
              runActivity: { runId, phase: "preparing", label: "准备中" },
            });
            scheduleRefresh();
            continue;
          }
          if (event.type === "run.activity") {
            const payload = event.payload;
            const runId = typeof payload.run_id === "string" ? payload.run_id : null;
            const phase = typeof payload.phase === "string" ? payload.phase : "working";
            const label = typeof payload.label === "string" ? payload.label : "工作中";
            const tool = typeof payload.tool === "string" ? payload.tool : undefined;
            const modelCall =
              typeof payload.model_call === "number" ? payload.model_call : undefined;
            set({
              runActivity: {
                runId,
                phase,
                label,
                ...(tool ? { tool } : {}),
                ...(modelCall !== undefined ? { modelCall } : {}),
              },
            });
            continue;
          }
          if (event.type === "message.delta" || event.type === "reasoning.delta") {
            const payload = event.payload;
            const delta = typeof payload.delta === "string" ? payload.delta : "";
            if (!delta) {
              continue;
            }
            const runId = typeof payload.run_id === "string" ? payload.run_id : null;
            const segment = typeof payload.segment === "number" ? payload.segment : 0;
            const current = get().streamDraft;
            const same =
              current !== null && current.runId === runId && current.segment === segment;
            const base: StreamDraftState = same
              ? current
              : { runId, segment, text: "", reasoning: "" };
            set({
              streamDraft:
                event.type === "message.delta"
                  ? { ...base, text: base.text + delta }
                  : { ...base, reasoning: base.reasoning + delta },
            });
            continue;
          }
          if (event.type === "context.usage") {
            const payload = event.payload as unknown as ContextUsageApiModel;
            if (payload && typeof payload.used_tokens === "number") {
              set({ contextUsage: payload });
            }
            continue;
          }
          if (
            event.type === "message.completed" ||
            event.type === "run.completed" ||
            event.type === "run.cancelled" ||
            event.type === "run.failed"
          ) {
            set({ streamDraft: null, runActivity: null, sending: false });
            scheduleRefresh();
            continue;
          }
          if (event.type === "interaction.requested") {
            set({ streamDraft: null, sending: false });
            scheduleRefresh();
            continue;
          }
          if (event.type === "session.worktree_migrated") {
            void get().refreshWorkspaceCommands();
            scheduleRefresh();
            continue;
          }
          if (
            event.type === "session.updated" ||
            event.type === "message.user" ||
            event.type === "message.injected" ||
            event.type === "interaction.resolved" ||
            event.type === "interaction.cancelled" ||
            event.type === "tool.call.started" ||
            event.type === "tool.call.updated" ||
            event.type === "tool.call.awaiting_approval" ||
            event.type === "tool.call.completed" ||
            event.type === "tool.call.failed" ||
            event.type === "context.compacted" ||
            event.type === "revert.staged" ||
            event.type === "revert.cleared" ||
            event.type === "revert.committed" ||
            event.type === "snapshot.created" ||
            event.type === "snapshot.undone" ||
            event.type === "snapshot.redone" ||
            event.type === "user.shell" ||
            event.type === "session.worktree_migrated" ||
            event.type === "subagent.started" ||
            event.type === "subagent.updated" ||
            event.type === "subagent.completed" ||
            event.type === "subagent.failed" ||
            event.type === "subagent.cancelled" ||
            event.type === "subagent.report"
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
      const [
        messages,
        toolCalls,
        events,
        interactions,
        sessions,
        contextUsage,
        revert,
        currentSession,
        children,
        sessionModel,
      ] = await Promise.all([
        client.listMessages(activeSessionId),
        client.listToolCalls(activeSessionId),
        client.listEvents(activeSessionId),
        client.listInteractions(activeSessionId, "pending"),
        activeAgentId ? client.listSessions(activeAgentId) : Promise.resolve(get().sessions),
        client.getSessionContext(activeSessionId).catch(() => null),
        client.getSessionRevert(activeSessionId).catch(() => null),
        client.getSession(activeSessionId).catch(() => null),
        client.listChildSessions(activeSessionId).catch(() => []),
        client.getSessionModel(activeSessionId).catch(() => null),
      ]);
      if (get().activeSessionId !== activeSessionId) {
        return;
      }
      set({
        messages,
        toolCalls,
        events,
        interactions,
        sessions,
        currentSession,
        children,
        contextUsage: contextUsage ?? get().contextUsage,
        sessionModel: sessionModel ?? get().sessionModel,
        revert,
        error: null,
      });
    } catch (error) {
      set({ error: formatError(error) });
    }
  },

  async refreshSessionModel() {
    const { client, activeSessionId } = get();
    if (!client || !activeSessionId) {
      return;
    }
    try {
      const sessionModel = await client.getSessionModel(activeSessionId);
      if (get().activeSessionId === activeSessionId) {
        set({ sessionModel });
      }
    } catch (error) {
      set({ error: formatError(error) });
    }
  },

  async setSessionModel(modelPk) {
    const { client, activeSessionId } = get();
    if (!client || !activeSessionId) {
      return;
    }
    set({ error: null });
    try {
      await client.setSessionModel(activeSessionId, modelPk);
      await get().refreshSession();
    } catch (error) {
      set({ error: formatError(error) });
    }
  },

  async sendPrompt(content, images, options) {
    const { client, activeSessionId } = get();
    if (!client || !activeSessionId) {
      return "failed";
    }
    set({ sending: true, error: null, runActivity: null, streamDraft: null });
    try {
      const result = await client.sendPrompt(activeSessionId, {
        content,
        images,
        delivery: options?.delivery ?? "queue",
        confirm_remote: options?.confirmRemote ?? false,
      });
      await get().refreshSession();
      set({ streamDraft: null, runActivity: null });
      return result.status === "queued" ? "queued" : "ok";
    } catch (error) {
      if (error instanceof RuntimeApiError && error.code === "privacy.remote_confirmation_required") {
        set({
          remoteConfirm: {
            message: error.message,
            content,
            images: images ?? [],
            delivery: options?.delivery ?? "queue",
          },
          streamDraft: null,
          runActivity: null,
        });
        return "confirm_required";
      }
      if (error instanceof RuntimeApiError && error.code === "tool.custom_tools_invalid") {
        set({
          toolValidationAlert: {
            agentId: get().activeAgentId,
            message: error.message,
            details: error.hint ?? "",
          },
          error: null,
          streamDraft: null,
          runActivity: null,
        });
        return "failed";
      }
      set({ error: formatError(error), streamDraft: null, runActivity: null });
      return "failed";
    } finally {
      set({ sending: false, streamDraft: null, runActivity: null });
    }
  },

  async confirmRemoteSend() {
    const pending = get().remoteConfirm;
    if (!pending) {
      return;
    }
    set({ remoteConfirm: null });
    const result = await get().sendPrompt(pending.content, pending.images, {
      confirmRemote: true,
      delivery: pending.delivery,
    });
    if (result === "failed") {
      set({ remoteConfirm: pending });
    }
  },

  cancelRemoteConfirm() {
    set({ remoteConfirm: null });
  },

  clearToolValidationAlert() {
    set({ toolValidationAlert: null });
  },

  async cancelRun() {
    const { client, activeSessionId } = get();
    if (!client || !activeSessionId) {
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
    set({ sending: true, error: null, runActivity: null, streamDraft: null });
    try {
      await client.replyInteraction(interactionId, reply);
      await get().refreshSession();
      set({ streamDraft: null, runActivity: null });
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
                currentSession: null,
                children: [],
                workspaceCommands: [],
                messages: [],
                toolCalls: [],
                interactions: [],
                contextUsage: null,
                runActivity: null,
                streamDraft: null,
                revert: null,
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
      set({ sending: false, streamDraft: null, runActivity: null });
    }
  },
}));
