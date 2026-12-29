import type { ModelApiModel, ProviderApiModel, RuntimeClient } from "@freestudio/core";
import { useEffect, useState, type FormEvent, type ReactElement } from "react";

import { ProviderLogo } from "./ProviderLogo";
import { StorageSettings } from "./StorageSettings";
import { TestResultModal, type TestResultData } from "./TestResultModal";
import {
  PROVIDER_CATEGORIES,
  PROVIDER_PRESETS,
  findPresetByBaseUrl,
  type ProviderCategory,
  type ProviderPreset,
} from "./providerPresets";
import { useAppStore } from "./store";

interface SettingsPageProps {
  client: RuntimeClient;
}

interface ProviderFormState {
  name: string;
  base_url: string;
  api_key: string;
  headers: string;
  extra_params: string;
  is_local: boolean;
  enabled: boolean;
}

type SamplingFieldKey =
  | "temperature"
  | "top_p"
  | "top_k"
  | "min_p"
  | "frequency_penalty"
  | "presence_penalty"
  | "repetition_penalty"
  | "seed";

interface ModelFormState {
  model_id: string;
  display_name: string;
  context_length: string;
  max_output: string;
  reasoning_efforts: string;
  default_reasoning_effort: string;
  temperature: string;
  top_p: string;
  top_k: string;
  min_p: string;
  frequency_penalty: string;
  presence_penalty: string;
  repetition_penalty: string;
  seed: string;
  stop: string;
  tool_calling: boolean;
  streaming: boolean;
  vision: boolean;
  reasoning: boolean;
}

const SAMPLING_FIELDS: Array<{
  key: SamplingFieldKey;
  label: string;
  step?: string;
  min?: number;
  max?: number;
  placeholder?: string;
}> = [
  { key: "temperature", label: "temperature", step: "0.1", min: 0, max: 2, placeholder: "0 ~ 2" },
  { key: "top_p", label: "top_p", step: "0.05", min: 0, max: 1, placeholder: "0 ~ 1" },
  { key: "top_k", label: "top_k", step: "1", min: 0, placeholder: "非负整数" },
  { key: "min_p", label: "min_p", step: "0.01", min: 0, max: 1, placeholder: "0 ~ 1" },
  {
    key: "frequency_penalty",
    label: "frequency_penalty",
    step: "0.1",
    min: -2,
    max: 2,
    placeholder: "-2 ~ 2",
  },
  {
    key: "presence_penalty",
    label: "presence_penalty",
    step: "0.1",
    min: -2,
    max: 2,
    placeholder: "-2 ~ 2",
  },
  {
    key: "repetition_penalty",
    label: "repetition_penalty",
    step: "0.05",
    min: 0,
    max: 2,
    placeholder: "默认 1",
  },
  { key: "seed", label: "seed", step: "1", min: 0, placeholder: "整数" },
];

const EMPTY_PROVIDER: ProviderFormState = {
  name: "",
  base_url: "",
  api_key: "",
  headers: "",
  extra_params: "",
  is_local: false,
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
  top_p: "",
  top_k: "",
  min_p: "",
  frequency_penalty: "",
  presence_penalty: "",
  repetition_penalty: "",
  seed: "",
  stop: "",
  tool_calling: true,
  streaming: true,
  vision: false,
  reasoning: true,
};

