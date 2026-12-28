import type {
  AgentApiModel,
  AgentSkillsApiModel,
  AgentToolsApiModel,
  CustomToolApiModel,
  McpServerApiModel,
  RuntimeClient,
  TemplateApiModel,
} from "@freestudio/core";
import { useEffect, useState, type FormEvent, type ReactElement } from "react";

import { useAppStore } from "./store";

interface ExtensionsPageProps {
  client: RuntimeClient;
  agent: AgentApiModel;
}

type ExtensionSection = "skills" | "mcp" | "custom" | "templates";

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function parseJsonObject(raw: string, label: string): Record<string, unknown> {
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
  return parsed as Record<string, unknown>;
}

function parseStringMap(raw: string, label: string): Record<string, string> {
  const parsed = parseJsonObject(raw, label);
  const result: Record<string, string> = {};
  for (const [key, value] of Object.entries(parsed)) {
    if (typeof value !== "string") {
      throw new Error(`${label} 的值必须是字符串`);
    }
    result[key] = value;
  }
  return result;
}

function formatJson(value: unknown): string {
  return JSON.stringify(value ?? {}, null, 2);
}

function emptyMcpServer(): McpServerApiModel {
  return {
    name: "my_mcp",
    description: "",
    transport: "stdio",
    command: "",
    args: [],
    env: {},
    cwd: null,
    url: "",
    headers: {},
    timeout: 30,
    enabled: false,
  };
}

function emptyCustomTool(): CustomToolApiModel {
  return {
    name: "my_tool",
    description: "自定义工具描述",
    kind: "python",
    enabled: true,
    trusted: false,
    input_schema: {
      type: "object",
      properties: { text: { type: "string", description: "输入文本" } },
      required: ["text"],
    },
    http: null,
    python: {
      function: "run",
      code: "def run(args):\n    return str(args.get('text', ''))\n",
      timeout: 15,
    },
  };
}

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
  const [pack, setPack] = useState("custom");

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

  function togglePack(packName: string, checked: boolean): void {
    if (!data) {
      return;
    }
    const packInfo = data.packs.find((item) => item.name === packName);
    if (!packInfo) {
      return;
    }
    const next = new Set(data.enabled);
    for (const skillName of packInfo.skills) {
      if (checked) {
        next.add(skillName);
      } else {
        next.delete(skillName);
      }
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
        pack: pack.trim() || "custom",
        enabled: true,
      });
      setData(result);
      setName("");
      setDescription("");
      setBody("");
      setMessage("技能已保存并启用，下一次运行安全生效");
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  async function handleDelete(skillName: string): Promise<void> {
    if (!window.confirm(`确认删除技能 ${skillName}？该操作只影响当前 Agent。`)) {
      return;
    }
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
        每个 Agent 拥有独立技能目录：<code>{data.skills_dir}</code>
        。启用/禁用只修改配置，不会删除技能文件；切换技能包不会影响其他技能。
      </p>
      {message ? <p className="settings-message">{message}</p> : null}
      {error ? <p className="error">{error}</p> : null}
      <section className="settings-panel">
        <h3>技能包（切换启用）</h3>
        {data.packs.length === 0 ? <p className="hint">暂无技能包。</p> : null}
        <div className="extension-chip-list">
          {data.packs.map((packInfo) => (
            <label className="checkbox-option extension-chip" key={packInfo.name}>
              <input
                type="checkbox"
                checked={packInfo.total > 0 && packInfo.enabled === packInfo.total}
                onChange={(event) => togglePack(packInfo.name, event.target.checked)}
              />
              <span>
                {packInfo.name}（{packInfo.enabled}/{packInfo.total}）
              </span>
            </label>
          ))}
        </div>
      </section>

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
                <span className="extension-badge">{skill.pack}</span>
                <button
                  type="button"
                  className="secondary danger icon-button"
                  onClick={() => void handleDelete(skill.name)}
                >
                  删除
                </button>
              </div>
              {skill.valid ? (
                <p className="hint">{skill.description}</p>
              ) : (
                <p className="error">校验失败：{skill.error}</p>
              )}
              <small className="hint">{skill.path}</small>
            </div>
          ))}
          {data.skills.length === 0 ? <p className="hint">暂无技能。</p> : null}
        </div>
      </section>

      <section className="settings-panel">
        <h3>新增 / 更新技能</h3>
        <form className="settings-form" onSubmit={(event) => void handleCreate(event)}>
          <div className="form-row">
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
              技能包
              <input
                required
                value={pack}
                onChange={(event) => setPack(event.target.value)}
                placeholder="custom"
              />
            </label>
          </div>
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
          <div className="modal-actions">
            <button type="submit">保存技能</button>
          </div>
        </form>
      </section>
    </div>
  );
}

