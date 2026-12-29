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
  if (parsed.render.type === "rag") {
    const query = textField(payload, "query");
    const mode = textField(payload, "mode");
    interface RagToolPayload {
      total?: number;
      warnings?: string[];
      results?: Array<{
        citation?: string;
        kb?: string;
        document?: string;
        chunk?: number;
        score?: number;
        content?: string;
      }>;
    }
    let data: RagToolPayload | null = null;
    try {
      data = JSON.parse(output || content) as RagToolPayload;
    } catch {
      data = null;
    }
    return (
      <div className="tool-result-render tool-result-rag">
        <span className="tool-call-label">
          知识库检索{mode ? ` · ${mode === "semantic" ? "语义" : mode === "hybrid" ? "混合 + Reranker" : "关键词"}` : ""}
          {query ? ` · ${query}` : ""}
        </span>
        {data ? (
          <>
            {Array.isArray(data.warnings)
              ? data.warnings.map((warning, index) => (
                  <p className="error" key={`${warning}-${index}`}>
                    {warning}
                  </p>
                ))
              : null}
            {Array.isArray(data.results) && data.results.length > 0 ? (
              <div className="rag-citations">
                {data.results.map((item, index) => (
                  <article
                    className="rag-citation"
                    key={`${item.citation ?? index}-${item.document ?? index}-${index}`}
                  >
                    <header>
                      <strong>{item.citation ?? `[${index + 1}]`}</strong>{" "}
                      {item.kb ?? "知识库"} · {item.document ?? "文档"}
                      {typeof item.chunk === "number" ? ` · 分块 #${item.chunk}` : ""}
                      {typeof item.score === "number" ? ` · 得分 ${item.score.toFixed(3)}` : ""}
                    </header>
                    <pre>{item.content ?? ""}</pre>
                  </article>
                ))}
              </div>
            ) : (
              <pre>{output || "(无匹配结果)"}</pre>
            )}
          </>
        ) : (
          <pre>{output}</pre>
        )}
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
