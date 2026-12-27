import type { SubagentSessionApiModel, ToolCallApiModel } from "@freestudio/core";

export interface SubagentStatusInfo {
  label: string;
  tone: "running" | "waiting" | "completed" | "failed" | "cancelled" | "idle";
}

export function subagentStatusInfo(
  child: Pick<SubagentSessionApiModel, "status" | "last_run_status"> | null | undefined,
  fallbackStatus?: string | null,
): SubagentStatusInfo {
  const status = child?.status ?? null;
  const lastRun = child?.last_run_status ?? fallbackStatus ?? null;
  if (status === "running") {
    return { label: "运行中", tone: "running" };
  }
  if (status === "waiting_input") {
    return { label: "等待审批/回答", tone: "waiting" };
  }
  if (lastRun === "failed" || status === "error") {
    return { label: "失败", tone: "failed" };
  }
  if (lastRun === "cancelled") {
    return { label: "已取消", tone: "cancelled" };
  }
  if (lastRun === "completed" || child) {
    return { label: "已完成", tone: "completed" };
  }
  if (fallbackStatus === "running") {
    return { label: "运行中", tone: "running" };
  }
  return { label: "准备中", tone: "idle" };
}

export function parseSubagentResult(result: unknown): Record<string, unknown> | null {
  if (result === null || result === undefined) {
    return null;
  }
  let raw: unknown = result;
  if (typeof result === "object") {
    const record = result as Record<string, unknown>;
    if (typeof record.content === "string") {
      raw = record.content;
    } else {
      return record;
    }
  }
  if (typeof raw !== "string") {
    return null;
  }
  try {
    const parsed = JSON.parse(raw) as unknown;
    return parsed && typeof parsed === "object" ? (parsed as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

export function matchSubagentChild(
  call: Pick<ToolCallApiModel, "id" | "args" | "result">,
  children: SubagentSessionApiModel[],
): SubagentSessionApiModel | null {
  const direct = children.find((child) => child.parent_tool_call_id === call.id);
  if (direct) {
    return direct;
  }
  const args = call.args as Record<string, unknown>;
  const rawArgsSession =
    typeof args.sessionID === "string"
      ? args.sessionID
      : typeof args.session_id === "string"
        ? args.session_id
        : null;
  if (rawArgsSession) {
    const matched = children.find((child) => child.id === rawArgsSession);
    if (matched) {
      return matched;
    }
  }
  const parsed = parseSubagentResult(call.result);
  const resultSession =
    parsed && typeof parsed.sessionID === "string"
      ? parsed.sessionID
      : parsed && typeof parsed.sessionId === "string"
        ? parsed.sessionId
        : null;
  if (resultSession) {
    const matched = children.find((child) => child.id === resultSession);
    if (matched) {
      return matched;
    }
  }
  return null;
}

export function subagentDescription(
  call: Pick<ToolCallApiModel, "args">,
  child: SubagentSessionApiModel | null,
): string {
  const args = call.args as Record<string, unknown>;
  if (typeof args.description === "string" && args.description.trim()) {
    return args.description.trim();
  }
  if (child?.title?.trim()) {
    return child.title.trim();
  }
  return "子智能体任务";
}

export function subagentAgentType(
  call: Pick<ToolCallApiModel, "args">,
  child: SubagentSessionApiModel | null,
): string {
  const args = call.args as Record<string, unknown>;
  if (typeof args.agent === "string" && args.agent.trim()) {
    return args.agent.trim();
  }
  if (typeof args.subagent_type === "string" && args.subagent_type.trim()) {
    return args.subagent_type.trim();
  }
  if (child?.subagent_type) {
    return child.subagent_type;
  }
  return "general";
}

export function subagentPrompt(call: Pick<ToolCallApiModel, "args">): string {
  const args = call.args as Record<string, unknown>;
  return typeof args.prompt === "string" ? args.prompt : "";
}
