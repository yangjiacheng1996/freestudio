import type {
  AgentApiModel,
  PermissionEffect,
  PermissionPreset,
  PermissionRuleApiModel,
  RuntimeClient,
} from "@freestudio/core";
import { useEffect, useState, type FormEvent, type ReactElement } from "react";

interface ToolPermissionsPageProps {
  client: RuntimeClient;
  agent: AgentApiModel;
  embedded?: boolean;
}

const PRESET_OPTIONS: Array<{
  value: PermissionPreset;
  label: string;
  description: string;
}> = [
  {
    value: "standard",
    label: "标准（推荐）",
    description:
      "工作区内只读、可逆写入与可证明只读的 shell 命令自动允许；越界、不可逆、未知或无法解析的操作交给主会话人工审批。",
  },
  {
    value: "strict",
    label: "严格",
    description: "除只读（敏感文件除外）与内部规划/交互操作外，其余工具调用都需要主会话人工审批。",
  },
  {
    value: "free",
    label: "自由模式（关闭审批）",
    description:
      "取消该 Agent 的全部工具审批弹窗，包括越界、敏感文件、不可逆、动态 Shell 与未知/MCP 工具；工具自身的文件与工作区限制仍然生效。",
  },
];

const EFFECT_OPTIONS: Array<{ value: PermissionEffect; label: string }> = [
  { value: "allow", label: "allow 允许" },
  { value: "ask", label: "ask 询问" },
  { value: "deny", label: "deny 拒绝" },
];

const EMPTY_RULE: PermissionRuleApiModel = {
  action: "",
  resource: "",
  effect: "ask",
};

