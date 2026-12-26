import type { TemplateApiModel } from "@freestudio/core";
import { useState, type FormEvent, type ReactElement } from "react";

import { Modal } from "./Modal";

interface CreateAgentModalProps {
  templates: TemplateApiModel[];
  onCancel: () => void;
  onSubmit: (name: string, templateId: string) => void;
}

export function CreateAgentModal({
  templates,
  onCancel,
  onSubmit,
}: CreateAgentModalProps): ReactElement {
  const [name, setName] = useState("");
  const [templateId, setTemplateId] = useState(templates[0]?.id ?? "code");
  const [error, setError] = useState<string | null>(null);

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      setError("请输入 Agent 名称");
      return;
    }
    onSubmit(trimmed, templateId);
  }

  return (
    <Modal title="创建 Agent" onClose={onCancel}>
      <form className="modal-form" onSubmit={handleSubmit}>
        <label>
          Agent 名称
          <input
            autoFocus
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="例如：我的编码助手"
          />
        </label>
        <label>
          Agent 模板
          <select value={templateId} onChange={(event) => setTemplateId(event.target.value)}>
            {templates.map((template) => (
              <option key={template.id} value={template.id}>
                {template.name} - {template.description}
              </option>
            ))}
          </select>
        </label>
        {error ? <p className="error">{error}</p> : null}
        <div className="modal-actions">
          <button type="submit">创建</button>
          <button type="button" className="secondary" onClick={onCancel}>
            取消
          </button>
        </div>
      </form>
    </Modal>
  );
}
