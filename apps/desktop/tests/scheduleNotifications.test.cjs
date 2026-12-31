const test = require("node:test");
const assert = require("node:assert/strict");

const {
  ScheduleNotificationListener,
  notificationForEvent,
  parseEventBlock,
} = require("../src/schedule_notifications.ts");

test("parses runtime SSE schedule events and ignores malformed blocks", () => {
  const event = parseEventBlock(
    "id: 42\nevent: schedule.completed\ndata: {\"status\":\"completed\"}\n\n",
  );
  assert.deepEqual(event, { cursor: 42, type: "schedule.completed", payload: { status: "completed" } });
  assert.equal(parseEventBlock("id: 42\nevent: schedule.failed\ndata: not-json"), null);
  assert.equal(parseEventBlock(": keepalive"), null);
});

test("maps schedule events to safe desktop notifications", () => {
  assert.deepEqual(notificationForEvent({ cursor: 1, type: "schedule.completed", payload: {} }), {
    title: "freestudio 定时任务",
    body: "定时任务已完成",
  });
  assert.deepEqual(notificationForEvent({ cursor: 2, type: "schedule.paused", payload: {} }), {
    title: "freestudio 定时任务",
    body: "连续失败，定时任务已暂停",
  });
  assert.equal(notificationForEvent({ cursor: 3, type: "run.completed", payload: {} }), null);
});

test("listener starts after the current cursor and emits only new events", async () => {
  const originalFetch = globalThis.fetch;
  const events = [];
  try {
    globalThis.fetch = async (url) => {
      if (url.endsWith("/api/v1/events/cursor")) {
        return new Response(JSON.stringify({ cursor: 41 }), { status: 200 });
      }
      if (url.includes("/api/v1/events?after=41")) {
        return new Response(
          "id: 42\nevent: schedule.completed\ndata: {\"status\":\"completed\"}\n\n",
          { status: 200, headers: { "Content-Type": "text/event-stream" } },
        );
      }
      throw new Error(`unexpected URL: ${url}`);
    };
    const listener = new ScheduleNotificationListener((event) => events.push(event));
    listener.start({ baseUrl: "http://runtime", instanceId: "instance-1", token: "token-1" });
    for (let attempt = 0; attempt < 50 && events.length === 0; attempt += 1) {
      await new Promise((resolve) => setTimeout(resolve, 10));
    }
    listener.stop();
    assert.equal(events.length, 1);
    assert.equal(events[0].cursor, 42);
    assert.equal(events[0].type, "schedule.completed");
  } finally {
    globalThis.fetch = originalFetch;
  }
});
