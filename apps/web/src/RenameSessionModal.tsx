import { useState, type FormEvent, type ReactElement } from "react";

import { Modal } from "./Modal";

interface RenameSessionModalProps {
  initialTitle: string;
  onCancel: () => void;
  onSubmit: (title: string) => void;
}

export function RenameSessionModal({
  initialTitle,
  onCancel,
  onSubmit,
}: RenameSessionModalProps): ReactElement {
  const [title, setTitle] = useState(initialTitle);
  const [error, setError] = useState<string | null>(null);

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    const trimmed = title.trim();
    if (!trimmed) {
      setError("会话名称不能为空");
      return;
    }
    onSubmit(trimmed);
  }

  return (
    <Modal title="重命名会话" onClose={onCancel}>
      <form className="modal-form" onSubmit={handleSubmit}>
        <label>
          会话名称
          <input autoFocus value={title} onChange={(event) => setTitle(event.target.value)} />
        </label>
        {error ? <p className="error">{error}</p> : null}
        <div className="modal-actions">
          <button type="submit">保存</button>
          <button type="button" className="secondary" onClick={onCancel}>
            取消
          </button>
        </div>
      </form>
    </Modal>
  );
}
