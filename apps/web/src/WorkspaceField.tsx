import type { RuntimeClient } from "@freestudio/core";
import { useState, type ReactElement } from "react";

import { DirectoryPicker } from "./DirectoryPicker";

interface WorkspaceFieldProps {
  client: RuntimeClient;
  mode: "default" | "external";
  path: string;
  defaultPath?: string;
  sharedWith?: string[];
  onChange: (next: { mode: "default" | "external"; path: string }) => void;
}

export function WorkspaceField({
  client,
  mode,
  path,
  defaultPath,
  sharedWith = [],
  onChange,
}: WorkspaceFieldProps): ReactElement {
  const [pickerOpen, setPickerOpen] = useState(false);
  const [openError, setOpenError] = useState<string | null>(null);

  async function openDirectory(target: string): Promise<void> {
    setOpenError(null);
    if (!window.freestudio?.openDirectory) {
      setOpenError("当前环境不支持打开目录");
      return;
    }
    try {
      const opened = await window.freestudio.openDirectory(target);
      if (!opened) {
        setOpenError("无法打开该目录");
      }
    } catch {
      setOpenError("无法打开该目录");
    }
  }

  async function browse(): Promise<void> {
    if (window.freestudio?.selectDirectory) {
      const selected = await window.freestudio.selectDirectory();
      if (selected) {
        onChange({ mode: "external", path: selected });
      }
      return;
    }
    setPickerOpen(true);
  }

  return (
    <div className="modal-field workspace-field">
      <span className="modal-field-label">工作区（生产资料目录）</span>
      <div className="workspace-mode-options">
        <label className={mode === "default" ? "permission-mode-card active" : "permission-mode-card"}>
          <input
            type="radio"
            name="workspace-mode"
            checked={mode === "default"}
            onChange={() => onChange({ mode: "default", path })}
          />
          <span>
            <strong>默认工作区</strong>
            <small>由 freestudio 在 Agent 私有目录中管理，仅存放本 Agent 的工作产物</small>
          </span>
        </label>
        <label className={mode === "external" ? "permission-mode-card active" : "permission-mode-card"}>
          <input
            type="radio"
            name="workspace-mode"
            checked={mode === "external"}
            onChange={() => onChange({ mode: "external", path })}
          />
          <span>
            <strong>使用本地目录</strong>
            <small>选择一个已有的本机代码项目作为工作区，文件与 Shell 操作限定在该目录内</small>
          </span>
        </label>
      </div>

      {mode === "external" ? (
        <>
          <div className="workspace-path-row">
            <input
              value={path}
              onChange={(event) => onChange({ mode: "external", path: event.target.value })}
              placeholder="例如：/home/me/projects/my-app"
              aria-label="外部工作区路径"
            />
            <button type="button" className="secondary" onClick={() => void browse()}>
              浏览...
            </button>
            {window.freestudio?.openDirectory && path ? (
              <button type="button" className="secondary" onClick={() => void openDirectory(path)}>
                打开
              </button>
            ) : null}
          </div>
          <small className="hint">
            如果多个 Agent 共用同一外部目录，可能会并发修改文件，请确认冲突风险；切换到外部目录后原默认工作区仍会保留。
          </small>
          {sharedWith.length > 0 ? (
            <p className="workspace-warning">
              该目录当前也被以下 Agent 使用：{sharedWith.join("、")}。并发修改可能导致冲突。
            </p>
          ) : null}
        </>
      ) : (
        <div className="workspace-path-row">
          <small className="hint">
            {defaultPath ? `默认工作区位置：${defaultPath}` : "默认工作区会随 Agent 自动创建并保留。"}
          </small>
          {defaultPath && window.freestudio?.openDirectory ? (
            <button
              type="button"
              className="secondary"
              onClick={() => void openDirectory(defaultPath)}
            >
              打开默认工作区
            </button>
          ) : null}
        </div>
      )}

      {openError ? <small className="error">{openError}</small> : null}

      {pickerOpen ? (
        <DirectoryPicker
          client={client}
          initialPath={path || undefined}
          onSelect={(selected) => {
            onChange({ mode: "external", path: selected });
            setPickerOpen(false);
          }}
          onCancel={() => setPickerOpen(false)}
        />
      ) : null}
    </div>
  );
}
