import { RuntimeApiError, RuntimeClient } from "@freestudio/core";
import { StudioShell } from "@freestudio/ui";
import { useState, type FormEvent, type ReactElement } from "react";

export function App(): ReactElement {
  const [baseUrl, setBaseUrl] = useState("http://127.0.0.1:48731");
  const [instanceId, setInstanceId] = useState("");
  const [token, setToken] = useState("");
  const [status, setStatus] = useState("未连接 runtime");
  const [error, setError] = useState<string | null>(null);

  async function handleConnect(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setError(null);
    setStatus("正在连接...");
    try {
      const client = new RuntimeClient({ baseUrl, instanceId, token });
      const health = await client.health();
      setStatus(`已连接 protocol v${health.protocolVersion} / ${health.version}`);
      setToken("");
    } catch (err) {
      setStatus("连接失败");
      setError(err instanceof RuntimeApiError ? `${err.code}: ${err.message}` : "未知错误");
    }
  }

  return (
    <div className="app">
      <header>
        <h1>freestudio</h1>
        <span>{status}</span>
      </header>
      <StudioShell />
      <form className="connection-form" onSubmit={(event) => void handleConnect(event)}>
        <h2>连接本地 Runtime</h2>
        <label>
          Base URL
          <input value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} required />
        </label>
        <label>
          Instance UUID
          <input
            value={instanceId}
            onChange={(event) => setInstanceId(event.target.value)}
            required
          />
        </label>
        <label>
          Token
          <input
            type="password"
            value={token}
            onChange={(event) => setToken(event.target.value)}
            required
          />
        </label>
        {error ? <p className="error">{error}</p> : null}
        <button type="submit">连接并验证</button>
      </form>
    </div>
  );
}
