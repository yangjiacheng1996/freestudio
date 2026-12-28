import type {
  ModelApiModel,
  ProviderApiModel,
  RuntimeClient,
  TemplateApiModel,
} from "@freestudio/core";
import { useEffect, useState, type FormEvent, type ReactElement } from "react";

import { AgentModelPicker } from "./AgentModelPicker";
import { FallbackModelOrder } from "./FallbackModelOrder";
import { Modal } from "./Modal";
import { WorkspaceField } from "./WorkspaceField";

interface CreateAgentModalProps {
  client: RuntimeClient;
  templates: TemplateApiModel[];
  onCancel: () => void;
  onSubmit: (
    name: string,
    templateId: string,
    modelPks: string[],
    defaultModelPk: string | null,
    workspacePath: string | null,
    options: { fallbackModelPks: string[]; localOnly: boolean },
  ) => void;
}

export function CreateAgentModal({
  client,
  templates,
  onCancel,
  onSubmit,
}: CreateAgentModalProps): ReactElement {
  const [name, setName] = useState("");
  const [templateId, setTemplateId] = useState(templates[0]?.id ?? "code");
  const [selectedModelPks, setSelectedModelPks] = useState<string[]>([]);
  const [defaultModelPk, setDefaultModelPk] = useState("");
  const [fallbackModelPks, setFallbackModelPks] = useState<string[]>([]);
  const [localOnly, setLocalOnly] = useState(false);
  const [workspaceMode, setWorkspaceMode] = useState<"default" | "external">("default");
  const [workspacePath, setWorkspacePath] = useState("");
  const [providers, setProviders] = useState<ProviderApiModel[]>([]);
  const [models, setModels] = useState<ModelApiModel[]>([]);
  const [modelsLoading, setModelsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setModelsLoading(true);
    void (async () => {
      try {
        const [providerList, modelList] = await Promise.all([
          client.listProviders(),
          client.listModels(),
        ]);
        if (!cancelled) {
          setProviders(providerList.filter((provider) => provider.enabled));
          setModels(modelList.filter((model) => model.enabled));
        }
      } catch (caught) {
        if (!cancelled) {
          setError(caught instanceof Error ? caught.message : String(caught));
        }
      } finally {
        if (!cancelled) {
          setModelsLoading(false);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [client]);

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      setError("请输入 Agent 名称");
      return;
    }
    if (workspaceMode === "external" && !workspacePath.trim()) {
      setError("请选择或输入外部工作区目录");
      return;
    }
    onSubmit(
      trimmed,
      templateId,
      selectedModelPks,
      defaultModelPk || null,
      workspaceMode === "external" ? workspacePath.trim() : null,
      {
        fallbackModelPks: fallbackModelPks.filter((pk) => selectedModelPks.includes(pk)),
        localOnly,
      },
    );
  }

  return (
    <Modal title="创建 Agent" onClose={onCancel} wide>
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

        <AgentModelPicker
          providers={providers}
          models={models}
          selectedModelPks={selectedModelPks}
          defaultModelPk={defaultModelPk}
          loading={modelsLoading}
          onChange={(next) => {
            setSelectedModelPks(next.selectedModelPks);
            setDefaultModelPk(next.defaultModelPk);
            setFallbackModelPks((current) =>
              current.filter((pk) => next.selectedModelPks.includes(pk)),
            );
          }}
        />

        <FallbackModelOrder
          models={models}
          selectedModelPks={selectedModelPks}
          defaultModelPk={defaultModelPk}
          fallbackModelPks={fallbackModelPks}
          onChange={setFallbackModelPks}
        />

        <label className="checkbox-option">
          <input
            type="checkbox"
            checked={localOnly}
            onChange={(event) => setLocalOnly(event.target.checked)}
          />
          <span>仅允许本地模型（禁止把对话与工具结果发送到远程 Provider）</span>
        </label>

        <WorkspaceField
          client={client}
          mode={workspaceMode}
          path={workspacePath}
          onChange={(next) => {
            setWorkspaceMode(next.mode);
            setWorkspacePath(next.path);
          }}
        />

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
