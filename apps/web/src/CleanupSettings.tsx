import type {
  CleanupAuditApiModel,
  CleanupConfigApiModel,
  RuntimeClient,
} from "@freestudio/core";
import { useEffect, useState, type FormEvent, type ReactElement } from "react";

interface CleanupSettingsProps {
  client: RuntimeClient;
}

export function CleanupSettings({ client }: CleanupSettingsProps): ReactElement {
  const [config, setConfig] = useState<CleanupConfigApiModel | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [running, setRunning] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [audit, setAudit] = useState<CleanupAuditApiModel | null>(null);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const current = await client.getCleanupConfig();
        if (!cancelled) {
          setConfig(current);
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

  async function save(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (!config) {
      return;
    }
    setSaving(true);
    setMessage(null);
    setError(null);
    try {
      const next = await client.updateCleanupConfig({
        enabled: config.enabled,
        cacheMaxAgeDays: config.cacheMaxAgeDays,
        tmpMaxAgeDays: config.tmpMaxAgeDays,
        logMaxAgeDays: config.logMaxAgeDays,
      });
      setConfig(next);
      setMessage("清理配置已保存，后续启动和周期清理将使用新策略。");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setSaving(false);
    }
  }

  async function runNow(): Promise<void> {
    if (!window.confirm("立即清理将删除过期的缓存、临时文件和轮转日志。确认继续吗？")) {
      return;
    }
    setRunning(true);
    setMessage(null);
    setError(null);
    try {
      const result = await client.runCleanup(true);
      setMessage(
        `清理完成：缓存 ${result.cacheDeleted} 个、临时文件 ${result.tmpDeleted} 个、轮转日志 ${result.logsDeleted} 个；错误 ${result.errors} 个。`,
      );
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setRunning(false);
    }
  }

  async function auditLogs(): Promise<void> {
    setError(null);
    try {
      const result = await client.auditCleanupLogs();
      setAudit(result);
      setMessage(
        result.findings > 0
          ? `日志审计发现 ${result.findings} 处可能的敏感信息；已只显示位置，不显示凭据。请检查并由人类处理。`
          : `日志审计完成，扫描 ${result.filesScanned} 个文件，未发现高置信度凭据。`,
      );
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    }
  }

  return (
    <section className="settings-panel cleanup-settings">
      <h3>清理与日志安全</h3>
      {loading ? <p className="hint">正在读取清理配置...</p> : null}
      {config ? (
        <form className="settings-form" onSubmit={(event) => void save(event)}>
          <label className="hint">
            <input
              type="checkbox"
              checked={config.enabled}
              onChange={(event) =>
                setConfig((current) => (current ? { ...current, enabled: event.target.checked } : current))
              }
            />
            自动清理缓存、临时文件和轮转日志
          </label>
          <div className="workspace-path-row">
            <label className="hint">
              缓存保留天数
              <input
                type="number"
                min="1"
                value={config.cacheMaxAgeDays}
                onChange={(event) =>
                  setConfig((current) =>
                    current ? { ...current, cacheMaxAgeDays: Number(event.target.value) } : current,
                  )
                }
              />
            </label>
            <label className="hint">
              临时文件保留天数
              <input
                type="number"
                min="1"
                value={config.tmpMaxAgeDays}
                onChange={(event) =>
                  setConfig((current) =>
                    current ? { ...current, tmpMaxAgeDays: Number(event.target.value) } : current,
                  )
                }
              />
            </label>
            <label className="hint">
              日志保留天数
              <input
                type="number"
                min="1"
                value={config.logMaxAgeDays}
                onChange={(event) =>
                  setConfig((current) =>
                    current ? { ...current, logMaxAgeDays: Number(event.target.value) } : current,
                  )
                }
              />
            </label>
          </div>
          <p className="hint">配置保存在 <code>config/cleanup.json</code>；新日志会自动脱敏。</p>
          <div className="modal-actions">
            <button type="submit" disabled={saving}>
              {saving ? "保存中..." : "保存清理配置"}
            </button>
            <button type="button" className="secondary" disabled={running} onClick={() => void runNow()}>
              {running ? "清理中..." : "立即清理"}
            </button>
            <button type="button" className="secondary" onClick={() => void auditLogs()}>
              审计日志
            </button>
          </div>
        </form>
      ) : null}
      {message ? <p className="settings-message">{message}</p> : null}
      {error ? <p className="error">{error}</p> : null}
      {audit && audit.locations.length > 0 ? (
        <p className="hint">
          可疑位置：{audit.locations.slice(0, 10).map((item) => `${item.file}:${item.line}`).join("、")}
        </p>
      ) : null}
    </section>
  );
}
