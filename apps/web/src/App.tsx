import { useEffect, useState, type FormEvent, type ReactElement } from "react";

import { InitializationScreen } from "./InitializationScreen";
import { InteractionForm } from "./InteractionForm";
import { useAppStore } from "./store";

export function App(): ReactElement {
  const client = useAppStore((state) => state.client);
  const status = useAppStore((state) => state.status);
  const error = useAppStore((state) => state.error);
  const templates = useAppStore((state) => state.templates);
  const agents = useAppStore((state) => state.agents);
  const sessions = useAppStore((state) => state.sessions);
  const activeAgentId = useAppStore((state) => state.activeAgentId);
  const activeSessionId = useAppStore((state) => state.activeSessionId);
  const messages = useAppStore((state) => state.messages);
  const interactions = useAppStore((state) => state.interactions);
  const sending = useAppStore((state) => state.sending);
  const connect = useAppStore((state) => state.connect);
  const selectAgent = useAppStore((state) => state.selectAgent);
  const createAgent = useAppStore((state) => state.createAgent);
  const createSession = useAppStore((state) => state.createSession);
  const selectSession = useAppStore((state) => state.selectSession);
  const sendPrompt = useAppStore((state) => state.sendPrompt);
  const replyInteraction = useAppStore((state) => state.replyInteraction);

  const [baseUrl, setBaseUrl] = useState("http://127.0.0.1:20001");
  const [instanceId, setInstanceId] = useState("");
  const [token, setToken] = useState("");
  const [agentName, setAgentName] = useState("");
  const [templateId, setTemplateId] = useState("code");
  const [prompt, setPrompt] = useState("");
  const [initPhase, setInitPhase] = useState("正在启动本地运行时并读取实例信息...");
  const [bootstrapAttempt, setBootstrapAttempt] = useState(0);
  const bridgeAvailable = Boolean(window.freestudio?.getConnection);

  useEffect(() => {
    const bridge = window.freestudio;
    if (!bridge?.getConnection) {
      return;
    }
    let cancelled = false;
    setInitPhase("正在启动本地运行时并读取实例信息...");
    void (async () => {
      try {
        const connection = await bridge.getConnection();
        if (cancelled) {
          return;
        }
        setInitPhase("正在校验实例身份并加载智能体与模板...");
        await connect(connection);
      } catch (caught) {
        if (!cancelled) {
          useAppStore.setState({
            error: caught instanceof Error ? caught.message : String(caught),
          });
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [connect, bootstrapAttempt]);

  function handleManualConnect(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    setToken("");
    void connect({ baseUrl, instanceId, token });
  }

  function handleCreateAgent(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    const name = agentName.trim();
    if (!name) {
      return;
    }
    setAgentName("");
    void createAgent(name, templateId);
  }

  function handleCreateSession(): void {
    void createSession();
  }

  function handleSendPrompt(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    const content = prompt.trim();
    if (!content) {
      return;
    }
    setPrompt("");
    void sendPrompt(content);
  }

  if (!client && bridgeAvailable) {
    return (
      <InitializationScreen
        phase={initPhase}
        error={error}
        onRetry={() => {
          useAppStore.setState({ error: null, status: "正在重新初始化..." });
          setInitPhase("正在重新启动本地运行时...");
          setBootstrapAttempt((attempt) => attempt + 1);
        }}
      />
    );
  }

  if (!client) {
    return (
      <div className="app">
        <header>
          <h1>freestudio</h1>
          <span>{status}</span>
        </header>
        <form className="connection-form" onSubmit={handleManualConnect}>
          <h2>连接本地 Runtime</h2>
          <label>
            Base URL
            <input value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} required />
          </label>
          <label>
            Instance UUID
            <input
              value={instanceId}
              onChange={(event) => setInstanceId(event.target.value)}
              required
            />
          </label>
          <label>
            Token
            <input
              type="password"
              value={token}
              onChange={(event) => setToken(event.target.value)}
              required
            />
          </label>
          {error ? <p className="error">{error}</p> : null}
          <button type="submit">连接并验证</button>
        </form>
      </div>
    );
  }

  const activeAgent = agents.find((agent) => agent.id === activeAgentId);
  const activeSession = sessions.find((session) => session.id === activeSessionId);

  return (
    <div className="studio-layout">
      <aside className="sidebar">
        <div className="brand">
          <h1>freestudio</h1>
          <small>{status}</small>
        </div>
        <section className="sidebar-section">
          <h2>智能体</h2>
          <div className="agent-list">
            {agents.map((agent) => (
              <button
                key={agent.id}
                type="button"
                className={agent.id === activeAgentId ? "list-item active" : "list-item"}
                onClick={() => void selectAgent(agent.id)}
              >
                <span>{agent.name}</span>
                <small>{agent.template_id}</small>
              </button>
            ))}
            {agents.length === 0 ? <p className="hint">暂无 Agent，请先创建。</p> : null}
          </div>
          <form className="mini-form" onSubmit={handleCreateAgent}>
            <input
              placeholder="新 Agent 名称"
              value={agentName}
              onChange={(event) => setAgentName(event.target.value)}
            />
            <select value={templateId} onChange={(event) => setTemplateId(event.target.value)}>
              {templates.map((template) => (
                <option key={template.id} value={template.id}>
                  {template.name}
                </option>
              ))}
            </select>
            <button type="submit">创建 Agent</button>
          </form>
        </section>
        <section className="sidebar-section">
          <h2>会话</h2>
          <div className="session-list">
            {sessions.map((session) => (
              <button
                key={session.id}
                type="button"
                className={session.id === activeSessionId ? "list-item active" : "list-item"}
                onClick={() => void selectSession(session.id)}
              >
                <span>{session.title}</span>
                <small>{session.status}</small>
              </button>
            ))}
          </div>
          <button type="button" className="secondary" onClick={handleCreateSession}>
            新建会话
          </button>
        </section>
      </aside>

      <main className="chat-panel">
        <header className="chat-header">
          <div>
            <strong>{activeAgent?.name ?? "未选择 Agent"}</strong>
            <span> / {activeSession?.title ?? "未选择会话"}</span>
          </div>
          {error ? <span className="error">{error}</span> : null}
        </header>

        <section className="message-list">
          {messages.length === 0 ? <p className="hint">发送一条消息开始对话。</p> : null}
          {messages.map((message) => {
            const text = message.content.text ?? JSON.stringify(message.content);
            return (
              <article key={message.id} className={`message ${message.role}`}>
                <div className="message-role">{message.role}</div>
                <div className="message-content">{text}</div>
              </article>
            );
          })}
        </section>

        {interactions.map((interaction) => (
          <InteractionForm
            key={interaction.id}
            interaction={interaction}
            disabled={sending}
            onSubmit={(reply) => void replyInteraction(interaction.id, reply)}
            onCancel={(reply) => void replyInteraction(interaction.id, reply)}
          />
        ))}

        <form className="composer" onSubmit={handleSendPrompt}>
          <textarea
            rows={3}
            placeholder="输入消息..."
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
            disabled={!activeSessionId || sending}
          />
          <button type="submit" disabled={!activeSessionId || sending}>
            {sending ? "执行中..." : "发送"}
          </button>
        </form>
      </main>
    </div>
  );
}
