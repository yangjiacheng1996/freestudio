import type { DirectoryListingApiModel, RuntimeClient } from "@freestudio/core";
import { useEffect, useState, type ReactElement } from "react";

import { Modal } from "./Modal";

interface DirectoryPickerProps {
  client: RuntimeClient;
  initialPath?: string | undefined;
  onSelect: (path: string) => void;
  onCancel: () => void;
}

export function DirectoryPicker({
  client,
  initialPath,
  onSelect,
  onCancel,
}: DirectoryPickerProps): ReactElement {
  const [listing, setListing] = useState<DirectoryListingApiModel | null>(null);
  const [pathInput, setPathInput] = useState(initialPath ?? "");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load(path?: string): Promise<void> {
    setLoading(true);
    setError(null);
    try {
      const result = await client.listDirectories(path);
      setListing(result);
      setPathInput(result.path);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load(initialPath);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [client, initialPath]);

  function goToTypedPath(): void {
    const target = pathInput.trim();
    if (!target) {
      return;
    }
    void load(target);
  }

  return (
    <Modal title="选择本地目录" onClose={onCancel} wide>
      <div className="directory-picker">
        <div className="directory-picker-path">
          <input
            value={pathInput}
            onChange={(event) => setPathInput(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                goToTypedPath();
              }
            }}
            placeholder="输入绝对路径..."
            aria-label="目录路径"
          />
          <button type="button" disabled={loading} onClick={() => goToTypedPath()}>
            前往
          </button>
        </div>
        <div className="directory-picker-toolbar">
          <button
            type="button"
            className="secondary"
            disabled={!listing?.parent || loading}
            onClick={() => listing?.parent && void load(listing.parent)}
          >
            上一级
          </button>
          <button
            type="button"
            className="secondary"
            disabled={!listing?.home || loading}
            onClick={() => listing?.home && void load(listing.home)}
          >
            主目录
          </button>
          <span className="directory-picker-current">{listing?.path ?? "..."}</span>
        </div>
        {error ? <p className="error">{error}</p> : null}
        <div className="directory-picker-list" role="listbox" aria-label="子目录列表">
          {loading ? <p className="hint">正在读取目录...</p> : null}
          {!loading && listing && listing.entries.length === 0 ? (
            <p className="hint">当前目录下没有子目录，可直接选择此目录。</p>
          ) : null}
          {!loading
            ? listing?.entries.map((entry) => (
                <button
                  key={entry.path}
                  type="button"
                  className="directory-picker-entry"
                  onClick={() => void load(entry.path)}
                >
                  <span aria-hidden="true">📁</span>
                  <span>{entry.name}</span>
                </button>
              ))
            : null}
        </div>
        {error ? <p className="hint">也可以直接在路径输入框中修改绝对路径后点击“前往”。</p> : null}
        <div className="modal-actions">
          <button
            type="button"
            disabled={!listing || loading}
            onClick={() => listing && onSelect(listing.path)}
          >
            选择此目录
          </button>
          <button type="button" className="secondary" onClick={onCancel}>
            取消
          </button>
        </div>
      </div>
    </Modal>
  );
}
