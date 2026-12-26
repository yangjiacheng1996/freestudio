import type {
  ModelApiModel,
  ProviderApiModel,
  RuntimeClient,
  TemplateApiModel,
} from "@freestudio/core";
import { useEffect, useRef, useState, type FormEvent, type ReactElement } from "react";

import { Modal } from "./Modal";
import { ProviderLogo } from "./ProviderLogo";

interface CreateAgentModalProps {
  client: RuntimeClient;
  templates: TemplateApiModel[];
  onCancel: () => void;
  onSubmit: (
    name: string,
    templateId: string,
    modelPks: string[],
    defaultModelPk: string | null,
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
  const [modelFilter, setModelFilter] = useState("");
  const [dropdownOpen, setDropdownOpen] = useState(false);
  const [providers, setProviders] = useState<ProviderApiModel[]>([]);
  const [models, setModels] = useState<ModelApiModel[]>([]);
  const [modelsLoading, setModelsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const dropdownRef = useRef<HTMLDivElement>(null);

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

  useEffect(() => {
    function handlePointerDown(event: MouseEvent): void {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target as Node)) {
        setDropdownOpen(false);
      }
    }
    document.addEventListener("mousedown", handlePointerDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
    };
  }, []);

  const enabledProviderIds = new Set(providers.map((provider) => provider.id));
  const selectableModels = models.filter((model) => enabledProviderIds.has(model.provider_id));
  const filter = modelFilter.trim().toLowerCase();
  const visibleModels = selectableModels.filter((model) => {
    if (!filter) {
      return true;
    }
    const provider = providers.find((item) => item.id === model.provider_id);
    return (
      model.display_name.toLowerCase().includes(filter) ||
      model.model_id.toLowerCase().includes(filter) ||
      (provider?.name ?? "").toLowerCase().includes(filter)
    );
  });

  const modelById = new Map(selectableModels.map((model) => [model.id, model]));
  const selectedModels = selectedModelPks
    .map((modelPk) => modelById.get(modelPk))
    .filter((model): model is ModelApiModel => Boolean(model));
  const firstSelectedModel = selectedModels[0];

  function toggleModel(modelPk: string, checked: boolean): void {
    const next = checked
      ? selectedModelPks.includes(modelPk)
        ? selectedModelPks
        : [...selectedModelPks, modelPk]
      : selectedModelPks.filter((id) => id !== modelPk);
    setSelectedModelPks(next);
    if (defaultModelPk && !next.includes(defaultModelPk)) {
      setDefaultModelPk("");
    }
  }

  function selectAllVisible(): void {
    const next = [...selectedModelPks];
    for (const model of visibleModels) {
      if (!next.includes(model.id)) {
        next.push(model.id);
      }
    }
    setSelectedModelPks(next);
  }

  function clearSelection(): void {
    setSelectedModelPks([]);
    setDefaultModelPk("");
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      setError("请输入 Agent 名称");
      return;
    }
    onSubmit(trimmed, templateId, selectedModelPks, defaultModelPk || null);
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

        <div className="modal-field">
          <span className="modal-field-label">模型（可多选）</span>
          <div className="model-multiselect" ref={dropdownRef}>
            <button
              type="button"
              className={
                dropdownOpen ? "model-multiselect-trigger open" : "model-multiselect-trigger"
              }
              aria-expanded={dropdownOpen}
              aria-haspopup="listbox"
              onClick={() => setDropdownOpen((current) => !current)}
            >
              {selectedModels.length === 0 ? (
                <span className="model-multiselect-placeholder">
                  {modelsLoading ? "正在加载已启用模型..." : "请选择模型（可多选）"}
                </span>
              ) : (
                <span className="model-multiselect-chips">
                  {selectedModels.map((model) => (
                    <span className="model-chip" key={model.id} title={model.model_id}>
                      {model.display_name}
                    </span>
                  ))}
                </span>
              )}
              <span className="model-multiselect-arrow" aria-hidden="true">
                ▾
              </span>
            </button>

            {dropdownOpen ? (
              <div className="model-multiselect-panel" role="listbox" aria-multiselectable="true">
                <input
                  className="model-multiselect-search"
                  value={modelFilter}
                  onChange={(event) => setModelFilter(event.target.value)}
                  placeholder="搜索模型或供应商..."
                />
                <div className="model-multiselect-actions">
                  <span className="hint">已选择 {selectedModelPks.length} 个</span>
                  <button
                    type="button"
                    className="secondary icon-button"
                    disabled={visibleModels.length === 0}
                    onClick={selectAllVisible}
                  >
                    全选当前
                  </button>
                  <button
                    type="button"
                    className="secondary icon-button"
                    disabled={selectedModelPks.length === 0}
                    onClick={clearSelection}
                  >
                    清空
                  </button>
                </div>
                <div className="model-multiselect-list">
                  {modelsLoading ? (
                    <p className="hint">正在加载已启用模型...</p>
                  ) : visibleModels.length === 0 ? (
                    <p className="hint">
                      {selectableModels.length === 0
                        ? "暂无已启用模型，请先在模型管理中启用模型"
                        : "没有匹配的模型"}
                    </p>
                  ) : (
                    providers.map((provider) => {
                      const providerModels = visibleModels.filter(
                        (model) => model.provider_id === provider.id,
                      );
                      if (providerModels.length === 0) {
                        return null;
                      }
                      return (
                        <div className="model-group" key={provider.id}>
                          <div className="model-group-title">
                            <ProviderLogo
                              name={provider.name}
                              baseUrl={provider.base_url}
                              size={16}
                            />
                            <span>{provider.name}</span>
                          </div>
                          {providerModels.map((model) => (
                            <label className="model-option" key={model.id}>
                              <input
                                type="checkbox"
                                checked={selectedModelPks.includes(model.id)}
                                onChange={(event) => toggleModel(model.id, event.target.checked)}
                              />
                              <span>{model.display_name}</span>
                              <small>{model.model_id}</small>
                            </label>
                          ))}
                        </div>
                      );
                    })
                  )}
                </div>
              </div>
            ) : null}
          </div>
        </div>

        <label>
          默认模型
          <select
            value={defaultModelPk}
            disabled={selectedModelPks.length === 0}
            onChange={(event) => setDefaultModelPk(event.target.value)}
          >
            <option value="">
              {selectedModelPks.length === 0
                ? "请先选择模型"
                : `自动（使用第一个已选模型：${firstSelectedModel?.display_name ?? ""}）`}
            </option>
            {selectedModels.map((model) => (
              <option key={model.id} value={model.id}>
                {model.display_name}（{model.model_id}）
              </option>
            ))}
          </select>
        </label>
        {selectedModelPks.length > 0 && !defaultModelPk ? (
          <p className="hint">
            未显式指定默认模型时，将自动采用第一个已选模型；默认模型被关闭或删除后将恢复为未指定状态。
          </p>
        ) : null}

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