function McpSection({
  client,
  agent,
  servers,
  setServers,
  saveTools,
  saving,
}: {
  client: RuntimeClient;
  agent: AgentApiModel;
  servers: McpServerApiModel[];
  setServers: (next: McpServerApiModel[]) => void;
  saveTools: () => Promise<boolean>;
  saving: boolean;
}): ReactElement {
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [mapText, setMapText] = useState<Record<string, string>>({});

  function mapValue(index: number, field: "env" | "headers", map: Record<string, string>): string {
    const key = `${index}-${field}`;
    return mapText[key] ?? formatJson(map);
  }

  function handleMapChange(
    index: number,
    field: "env" | "headers",
    raw: string,
  ): void {
    const key = `${index}-${field}`;
    setMapText((current) => ({ ...current, [key]: raw }));
    try {
      const parsed = parseStringMap(raw, field);
      updateServer(index, { [field]: parsed } as Partial<McpServerApiModel>);
      setError(null);
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  function updateServer(index: number, patch: Partial<McpServerApiModel>): void {
    setServers(servers.map((server, idx) => (idx === index ? { ...server, ...patch } : server)));
  }

  async function handleTest(serverName: string): Promise<void> {
    setMessage(null);
    setError(null);
    try {
      const saved = await saveTools();
      if (!saved) {
        return;
      }
      const result = await client.testAgentMcp(agent.id, serverName);
      if (result.ok) {
        setMessage(
          `MCP ${result.server} 连接成功（${result.latency_ms}ms）：${result.tools.join(", ") || "无工具"}`,
        );
      } else {
        setError(`MCP ${result.server} 连接失败：${result.message}`);
      }
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  return (
    <div className="extension-section">
      <p className="hint">
        MCP 配置保存在 Agent 私有 <code>tools.json</code>，默认示例服务器保持禁用；
        外部 MCP 工具默认按 <code>action=&lt;server&gt;_&lt;tool&gt;</code>、<code>resource=*</code>、<code>ask</code>
        纳入权限引擎。headers/env 值会加密落盘，界面仅显示掩码。
      </p>
      {message ? <p className="settings-message">{message}</p> : null}
      {error ? <p className="error">{error}</p> : null}
      <section className="settings-panel">
        <div className="extension-panel-head">
          <h3>MCP Servers</h3>
          <button
            type="button"
            onClick={() => setServers([...servers, emptyMcpServer()])}
          >
            添加 MCP Server
          </button>
        </div>
        <div className="extension-list">
          {servers.map((server, index) => (
            <details className="model-accordion" key={`${server.name}-${index}`}>
              <summary>
                <strong>{server.name || "未命名 MCP"}</strong>
                <span className="extension-badge">{server.transport}</span>
                <span className={`extension-state ${server.enabled ? "enabled" : ""}`}>
                  {server.enabled ? "已启用" : "已禁用"}
                </span>
              </summary>
              <div className="settings-form extension-form">
                <div className="form-row">
                  <label>
                    名称
                    <input
                      value={server.name}
                      onChange={(event) => updateServer(index, { name: event.target.value })}
                    />
                  </label>
                  <label>
                    传输方式
                    <select
                      value={server.transport}
                      onChange={(event) =>
                        updateServer(index, {
                          transport: event.target.value === "http" ? "http" : "stdio",
                        })
                      }
                    >
                      <option value="stdio">stdio</option>
                      <option value="http">HTTP / SSE</option>
                    </select>
                  </label>
                  <label>
                    超时（秒）
                    <input
                      type="number"
                      min={1}
                      max={300}
                      value={server.timeout}
                      onChange={(event) =>
                        updateServer(index, { timeout: Number(event.target.value) || 30 })
                      }
                    />
                  </label>
                </div>
                <label>
                  描述
                  <input
                    value={server.description}
                    onChange={(event) => updateServer(index, { description: event.target.value })}
                  />
                </label>
                {server.transport === "stdio" ? (
                  <>
                    <label>
                      启动命令 command
                      <input
                        value={server.command}
                        onChange={(event) => updateServer(index, { command: event.target.value })}
                        placeholder="npx 或 python"
                      />
                    </label>
                    <label>
                      参数 args（每行一个，或用空格分隔的字符串数组 JSON）
                      <textarea
                        rows={2}
                        value={server.args.join("\n")}
                        onChange={(event) =>
                          updateServer(index, {
                            args: event.target.value
                              .split("\n")
                              .map((line) => line.trim())
                              .filter(Boolean),
                          })
                        }
                      />
                    </label>
                    <label>
                      工作目录 cwd（可选）
                      <input
                        value={server.cwd ?? ""}
                        onChange={(event) =>
                          updateServer(index, { cwd: event.target.value || null })
                        }
                      />
                    </label>
                    <label>
                      环境变量 env（JSON，值显示为掩码）
                      <textarea
                        rows={3}
                        value={mapValue(index, "env", server.env)}
                        onChange={(event) =>
                          handleMapChange(index, "env", event.target.value)
                        }
                      />
                    </label>
                  </>
                ) : (
                  <>
                    <label>
                      URL
                      <input
                        value={server.url}
                        onChange={(event) => updateServer(index, { url: event.target.value })}
                        placeholder="https://example.com/mcp"
                      />
                    </label>
                    <label>
                      请求头 headers（JSON，值显示为掩码）
                      <textarea
                        rows={3}
                        value={mapValue(index, "headers", server.headers)}
                        onChange={(event) =>
                          handleMapChange(index, "headers", event.target.value)
                        }
                      />
                    </label>
                  </>
                )}
                <div className="inline-options">
                  <label className="checkbox-option">
                    <input
                      type="checkbox"
                      checked={server.enabled}
                      onChange={(event) =>
                        updateServer(index, { enabled: event.target.checked })
                      }
                    />
                    <span>启用（默认禁用；启用后工具调用仍需权限审批）</span>
                  </label>
                </div>
                <div className="modal-actions">
                  <button
                    type="button"
                    className="secondary"
                    disabled={saving}
                    onClick={() => void handleTest(server.name)}
                  >
                    保存并测试连接
                  </button>
                  <button
                    type="button"
                    className="secondary danger"
                    onClick={() => setServers(servers.filter((_item, idx) => idx !== index))}
                  >
                    删除该 Server
                  </button>
                </div>
              </div>
            </details>
          ))}
          {servers.length === 0 ? <p className="hint">暂无 MCP Server 配置。</p> : null}
        </div>
      </section>
    </div>
  );
}

function CustomToolsSection({
  tools,
  setTools,
}: {
  tools: CustomToolApiModel[];
  setTools: (next: CustomToolApiModel[]) => void;
}): ReactElement {
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [schemaText, setSchemaText] = useState<Record<number, string>>({});
  const [httpHeadersText, setHttpHeadersText] = useState<Record<number, string>>({});

  function updateTool(index: number, patch: Partial<CustomToolApiModel>): void {
    setTools(tools.map((tool, idx) => (idx === index ? { ...tool, ...patch } : tool)));
  }

  function schemaValue(index: number, tool: CustomToolApiModel): string {
    return schemaText[index] ?? formatJson(tool.input_schema);
  }

  function headersValue(index: number, headers: Record<string, string>): string {
    return httpHeadersText[index] ?? formatJson(headers);
  }

  async function handlePromote(index: number): Promise<void> {
    const tool = tools[index];
    if (!tool) {
      return;
    }
    if (
      !window.confirm(
        `确认将自定义工具 ${tool.name} 晋升为可信？晋升后它在独立子进程中不再启用沙箱限制（需要重新保存）。`,
      )
    ) {
      return;
    }
    updateTool(index, { trusted: true });
    setMessage("已标记为可信，请点击“保存工具配置”生效；权限审批规则仍独立生效。");
  }


  return (
    <div className="extension-section">
      <p className="hint">
        自定义工具支持声明式 HTTP 工具与声明式 Python 函数。Python 工具默认在独立子进程沙箱（临时目录、最小环境、无网络/无外部写入、超时）中运行；可信晋升后才允许访问工作区等资源，但仍不会自动绕过权限审批。
      </p>
      {message ? <p className="settings-message">{message}</p> : null}
      {error ? <p className="error">{error}</p> : null}
      <section className="settings-panel">
        <div className="extension-panel-head">
          <h3>自定义工具</h3>
          <button type="button" onClick={() => setTools([...tools, emptyCustomTool()])}>
            添加自定义工具
          </button>
        </div>
        <div className="extension-list">
          {tools.map((tool, index) => (
            <details className="model-accordion" key={`${tool.name}-${index}`}>
              <summary>
                <strong>{tool.name || "未命名工具"}</strong>
                <span className="extension-badge">{tool.kind}</span>
                <span className="extension-badge">
                  {tool.trusted ? "可信" : "沙箱"}
                </span>
                <span className={`extension-state ${tool.enabled ? "enabled" : ""}`}>
                  {tool.enabled ? "已启用" : "已禁用"}
                </span>
              </summary>
              <div className="settings-form extension-form">
                <div className="form-row">
                  <label>
                    名称
                    <input
                      value={tool.name}
                      onChange={(event) => updateTool(index, { name: event.target.value })}
                    />
                  </label>
                  <label>
                    类型
                    <select
                      value={tool.kind}
                      onChange={(event) => {
                        const nextKind = event.target.value === "http" ? "http" : "python";
                        updateTool(index, {
                          kind: nextKind,
                          http:
                            nextKind === "http"
                              ? (tool.http ?? {
                                  method: "POST",
                                  url: "",
                                  headers: {},
                                  timeout: 20,
                                })
                              : null,
                          python:
                            nextKind === "python"
                              ? (tool.python ?? { function: "run", code: "", timeout: 15 })
                              : null,
                        });
                      }}
                    >
                      <option value="python">Python 函数</option>
                      <option value="http">声明式 HTTP</option>
                    </select>
                  </label>
                </div>
                <label>
                  描述
                  <input
                    value={tool.description}
                    onChange={(event) => updateTool(index, { description: event.target.value })}
                  />
                </label>
                <label>
                  参数 JSON Schema
                  <textarea
                    rows={4}
                    value={schemaValue(index, tool)}
                    onChange={(event) => {
                      const raw = event.target.value;
                      setSchemaText((current) => ({ ...current, [index]: raw }));
                      try {
                        const parsed = parseJsonObject(raw, "参数 Schema");
                        updateTool(index, { input_schema: parsed });
                        setError(null);
                      } catch (caught) {
                        setError(errorText(caught));
                      }
                    }}
                  />
                </label>
                {tool.kind === "http" && tool.http ? (
                  <>
                    <div className="form-row">
                      <label>
                        方法
                        <select
                          value={tool.http.method}
                          onChange={(event) =>
                            updateTool(index, {
                              http: {
                                ...tool.http!,
                                method: event.target.value as
                                  | "GET"
                                  | "POST"
                                  | "PUT"
                                  | "PATCH"
                                  | "DELETE",
                              },
                            })
                          }
                        >
                          {["GET", "POST", "PUT", "PATCH", "DELETE"].map((method) => (
                            <option key={method} value={method}>
                              {method}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label>
                        超时（秒）
                        <input
                          type="number"
                          min={1}
                          max={120}
                          value={tool.http.timeout}
                          onChange={(event) =>
                            updateTool(index, {
                              http: {
                                ...tool.http!,
                                timeout: Number(event.target.value) || 20,
                              },
                            })
                          }
                        />
                      </label>
                    </div>
                    <label>
                      URL
                      <input
                        value={tool.http.url}
                        onChange={(event) =>
                          updateTool(index, {
                            http: { ...tool.http!, url: event.target.value },
                          })
                        }
                        placeholder="https://api.example.com/tool"
                      />
                    </label>
                    <label>
                      请求头 headers（JSON，值显示为掩码）
                      <textarea
                        rows={3}
                        value={headersValue(index, tool.http.headers)}
                        onChange={(event) => {
                          const raw = event.target.value;
                          setHttpHeadersText((current) => ({ ...current, [index]: raw }));
                          try {
                            const parsed = parseStringMap(raw, "headers");
                            updateTool(index, {
                              http: {
                                ...tool.http!,
                                headers: parsed,
                              },
                            });
                            setError(null);
                          } catch (caught) {
                            setError(errorText(caught));
                          }
                        }}
                      />
                    </label>
                  </>
                ) : null}
                {tool.kind === "python" && tool.python ? (
                  <>
                    <div className="form-row">
                      <label>
                        函数名
                        <input
                          value={tool.python.function}
                          onChange={(event) =>
                            updateTool(index, {
                              python: { ...tool.python!, function: event.target.value },
                            })
                          }
                        />
                      </label>
                      <label>
                        超时（秒）
                        <input
                          type="number"
                          min={1}
                          max={120}
                          value={tool.python.timeout}
                          onChange={(event) =>
                            updateTool(index, {
                              python: {
                                ...tool.python!,
                                timeout: Number(event.target.value) || 15,
                              },
                            })
                          }
                        />
                      </label>
                    </div>
                    <label>
                      Python 代码（定义 function(args: dict) -&gt; str | JSON 可序列化对象）
                      <textarea
                        rows={8}
                        spellCheck={false}
                        value={tool.python.code}
                        onChange={(event) =>
                          updateTool(index, {
                            python: { ...tool.python!, code: event.target.value },
                          })
                        }
                      />
                    </label>
                  </>
                ) : null}
                <div className="inline-options">
                  <label className="checkbox-option">
                    <input
                      type="checkbox"
                      checked={tool.enabled}
                      onChange={(event) =>
                        updateTool(index, { enabled: event.target.checked })
                      }
                    />
                    <span>启用</span>
                  </label>
                  <label className="checkbox-option">
                    <input
                      type="checkbox"
                      checked={tool.trusted}
                      onChange={(event) =>
                        updateTool(index, { trusted: event.target.checked })
                      }
                    />
                    <span>可信（允许访问工作区资源，仍在独立子进程运行）</span>
                  </label>
                  {!tool.trusted ? (
                    <button
                      type="button"
                      className="secondary icon-button"
                      onClick={() => void handlePromote(index)}
                    >
                      晋升可信
                    </button>
                  ) : null}
                </div>
                <div className="modal-actions">
                  <button
                    type="button"
                    className="secondary danger"
                    onClick={() => setTools(tools.filter((_item, idx) => idx !== index))}
                  >
                    删除该工具
                  </button>
                </div>
              </div>
            </details>
          ))}
          {tools.length === 0 ? <p className="hint">暂无自定义工具。</p> : null}
        </div>
      </section>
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
    if (!window.confirm(`确认删除自定义模板 ${template.name}？`)) {
      return;
    }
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
                      onClick={() => void handleDeleteTemplate(template)}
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
    </div>
  );
}

export function ExtensionsPage({ client, agent }: ExtensionsPageProps): ReactElement {
  const templates = useAppStore((state) => state.templates);
  const [section, setSection] = useState<ExtensionSection>("skills");
  const [toolsData, setToolsData] = useState<AgentToolsApiModel | null>(null);
  const [servers, setServers] = useState<McpServerApiModel[]>([]);
  const [customTools, setCustomTools] = useState<CustomToolApiModel[]>([]);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setToolsData(null);
    setError(null);
    void (async () => {
      try {
        const result = await client.getAgentTools(agent.id);
        if (!cancelled) {
          setToolsData(result);
          setServers(result.mcp_servers);
          setCustomTools(result.custom_tools);
        }
      } catch (caught) {
        if (!cancelled) {
          setError(errorText(caught));
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [agent.id, client]);

  async function saveTools(): Promise<boolean> {
    if (!toolsData) {
      return false;
    }
    setSaving(true);
    setMessage(null);
    setError(null);
    try {
      const result = await client.updateAgentTools(agent.id, {
        mcp_servers: servers,
        custom_tools: customTools,
      });
      setToolsData(result);
      setServers(result.mcp_servers);
      setCustomTools(result.custom_tools);
      setMessage("工具扩展配置已保存，下一次运行安全生效");
      return true;
    } catch (caught) {
      setError(errorText(caught));
      return false;
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="settings-page extensions-page">
      <h2>工具扩展 · {agent.name}</h2>
      <div className="extension-tabs" role="tablist" aria-label="工具扩展分类">
        {(
          [
            ["skills", "Agent Skills"],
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
            className={section === value ? "preset-tab active" : "preset-tab"}
            onClick={() => setSection(value)}
          >
            {label}
          </button>
        ))}
      </div>
      {message ? <p className="settings-message">{message}</p> : null}
      {error ? <p className="error">{error}</p> : null}
      {section === "skills" ? <SkillsSection client={client} agent={agent} /> : null}
      {section === "mcp" || section === "custom" ? (
        !toolsData ? (
          <p className="hint">正在加载工具配置...</p>
        ) : (
          <>
            <div className="extension-tools-bar">
              <span className="hint">
                配置文件：<code>{toolsData.config_path}</code>
              </span>
              <button type="button" disabled={saving} onClick={() => void saveTools()}>
                {saving ? "保存中..." : "保存工具配置"}
              </button>
            </div>
            {section === "mcp" ? (
              <McpSection
                client={client}
                agent={agent}
                servers={servers}
                setServers={setServers}
                saveTools={saveTools}
                saving={saving}
              />
            ) : (
              <CustomToolsSection tools={customTools} setTools={setCustomTools} />
            )}
            <datalist id="builtin-tools-list">
              {toolsData.builtin_tools.map((name) => (
                <option key={name} value={name} />
              ))}
            </datalist>
          </>
        )
      ) : null}
      {section === "templates" ? (
        <TemplatesSection
          client={client}
          agent={agent}
          templates={templates}
          onTemplatesChanged={(next) => useAppStore.setState({ templates: next })}
        />
      ) : null}
    </div>
  );
}
