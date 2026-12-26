import type { ModelApiModel, ProviderApiModel, RuntimeClient } from "@freestudio/core";
import { useEffect, useState, type FormEvent, type ReactElement } from "react";

interface SettingsPageProps {
  client: RuntimeClient;
}

interface ProviderFormState {
  name: string;
  base_url: string;
  api_key: string;
  is_local: boolean;
  enabled: boolean;
}

interface ModelFormState {
  model_id: string;
  display_name: string;
  context_length: string;
  max_output: string;
  reasoning_efforts: string;
  default_reasoning_effort: string;
  temperature: string;
  top_k: string;
  tool_calling: boolean;
  streaming: boolean;
  vision: boolean;
  reasoning: boolean;
  enabled: boolean;
}

const EMPTY_PROVIDER: ProviderFormState = {
  name: "",
  base_url: "http://127.0.0.1:11434/v1",
  api_key: "",
  is_local: true,
  enabled: true,
};

const EMPTY_MODEL: ModelFormState = {
  model_id: "",
  display_name: "",
  context_length: "32768",
  max_output: "",
  reasoning_efforts: "low, medium, high",
  default_reasoning_effort: "medium",
  temperature: "",
  top_k: "",
  tool_calling: true,
  streaming: true,
  vision: false,
  reasoning: true,
  enabled: true,
};

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export function SettingsPage({ client }: SettingsPageProps): ReactElement {
  const [providers, setProviders] = useState<ProviderApiModel[]>([]);
  const [selectedProviderId, setSelectedProviderId] = useState<string | null>(null);
  const [models, setModels] = useState<ModelApiModel[]>([]);
  const [providerForm, setProviderForm] = useState<ProviderFormState>(EMPTY_PROVIDER);
  const [editingProviderId, setEditingProviderId] = useState<string | null>(null);
  const [modelForm, setModelForm] = useState<ModelFormState>(EMPTY_MODEL);
  const [editingModelId, setEditingModelId] = useState<string | null>(null);
  const [testResults, setTestResults] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<string | null>(null);

  async function refreshProviders(selectId?: string): Promise<void> {
    const list = await client.listProviders();
    setProviders(list);
    const nextId = selectId ?? selectedProviderId ?? list[0]?.id ?? null;
    setSelectedProviderId(nextId);
    if (nextId) {
      setModels(await client.listModels(nextId));
    } else {
      setModels([]);
    }
  }

  useEffect(() => {
    void refreshProviders().catch((error) => setMessage(errorText(error)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [client]);

  async function handleProviderSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setMessage(null);
    try {
      const payload = {
        name: providerForm.name.trim(),
        base_url: providerForm.base_url.trim(),
        is_local: providerForm.is_local,
        enabled: providerForm.enabled,
        ...(providerForm.api_key.trim() ? { api_key: providerForm.api_key.trim() } : {}),
      };
      let provider: ProviderApiModel;
      if (editingProviderId) {
        provider = await client.updateProvider(editingProviderId, payload);
      } else {
        provider = await client.createProvider(payload);
      }
      setProviderForm(EMPTY_PROVIDER);
      setEditingProviderId(null);
      await refreshProviders(provider.id);
      setMessage("Provider 已保存");
    } catch (error) {
      setMessage(errorText(error));
    }
  }

  async function handleProviderTest(providerId: string): Promise<void> {
    try {
      const result = await client.testProvider(providerId);
      setTestResults((current) => ({
        ...current,
        [providerId]: `${result.ok ? "成功" : "失败"}（${result.latency_ms}ms）：${result.message}`,
      }));
      await refreshProviders(selectedProviderId ?? providerId);
    } catch (error) {
      setTestResults((current) => ({ ...current, [providerId]: errorText(error) }));
    }
  }

  async function handleProviderDelete(providerId: string): Promise<void> {
    if (!window.confirm("确认删除该 Provider 及其模型配置？")) {
      return;
    }
    try {
      await client.deleteProvider(providerId);
      if (editingProviderId === providerId) {
        setEditingProviderId(null);
        setProviderForm(EMPTY_PROVIDER);
      }
      await refreshProviders();
    } catch (error) {
      setMessage(errorText(error));
    }
  }

  function startEditProvider(provider: ProviderApiModel): void {
    setEditingProviderId(provider.id);
    setProviderForm({
      name: provider.name,
      base_url: provider.base_url,
      api_key: "",
      is_local: provider.is_local,
      enabled: provider.enabled,
    });
  }

  async function handleModelSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (!selectedProviderId) {
      return;
    }
    setMessage(null);
    try {
      const settings: Record<string, unknown> = {};
      if (modelForm.temperature.trim()) {
        settings["temperature"] = Number(modelForm.temperature);
      }
      if (modelForm.top_k.trim()) {
        settings["top_k"] = Number(modelForm.top_k);
      }
      const capabilities = {
        tool_calling: modelForm.tool_calling,
        streaming: modelForm.streaming,
        vision: modelForm.vision,
        reasoning: modelForm.reasoning,
      };
      const reasoningEfforts = modelForm.reasoning_efforts
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean);
      const common = {
        display_name: modelForm.display_name.trim() || modelForm.model_id.trim(),
        context_length: Number(modelForm.context_length),
        max_output: modelForm.max_output.trim() ? Number(modelForm.max_output) : null,
        capabilities,
        reasoning_efforts: reasoningEfforts,
        default_reasoning_effort: modelForm.default_reasoning_effort || null,
        settings,
        enabled: modelForm.enabled,
      };
      if (editingModelId) {
        await client.updateModel(editingModelId, common);
      } else {
        await client.createModel(selectedProviderId, {
          ...common,
          provider_id: selectedProviderId,
          model_id: modelForm.model_id.trim(),
        });
      }
      setModelForm(EMPTY_MODEL);
      setEditingModelId(null);
      setModels(await client.listModels(selectedProviderId));
      setMessage("模型已保存");
    } catch (error) {
      setMessage(errorText(error));
    }
  }

  function startEditModel(model: ModelApiModel): void {
    const settings = model.settings;
    setEditingModelId(model.id);
    setModelForm({
      model_id: model.model_id,
      display_name: model.display_name,
      context_length: String(model.context_length),
      max_output: model.max_output === null ? "" : String(model.max_output),
      reasoning_efforts: model.reasoning_efforts.join(", "),
      default_reasoning_effort: model.default_reasoning_effort ?? "",
      temperature:
        typeof settings["temperature"] === "number" ? String(settings["temperature"]) : "",
      top_k: typeof settings["top_k"] === "number" ? String(settings["top_k"]) : "",
      tool_calling: Boolean(model.capabilities["tool_calling"]),
      streaming: Boolean(model.capabilities["streaming"]),
      vision: Boolean(model.capabilities["vision"]),
      reasoning: Boolean(model.capabilities["reasoning"]),
      enabled: model.enabled,
    });
  }

  async function handleModelDelete(modelPk: string): Promise<void> {
    if (!window.confirm("确认删除该模型配置？")) {
      return;
    }
    try {
      await client.deleteModel(modelPk);
      if (selectedProviderId) {
        setModels(await client.listModels(selectedProviderId));
      }
    } catch (error) {
      setMessage(errorText(error));
    }
  }

  async function selectProvider(providerId: string): Promise<void> {
    setSelectedProviderId(providerId);
    setEditingModelId(null);
    setModelForm(EMPTY_MODEL);
    try {
      setModels(await client.listModels(providerId));
    } catch (error) {
      setMessage(errorText(error));
    }
  }

  return (
    <div className="settings-page">
      <h2>Provider 与模型</h2>
      {message ? <p className="settings-message">{message}</p> : null}
      <div className="settings-columns">
        <section className="settings-panel">
          <h3>Provider</h3>
          <div className="provider-list">
            {providers.map((provider) => (
              <div
                key={provider.id}
                className={
                  provider.id === selectedProviderId ? "settings-card active" : "settings-card"
                }
              >
                <button
                  type="button"
                  className="provider-select"
                  onClick={() => void selectProvider(provider.id)}
                >
                  <strong>{provider.name}</strong>
                  <small>
                    {provider.base_url} · {provider.is_local ? "本地" : "远程"}
                  </small>
                </button>
                <div className="settings-card-actions">
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => void handleProviderTest(provider.id)}
                  >
                    测试连接
                  </button>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => startEditProvider(provider)}
                  >
                    编辑
                  </button>
                  <button
                    type="button"
                    className="secondary danger"
                    onClick={() => void handleProviderDelete(provider.id)}
                  >
                    删除
                  </button>
                </div>
                <small>
                  密钥：{provider.has_credential ? "已安全保存" : "未配置"} · 最近测试：
                  {provider.last_test_status ?? "未测试"}
                </small>
                {testResults[provider.id] ? <small>{testResults[provider.id]}</small> : null}
              </div>
            ))}
            {providers.length === 0 ? <p className="hint">尚未配置 Provider。</p> : null}
          </div>

          <form className="settings-form" onSubmit={(event) => void handleProviderSubmit(event)}>
            <h4>{editingProviderId ? "编辑 Provider" : "新增 Provider"}</h4>
            <label>
              名称
              <input
                required
                value={providerForm.name}
                onChange={(event) =>
                  setProviderForm((current) => ({ ...current, name: event.target.value }))
                }
              />
            </label>
            <label>
              Base URL
              <input
                required
                value={providerForm.base_url}
                onChange={(event) =>
                  setProviderForm((current) => ({ ...current, base_url: event.target.value }))
                }
              />
            </label>
            <label>
              API Key
              <input
                type="password"
                autoComplete="off"
                placeholder={editingProviderId ? "已保存的密钥不会回显，留空保持不变" : "可选"}
                value={providerForm.api_key}
                onChange={(event) =>
                  setProviderForm((current) => ({ ...current, api_key: event.target.value }))
                }
              />
            </label>
            <div className="inline-options">
              <label className="checkbox-option">
                <input
                  type="checkbox"
                  checked={providerForm.is_local}
                  onChange={(event) =>
                    setProviderForm((current) => ({
                      ...current,
                      is_local: event.target.checked,
                    }))
                  }
                />
                <span>本地模型服务</span>
              </label>
              <label className="checkbox-option">
                <input
                  type="checkbox"
                  checked={providerForm.enabled}
                  onChange={(event) =>
                    setProviderForm((current) => ({
                      ...current,
                      enabled: event.target.checked,
                    }))
                  }
                />
                <span>启用</span>
              </label>
            </div>
            <div className="modal-actions">
              <button type="submit">{editingProviderId ? "保存 Provider" : "添加 Provider"}</button>
              {editingProviderId ? (
                <button
                  type="button"
                  className="secondary"
                  onClick={() => {
                    setEditingProviderId(null);
                    setProviderForm(EMPTY_PROVIDER);
                  }}
                >
                  取消编辑
                </button>
              ) : null}
            </div>
          </form>
        </section>

        <section className="settings-panel">
          <h3>模型{selectedProviderId ? "" : "（请先选择 Provider）"}</h3>
          <div className="model-list">
            {models.map((model) => (
              <div key={model.id} className="settings-card">
                <div>
                  <strong>{model.display_name}</strong>
                  <small>
                    {model.model_id} · context {model.context_length}
                  </small>
                </div>
                <div className="settings-card-actions">
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => startEditModel(model)}
                  >
                    编辑
                  </button>
                  <button
                    type="button"
                    className="secondary danger"
                    onClick={() => void handleModelDelete(model.id)}
                  >
                    删除
                  </button>
                </div>
              </div>
            ))}
            {models.length === 0 ? <p className="hint">该 Provider 下暂无模型。</p> : null}
          </div>

          <form className="settings-form" onSubmit={(event) => void handleModelSubmit(event)}>
            <h4>{editingModelId ? "编辑模型" : "新增模型"}</h4>
            <label>
              模型 ID
              <input
                required
                disabled={Boolean(editingModelId)}
                value={modelForm.model_id}
                onChange={(event) =>
                  setModelForm((current) => ({ ...current, model_id: event.target.value }))
                }
              />
            </label>
            <label>
              显示名称
              <input
                value={modelForm.display_name}
                onChange={(event) =>
                  setModelForm((current) => ({ ...current, display_name: event.target.value }))
                }
              />
            </label>
            <div className="form-row">
              <label>
                上下文长度
                <input
                  required
                  type="number"
                  min={1}
                  value={modelForm.context_length}
                  onChange={(event) =>
                    setModelForm((current) => ({
                      ...current,
                      context_length: event.target.value,
                    }))
                  }
                />
              </label>
              <label>
                最大输出
                <input
                  type="number"
                  min={1}
                  value={modelForm.max_output}
                  onChange={(event) =>
                    setModelForm((current) => ({ ...current, max_output: event.target.value }))
                  }
                />
              </label>
            </div>
            <div className="inline-options">
              {(
                [
                  ["tool_calling", "工具调用"],
                  ["streaming", "流式"],
                  ["vision", "视觉"],
                  ["reasoning", "推理"],
                ] as const
              ).map(([key, label]) => (
                <label className="checkbox-option" key={key}>
                  <input
                    type="checkbox"
                    checked={modelForm[key]}
                    onChange={(event) =>
                      setModelForm((current) => ({ ...current, [key]: event.target.checked }))
                    }
                  />
                  <span>{label}</span>
                </label>
              ))}
              <label className="checkbox-option">
                <input
                  type="checkbox"
                  checked={modelForm.enabled}
                  onChange={(event) =>
                    setModelForm((current) => ({ ...current, enabled: event.target.checked }))
                  }
                />
                <span>启用</span>
              </label>
            </div>
            <div className="form-row">
              <label>
                思考强度列表
                <input
                  value={modelForm.reasoning_efforts}
                  onChange={(event) =>
                    setModelForm((current) => ({
                      ...current,
                      reasoning_efforts: event.target.value,
                    }))
                  }
                />
              </label>
              <label>
                默认思考强度
                <input
                  value={modelForm.default_reasoning_effort}
                  onChange={(event) =>
                    setModelForm((current) => ({
                      ...current,
                      default_reasoning_effort: event.target.value,
                    }))
                  }
                />
              </label>
            </div>
            <details className="advanced-settings">
              <summary>高级配置（采样参数）</summary>
              <div className="form-row">
                <label>
                  temperature
                  <input
                    type="number"
                    step="0.1"
                    min={0}
                    value={modelForm.temperature}
                    onChange={(event) =>
                      setModelForm((current) => ({
                        ...current,
                        temperature: event.target.value,
                      }))
                    }
                  />
                </label>
                <label>
                  top_k
                  <input
                    type="number"
                    min={0}
                    value={modelForm.top_k}
                    onChange={(event) =>
                      setModelForm((current) => ({ ...current, top_k: event.target.value }))
                    }
                  />
                </label>
              </div>
            </details>
            <div className="modal-actions">
              <button type="submit" disabled={!selectedProviderId}>
                {editingModelId ? "保存模型" : "添加模型"}
              </button>
              {editingModelId ? (
                <button
                  type="button"
                  className="secondary"
                  onClick={() => {
                    setEditingModelId(null);
                    setModelForm(EMPTY_MODEL);
                  }}
                >
                  取消编辑
                </button>
              ) : null}
            </div>
          </form>
        </section>
      </div>
    </div>
  );
}
