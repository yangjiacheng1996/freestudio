import type {
  AgentApiModel,
  RuntimeClient,
  ScheduleApiModel,
  SessionApiModel,
} from "@freestudio/core";
import { useCallback, useEffect, useState, type FormEvent, type ReactElement } from "react";

interface SchedulesPanelProps {
  client: RuntimeClient;
  agents: AgentApiModel[];
  activeAgentId: string | null;
  activeSessionId: string | null;
}

type CronParts = {
  minute: string;
  hour: string;
  day: string;
  month: string;
  weekday: string;
};

const DEFAULT_PARTS: CronParts = {
  minute: "*/5",
  hour: "*",
  day: "*",
  month: "*",
  weekday: "*",
};

const NEW_SESSION = "__new__";

function errorText(caught: unknown): string {
  return caught instanceof Error ? caught.message : String(caught);
}

export function SchedulesPanel({
  client,
  agents,
  activeAgentId,
}: SchedulesPanelProps): ReactElement {
  const mainAgents = agents.filter((agent) => agent.type === "main");
  const [agentId, setAgentId] = useState(() => {
    const initial = mainAgents.find((agent) => agent.id === activeAgentId) ?? mainAgents[0];
    return initial?.id ?? "";
  });
  const [sessions, setSessions] = useState<SessionApiModel[]>([]);
  const [sessionId, setSessionId] = useState(NEW_SESSION);
  const [schedules, setSchedules] = useState<ScheduleApiModel[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [parts, setParts] = useState<CronParts>(DEFAULT_PARTS);
  const [timezone, setTimezone] = useState(
    () => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
  );
  const [prompt, setPrompt] = useState("");
  const [preview, setPreview] = useState<string | null>(null);
  const [overlapMode, setOverlapMode] = useState<"skip" | "queue">("skip");

  useEffect(() => {
    if (activeAgentId && agents.some((agent) => agent.id === activeAgentId && agent.type === "main")) {
      setAgentId(activeAgentId);
    }
  }, [activeAgentId, agents]);

  useEffect(() => {
    if (!agentId) {
      const first = agents.find((agent) => agent.type === "main");
      if (first) {
        setAgentId(first.id);
      }
    }
  }, [agentId, agents]);

  const loadSchedules = useCallback(async (background = false) => {
    if (!agentId) {
      setSchedules([]);
      setSessions([]);
      setSessionId(NEW_SESSION);
      setLoading(false);
      return;
    }
    if (!background) {
      setLoading(true);
    }
    setError(null);
    try {
      const [scheduleList, sessionList] = await Promise.all([
        client.listSchedules(agentId),
        client.listSessions(agentId),
      ]);
      setSchedules(scheduleList);
      const mainSessions = sessionList.filter((session) => !session.subagent_type);
      setSessions(mainSessions);
      setSessionId((current) =>
        current === NEW_SESSION || mainSessions.some((session) => session.id === current)
          ? current
          : NEW_SESSION,
      );
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      if (!background) {
        setLoading(false);
      }
    }
  }, [agentId, client]);

  useEffect(() => {
    void loadSchedules();
  }, [loadSchedules]);

  useEffect(() => {
    if (!agentId) {
      return;
    }
    const timer = window.setInterval(() => {
      void loadSchedules(true);
    }, 2000);
    return () => window.clearInterval(timer);
  }, [agentId, loadSchedules]);

  const cron = [parts.minute, parts.hour, parts.day, parts.month, parts.weekday].join(" ");

  function updatePart(key: keyof CronParts, value: string): void {
    setParts((current) => ({ ...current, [key]: value }));
  }

  function changeAgent(nextAgentId: string): void {
    setAgentId(nextAgentId);
    setSessionId(NEW_SESSION);
    setSessions([]);
    setParts(DEFAULT_PARTS);
    setPrompt("");
    setPreview(null);
    setOverlapMode("skip");
    setError(null);
  }

  function resetForm(): void {
    setSessionId(NEW_SESSION);
    setParts(DEFAULT_PARTS);
    setPrompt("");
    setPreview(null);
    setOverlapMode("skip");
    setError(null);
  }

  async function previewNext(): Promise<void> {
    setError(null);
    try {
      const result = await client.previewSchedule({ cron, timezone: timezone || null });
      setPreview(
        result.next_run_at
          ? new Date(result.next_run_at).toLocaleString()
          : "十年内没有可计算的触发时间",
      );
    } catch (caught) {
      setPreview(null);
      setError(errorText(caught));
    }
  }

  async function save(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (!agentId) {
      setError("请先选择一个 main Agent");
      return;
    }
    if (!sessionId) {
      setError("请先选择一个主会话");
      return;
    }
    setSaving(true);
    setMessage(null);
    setError(null);
    try {
      let targetSessionId = sessionId;
      if (sessionId === NEW_SESSION) {
        const created = await client.createSession(agentId, {
          title: `新建会话 · 定时任务 · ${new Date().toLocaleString("zh-CN", { hour12: false })}`,
        });
        targetSessionId = created.id;
      }
      await client.createSchedule({
        agent_id: agentId,
        session_id: targetSessionId,
        cron,
        timezone: timezone || null,
        prompt,
        enabled: true,
        overlap_mode: overlapMode,
      });
      setMessage(
        sessionId === NEW_SESSION
          ? "已新建主会话并创建定时任务（默认启用）"
          : "定时任务已创建并默认启用",
      );
      resetForm();
      await loadSchedules();
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setSaving(false);
    }
  }

  async function toggle(schedule: ScheduleApiModel): Promise<void> {
    setError(null);
    try {
      await client.updateSchedule(schedule.id, { enabled: !schedule.enabled });
      await loadSchedules();
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  async function remove(schedule: ScheduleApiModel): Promise<void> {
    if (!window.confirm(`确定删除定时任务“${schedule.prompt}”吗？`)) {
      return;
    }
    setError(null);
    try {
      await client.deleteSchedule(schedule.id, true);
      setMessage("定时任务已删除");
      await loadSchedules();
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  async function resolveMissed(
    schedule: ScheduleApiModel,
    action: "rerun_once" | "skip",
  ): Promise<void> {
    setError(null);
    setMessage(null);
    try {
      await client.resolveScheduleMissed(schedule.id, action);
      setMessage(action === "rerun_once" ? "已补跑一次" : "已跳过 missed 任务");
      await loadSchedules();
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  return (
    <section className="settings-panel schedules-panel">
      <h3>定时任务</h3>
      <div className="schedule-agent-grid">
        <label className="hint">
          主 Agent
          <select value={agentId} onChange={(event) => changeAgent(event.target.value)}>
            {mainAgents.map((agent) => (
              <option key={agent.id} value={agent.id}>
                {agent.name}
              </option>
            ))}
          </select>
        </label>
        <label className="hint">
          主会话
          <select value={sessionId} onChange={(event) => setSessionId(event.target.value)}>
            <option value={NEW_SESSION}>新建会话</option>
            {sessions.map((session) => (
              <option key={session.id} value={session.id}>
                {session.title || "新建会话（已有）"}
              </option>
            ))}
          </select>
        </label>
      </div>
      {mainAgents.length === 0 ? <p className="hint">请先创建 main Agent。</p> : null}
      {agentId && sessionId === NEW_SESSION ? (
        <p className="hint">选择“新建会话”时，创建任务会为该 main Agent 新建主会话并绑定其 ID。</p>
      ) : null}

      {agentId ? (
        <>
          <section className="schedule-create">
            <h4>新建定时任务</h4>
            <form className="settings-form" onSubmit={(event) => void save(event)}>
              <div className="cron-editor" aria-label="五段 cron 编辑器">
                {(["minute", "hour", "day", "month", "weekday"] as const).map((key) => (
                  <label key={key} className="hint">
                    {{
                      minute: "分钟",
                      hour: "小时",
                      day: "日期",
                      month: "月份",
                      weekday: "星期",
                    }[key]}
                    <input
                      value={parts[key]}
                      onChange={(event) => updatePart(key, event.target.value)}
                      aria-label={key}
                    />
                  </label>
                ))}
              </div>
              <p className="hint">cron：<code>{cron}</code>（分 时 日 月 星期）</p>
              <label className="hint">
                时区
                <input
                  value={timezone}
                  onChange={(event) => setTimezone(event.target.value)}
                  placeholder="系统本地时区"
                />
              </label>
              <label className="hint">
                重叠策略
                <select
                  value={overlapMode}
                  onChange={(event) => setOverlapMode(event.target.value as "skip" | "queue")}
                >
                  <option value="skip">跳过本次</option>
                  <option value="queue">排队等待</option>
                </select>
              </label>
              <label className="hint">
                提示词
                <textarea
                  value={prompt}
                  onChange={(event) => setPrompt(event.target.value)}
                  rows={3}
                  required
                />
              </label>
              <p className="hint">新任务默认启用；创建后可在“已有定时任务”中临时关闭。</p>
              <div className="modal-actions">
                <button type="button" className="secondary" onClick={() => void previewNext()}>
                  预览下次触发
                </button>
                <button type="submit" disabled={saving || !agentId || !sessionId}>
                  {saving ? "创建中..." : "创建定时任务"}
                </button>
              </div>
            </form>
            {preview ? <p className="settings-message">下次触发：{preview}</p> : null}
            <p className="hint">runtime 已接入实际调度，任务状态会定期刷新。</p>
          </section>

          <section className="schedule-existing">
            <h4>已有定时任务</h4>
            <div className="schedule-list">
              {loading ? <p className="hint">正在读取任务...</p> : null}
              {!loading && schedules.length === 0 ? <p className="hint">暂无定时任务</p> : null}
              {schedules.map((schedule) => {
                const sessionTitle = sessions.find(
                  (session) => session.id === schedule.session_id,
                )?.title;
                return (
                  <div key={schedule.id} className="schedule-item">
                    <strong>{schedule.cron} · {schedule.timezone}</strong>
                    <div className="schedule-metadata">
                      <p><span>Agent ID</span><code>{schedule.agent_id}</code></p>
                      <p>
                        <span>Session ID</span>
                        <code>
                          {sessionTitle ? `${schedule.session_id} · ${sessionTitle}` : schedule.session_id}
                        </code>
                      </p>
                      <p><span>Prompt</span><span>{schedule.prompt}</span></p>
                    </div>
                    <small>
                      下次：{schedule.next_run_at ?? "无"} · 状态：{schedule.last_status ?? "未运行"}
                    </small>
                    {schedule.last_error ? <small>错误：{schedule.last_error}</small> : null}
                    {schedule.missed ? (
                      <div className="modal-actions">
                        <button type="button" className="secondary" onClick={() => void resolveMissed(schedule, "rerun_once")}>
                          补跑一次
                        </button>
                        <button type="button" className="secondary" onClick={() => void resolveMissed(schedule, "skip")}>
                          跳过
                        </button>
                      </div>
                    ) : null}
                    <div className="modal-actions">
                      <button type="button" className="secondary" onClick={() => void toggle(schedule)}>
                        {schedule.enabled ? "关闭" : "启用"}
                      </button>
                      <button
                        type="button"
                        className="danger"
                        disabled={schedule.running}
                        onClick={() => void remove(schedule)}
                      >
                        删除
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        </>
      ) : null}
      {message ? <p className="settings-message">{message}</p> : null}
      {error ? <p className="error">{error}</p> : null}
    </section>
  );
}
