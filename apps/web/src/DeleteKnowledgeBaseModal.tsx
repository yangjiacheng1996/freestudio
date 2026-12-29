import type { RagKnowledgeBaseApiModel, RuntimeClient } from "@freestudio/core";
import { useState, type FormEvent, type ReactElement } from "react";

import { Modal } from "./Modal";

interface DeleteKnowledgeBaseModalProps {
  client: RuntimeClient;
  knowledgeBase: RagKnowledgeBaseApiModel;
  onClose: () => void;
  onDeleted: () => Promise<void> | void;
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export function DeleteKnowledgeBaseModal({
  client,
  knowledgeBase,
  onClose,
  onDeleted,
}: DeleteKnowledgeBaseModalProps): ReactElement {
  const [confirmationName, setConfirmationName] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const confirmed = confirmationName === knowledgeBase.name;

  async function handleDelete(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (!confirmed) {
      setError("请输入完全一致的知识库名称后才能删除");
      return;
    }
    setDeleting(true);
    setError(null);
    try {
      await client.deleteKnowledgeBase(knowledgeBase.id);
      await onDeleted();
      onClose();
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setDeleting(false);
    }
  }

  return (
    <Modal title="删除知识库" onClose={onClose}>
      <form className="settings-form delete-knowledge-base-form" onSubmit={(event) => void handleDelete(event)}>
        <p className="modal-message">
          此操作将永久删除知识库“<strong>{knowledgeBase.name}</strong>”及其文档源文件、分块、索引和 Agent
          挂载关系，无法恢复。
        </p>
        <p className="hint">
          为防止误删，请输入完全一致的名称 <code>{knowledgeBase.name}</code>。
        </p>
        <label>
          确认知识库名称
          <input
            autoFocus
            required
            value={confirmationName}
            onChange={(event) => setConfirmationName(event.target.value)}
            placeholder={knowledgeBase.name}
          />
        </label>
        {error ? <p className="error">{error}</p> : null}
        <div className="modal-actions">
          <button type="submit" className="danger" disabled={!confirmed || deleting}>
            {deleting ? "删除中..." : "确认删除"}
          </button>
          <button type="button" className="secondary" onClick={onClose}>
            取消
          </button>
        </div>
      </form>
    </Modal>
  );
}
