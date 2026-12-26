import type {
  AgentApiModel,
  AgentDetailApiModel,
  ModelApiModel,
  ProviderApiModel,
  RuntimeClient,
} from "@freestudio/core";
import { useEffect, useState, type FormEvent, type ReactElement } from "react";

import { AgentModelPicker } from "./AgentModelPicker";
import { Modal } from "./Modal";

interface EditAgentModalProps {
  client: RuntimeClient;
  agent: AgentApiModel;
  onCancel: () => void;
  onSaved: (detail: AgentDetailApiModel) => Promise<void> | void;
}

export function EditAgentModal({
  client,
  agent,
  onCancel,
  onSaved,
}: EditAgentModalProps): ReactElement {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [name, setName] = useState(agent.name);
  const [templateLabel, setTemplateLabel] = useState("");
  const [selectedModelPks, setSelectedModelPks] = useState<string[]>([]);
  const [defaultModelPk, setDefaultModelPk] = useState("");
  const [systemPrompt, setSystemPrompt] = useState("");
  const [templateSystemPrompt, setTemplateSystemPrompt] = useState("");
  const [providers, setProviders] = useState<ProviderApiModel[]>([]);
  const [models, setModels] = useState<ModelApiModel[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    void (async () => {
      try {
        const [detail, providerList, modelList] = await Promise.all([
          client.getAgentDetail(agent.id),
          client.listProviders(),
          client.listModels(),
        ]);
        if (cancelled) {
          return;
        }
        const enabledProviders = providerList.filter((provider) => provider.enabled);
        const enabledProviderIds = new Set(enabledProviders.map((provider) => provider.id));
        const enabledModels = modelList.filter(
          (model) => model.enabled && enabledProviderIds.has(model.provider_id),
        );
        const enabledModelIds = new Set(enabledModels.map((model) => model.id));
        const validSelected = detail.model_pks.filter((pk) => enabledModelIds.has(pk));
        setName(detail.name);
        setTemplateLabel(
          detail.template_id
            ? `${detail.template_id}${detail.template_version ? ` · v${detail.template_version}` : ""}`
            : "自定义",
        );
        setSelectedModelPks(validSelected);
        setDefaultModelPk(
          detail.default_model_pk && validSelected.includes(detail.default_model_pk)
            ? detail.default_model_pk
            : "",
        );
        setSystemPrompt(detail.system_prompt);
        setTemplateSystemPrompt(detail.template_system_prompt);
        setProviders(enabledProviders);
        setModels(enabledModels);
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
  }, [agent.id, client]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      setError("请输入 Agent 名称");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const detail = await client.updateAgent(agent.id, {
        name: trimmed,
        model_pks: selectedModelPks,
        default_model_pk: defaultModelPk || null,
        system_prompt: systemPrompt,
      });
      await onSaved(detail);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal title="编辑 Agent" onClose={onCancel}>
      {loading ? (
        <p className="hint">正在加载 Agent 配置...</p>
      ) : (
        <form className="modal-form" onSubmit={(event) => void handleSubmit(event)}>
          <label>
            Agent 名称
            <input
              autoFocus
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="例如：我的编码助手"
            />
          </label>
          <div className="agent-source-info">
            <span>来源模板：</span>
            <strong>{templateLabel || "自定义"}</strong>
            <small>模板只读，Agent 可覆盖模型与系统提示词配置</small>
          </div>

          <AgentModelPicker
            providers={providers}
            models={models}
            selectedModelPks={selectedModelPks}
            defaultModelPk={defaultModelPk}
            onChange={(next) => {
              setSelectedModelPks(next.selectedModelPks);
              setDefaultModelPk(next.defaultModelPk);
            }}
          />

          <div className="modal-field">
            <div className="prompt-field-header">
              <span className="modal-field-label">系统提示词</span>
              <button
                type="button"
                className="secondary icon-button"
                disabled={!templateSystemPrompt || systemPrompt === templateSystemPrompt}
                onClick={() => setSystemPrompt(templateSystemPrompt)}
              >
                恢复模板默认
              </button>
            </div>
            <textarea
              rows={9}
              value={systemPrompt}
              onChange={(event) => setSystemPrompt(event.target.value)}
              placeholder="输入该 Agent 的系统提示词..."
            />
          </div>

          {error ? <p className="error">{error}</p> : null}
          <div className="modal-actions">
            <button type="submit" disabled={saving}>
              {saving ? "保存中..." : "保存"}
            </button>
            <button type="button" className="secondary" onClick={onCancel}>
              取消
            </button>
          </div>
        </form>
      )}
    </Modal>
  );
}
