import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

describe("cleanup settings entry", () => {
  it("exposes configurable cleanup and safe log audit actions", () => {
    const app = readFileSync(new URL("../src/App.tsx", import.meta.url), "utf8");
    const panel = readFileSync(new URL("../src/CleanupSettings.tsx", import.meta.url), "utf8");
    expect(app).toContain("<CleanupSettings client={client} />");
    expect(panel).toContain("client.getCleanupConfig");
    expect(panel).toContain("client.updateCleanupConfig");
    expect(panel).toContain("client.runCleanup(true)");
    expect(panel).toContain("client.auditCleanupLogs");
    expect(panel).toContain("window.confirm");
    expect(panel).toContain("config/cleanup.json");
  });
});
