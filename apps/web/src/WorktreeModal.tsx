import type { RuntimeClient, WorktreeApiModel } from "@freestudio/core";
import { useEffect, useState, type FormEvent, type ReactElement } from "react";

import { Modal } from "./Modal";
import { useAppStore } from "./store";

export function WorktreeModal({
  client,
  agentId,
  sessionId,
  onClose,
}: {
  client: RuntimeClient;
  agentId: string;
  sessionId: string;
  onClose: () => void;
}): ReactElement {
  const [worktrees, setWorktrees] = useState<WorktreeApiModel[]>([]);
  const [name, setName] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function reload(): Promise<void> {
    const list = await client.listWorktrees(agentId);
    setWorktrees(list);
  }

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    void client
      .listWorktrees(agentId)
      .then((list) => {
        if (!cancelled) setWorktrees(list);
      })
      .catch((caught) => {
        if (!cancelled) setError(caught instanceof Error ? caught.message : String(caught));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [agentId, client]);

  async function handleCreate(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setBusy(true);
    setMessage(null);
    setError(null);
    try {
      const created = await client.createWorktree(sessionId, name.trim() || null);
      setName("");
      await reload();
      setMessage(`已创建工作树 ${created.name}（分支 ${created.branch}）`);
      useAppStore.setState({ alertMessage: `已创建工作树 ${created.name}` });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handleMigrate(worktreeId: string | null): Promise<void> {
    setBusy(true);
    setMessage(null);
    setError(null);
    try {
      const result = await client.migrateSessionWorktree(sessionId, worktreeId);
      setMessage(`当前会话工作区已切换为：${result.workspace_path}`);
      useAppStore.setState({ alertMessage: `会话工作区已迁移：${result.workspace_path}` });
      await reload();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handleRemove(worktree: WorktreeApiModel): Promise<void> {
    if (!window.confirm(`确认移除工作树 ${worktree.name}？未提交修改会丢失。`)) {
      return;
    }
    setBusy(true);
    setMessage(null);
    setError(null);
    try {
      await client.deleteWorktree(worktree.id, true);
      await reload();
      setMessage(`已移除工作树 ${worktree.name}`);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title="Git 工作树与会话迁移" onClose={onClose}>
      <div className="settings-form worktree-modal">
        <p className="hint">
          工作树从当前工作区所在的 Git 仓库根目录创建并保存在 freestudio 数据目录中。
          迁移只修改当前会话的工作区；运行中的会话不能迁移或移除。
        </p>
        {message ? <p className="settings-message">{message}</p> : null}
        {error ? <p className="error">{error}</p> : null}
        <form className="settings-form" onSubmit={(event) => void handleCreate(event)}>
          <label>
            新工作树名称（可选）
            <input
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="例如 feature-a"
              disabled={busy}
            />
          </label>
          <div className="modal-actions">
            <button type="submit" disabled={busy}>
              创建并保留当前工作区
            </button>
            <button
              type="button"
              className="secondary"
              disabled={busy}
              onClick={() => void handleMigrate(null)}
            >
              迁移回主工作区
            </button>
          </div>
        </form>
        <section className="settings-panel">
          <h3>已有工作树</h3>
          {loading ? <p className="hint">正在加载...</p> : null}
          {!loading && worktrees.length === 0 ? (
            <p className="hint">当前 Agent 还没有受管工作树。</p>
          ) : null}
          <div className="extension-list">
            {worktrees.map((worktree) => (
              <div className="extension-card" key={worktree.id}>
                <div className="extension-card-head">
                  <strong>{worktree.name}</strong>
                  <span className="extension-badge">{worktree.branch}</span>
                </div>
                <p className="hint">{worktree.path}</p>
                <small className="hint">创建于 {new Date(worktree.created_at).toLocaleString()}</small>
                <div className="modal-actions">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleMigrate(worktree.id)}
                  >
                    迁移当前会话到此工作树
                  </button>
                  <button
                    type="button"
                    className="secondary danger"
                    disabled={busy}
                    onClick={() => void handleRemove(worktree)}
                  >
                    移除
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>
        <div className="modal-actions">
          <button type="button" className="secondary" onClick={onClose}>
            关闭
          </button>
        </div>
      </div>
    </Modal>
  );
}
