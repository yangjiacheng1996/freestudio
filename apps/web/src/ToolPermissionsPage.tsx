import type {
  AgentApiModel,
  RuntimeClient,
  ToolApprovalMode,
  ToolPermissionItem,
  ToolRiskLevel,
} from "@freestudio/core";
import { useEffect, useState, type FormEvent, type ReactElement } from "react";

interface ToolPermissionsPageProps {
  client: RuntimeClient;
  agent: AgentApiModel;
}

const MODE_OPTIONS: Array<{ value: ToolApprovalMode; label: string; description: string }> = [
  {
    value: "strict",
    label: "严格模式",
    description: "只读工具直接执行；写入类和高风险工具每次都需要人工审批。",
  },
  {
    value: "smart",
    label: "Smart 模式",
    description: "由模型判断写入类/高风险工具是否可自动执行，不确定或异常时交回人工审批。",
  },
  {
    value: "loose",
    label: "宽松模式",
    description: "全部放开，所有工具自动批准；请仅在可信工作区中使用。",
  },
];

const RISK_OPTIONS: Array<{ value: ToolRiskLevel; label: string }> = [
  { value: "read", label: "只读 read" },
  { value: "write", label: "写入 write" },
  { value: "high", label: "高风险 high" },
];

export function ToolPermissionsPage({
  client,
  agent,
}: ToolPermissionsPageProps): ReactElement {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [mode, setMode] = useState<ToolApprovalMode>("strict");
  const [defaultRisk, setDefaultRisk] = useState<ToolRiskLevel>("high");
  const [rememberChoices, setRememberChoices] = useState(true);
  const [tools, setTools] = useState<ToolPermissionItem[]>([]);
  const [riskLevels, setRiskLevels] = useState<Record<string, ToolRiskLevel>>({});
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
        setMode(permissions.mode);
        setDefaultRisk(permissions.default_risk);
        setRememberChoices(permissions.remember_choices);
        setTools(permissions.tools);
        setRiskLevels(
          Object.fromEntries(permissions.tools.map((tool) => [tool.name, tool.risk_level])),
        );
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

  async function handleSave(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setSaving(true);
    setMessage(null);
    setError(null);
    try {
      const permissions = await client.updateToolPermissions(agent.id, {
        mode,
        default_risk: defaultRisk,
        remember_choices: rememberChoices,
        risk_levels: riskLevels,
      });
      setMode(permissions.mode);
      setDefaultRisk(permissions.default_risk);
      setRememberChoices(permissions.remember_choices);
      setTools(permissions.tools);
      setRiskLevels(
        Object.fromEntries(permissions.tools.map((tool) => [tool.name, tool.risk_level])),
      );
      setMessage("工具权限已保存");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="settings-page permissions-page">
      <h2>工具权限</h2>
      <p className="hint">
        当前 Agent：<strong>{agent.name}</strong>。工具权限按 Agent 持久化，内置工具不可关闭，但可以调整风险等级与审批模式。
      </p>
      {loading ? (
        <p className="hint">正在加载工具权限...</p>
      ) : (
        <form className="settings-form permissions-form" onSubmit={(event) => void handleSave(event)}>
          <section className="settings-panel">
            <h3>审批模式</h3>
            <div className="permission-mode-list">
              {MODE_OPTIONS.map((option) => (
                <label
                  key={option.value}
                  className={mode === option.value ? "permission-mode-card active" : "permission-mode-card"}
                >
                  <input
                    type="radio"
                    name="permission-mode"
                    value={option.value}
                    checked={mode === option.value}
                    onChange={() => setMode(option.value)}
                  />
                  <span>
                    <strong>{option.label}</strong>
                    <small>{option.description}</small>
                  </span>
                </label>
              ))}
            </div>
            <div className="inline-options">
              <label className="checkbox-option">
                <input
                  type="checkbox"
                  checked={rememberChoices}
                  onChange={(event) => setRememberChoices(event.target.checked)}
                />
                <span>记住本次会话的审批选择（approve_session / reject_session）</span>
              </label>
            </div>
            <label className="permission-default-risk">
              未配置工具的默认风险等级
              <select
                value={defaultRisk}
                onChange={(event) => setDefaultRisk(event.target.value as ToolRiskLevel)}
              >
                {RISK_OPTIONS.map((risk) => (
                  <option key={risk.value} value={risk.value}>
                    {risk.label}
                  </option>
                ))}
              </select>
            </label>
          </section>

          <section className="settings-panel">
            <h3>工具风险等级</h3>
            <div className="permission-tool-list">
              {tools.map((tool) => (
                <div className="permission-tool-row" key={tool.name}>
                  <span className="permission-tool-name">{tool.name}</span>
                  <select
                    value={riskLevels[tool.name] ?? tool.risk_level}
                    onChange={(event) =>
                      setRiskLevels((current) => ({
                        ...current,
                        [tool.name]: event.target.value as ToolRiskLevel,
                      }))
                    }
                  >
                    {RISK_OPTIONS.map((risk) => (
                      <option key={risk.value} value={risk.value}>
                        {risk.label}
                      </option>
                    ))}
                  </select>
                </div>
              ))}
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
