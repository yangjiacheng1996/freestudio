import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

describe("storage settings entry", () => {
  it("exposes storage migration in the settings page", () => {
    const app = readFileSync(new URL("../src/App.tsx", import.meta.url), "utf8");
    const panel = readFileSync(new URL("../src/StorageSettings.tsx", import.meta.url), "utf8");
    expect(app).toContain("存储与安全");
    expect(app).toContain("<StorageSettings client={client} />");
    expect(panel).toContain("client.migrateStorage");
    expect(panel).toContain("unique_subdirectory");
    expect(panel).toContain("restartRequired");
  });
});
