import type { RuntimeClient, StorageApiModel } from "@freestudio/core";
import { useEffect, useState, type FormEvent, type ReactElement } from "react";

interface StorageSettingsProps {
  client: RuntimeClient;
}

export function StorageSettings({ client }: StorageSettingsProps): ReactElement {
  const [storage, setStorage] = useState<StorageApiModel | null>(null);
  const [target, setTarget] = useState("");
  const [nonempty, setNonempty] = useState<"reject" | "unique_subdirectory">("reject");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const current = await client.getStorage();
        if (!cancelled) {
          setStorage(current);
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

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (!target.trim()) {
      setError("请输入目标存储目录");
      return;
    }
    if (
      !window.confirm(
        "迁移将移动存储目录并要求重启 runtime。确认继续吗？迁移前会检查运行任务、路径、空间和文件完整性。",
      )
    ) {
      return;
    }
    setSaving(true);
    setMessage(null);
    setError(null);
    try {
      const result = await client.migrateStorage({ path: target.trim(), nonempty });
      setStorage((current) =>
        current ? { ...current, storageDir: result.storageDir } : current,
      );
      setTarget("");
      setMessage(
        `存储目录已迁移到 ${result.storageDir}。${result.restartRequired ? "请重启 runtime 以加载新目录。" : ""}${
          result.warning ? ` ${result.warning}` : ""
        }`,
      );
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="settings-panel storage-settings">
      <h3>存储与安全</h3>
      {loading ? <p className="hint">正在读取存储信息...</p> : null}
      {storage ? (
        <>
          <p className="hint">
            当前存储目录：<code>{storage.storageDir}</code>
          </p>
          <p className="hint">
            指针文件：<code>{storage.pointerFile}</code> · schemaVersion {storage.schemaVersion}
          </p>
          <form className="settings-form" onSubmit={(event) => void handleSubmit(event)}>
            <label>
              目标存储目录
              <input
                type="text"
                autoComplete="off"
                placeholder="例如 /home/user/.freestudio-new"
                value={target}
                onChange={(event) => setTarget(event.target.value)}
              />
            </label>
            <label>
              目标目录非空时
              <select
                value={nonempty}
                onChange={(event) =>
                  setNonempty(event.target.value as "reject" | "unique_subdirectory")
                }
              >
                <option value="reject">拒绝覆盖</option>
                <option value="unique_subdirectory">创建唯一子目录</option>
              </select>
            </label>
            <p className="hint">
              迁移前会检查运行任务、目标权限、剩余空间和文件完整性。成功后需要重启 runtime。
            </p>
            <div className="modal-actions">
              <button type="submit" disabled={saving}>
                {saving ? "迁移中..." : "迁移存储目录"}
              </button>
            </div>
          </form>
        </>
      ) : null}
      {message ? <p className="settings-message">{message}</p> : null}
      {error ? <p className="error">{error}</p> : null}
    </section>
  );
}
