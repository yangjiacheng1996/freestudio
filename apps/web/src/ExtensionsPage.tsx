import type {
  AgentApiModel,
  AgentSkillsApiModel,
  AgentSubagentsApiModel,
  AgentToolsApiModel,
  CustomToolFileApiModel,
  McpServerStatusApiModel,
  RuntimeClient,
  TemplateApiModel,
} from "@freestudio/core";
import { useEffect, useState, type FormEvent, type ReactElement } from "react";

import { Modal } from "./Modal";
import { useAppStore } from "./store";

export interface ExtensionsPageProps {
  client: RuntimeClient;
  agent: AgentApiModel;
  section: ExtensionSection;
  onSectionChange: (section: ExtensionSection) => void;
  embedded?: boolean;
}

export type ExtensionSection = "skills" | "subagents" | "mcp" | "custom" | "templates";

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function ConfirmDialog({
  title,
  message,
  confirmLabel = "确认删除",
  onConfirm,
  onCancel,
}: {
  title: string;
  message: string;
  confirmLabel?: string;
  onConfirm: () => void;
  onCancel: () => void;
}): ReactElement {
  return (
    <Modal title={title} onClose={onCancel}>
      <div className="confirm-dialog">
        <p>{message}</p>
        <div className="modal-actions">
          <button type="button" className="danger" onClick={onConfirm}>
            {confirmLabel}
          </button>
          <button type="button" className="secondary" onClick={onCancel}>
            取消
          </button>
        </div>
      </div>
    </Modal>
  );
}

const DEFAULT_TOOL_CODE = `from freechain.tools import tool


@tool
def my_tool(text: str) -> str:
    """描述这个工具的作用，模型会看到这段 docstring。"""
    return text
`;

