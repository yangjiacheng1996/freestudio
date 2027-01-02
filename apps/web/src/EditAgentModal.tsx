import type {
  AgentApiModel,
  AgentDetailApiModel,
  ModelApiModel,
  ProviderApiModel,
  RuntimeClient,
} from "@freestudio/core";
import { useEffect, useState, type FormEvent, type ReactElement } from "react";

import { AgentModelPicker } from "./AgentModelPicker";
import { ExtensionsPage, type ExtensionSection } from "./ExtensionsPage";
import { FallbackModelOrder } from "./FallbackModelOrder";
import { Modal } from "./Modal";
import { ToolPermissionsPage } from "./ToolPermissionsPage";
import { WorkspaceField } from "./WorkspaceField";

export type AgentEditTab = "basic" | "permissions" | "extensions";

interface EditAgentModalProps {
  client: RuntimeClient;
  agent: AgentApiModel;
  onCancel: () => void;
  onSaved: (detail: AgentDetailApiModel) => Promise<void> | void;
  initialTab?: AgentEditTab;
  initialExtensionSection?: ExtensionSection;
}

export function EditAgentModal({
  client,
  agent,
  onCancel,
  onSaved,
  initialTab = "basic",
  initialExtensionSection = "skills",
}: EditAgentModalProps): ReactElement {
  const [activeTab, setActiveTab] = useState<AgentEditTab>(initialTab);
  const [extensionSection, setExtensionSection] =
    useState<ExtensionSection>(initialExtensionSection);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [name, setName] = useState(agent.name);
  const [templateLabel, setTemplateLabel] = useState("");
  const [templateLatestVersion, setTemplateLatestVersion] = useState<string | null>(null);
  const [templateUpdateAvailable, setTemplateUpdateAvailable] = useState(false);
  const [selectedModelPks, setSelectedModelPks] = useState<string[]>([]);
  const [defaultModelPk, setDefaultModelPk] = useState("");
  const [fallbackModelPks, setFallbackModelPks] = useState<string[]>([]);
  const [localOnly, setLocalOnly] = useState(false);
  const [systemPrompt, setSystemPrompt] = useState("");
  const [instructions, setInstructions] = useState("");
  const [formatterCommand, setFormatterCommand] = useState("");
  const [templateSystemPrompt, setTemplateSystemPrompt] = useState("");
  const [promptHistory, setPromptHistory] = useState<Array<{ content: string; saved_at: string }>>([]);
  const [workspaceMode, setWorkspaceMode] = useState<"default" | "external">("default");
  const [workspacePath, setWorkspacePath] = useState("");
  const [defaultWorkspacePath, setDefaultWorkspacePath] = useState("");
  const [sharedWith, setSharedWith] = useState<string[]>([]);
  const [initialWorkspaceMode, setInitialWorkspaceMode] = useState<"default" | "external">(
    "default",
  );
  const [initialWorkspacePath, setInitialWorkspacePath] = useState("");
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
        setTemplateLatestVersion(detail.template_latest_version ?? null);
        setTemplateUpdateAvailable(Boolean(detail.template_update_available));
        setSelectedModelPks(validSelected);
        setDefaultModelPk(
          detail.default_model_pk && validSelected.includes(detail.default_model_pk)
            ? detail.default_model_pk
            : "",
        );
        setFallbackModelPks(
          (detail.fallback_model_pks ?? []).filter((pk) => validSelected.includes(pk)),
        );
        setLocalOnly(Boolean(detail.local_only));
        setSystemPrompt(detail.system_prompt);
        setInstructions((detail.instructions ?? []).join("\n"));
        setFormatterCommand(detail.formatter_command ?? "");
        setTemplateSystemPrompt(detail.template_system_prompt);
        setPromptHistory(detail.system_prompt_history ?? []);
        setWorkspaceMode(detail.workspace_kind === "external" ? "external" : "default");
        setWorkspacePath(detail.workspace_kind === "external" ? detail.workspace_path : "");
        setDefaultWorkspacePath(detail.default_workspace_path);
        setSharedWith(detail.workspace_shared_with);
        setInitialWorkspaceMode(detail.workspace_kind === "external" ? "external" : "default");
        setInitialWorkspacePath(detail.workspace_kind === "external" ? detail.workspace_path : "");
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
    if (workspaceMode === "external" && !workspacePath.trim()) {
      setError("请选择或输入外部工作区目录");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      let detail = await client.updateAgent(agent.id, {
        name: trimmed,
        model_pks: selectedModelPks,
        default_model_pk: defaultModelPk || null,
        fallback_model_pks: fallbackModelPks,
        local_only: localOnly,
        system_prompt: systemPrompt,
        instructions: instructions
          .split(/\n/)
          .map((item) => item.trim())
          .filter(Boolean),
        formatter_command: formatterCommand.trim() || null,
      });
      const nextWorkspacePath = workspacePath.trim();
      if (workspaceMode === "external") {
        if (
          initialWorkspaceMode !== "external" ||
          nextWorkspacePath !== initialWorkspacePath
        ) {
          await client.setAgentExternalWorkspace(agent.id, nextWorkspacePath);
        }
      } else if (initialWorkspaceMode === "external") {
        await client.resetAgentWorkspace(agent.id);
      }
      detail = await client.getAgentDetail(agent.id);
      await onSaved(detail);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal title="编辑 Agent" onClose={onCancel} fullscreen backLabel="返回会话">
      <div className="agent-edit-body">
        <div className="agent-edit-tabs" role="tablist" aria-label="Agent 配置">
        {(
          [
            ["basic", "基础配置", "extension-tab-custom"],
            ["permissions", "工具权限", "extension-tab-templates"],
            ["extensions", "工具扩展", "extension-tab-skills"],
          ] as Array<[AgentEditTab, string, string]>
        ).map(([value, label, toneClass]) => (
          <button
            key={value}
            type="button"
            role="tab"
            aria-selected={activeTab === value}
            className={`extension-tab ${toneClass}${activeTab === value ? " active" : ""}`}
            onClick={() => setActiveTab(value)}
          >
            <span className="extension-tab-dot" aria-hidden="true" />
            {label}
          </button>
        ))}
      </div>
        <div className="agent-edit-content">
      {activeTab === "basic" ? (
        loading ? (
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
            <small>
              {templateUpdateAvailable
                ? `发现新模板版本 v${templateLatestVersion ?? "?"}，可在“工具扩展 → 模板与 Fork”中恢复模板默认配置升级`
                : "模板只读，Agent 可覆盖模型与系统提示词配置"}
            </small>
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
            defaultPath={defaultWorkspacePath}
            sharedWith={sharedWith}
            onChange={(next) => {
              setWorkspaceMode(next.mode);
              setWorkspacePath(next.path);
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
                恢复模板默认提示词
              </button>
            </div>
            <textarea
              rows={9}
              value={systemPrompt}
              onChange={(event) => setSystemPrompt(event.target.value)}
              placeholder="输入该 Agent 的系统提示词..."
            />
            <p className="hint">
              可用变量：{"{{agent_name}}"}、{"{{workspace_path}}"}、{"{{workspace_name}}"}、
              {"{{session_title}}"}、{"{{model_id}}"}、{"{{current_date}}"}、{"{{current_time}}"}。
            </p>
            {promptHistory.length > 0 ? (
              <details className="advanced-settings">
                <summary>系统提示词历史版本（{promptHistory.length}）</summary>
                <div className="prompt-history-list">
                  {[...promptHistory].reverse().map((entry, index) => (
                    <div className="prompt-history-entry" key={`${entry.saved_at}-${index}`}>
                      <div className="prompt-history-head">
                        <small>{new Date(entry.saved_at).toLocaleString()}</small>
                        <button
                          type="button"
                          className="secondary icon-button"
                          onClick={() => setSystemPrompt(entry.content)}
                        >
                          恢复此版本
                        </button>
                      </div>
                      <pre>{entry.content}</pre>
                    </div>
                  ))}
                </div>
              </details>
            ) : null}
          </div>

          <div className="modal-field">
            <span className="modal-field-label">额外指令文件 / URL（每行一个）</span>
            <textarea
              rows={4}
              value={instructions}
              onChange={(event) => setInstructions(event.target.value)}
              placeholder="例如：docs/AGENTS.md 或 ~/.config/freestudio/notes.md 或 https://example.com/rules.md"
            />
            <p className="hint">
              支持工作区相对路径、glob（如 <code>docs/**/*.md</code>）、<code>~/</code>{" "}
              路径与 HTTP(S) URL；每次模型调用前重新读取。项目 AGENTS.md 及嵌套目录的{" "}
              <code>AGENTS.md</code>/<code>CLAUDE.md</code> 会自动加载。
            </p>
          </div>

          <div className="modal-field">
            <span className="modal-field-label">写后格式化命令（可选）</span>
            <input
              value={formatterCommand}
              onChange={(event) => setFormatterCommand(event.target.value)}
              placeholder="例如：npx prettier --write {files}"
            />
            <p className="hint">
              <code>write_file</code>、<code>edit_file</code> 与 <code>apply_patch</code>{" "}
              成功后会执行该命令；支持 <code>{"{files}"}</code> 占位符，否则自动追加相对路径。
            </p>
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
        )
      ) : null}
      {activeTab === "permissions" ? (
        <div className="agent-edit-embedded">
          <ToolPermissionsPage client={client} agent={agent} embedded />
          <div className="modal-actions">
            <button type="button" className="secondary" onClick={onCancel}>
              关闭
            </button>
          </div>
        </div>
      ) : null}
      {activeTab === "extensions" ? (
        <div className="agent-edit-embedded">
          <ExtensionsPage
            client={client}
            agent={agent}
            section={extensionSection}
            onSectionChange={setExtensionSection}
            embedded
          />
          <div className="modal-actions">
            <button type="button" className="secondary" onClick={onCancel}>
              关闭
            </button>
          </div>
        </div>
      ) : null}
        </div>
      </div>
    </Modal>
  );
}