function parseJsonObject(
  raw: string,
  label: string,
  requireStringValues = false,
): Record<string, unknown> {
  const trimmed = raw.trim();
  if (!trimmed) {
    return {};
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    throw new Error(`${label} 必须是合法的 JSON 对象`);
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error(`${label} 必须是 JSON 对象`);
  }
  const record = parsed as Record<string, unknown>;
  if (requireStringValues && Object.values(record).some((value) => typeof value !== "string")) {
    throw new Error(`${label} 的值必须是字符串`);
  }
  return record;
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function formatTimestamp(value: string | null): string {
  if (!value) {
    return "";
  }
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function lastTestLabel(status: string | null, at: string | null): string {
  if (!status) {
    return "尚未测试";
  }
  const label = status === "ok" ? "上次模型测试成功" : "上次模型测试失败";
  const when = formatTimestamp(at);
  return when ? `${label}（${when}）` : label;
}

function numberSetting(settings: Record<string, unknown>, key: string): string {
  const value = settings[key];
  return typeof value === "number" ? String(value) : "";
}

function stopSetting(settings: Record<string, unknown>): string {
  const value = settings["stop"];
  if (Array.isArray(value)) {
    return value.map((item) => String(item)).join(", ");
  }
  return typeof value === "string" ? value : "";
}

function modelFormFromApi(model: ModelApiModel): ModelFormState {
  const settings = model.settings;
  return {
    model_id: model.model_id,
    display_name: model.display_name,
    context_length: String(model.context_length),
    max_output: model.max_output === null ? "" : String(model.max_output),
    reasoning_efforts: model.reasoning_efforts.join(", "),
    default_reasoning_effort: model.default_reasoning_effort ?? "",
    temperature: numberSetting(settings, "temperature"),
    top_p: numberSetting(settings, "top_p"),
    top_k: numberSetting(settings, "top_k"),
    min_p: numberSetting(settings, "min_p"),
    frequency_penalty: numberSetting(settings, "frequency_penalty"),
    presence_penalty: numberSetting(settings, "presence_penalty"),
    repetition_penalty: numberSetting(settings, "repetition_penalty"),
    seed: numberSetting(settings, "seed"),
    stop: stopSetting(settings),
    tool_calling: Boolean(model.capabilities["tool_calling"]),
    streaming: Boolean(model.capabilities["streaming"]),
    vision: Boolean(model.capabilities["vision"]),
    reasoning: Boolean(model.capabilities["reasoning"]),
  };
}

function parseOptionalNumber(raw: string): number | undefined {
  const text = raw.trim();
  if (!text) {
    return undefined;
  }
  const value = Number(text);
  return Number.isFinite(value) ? value : undefined;
}

function buildModelPayload(form: ModelFormState, existingSettings: Record<string, unknown> = {}) {
  const settings: Record<string, unknown> = { ...existingSettings };
  for (const field of SAMPLING_FIELDS) {
    const value = parseOptionalNumber(form[field.key]);
    if (value === undefined) {
      delete settings[field.key];
    } else {
      settings[field.key] = value;
    }
  }
  const stopItems = form.stop
    .split(/[\n,]/)
    .map((item) => item.trim())
    .filter(Boolean);
  if (stopItems.length > 0) {
    settings["stop"] = stopItems;
  } else {
    delete settings["stop"];
  }
  return {
    display_name: form.display_name.trim() || form.model_id.trim(),
    context_length: Number(form.context_length),
    max_output: form.max_output.trim() ? Number(form.max_output) : null,
    capabilities: {
      tool_calling: form.tool_calling,
      streaming: form.streaming,
      vision: form.vision,
      reasoning: form.reasoning,
    },
    reasoning_efforts: form.reasoning_efforts
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean),
    default_reasoning_effort: form.default_reasoning_effort || null,
    settings,
  };
}

function ModelFields({
  form,
  onChange,
  disableModelId = false,
}: {
  form: ModelFormState;
  onChange: (next: ModelFormState) => void;
  disableModelId?: boolean;
}): ReactElement {
  return (
    <>
      <div className="form-row">
        <label>
          模型 ID
          <input
            required
            disabled={disableModelId}
            value={form.model_id}
            onChange={(event) => onChange({ ...form, model_id: event.target.value })}
          />
        </label>
        <label>
          显示名称
          <input
            value={form.display_name}
            onChange={(event) => onChange({ ...form, display_name: event.target.value })}
          />
        </label>
      </div>
      <div className="form-row">
        <label>
          上下文长度
          <input
            required
            type="number"
            min={1}
            value={form.context_length}
            onChange={(event) => onChange({ ...form, context_length: event.target.value })}
          />
        </label>
        <label>
          最大输出
          <input
            type="number"
            min={1}
            value={form.max_output}
            onChange={(event) => onChange({ ...form, max_output: event.target.value })}
          />
        </label>
      </div>
      <p className="hint">
        上下文长度优先使用供应商返回的元数据；部分 OpenAI-compatible 接口不返回该信息，
        会根据已知模型规格和供应商推断（例如 MiniMax M3/M4、DeepSeek-Flash 为 1M），也可手动修改。
      </p>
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
              checked={form[key]}
              onChange={(event) => onChange({ ...form, [key]: event.target.checked })}
            />
            <span>{label}</span>
          </label>
        ))}
      </div>
      <div className="form-row">
        <label>
          思考强度列表（逗号分隔）
          <input
            value={form.reasoning_efforts}
            onChange={(event) => onChange({ ...form, reasoning_efforts: event.target.value })}
          />
        </label>
        <label>
          默认思考强度
          <input
            value={form.default_reasoning_effort}
            onChange={(event) =>
              onChange({ ...form, default_reasoning_effort: event.target.value })
            }
          />
        </label>
      </div>
      <details className="advanced-settings">
        <summary>高级配置（采样参数）</summary>
        <p className="hint">
          留空表示使用模型或供应商默认值；最大输出长度请在上方“最大输出”中配置。
        </p>
        <div className="advanced-grid">
          {SAMPLING_FIELDS.map((field) => (
            <label key={field.key}>
              {field.label}
              <input
                type="number"
                step={field.step}
                min={field.min}
                max={field.max}
                placeholder={field.placeholder}
                value={form[field.key]}
                onChange={(event) =>
                  onChange({ ...form, [field.key]: event.target.value })
                }
              />
            </label>
          ))}
          <label className="advanced-full">
            stop 停止词（逗号或换行分隔）
            <textarea
              rows={2}
              placeholder="例如：END, STOP"
              value={form.stop}
              onChange={(event) => onChange({ ...form, stop: event.target.value })}
            />
          </label>
        </div>
      </details>
    </>
  );
}

