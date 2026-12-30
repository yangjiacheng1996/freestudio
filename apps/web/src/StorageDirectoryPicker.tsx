import type { DirectoryListingApiModel, RuntimeClient } from "@freestudio/core";
import { useEffect, useState, type ReactElement } from "react";

import { Modal } from "./Modal";

interface StorageDirectoryPickerProps {
  client: RuntimeClient;
  initialPath?: string | undefined;
  onSelect: (path: string) => void;
  onCancel: () => void;
}

export function StorageDirectoryPicker({
  client,
  initialPath,
  onSelect,
  onCancel,
}: StorageDirectoryPickerProps): ReactElement {
  const [listing, setListing] = useState<DirectoryListingApiModel | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load(path?: string): Promise<void> {
    setLoading(true);
    setError(null);
    try {
      const result = await client.listDirectories(path);
      setListing(result);
    } catch (caught) {
      const message = caught instanceof Error ? caught.message : String(caught);
      if (path) {
        try {
          const home = await client.listDirectories();
          setListing(home);
          setError(`${message}；已返回主目录，请重新选择。`);
        } catch (homeCaught) {
          const homeMessage = homeCaught instanceof Error ? homeCaught.message : String(homeCaught);
          setError(`${message}；也无法读取主目录：${homeMessage}`);
        }
      } else {
        setError(message);
      }
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load(initialPath);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [client, initialPath]);

  function choose(): void {
    if (!listing) {
      return;
    }
    if (!listing.is_empty) {
      setError("所选目录非空，请重新选择一个空目录");
      return;
    }
    onSelect(listing.path);
  }

  return (
    <Modal title="选择空的存储目录" onClose={onCancel} wide>
      <div className="directory-picker">
        <div className="directory-picker-toolbar">
          <button
            type="button"
            className="secondary"
            disabled={!listing?.parent || loading}
            onClick={() => listing?.parent && void load(listing.parent)}
          >
            上一级
          </button>
          <button type="button" className="secondary" disabled={loading} onClick={() => void load()}>
            主目录
          </button>
          <span className="directory-picker-current">{listing?.path ?? "..."}</span>
        </div>
        {error ? <p className="error">{error}</p> : null}
        <div className="directory-picker-list" role="listbox" aria-label="子目录列表">
          {loading ? <p className="hint">正在读取目录...</p> : null}
          {!loading && listing?.is_empty ? (
            <p className="hint">当前目录为空，可以直接选择。</p>
          ) : null}
          {!loading && listing && !listing.is_empty ? (
            <p className="error">当前目录非空，请重新选择一个空目录。</p>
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
        <div className="modal-actions">
          <button
            type="button"
            disabled={!listing || loading || !listing.is_empty}
            onClick={choose}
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