export function ToolPermissionsPage({
  client,
  agent,
  embedded = false,
}: ToolPermissionsPageProps): ReactElement {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [preset, setPreset] = useState<PermissionPreset>("standard");
  const [freeConfirmed, setFreeConfirmed] = useState(false);
  const [rules, setRules] = useState<PermissionRuleApiModel[]>([]);
  const [guardrails, setGuardrails] = useState<PermissionRuleApiModel[]>([]);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setMessage(null);
    setError(null);
    void (async () => {
      try {
        const permissions = await client.getToolPermissions(agent.id);
        if (cancelled) {
          return;
        }
        setPreset(permissions.preset);
        setFreeConfirmed(permissions.preset === "free");
        setRules(permissions.rules.map((rule) => ({ ...rule })));
        setGuardrails(permissions.guardrails.map((rule) => ({ ...rule })));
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

  function selectPreset(value: PermissionPreset): void {
    if (value === preset) {
      return;
    }
    setPreset(value);
    setFreeConfirmed(false);
    setMessage(null);
    setError(null);
  }

  function addRule(): void {
    setRules((current) => [...current, { ...EMPTY_RULE }]);
  }

  function updateRule(index: number, patch: Partial<PermissionRuleApiModel>): void {
    setRules((current) =>
      current.map((rule, ruleIndex) => (ruleIndex === index ? { ...rule, ...patch } : rule)),
    );
  }

  function removeRule(index: number): void {
    setRules((current) => current.filter((_rule, ruleIndex) => ruleIndex !== index));
  }

  function moveRule(index: number, direction: -1 | 1): void {
    setRules((current) => {
      const target = index + direction;
      if (target < 0 || target >= current.length) {
        return current;
      }
      const next = [...current];
      const item = next[index];
      const swap = next[target];
      if (!item || !swap) {
        return current;
      }
      next[index] = swap;
      next[target] = item;
      return next;
    });
  }

  async function handleSave(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setSaving(true);
    setMessage(null);
    setError(null);
    if (preset === "free" && !freeConfirmed) {
      setError("启用自由模式前，请先勾选风险确认");
      setSaving(false);
      return;
    }
    const cleaned = rules.map((rule) => ({
      action: rule.action.trim(),
      resource: rule.resource.trim(),
      effect: rule.effect,
    }));
    if (cleaned.some((rule) => !rule.action || !rule.resource)) {
      setError("每条规则的 action 与 resource 都不能为空");
      setSaving(false);
      return;
    }
    try {
      const permissions = await client.updateToolPermissions(agent.id, {
        preset,
        rules: cleaned,
      });
      setPreset(permissions.preset);
      setFreeConfirmed(permissions.preset === "free");
      setRules(permissions.rules.map((rule) => ({ ...rule })));
      setGuardrails(permissions.guardrails.map((rule) => ({ ...rule })));
      setMessage("工具权限已保存");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div
      className={
        embedded ? "settings-page permissions-page embedded" : "settings-page permissions-page"
      }
    >
      {embedded ? null : <h2>工具权限</h2>}
      <p className="hint">
        当前 Agent：<strong>{agent.name}</strong>
        。权限按本次工具调用的实际行为与资源（action + resource +
        effect）判定，不再按工具名静态分级；内置工具不可关闭，策略按 Agent 持久化。
      </p>
      {loading ? (
        <p className="hint">正在加载工具权限...</p>
      ) : (
        <form
          className="settings-form permissions-form"
          onSubmit={(event) => void handleSave(event)}
        >
          <section className="settings-panel">
            <h3>预设</h3>
            <div className="permission-mode-list">
              {PRESET_OPTIONS.map((option) => (
                <label
                  key={option.value}
                  className={
                    preset === option.value ? "permission-mode-card active" : "permission-mode-card"
                  }
                >
                  <input
                    type="radio"
                    name="permission-preset"
                    value={option.value}
                    checked={preset === option.value}
                    onChange={() => selectPreset(option.value)}
                  />
                  <span>
                    <strong>{option.label}</strong>
                    <small>{option.description}</small>
                  </span>
                </label>
              ))}
            </div>
            {preset === "free" ? (
              <div className="permission-free-warning" role="alert">
                <strong>自由模式风险提示</strong>
                <p>
                  自由模式会取消该 Agent
                  的全部工具审批，包括工作区外访问、敏感文件、不可逆操作、动态 Shell 与未知/MCP
                  工具；模型可以直接调用当前可见的全部工具。此模式是条款 103
                  硬红线的显式例外，仅取消审批弹窗，不解除工具实现自身的文件与工作区限制（例如文件工具仍不能越出工作区，Shell
                  的 workdir 仍须位于工作区内）。所有工具调用仍会记录审计事件。
                </p>
                <label className="permission-free-confirm">
                  <input
                    type="checkbox"
                    checked={freeConfirmed}
                    onChange={(event) => setFreeConfirmed(event.target.checked)}
                  />
                  <span>我已了解风险，确认对该 Agent 关闭全部工具审批</span>
                </label>
              </div>
            ) : null}
            <p className="hint">
              新建 Agent 默认使用“标准”；已有 Agent
              保留已保存的预设和例外规则。标准/严格模式下，不可逆操作（删除、移动等）始终需要主会话人工审批，不提供“始终允许”；子智能体继承父会话的预设与规则，包括自由模式。
            </p>
          </section>

          <section className="settings-panel">
            <h3>内置硬红线（只读）</h3>
            <p className="hint">
              {preset === "free"
                ? "自由模式下以下硬红线不拦截工具调用，仅供了解标准/严格模式的保护范围；切换回标准或严格后立即恢复生效。"
                : "硬红线最后执行且只能收紧，预设、例外规则与已保存的“始终允许”规则都不能绕过；自由模式是唯一显式例外。"}
            </p>
            <div className="permission-guardrail-list">
              {guardrails.map((rule) => (
                <div
                  className="permission-guardrail-row"
                  key={`${rule.action}-${rule.resource}-${rule.effect}`}
                >
                  <span className="permission-tool-name">{rule.action}</span>
                  <span className="permission-guardrail-resource">{rule.resource}</span>
                  <span className="badge">{rule.effect}</span>
                </div>
              ))}
            </div>
          </section>

          <section className="settings-panel">
            <h3>例外规则</h3>
            <p className="hint">
              {preset === "free"
                ? "自由模式下例外规则暂不生效但仍会保存，切换回标准或严格后恢复。"
                : "规则按从上到下声明顺序评估，后面的匹配规则优先（last-match-wins）；未匹配或无法解析时默认询问。审批中选择“始终允许”只会保存本次 action + resource 的窄规则，且不能覆盖硬红线。"}
            </p>
            <div className="permission-rule-list">
              {rules.length === 0 ? (
                <p className="hint">暂无例外规则，仅使用所选预设。</p>
              ) : (
                rules.map((rule, index) => (
                  <div className="permission-rule-row" key={`rule-${index}`}>
                    <span className="permission-rule-order">{index + 1}</span>
                    <input
                      type="text"
                      placeholder="action，如 shell / read / write"
                      value={rule.action}
                      onChange={(event) => updateRule(index, { action: event.target.value })}
                      aria-label={`规则 ${index + 1} 的 action`}
                    />
                    <input
                      type="text"
                      placeholder="resource，如 readonly:* / /workspace/*"
                      value={rule.resource}
                      onChange={(event) => updateRule(index, { resource: event.target.value })}
                      aria-label={`规则 ${index + 1} 的 resource`}
                    />
                    <select
                      value={rule.effect}
                      onChange={(event) =>
                        updateRule(index, { effect: event.target.value as PermissionEffect })
                      }
                      aria-label={`规则 ${index + 1} 的 effect`}
                    >
                      {EFFECT_OPTIONS.map((effect) => (
                        <option key={effect.value} value={effect.value}>
                          {effect.label}
                        </option>
                      ))}
                    </select>
                    <div className="permission-rule-actions">
                      <button
                        type="button"
                        className="icon-button"
                        onClick={() => moveRule(index, -1)}
                        disabled={index === 0}
                        aria-label={`上移规则 ${index + 1}`}
                      >
                        ↑
                      </button>
                      <button
                        type="button"
                        className="icon-button"
                        onClick={() => moveRule(index, 1)}
                        disabled={index === rules.length - 1}
                        aria-label={`下移规则 ${index + 1}`}
                      >
                        ↓
                      </button>
                      <button
                        type="button"
                        className="icon-button danger"
                        onClick={() => removeRule(index)}
                        aria-label={`删除规则 ${index + 1}`}
                      >
                        删除
                      </button>
                    </div>
                  </div>
                ))
              )}
            </div>
            <div>
              <button type="button" className="secondary" onClick={addRule}>
                添加例外规则
              </button>
            </div>
          </section>

          {message ? <p className="settings-message">{message}</p> : null}
          {error ? <p className="error">{error}</p> : null}
          <div className="modal-actions">
            <button type="submit" disabled={saving}>
              {saving ? "保存中..." : "保存工具权限"}
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
