import type { ModelApiModel } from "@freestudio/core";
import type { ReactElement } from "react";

interface FallbackModelOrderProps {
  models: ModelApiModel[];
  selectedModelPks: string[];
  defaultModelPk: string;
  fallbackModelPks: string[];
  onChange: (next: string[]) => void;
}

export function FallbackModelOrder({
  models,
  selectedModelPks,
  defaultModelPk,
  fallbackModelPks,
  onChange,
}: FallbackModelOrderProps): ReactElement {
  const modelById = new Map(models.map((model) => [model.id, model]));
  const selectedModels = selectedModelPks
    .map((modelPk) => modelById.get(modelPk))
    .filter((model): model is ModelApiModel => Boolean(model));

  function toggle(modelPk: string, checked: boolean): void {
    if (checked) {
      onChange(fallbackModelPks.includes(modelPk) ? fallbackModelPks : [...fallbackModelPks, modelPk]);
    } else {
      onChange(fallbackModelPks.filter((item) => item !== modelPk));
    }
  }

  function move(index: number, direction: -1 | 1): void {
    const target = index + direction;
    if (target < 0 || target >= fallbackModelPks.length) {
      return;
    }
    const next = [...fallbackModelPks];
    const item = next[index];
    const swap = next[target];
    if (!item || !swap) {
      return;
    }
    next[index] = swap;
    next[target] = item;
    onChange(next);
  }

  const primaryPk = defaultModelPk || selectedModelPks[0] || "";

  return (
    <div className="modal-field">
      <span className="modal-field-label">Fallback 模型链（主模型失败或限流时按顺序尝试）</span>
      {selectedModels.length === 0 ? (
        <p className="hint">请先选择主模型，再配置备用模型。</p>
      ) : (
        <div className="fallback-model-list">
          {selectedModels.map((model) => {
            const checked = fallbackModelPks.includes(model.id);
            const order = fallbackModelPks.indexOf(model.id);
            const isPrimary = model.id === primaryPk;
            return (
              <div className="fallback-model-row" key={model.id}>
                <label className="checkbox-option">
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={(event) => toggle(model.id, event.target.checked)}
                  />
                  <span>
                    {model.display_name}
                    {isPrimary ? "（当前主模型）" : ""}
                  </span>
                </label>
                {checked ? (
                  <span className="fallback-model-order">#{order + 1}</span>
                ) : (
                  <span className="hint">不启用</span>
                )}
                <div className="permission-rule-actions">
                  <button
                    type="button"
                    className="icon-button"
                    disabled={!checked || order <= 0}
                    aria-label={`上移备用模型 ${model.display_name}`}
                    onClick={() => move(order, -1)}
                  >
                    ↑
                  </button>
                  <button
                    type="button"
                    className="icon-button"
                    disabled={!checked || order < 0 || order >= fallbackModelPks.length - 1}
                    aria-label={`下移备用模型 ${model.display_name}`}
                    onClick={() => move(order, 1)}
                  >
                    ↓
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
      {fallbackModelPks.length > 0 && fallbackModelPks.includes(primaryPk) ? (
        <p className="hint">主模型也可作为兜底，通常无需加入 fallback 链；运行时仍会跳过与主模型相同的项。</p>
      ) : null}
    </div>
  );
}
