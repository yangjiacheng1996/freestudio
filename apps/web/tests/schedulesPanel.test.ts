import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

describe("schedules panel", () => {
  it("provides main-agent scheduling and cron preview controls", () => {
    const app = readFileSync(new URL("../src/App.tsx", import.meta.url), "utf8");
    const panel = readFileSync(new URL("../src/SchedulesPanel.tsx", import.meta.url), "utf8");
    expect(app).toContain("定时任务");
    expect(app).toContain("<SchedulesPanel");
    expect(panel).toContain('agent.type === "main"');
    expect(panel).toContain("session_id: targetSessionId");
    expect(panel).toContain("主会话");
    expect(panel).toContain(">新建会话<");
    expect(panel).toContain("client.createSession(agentId");
    expect(panel).toContain("新建定时任务");
    expect(panel).toContain("已有定时任务");
    expect(panel).toContain("schedule-agent-grid");
    expect(panel).not.toContain("editSchedule");
    expect(panel).not.toContain('type="checkbox"');
    expect(panel).toContain("client.previewSchedule");
    expect(panel).toContain("client.createSchedule");
    expect(panel).toContain("client.updateSchedule");
    expect(panel).toContain("client.deleteSchedule(schedule.id, true)");
    expect(panel).toContain("client.resolveScheduleMissed");
    expect(panel).toContain("overlap_mode: overlapMode");
    expect(panel).toContain("补跑一次");
    expect(panel).toContain("schedule.missed");
    expect(panel).toContain('["minute", "hour", "day", "month", "weekday"]');
    expect(panel).toContain("runtime 已接入实际调度");
    expect(panel).not.toContain("SCH-02 将接入 runtime 实际调度");
    expect(panel).toContain("setInterval");
    expect(panel).toContain("loadSchedules(true)");
  });
});
