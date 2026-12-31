export interface ScheduleEvent {
  cursor: number;
  type: string;
  payload: Record<string, unknown>;
}

export interface RuntimeConnection {
  baseUrl: string;
  instanceId: string;
  token: string;
}

export interface NotificationText {
  title: string;
  body: string;
}

const LABELS: Record<string, string> = {
  "schedule.completed": "定时任务已完成",
  "schedule.failed": "定时任务失败，请查看会话",
  "schedule.paused": "连续失败，定时任务已暂停",
  "schedule.missed": "定时任务错过触发",
  "schedule.skipped": "定时任务已跳过",
  "schedule.queued": "定时任务已排队",
  "schedule.interrupted": "定时任务已中断",
  "schedule.cancelled": "定时任务已取消",
};

export function parseEventBlock(block: string): ScheduleEvent | null {
  let cursor = 0;
  let eventType = "";
  const dataLines: string[] = [];
  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith("id:")) {
      cursor = Number(line.slice(3).trim());
    } else if (line.startsWith("event:")) {
      eventType = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trim());
    }
  }
  if (!Number.isInteger(cursor) || cursor <= 0 || !eventType || dataLines.length === 0) {
    return null;
  }
  try {
    const payload: unknown = JSON.parse(dataLines.join("\n"));
    if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
      return null;
    }
    return { cursor, type: eventType, payload: payload as Record<string, unknown> };
  } catch {
    return null;
  }
}

export function notificationForEvent(event: ScheduleEvent): NotificationText | null {
  const body = LABELS[event.type];
  return body ? { title: "freestudio 定时任务", body } : null;
}

function headers(connection: RuntimeConnection, accept = "application/json"): Record<string, string> {
  return {
    Authorization: `Bearer ${connection.token}`,
    "X-Freestudio-Instance": connection.instanceId,
    Accept: accept,
  };
}

export class ScheduleNotificationListener {
  private controller: AbortController | null = null;
  private generation = 0;

  private readonly onEvent: (event: ScheduleEvent) => void;

  constructor(onEvent: (event: ScheduleEvent) => void) {
    this.onEvent = onEvent;
  }

  start(connection: RuntimeConnection): void {
    this.stop();
    const generation = this.generation;
    const controller = new AbortController();
    this.controller = controller;
    void this.run(connection, controller.signal, generation);
  }

  stop(): void {
    this.generation += 1;
    this.controller?.abort();
    this.controller = null;
  }

  private async run(
    connection: RuntimeConnection,
    signal: AbortSignal,
    generation: number,
  ): Promise<void> {
    const state: { cursor: number | null } = { cursor: null };
    while (!signal.aborted && generation === this.generation) {
      try {
        if (state.cursor === null) {
          state.cursor = await this.fetchCursor(connection, signal);
        }
        await this.stream(connection, state, signal, generation);
        if (!signal.aborted && generation === this.generation) {
          await this.wait(2000, signal);
        }
      } catch {
        if (signal.aborted || generation !== this.generation) {
          return;
        }
        console.error("Schedule notification stream failed; retrying");
        await this.wait(2000, signal);
      }
    }
  }

  private async fetchCursor(connection: RuntimeConnection, signal: AbortSignal): Promise<number> {
    const response = await fetch(`${connection.baseUrl}/api/v1/events/cursor`, {
      headers: headers(connection),
      signal,
    });
    if (!response.ok) {
      throw new Error(`Event cursor request failed: ${response.status}`);
    }
    const payload: unknown = await response.json();
    if (!payload || typeof payload !== "object") {
      throw new Error("Invalid event cursor response");
    }
    const cursor = (payload as { cursor?: unknown }).cursor;
    if (typeof cursor !== "number" || !Number.isInteger(cursor) || cursor < 0) {
      throw new Error("Invalid event cursor");
    }
    return cursor;
  }

  private async stream(
    connection: RuntimeConnection,
    state: { cursor: number | null },
    signal: AbortSignal,
    generation: number,
  ): Promise<void> {
    const response = await fetch(
      `${connection.baseUrl}/api/v1/events?after=${state.cursor ?? 0}`,
      { headers: headers(connection, "text/event-stream"), signal },
    );
    if (!response.ok || !response.body) {
      throw new Error(`Event stream failed: ${response.status}`);
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) {
          break;
        }
        buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
        let boundary = buffer.indexOf("\n\n");
        while (boundary >= 0) {
          const block = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          const event = parseEventBlock(block);
          if (event && event.cursor > (state.cursor ?? 0)) {
            state.cursor = event.cursor;
            if (!signal.aborted && generation === this.generation) {
              this.onEvent(event);
            }
          }
          boundary = buffer.indexOf("\n\n");
        }
      }
    } finally {
      reader.releaseLock();
    }
  }

  private async wait(milliseconds: number, signal: AbortSignal): Promise<void> {
    if (signal.aborted) {
      return;
    }
    await new Promise<void>((resolve) => {
      const timer = setTimeout(resolve, milliseconds);
      signal.addEventListener(
        "abort",
        () => {
          clearTimeout(timer);
          resolve();
        },
        { once: true },
      );
    });
  }
}
