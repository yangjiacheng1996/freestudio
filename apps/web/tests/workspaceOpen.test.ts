import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

describe("workspace directory opening", () => {
  it("exposes Electron directory opening for external and default workspaces", () => {
    const panel = readFileSync(new URL("../src/WorkspaceField.tsx", import.meta.url), "utf8");
    expect(panel).toContain("openDirectory");
    expect(panel).toContain("打开默认工作区");
    expect(panel).toContain("freestudio?.openDirectory");
  });
});
