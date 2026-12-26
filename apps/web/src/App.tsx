import { useEffect, useState, type FormEvent, type ReactElement } from "react";

import { AlertModal } from "./AlertModal";
import { CreateAgentModal } from "./CreateAgentModal";
import { InitializationScreen } from "./InitializationScreen";
import { InteractionForm } from "./InteractionForm";
import { Modal } from "./Modal";
import { RenameSessionModal } from "./RenameSessionModal";
import { SettingsPage } from "./SettingsPage";
import { useAppStore } from "./store";

function displaySessionTitle(title: string): string {
  return title.trim() ? title : "新会话";
}

export function App(): ReactElement {
  const client = useAppStore((state) => state.client);
  const status = useAppStore((state) => state.status);
  const error = useAppStore((state) => state.error);
  const alertMessage = useAppStore((state) => state.alertMessage);
  const clearAlert = useAppStore((state) => state.clearAlert);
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
  const renameSession = useAppStore((state) => state.renameSession);
  const deleteSession = useAppStore((state) => state.deleteSession);
  const selectSession = useAppStore((state) => state.selectSession);
  const sendPrompt = useAppStore((state) => state.sendPrompt);
  const replyInteraction = useAppStore((state) => state.replyInteraction);

  const [baseUrl, setBaseUrl] = useState("http://127.0.0.1:20001");
  const [instanceId, setInstanceId] = useState("");
  const [token, setToken] = useState("");
  const [prompt, setPrompt] = useState("");
  const [initPhase, setInitPhase] = useState("正在启动本地运行时并读取实例信息...");
  const [bootstrapAttempt, setBootstrapAttempt] = useState(0);
  const [activeView, setActiveView] = useState<"agents" | "settings">("agents");
  const [showCreateAgent, setShowCreateAgent] = useState(false);
  const [renameSessionId, setRenameSessionId] = useState<string | null>(null);
  const [deleteSessionId, setDeleteSessionId] = useState<string | null>(null);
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
    const currentToken = token;
    setToken("");
    void connect({ baseUrl, instanceId, token: currentToken });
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
  const renameTarget = sessions.find((session) => session.id === renameSessionId);
  const deleteTarget = sessions.find((session) => session.id === deleteSessionId);
  const sessionsDisabled = !activeAgentId;

  return (
    <div className="studio-layout">
      <aside className="sidebar">
        <div className="brand">
          <h1>freestudio</h1>
          <small>{status}</small>
        </div>

        <nav className="sidebar-nav">
          <button
            type="button"
            className={activeView === "agents" ? "nav-button active" : "nav-button"}
            onClick={() => setActiveView("agents")}
          >
            智能体
          </button>
          <button
            type="button"
            className={activeView === "settings" ? "nav-button active" : "nav-button"}
            onClick={() => setActiveView("settings")}
          >
            设置
          </button>
          {window.freestudio?.openBrowser ? (
            <button
              type="button"
              className="nav-button"
              onClick={() => void window.freestudio?.openBrowser?.()}
            >
              浏览器
            </button>
          ) : null}
        </nav>

        {activeView === "agents" ? (
          <>
            <section className="sidebar-section">
              <h2>智能体管理</h2>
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
              <button type="button" onClick={() => setShowCreateAgent(true)}>
                创建 Agent
              </button>
            </section>

            <section className={sessionsDisabled ? "sidebar-section disabled" : "sidebar-section"}>
              <h2>会话管理</h2>
              <div className="session-list">
                {sessions.map((session) => (
                  <div key={session.id} className="session-row">
                    <button
                      type="button"
                      disabled={sessionsDisabled}
                      className={session.id === activeSessionId ? "list-item active" : "list-item"}
                      onClick={() => void selectSession(session.id)}
                    >
                      <span>{displaySessionTitle(session.title)}</span>
                      <small>{session.status}</small>
                    </button>
                    <div className="session-actions">
                      <button
                        type="button"
                        className="icon-button"
                        disabled={sessionsDisabled}
                        title="重命名会话"
                        onClick={() => setRenameSessionId(session.id)}
                      >
                        重命名
                      </button>
                      <button
                        type="button"
                        className="icon-button danger"
                        disabled={sessionsDisabled}
                        title="删除会话"
                        onClick={() => setDeleteSessionId(session.id)}
                      >
                        删除
                      </button>
                    </div>
                  </div>
                ))}
              </div>
              <button
                type="button"
                className="secondary"
                disabled={sessionsDisabled}
                onClick={() => void createSession()}
              >
                新建会话
              </button>
              {sessionsDisabled ? <p className="hint">请先选择或创建 Agent</p> : null}
            </section>
          </>
        ) : null}
      </aside>

      {activeView === "settings" ? (
        <main className="settings-main">
          <SettingsPage client={client} />
        </main>
      ) : (
        <main className="chat-panel">
          <header className="chat-header">
            <div>
              <strong>{activeAgent?.name ?? "未选择 Agent"}</strong>
              <span> / {activeSession ? displaySessionTitle(activeSession.title) : "未选择会话"}</span>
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
      )}

      {showCreateAgent ? (
        <CreateAgentModal
          templates={templates}
          onCancel={() => setShowCreateAgent(false)}
          onSubmit={(name, templateId) => {
            setShowCreateAgent(false);
            void createAgent(name, templateId);
          }}
        />
      ) : null}

      {renameTarget ? (
        <RenameSessionModal
          initialTitle={renameTarget.title}
          onCancel={() => setRenameSessionId(null)}
          onSubmit={(title) => {
            setRenameSessionId(null);
            void renameSession(renameTarget.id, title);
          }}
        />
      ) : null}

      {deleteTarget ? (
        <Modal title="删除会话" onClose={() => setDeleteSessionId(null)}>
          <p className="modal-message">
            确认删除会话“{displaySessionTitle(deleteTarget.title)}”吗？该操作不可恢复。
          </p>
          <div className="modal-actions">
            <button
              type="button"
              className="danger"
              onClick={() => {
                setDeleteSessionId(null);
                void deleteSession(deleteTarget.id);
              }}
            >
              删除
            </button>
            <button
              type="button"
              className="secondary"
              onClick={() => setDeleteSessionId(null)}
            >
              取消
            </button>
          </div>
        </Modal>
      ) : null}

      {alertMessage ? <AlertModal message={alertMessage} onClose={clearAlert} /> : null}
    </div>
  );
}
