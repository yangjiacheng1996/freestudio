import type { AgentApiModel, RuntimeClient } from "@freestudio/core";
import { useState, type ReactElement } from "react";

import { useAppStore } from "./store";

interface AgentIOSectionProps {
  client: RuntimeClient;
  agent?: AgentApiModel;
  mode?: "export" | "import" | "both";
  onImported?: () => Promise<void> | void;
  onConflict?: (agent: AgentApiModel) => void;
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

async function fileToBase64(file: File): Promise<string> {
  const buffer = await file.arrayBuffer();
  const bytes = new Uint8Array(buffer);
  const chunks: string[] = [];
  const chunkSize = 0x8000;
  for (let offset = 0; offset < bytes.length; offset += chunkSize) {
    const slice = bytes.subarray(offset, offset + chunkSize);
    let binary = "";
    for (let index = 0; index < slice.length; index += 1) {
      binary += String.fromCharCode(slice[index] ?? 0);
    }
    chunks.push(binary);
  }
  return btoa(chunks.join(""));
}

function downloadPackage(filename: string, packageBase64: string): void {
  const binary = atob(packageBase64);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) {
    bytes[index] = binary.charCodeAt(index);
  }
  const url = URL.createObjectURL(new Blob([bytes], { type: "application/zip" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

export function AgentIOSection({
  client,
  agent,
  mode = "both",
  onImported,
  onConflict,
}: AgentIOSectionProps): ReactElement {
  const agents = useAppStore((state) => state.agents);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [conflictAgent, setConflictAgent] = useState<AgentApiModel | null>(null);

  async function handleExport(): Promise<void> {
    if (!agent) {
      return;
    }
    setBusy(true);
    setMessage(null);
    setError(null);
    try {
      const result = await client.exportAgent(agent.id);
      downloadPackage(result.filename, result.package_base64);
      setMessage("完整迁移包已导出并开始下载");
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handleImport(): Promise<void> {
    if (!file) {
      setError("请选择要导入的 Agent ZIP 压缩包");
      return;
    }
    setBusy(true);
    setMessage(null);
    setError(null);
    setConflictAgent(null);
    try {
      const packageBase64 = await fileToBase64(file);
      const check = await client.checkAgentImport(packageBase64);
      if (check.conflictAgentId) {
        const conflict = agents.find((item) => item.id === check.conflictAgentId) ?? null;
        setConflictAgent(conflict);
        setError(
          `已存在同名 Agent“${check.conflictAgentName ?? check.agentName}”，请先将本地 Agent 改名后再导入。`,
        );
        return;
      }
      const result = await client.importAgent(packageBase64);
      setMessage(`已导入 Agent：${result.agent.name}（${result.agent.id}）`);
      setFile(null);
      if (onImported) {
        await onImported();
      }
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  const title = mode === "export" ? "导出 Agent" : mode === "import" ? "导入 Agent" : "Agent 导入导出";

  return (
    <section className="settings-panel agent-io-section">
      <h3>{title}</h3>
      {mode !== "import" && agent ? (
        <>
          <p className="hint">
            始终导出完整迁移包，包含 Agent 配置、Skills、自定义工具、default_workspace 和
            data/agent.sqlite3。Provider 凭据和外部工作区不会导出。Agent 有运行中或等待审批的会话时，
            必须等其空闲后再导出。
          </p>
          <div className="modal-actions">
            <button type="button" disabled={busy} onClick={() => void handleExport()}>
              导出完整迁移包
            </button>
          </div>
        </>
      ) : null}
      {mode !== "export" ? (
        <>
          <label>
            导入 Agent ZIP 压缩包
            <input
              type="file"
              accept=".zip,application/zip"
              onChange={(event) => {
                setFile(event.target.files?.[0] ?? null);
                setConflictAgent(null);
                setError(null);
              }}
            />
          </label>
          <div className="modal-actions">
            <button type="button" disabled={busy || !file} onClick={() => void handleImport()}>
              导入所选压缩包
            </button>
            {conflictAgent && onConflict ? (
              <button type="button" className="secondary" onClick={() => onConflict(conflictAgent)}>
                去重命名本地 Agent
              </button>
            ) : null}
          </div>
        </>
      ) : null}
      {message ? <p className="settings-message">{message}</p> : null}
      {error ? <p className="error">{error}</p> : null}
    </section>
  );
}
