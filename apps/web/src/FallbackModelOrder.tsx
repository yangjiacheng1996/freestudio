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

  const primaryPk = defaultModelPk || selectedModelPks[0] || "";
  const backupModelPks = fallbackModelPks.filter((modelPk) => modelPk !== primaryPk);
  const orderedModels = [
    ...selectedModels.filter((model) => model.id === primaryPk),
    ...selectedModels
      .filter((model) => model.id !== primaryPk && fallbackModelPks.includes(model.id))
      .sort((left, right) => backupModelPks.indexOf(left.id) - backupModelPks.indexOf(right.id)),
    ...selectedModels.filter((model) => model.id !== primaryPk && !fallbackModelPks.includes(model.id)),
  ];

  function move(modelPk: string, direction: -1 | 1): void {
    const index = backupModelPks.indexOf(modelPk);
    const target = index + direction;
    if (index < 0 || target < 0 || target >= backupModelPks.length) {
      return;
    }
    const nextBackup = [...backupModelPks];
    const item = nextBackup[index];
    const swap = nextBackup[target];
    if (!item || !swap) {
      return;
    }
    nextBackup[index] = swap;
    nextBackup[target] = item;
    let backupIndex = 0;
    const next = fallbackModelPks.map((itemPk) => {
      if (itemPk === primaryPk) {
        return itemPk;
      }
      const replacement = nextBackup[backupIndex];
      backupIndex += 1;
      return replacement ?? itemPk;
    });
    onChange(next);
  }

  return (
    <div className="modal-field">
      <span className="modal-field-label">
        备用模型链（主模型失败或限流时，按顺序尝试备用模型）
      </span>
      {selectedModels.length === 0 ? (
        <p className="hint">请先选择主模型，再配置备用模型。</p>
      ) : (
        <div className="fallback-model-list">
          {orderedModels.map((model) => {
            const checked = fallbackModelPks.includes(model.id);
            const backupOrder = backupModelPks.indexOf(model.id);
            const isPrimary = model.id === primaryPk;
            return (
              <div className="fallback-model-row" key={model.id}>
                <label className="checkbox-option">
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={(event) => toggle(model.id, event.target.checked)}
                  />
                  <span>{model.display_name}</span>
                </label>
                {isPrimary ? (
                  <span className="fallback-model-role primary">主模型</span>
                ) : checked ? (
                  <span className="fallback-model-role backup">
                    备用模型 {backupOrder + 1}
                  </span>
                ) : (
                  <span className="hint">未启用备用</span>
                )}
                <div className="fallback-model-actions">
                  <button
                    type="button"
                    className="icon-button"
                    disabled={!checked || isPrimary || backupOrder <= 0}
                    aria-label={`上移备用模型 ${model.display_name}`}
                    title={isPrimary ? "主模型不参与备用顺序" : undefined}
                    onClick={() => move(model.id, -1)}
                  >
                    ↑
                  </button>
                  <button
                    type="button"
                    className="icon-button"
                    disabled={!checked || isPrimary || backupOrder < 0 || backupOrder >= backupModelPks.length - 1}
                    aria-label={`下移备用模型 ${model.display_name}`}
                    title={isPrimary ? "主模型不参与备用顺序" : undefined}
                    onClick={() => move(model.id, 1)}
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
        <p className="hint">主模型即使勾选也不参与备用顺序；运行时会跳过与主模型相同的项。</p>
      ) : null}
    </div>
  );
}
