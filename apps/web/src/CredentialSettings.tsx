import type { CredentialAuditApiModel, RuntimeClient } from "@freestudio/core";
import { useEffect, useState, type ReactElement } from "react";

interface CredentialSettingsProps {
  client: RuntimeClient;
}

export function CredentialSettings({ client }: CredentialSettingsProps): ReactElement {
  const [status, setStatus] = useState<CredentialAuditApiModel | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function refresh(): Promise<void> {
    setLoading(true);
    setError(null);
    try {
      setStatus(await client.getCredentialStatus());
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const current = await client.getCredentialStatus();
        if (!cancelled) {
          setStatus(current);
        }
      } catch (caught) {
        if (!cancelled) {
          setError(caught instanceof Error ? caught.message : String(caught));
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [client]);

  return (
    <section className="settings-panel credential-settings">
      <h3>凭据安全</h3>
      {loading ? <p className="hint">正在检查凭据存储...</p> : null}
      {status ? (
        <>
          <p className="hint">
            存储模式：<strong>{status.mode === "os" ? "操作系统安全存储" : "本地加密存储"}</strong>
          </p>
          {status.warning ? <p className="settings-message">{status.warning}</p> : null}
          <p className="hint">
            加密记录 {status.credentials} 个 · 旧密文 {status.legacyEncrypted} 个 · 潜在明文请求头 {status.plaintextHeaders} 个 · 潜在明文文件 {status.plaintextFiles} 个
          </p>
          {status.locations.length > 0 ? (
            <p className="hint">
              待处理位置：{status.locations.slice(0, 10).map((item) => `${item.file}:${item.line}`).join("、")}
            </p>
          ) : null}
        </>
      ) : null}
      <div className="modal-actions">
        <button type="button" className="secondary" disabled={loading} onClick={() => void refresh()}>
          {loading ? "检查中..." : "重新审计凭据"}
        </button>
      </div>
      {error ? <p className="error">{error}</p> : null}
    </section>
  );
}
