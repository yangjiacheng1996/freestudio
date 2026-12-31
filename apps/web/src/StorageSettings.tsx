import type { RuntimeClient, StorageApiModel, StorageMigrateApiModel } from "@freestudio/core";
import { useEffect, useState, type FormEvent, type ReactElement } from "react";

import { StorageDirectoryPicker } from "./StorageDirectoryPicker";

interface StorageSettingsProps {
  client: RuntimeClient;
  onMigrated: (result: StorageMigrateApiModel) => Promise<void>;
}

export function StorageSettings({ client, onMigrated }: StorageSettingsProps): ReactElement {
  const [storage, setStorage] = useState<StorageApiModel | null>(null);
  const [target, setTarget] = useState("");
  const [pickerOpen, setPickerOpen] = useState(false);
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

  async function selectTarget(path: string): Promise<void> {
    setError(null);
    try {
      const listing = await client.listDirectories(path);
      if (!listing.is_empty) {
        setTarget("");
        setError("所选目录非空，请重新选择一个空目录");
        return;
      }
      setTarget(listing.path);
    } catch (caught) {
      setTarget("");
      setError(caught instanceof Error ? caught.message : String(caught));
    }
  }

  async function browse(): Promise<void> {
    setError(null);
    if (window.freestudio?.selectDirectory) {
      const selected = await window.freestudio.selectDirectory();
      if (selected) {
        await selectTarget(selected);
      }
      return;
    }
    setPickerOpen(true);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (!target) {
      setError("请先选择一个空的目标存储目录");
      return;
    }
    if (
      !window.confirm(
        "迁移将移动存储目录，并自动重启 runtime 和恢复 Web 连接。确认继续吗？迁移前会检查运行任务、路径、空间和文件完整性。",
      )
    ) {
      return;
    }
    setSaving(true);
    setMessage("正在迁移存储目录，请稍候...");
    setError(null);
    try {
      const result = await client.migrateStorage({ path: target, nonempty: "reject" });
      setStorage((current) =>
        current ? { ...current, storageDir: result.storageDir } : current,
      );
      setTarget("");
      if (result.restartRequired && result.autoRestart !== false) {
        setMessage(
          `存储目录已迁移到 ${result.storageDir}。runtime 正在自动重启并恢复连接，请稍候...`,
        );
        try {
          await onMigrated(result);
        } catch (caught) {
          setMessage(`存储目录已迁移到 ${result.storageDir}，但 runtime 自动重启或连接恢复失败。`);
          setError(`自动恢复连接失败：${caught instanceof Error ? caught.message : String(caught)}`);
          return;
        }
        setError(null);
        setMessage(
          `存储目录已迁移到 ${result.storageDir}。runtime 已自动重启并恢复连接。${result.warning ? ` ${result.warning}` : ""}`,
        );
      } else if (result.restartRequired) {
        setMessage(`存储目录已迁移到 ${result.storageDir}，但自动重启未被当前运行方式接受。`);
        setError(result.warning ?? "当前 runtime 未安排自动重启，连接恢复失败。");
      } else {
        setMessage(`存储目录已迁移到 ${result.storageDir}。${result.warning ? ` ${result.warning}` : ""}`);
      }
    } catch (caught) {
      setMessage(null);
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="settings-panel storage-settings">
      <h3>存储目录更改</h3>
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
            <div className="workspace-path-row">
              <code>{target || "尚未选择目标目录"}</code>
              <button type="button" className="secondary" onClick={() => void browse()}>
                选择目录...
              </button>
            </div>
            <p className="hint">请选择一个空目录；隐藏目录也可以选择。非空目录将要求重新选择。</p>
            <p className="hint">
              迁移前会检查运行任务、目标权限、剩余空间和文件完整性。成功后会自动重启 runtime 并恢复 Web 连接。
            </p>
            <div className="modal-actions">
              <button type="submit" disabled={saving || !target}>
                {saving ? "迁移/恢复中..." : "迁移存储目录"}
              </button>
            </div>
          </form>
        </>
      ) : null}
      {message ? <p className="settings-message">{message}</p> : null}
      {error ? <p className="error">{error}</p> : null}
      {pickerOpen ? (
        <StorageDirectoryPicker
          client={client}
          initialPath={target || undefined}
          onSelect={(path) => {
            setTarget(path);
            setPickerOpen(false);
            setError(null);
          }}
          onCancel={() => setPickerOpen(false)}
        />
      ) : null}
    </section>
  );
}