function SkillsSection({
  client,
  agent,
}: {
  client: RuntimeClient;
  agent: AgentApiModel;
}): ReactElement {
  const [data, setData] = useState<AgentSkillsApiModel | null>(null);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [body, setBody] = useState("");
  const [autoinvoke, setAutoinvoke] = useState(false);
  const [disableModelInvocation, setDisableModelInvocation] = useState(false);
  const [pendingDelete, setPendingDelete] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    void (async () => {
      try {
        const result = await client.getAgentSkills(agent.id);
        if (!cancelled) {
          setData(result);
        }
      } catch (caught) {
        if (!cancelled) {
          setError(errorText(caught));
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

  async function saveEnabled(nextEnabled: string[]): Promise<void> {
    setMessage(null);
    setError(null);
    try {
      const result = await client.updateAgentSkills(agent.id, nextEnabled);
      setData(result);
      setMessage("已更新启用的技能（不会删除技能文件）");
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  function toggleSkill(skillName: string, checked: boolean): void {
    if (!data) {
      return;
    }
    const next = new Set(data.enabled);
    if (checked) {
      next.add(skillName);
    } else {
      next.delete(skillName);
    }
    void saveEnabled([...next]);
  }

  async function handleCreate(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setMessage(null);
    setError(null);
    try {
      const result = await client.upsertAgentSkill(agent.id, {
        name: name.trim(),
        description: description.trim(),
        body,
        enabled: true,
        autoinvoke,
        disable_model_invocation: disableModelInvocation,
      });
      setData(result);
      setName("");
      setDescription("");
      setBody("");
      setAutoinvoke(false);
      setDisableModelInvocation(false);
      setMessage("技能已保存并启用，下一次运行安全生效");
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  async function handleDelete(skillName: string): Promise<void> {
    setMessage(null);
    setError(null);
    try {
      const result = await client.deleteAgentSkill(agent.id, skillName);
      setData(result);
      setMessage(`已删除技能 ${skillName}`);
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  if (loading) {
    return <p className="hint">正在加载技能...</p>;
  }
  if (!data) {
    return <p className="error">{error ?? "技能加载失败"}</p>;
  }
  return (
    <div className="extension-section">
      <p className="hint">
        每个 Agent 拥有独立的技能目录：<code>{data.skills_dir}</code>
        ，该目录本身就是这个 Agent 的技能集合。需要切换一组技能时，请切换到另一个 Agent
        或创建新的 Agent；在当前 Agent 内可按技能单独启用或禁用，禁用不会删除文件。
      </p>
      {message ? <p className="settings-message">{message}</p> : null}
      {error ? <p className="error">{error}</p> : null}
      <section className="settings-panel">
        <h3>技能列表</h3>
        <div className="extension-list">
          {data.skills.map((skill) => (
            <div
              className={`extension-card ${skill.valid ? "" : "extension-card-invalid"}`}
              key={skill.path}
            >
              <div className="extension-card-head">
                <label className="checkbox-option">
                  <input
                    type="checkbox"
                    checked={skill.enabled}
                    disabled={!skill.valid}
                    onChange={(event) => toggleSkill(skill.name, event.target.checked)}
                  />
                  <strong>{skill.name}</strong>
                </label>
                <button
                  type="button"
                  className="secondary danger icon-button extension-delete-button"
                  onClick={() => setPendingDelete(skill.name)}
                >
                  删除
                </button>
              </div>
              {skill.valid ? (
                <p className="hint">{skill.description}</p>
              ) : (
                <p className="error">校验失败：{skill.error}</p>
              )}
              <div className="inline-options">
                {skill.autoinvoke ? (
                  <span className="extension-badge">autoinvoke</span>
                ) : null}
                {skill.disable_model_invocation ? (
                  <span className="extension-badge">disable-model-invocation</span>
                ) : null}
                {(skill.files ?? []).length > 0 ? (
                  <span className="extension-badge">{skill.files?.length} 个附带文件</span>
                ) : null}
              </div>
              {(skill.files ?? []).length > 0 ? (
                <details className="advanced-settings">
                  <summary>附带文件样例（最多展示前 10 个）</summary>
                  <ul className="hint">
                    {(skill.files ?? []).slice(0, 10).map((file) => (
                      <li key={file}>
                        <code>{file}</code>
                      </li>
                    ))}
                  </ul>
                </details>
              ) : null}
              <small className="hint">{skill.path}</small>
            </div>
          ))}
          {data.skills.length === 0 ? <p className="hint">暂无技能。</p> : null}
        </div>
      </section>

      <section className="settings-panel">
        <h3>新增 / 更新技能</h3>
        <form className="settings-form" onSubmit={(event) => void handleCreate(event)}>
          <label>
            技能名称
            <input
              required
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="例如：code-review"
            />
          </label>
          <label>
            描述（渐进式披露显示给模型）
            <input
              required
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="一句话说明何时使用该技能"
            />
          </label>
          <label>
            技能正文（Markdown）
            <textarea
              required
              rows={6}
              value={body}
              onChange={(event) => setBody(event.target.value)}
              placeholder="完整技能指令..."
            />
          </label>
          <div className="inline-options">
            <label className="checkbox-option">
              <input
                type="checkbox"
                checked={autoinvoke}
                onChange={(event) => setAutoinvoke(event.target.checked)}
              />
              <span>autoinvoke（每次动态提示自动携带正文）</span>
            </label>
            <label className="checkbox-option">
              <input
                type="checkbox"
                checked={disableModelInvocation}
                onChange={(event) => setDisableModelInvocation(event.target.checked)}
              />
              <span>disable-model-invocation（禁止模型加载）</span>
            </label>
          </div>
          <div className="modal-actions">
            <button type="submit">保存技能</button>
          </div>
        </form>
      </section>
      {pendingDelete ? (
        <ConfirmDialog
          title="删除技能"
          message={`确认删除技能 ${pendingDelete}？该操作只影响当前 Agent，且不会影响其他技能。`}
          onCancel={() => setPendingDelete(null)}
          onConfirm={() => {
            const target = pendingDelete;
            setPendingDelete(null);
            void handleDelete(target);
          }}
        />
      ) : null}
    </div>
  );
}

function McpSection({
  client,
  agent,
}: {
  client: RuntimeClient;
  agent: AgentApiModel;
}): ReactElement {
  const [configPath, setConfigPath] = useState("");
  const [content, setContent] = useState("");
  const [savedContent, setSavedContent] = useState("");
  const [statuses, setStatuses] = useState<McpServerStatusApiModel[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [checking, setChecking] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function refreshStatuses(): Promise<void> {
    setChecking(true);
    try {
      const next = await client.getAgentMcpStatuses(agent.id);
      setStatuses(next);
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setChecking(false);
    }
  }

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    void (async () => {
      try {
        const config = await client.getAgentMcp(agent.id);
        if (cancelled) {
          return;
        }
        setConfigPath(config.config_path);
        setContent(config.content);
        setSavedContent(config.content);
        const statusList = await client.getAgentMcpStatuses(agent.id);
        if (!cancelled) {
          setStatuses(statusList);
        }
      } catch (caught) {
        if (!cancelled) {
          setError(errorText(caught));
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

  async function handleSave(): Promise<void> {
    setSaving(true);
    setMessage(null);
    setError(null);
    try {
      const result = await client.updateAgentMcp(agent.id, content);
      setContent(result.content);
      setSavedContent(result.content);
      setConfigPath(result.config_path);
      setMessage("mcp.json 已保存，正在刷新 MCP Server 状态...");
      await refreshStatuses();
      setMessage("mcp.json 已保存并完成状态检查");
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setSaving(false);
    }
  }

  async function handleToggle(status: McpServerStatusApiModel): Promise<void> {
    setMessage(null);
    setError(null);
    try {
      if (content !== savedContent) {
        const saved = await client.updateAgentMcp(agent.id, content);
        setContent(saved.content);
        setSavedContent(saved.content);
      }
      const result = await client.setAgentMcpServerEnabled(agent.id, status.name, !status.enabled);
      setContent(result.content);
      setSavedContent(result.content);
      setMessage(
        result.content.includes(`"${status.name}"`)
          ? `已${status.enabled ? "关闭" : "开启"} MCP Server ${status.name}`
          : "MCP 配置已更新",
      );
      await refreshStatuses();
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  if (loading) {
    return <p className="hint">正在加载 mcp.json 与 MCP Server 状态...</p>;
  }

  return (
    <div className="extension-section">
      <p className="hint">
        MCP Server 配置文件固定在 Agent 私有目录 <code>{configPath || "mcp.json"}</code>，
        采用 <code>{'{"mcpServers": { ... }}'}</code> 结构；支持 stdio（command/args/env）与
        HTTP/SSE（type=“http”/url/headers）。headers/env 值加密落盘，界面显示为{" "}
        <code>***</code>；保存时未修改的掩码值会保留原密钥。
      </p>
      {message ? <p className="settings-message">{message}</p> : null}
      {error ? <p className="error">{error}</p> : null}

      <section className="settings-panel">
        <div className="extension-panel-head">
          <h3>mcp.json 配置</h3>
          <div className="settings-card-actions">
            <button type="button" disabled={saving} onClick={() => void handleSave()}>
              {saving ? "保存中..." : "保存 mcp.json"}
            </button>
            <button
              type="button"
              className="secondary"
              disabled={checking}
              onClick={() => void refreshStatuses()}
            >
              {checking ? "检查中..." : "刷新状态"}
            </button>
          </div>
        </div>
        <textarea
          className="extension-json-editor"
          rows={18}
          spellCheck={false}
          aria-label="mcp.json 配置内容"
          value={content}
          onChange={(event) => setContent(event.target.value)}
        />
      </section>

      <section className="settings-panel">
        <h3>MCP Server 状态与开关</h3>
        {statuses.length === 0 ? (
          <p className="hint">mcp.json 中尚未配置 MCP Server。</p>
        ) : (
          <div className="extension-mcp-list">
            {statuses.map((status) => {
              const statusLabel =
                status.status === "connected"
                  ? "已连接"
                  : status.status === "disabled"
                    ? "已禁用"
                    : "连接失败";
              return (
                <div
                  className={`extension-mcp-row extension-mcp-${status.status}`}
                  key={status.name}
                >
                  <div className="extension-mcp-main">
                    <div className="extension-mcp-title">
                      <strong>{status.name}</strong>
                      <span className="extension-badge">{status.transport || "unknown"}</span>
                      <span className={`extension-mcp-status extension-mcp-status-${status.status}`}>
                        <span className="extension-mcp-dot" aria-hidden="true" />
                        {statusLabel}
                        {status.status === "connected" && status.latency_ms > 0
                          ? ` · ${status.latency_ms}ms`
                          : ""}
                      </span>
                    </div>
                    {status.description ? (
                      <p className="hint">{status.description}</p>
                    ) : null}
                    {status.tools.length > 0 ? (
                      <p className="hint">工具：{status.tools.join(", ")}</p>
                    ) : null}
                    {status.error ? <p className="error">{status.error}</p> : null}
                  </div>
                  <label className="extension-switch" title={status.enabled ? "点击禁用" : "点击启用"}>
                    <input
                      type="checkbox"
                      role="switch"
                      checked={status.enabled}
                      aria-label={`${status.enabled ? "禁用" : "启用"} MCP Server ${status.name}`}
                      onChange={() => void handleToggle(status)}
                    />
                    <span className="extension-switch-track" aria-hidden="true" />
                    <span className="extension-switch-label">
                      {status.enabled ? "已开启" : "已关闭"}
                    </span>
                  </label>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}

function ToolFileCard({
  file,
  draft,
  onDraftChange,
  onSave,
  onDelete,
}: {
  file: CustomToolFileApiModel;
  draft: string;
  onDraftChange: (next: string) => void;
  onSave: () => void;
  onDelete: () => void;
}): ReactElement {
  return (
    <details className="model-accordion" open={!file.valid}>
      <summary>
        <strong>{file.path}</strong>
        <span
          className={`extension-badge ${file.valid ? "extension-badge-ok" : "extension-badge-bad"}`}
        >
          {file.valid ? "正常" : "异常"}
        </span>
        {file.tool_names.length > 0 ? (
          <span className="hint">工具：{file.tool_names.join(", ")}</span>
        ) : null}
      </summary>
      <div className="settings-form extension-form">
        {file.error ? <p className="error">{file.error}</p> : null}
        <label>
          Python 源码（@tool 装饰器）
          <textarea
            rows={12}
            spellCheck={false}
            value={draft}
            onChange={(event) => onDraftChange(event.target.value)}
          />
        </label>
        <div className="modal-actions">
          <button type="button" onClick={onSave}>
            保存并检查
          </button>
          <button type="button" className="secondary danger" onClick={onDelete}>
            删除文件
          </button>
        </div>
      </div>
    </details>
  );
}

function CustomToolsSection({
  client,
  agent,
}: {
  client: RuntimeClient;
  agent: AgentApiModel;
}): ReactElement {
  const [data, setData] = useState<AgentToolsApiModel | null>(null);
  const [loading, setLoading] = useState(true);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [newPath, setNewPath] = useState("my_tool.py");
  const [newCode, setNewCode] = useState(DEFAULT_TOOL_CODE);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [pendingDeletePath, setPendingDeletePath] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    setDrafts({});
    void (async () => {
      try {
        const result = await client.getAgentTools(agent.id);
        if (!cancelled) {
          setData(result);
        }
      } catch (caught) {
        if (!cancelled) {
          setError(errorText(caught));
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

  async function saveFile(path: string, content: string): Promise<void> {
    setBusy(true);
    setMessage(null);
    setError(null);
    try {
      const result = await client.upsertAgentToolFile(agent.id, { path, content });
      setData(result);
      setDrafts((current) => {
        const next = { ...current };
        delete next[path];
        return next;
      });
      setMessage(result.valid ? `${path} 已保存，检查通过` : `${path} 已保存，但存在异常，请查看下方错误`);
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(path: string): Promise<void> {
    setBusy(true);
    setMessage(null);
    setError(null);
    try {
      const result = await client.deleteAgentToolFile(agent.id, path);
      setData(result);
      setMessage(`已删除 ${path}`);
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handleTrust(toolName: string, trusted: boolean): Promise<void> {
    if (!data) {
      return;
    }
    setMessage(null);
    setError(null);
    try {
      const next = new Set(data.trusted_tools);
      if (trusted) {
        next.add(toolName);
      } else {
        next.delete(toolName);
      }
      const result = await client.updateAgentToolTrust(agent.id, [...next]);
      setData(result);
      setMessage(trusted ? `已将 ${toolName} 标记为可信` : `已将 ${toolName} 恢复为沙箱`);
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  async function handleAddFile(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (!newPath.trim()) {
      return;
    }
    await saveFile(newPath.trim(), newCode);
    setNewCode(DEFAULT_TOOL_CODE);
  }

  if (loading) {
    return <p className="hint">正在扫描 tools/ 目录并检查 Python 语法...</p>;
  }
  if (!data) {
    return <p className="error">{error ?? "自定义工具加载失败"}</p>;
  }

  return (
    <div className="extension-section">
      <p className="hint">
        自定义工具固定存放在 Agent 私有目录 <code>{data.tools_dir}</code>，每个文件使用{" "}
        <code>@tool</code> 装饰器声明 Python 函数（可显式{" "}
        <code>from freechain.tools import tool</code>，目录内也默认注入 <code>tool</code>）。
        每次启动前都会扫描目录并检查语法、导入与工具名冲突；任何异常都会阻止 Agent 启动。
        Python 工具默认在独立子进程沙箱运行，勾选“可信”后才允许访问工作区资源，但仍需权限审批。
      </p>
      {message ? <p className="settings-message">{message}</p> : null}
      {error ? <p className="error">{error}</p> : null}
      {!data.valid ? (
        <div className="extension-errors" role="alert">
          <strong>自定义工具存在异常，Agent 启动已被阻止</strong>
          <ul>
            {data.errors.map((item, index) => (
              <li key={`${item}-${index}`}>{item}</li>
            ))}
          </ul>
          <p className="hint">请修复下方标记为“异常”的工具文件并保存，检查通过后即可重新启动 Agent。</p>
        </div>
      ) : null}

      <section className="settings-panel">
        <h3>工具文件（tools/*.py）</h3>
        <div className="extension-list">
          {data.files.map((file) => (
            <ToolFileCard
              key={file.path}
              file={file}
              draft={drafts[file.path] ?? file.content}
              onDraftChange={(next) =>
                setDrafts((current) => ({ ...current, [file.path]: next }))
              }
              onSave={() =>
                void saveFile(file.path, drafts[file.path] ?? file.content)
              }
              onDelete={() => setPendingDeletePath(file.path)}
            />
          ))}
          {data.files.length === 0 ? (
            <p className="hint">tools/ 目录暂无工具文件。</p>
          ) : null}
        </div>
      </section>

      <section className="settings-panel">
        <h3>已发现工具与可信状态</h3>
        {data.tools.length === 0 ? (
          <p className="hint">尚未发现 @tool 工具。</p>
        ) : (
          <div className="extension-list">
            {data.tools.map((tool) => {
              const checked = data.trusted_tools.includes(tool.name);
              return (
                <label className="extension-tool-row" key={tool.name}>
                  <div>
                    <strong>{tool.name}</strong>
                    <span className="extension-badge">{tool.file}</span>
                    <p className="hint">{tool.description || "（无描述）"}</p>
                  </div>
                  <span className="checkbox-option">
                    <input
                      type="checkbox"
                      checked={checked}
                      disabled={busy}
                      onChange={(event) => void handleTrust(tool.name, event.target.checked)}
                    />
                    <span>{checked ? "可信" : "沙箱"}</span>
                  </span>
                </label>
              );
            })}
          </div>
        )}
      </section>

      <section className="settings-panel">
        <h3>新增工具文件</h3>
        <form className="settings-form" onSubmit={(event) => void handleAddFile(event)}>
          <label>
            文件名
            <input
              required
              value={newPath}
              onChange={(event) => setNewPath(event.target.value)}
              placeholder="my_tool.py"
            />
          </label>
          <label>
            Python 源码
            <textarea
              required
              rows={12}
              spellCheck={false}
              value={newCode}
              onChange={(event) => setNewCode(event.target.value)}
            />
          </label>
          <div className="modal-actions">
            <button type="submit" disabled={busy}>
              保存新工具
            </button>
          </div>
        </form>
      </section>
      {pendingDeletePath ? (
        <ConfirmDialog
          title="删除自定义工具文件"
          message={`确认删除自定义工具文件 ${pendingDeletePath}？删除后其中的 @tool 工具将不再可用。`}
          onCancel={() => setPendingDeletePath(null)}
          onConfirm={() => {
            const target = pendingDeletePath;
            setPendingDeletePath(null);
            void handleDelete(target);
          }}
        />
      ) : null}
    </div>
  );
}

function SubagentsSection({
  client,
  agent,
}: {
  client: RuntimeClient;
  agent: AgentApiModel;
}): ReactElement {
  const [data, setData] = useState<AgentSubagentsApiModel | null>(null);
  const [loading, setLoading] = useState(true);
  const [filename, setFilename] = useState("reviewer.md");
  const [content, setContent] = useState(
    "---\nname: reviewer\ndescription: 代码审查子智能体\ntools: ls, read_file, grep_search, glob_search\n---\n\n你是代码审查子智能体。阅读相关文件并给出具体问题与改进建议。",
  );
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [pendingDelete, setPendingDelete] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    void client
      .listAgentSubagents(agent.id)
      .then((result) => {
        if (!cancelled) setData(result);
      })
      .catch((caught) => {
        if (!cancelled) setError(errorText(caught));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [agent.id, client]);

  async function importFile(file: File): Promise<void> {
    setMessage(null);
    setError(null);
    setBusy(true);
    try {
      const text = await file.text();
      const result = await client.importAgentSubagent(agent.id, {
        filename: file.name,
        content: text,
      });
      setData(result);
      setMessage(`已导入子智能体配置 ${file.name}`);
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handlePasteImport(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setMessage(null);
    setError(null);
    setBusy(true);
    try {
      const result = await client.importAgentSubagent(agent.id, {
        filename: filename.trim(),
        content,
      });
      setData(result);
      setMessage(`已导入子智能体配置 ${filename.trim()}`);
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(name: string): Promise<void> {
    setMessage(null);
    setError(null);
    setBusy(true);
    try {
      const result = await client.deleteAgentSubagent(agent.id, name);
      setData(result);
      setMessage(`已删除子智能体配置 ${name}`);
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return <p className="hint">正在加载子智能体配置...</p>;
  }
  return (
    <div className="extension-section">
      <p className="hint">
        内置 general / explore 之外，可在 Agent 私有的 <code>subagents/</code> 目录导入独立
        Markdown（frontmatter + 正文）或 JSON 子智能体配置文件。文件随 Agent 导出/导入，
        不跨 Agent 共享。
      </p>
      {message ? <p className="settings-message">{message}</p> : null}
      {error ? <p className="error">{error}</p> : null}
      <section className="settings-panel">
        <h3>已导入子智能体</h3>
        <p className="hint">{data?.subagents_dir}</p>
        <div className="extension-list">
          {(data?.subagents ?? []).map((item) => (
            <div className="extension-card" key={item.name}>
              <div className="extension-card-head">
                <strong>{item.name}</strong>
                {item.model_pk ? <span className="extension-badge">{item.model_pk}</span> : null}
                <span className="extension-badge">
                  {item.tools.length > 0 ? item.tools.join(", ") : "完整工具集"}
                </span>
                <button
                  type="button"
                  className="secondary danger icon-button extension-delete-button"
                  disabled={busy}
                  onClick={() => setPendingDelete(item.name)}
                >
                  删除
                </button>
              </div>
              <p className="hint">{item.description || "（无描述）"}</p>
              <small className="hint">{item.source_file}</small>
            </div>
          ))}
          {(data?.subagents ?? []).length === 0 ? (
            <p className="hint">尚未导入独立子智能体配置文件。</p>
          ) : null}
        </div>
      </section>
      <section className="settings-panel">
        <h3>导入配置文件</h3>
        <label>
          从本地选择 .md / .json 文件
          <input
            type="file"
            accept=".md,.markdown,.json"
            disabled={busy}
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = "";
              if (file) void importFile(file);
            }}
          />
        </label>
        <form className="settings-form" onSubmit={(event) => void handlePasteImport(event)}>
          <label>
            文件名
            <input
              required
              value={filename}
              onChange={(event) => setFilename(event.target.value)}
              placeholder="reviewer.md 或 reviewer.json"
            />
          </label>
          <label>
            配置内容（Markdown frontmatter 或 JSON）
            <textarea
              required
              rows={10}
              spellCheck={false}
              value={content}
              onChange={(event) => setContent(event.target.value)}
            />
          </label>
          <div className="modal-actions">
            <button type="submit" disabled={busy}>
              导入子智能体配置
            </button>
          </div>
        </form>
      </section>
      {pendingDelete ? (
        <ConfirmDialog
          title="删除子智能体配置"
          message={`确认删除子智能体配置 ${pendingDelete}？`}
          onCancel={() => setPendingDelete(null)}
          onConfirm={() => {
            const target = pendingDelete;
            setPendingDelete(null);
            void handleDelete(target);
          }}
        />
      ) : null}
    </div>
  );
}

function TemplatesSection({
  client,
  agent,
  templates,
  onTemplatesChanged,
}: {
  client: RuntimeClient;
  agent: AgentApiModel;
  templates: TemplateApiModel[];
  onTemplatesChanged: (next: TemplateApiModel[]) => void;
}): ReactElement {
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [details, setDetails] = useState<Awaited<ReturnType<RuntimeClient["getAgentDetail"]>> | null>(
    null,
  );
  const [forkSourceId, setForkSourceId] = useState("code");
  const [forkName, setForkName] = useState("");
  const [cloneName, setCloneName] = useState("");
  const [editingTemplateId, setEditingTemplateId] = useState<string | null>(null);
  const [pendingDeleteTemplate, setPendingDeleteTemplate] = useState<TemplateApiModel | null>(
    null,
  );
  const [editName, setEditName] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [editPrompt, setEditPrompt] = useState("");

  useEffect(() => {
    let cancelled = false;
    void client
      .getAgentDetail(agent.id)
      .then((result) => {
        if (!cancelled) {
          setDetails(result);
        }
      })
      .catch((caught) => {
        if (!cancelled) {
          setError(errorText(caught));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [agent.id, client]);

  async function reloadTemplates(): Promise<void> {
    const next = await client.listTemplates();
    onTemplatesChanged(next);
  }

  async function handleFork(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setMessage(null);
    setError(null);
    try {
      const created = await client.forkTemplate(forkSourceId, {
        name: forkName.trim() || "自定义模板",
      });
      await reloadTemplates();
      setForkName("");
      setMessage(`已创建自定义模板 ${created.name}`);
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  async function handleReset(): Promise<void> {
    if (
      !window.confirm(
        "确认恢复模板默认配置？将恢复系统提示词、模板技能和模板自定义工具到当前版本（保留模型、工作区和 MCP 配置）。",
      )
    ) {
      return;
    }
    setMessage(null);
    setError(null);
    try {
      const result = await client.resetAgentTemplate(agent.id);
      setDetails(result);
      await useAppStore.getState().refreshAgents();
      setMessage(`已恢复到模板版本 ${result.template_version ?? ""}`);
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  async function handleClone(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setMessage(null);
    setError(null);
    try {
      const cloned = await client.cloneAgent(agent.id, cloneName.trim());
      await useAppStore.getState().refreshAgents();
      setCloneName("");
      setMessage(`已克隆 Agent：${cloned.name}（技能、工具与默认工作区已复制）`);
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  async function handleDeleteTemplate(template: TemplateApiModel): Promise<void> {
    setMessage(null);
    setError(null);
    try {
      await client.deleteTemplate(template.id);
      await reloadTemplates();
      setMessage(`已删除自定义模板 ${template.name}`);
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  function startEditTemplate(template: TemplateApiModel): void {
    setEditingTemplateId(template.id);
    setEditName(template.name);
    setEditDescription(template.description);
    const prompt =
      typeof template.config["system_prompt"] === "string"
        ? (template.config["system_prompt"] as string)
        : "";
    setEditPrompt(prompt);
  }

  async function handleSaveTemplate(template: TemplateApiModel): Promise<void> {
    setMessage(null);
    setError(null);
    try {
      const config = {
        ...template.config,
        system_prompt: editPrompt,
        description: editDescription.trim(),
      };
      await client.updateTemplate(template.id, {
        name: editName.trim(),
        description: editDescription.trim(),
        config,
      });
      await reloadTemplates();
      setEditingTemplateId(null);
      setMessage("自定义模板已保存");
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  return (
    <div className="extension-section">
      {message ? <p className="settings-message">{message}</p> : null}
      {error ? <p className="error">{error}</p> : null}
      <section className="settings-panel">
        <h3>当前 Agent 模板流程</h3>
        {details ? (
          <div className="extension-template-info">
            <p>
              来源模板：<strong>{details.template_id ?? "自定义"}</strong>
              {details.template_id ? (
                <>
                  {" "}
                  · 当前版本 v{details.template_version ?? "?"} · 最新版本 v
                  {details.template_latest_version ?? "?"}
                </>
              ) : null}
            </p>
            {details.template_update_available ? (
              <p className="settings-message">发现新模板版本，可恢复模板默认配置以升级。</p>
            ) : null}
            <div className="settings-card-actions">
              <button
                type="button"
                disabled={!details.template_id}
                onClick={() => void handleReset()}
              >
                恢复模板默认配置
              </button>
            </div>
            <form className="settings-form" onSubmit={(event) => void handleClone(event)}>
              <label>
                克隆当前 Agent（复制配置、技能、自定义工具与默认工作区）
                <input
                  required
                  value={cloneName}
                  onChange={(event) => setCloneName(event.target.value)}
                  placeholder="新 Agent 名称"
                />
              </label>
              <div className="modal-actions">
                <button type="submit">克隆 Agent</button>
              </div>
            </form>
          </div>
        ) : (
          <p className="hint">正在读取 Agent 模板信息...</p>
        )}
      </section>

      <section className="settings-panel">
        <h3>Fork 模板为自定义模板</h3>
        <form className="settings-form" onSubmit={(event) => void handleFork(event)}>
          <div className="form-row">
            <label>
              源模板
              <select
                value={forkSourceId}
                onChange={(event) => setForkSourceId(event.target.value)}
              >
                {templates.map((template) => (
                  <option key={template.id} value={template.id}>
                    {template.name} · v{template.version}
                  </option>
                ))}
              </select>
            </label>
            <label>
              新模板名称
              <input
                required
                value={forkName}
                onChange={(event) => setForkName(event.target.value)}
                placeholder="例如：我的编码模板"
              />
            </label>
          </div>
          <div className="modal-actions">
            <button type="submit">Fork 并创建自定义模板</button>
          </div>
        </form>
      </section>

      <section className="settings-panel">
        <h3>模板列表</h3>
        <div className="extension-list">
          {templates.map((template) => (
            <div className="extension-card" key={template.id}>
              <div className="extension-card-head">
                <strong>{template.name}</strong>
                <span className="extension-badge">
                  {template.kind === "custom" ? "自定义" : "内置只读"}
                </span>
                <span className="extension-badge">v{template.version}</span>
                {template.kind === "custom" ? (
                  <>
                    <button
                      type="button"
                      className="secondary icon-button"
                      onClick={() => startEditTemplate(template)}
                    >
                      编辑
                    </button>
                    <button
                      type="button"
                      className="secondary danger icon-button"
                      onClick={() => setPendingDeleteTemplate(template)}
                    >
                      删除
                    </button>
                  </>
                ) : null}
              </div>
              <p className="hint">{template.description}</p>
              <small className="hint">
                {template.id}
                {template.source_template_id ? ` · fork 自 ${template.source_template_id}` : ""}
              </small>
              {editingTemplateId === template.id ? (
                <div className="settings-form extension-form">
                  <label>
                    模板名称
                    <input value={editName} onChange={(event) => setEditName(event.target.value)} />
                  </label>
                  <label>
                    描述
                    <input
                      value={editDescription}
                      onChange={(event) => setEditDescription(event.target.value)}
                    />
                  </label>
                  <label>
                    系统提示词
                    <textarea
                      rows={5}
                      value={editPrompt}
                      onChange={(event) => setEditPrompt(event.target.value)}
                    />
                  </label>
                  <div className="modal-actions">
                    <button type="button" onClick={() => void handleSaveTemplate(template)}>
                      保存模板
                    </button>
                    <button
                      type="button"
                      className="secondary"
                      onClick={() => setEditingTemplateId(null)}
                    >
                      取消
                    </button>
                  </div>
                </div>
              ) : null}
            </div>
          ))}
        </div>
      </section>
      {pendingDeleteTemplate ? (
        <ConfirmDialog
          title="删除自定义模板"
          message={`确认删除自定义模板 ${pendingDeleteTemplate.name}？已基于该模板创建的 Agent 不会受影响。`}
          onCancel={() => setPendingDeleteTemplate(null)}
          onConfirm={() => {
            const target = pendingDeleteTemplate;
            setPendingDeleteTemplate(null);
            void handleDeleteTemplate(target);
          }}
        />
      ) : null}
    </div>
  );
}

export function ExtensionsPage({
  client,
  agent,
  section,
  onSectionChange,
  embedded = false,
}: ExtensionsPageProps): ReactElement {
  return (
    <div className="settings-page extensions-page">
      {embedded ? null : <h2>工具扩展 · {agent.name}</h2>}
      <div className="extension-tabs" role="tablist" aria-label="工具扩展分类">
        {(
          [
            ["skills", "Agent Skills"],
            ["subagents", "子智能体配置"],
            ["mcp", "MCP Server"],
            ["custom", "自定义工具"],
            ["templates", "模板与 Fork"],
          ] as Array<[ExtensionSection, string]>
        ).map(([value, label]) => (
          <button
            key={value}
            type="button"
            role="tab"
            aria-selected={section === value}
            className={`extension-tab extension-tab-${value}${
              section === value ? " active" : ""
            }`}
            onClick={() => onSectionChange(value)}
          >
            <span className="extension-tab-dot" aria-hidden="true" />
            {label}
          </button>
        ))}
      </div>
      {section === "skills" ? <SkillsSection client={client} agent={agent} /> : null}
      {section === "subagents" ? <SubagentsSection client={client} agent={agent} /> : null}
      {section === "mcp" ? <McpSection client={client} agent={agent} /> : null}
      {section === "custom" ? <CustomToolsSection client={client} agent={agent} /> : null}
      {section === "templates" ? (
        <TemplatesSection
          client={client}
          agent={agent}
          templates={useAppStore((state) => state.templates)}
          onTemplatesChanged={(next) => useAppStore.setState({ templates: next })}
        />
      ) : null}
    </div>
  );
}
