export interface ToolRenderContract {
  type: string;
  version: number;
  payload: Record<string, unknown>;
  raw?: Record<string, unknown>;
}

export interface ParsedToolResult {
  content: string;
  status: string | null;
  render: ToolRenderContract | null;
  fallbackJson: string | null;
}

export const TOOL_RENDER_CONTRACT_VERSION = 1;

const KNOWN_RENDER_TYPES = new Set([
  "terminal",
  "file",
  "diff",
  "search",
  "browser",
  "subagent",
  "interaction",
  "rag",
  "generic",
]);

export function parseToolResult(result: unknown): ParsedToolResult {
  if (result === null || result === undefined) {
    return { content: "", status: null, render: null, fallbackJson: null };
  }
  if (typeof result === "string") {
    return { content: result, status: null, render: null, fallbackJson: null };
  }
  if (typeof result !== "object") {
    return { content: String(result), status: null, render: null, fallbackJson: null };
  }
  const record = result as Record<string, unknown>;
  const content = typeof record.content === "string" ? record.content : "";
  const status = typeof record.status === "string" ? record.status : null;
  const rawRender = record.render;
  let render: ToolRenderContract | null = null;
  if (rawRender && typeof rawRender === "object") {
    const candidate = rawRender as Record<string, unknown>;
    const type = typeof candidate.type === "string" ? candidate.type : null;
    const version = typeof candidate.version === "number" ? candidate.version : null;
    const payload =
      candidate.payload && typeof candidate.payload === "object" && !Array.isArray(candidate.payload)
        ? (candidate.payload as Record<string, unknown>)
        : null;
    if (
      type &&
      version === TOOL_RENDER_CONTRACT_VERSION &&
      KNOWN_RENDER_TYPES.has(type) &&
      payload
    ) {
      const raw =
        candidate.raw && typeof candidate.raw === "object"
          ? (candidate.raw as Record<string, unknown>)
          : null;
      render = { type, version, payload, ...(raw ? { raw } : {}) };
    }
  }
  const fallbackJson = render ? null : JSON.stringify(result, null, 2);
  if (!render && !content) {
    return { content: fallbackJson ?? "", status, render: null, fallbackJson };
  }
  return { content, status, render, fallbackJson };
}
