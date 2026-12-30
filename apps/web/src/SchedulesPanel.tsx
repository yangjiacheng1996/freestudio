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

function errorText(caught: unknown): string {
  return caught instanceof Error ? caught.message : String(caught);
}

export function SchedulesPanel({
  client,
  agents,
  activeAgentId,
  activeSessionId,
}: SchedulesPanelProps): ReactElement {
  const mainAgents = agents.filter((agent) => agent.type === "main");
  const [agentId, setAgentId] = useState(() => {
    const initial =
      mainAgents.find((agent) => agent.id === activeAgentId) ?? mainAgents[0];
    return initial?.id ?? "";
  });
  const [schedules, setSchedules] = useState<ScheduleApiModel[]>([]);
  const [sessions, setSessions] = useState<SessionApiModel[]>([]);
  const [sessionId, setSessionId] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<ScheduleApiModel | null>(null);
  const [parts, setParts] = useState<CronParts>(DEFAULT_PARTS);
  const [timezone, setTimezone] = useState(
    () => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
  );
  const [prompt, setPrompt] = useState("");
  const [enabled, setEnabled] = useState(true);
  const [preview, setPreview] = useState<string | null>(null);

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

  const loadSchedules = useCallback(async () => {
    if (!agentId) {
      setSchedules([]);
      setSessions([]);
      setSessionId("");
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [scheduleList, sessionList] = await Promise.all([
        client.listSchedules(agentId),
        client.listSessions(agentId),
      ]);
      setSchedules(scheduleList);
      const mainSessions = sessionList.filter((session) => !session.subagent_type);
      setSessions(mainSessions);
      setSessionId((current) => {
        if (current && mainSessions.some((session) => session.id === current)) {
          return current;
        }
        const active = mainSessions.find((session) => session.id === activeSessionId);
        return active?.id ?? mainSessions[0]?.id ?? "";
      });
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setLoading(false);
    }
  }, [activeSessionId, agentId, client]);

  useEffect(() => {
    void loadSchedules();
  }, [loadSchedules]);

  const cron = [parts.minute, parts.hour, parts.day, parts.month, parts.weekday].join(" ");

  function updatePart(key: keyof CronParts, value: string): void {
    setParts((current) => ({ ...current, [key]: value }));
  }

  function resetForm(): void {
    setEditing(null);
    setSessionId("");
    setSessions([]);
    setParts(DEFAULT_PARTS);
    setPrompt("");
    setEnabled(true);
    setPreview(null);
    setError(null);
  }

  function editSchedule(schedule: ScheduleApiModel): void {
    const nextParts = schedule.cron.trim().split(/\s+/);
    if (nextParts.length !== 5) {
      setError("当前任务的 cron 格式无法编辑，请重新输入");
      return;
    }
    setEditing(schedule);
    setSessionId(schedule.session_id);
    setParts({
      minute: nextParts[0] ?? DEFAULT_PARTS.minute,
      hour: nextParts[1] ?? DEFAULT_PARTS.hour,
      day: nextParts[2] ?? DEFAULT_PARTS.day,
      month: nextParts[3] ?? DEFAULT_PARTS.month,
      weekday: nextParts[4] ?? DEFAULT_PARTS.weekday,
    });
    setTimezone(schedule.timezone);
    setPrompt(schedule.prompt);
    setEnabled(schedule.enabled);
    setPreview(null);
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
      if (editing) {
        await client.updateSchedule(editing.id, {
          session_id: sessionId,
          cron,
          timezone: timezone || null,
          prompt,
          enabled,
        });
      } else {
        await client.createSchedule({
          agent_id: agentId,
          session_id: sessionId,
          cron,
          timezone: timezone || null,
          prompt,
          enabled,
        });
      }
      setMessage(editing ? "定时任务已更新" : "定时任务已创建");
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
      if (editing?.id === schedule.id) {
        resetForm();
      }
      await loadSchedules();
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  return (
    <section className="settings-panel schedules-panel">
      <h3>定时任务</h3>
      <div className="workspace-path-row">
        <label className="hint">
          主 Agent
          <select
            value={agentId}
            onChange={(event) => {
              setAgentId(event.target.value);
              resetForm();
            }}
          >
            {mainAgents.map((agent) => (
              <option key={agent.id} value={agent.id}>
                {agent.name}
              </option>
            ))}
          </select>
        </label>
        <label className="hint">
          主会话
          <select
            value={sessionId}
            onChange={(event) => setSessionId(event.target.value)}
          >
            {sessions.map((session) => (
              <option key={session.id} value={session.id}>
                {session.title || session.id}
              </option>
            ))}
          </select>
        </label>
        <button type="button" className="secondary" onClick={resetForm}>
          新建任务
        </button>
      </div>
      {mainAgents.length === 0 ? <p className="hint">请先创建 main Agent。</p> : null}
      {agentId && sessions.length === 0 ? (
        <p className="hint">请先为该 Agent 创建主会话，定时任务必须指定会话。</p>
      ) : null}
      {agentId ? (
        <>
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
              提示词
              <textarea
                value={prompt}
                onChange={(event) => setPrompt(event.target.value)}
                rows={3}
                required
              />
            </label>
            <label className="hint">
              <input
                type="checkbox"
                checked={enabled}
                onChange={(event) => setEnabled(event.target.checked)}
              />
              启用任务
            </label>
            <div className="modal-actions">
              <button type="button" className="secondary" onClick={() => void previewNext()}>
                预览下次触发
              </button>
              <button type="submit" disabled={saving || !sessionId}>
                {saving ? "保存中..." : editing ? "保存修改" : "创建定时任务"}
              </button>
              {editing ? (
                <button type="button" className="secondary" onClick={resetForm}>
                  取消编辑
                </button>
              ) : null}
            </div>
          </form>
          {preview ? <p className="settings-message">下次触发：{preview}</p> : null}
          <p className="hint">当前版本保存任务和预览；SCH-02 将接入 runtime 实际调度。</p>
          <div className="schedule-list">
            {loading ? <p className="hint">正在读取任务...</p> : null}
            {!loading && schedules.length === 0 ? <p className="hint">暂无定时任务</p> : null}
            {schedules.map((schedule) => (
              <div key={schedule.id} className="schedule-item">
                <strong>
                  {schedule.cron} · {schedule.timezone} · {sessions.find((session) => session.id === schedule.session_id)?.title ?? schedule.session_id}
                </strong>
                <p>{schedule.prompt}</p>
                <small>
                  下次：{schedule.next_run_at ?? "无"} · 状态：{schedule.last_status ?? "未运行"}
                </small>
                <div className="modal-actions">
                  <button type="button" className="secondary" onClick={() => editSchedule(schedule)}>
                    编辑
                  </button>
                  <button type="button" className="secondary" onClick={() => void toggle(schedule)}>
                    {schedule.enabled ? "停用" : "启用"}
                  </button>
                  <button type="button" className="danger" onClick={() => void remove(schedule)}>
                    删除
                  </button>
                </div>
              </div>
            ))}
          </div>
        </>
      ) : null}
      {message ? <p className="settings-message">{message}</p> : null}
      {error ? <p className="error">{error}</p> : null}
    </section>
  );
}