function ModelAccordion({
  client,
  model,
  selected,
  onSelectChange,
  onToggleEnabled,
  onChanged,
  onTestResult,
}: {
  client: RuntimeClient;
  model: ModelApiModel;
  selected: boolean;
  onSelectChange: (selected: boolean) => void;
  onToggleEnabled: (enabled: boolean) => Promise<void>;
  onChanged: () => Promise<void>;
  onTestResult: (result: TestResultData) => void;
}): ReactElement {
  const [form, setForm] = useState<ModelFormState>(() => modelFormFromApi(model));
  const [message, setMessage] = useState<string | null>(null);
  const [testing, setTesting] = useState(false);
  const [toggling, setToggling] = useState(false);

  useEffect(() => {
    setForm(modelFormFromApi(model));
    // Only reset the form when this model's persisted state changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [model.id, model.updated_at]);

  async function handleToggleEnabled(enabled: boolean): Promise<void> {
    setToggling(true);
    try {
      await onToggleEnabled(enabled);
    } finally {
      setToggling(false);
    }
  }

  async function handleSave(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    try {
      await client.updateModel(model.id, buildModelPayload(form, model.settings));
      setMessage("已保存");
      await onChanged();
    } catch (error) {
      setMessage(errorText(error));
    }
  }

  async function handleDelete(): Promise<void> {
    if (!window.confirm(`确认删除模型 ${model.display_name}？`)) {
      return;
    }
    try {
      await client.deleteModel(model.id);
      await onChanged();
    } catch (error) {
      setMessage(errorText(error));
    }
  }

  async function handleTest(): Promise<void> {
    setTesting(true);
    setMessage(null);
    try {
      const result = await client.testModel(model.id);
      onTestResult({
        modelName: model.display_name,
        ok: result.ok,
        latencyMs: result.latency_ms,
        statusCode: result.status_code,
        message: result.message,
      });
      await onChanged();
    } catch (error) {
      onTestResult({
        modelName: model.display_name,
        ok: false,
        latencyMs: 0,
        statusCode: null,
        message: errorText(error),
      });
    } finally {
      setTesting(false);
    }
  }

  const vision = Boolean(model.capabilities["vision"]);

  return (
    <details className={selected ? "model-accordion selected" : "model-accordion"}>
      <summary>
        <input
          type="checkbox"
          className="model-select-checkbox"
          checked={selected}
          aria-label={`选择模型 ${model.display_name}`}
          onClick={(event) => event.stopPropagation()}
          onChange={(event) => onSelectChange(event.target.checked)}
        />
        <strong>{model.display_name}</strong>
        <span className="model-id">{model.model_id}</span>
        <small>
          context {model.context_length.toLocaleString()}
          {vision ? " · 视觉" : ""}
        </small>
        <label className="model-toggle" onClick={(event) => event.stopPropagation()}>
          <input
            type="checkbox"
            role="switch"
            className="switch-input"
            checked={model.enabled}
            disabled={toggling}
            aria-label={`切换模型 ${model.display_name} 启用状态`}
            onChange={(event) => void handleToggleEnabled(event.target.checked)}
          />
          <span>{model.enabled ? "启用" : "禁用"}</span>
        </label>
      </summary>
      <form className="settings-form" onSubmit={(event) => void handleSave(event)}>
        <ModelFields form={form} onChange={setForm} disableModelId />
        {message ? <p className="settings-message">{message}</p> : null}
        <div className="modal-actions">
          <button
            type="button"
            className="secondary"
            disabled={testing}
            onClick={() => void handleTest()}
          >
            {testing ? "测试中..." : "测试连接"}
          </button>
          <button type="submit">保存模型</button>
          <button type="button" className="secondary danger" onClick={() => void handleDelete()}>
            删除模型
          </button>
        </div>
      </form>
    </details>
  );
}

function NewModelAccordion({
  client,
  providerId,
  onChanged,
}: {
  client: RuntimeClient;
  providerId: string;
  onChanged: () => Promise<void>;
}): ReactElement {
  const [form, setForm] = useState<ModelFormState>(EMPTY_MODEL);
  const [message, setMessage] = useState<string | null>(null);

  async function handleCreate(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    try {
      await client.createModel(providerId, {
        ...buildModelPayload(form),
        provider_id: providerId,
        model_id: form.model_id.trim(),
      });
      setForm(EMPTY_MODEL);
      setMessage("模型已添加");
      await onChanged();
    } catch (error) {
      setMessage(errorText(error));
    }
  }

  return (
    <details className="model-accordion new-model">
      <summary>手动添加模型</summary>
      <form className="settings-form" onSubmit={(event) => void handleCreate(event)}>
        <ModelFields form={form} onChange={setForm} />
        {message ? <p className="settings-message">{message}</p> : null}
        <div className="modal-actions">
          <button type="submit">添加模型</button>
        </div>
      </form>
    </details>
  );
}

function PresetPicker({
  selectedPresetId,
  onSelectPreset,
  onSelectCustom,
  onExitCustom,
}: {
  selectedPresetId: string | null;
  onSelectPreset: (preset: ProviderPreset) => void;
  onSelectCustom: () => void;
  onExitCustom: () => void;
}): ReactElement {
  const initialCategory: ProviderCategory =
    PROVIDER_PRESETS.find((preset) => preset.id === selectedPresetId)?.category ?? "domestic";
  const [category, setCategory] = useState<ProviderCategory>(initialCategory);
  const presets = PROVIDER_PRESETS.filter((preset) => preset.category === category);

  return (
    <div className="preset-picker">
      <div className="preset-tabs">
        {PROVIDER_CATEGORIES.map((item) => (
          <button
            key={item.id}
            type="button"
            className={
              selectedPresetId !== "custom" && category === item.id
                ? "preset-tab active"
                : "preset-tab"
            }
            onClick={() => {
              setCategory(item.id);
              if (selectedPresetId === "custom") {
                onExitCustom();
              }
            }}
          >
            {item.label}
          </button>
        ))}
        <button
          type="button"
          className={selectedPresetId === "custom" ? "preset-tab active" : "preset-tab"}
          onClick={onSelectCustom}
        >
          自定义
        </button>
      </div>
      {selectedPresetId === "custom" ? (
        <p className="hint">填写自定义供应商名称和 OpenAI-compatible Base URL。</p>
      ) : (
        <div className="preset-grid">
          {presets.map((preset) => (
            <button
              key={preset.id}
              type="button"
              className={selectedPresetId === preset.id ? "preset-card active" : "preset-card"}
              onClick={() => onSelectPreset(preset)}
            >
              <ProviderLogo preset={preset} size={28} />
              <span>{preset.name}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export function SettingsPage({ client }: SettingsPageProps): ReactElement {
  const providers = useAppStore((state) => state.providers);
  const models = useAppStore((state) => state.models);
  const selectedProviderId = useAppStore((state) => state.selectedProviderId);
  const loadProviders = useAppStore((state) => state.loadProviders);
  const selectProvider = useAppStore((state) => state.selectProvider);

  const selectedProvider = providers.find((provider) => provider.id === selectedProviderId) ?? null;
  const [providerForm, setProviderForm] = useState<ProviderFormState>(EMPTY_PROVIDER);
  const [selectedPresetId, setSelectedPresetId] = useState<string | null>(null);
  const [editingProviderId, setEditingProviderId] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<TestResultData | null>(null);
  const [selectedModelIds, setSelectedModelIds] = useState<string[]>([]);
  const [batchBusy, setBatchBusy] = useState(false);

  useEffect(() => {
    void loadProviders();
  }, [client, loadProviders]);

  useEffect(() => {
    setMessage(null);
  }, [selectedProviderId]);

  useEffect(() => {
    setSelectedModelIds([]);
  }, [selectedProviderId]);

  useEffect(() => {
    const validIds = new Set(models.map((model) => model.id));
    setSelectedModelIds((current) => {
      const next = current.filter((id) => validIds.has(id));
      return next.length === current.length ? current : next;
    });
  }, [models]);

  function resetProviderForm(): void {
    setEditingProviderId(null);
    setSelectedPresetId(null);
    setProviderForm(EMPTY_PROVIDER);
  }

  function applyPreset(preset: ProviderPreset): void {
    setSelectedPresetId(preset.id);
    setProviderForm({
      name: preset.name,
      base_url: preset.baseUrl,
      api_key: "",
      headers: "",
      extra_params: "",
      is_local: preset.isLocal,
      enabled: true,
    });
  }

  function applyCustomPreset(): void {
    setSelectedPresetId("custom");
    setProviderForm(EMPTY_PROVIDER);
  }

  function exitCustomPreset(): void {
    setSelectedPresetId(null);
    setProviderForm(EMPTY_PROVIDER);
  }

  function startEditProvider(provider: ProviderApiModel): void {
    setEditingProviderId(provider.id);
    setSelectedPresetId(findPresetByBaseUrl(provider.base_url)?.id ?? "custom");
    setProviderForm({
      name: provider.name,
      base_url: provider.base_url,
      api_key: "",
      headers:
        Object.keys(provider.headers ?? {}).length > 0
          ? JSON.stringify(provider.headers, null, 2)
          : "",
      extra_params:
        Object.keys(provider.extra_params ?? {}).length > 0
          ? JSON.stringify(provider.extra_params, null, 2)
          : "",
      is_local: provider.is_local,
      enabled: provider.enabled,
    });
  }

  async function saveProvider(discoverAfter: boolean): Promise<void> {
    setMessage(null);
    if (!providerForm.name.trim() || !providerForm.base_url.trim()) {
      setMessage("请填写供应商名称与 Base URL，或从上方预设中选择一个供应商");
      return;
    }
    try {
      const headers = parseJsonObject(providerForm.headers, "自定义请求头", true) as Record<
        string,
        string
      >;
      const extraParams = parseJsonObject(providerForm.extra_params, "额外请求参数");
      const payload = {
        name: providerForm.name.trim(),
        base_url: providerForm.base_url.trim(),
        headers,
        extra_params: extraParams,
        is_local: providerForm.is_local,
        enabled: providerForm.enabled,
        ...(providerForm.api_key.trim() ? { api_key: providerForm.api_key.trim() } : {}),
      };
      const provider = editingProviderId
        ? await client.updateProvider(editingProviderId, payload)
        : await client.createProvider(payload);
      resetProviderForm();
      await loadProviders(provider.id);
      if (discoverAfter) {
        try {
          const discovered = await client.discoverModels(provider.id);
          await loadProviders(provider.id);
          setMessage(`已自动获取 ${discovered.length} 个模型（同步更新上下文长度等模型信息）`);
        } catch (error) {
          setMessage(`供应商已保存，但获取模型失败：${errorText(error)}`);
        }
      } else {
        setMessage("供应商已保存");
      }
    } catch (error) {
      setMessage(errorText(error));
    }
  }

  async function handleProviderSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    await saveProvider(false);
  }

  async function handleDiscoverProvider(providerId: string): Promise<void> {
    setMessage(null);
    try {
      const discovered = await client.discoverModels(providerId);
      await loadProviders(providerId);
      setMessage(`已自动获取 ${discovered.length} 个模型（同步更新上下文长度等模型信息）`);
    } catch (error) {
      setMessage(`获取模型失败：${errorText(error)}`);
    }
  }

  async function handleProviderDelete(providerId: string): Promise<void> {
    if (!window.confirm("确认删除该供应商及其模型配置？")) {
      return;
    }
    try {
      await client.deleteProvider(providerId);
      if (editingProviderId === providerId) {
        resetProviderForm();
      }
      await loadProviders();
    } catch (error) {
      setMessage(errorText(error));
    }
  }

  async function handleModelsChanged(): Promise<void> {
    await loadProviders(selectedProviderId);
  }

  async function handleToggleModel(modelId: string, enabled: boolean): Promise<void> {
    try {
      await client.updateModel(modelId, { enabled });
      await loadProviders(selectedProviderId);
      setMessage(enabled ? "已启用模型" : "已禁用模型");
    } catch (error) {
      setMessage(errorText(error));
    }
  }

  function toggleModelSelection(modelId: string, selected: boolean): void {
    setSelectedModelIds((current) => {
      if (selected) {
        return current.includes(modelId) ? current : [...current, modelId];
      }
      return current.filter((id) => id !== modelId);
    });
  }

  function toggleSelectAll(selected: boolean): void {
    setSelectedModelIds(selected ? models.map((model) => model.id) : []);
  }

  async function handleBatchSetEnabled(enabled: boolean): Promise<void> {
    const ids = [...selectedModelIds];
    if (ids.length === 0) {
      return;
    }
    setBatchBusy(true);
    setMessage(null);
    try {
      await Promise.all(ids.map((id) => client.updateModel(id, { enabled })));
      await loadProviders(selectedProviderId);
      setMessage(enabled ? `已启用 ${ids.length} 个模型` : `已禁用 ${ids.length} 个模型`);
    } catch (error) {
      setMessage(errorText(error));
    } finally {
      setBatchBusy(false);
    }
  }

  async function handleBatchDelete(): Promise<void> {
    const ids = [...selectedModelIds];
    if (ids.length === 0) {
      return;
    }
    if (!window.confirm(`确认删除选中的 ${ids.length} 个模型？该操作不可恢复。`)) {
      return;
    }
    setBatchBusy(true);
    setMessage(null);
    try {
      await Promise.all(ids.map((id) => client.deleteModel(id)));
      setSelectedModelIds([]);
      await loadProviders(selectedProviderId);
      setMessage(`已删除 ${ids.length} 个模型`);
    } catch (error) {
      setMessage(errorText(error));
    } finally {
      setBatchBusy(false);
    }
  }

  const selectedModelSet = new Set(selectedModelIds);
  const allModelsSelected = models.length > 0 && models.every((model) => selectedModelSet.has(model.id));
  const hasSelectedModels = selectedModelIds.length > 0;
  const showProviderForm = !selectedProvider || editingProviderId === selectedProvider.id;

  return (
    <div className="settings-page">
      <StorageSettings client={client} />
      <h2>模型管理</h2>
      {message ? <p className="settings-message">{message}</p> : null}

      {selectedProvider && !editingProviderId ? (
        <section className="settings-panel provider-detail">
          <div className="provider-header">
            <div className="provider-title">
              <ProviderLogo
                name={selectedProvider.name}
                baseUrl={selectedProvider.base_url}
                size={40}
              />
              <div>
                <h3>{selectedProvider.name}</h3>
                <small>
                  {selectedProvider.base_url} · {selectedProvider.is_local ? "本地" : "远程"} ·
                  密钥：{selectedProvider.has_credential ? "已安全保存" : "未配置"}
                </small>
                <small>
                  {lastTestLabel(selectedProvider.last_test_status, selectedProvider.last_test_at)}
                </small>
              </div>
            </div>
            <div className="settings-card-actions">
              <button
                type="button"
                onClick={() => void handleDiscoverProvider(selectedProvider.id)}
              >
                自动获取模型列表和模型信息
              </button>
              <button
                type="button"
                className="secondary"
                onClick={() => startEditProvider(selectedProvider)}
              >
                编辑供应商
              </button>
              <button
                type="button"
                className="secondary danger"
                onClick={() => void handleProviderDelete(selectedProvider.id)}
              >
                删除供应商
              </button>
            </div>
          </div>

          <div className="model-toolbar">
            <label className="checkbox-option">
              <input
                type="checkbox"
                checked={allModelsSelected}
                disabled={models.length === 0}
                onChange={(event) => toggleSelectAll(event.target.checked)}
              />
              <span>全选（{models.length}）</span>
            </label>
            <span className="hint">已选择 {selectedModelIds.length} 个模型</span>
            <div className="settings-card-actions">
              <button
                type="button"
                className="secondary"
                disabled={!hasSelectedModels || batchBusy}
                onClick={() => void handleBatchSetEnabled(true)}
              >
                批量启用
              </button>
              <button
                type="button"
                className="secondary"
                disabled={!hasSelectedModels || batchBusy}
                onClick={() => void handleBatchSetEnabled(false)}
              >
                批量禁用
              </button>
              <button
                type="button"
                className="secondary danger"
                disabled={!hasSelectedModels || batchBusy}
                onClick={() => void handleBatchDelete()}
              >
                批量删除
              </button>
            </div>
          </div>

          <div className="model-list">
            {models.map((model) => (
              <ModelAccordion
                key={model.id}
                client={client}
                model={model}
                selected={selectedModelSet.has(model.id)}
                onSelectChange={(selected) => toggleModelSelection(model.id, selected)}
                onToggleEnabled={(enabled) => handleToggleModel(model.id, enabled)}
                onChanged={handleModelsChanged}
                onTestResult={setTestResult}
              />
            ))}
            <NewModelAccordion
              client={client}
              providerId={selectedProvider.id}
              onChanged={handleModelsChanged}
            />
          </div>
        </section>
      ) : null}

      {showProviderForm ? (
        <section className="settings-panel">
          <h3>
            {providers.length === 0
              ? "先添加供应商"
              : editingProviderId
                ? "编辑供应商"
                : "添加供应商"}
          </h3>
          <p className="hint">
            选择常用供应商自动填入 Base URL，或选择“自定义”手动填写 OpenAI-compatible 地址。
          </p>
          {!editingProviderId ? (
            <PresetPicker
              selectedPresetId={selectedPresetId}
              onSelectPreset={applyPreset}
              onSelectCustom={applyCustomPreset}
              onExitCustom={exitCustomPreset}
            />
          ) : null}
          <form className="settings-form" onSubmit={(event) => void handleProviderSubmit(event)}>
            <div className="provider-form-title">
              {selectedPresetId && selectedPresetId !== "custom" ? (
                <ProviderLogo
                  name={providerForm.name}
                  baseUrl={providerForm.base_url}
                  size={28}
                />
              ) : null}
              <span>{providerForm.name || "自定义供应商"}</span>
            </div>
            <label>
              名称
              <input
                required
                placeholder="例如：DeepSeek"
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
                placeholder="https://api.example.com/v1"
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
            <details className="advanced-settings">
              <summary>高级配置（自定义请求头与额外请求参数）</summary>
              <p className="hint">
                请求头填写 JSON 对象，值必须为字符串（例如 {"{\"X-Organization\": \"org-id\"}"}）；
                额外请求参数会合并到每次请求体中（例如{" "}
                {"{\"chat_template_kwargs\": {\"thinking\": true}}"}）。
              </p>
              <label>
                自定义请求头（JSON）
                <textarea
                  rows={3}
                  placeholder={'{\n  "X-Custom-Header": "value"\n}'}
                  value={providerForm.headers}
                  onChange={(event) =>
                    setProviderForm((current) => ({ ...current, headers: event.target.value }))
                  }
                />
              </label>
              <label>
                额外请求参数（JSON）
                <textarea
                  rows={3}
                  placeholder={'{\n  "chat_template_kwargs": {"thinking": true}\n}'}
                  value={providerForm.extra_params}
                  onChange={(event) =>
                    setProviderForm((current) => ({
                      ...current,
                      extra_params: event.target.value,
                    }))
                  }
                />
              </label>
            </details>
            <div className="modal-actions">
              <button type="submit">{editingProviderId ? "保存供应商" : "添加供应商"}</button>
              {!editingProviderId ? (
                <button
                  type="button"
                  className="secondary"
                  onClick={() => void saveProvider(true)}
                >
                  自动获取模型列表和模型信息
                </button>
              ) : null}
              {editingProviderId || providers.length > 0 ? (
                <button
                  type="button"
                  className="secondary"
                  onClick={() => {
                    resetProviderForm();
                    if (!selectedProvider) {
                      void selectProvider(providers[0]?.id ?? null);
                    }
                  }}
                >
                  取消
                </button>
              ) : null}
            </div>
          </form>
        </section>
      ) : null}

      {testResult ? (
        <TestResultModal result={testResult} onClose={() => setTestResult(null)} />
      ) : null}
    </div>
  );
}
