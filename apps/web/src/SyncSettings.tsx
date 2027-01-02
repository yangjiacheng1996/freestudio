import type {
  RuntimeClient,
  SyncBackupVersionApiModel,
  SyncConfigApiModel,
  SyncConfigUpdateInput,
} from "@freestudio/core";
import { useEffect, useState, type FormEvent, type ReactElement } from "react";

import { TestResultModal, type TestResultData } from "./TestResultModal";

interface SyncSettingsProps {
  client: RuntimeClient;
}

function errorText(caught: unknown): string {
  return caught instanceof Error ? caught.message : String(caught);
}

function formatBackupTime(value: string | null): string {
  if (!value) {
    return "未知时间";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return date.toLocaleString("zh-CN", { hour12: false, timeZoneName: "short" });
}

export function SyncSettings({ client }: SyncSettingsProps): ReactElement {
  const [config, setConfig] = useState<SyncConfigApiModel | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [running, setRunning] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [accessKeyId, setAccessKeyId] = useState("");
  const [secretAccessKey, setSecretAccessKey] = useState("");
  const [webdavUsername, setWebdavUsername] = useState("");
  const [webdavPassword, setWebdavPassword] = useState("");
  const [backups, setBackups] = useState<SyncBackupVersionApiModel[]>([]);
  const [loadingBackups, setLoadingBackups] = useState(false);
  const [restoring, setRestoring] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<TestResultData | null>(null);
  const [switching, setSwitching] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const current = await client.getSyncConfig();
        if (!cancelled) {
          setConfig(current);
        }
      } catch (caught) {
        if (!cancelled) {
          setError(errorText(caught));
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

  async function refresh(): Promise<void> {
    setConfig(await client.getSyncConfig());
  }

  async function save(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (!config) {
      return;
    }
    setSaving(true);
    setMessage(null);
    setError(null);
    try {
      const input: SyncConfigUpdateInput = {
        enabled: config.enabled,
        backend: config.backend,
        endpoint: config.endpoint,
        bucket: config.bucket,
        root_prefix: config.root_prefix,
        region: config.region,
        use_tls: true,
        storage_interval_hours: config.storage_interval_hours,
        max_retries: config.max_retries,
        max_backups: config.max_backups,
      };
      if (accessKeyId) {
        input.access_key_id = accessKeyId;
      }
      if (secretAccessKey) {
        input.secret_access_key = secretAccessKey;
      }
      if (webdavUsername) {
        input.webdav_username = webdavUsername;
      }
      if (webdavPassword) {
        input.webdav_password = webdavPassword;
      }
      const next = await client.updateSyncConfig(input);
      setConfig(next);
      setAccessKeyId("");
      setSecretAccessKey("");
      setWebdavUsername("");
      setWebdavPassword("");
      setMessage("同步备份配置已保存；凭据将加密存储。");
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setSaving(false);
    }
  }

  async function testConnection(): Promise<void> {
    setTesting(true);
    setMessage(null);
    setError(null);
    const started = performance.now();
    const modelName = config?.backend === "s3" ? "S3 兼容存储" : "WebDAV";
    try {
      const result = await client.testSyncConnection();
      setTestResult({
        modelName,
        ok: result.ok,
        latencyMs: Math.round(performance.now() - started),
        statusCode: result.status_code,
        message: result.message,
      });
      await refresh();
    } catch (caught) {
      setTestResult({
        modelName,
        ok: false,
        latencyMs: Math.round(performance.now() - started),
        statusCode: null,
        message: errorText(caught),
      });
    } finally {
      setTesting(false);
    }
  }

  async function runBackup(module: "storage"): Promise<void> {
    if (!window.confirm("立即备份将上传到远端，可能需要较长时间，确认继续吗？")) {
      return;
    }
    setRunning(module);
    setMessage(null);
    setError(null);
    try {
      const result = await client.runSyncBackup(module, true);
      setMessage(
        result.ok
          ? `${module} 备份完成，上传 ${result.files} 个文件。`
          : `${module} 备份未完成：${result.error ?? result.status}`,
      );
      if (!result.ok) {
        setError(result.error ?? result.status);
      }
      await refresh();
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setRunning(null);
    }
  }

  async function clearErrors(): Promise<void> {
    setError(null);
    setMessage(null);
    try {
      const next = await client.clearSyncErrors();
      setConfig(next);
      setMessage("已清除历史错误记录。");
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  async function loadBackups(): Promise<void> {
    setLoadingBackups(true);
    setError(null);
    try {
      setBackups(await client.listSyncBackups());
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setLoadingBackups(false);
    }
  }

  async function restoreBackup(name: string): Promise<void> {
    if (!window.confirm(`确定从远端备份 ${name} 恢复吗？当前数据会先备份，恢复后 runtime 会自动重启。`)) {
      return;
    }
    setRestoring(name);
    setMessage(null);
    setError(null);
    try {
      const result = await client.restoreSyncBackup(name, true);
      setMessage(
        result.ok
          ? `恢复完成：导入 ${result.imported.length} 个 Agent，跳过 ${result.skipped.length} 个同 ID Agent。`
          : `恢复失败：${result.warning ?? result.status}`,
      );
      if (!result.ok) {
        setError(result.warning ?? result.status);
      }
      await refresh();
      await loadBackups();
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setRestoring(null);
    }
  }

  async function deleteBackup(name: string): Promise<void> {
    if (!window.confirm(`确定永久删除远端备份 ${name} 吗？此操作不可撤销。`)) {
      return;
    }
    setDeleting(name);
    setMessage(null);
    setError(null);
    try {
      const result = await client.deleteSyncBackup(name, true);
      setMessage(`已删除远端备份 ${result.name}，共删除 ${result.deleted} 个文件。`);
      setBackups((current) => current.filter((item) => item.name !== name));
      await refresh();
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setDeleting(null);
    }
  }

  async function toggleEnabled(): Promise<void> {
    if (!config) {
      return;
    }
    setSwitching(true);
    setError(null);
    try {
      const next = await client.updateSyncConfig({ enabled: !config.enabled });
      setConfig(next);
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setSwitching(false);
    }
  }

  const ioBusy = running !== null || restoring !== null || deleting !== null || switching;

  return (
    <section className="settings-panel sync-settings">
      <h3>同步与远端备份</h3>
      {loading ? <p className="hint">正在读取同步配置...</p> : null}
      {config ? (
        <form className="settings-form" onSubmit={(event) => void save(event)}>
          <div className="sync-enabled-row">
            <button
              type="button"
              role="switch"
              aria-checked={config.enabled}
              disabled={ioBusy}
              aria-label="启用远端备份"
              className={`sync-switch${config.enabled ? " on" : ""}`}
              onClick={() => void toggleEnabled()}
            >
              <span className="sync-switch-thumb" />
            </button>
            <span className="sync-switch-label">启用远端备份</span>
          </div>
          <label className="hint">
            后端
            <select
              value={config.backend}
              onChange={(event) =>
                setConfig((current) =>
                  current
                    ? { ...current, backend: event.target.value as "s3" | "webdav" }
                    : current,
                )
              }
            >
              <option value="s3">S3 兼容存储</option>
              <option value="webdav">WebDAV</option>
            </select>
          </label>
          <label className="hint">
            Endpoint（必须 HTTPS）
            <input
              value={config.endpoint}
              onChange={(event) =>
                setConfig((current) =>
                  current ? { ...current, endpoint: event.target.value } : current,
                )
              }
              placeholder="https://s3.example.com 或 https://dav.example.com"
            />
          </label>
          <div className="workspace-path-row">
            <label className="hint">
              Bucket（S3）
              <input
                value={config.bucket}
                onChange={(event) =>
                  setConfig((current) =>
                    current ? { ...current, bucket: event.target.value } : current,
                  )
                }
              />
            </label>
            <label className="hint">
              Region
              <input
                value={config.region}
                onChange={(event) =>
                  setConfig((current) =>
                    current ? { ...current, region: event.target.value } : current,
                  )
                }
              />
            </label>
          </div>
          <label className="hint">
            根前缀（可选）
            <input
              value={config.root_prefix}
              onChange={(event) =>
                setConfig((current) =>
                  current ? { ...current, root_prefix: event.target.value } : current,
                )
              }
              placeholder="留空使用 backups/"
            />
          </label>
          <div className="workspace-path-row">
            <label className="hint">
              存储备份间隔（小时，0 关闭）
              <input
                type="number"
                min="0"
                value={config.storage_interval_hours}
                onChange={(event) =>
                  setConfig((current) =>
                    current
                      ? { ...current, storage_interval_hours: Number(event.target.value) }
                      : current,
                  )
                }
              />
            </label>
            <label className="hint">
              最大重试次数
              <input
                type="number"
                min="0"
                value={config.max_retries}
                onChange={(event) =>
                  setConfig((current) =>
                    current ? { ...current, max_retries: Number(event.target.value) } : current,
                  )
                }
              />
            </label>
            <label className="hint">
              最多保留备份数（0 不限）
              <input
                type="number"
                min="0"
                value={config.max_backups}
                onChange={(event) =>
                  setConfig((current) =>
                    current ? { ...current, max_backups: Number(event.target.value) } : current,
                  )
                }
              />
            </label>
          </div>
          <p className="hint">达到保留上限后会阻止新备份，不会自动删除旧版本。</p>
          {config.backend === "s3" ? (
            <div className="workspace-path-row">
              <label className="hint">
                Access Key ID
                <input
                  value={accessKeyId}
                  onChange={(event) => setAccessKeyId(event.target.value)}
                  placeholder={config.has_s3_access_key ? "已保存，留空保持不变" : "请输入"}
                />
              </label>
              <label className="hint">
                Secret Access Key
                <input
                  type="password"
                  value={secretAccessKey}
                  onChange={(event) => setSecretAccessKey(event.target.value)}
                  placeholder={config.has_s3_secret_key ? "已保存，留空保持不变" : "请输入"}
                />
              </label>
            </div>
          ) : (
            <div className="workspace-path-row">
              <label className="hint">
                WebDAV 用户名
                <input
                  value={webdavUsername}
                  onChange={(event) => setWebdavUsername(event.target.value)}
                  placeholder={config.has_webdav_username ? "已保存，留空保持不变" : "请输入"}
                />
              </label>
              <label className="hint">
                WebDAV 密码
                <input
                  type="password"
                  value={webdavPassword}
                  onChange={(event) => setWebdavPassword(event.target.value)}
                  placeholder={config.has_webdav_password ? "已保存，留空保持不变" : "请输入"}
                />
              </label>
            </div>
          )}
          <p className="hint">
            配置保存在 <code>config/sync.json</code>，凭据加密存储；备份排除 logs/cache/tmp，且不会上传 sync.json。
          </p>
          {!config.enabled ? (
            <p className="hint">远端备份尚未启用，请先勾选“启用远端备份”并保存配置。</p>
          ) : null}
          {config.enabled && config.storage_interval_hours === 0 ? (
            <p className="hint">存储自动备份已关闭，但可以手动立即备份。</p>
          ) : null}
          <div className="modal-actions">
            <button type="submit" disabled={saving || ioBusy}>
              {saving ? "保存中..." : "保存同步配置"}
            </button>
            <button type="button" className="secondary" disabled={testing || ioBusy} onClick={() => void testConnection()}>
              {testing ? "测试中..." : "测试连接"}
            </button>
            <button
              type="button"
              className="secondary"
              disabled={!config.enabled || ioBusy}
              title={!config.enabled ? "请先启用远端备份并保存配置" : undefined}
              onClick={() => void runBackup("storage")}
            >
              {running === "storage" ? "备份中..." : "立即备份存储"}
            </button>
            <button type="button" className="secondary" disabled={ioBusy} onClick={() => void clearErrors()}>
              清除历史错误记录
            </button>
            <button type="button" className="secondary" disabled={loadingBackups || ioBusy} onClick={() => void loadBackups()}>
              {loadingBackups ? "加载中..." : "加载远端备份"}
            </button>
          </div>
        </form>
      ) : null}
      {config ? (
        <div className="hint">
          {config.modules.map((item) => (
            <p key={item.module}>
              {item.module}：{item.last_status ?? "未运行"}
              {item.last_error ? `（上次记录：${item.last_error}）` : ""}
            </p>
          ))}
        </div>
      ) : null}
      {backups.length > 0 ? (
        <div className="hint restore-backups">
          <h4>恢复备份</h4>
          <p>新备份使用 backup-日期-时间-16位UUID 固定格式；页面时间按浏览器本地时区显示，旧备份仍可恢复。</p>
          {backups.map((item) => (
            <div className="restore-backup-row" key={item.name}>
              <span className="restore-backup-info" title={item.createdAt ?? undefined}>
                {item.name} · {formatBackupTime(item.createdAt)} · schema {item.databaseSchemaVersion ?? "未知"}
              </span>
              <div className="restore-backup-actions">
                <button
                  type="button"
                  className="secondary"
                  disabled={ioBusy}
                  onClick={() => void restoreBackup(item.name)}
                >
                  {restoring === item.name ? "恢复中..." : "恢复"}
                </button>
                <button
                  type="button"
                  className="secondary"
                  disabled={ioBusy}
                  onClick={() => void deleteBackup(item.name)}
                >
                  {deleting === item.name ? "删除中..." : "删除"}
                </button>
              </div>
            </div>
          ))}
        </div>
      ) : null}
      {ioBusy ? (
        <div className="io-progress" role="status" aria-live="polite">
          <progress aria-label="备份或恢复进度" />
          <p>
            {deleting
              ? `正在删除远端备份 ${deleting}，请稍候...`
              : switching
                ? "正在保存同步配置，请稍候..."
                : restoring
                  ? `正在恢复备份 ${restoring}，请稍候...`
                  : "正在备份存储，请稍候..."}
          </p>
        </div>
      ) : null}
      {message ? <p className="settings-message">{message}</p> : null}
      {error ? <p className="error">{error}</p> : null}
      {testResult ? (
        <TestResultModal result={testResult} onClose={() => setTestResult(null)} />
      ) : null}
    </section>
  );
}
