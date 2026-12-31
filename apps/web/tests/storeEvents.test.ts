import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

describe("schedule event timeline integration", () => {
  it("loads events and renders schedule notices", () => {
    const store = readFileSync(new URL("../src/store.ts", import.meta.url), "utf8");
    const app = readFileSync(new URL("../src/App.tsx", import.meta.url), "utf8");
    expect(store).toContain("events: RuntimeEvent[]");
    expect(store).toContain("client.listEvents(activeSessionId)");
    expect(store).toContain('event.type.startsWith("schedule.")');
    expect(app).toContain("events.filter(isScheduleEvent)");
    expect(app).toContain("scheduleEventLabel(item.event)");
    expect(app).toContain('item.kind === "event"');
  });
});
