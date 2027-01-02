import type { RuntimeEvent } from "@freestudio/core";

const LABELS: Record<string, string> = {
  "schedule.completed": "定时任务已完成",
  "schedule.failed": "定时任务失败",
  "schedule.paused": "连续失败，定时任务已暂停",
  "schedule.missed": "定时任务错过触发",
  "schedule.skipped": "定时任务已跳过",
  "schedule.queued": "定时任务已排队",
  "schedule.interrupted": "定时任务已中断",
  "schedule.cancelled": "定时任务已取消",
};

export function isScheduleEvent(event: RuntimeEvent): boolean {
  return event.type.startsWith("schedule.");
}

export function scheduleEventLabel(event: RuntimeEvent): string {
  if (event.type === "schedule.skipped" && event.payload.reason === "session_busy") {
    return "定时任务已跳过（会话忙碌）";
  }
  return LABELS[event.type] ?? `定时任务事件：${event.type}`;
}
