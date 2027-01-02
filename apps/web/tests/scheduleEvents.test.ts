import type { RuntimeEvent } from "@freestudio/core";
import { describe, expect, it } from "vitest";

import { isScheduleEvent, scheduleEventLabel } from "../src/scheduleEvents";

function event(type: string, payload: Record<string, unknown> = {}): RuntimeEvent {
  return {
    id: `evt_${type}`,
    seq: 1,
    sessionId: "ses_1",
    runId: null,
    type,
    ts: "2026-12-31T20:00:00+08:00",
    payload,
    protocolVersion: 1,
  };
}

describe("schedule timeline events", () => {
  it("identifies schedule events and renders human-readable labels", () => {
    expect(isScheduleEvent(event("schedule.completed"))).toBe(true);
    expect(isScheduleEvent(event("run.completed"))).toBe(false);
    expect(scheduleEventLabel(event("schedule.completed"))).toBe("定时任务已完成");
    expect(scheduleEventLabel(event("schedule.paused"))).toBe("连续失败，定时任务已暂停");
    expect(scheduleEventLabel(event("schedule.skipped", { reason: "session_busy" }))).toBe(
      "定时任务已跳过（会话忙碌）",
    );
    expect(scheduleEventLabel(event("schedule.future"))).toBe("定时任务事件：schedule.future");
  });
});
