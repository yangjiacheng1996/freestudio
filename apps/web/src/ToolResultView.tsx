import type { ReactElement } from "react";

import { parseToolResult } from "./toolResultContract";

function textField(payload: Record<string, unknown>, key: string, fallback = ""): string {
  const value = payload[key];
  return typeof value === "string" ? value : fallback;
}

export function ToolResultView({
  result,
  fallbackContent = "",
}: {
  result: unknown;
  fallbackContent?: string;
}): ReactElement | null {
  const parsed = parseToolResult(result);
  const content = parsed.content || fallbackContent;
  if (!parsed.render) {
    if (!content && !parsed.fallbackJson) {
      return null;
    }
    return (
      <div className="tool-result-generic">
        <span className="tool-call-label">结果（通用文本）</span>
        <pre>{content || parsed.fallbackJson}</pre>
      </div>
    );
  }
  const payload = parsed.render.payload;
  const output = textField(payload, "content", content);
  const source = textField(payload, "source");
  if (parsed.render.type === "terminal") {
    const command = textField(payload, "command");
    return (
      <div className="tool-result-render tool-result-terminal">
        <span className="tool-call-label">终端</span>
        {command ? <code className="tool-result-command">$ {command}</code> : null}
        <pre>{output || "(无输出)"}</pre>
        {parsed.render.raw ? (
          <details className="tool-result-raw">
            <summary>原始结果</summary>
            <pre>{JSON.stringify(parsed.render.raw, null, 2)}</pre>
          </details>
        ) : null}
      </div>
    );
  }
  if (parsed.render.type === "file") {
    const path = textField(payload, "path");
    return (
      <div className="tool-result-render tool-result-file">
        <span className="tool-call-label">文件{path ? ` · ${path}` : ""}</span>
        <pre>{output}</pre>
      </div>
    );
  }
  if (parsed.render.type === "diff") {
    const path = textField(payload, "path");
    return (
      <div className="tool-result-render tool-result-diff">
        <span className="tool-call-label">变更{path ? ` · ${path}` : ""}</span>
        <pre>{output}</pre>
      </div>
    );
  }
  if (parsed.render.type === "search") {
    const query = textField(payload, "query");
    return (
      <div className="tool-result-render tool-result-search">
        <span className="tool-call-label">搜索{query ? ` · ${query}` : ""}</span>
        <pre>{output || "(无匹配结果)"}</pre>
      </div>
    );
  }
  if (parsed.render.type === "browser") {
    const target = textField(payload, "url");
    return (
      <div className="tool-result-render tool-result-browser">
        <span className="tool-call-label">浏览器{target ? ` · ${target}` : ""}</span>
        <pre>{output}</pre>
      </div>
    );
  }
  if (parsed.render.type === "subagent") {
    const agent = textField(payload, "agent");
    return (
      <div className="tool-result-render tool-result-subagent">
        <span className="tool-call-label">子智能体{agent ? ` · ${agent}` : ""}</span>
        <pre>{output}</pre>
      </div>
    );
  }
  return (
    <div className="tool-result-render tool-result-generic">
      <span className="tool-call-label">{source ? `结果 · ${source}` : "结果"}</span>
      <pre>{output}</pre>
    </div>
  );
}
