import { useState, type FormEvent, type ReactElement } from "react";

import { Modal } from "./Modal";

interface DeleteAgentModalProps {
  agentName: string;
  busy: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}

export function DeleteAgentModal({
  agentName,
  busy,
  onCancel,
  onConfirm,
}: DeleteAgentModalProps): ReactElement {
  const [typedName, setTypedName] = useState("");
  const matches = typedName.trim() === agentName;

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    if (matches && !busy) {
      onConfirm();
    }
  }

  return (
    <Modal title="删除 Agent" onClose={onCancel}>
      <form className="modal-form delete-agent-form" onSubmit={handleSubmit}>
        <p className="delete-warning">
          此操作不可撤销。将永久删除 Agent <strong>{agentName}</strong> 的配置、默认工作区和会话数据。
        </p>
        <label>
          请输入 Agent 名称 <code>{agentName}</code> 以确认删除
          <input
            autoFocus
            value={typedName}
            onChange={(event) => setTypedName(event.target.value)}
            placeholder={agentName}
            autoComplete="off"
            spellCheck={false}
          />
        </label>
        {typedName && !matches ? (
          <p className="error">输入的 Agent 名称不匹配</p>
        ) : null}
        <div className="modal-actions">
          <button type="button" className="secondary" onClick={onCancel}>
            取消
          </button>
          <button type="submit" className="danger" disabled={!matches || busy}>
            {busy ? "删除中..." : "我确认删除此 Agent"}
          </button>
        </div>
      </form>
    </Modal>
  );
}
