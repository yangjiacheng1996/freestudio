import { RuntimeApiError, RuntimeClient } from "@freestudio/core";
import { StudioShell } from "@freestudio/ui";
import { useEffect, useRef, useState, type FormEvent, type ReactElement } from "react";

export function App(): ReactElement {
  const [baseUrl, setBaseUrl] = useState("http://127.0.0.1:48731");
  const [instanceId, setInstanceId] = useState("");
  const [token, setToken] = useState("");
  const [status, setStatus] = useState("未连接 runtime");
  const [error, setError] = useState<string | null>(null);
  const [autoConnected, setAutoConnected] = useState(false);
  const clientRef = useRef<RuntimeClient | null>(null);

  useEffect(() => {
    const bridge = window.freestudio;
    if (!bridge?.getConnection) {
      return;
    }
    let cancelled = false;
    setStatus("正在连接内置 Runtime...");
    void (async () => {
      try {
        const connection = await bridge.getConnection();
        const client = new RuntimeClient(connection);
        const health = await client.health();
        if (cancelled) {
          return;
        }
        clientRef.current = client;
        setAutoConnected(true);
        setError(null);
        setStatus(`已连接 protocol v${health.protocolVersion} / ${health.version}`);
      } catch (err) {
        if (cancelled) {
          return;
        }
        setStatus("连接内置 Runtime 失败");
        setError(err instanceof RuntimeApiError ? `${err.code}: ${err.message}` : String(err));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  async function handleConnect(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setError(null);
    setStatus("正在连接...");
    try {
      const client = new RuntimeClient({ baseUrl, instanceId, token });
      const health = await client.health();
      clientRef.current = client;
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
      {autoConnected ? (
        <p>已通过 Electron 内置 Chromium 与本地 Runtime 建立认证连接。</p>
      ) : (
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
      )}
      {autoConnected && error ? <p className="error">{error}</p> : null}
    </div>
  );
}
